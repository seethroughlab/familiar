"""One silent MusicBrainz connection must not take the server's database connections with it.

In December 2026 a MusicBrainz request on the NAS never got its answer. `musicbrainzngs` sets no
timeout and holds its rate-limit lock during a request, so every later lookup waited behind it. Each
background artist-image task was waiting inside an open session, and paging through the artist list
started dozens: 195 of Postgres's 200 connections sat idle in transaction, and MCP tools answered
"too many clients already".
"""

import asyncio
import socket
import threading
import time

import musicbrainzngs
import pytest
from sqlalchemy import select

from app.db import session as db_session
from app.db.models import ExternalArtistImageCache
from app.services import artist_image as ai
from app.services.discovery import get_recorder
from app.services.metadata import musicbrainz


@pytest.fixture
def silent_server(monkeypatch):
    """A server that accepts connections and never answers, in MusicBrainz's place."""
    listener = socket.create_server(("127.0.0.1", 0))
    library = musicbrainzngs.musicbrainz
    monkeypatch.setattr(library, "hostname", f"127.0.0.1:{listener.getsockname()[1]}")
    monkeypatch.setattr(library, "https", False)
    # The library's own waits between retries would add 56 s.
    monkeypatch.setattr(library.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(library, "do_rate_limit", False)
    yield
    listener.close()


def test_a_silent_musicbrainz_fails_instead_of_blocking_forever(silent_server, monkeypatch):
    monkeypatch.setattr(musicbrainz, "REQUEST_TIMEOUT_SECONDS", 0.05, raising=False)
    outcome: list[BaseException] = []

    def call() -> None:
        try:
            musicbrainzngs.search_artists(artist="Anyone")
        except BaseException as exc:
            outcome.append(exc)

    # A daemon thread, so that without the timeout this fails rather than hanging the suite.
    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    thread.join(timeout=10)

    assert not thread.is_alive(), "the request is still waiting for an answer"
    assert isinstance(outcome[0], musicbrainzngs.NetworkError)


@pytest.fixture
def open_engines(monkeypatch):
    """Task engines created and not yet disposed."""
    live: set[int] = set()
    create = db_session.create_task_engine_session

    def counted():
        engine, maker = create()
        dispose = engine.dispose
        live.add(id(engine))

        class Counted:
            async def dispose(self) -> None:
                await dispose()
                live.discard(id(engine))

        return Counted(), maker

    monkeypatch.setattr(db_session, "create_task_engine_session", counted)
    return live


async def _until(condition) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.01)


@pytest.mark.asyncio
async def test_no_connection_is_held_while_waiting_for_musicbrainz(
    async_db, open_engines, monkeypatch
):
    waiting, answer = asyncio.Event(), asyncio.Event()

    async def no_wikipedia(name, client, hint=None):
        return None

    async def slow_musicbrainz(name, mb_id, client):
        waiting.set()
        await answer.wait()
        return "https://example.com/photo.jpg"

    monkeypatch.setattr(ai, "_resolve_via_wikipedia", no_wikipedia)
    monkeypatch.setattr(ai, "_resolve_via_musicbrainz", slow_musicbrainz)

    task = ai.schedule_background_resolve(["Slow To Answer"])
    assert task is not None
    try:
        await asyncio.wait_for(waiting.wait(), timeout=5)
        held = len(open_engines)
    finally:
        answer.set()
        await task

    assert held == 0
    assert not open_engines
    row = (
        await async_db.execute(
            select(ExternalArtistImageCache).where(
                ExternalArtistImageCache.artist_name == "Slow To Answer"
            )
        )
    ).scalar_one()
    assert row.image_url == "https://example.com/photo.jpg", "the result is still saved"


@pytest.mark.asyncio
async def test_an_artist_being_resolved_is_not_scheduled_again(monkeypatch):
    started: list[list[str]] = []
    finish = asyncio.Event()

    async def resolve(items):
        started.append([name for name, _ in items])
        await finish.wait()

    monkeypatch.setattr(ai, "_background_resolve_full_chain", resolve)

    first = ai.schedule_background_resolve(["Pixies", "Interpol"])
    assert ai.schedule_background_resolve([("Pixies", None), ("Interpol", None)]) is None
    second = ai.schedule_background_resolve(["Interpol", "Erasure"])
    await _until(lambda: len(started) == 2)
    assert started == [["Pixies", "Interpol"], ["Erasure"]]

    finish.set()
    await asyncio.gather(first, second)
    again = ai.schedule_background_resolve(["Pixies"])
    assert again is not None, "a finished artist can be scheduled again"
    await again


@pytest.mark.asyncio
async def test_the_health_recorder_leaves_no_engine_behind(async_db, open_engines):
    recorder = get_recorder()
    await recorder.record_success("musicbrainz")
    assert await recorder.should_skip("musicbrainz") is False
    assert not open_engines
