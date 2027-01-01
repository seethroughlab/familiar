"""The song of the day: one pick per profile and date (ADR-0197)."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.api.routes.pending_review import _transfer_user_data
from app.db.models import DailySong, PlayEvent, ProfileFavorite
from app.operations import daily_songs as ops
from app.operations.errors import DailySongNotFound, DateNotOpen
from app.services.export_import.profile import ExportImportService, ImportService
from tests.conftest import make_profile_headers
from tests.factories import insert_test_profile, insert_test_track

UTC = ZoneInfo("UTC")
TODAY = date(2027, 3, 10)
NOON = datetime(2027, 3, 10, 12)


@pytest.fixture
def at_noon(monkeypatch):
    """The server's clock, fixed, so "today" does not depend on when the suite runs."""
    monkeypatch.setattr(ops, "utcnow", lambda: NOON)
    monkeypatch.setattr("app.api.routes.daily_songs.utcnow", lambda: NOON)


async def _pick(db, profile, day, track=None, *, at=NOON, note=None, tz=UTC):
    return await ops.pick(
        db, profile.id, day, track_id=track.id if track else None, note=note, at=at, tz=tz
    )


# ── Streaks (point 5) ──────────────────────────────────────────────────


def _days(*ago):
    return [TODAY - timedelta(days=n) for n in ago]


@pytest.mark.parametrize(
    ("dates", "current", "longest"),
    [
        ([], 0, 0),
        (_days(0), 1, 1),
        (_days(0, 1, 2), 3, 3),
        # Today is not missed until it is over.
        (_days(1, 2), 2, 2),
        (_days(2, 3, 4), 0, 3),
        # A gap ends a run, and the longest is remembered.
        (_days(0, 2, 3, 4, 5), 1, 4),
        # Picked in Tokyo, now in Los Angeles: the pick is dated tomorrow.
        (_days(-1, 0, 1), 3, 3),
    ],
)
def test_streaks(dates, current, longest):
    assert ops.streaks(dates, TODAY) == ops.Streaks(current=current, longest=longest)


def test_a_date_is_the_listeners_own():
    evening = datetime(2027, 3, 10, 2)  # 02:00 UTC
    assert ops.local_date(evening, ZoneInfo("America/New_York")) == date(2027, 3, 9)
    assert ops.local_date(evening, ZoneInfo("Asia/Tokyo")) == date(2027, 3, 10)


# ── Picking (points 1, 4, 7) ───────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(("ago", "allowed"), [(0, True), (1, True), (2, False), (-1, False)])
async def test_only_today_and_yesterday_can_be_picked(async_db, at_noon, ago, allowed):
    profile = await insert_test_profile(async_db)
    track = await insert_test_track(async_db)
    day = TODAY - timedelta(days=ago)
    if allowed:
        song, _ = await _pick(async_db, profile, day, track)
        assert song.date == day
    else:
        with pytest.raises(DateNotOpen):
            await _pick(async_db, profile, day, track)


@pytest.mark.asyncio
async def test_an_offline_pick_is_judged_by_when_it_was_made(async_db, at_noon):
    """It reaches the server five days late and still counts for its own day."""
    profile = await insert_test_profile(async_db)
    track = await insert_test_track(async_db)
    day = TODAY - timedelta(days=5)
    song, _ = await _pick(async_db, profile, day, track, at=NOON - timedelta(days=5))
    assert song.date == day


@pytest.mark.asyncio
async def test_a_clock_far_in_the_future_is_refused(async_db, at_noon):
    profile = await insert_test_profile(async_db)
    track = await insert_test_track(async_db)
    ahead = timedelta(days=30)
    with pytest.raises(DateNotOpen):
        await _pick(async_db, profile, TODAY + ahead, track, at=NOON + ahead)


@pytest.mark.asyncio
async def test_the_same_song_may_be_picked_on_two_days(async_db, at_noon):
    profile = await insert_test_profile(async_db)
    track = await insert_test_track(async_db)
    await _pick(async_db, profile, TODAY, track)
    await _pick(async_db, profile, TODAY - timedelta(days=1), track)
    assert len(await ops.all_dates(async_db, profile.id)) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("later_arrives_first", [True, False])
