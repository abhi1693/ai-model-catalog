"""Create the PostgreSQL catalog, source snapshots and change history."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "baseline",
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_price", sa.DateTime(timezone=True), nullable=True),
        sa.Column("digest", sa.LargeBinary(), nullable=False),
        sa.Column("state", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("jsonb_typeof(state) = 'object'"),
        sa.CheckConstraint("octet_length(digest) = 32"),
        sa.PrimaryKeyConstraint("provider", "model"),
    )
    op.create_table(
        "catalog_revision",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Uuid(), nullable=False),
        sa.Column("listing_count", sa.Integer(), nullable=False),
        sa.CheckConstraint("id = 1"),
        sa.CheckConstraint("listing_count > 0"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "corrections",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("upstream_id", sa.String(), nullable=False),
        sa.Column("mode", sa.String(), nullable=False),
        sa.Column("reviewed", sa.Date(), nullable=False),
        sa.Column("expires", sa.Date(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("tariff", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("jsonb_typeof(tariff) = 'object'"),
        sa.CheckConstraint("mode IN ('replace', 'fill_missing')"),
        sa.CheckConstraint("expires > reviewed"),
        sa.CheckConstraint("length(trim(reason)) > 0"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "history_revision",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Uuid(), nullable=False),
        sa.Column("sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("id = 1"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "snapshots",
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("json_typeof(payload) = 'object'"),
        sa.PrimaryKeyConstraint("category", "name"),
    )
    op.create_table(
        "events",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("observed", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("kinds", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column(
            "previous",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("current", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "cardinality(kinds) > 0 AND kinds <@ ARRAY['listed','price','schedule','limits','lifecycle','capabilities','evidence']::text[]"
        ),
        sa.CheckConstraint("jsonb_typeof(current) = 'object'"),
        sa.CheckConstraint("previous IS NOT NULL OR kinds = ARRAY['listed']::text[]"),
        sa.ForeignKeyConstraint(
            ["provider", "model"],
            ["baseline.provider", "baseline.model"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "events_kinds", "events", ["kinds"], unique=False, postgresql_using="gin"
    )
    op.create_index(
        "events_model_cursor", "events", ["provider", "model", "id"], unique=False
    )
    op.create_index("events_observed", "events", ["observed"], unique=False)
    op.create_index(
        "events_provider_cursor", "events", ["provider", "id"], unique=False
    )
    op.create_table(
        "catalog_sources",
        sa.Column("position", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_on", sa.Date(), nullable=True),
        sa.Column("stale", sa.Boolean(), nullable=False),
        sa.CheckConstraint("position >= 0"),
        sa.PrimaryKeyConstraint("position"),
    )
    op.create_index(
        op.f("ix_catalog_sources_url"), "catalog_sources", ["url"], unique=False
    )
    op.create_table(
        "providers",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=True),
        sa.Column("source_id", sa.String(), nullable=True),
        sa.Column("doc", sa.String(), nullable=True),
        sa.Column("env", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("icon_key", sa.String(), nullable=True),
        sa.CheckConstraint("icon_key ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$'"),
        sa.CheckConstraint("length(trim(id)) > 0 AND length(trim(name)) > 0"),
        sa.CheckConstraint("position >= 0"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "models",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("canonical_id", sa.String(), nullable=True),
        sa.Column("local_provider", sa.String(), nullable=True),
        sa.Column("local_upstream_id", sa.String(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("family", sa.String(), nullable=True),
        sa.Column("model_type", sa.String(), nullable=True),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("open_weights", sa.Boolean(), nullable=True),
        sa.Column("license", sa.String(), nullable=True),
        sa.Column("source_url", sa.String(), nullable=True),
        sa.Column("attributes", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("digest", sa.LargeBinary(), nullable=False),
        sa.CheckConstraint(
            "(canonical_id IS NOT NULL AND local_provider IS NULL AND local_upstream_id IS NULL) OR (canonical_id IS NULL AND local_provider IS NOT NULL AND local_upstream_id IS NOT NULL)"
        ),
        sa.CheckConstraint("octet_length(digest) = 32"),
        sa.CheckConstraint(
            "position IS NULL OR (position >= 0 AND canonical_id IS NOT NULL AND name IS NOT NULL)"
        ),
        sa.ForeignKeyConstraint(
            ["local_provider"],
            ["providers.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("canonical_id"),
        sa.UniqueConstraint("local_provider", "local_upstream_id"),
    )
    op.create_table(
        "removed_notices",
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("upstream_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("retirement", sa.Date(), nullable=True),
        sa.Column("replacements", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("notice_source", sa.String(), nullable=True),
        sa.Column("notice_retained", sa.Boolean(), nullable=False),
        sa.Column("notice_last_seen", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sources", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["provider"],
            ["providers.id"],
        ),
        sa.PrimaryKeyConstraint("provider", "upstream_id"),
    )
    op.create_table(
        "listings",
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("upstream_id", sa.String(), nullable=False),
        sa.Column("model_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("digest", sa.LargeBinary(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("provider_name", sa.String(), nullable=True),
        sa.Column("access", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("model_type", sa.String(), nullable=True),
        sa.Column("family", sa.String(), nullable=True),
        sa.Column("context", sa.BigInteger(), nullable=True),
        sa.Column("input_limit", sa.BigInteger(), nullable=True),
        sa.Column("output_limit", sa.BigInteger(), nullable=True),
        sa.Column("open_weights", sa.Boolean(), nullable=True),
        sa.Column("has_rates", sa.Boolean(), nullable=False),
        sa.Column("input_price", sa.Numeric(), nullable=True),
        sa.Column("output_price", sa.Numeric(), nullable=True),
        sa.Column("inputs", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("outputs", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column(
            "capabilities", postgresql.JSON(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("parameters", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("metadata_source", sa.String(), nullable=True),
        sa.Column("price_source", sa.String(), nullable=True),
        sa.Column("notice_source", sa.String(), nullable=True),
        sa.Column("retirement", sa.Date(), nullable=True),
        sa.Column("replacements", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("attributes", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("access IN ('api','oauth_plan')"),
        sa.CheckConstraint(
            "status IN ('active','preview','deprecated','retired','missing')"
        ),
        sa.CheckConstraint("(input_price IS NULL) = (output_price IS NULL)"),
        sa.CheckConstraint("context > 0 AND input_limit > 0 AND output_limit > 0"),
        sa.CheckConstraint("input_price >= 0 AND output_price >= 0"),
        sa.CheckConstraint("length(trim(upstream_id)) > 0 AND length(trim(name)) > 0"),
        sa.CheckConstraint("octet_length(digest) = 32"),
        sa.CheckConstraint("position >= 0"),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["models.id"],
        ),
        sa.ForeignKeyConstraint(
            ["provider"],
            ["providers.id"],
        ),
        sa.PrimaryKeyConstraint("provider", "upstream_id"),
    )
    op.create_index(
        "listings_access_type_status",
        "listings",
        ["access", "model_type", "status"],
        unique=False,
    )
    op.create_index(
        "listings_model_provider", "listings", ["model_id", "provider"], unique=False
    )
    op.create_index(
        "listings_retirement",
        "listings",
        ["retirement"],
        unique=False,
        postgresql_where=sa.text("retirement IS NOT NULL"),
    )
    op.create_table(
        "listing_rates",
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("upstream_id", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("modality", sa.String(), nullable=False),
        sa.Column("direction", sa.String(), nullable=False),
        sa.Column("unit", sa.String(), nullable=False),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("price", sa.Numeric(), nullable=False),
        sa.Column("attributes", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint("position >= 0 AND quantity > 0 AND price >= 0"),
        sa.ForeignKeyConstraint(
            ["provider", "upstream_id"],
            ["listings.provider", "listings.upstream_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("provider", "upstream_id", "position"),
        sa.UniqueConstraint("provider", "upstream_id", "modality", "direction", "unit"),
    )
    op.create_table(
        "listing_routes",
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("upstream_id", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("route_id", sa.String(), nullable=False),
        sa.Column("region", sa.String(), nullable=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("context", sa.BigInteger(), nullable=True),
        sa.Column("output_limit", sa.BigInteger(), nullable=True),
        sa.Column("skus", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "tariff",
            postgresql.JSON(none_as_null=True, astext_type=sa.Text()),
            nullable=True,
        ),
        sa.CheckConstraint("position >= 0 AND context > 0 AND output_limit > 0"),
        sa.ForeignKeyConstraint(
            ["provider", "upstream_id"],
            ["listings.provider", "listings.upstream_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("provider", "upstream_id", "position"),
    )
    op.create_index(
        "listing_routes_region", "listing_routes", ["region", "provider"], unique=False
    )
    op.create_table(
        "route_rates",
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("upstream_id", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("modality", sa.String(), nullable=False),
        sa.Column("direction", sa.String(), nullable=False),
        sa.Column("unit", sa.String(), nullable=False),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("price", sa.Numeric(), nullable=False),
        sa.Column("attributes", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("route_position", sa.Integer(), nullable=False),
        sa.CheckConstraint("position >= 0 AND quantity > 0 AND price >= 0"),
        sa.ForeignKeyConstraint(
            ["provider", "upstream_id", "route_position"],
            [
                "listing_routes.provider",
                "listing_routes.upstream_id",
                "listing_routes.position",
            ],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "provider", "upstream_id", "position", "route_position"
        ),
        sa.UniqueConstraint(
            "provider", "upstream_id", "route_position", "modality", "direction", "unit"
        ),
    )
    op.execute("""
        CREATE FUNCTION invalidate_provider_icon() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          UPDATE catalog_revision SET revision=gen_random_uuid() WHERE id=1;
          UPDATE history_revision SET revision=gen_random_uuid() WHERE id=1;
          RETURN NULL;
        END;
        $$;
        CREATE TRIGGER invalidate_provider_icon AFTER UPDATE OF icon_key ON providers
        FOR EACH STATEMENT EXECUTE FUNCTION invalidate_provider_icon();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER invalidate_provider_icon ON providers")
    op.execute("DROP FUNCTION invalidate_provider_icon()")
    op.drop_table("route_rates")
    op.drop_table("listing_routes")
    op.drop_table("listing_rates")
    op.drop_table("listings")
    op.drop_table("removed_notices")
    op.drop_table("models")
    op.drop_table("providers")
    op.drop_table("catalog_sources")
    op.drop_table("events")
    op.drop_table("snapshots")
    op.drop_table("history_revision")
    op.drop_table("corrections")
    op.drop_table("catalog_revision")
    op.drop_table("baseline")
