"""Integration tests for tracks API endpoints with real DB data.

These tests insert tracks via the async_db fixture, then use the sync TestClient
to hit API endpoints. Both share the same DATABASE_URL so committed data is visible.
"""

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db.models import PlayEvent, ProfilePlayHistory
from tests.factories import (
    insert_test_profile,
    insert_test_track,
)


@pytest.fixture
def headers():
    """Default headers (no profile)."""
    return {}


def _patch_lyrics_service(monkeypatch, *, result):
    """Patch the lyrics service so the endpoint never hits the network.

    Returns a list that records each ``search()`` call so tests can assert
    whether LRCLIB was consulted (vs. served from the DB cache).
    """
    from app.services.lyrics import LyricsOutcome, LyricsStatus, plain_outcome

    calls: list[dict] = []

    class _FakeLyricsService:
        async def resolve(self, **kwargs):
            calls.append(kwargs)
            if isinstance(result, LyricsOutcome):
                return result
            return plain_outcome(result) if result else LyricsOutcome(LyricsStatus.NOT_FOUND)

    monkeypatch.setattr(
        "app.services.lyrics.get_lyrics_service", lambda: _FakeLyricsService()
    )
    return calls


# ---------------------------------------------------------------------------
# Track IDs & batch
# ---------------------------------------------------------------------------


def _lyrics(text: str = "la", *, synced: bool = True):
    from app.services.lyrics import LyricLine, LyricsResult

    return LyricsResult(
        synced=synced,
        lines=[LyricLine(time=1.0 if synced else 0.0, text=text)],
        plain_text=text,
        source="lrclib",
        source_id="lrclib:7",
    )


