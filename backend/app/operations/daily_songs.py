"""The song of the day: one pick per profile and calendar date (ADR-0197).

A date here is the listener's own, sent by the client, and never derived from a timestamp after the
fact: travelling must not move a past pick to another day.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DailySong, Track
from app.operations.errors import DailySongNotFound, DateNotOpen, TrackNotFound
from app.utils.time import to_naive_utc, utcnow

NOTE_MAX_LENGTH = 280

_DAY = timedelta(days=1)


@dataclass(frozen=True)
class Streaks:
    current: int
    longest: int


def local_date(moment: datetime, tz: ZoneInfo) -> date:
    """The calendar date in `tz` at a naive-UTC `moment`."""
    return moment.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).date()


def streaks(dates: Iterable[date], today: date) -> Streaks:
    """Runs of consecutive picked dates (point 5).

    The current run may end yesterday: today is not missed until it is over. It may also end
    tomorrow, for a listener who picked in Tokyo and has since landed in Los Angeles.
    """
    longest = run = 0
    previous: date | None = None
    for day in sorted(set(dates)):
        run = run + 1 if previous is not None and day - previous == _DAY else 1
        longest = max(longest, run)
        previous = day
    alive = previous is not None and previous >= today - _DAY
    return Streaks(current=run if alive else 0, longest=longest)


async def all_dates(db: AsyncSession, profile_id: UUID) -> list[date]:
    return list(
        (await db.execute(select(DailySong.date).where(DailySong.profile_id == profile_id))).scalars()
    )


async def in_range(
    db: AsyncSession, profile_id: UUID, start: date, end: date
) -> list[tuple[DailySong, Track | None]]:
    """Picks from `start` to `end` inclusive, oldest first, each with its track if it still exists."""
    rows = await db.execute(
        select(DailySong, Track)
        .outerjoin(Track, DailySong.track_id == Track.id)
        .where(
            DailySong.profile_id == profile_id, DailySong.date >= start, DailySong.date <= end
        )
        .order_by(DailySong.date)
    )
    return [(song, track) for song, track in rows.all()]


async def _get(
    db: AsyncSession, profile_id: UUID, day: date
) -> tuple[DailySong, Track | None] | None:
    row = (
        await db.execute(
            select(DailySong, Track)
            .outerjoin(Track, DailySong.track_id == Track.id)
            .where(DailySong.profile_id == profile_id, DailySong.date == day)
            .execution_options(populate_existing=True)
        )
    ).one_or_none()
    return (row[0], row[1]) if row else None


async def pick(
    db: AsyncSession,
    profile_id: UUID,
    day: date,
    *,
    track_id: UUID | None,
    note: str | None,
    at: datetime,
    tz: ZoneInfo,
) -> tuple[DailySong, Track | None]:
    """Set the song and note for `day`, as the listener did at `at`.

    `track_id` of None keeps the song already picked, which is how the note of a day whose track
    has left the library is still edited.

    Judged by `at`, not by arrival, so a pick made offline counts when it reaches the server days
    later (point 4). Changing the song needs `day` to have been today or yesterday then; the note
    can change at any time. A change older than the one stored is ignored, so two devices settle on
    the later one whichever order they arrive in (point 7).
    """
    at = to_naive_utc(at) or utcnow()
    if at > utcnow() + _DAY:
        raise DateNotOpen(day)

    found = await _get(db, profile_id, day)
    existing = found[0] if found else None

    if track_id is None:
        if existing is None:
            raise DailySongNotFound(day)
        song = {
            "track_id": existing.track_id,
            "title": existing.title,
            "artist": existing.artist,
            "album": existing.album,
            "picked_at": existing.picked_at,
        }
    elif existing is not None and existing.track_id == track_id:
        song = {
            "track_id": track_id,
            "title": existing.title,
            "artist": existing.artist,
            "album": existing.album,
            "picked_at": existing.picked_at,
        }
    else:
        picked_on = local_date(at, tz)
        if day not in (picked_on, picked_on - _DAY):
            raise DateNotOpen(day)
        track = await db.get(Track, track_id)
        if track is None:
            raise TrackNotFound(track_id)
        song = {
            "track_id": track.id,
            "title": track.title,
            "artist": track.artist,
            "album": track.album,
            "picked_at": at,
        }

    values = {**song, "note": (note or "").strip() or None, "changed_at": at}
    statement = insert(DailySong).values(profile_id=profile_id, date=day, **values)
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=[DailySong.profile_id, DailySong.date],
            set_=values,
            where=DailySong.changed_at <= statement.excluded.changed_at,
        )
    )
    await db.commit()
    stored = await _get(db, profile_id, day)
    if stored is None:  # deleted by another device between the write and the read
        raise DailySongNotFound(day)
    return stored


async def remove(db: AsyncSession, profile_id: UUID, day: date) -> None:
    """Forget the pick for `day`. None there: nothing changes."""
    await db.execute(
        delete(DailySong).where(DailySong.profile_id == profile_id, DailySong.date == day)
    )
    await db.commit()
