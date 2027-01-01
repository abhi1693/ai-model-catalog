"""Keep the public search index and ready-to-serve files in PostgreSQL."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "publication_window",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("token", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Uuid(), nullable=False),
        sa.Column("policy", sa.LargeBinary(), nullable=False),
        sa.Column("started", sa.DateTime(timezone=True), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("listing_count", sa.Integer(), nullable=False),
        sa.CheckConstraint("id=1 AND started < until AND listing_count > 0"),
    )
    op.create_table(
        "public_listings",
        sa.Column("provider", sa.String(), primary_key=True),
        sa.Column("upstream_id", sa.String(), primary_key=True),
        sa.Column("version", sa.LargeBinary(), nullable=False),
        sa.Column("digest", sa.LargeBinary(), nullable=False),
        sa.Column("original", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("terms", sa.Text(), nullable=False),
        sa.Column("tags", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("model_type", sa.String()),
        sa.Column("model_key", sa.Text(), nullable=False),
        sa.Column("provider_key", sa.Text(), nullable=False),
        sa.Column("input_price", sa.Numeric()),
        sa.Column("output_price", sa.Numeric()),
        sa.Column("priced", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
    )
    op.create_index(
        "public_terms",
        "public_listings",
        ["terms"],
        postgresql_using="gin",
        postgresql_ops={"terms": "gin_trgm_ops"},
    )
    op.create_index("public_tags", "public_listings", ["tags"], postgresql_using="gin")
    op.create_table(
        "publication_files",
        sa.Column("name", sa.String(), primary_key=True),
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("body", sa.LargeBinary(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("publication_files")
    op.drop_table("public_listings")
    op.drop_table("publication_window")