async def test_the_later_pick_stands_whichever_arrives_first(
    async_db, at_noon, later_arrives_first
):
    profile = await insert_test_profile(async_db)
    early = await insert_test_track(async_db, title="Early")
    late = await insert_test_track(async_db, title="Late")
    picks = [(early, NOON - timedelta(hours=2)), (late, NOON - timedelta(hours=1))]
    for track, at in reversed(picks) if later_arrives_first else picks:
        song, _ = await _pick(async_db, profile, TODAY, track, at=at)
    assert song.title == "Late"


@pytest.mark.asyncio
async def test_an_old_note_can_be_edited_without_moving_the_pick(async_db, at_noon):
    profile = await insert_test_profile(async_db)
    track = await insert_test_track(async_db)
    day, then = TODAY - timedelta(days=40), NOON - timedelta(days=40)
    await _pick(async_db, profile, day, track, at=then, note="first")

    song, _ = await _pick(async_db, profile, day, note="  second  ")

    assert (song.note, song.track_id, song.picked_at) == ("second", track.id, then)
    other = await insert_test_track(async_db)
    with pytest.raises(DateNotOpen):
        await _pick(async_db, profile, day, other)


@pytest.mark.asyncio
async def test_a_note_needs_a_pick(async_db, at_noon):
    profile = await insert_test_profile(async_db)
    with pytest.raises(DailySongNotFound):
        await _pick(async_db, profile, TODAY, note="nothing here")


@pytest.mark.asyncio
async def test_a_pick_is_not_a_taste_signal(async_db, at_noon):
    """Point 11: no favourite, no play."""
    profile = await insert_test_profile(async_db)
    await _pick(async_db, profile, TODAY, await insert_test_track(async_db))
    for model in (ProfileFavorite, PlayEvent):
        assert (await async_db.execute(select(model))).first() is None


# ── A pick outlives its track (point 3) ────────────────────────────────


@pytest.mark.asyncio
async def test_deleting_the_track_keeps_the_day_and_its_words(async_db, at_noon):
    profile = await insert_test_profile(async_db)
    track = await insert_test_track(async_db, title="Gone", artist="Someone", album="Away")
    await _pick(async_db, profile, TODAY, track, note="still here")
    await async_db.delete(track)
    await async_db.commit()
    await async_db.refresh(profile)

    [(song, found)] = await ops.in_range(async_db, profile.id, TODAY, TODAY)

    assert found is None
    assert (song.title, song.artist, song.album, song.note) == ("Gone", "Someone", "Away", "still here")
    edited, _ = await _pick(async_db, profile, TODAY, note="edited")
    assert (edited.title, edited.note) == ("Gone", "edited")


@pytest.mark.asyncio
async def test_replacing_a_track_moves_its_picks_to_the_new_one(async_db, at_noon):
    profile = await insert_test_profile(async_db)
    old = await insert_test_track(async_db)
    new = await insert_test_track(async_db)
    await _pick(async_db, profile, TODAY, old)

    await _transfer_user_data(async_db, old.id, new.id)
    await async_db.commit()

    song = await async_db.get(DailySong, (profile.id, TODAY), populate_existing=True)
    assert song.track_id == new.id


# ── Export and import (point 12) ───────────────────────────────────────