class TestLyricsStatusAndCaching:
    """ADR-0163: an answer says what kind it is, and "couldn't ask" is never remembered as "none"."""

    @pytest.mark.asyncio
    async def test_a_miss_is_remembered_and_not_asked_again(self, async_db, client, monkeypatch):
        t = await insert_test_track(async_db, title="Nothing", artist="Band")
        await async_db.commit()
        calls = _patch_lyrics_service(monkeypatch, result=None)

        assert client.get(f"/api/v1/tracks/{t.id}/lyrics").json()["status"] == "not_found"
        assert client.get(f"/api/v1/tracks/{t.id}/lyrics").json()["status"] == "not_found"
        assert len(calls) == 1

    @pytest.mark.asyncio
    async def test_unavailable_is_never_remembered(self, async_db, client, monkeypatch):
        from app.services.lyrics import LyricsOutcome, LyricsStatus

        t = await insert_test_track(async_db, title="Later", artist="Band")
        await async_db.commit()
        calls = _patch_lyrics_service(monkeypatch, result=LyricsOutcome(LyricsStatus.UNAVAILABLE))

        assert client.get(f"/api/v1/tracks/{t.id}/lyrics").json()["status"] == "unavailable"
        assert client.get(f"/api/v1/tracks/{t.id}/lyrics").json()["status"] == "unavailable"
        assert len(calls) == 2
        await async_db.refresh(t)
        assert t.synced_lyrics is None

    @pytest.mark.asyncio
    async def test_instrumental_is_stored_as_an_answer(self, async_db, client, monkeypatch):
        from app.services.lyrics import LyricsOutcome, LyricsStatus

        t = await insert_test_track(async_db, title="No Words", artist="Band")
        await async_db.commit()
        calls = _patch_lyrics_service(monkeypatch, result=LyricsOutcome(LyricsStatus.INSTRUMENTAL))

        assert client.get(f"/api/v1/tracks/{t.id}/lyrics").json()["status"] == "instrumental"
        body = client.get(f"/api/v1/tracks/{t.id}/lyrics").json()
        assert (body["status"], body["lines"]) == ("instrumental", [])
        assert len(calls) == 1

    @pytest.mark.asyncio
    async def test_plain_lyrics_are_kept_and_served(self, async_db, client, monkeypatch):
        t = await insert_test_track(async_db, title="Plain", artist="Band")
        await async_db.commit()
        calls = _patch_lyrics_service(monkeypatch, result=_lyrics("words", synced=False))

        client.get(f"/api/v1/tracks/{t.id}/lyrics")
        body = client.get(f"/api/v1/tracks/{t.id}/lyrics").json()
        assert (body["status"], body["synced"], body["plain_text"]) == ("plain_only", False, "words")
        assert len(calls) == 1

    @pytest.mark.asyncio
    async def test_storing_lyrics_does_not_move_updated_at(self, async_db, client, monkeypatch):
        # `updated_at` is the library delta's cursor: moving it re-sends the track to every phone.
        t = await insert_test_track(async_db, title="Quiet", artist="Band")
        await async_db.commit()
        await async_db.refresh(t)
        before = t.updated_at
        _patch_lyrics_service(monkeypatch, result=_lyrics())

        client.get(f"/api/v1/tracks/{t.id}/lyrics")

        await async_db.refresh(t)
        assert t.synced_lyrics["status"] == "found"
        assert t.updated_at == before

    @pytest.mark.asyncio
    async def test_a_retag_asks_again(self, async_db, client, monkeypatch):
        t = await insert_test_track(async_db, title="Wrong Title", artist="Band")
        await async_db.commit()
        calls = _patch_lyrics_service(monkeypatch, result=_lyrics())
        client.get(f"/api/v1/tracks/{t.id}/lyrics")

        t.title = "Right Title"
        await async_db.commit()
        client.get(f"/api/v1/tracks/{t.id}/lyrics")

        assert [call["track_name"] for call in calls] == ["Wrong Title", "Right Title"]

    @pytest.mark.asyncio
    async def test_a_sidecar_answers_without_asking_lrclib(self, async_db, client, monkeypatch, tmp_path):
        audio = tmp_path / "song.flac"
        audio.write_bytes(b"")
        audio.with_suffix(".lrc").write_text("[00:01.00]mine", encoding="utf-8")
        t = await insert_test_track(async_db, title="Song", artist="Band", file_path=str(audio))
        await async_db.commit()
        calls = _patch_lyrics_service(monkeypatch, result=_lyrics("theirs"))

        body = client.get(f"/api/v1/tracks/{t.id}/lyrics").json()
        assert (body["status"], body["source"], body["lines"][0]["text"]) == ("found", "sidecar", "mine")
        assert calls == []

    @pytest.mark.asyncio
    async def test_an_edit_is_read_though_nothing_else_reads_it(self, async_db, client, monkeypatch):
        # ADR-0051: an edit outranks the file. The route never read `Track.lyrics` at all.
        t = await insert_test_track(async_db, title="Song", artist="Band")
        t.lyrics = "[00:02.00]edited"
        await async_db.commit()
        calls = _patch_lyrics_service(monkeypatch, result=_lyrics("lrclib"))

        body = client.get(f"/api/v1/tracks/{t.id}/lyrics").json()
        assert (body["source"], body["lines"][0]["text"]) == ("edited", "edited")
        assert calls == []

    @pytest.mark.asyncio
    async def test_synced_from_lrclib_beats_an_edited_plain_text(self, async_db, client, monkeypatch):
        t = await insert_test_track(async_db, title="Song", artist="Band")
        t.lyrics = "edited words"
        await async_db.commit()
        _patch_lyrics_service(monkeypatch, result=_lyrics("timed"))

        assert client.get(f"/api/v1/tracks/{t.id}/lyrics").json()["status"] == "found"

    @pytest.mark.asyncio
    async def test_an_edited_plain_text_beats_lrclibs_plain(self, async_db, client, monkeypatch):
        t = await insert_test_track(async_db, title="Song", artist="Band")
        t.lyrics = "edited words"
        await async_db.commit()
        _patch_lyrics_service(monkeypatch, result=_lyrics("theirs", synced=False))

        body = client.get(f"/api/v1/tracks/{t.id}/lyrics").json()
        assert (body["status"], body["plain_text"]) == ("plain_only", "edited words")

    @pytest.mark.asyncio
    async def test_a_row_from_before_statuses_is_asked_about_once_more(
        self, async_db, client, monkeypatch
    ):
        t = await insert_test_track(async_db, title="Old", artist="Band")
        t.synced_lyrics = {"synced": True, "lines": [{"time": 0.0, "text": "old"}],
                           "plain_text": "old", "source": "lrclib"}
        await async_db.commit()
        calls = _patch_lyrics_service(monkeypatch, result=_lyrics("new"))

        assert client.get(f"/api/v1/tracks/{t.id}/lyrics").json()["lines"][0]["text"] == "new"
        assert len(calls) == 1

    @pytest.mark.asyncio
    async def test_a_row_from_before_statuses_survives_an_outage(self, async_db, client, monkeypatch):
        from app.services.lyrics import LyricsOutcome, LyricsStatus

        t = await insert_test_track(async_db, title="Old", artist="Band")
        t.synced_lyrics = {"synced": True, "lines": [{"time": 0.0, "text": "old"}],
                           "plain_text": "old", "source": "lrclib"}
        await async_db.commit()
        _patch_lyrics_service(monkeypatch, result=LyricsOutcome(LyricsStatus.UNAVAILABLE))

        body = client.get(f"/api/v1/tracks/{t.id}/lyrics").json()
        assert (body["status"], body["lines"][0]["text"]) == ("found", "old")


