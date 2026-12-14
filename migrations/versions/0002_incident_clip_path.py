"""Add clip_path column to incidents for short alert video clip attachments.

Additive migration preserving all existing rows.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "incidents" in inspector.get_table_names():
        have = {c["name"] for c in inspector.get_columns("incidents")}
        if "clip_path" not in have:
            op.add_column("incidents", sa.Column("clip_path", sa.String(512), nullable=True))


def downgrade() -> None:
    # Intentionally no-op: never destroy festivalguard data via downgrade.
    pass