@pytest.mark.asyncio
async def test_picks_survive_an_export_and_import(async_db, at_noon):
    """Including one whose track the other library does not have."""
    mine = await insert_test_profile(async_db, name="Mine")
    theirs = await insert_test_profile(async_db, name="Theirs")
    kept = await insert_test_track(async_db, title="Kept")
    gone = await insert_test_track(async_db, title="Gone")
    yesterday = TODAY - timedelta(days=1)
    await _pick(async_db, mine, TODAY, kept, note="a note")
    await _pick(async_db, mine, yesterday, gone)
    await async_db.delete(gone)
    await async_db.commit()

    data = await ExportImportService(async_db).export_profile(mine)
    importer = ImportService(async_db)
    session_id, preview = await importer.preview_import(data)
    assert preview["summary"]["daily_songs_count"] == 2
    result = await importer.execute_import(session_id, theirs)
    assert result["results"]["daily_songs"] == {"imported": 2, "skipped": 0, "errors": []}

    first, second = await ops.in_range(async_db, theirs.id, yesterday, TODAY)
    assert (first[0].title, first[1]) == ("Gone", None)
    assert (second[1].id, second[0].note, second[0].picked_at) == (kept.id, "a note", NOON)

    # Importing the same file again changes nothing.
    session_id, _ = await importer.preview_import(data)
    again = await importer.execute_import(session_id, theirs)
    assert again["results"]["daily_songs"] == {"imported": 0, "skipped": 2, "errors": []}


# ── The API ────────────────────────────────────────────────────────────


URL = "/api/v1/daily-songs"


@pytest.mark.asyncio
async def test_pick_list_and_delete_over_http(client, async_db, at_noon):
    profile = await insert_test_profile(async_db)
    other = await insert_test_profile(async_db, name="Other")
    track = await insert_test_track(async_db, title="Today's Song")
    await async_db.commit()
    headers = make_profile_headers({"id": profile.id})
    body = {"track_id": str(track.id), "note": "why", "picked_at": "2027-03-10T12:00:00Z", "tz": "UTC"}

    for _ in range(2):  # a retried offline pick is harmless
        put = client.put(f"{URL}/2027-03-10", json=body, headers=headers)
        assert put.status_code == 200, put.text
    assert put.json()["date"] == "2027-03-10"
    assert put.json()["picked_at"] == "2027-03-10T12:00:00Z"
    assert put.json()["track"]["id"] == str(track.id)

    listed = client.get(URL, headers=headers).json()
    assert [s["title"] for s in listed["songs"]] == ["Today's Song"]
    assert (listed["today"], listed["current_streak"], listed["longest_streak"]) == ("2027-03-10", 1, 1)
    theirs = client.get(URL, headers=make_profile_headers({"id": other.id})).json()
    assert (theirs["songs"], theirs["current_streak"]) == ([], 0)

    for _ in range(2):
        gone = client.delete(f"{URL}/2027-03-10", headers=headers)
        assert gone.status_code == 204
    assert client.get(URL, headers=headers).json()["songs"] == []


@pytest.mark.asyncio
async def test_what_the_api_refuses(client, async_db, at_noon):
    profile = await insert_test_profile(async_db)
    track = await insert_test_track(async_db)
    await async_db.commit()
    headers = make_profile_headers({"id": profile.id})
    good = {"track_id": str(track.id), "picked_at": "2027-03-10T12:00:00Z"}

    def put(day, **changes):
        response = client.put(f"{URL}/{day}", json={**good, **changes}, headers=headers)
        return response.status_code

    assert put("2027-03-08") == 400
    assert put("2027-03-10", tz="Mars/Olympus") == 400
    assert put("2027-03-10", note="x" * 281) == 422
    assert put("2027-03-10", picked_at="2027-03-10T12:00:00") == 422  # no offset
    assert put("2027-03-10", track_id="00000000-0000-0000-0000-000000000000") == 404
    assert put("2027-03-10", track_id=None) == 404

    def get(query):
        return client.get(f"{URL}?{query}", headers=headers).status_code

    assert get("from=2027-03-02&to=2027-03-01") == 400
    assert get("from=2020-01-01&to=2027-03-01") == 400
    assert get("tz=Mars/Olympus") == 400


@pytest.mark.asyncio
async def test_today_is_read_in_the_listeners_zone(client, async_db, monkeypatch):
    monkeypatch.setattr("app.api.routes.daily_songs.utcnow", lambda: datetime(2027, 3, 1, 2))
    profile = await insert_test_profile(async_db)
    await async_db.commit()
    response = client.get(f"{URL}?tz=America/New_York", headers=make_profile_headers({"id": profile.id}))
    assert response.json()["today"] == "2027-02-28"

