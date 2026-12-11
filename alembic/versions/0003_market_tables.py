"""Market stores, price observations, and sku market metrics tables.

Revision ID: 0003_market_tables
Revises: 0002_ranking_tables
Create Date: 2026-12-11
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_market_tables"
down_revision: str | Sequence[str] | None = "0002_ranking_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stores",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("base_url", sa.String(300), nullable=True),
    )
    op.create_index("ix_stores_slug", "stores", ["slug"], unique=True)

    op.create_table(
        "price_observations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("price_pix", sa.Float(), nullable=True),
        sa.Column("price_card", sa.Float(), nullable=False),
        sa.Column("url", sa.String(500), nullable=True),
        sa.Column("source_connector", sa.String(60), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_price_observations_component_id", "price_observations", ["component_id"])
    op.create_index("ix_price_observations_store_id", "price_observations", ["store_id"])
    op.create_index("ix_price_observations_observed_at", "price_observations", ["observed_at"])
    op.create_index(
        "ix_price_observations_comp_obs", "price_observations", ["component_id", "observed_at"]
    )

    op.create_table(
        "sku_market_metrics",
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("market_status", sa.String(20), nullable=False),
        sa.Column("offer_count_30d", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("offer_count_90d", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("days_since_last_offer", sa.Integer(), nullable=True),
        sa.Column("best_price_now", sa.Float(), nullable=True),
        sa.Column("median_price_30d", sa.Float(), nullable=True),
        sa.Column("p20_price_90d", sa.Float(), nullable=True),
        sa.Column("store_count_30d", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sku_market_metrics_market_status", "sku_market_metrics", ["market_status"])


def downgrade() -> None:
    op.drop_table("sku_market_metrics")
    op.drop_table("price_observations")
    op.drop_table("stores")
