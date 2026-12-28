"""Full hashes of duplicate files, remembered between library scans.

Revision ID: 20261228_file_hashes
Revises: 20261212_shuffle_passes
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from migrations.helpers import table_exists

revision: str = "20261228_file_hashes"
down_revision: str | None = "20261212_shuffle_passes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if not table_exists("file_hashes"):
        op.create_table(
            "file_hashes",
            sa.Column("file_path", sa.String(1000), primary_key=True),
            sa.Column("file_hash", sa.String(64), nullable=False),
            sa.Column("full_hash", sa.String(64), nullable=False),
            sa.Column("file_size", sa.BigInteger(), nullable=False),
            sa.Column("file_mtime", sa.Float(), nullable=False),
        )


def downgrade() -> None:
    if table_exists("file_hashes"):
        op.drop_table("file_hashes")