class TestLyricsDeadline:
    """A slow lookup answers `unavailable` in time and still stores its answer (the first 1.7 build
    showed "Your server didn't answer" over a track whose lyrics the server went on to find)."""

    @pytest.mark.asyncio
    async def test_an_overrun_answers_unavailable_and_keeps_going(self, async_db, client, monkeypatch):
        import asyncio
        import time

        from app.api.routes.tracks import streaming
        from app.services.lyrics import LyricLine, LyricsOutcome, LyricsResult, LyricsStatus

        t = await insert_test_track(async_db, title="Slow", artist="Band")
        await async_db.commit()
        monkeypatch.setattr(streaming, "LYRICS_DEADLINE_SECONDS", 0.2)

        class _Slow:
            calls = 0

            async def resolve(self, **kwargs):
                _Slow.calls += 1
                await asyncio.sleep(0.6)
                return LyricsOutcome(LyricsStatus.FOUND, LyricsResult(
                    synced=True, lines=[LyricLine(time=1.0, text="late")], plain_text="late", source="lrclib",
                ))

        monkeypatch.setattr("app.services.lyrics.get_lyrics_service", lambda: _Slow())

        first = client.get(f"/api/v1/tracks/{t.id}/lyrics").json()
        assert first["status"] == "unavailable"

        # The lookup finishes on its own and stores; the next request is served from that.
        deadline = time.monotonic() + 5
        body = {}
        while time.monotonic() < deadline:
            body = client.get(f"/api/v1/tracks/{t.id}/lyrics").json()
            if body["status"] == "found":
                break
            time.sleep(0.1)
        assert (body["status"], body["lines"][0]["text"]) == ("found", "late")
        assert _Slow.calls == 1, "a second request during the lookup joins it rather than starting another"


