"""One song of the day per profile and date (ADR-0197).

Revision ID: 20270101_daily_songs
Revises: 20261228_file_hashes
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers import index_exists, table_exists

revision: str = "20270101_daily_songs"
down_revision: str | None = "20261228_file_hashes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if not table_exists("daily_songs"):
        op.create_table(
            "daily_songs",
            sa.Column(
                "profile_id",
                sa.Uuid(),
                sa.ForeignKey("profiles.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("date", sa.Date(), primary_key=True),
            sa.Column("track_id", sa.Uuid(), sa.ForeignKey("tracks.id", ondelete="SET NULL")),
            sa.Column("title", sa.String(500)),
            sa.Column("artist", sa.String(500)),
            sa.Column("album", sa.String(500)),
            sa.Column("note", sa.String(280)),
            sa.Column("picked_at", sa.DateTime(), nullable=False),
            sa.Column("changed_at", sa.DateTime(), nullable=False),
        )
    if not index_exists("ix_daily_songs_track_id"):
        op.create_index("ix_daily_songs_track_id", "daily_songs", ["track_id"])


def downgrade() -> None:
    if table_exists("daily_songs"):
        op.drop_table("daily_songs")
