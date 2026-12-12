"""A plain shuffle that plays everything before repeating (ADR-0195).

Every queue a client shuffles for itself is a fresh permutation, so across sessions a shuffle
samples with replacement and about a fifth of a collection never comes up. The play log every
client already sends says which tracks have come up; this orders a scope so those that have not,
since the current pass began, come first.
"""

import random
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import Select, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PlayEvent, ShufflePass

RotationScope = Literal["library", "favorites"]

# ADR-0195 point 2 and ADR-0004 point 6: a playback failure says nothing about the listener, so a
# track that errored has not come up. Every other outcome — a skip included — has.
_NOT_COME_UP = "errored"

# A profile's first pass begins before any play, so the history already in the log counts: a
# listener who has heard 80% of their favourites starts on the other 20%, rather than on a pass
# that pretends nothing has been played (ADR-0195 point 3).
_FIRST_PASS_START = datetime(1970, 1, 1)


async def rotation_order(
    db: AsyncSession,
    *,
    profile_id: UUID,
    scope: RotationScope,
    scope_ids: Select,
) -> list[str]:
    """The scope's track ids: those due this pass first, shuffled, then the rest, shuffled.

    `scope_ids` selects the ids in the scope (one column). When nothing in it is due, the pass is
    over: it restarts now and everything is due again.

    The caller commits; the pass row is written in its transaction.
    """
    await db.execute(
        insert(ShufflePass)
        .values(profile_id=profile_id, scope=scope, started_at=_FIRST_PASS_START)
        .on_conflict_do_nothing(index_elements=["profile_id", "scope"])
    )
    pass_started = await db.scalar(
        select(ShufflePass.started_at).where(
            ShufflePass.profile_id == profile_id, ShufflePass.scope == scope
        )
    )

    scope_sq = scope_ids.subquery()
    all_ids = [str(row[0]) for row in (await db.execute(select(scope_sq.c[0]))).all()]
    came_up = {
        str(row[0])
        for row in (
            await db.execute(
                select(PlayEvent.track_id)
                .where(
                    PlayEvent.profile_id == profile_id,
                    PlayEvent.started_at >= pass_started,
                    PlayEvent.outcome != _NOT_COME_UP,
                    PlayEvent.track_id.in_(select(scope_sq.c[0])),
                )
                .distinct()
            )
        ).all()
    }

    due = [tid for tid in all_ids if tid not in came_up]
    rest = [tid for tid in all_ids if tid in came_up]
    if not due and all_ids:
        # The pass is complete. `now()` is the transaction's clock, the one `play_events.started_at`
        # is written with, so a play recorded after this commit falls inside the new pass.
        await db.execute(
            update(ShufflePass)
            .where(ShufflePass.profile_id == profile_id, ShufflePass.scope == scope)
            .values(started_at=func.now())
        )
        due, rest = rest, []

    random.shuffle(due)
    random.shuffle(rest)
    return due + rest
