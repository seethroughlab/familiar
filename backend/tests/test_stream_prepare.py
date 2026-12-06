"""`POST /tracks/stream/prepare` and the cache that `report-playback-error` clears.

ADR-0189: a player asks for the next tracks' AAC encodes ahead of time, and the server runs them
in the background, one at a time, inside the encoder bound. ADR-0188 point 5: a reported playback
error clears the AAC encode as well as the FLAC remux.

Real files from ffmpeg, as in `test_stream_format_aac.py`, because what matters is that the file a
later `/stream?format=aac` serves is the one this made.
"""

import asyncio
import shutil
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.api.routes.tracks import streaming
from app.services import flac_remux
from tests.test_stream_format_aac import CACHE_DIR, _audio_codec, _generate, _track

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not available",
)

PREPARE = "/api/v1/tracks/stream/prepare"


async def _settle(timeout: float = 30) -> None:
    """Wait for the background encodes `prepare` started.

    They run on the TestClient's event loop, in its own thread for the whole session, so they
    cannot be awaited from the test's loop; the set they leave when done is what is watched.
    """
    deadline = time.monotonic() + timeout
    while streaming._background_tasks:
        assert time.monotonic() < deadline, "background encodes did not finish"
        time.sleep(0.02)


@pytest.fixture()
def flac_file(tmp_path: Path) -> Path:
    p = tmp_path / "lossless.flac"
    _generate(p, "-c:a", "flac")
    return p


@pytest.fixture()
def aiff_file(tmp_path: Path) -> Path:
    p = tmp_path / "lossless.aiff"
    _generate(p, "-c:a", "pcm_s16be")
    return p


@pytest.fixture()
def mp3_file(tmp_path: Path) -> Path:
    """Not a real MP3, as in `test_stream_format_aac.py`: if it ever reaches ffmpeg, it fails."""
    p = tmp_path / "lossy.mp3"
    p.write_bytes(bytes(range(256)) * 64)
    return p


@pytest.fixture(autouse=True)
def _clean_cache():
    """The cache is a real directory; remove what each test added."""
    before = set(CACHE_DIR.glob("*")) if CACHE_DIR.exists() else set()
    yield
    if CACHE_DIR.exists():
        for f in set(CACHE_DIR.glob("*")) - before:
            f.unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def _fresh_background_slot(monkeypatch):
    """A semaphore binds to the first event loop that waits on it, and each test has its own loop
    (and the TestClient another). Production has one loop; the tests need one slot per test."""
    monkeypatch.setattr(streaming, "_background_encodes", asyncio.Semaphore(1))


class TestPrepare:
    @pytest.mark.asyncio
    async def test_a_lossless_track_is_encoded_and_then_served_from_the_cache(self, async_db, client, flac_file):
        track = await _track(async_db, flac_file, codec="flac")
        r = client.post(PREPARE, json={"track_ids": [str(track.id)], "format": "aac"})
        assert r.status_code == 202
        assert r.json() == {"started": [str(track.id)]}
        await _settle()
        assert (CACHE_DIR / f"{track.id}.aac.m4a").stat().st_size > 0

        with patch("app.api.routes.tracks.streaming.transcode_to_file", new_callable=AsyncMock) as enc:
            served = client.get(f"/api/v1/tracks/{track.id}/stream?format=aac")
        enc.assert_not_called()
        assert served.status_code == 200
        assert _audio_codec(served.content) == "aac"

    @pytest.mark.asyncio
    async def test_lossy_cached_and_unknown_tracks_are_left_alone(self, async_db, client, flac_file, mp3_file):
        lossy = await _track(async_db, mp3_file, codec="mp3")
        cached = await _track(async_db, flac_file, codec="flac")
        assert client.get(f"/api/v1/tracks/{cached.id}/stream?format=aac").status_code == 200

        with patch("app.api.routes.tracks.streaming.transcode_to_file", new_callable=AsyncMock) as enc:
            r = client.post(
                PREPARE, json={"track_ids": [str(lossy.id), str(cached.id), str(uuid4())], "format": "aac"}
            )
            await _settle()
        assert r.status_code == 202
        assert r.json() == {"started": []}
        enc.assert_not_called()

    @pytest.mark.asyncio
    async def test_more_than_four_is_refused(self, client):
        ids = [str(uuid4()) for _ in range(streaming.MAX_PREPARE + 1)]
        assert client.post(PREPARE, json={"track_ids": ids, "format": "aac"}).status_code == 422

    @pytest.mark.asyncio
    async def test_only_aac_can_be_prepared(self, client):
        assert client.post(PREPARE, json={"track_ids": [str(uuid4())], "format": "flac"}).status_code == 422

    @pytest.mark.asyncio
    async def test_a_failed_encode_is_logged_and_gives_its_slots_back(self, async_db, client, flac_file):
        track = await _track(async_db, flac_file, codec="flac")
        with patch(
            "app.api.routes.tracks.streaming.transcode_to_file",
            new_callable=AsyncMock,
            side_effect=RuntimeError("ffmpeg said no"),
        ):
            assert client.post(PREPARE, json={"track_ids": [str(track.id)], "format": "aac"}).status_code == 202
            await _settle()
        assert streaming.encoder_limiter.in_flight == 0
        assert not streaming._background_encodes.locked()
        assert not (CACHE_DIR / f"{track.id}.aac.m4a").exists()


