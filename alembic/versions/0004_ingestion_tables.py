"""Ingestion raw items, catalog candidates, and job queue tables.

Revision ID: 0004_ingestion_tables
Revises: 0003_market_tables
Create Date: 2026-12-11
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_ingestion_tables"
down_revision: str | Sequence[str] | None = "0003_market_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "raw_ingestion_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source_connector", sa.String(60), nullable=False),
        sa.Column("external_id", sa.String(160), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("parsed_title", sa.String(300), nullable=True),
        sa.Column("parsed_store", sa.String(80), nullable=True),
        sa.Column("parsed_price_pix", sa.Float(), nullable=True),
        sa.Column("parsed_price_card", sa.Float(), nullable=True),
        sa.Column("parsed_url", sa.String(500), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column(
            "matched_component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("source_connector", "external_id", name="uq_raw_source_external_id"),
    )
    op.create_index("ix_raw_ingestion_items_status", "raw_ingestion_items", ["status"])

    op.create_table(
        "catalog_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "raw_item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("raw_ingestion_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("proposed_category", sa.String(30), nullable=False),
        sa.Column("proposed_name", sa.String(300), nullable=False),
        sa.Column("proposed_specs", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending_review"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_catalog_candidates_status", "catalog_candidates", ["status"])

    op.create_table(
        "ingestion_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("job_type", sa.String(60), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("run_after", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ingestion_jobs_status_run_after", "ingestion_jobs", ["status", "run_after"])


def downgrade() -> None:
    op.drop_table("ingestion_jobs")
    op.drop_table("catalog_candidates")
    op.drop_table("raw_ingestion_items")
