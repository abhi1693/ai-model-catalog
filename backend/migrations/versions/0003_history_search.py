"""Index literal substrings of the history provider, upstream ID and model name."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("""CREATE INDEX events_search ON events USING gin (
            lower(provider || '/' || model || ' ' || (current ->> 'name')) gin_trgm_ops
        )""")


def downgrade() -> None:
    # The extension can be shared by other schemas in the same database.
    op.drop_index("events_search", table_name="events")
