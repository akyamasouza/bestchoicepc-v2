"""Ranking runs and component rankings tables.

Revision ID: 0002_ranking_tables
Revises: 0001_catalog_schema
Create Date: 2026-12-11
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_ranking_tables"
down_revision: str | Sequence[str] | None = "0001_catalog_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ranking_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("version", sa.String(40), nullable=False),
        sa.Column("notes", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "component_rankings",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ranking_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("gaming_score", sa.Float(), nullable=False),
        sa.Column("productivity_score", sa.Float(), nullable=False),
        sa.Column("efficiency_score", sa.Float(), nullable=False),
        sa.Column("longevity_score", sa.Float(), nullable=False),
        sa.Column("composite_score", sa.Float(), nullable=False),
        sa.Column("tier", sa.String(4), nullable=False),
        sa.Column("confidence_level", sa.String(20), nullable=False),
        sa.Column("resolution_scores", sa.JSON(), nullable=False),
        sa.Column("breakdown", sa.JSON(), nullable=False),
        sa.UniqueConstraint("run_id", "component_id", name="uq_ranking_run_component"),
    )
    op.create_index("ix_component_rankings_run_id", "component_rankings", ["run_id"])
    op.create_index(
        "ix_component_rankings_component_id", "component_rankings", ["component_id"]
    )
    op.create_index(
        "ix_component_rankings_composite_score", "component_rankings", ["composite_score"]
    )
    op.create_index("ix_component_rankings_tier", "component_rankings", ["tier"])


def downgrade() -> None:
    op.drop_table("component_rankings")
    op.drop_table("ranking_runs")
