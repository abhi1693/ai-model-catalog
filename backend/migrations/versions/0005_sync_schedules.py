"""Persist independent refresh schedules across restarts and replicas."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "catalog_sources",
        sa.Column(
            "provider_checks",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.create_table(
        "sync_schedules",
        sa.Column("target", sa.String(), primary_key=True),
        sa.Column("interval_seconds", sa.Integer()),
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True)),
        sa.Column("last_result", sa.String()),
        sa.Column("next_run_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("interval_seconds BETWEEN 60 AND 2592000"),
        sa.CheckConstraint("last_result IN ('completed','partial','failed')"),
    )


def downgrade() -> None:
    op.drop_table("sync_schedules")
    op.drop_column("catalog_sources", "provider_checks")