class TestListTrackIds:
    @pytest.mark.asyncio
    async def test_returns_ids(self, async_db, client):
        t1 = await insert_test_track(async_db, title="Alpha")
        t2 = await insert_test_track(async_db, title="Beta")
        await async_db.commit()

        resp = client.get("/api/v1/tracks/ids")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 2
        returned_ids = data["ids"]
        assert str(t1.id) in returned_ids
        assert str(t2.id) in returned_ids

    @pytest.mark.asyncio
    async def test_filter_by_artist(self, async_db, client):
        await insert_test_track(async_db, artist="Radiohead", title="A")
        await insert_test_track(async_db, artist="Bjork", title="B")
        await async_db.commit()

        resp = client.get("/api/v1/tracks/ids", params={"artist": "Radiohead"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1

    @pytest.mark.asyncio
    async def test_filter_by_genre(self, async_db, client):
        await insert_test_track(async_db, genre="Jazz", title="C")
        await insert_test_track(async_db, genre="Metal", title="D")
        await async_db.commit()

        resp = client.get("/api/v1/tracks/ids", params={"genre": "Jazz"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1

    @pytest.mark.asyncio
    async def test_filter_by_year_range(self, async_db, client):
        await insert_test_track(async_db, year=1990, title="E")
        await insert_test_track(async_db, year=2020, title="F")
        await async_db.commit()

        resp = client.get("/api/v1/tracks/ids", params={"year_from": 2000, "year_to": 2025})
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1


class TestBatchTracks:
    @pytest.mark.asyncio
    async def test_batch_returns_tracks(self, async_db, client):
        t1 = await insert_test_track(async_db, title="Track1")
        t2 = await insert_test_track(async_db, title="Track2")
        await async_db.commit()

        resp = client.post(
            "/api/v1/tracks/batch",
            json={"ids": [str(t1.id), str(t2.id)]},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2
        titles = {t["title"] for t in data}
        assert "Track1" in titles
        assert "Track2" in titles

    @pytest.mark.asyncio
    async def test_batch_max_50(self, async_db, client):
        ids = [str(uuid4()) for _ in range(51)]
        resp = client.post("/api/v1/tracks/batch", json={"ids": ids})
        assert resp.status_code == 400  # Over limit

    @pytest.mark.asyncio
    async def test_batch_nonexistent_ids(self, async_db, client):
        resp = client.post(
            "/api/v1/tracks/batch",
            json={"ids": [str(uuid4())]},
        )
        assert resp.status_code == 200
        assert resp.json() == []


# ---------------------------------------------------------------------------
# Metadata CRUD
# ---------------------------------------------------------------------------


class TestMetadata:
    @pytest.mark.asyncio
    async def test_get_metadata(self, async_db, client):
        t = await insert_test_track(async_db, title="GetMeta", artist="TestArtist", genre="Rock")
        await async_db.commit()

        resp = client.get(f"/api/v1/tracks/{t.id}/metadata")
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "GetMeta"
        assert data["artist"] == "TestArtist"

    @pytest.mark.asyncio
    async def test_patch_metadata(self, async_db, client):
        t = await insert_test_track(async_db, title="OldTitle", genre="Pop")
        await async_db.commit()

        resp = client.patch(
            f"/api/v1/tracks/{t.id}/metadata",
            json={"title": "NewTitle"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "NewTitle"

    @pytest.mark.asyncio
    async def test_patch_metadata_not_found(self, async_db, client):
        resp = client.patch(
            f"/api/v1/tracks/{uuid4()}/metadata",
            json={"title": "NewTitle"},
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_bulk_common_values(self, async_db, client):
        t1 = await insert_test_track(async_db, artist="SharedArtist", album="AlbumA")
        t2 = await insert_test_track(async_db, artist="SharedArtist", album="AlbumB")
        await async_db.commit()

        resp = client.post(
            "/api/v1/tracks/bulk/common-values",
            json={"track_ids": [str(t1.id), str(t2.id)]},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["artist"] == "SharedArtist"
        # Albums differ so common_values should be None for album
        assert data["album"] is None


# ---------------------------------------------------------------------------
# Play recording
# ---------------------------------------------------------------------------


class TestPlayRecording:
    @pytest.mark.asyncio
    async def test_record_play(self, async_db, client):
        t = await insert_test_track(async_db, title="Played")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/played",
            json={"duration_seconds": 120},
            headers=headers,
        )
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_play_increments_count(self, async_db, client):
        t = await insert_test_track(async_db, title="Incremental")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        client.post(f"/api/v1/tracks/{t.id}/played", json={"duration_seconds": 60}, headers=headers)
        client.post(f"/api/v1/tracks/{t.id}/played", json={"duration_seconds": 60}, headers=headers)

        # Use batch endpoint which includes play_count when profile header is present
        resp = client.post(
            "/api/v1/tracks/batch",
            json={"ids": [str(t.id)]},
            headers=headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        play_count = data[0].get("play_count")
        assert play_count is not None and play_count >= 2

    @pytest.mark.asyncio
    async def test_play_stats(self, async_db, client):
        t = await insert_test_track(async_db, title="PlayStatsTrack")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        client.post(f"/api/v1/tracks/{t.id}/played", json={"duration_seconds": 60}, headers=headers)

        resp = client.get("/api/v1/tracks/stats/plays", headers=headers)
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Listening events (ADR-0004)
# ---------------------------------------------------------------------------


async def _play_events_for(db, profile_id, track_id) -> list[PlayEvent]:
    """Read back the PlayEvent rows the API wrote, oldest first."""
    result = await db.execute(
        select(PlayEvent)
        .where(PlayEvent.profile_id == profile_id, PlayEvent.track_id == track_id)
        .order_by(PlayEvent.started_at)
    )
    return list(result.scalars().all())


async def _play_count_for(db, profile_id, track_id) -> int | None:
    result = await db.execute(
        select(ProfilePlayHistory.play_count).where(
            ProfilePlayHistory.profile_id == profile_id,
            ProfilePlayHistory.track_id == track_id,
        )
    )
    return result.scalar_one_or_none()


class TestListeningEvents:
    @pytest.mark.asyncio
    async def test_played_writes_both_aggregate_and_event(self, async_db, client):
        t = await insert_test_track(async_db, title="EventPlayed")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/played",
            json={"duration_seconds": 190, "track_duration": 200, "context": "playlist"},
            headers=headers,
        )
        assert resp.status_code == 200

        assert await _play_count_for(async_db, profile.id, t.id) == 1

        events = await _play_events_for(async_db, profile.id, t.id)
        assert len(events) == 1
        assert events[0].outcome == "completed"
        assert events[0].context == "playlist"
        assert events[0].played_seconds == 190

    @pytest.mark.asyncio
    async def test_played_contract_unchanged_for_legacy_client(self, async_db, client):
        """A client sending only duration_seconds must keep working exactly as before."""
        t = await insert_test_track(async_db, title="EventLegacy")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/played",
            json={"duration_seconds": 60},
            headers=headers,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert set(body) == {"track_id", "play_count", "total_play_seconds"}
        assert body["play_count"] == 1
        assert body["total_play_seconds"] == 60

    @pytest.mark.asyncio
    async def test_skip_records_event_without_touching_aggregate(self, async_db, client):
        """The core ADR-0004 promise: skips must not inflate ProfilePlayHistory."""
        t = await insert_test_track(async_db, title="EventSkipped")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/skipped",
            json={"played_seconds": 5, "track_duration": 200},
            headers=headers,
        )
        assert resp.status_code == 200
        assert resp.json()["outcome"] == "skipped"

        # No aggregate row at all — a skip is not a play
        assert await _play_count_for(async_db, profile.id, t.id) is None

        events = await _play_events_for(async_db, profile.id, t.id)
        assert len(events) == 1
        assert events[0].outcome == "skipped"
        assert events[0].completion_ratio == pytest.approx(0.025)

    @pytest.mark.asyncio
    async def test_skip_near_end_counts_as_completed(self, async_db, client):
        """Pressing next at 95% is a completion, not a rejection of the track."""
        t = await insert_test_track(async_db, title="EventNearEnd")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/skipped",
            json={"played_seconds": 190, "track_duration": 200},
            headers=headers,
        )
        assert resp.status_code == 200
        assert resp.json()["outcome"] == "completed"

    @pytest.mark.asyncio
    async def test_short_track_played_fully_is_not_a_skip(self, async_db, client):
        """A 20s interlude played end to end must not look like a skip."""
        t = await insert_test_track(async_db, title="EventShort")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/skipped",
            json={"played_seconds": 20, "track_duration": 20},
            headers=headers,
        )
        assert resp.status_code == 200
        assert resp.json()["outcome"] == "completed"

    @pytest.mark.asyncio
    async def test_natural_stop_is_completed_despite_crossfade_shortfall(
        self, async_db, client
    ):
        """Crossfade advances early, so ratio alone would misread a full play."""
        t = await insert_test_track(async_db, title="EventCrossfade")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/skipped",
            json={"played_seconds": 180, "track_duration": 200, "reason": "natural"},
            headers=headers,
        )
        assert resp.status_code == 200
        assert resp.json()["outcome"] == "completed"

    @pytest.mark.asyncio
    async def test_playback_error_is_errored_not_skipped(self, async_db, client):
        """A broken file must never become a negative taste signal (ADR-0004 point 6)."""
        t = await insert_test_track(async_db, title="EventErrored")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/skipped",
            json={"played_seconds": 0, "track_duration": 200, "reason": "error"},
            headers=headers,
        )
        assert resp.status_code == 200
        assert resp.json()["outcome"] == "errored"

        events = await _play_events_for(async_db, profile.id, t.id)
        assert [e.outcome for e in events] == ["errored"]

    @pytest.mark.asyncio
    async def test_rejection_is_distinguishable_from_a_skip(self, async_db, client):
        t = await insert_test_track(async_db, title="EventRejected")
        seed = await insert_test_track(async_db, title="EventRejectedSeed")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/rejected",
            json={
                "played_seconds": 12,
                "track_duration": 200,
                "context": "radio",
                "source_track_id": str(seed.id),
            },
            headers=headers,
        )
        assert resp.status_code == 200
        assert resp.json()["outcome"] == "rejected"

        assert await _play_count_for(async_db, profile.id, t.id) is None

        events = await _play_events_for(async_db, profile.id, t.id)
        assert len(events) == 1
        assert events[0].outcome == "rejected"
        assert events[0].context == "radio"
        assert events[0].source_track_id == seed.id

    @pytest.mark.asyncio
    async def test_rejection_stays_rejected_even_when_nearly_complete(
        self, async_db, client
    ):
        """An explicit thumbs-down is never downgraded by the completion heuristic."""
        t = await insert_test_track(async_db, title="EventRejectedLate")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/rejected",
            json={"played_seconds": 199, "track_duration": 200},
            headers=headers,
        )
        assert resp.status_code == 200
        assert resp.json()["outcome"] == "rejected"

    @pytest.mark.asyncio
    async def test_unknown_duration_does_not_look_like_completion(self, async_db, client):
        t = await insert_test_track(async_db, title="EventNoDuration")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/skipped",
            json={"played_seconds": 30},
            headers=headers,
        )
        assert resp.status_code == 200
        assert resp.json()["outcome"] == "skipped"
        assert resp.json()["completion_ratio"] == 0.0

    @pytest.mark.asyncio
    async def test_event_endpoints_reject_unknown_track(self, async_db, client):
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        missing = uuid4()
        for path in ("skipped", "rejected"):
            resp = client.post(f"/api/v1/tracks/{missing}/{path}", json={}, headers=headers)
            assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_event_endpoints_accept_empty_body(self, async_db, client):
        t = await insert_test_track(async_db, title="EventEmptyBody")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(f"/api/v1/tracks/{t.id}/skipped", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["outcome"] == "skipped"

    @pytest.mark.asyncio
    async def test_invalid_context_is_rejected(self, async_db, client):
        t = await insert_test_track(async_db, title="EventBadContext")
        profile = await insert_test_profile(async_db)
        await async_db.commit()

        headers = {"X-Profile-ID": str(profile.id)}
        resp = client.post(
            f"/api/v1/tracks/{t.id}/skipped",
            json={"context": "not-a-real-context"},
            headers=headers,
        )
        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Stream & artwork
# ---------------------------------------------------------------------------


class TestStreamAndArtwork:
    @pytest.mark.asyncio
    async def test_stream_file_missing(self, async_db, client):
        t = await insert_test_track(async_db, title="NoFile", file_path="/nonexistent/file.mp3")
        await async_db.commit()

        resp = client.get(f"/api/v1/tracks/{t.id}/stream")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_artwork_fallback(self, async_db, client):
        t = await insert_test_track(async_db, title="NoArt", album="Unknown")
        await async_db.commit()

        resp = client.get(f"/api/v1/tracks/{t.id}/artwork")
        assert resp.status_code in (200, 404)  # 404 if no artwork, 200 if fallback

    @pytest.mark.asyncio
    async def test_lyrics_miss_returns_empty_200(self, async_db, client, monkeypatch):
        """A genuine miss returns an empty 200 (not a 404) so the client can
        distinguish 'no lyrics' from a real error without console noise."""
        t = await insert_test_track(async_db, title="NoLyrics", artist="NoArtist")
        await async_db.commit()

        calls = _patch_lyrics_service(monkeypatch, result=None)

        resp = client.get(f"/api/v1/tracks/{t.id}/lyrics")
        assert resp.status_code == 200
        body = resp.json()
        assert body["synced"] is False
        assert body["lines"] == []
        assert body["status"] == "not_found"
        assert len(calls) == 1  # LRCLIB was consulted

    @pytest.mark.asyncio
    async def test_lyrics_fetched_then_persisted(self, async_db, client, monkeypatch):
        """First request fetches from LRCLIB and persists; a second request is a
        cache hit that no longer consults the network."""
        from app.services.lyrics import LyricLine, LyricsResult

        t = await insert_test_track(async_db, title="Fresh", artist="Singer")
        await async_db.commit()

        result = LyricsResult(
            synced=True,
            lines=[LyricLine(time=0.0, text="la"), LyricLine(time=2.0, text="la la")],
            plain_text="la\nla la",
            source="lrclib",
        )
        calls = _patch_lyrics_service(monkeypatch, result=result)

        resp1 = client.get(f"/api/v1/tracks/{t.id}/lyrics")
        assert resp1.status_code == 200
        assert resp1.json()["synced"] is True
        assert resp1.json()["status"] == "found"
        assert len(calls) == 1  # first request hit LRCLIB

        # Second request should be served from the persisted cache.
        resp2 = client.get(f"/api/v1/tracks/{t.id}/lyrics")
        assert resp2.status_code == 200
        assert resp2.json()["lines"] == [
            {"time": 0.0, "text": "la"},
            {"time": 2.0, "text": "la la"},
        ]
        assert resp2.json()["status"] == "found"
        assert len(calls) == 1  # still 1 — second request was a cache hit


# ---------------------------------------------------------------------------
# Similarity
# ---------------------------------------------------------------------------


class TestSimilarity:
    @pytest.mark.asyncio
    async def test_similar_no_embedding(self, async_db, client):
        t = await insert_test_track(async_db, title="NoEmbed")
        await async_db.commit()

        resp = client.get(f"/api/v1/tracks/{t.id}/similar")
        assert resp.status_code in (200, 404)

    @pytest.mark.asyncio
    async def test_discover_structure(self, async_db, client):
        t = await insert_test_track(async_db, title="DiscoverMe")
        await async_db.commit()

        resp = client.get(f"/api/v1/tracks/{t.id}/discover")
        assert resp.status_code == 200
        data = resp.json()
        assert "by_same_artist" in data or "similar" in data or isinstance(data, dict)


# ---------------------------------------------------------------------------
# Track list (paginated)
# ---------------------------------------------------------------------------


class TestTrackList:
    @pytest.mark.asyncio
    async def test_paginated_list(self, async_db, client):
        for i in range(5):
            await insert_test_track(async_db, title=f"ListTrack{i}", artist=f"Artist{i}")
        await async_db.commit()

        resp = client.get("/api/v1/tracks", params={"page": 1, "page_size": 3})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) <= 3
        assert data["total"] >= 5

    @pytest.mark.asyncio
    async def test_search_filter(self, async_db, client):
        await insert_test_track(async_db, title="UniqueSearchTerm123")
        await async_db.commit()

        resp = client.get("/api/v1/tracks", params={"search": "UniqueSearchTerm123"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1

    @pytest.mark.asyncio
    async def test_get_single_track(self, async_db, client):
        t = await insert_test_track(async_db, title="SingleGet")
        await async_db.commit()

        resp = client.get(f"/api/v1/tracks/{t.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["title"] == "SingleGet"

    @pytest.mark.asyncio
    async def test_get_track_not_found(self, async_db, client):
        resp = client.get(f"/api/v1/tracks/{uuid4()}")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# ADR-0120: a weighted shuffle drawn over Favorites
# ---------------------------------------------------------------------------


class TestTrackIdsScopedToFavorites:
    """`favorites=true` restricts every path of `/tracks/ids` to the profile's favourites, so a
    weighted shuffle can be drawn over the queue a listener actually keeps (ADR-0120 point 1)."""

    async def _favourites(self, async_db):
        from app.db.models import ProfileFavorite
        from tests.factories import insert_test_profile

        profile = await insert_test_profile(async_db, name="Favourer")
        loved = [await insert_test_track(async_db, title=f"Loved {i}") for i in range(3)]
        unloved = [await insert_test_track(async_db, title=f"Unloved {i}") for i in range(3)]
        for track in loved:
            async_db.add(ProfileFavorite(profile_id=profile.id, track_id=track.id))
        await async_db.commit()
        return profile, loved, unloved

    @pytest.mark.asyncio
    async def test_the_plain_list_is_only_favourites(self, async_db, client):
        profile, loved, unloved = await self._favourites(async_db)
        resp = client.get(
            "/api/v1/tracks/ids", params={"favorites": "true"},
            headers={"X-Profile-ID": str(profile.id)},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert set(data["ids"]) == {str(t.id) for t in loved}
        assert data["total"] == 3, "total counts the scoped set"

    @pytest.mark.asyncio
    async def test_a_weighted_draw_is_only_favourites_and_pins_start_with(self, async_db, client):
        """The weighted path joins the favourites table for its boost column; scoped, it must not
        join it twice, and the scorer runs over the favourites alone."""
        profile, loved, _ = await self._favourites(async_db)
        first = str(loved[1].id)
        resp = client.get(
            "/api/v1/tracks/ids",
            params={"favorites": "true", "shuffle_preset": "comfort_zone", "start_with": first},
            headers={"X-Profile-ID": str(profile.id)},
        )
        assert resp.status_code == 200, resp.text
        ids = resp.json()["ids"]
        assert set(ids) == {str(t.id) for t in loved}
        assert ids[0] == first

    @pytest.mark.asyncio
    async def test_a_random_shuffle_is_only_favourites(self, async_db, client):
        profile, loved, _ = await self._favourites(async_db)
        resp = client.get(
            "/api/v1/tracks/ids", params={"favorites": "true", "shuffle": "true"},
            headers={"X-Profile-ID": str(profile.id)},
        )
        assert resp.status_code == 200
        assert set(resp.json()["ids"]) == {str(t.id) for t in loved}

    @pytest.mark.asyncio
    async def test_without_a_profile_it_is_refused_not_widened(self, async_db, client):
        """A whole-library answer to a favourites question would look exactly like the feature
        working (ADR-0032 point 5)."""
        resp = client.get("/api/v1/tracks/ids", params={"favorites": "true"})
        assert resp.status_code == 400, "the API's own validation error, as every other refusal here"


# ---------------------------------------------------------------------------
# ADR-0195: a plain shuffle plays everything before repeating
# ---------------------------------------------------------------------------


class TestTrackIdsRotation:
    """`rotation=true` puts what has not come up this pass first, and a pass covers everything
    before anything repeats (ADR-0195)."""

    async def _setup(self, async_db, n: int = 5):
        from app.db.models import ProfileFavorite

        profile = await insert_test_profile(async_db, name="Rotator")
        loved = [await insert_test_track(async_db, title=f"Rot {i}") for i in range(n)]
        for track in loved:
            async_db.add(ProfileFavorite(profile_id=profile.id, track_id=track.id))
        await async_db.commit()
        return profile, [str(t.id) for t in loved]

    def _draw(self, client, profile, **extra):
        resp = client.get(
            "/api/v1/tracks/ids",
            params={"favorites": "true", "shuffle": "true", "rotation": "true", **extra},
            headers={"X-Profile-ID": str(profile.id)},
        )
        assert resp.status_code == 200, resp.text
        return resp.json()["ids"]

    async def _play(self, async_db, profile, track_id: str, outcome: str = "completed"):
        from uuid import UUID

        async_db.add(PlayEvent(
            profile_id=profile.id, track_id=UUID(track_id), outcome=outcome,
            played_seconds=1.0, completion_ratio=1.0 if outcome == "completed" else 0.01,
        ))
        await async_db.commit()

    @pytest.mark.asyncio
    async def test_a_pass_plays_every_track_before_any_repeats(self, async_db, client):
        profile, ids = await self._setup(async_db, n=5)
        heard: list[str] = []
        # Each "session" plays only the first track of a fresh draw — the worst case, a listener
        # who taps something new every time. Five sessions must still cover all five tracks.
        for _ in range(5):
            first = self._draw(client, profile)[0]
            heard.append(first)
            await self._play(async_db, profile, first)
        assert sorted(heard) == sorted(ids)

    @pytest.mark.asyncio
    async def test_due_tracks_come_first_and_the_rest_follow(self, async_db, client):
        profile, ids = await self._setup(async_db, n=4)
        await self._play(async_db, profile, ids[0])
        await self._play(async_db, profile, ids[1])
        order = self._draw(client, profile)
        assert sorted(order) == sorted(ids), "every track is still in the queue"
        assert set(order[:2]) == {ids[2], ids[3]}

    @pytest.mark.asyncio
    async def test_a_skip_counts_and_an_error_does_not(self, async_db, client):
        profile, ids = await self._setup(async_db, n=3)
        await self._play(async_db, profile, ids[0], outcome="skipped")
        await self._play(async_db, profile, ids[1], outcome="errored")
        order = self._draw(client, profile)
        assert ids[0] not in order[:2], "a skipped track came up and waits for the next pass"
        assert set(order[:2]) == {ids[1], ids[2]}

    @pytest.mark.asyncio
    async def test_a_finished_pass_starts_again(self, async_db, client):
        profile, ids = await self._setup(async_db, n=2)
        for tid in ids:
            await self._play(async_db, profile, tid)
        order = self._draw(client, profile)
        assert sorted(order) == sorted(ids)
        # The restart moved the pass start past those plays; one new play makes it the only one
        # that has come up.
        await self._play(async_db, profile, ids[0])
        assert self._draw(client, profile)[0] == ids[1]

    @pytest.mark.asyncio
    async def test_start_with_still_honours_the_tapped_track(self, async_db, client):
        profile, ids = await self._setup(async_db, n=4)
        await self._play(async_db, profile, ids[2])
        order = self._draw(client, profile, start_with=ids[2])
        assert order[0] == ids[2]
        assert sorted(order) == sorted(ids)

    @pytest.mark.asyncio
    async def test_library_and_favorites_keep_separate_passes(self, async_db, client):
        profile, ids = await self._setup(async_db, n=2)
        self._draw(client, profile)
        resp = client.get(
            "/api/v1/tracks/ids", params={"shuffle": "true", "rotation": "true"},
            headers={"X-Profile-ID": str(profile.id)},
        )
        assert resp.status_code == 200
        from sqlalchemy import select as sa_select

        from app.db.models import ShufflePass

        scopes = set((await async_db.execute(
            sa_select(ShufflePass.scope).where(ShufflePass.profile_id == profile.id)
        )).scalars())
        assert scopes == {"library", "favorites"}

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "params,needs_profile",
        [
            ({"rotation": "true"}, True),
            ({"rotation": "true", "shuffle": "true", "genre": "Rock"}, True),
            ({"rotation": "true", "shuffle": "true"}, False),
        ],
    )
    async def test_refused_where_there_is_no_pass_to_draw_from(
        self, async_db, client, params, needs_profile
    ):
        profile = await insert_test_profile(async_db, name="Refused")
        await async_db.commit()
        headers = {"X-Profile-ID": str(profile.id)} if needs_profile else {}
        resp = client.get("/api/v1/tracks/ids", params=params, headers=headers)
        assert resp.status_code in (400, 422), resp.text
