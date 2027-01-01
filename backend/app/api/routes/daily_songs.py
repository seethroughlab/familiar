"""The song of the day: picks, calendar and streaks (ADR-0197)."""

from datetime import date as Date
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Path, Query, status
from pydantic import AwareDatetime, BaseModel, Field

from app.api.deps import DbSession, RequiredProfile
from app.api.exceptions import NotFoundError, TrackNotFoundError, ValidationError
from app.api.schemas.common import UTCDateTime
from app.api.schemas.tracks import TrackResponse
from app.db.models import DailySong, Track
from app.operations import daily_songs as ops
from app.operations.errors import DailySongNotFound, DateNotOpen, TrackNotFound
from app.utils.time import utcnow

router = APIRouter(prefix="/daily-songs", tags=["daily-songs"])

#: A year's calendar and some slack. A client pages by month.
MAX_RANGE_DAYS = 400


class DailySongResponse(BaseModel):
    """One day's pick.

    `title`, `artist` and `album` are the track's current tags, or what they were when it was picked
    if it has since left the library. Then `track` is null: the day still counts, and cannot be played.
    """

    date: Date
    title: str | None
    artist: str | None
    album: str | None
    note: str | None
    picked_at: UTCDateTime
    track: TrackResponse | None


class DailySongsResponse(BaseModel):
    """The picks in a range, and the streaks over every pick."""

    songs: list[DailySongResponse]
    # Today in the `tz` asked for, so a client and its server cannot disagree about which day it is.
    today: Date
    # Consecutive days ending today, or yesterday while today has no pick yet.
    current_streak: int
    longest_streak: int


class DailySongUpdate(BaseModel):
    """A day's song and note, as the listener set them at `picked_at`."""

    track_id: UUID | None = Field(
        None, description="The song. Omit to keep the one already picked and change only the note."
    )
    note: str | None = Field(None, max_length=ops.NOTE_MAX_LENGTH)
    picked_at: AwareDatetime = Field(
        description="When the listener did this, which may be well before it is sent."
    )
    tz: str = Field("UTC", description="IANA time zone the listener was in then.")


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValidationError(f"Unknown time zone: {name}") from exc


def _response(song: DailySong, track: Track | None) -> DailySongResponse:
    shown = track or song
    return DailySongResponse(
        date=song.date,
        title=shown.title,
        artist=shown.artist,
        album=shown.album,
        note=song.note,
        picked_at=song.picked_at,
        track=TrackResponse.model_validate(track, from_attributes=True) if track else None,
    )


@router.get("", response_model=DailySongsResponse)
async def list_daily_songs(
    db: DbSession,
    profile: RequiredProfile,
    start: Date | None = Query(
        None, alias="from", description="First date. Defaults to the first of `to`'s month."
    ),
    end: Date | None = Query(None, alias="to", description="Last date, included. Defaults to today."),
    tz: str = Query("UTC", description="IANA time zone that decides which day is today"),
) -> DailySongsResponse:
    """The current profile's songs of the day in a range, oldest first, with its streaks."""
    today = ops.local_date(utcnow(), _zone(tz))
    end = end or today
    start = start or end.replace(day=1)
    if start > end:
        raise ValidationError("`from` is after `to`")
    if end - start > timedelta(days=MAX_RANGE_DAYS):
        raise ValidationError(f"Ask for at most {MAX_RANGE_DAYS} days at a time")

    runs = ops.streaks(await ops.all_dates(db, profile.id), today)
    return DailySongsResponse(
        songs=[_response(song, track) for song, track in await ops.in_range(db, profile.id, start, end)],
        today=today,
        current_streak=runs.current,
        longest_streak=runs.longest,
    )


@router.put("/{date}", response_model=DailySongResponse)
async def put_daily_song(
    update: DailySongUpdate,
    db: DbSession,
    profile: RequiredProfile,
    day: Date = Path(alias="date"),
) -> DailySongResponse:
    """Pick the song for a date, or change its note.

    A song can be picked for the day it was in `tz` at `picked_at`, or the day before. Safe to repeat.
    When two devices set the same date the later `picked_at` stands, so what comes back may be the
    other device's pick.
    """
    picked_at: datetime = update.picked_at
    try:
        song, track = await ops.pick(
            db,
            profile.id,
            day,
            track_id=update.track_id,
            note=update.note,
            at=picked_at,
            tz=_zone(update.tz),
        )
    except TrackNotFound:
        raise TrackNotFoundError() from None
    except DailySongNotFound:
        raise NotFoundError("No song was picked for that day") from None
    except DateNotOpen:
        raise ValidationError("A song can be picked only for today or yesterday") from None
    return _response(song, track)


@router.delete("/{date}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_daily_song(
    db: DbSession, profile: RequiredProfile, day: Date = Path(alias="date")
) -> None:
    """Remove the pick for a date. Succeeds when there is none."""
    await ops.remove(db, profile.id, day)