class TestBackgroundEncodesStayOutOfTheWay:
    @pytest.mark.asyncio
    async def test_background_encodes_run_one_at_a_time(self, tmp_path):
        """ADR-0189 point 2: however many are prepared, at most one encoder slot is theirs."""
        running = 0
        peak = 0

        async def slow_encode(source, dest, target):
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            await asyncio.sleep(0.02)
            dest.write_bytes(b"encoded")
            running -= 1

        sources = []
        for i in range(4):
            p = tmp_path / f"{i}.flac"
            p.write_bytes(b"x")
            sources.append((uuid4(), p))

        with patch("app.api.routes.tracks.streaming.transcode_to_file", side_effect=slow_encode):
            await asyncio.gather(
                *(streaming._ensure_encoded(tid, p, flac_remux.AAC, background=True) for tid, p in sources)
            )
        assert peak == 1
        for tid, _ in sources:
            (CACHE_DIR / f"{tid}.aac.m4a").unlink(missing_ok=True)

    @pytest.mark.asyncio
    async def test_a_listener_does_not_queue_behind_background_encodes(self, tmp_path):
        """A listener's encode starts while a background one still holds its slot."""
        gate = asyncio.Event()
        listener_ran = asyncio.Event()

        async def encode(source, dest, target):
            if source.name == "background.flac":
                await gate.wait()
            else:
                listener_ran.set()
            dest.write_bytes(b"encoded")

        bg = tmp_path / "background.flac"
        fg = tmp_path / "listener.flac"
        bg.write_bytes(b"x")
        fg.write_bytes(b"x")
        bg_id, fg_id = uuid4(), uuid4()

        with patch("app.api.routes.tracks.streaming.transcode_to_file", side_effect=encode):
            background = asyncio.create_task(streaming._ensure_encoded(bg_id, bg, flac_remux.AAC, background=True))
            await asyncio.sleep(0)
            await asyncio.wait_for(streaming._ensure_encoded(fg_id, fg, flac_remux.AAC), timeout=2)
            assert listener_ran.is_set()
            gate.set()
            await background
        for tid in (bg_id, fg_id):
            (CACHE_DIR / f"{tid}.aac.m4a").unlink(missing_ok=True)

    @pytest.mark.asyncio
    async def test_a_listener_asking_for_a_track_being_prepared_joins_that_encode(self, tmp_path):
        """One encode, not two: the listener waits on the prepare's lock, then finds the file."""
        gate = asyncio.Event()
        calls = 0

        async def encode(source, dest, target):
            nonlocal calls
            calls += 1
            await gate.wait()
            dest.write_bytes(b"encoded")

        src = tmp_path / "next.flac"
        src.write_bytes(b"x")
        tid = uuid4()
        with patch("app.api.routes.tracks.streaming.transcode_to_file", side_effect=encode):
            prepared = asyncio.create_task(streaming._ensure_encoded(tid, src, flac_remux.AAC, background=True))
            await asyncio.sleep(0)
            listener = asyncio.create_task(streaming._ensure_encoded(tid, src, flac_remux.AAC))
            await asyncio.sleep(0.01)
            gate.set()
            paths = await asyncio.gather(prepared, listener)
        assert calls == 1
        assert paths[0] == paths[1]
        paths[0].unlink(missing_ok=True)


class TestReportedErrorsClearEveryEncode:
    @pytest.mark.asyncio
    async def test_a_damaged_aac_encode_is_cleared_and_retry_is_offered(self, async_db, client, flac_file):
        """ADR-0188 point 5. Before it, only `{id}.flac` was cleared, so this answered `skip` and
        the damaged AAC went on being served."""
        track = await _track(async_db, flac_file, codec="flac")
        assert client.get(f"/api/v1/tracks/{track.id}/stream?format=aac").status_code == 200
        aac = CACHE_DIR / f"{track.id}.aac.m4a"
        assert aac.exists()

        r = client.post(f"/api/v1/tracks/{track.id}/report-playback-error")
        assert r.status_code == 200
        assert r.json() == {"status": "retry", "reason": "cache_cleared"}
        assert not aac.exists()

    @pytest.mark.asyncio
    async def test_both_encodes_are_cleared(self, async_db, client, aiff_file):
        track = await _track(async_db, aiff_file, codec="pcm_s16be")
        client.get(f"/api/v1/tracks/{track.id}/stream")
        client.get(f"/api/v1/tracks/{track.id}/stream?format=aac")
        assert client.post(f"/api/v1/tracks/{track.id}/report-playback-error").json()["status"] == "retry"
        assert not (CACHE_DIR / f"{track.id}.flac").exists()
        assert not (CACHE_DIR / f"{track.id}.aac.m4a").exists()

    @pytest.mark.asyncio
    async def test_nothing_cached_is_skip(self, async_db, client, flac_file):
        track = await _track(async_db, flac_file, codec="flac")
        assert client.post(f"/api/v1/tracks/{track.id}/report-playback-error").json() == {
            "status": "skip",
            "reason": "no_cache",
        }
