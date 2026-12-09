"""Baseline schema from SQLAlchemy models (additive, preserves existing data).

Safe to run against the pre-Alembic SQLite database: missing tables are
created, missing columns are added, no existing row is modified or dropped.
Downgrade is intentionally a no-op for data safety.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())
    from db.models import Base

    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            table.create(bind)
            continue
        have = {c["name"] for c in inspector.get_columns(table.name)}
        for col in table.columns:
            if col.name not in have:
                op.add_column(
                    table.name,
                    sa.Column(col.name, col.type, nullable=col.nullable),
                )


def downgrade() -> None:
    # Intentionally no-op: never destroy festivalguard data via downgrade.
    pass
