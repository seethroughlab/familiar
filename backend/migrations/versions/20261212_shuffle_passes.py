"""Where each profile's shuffle pass through a scope began (ADR-0195).

Revision ID: 20261212_shuffle_passes
Revises: 20261114_similar_releases
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers import table_exists

revision: str = "20261212_shuffle_passes"
down_revision: str | None = "20261114_similar_releases"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if not table_exists("shuffle_passes"):
        op.create_table(
            "shuffle_passes",
            sa.Column(
                "profile_id",
                sa.UUID(),
                sa.ForeignKey("profiles.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("scope", sa.String(16), primary_key=True),
            sa.Column(
                "started_at", sa.DateTime(), server_default=sa.func.now(), nullable=False
            ),
        )


def downgrade() -> None:
    if table_exists("shuffle_passes"):
        op.drop_table("shuffle_passes")
