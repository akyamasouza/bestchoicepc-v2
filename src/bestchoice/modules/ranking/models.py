from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from bestchoice.core.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class RankingRun(Base):
    __tablename__ = "ranking_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    entries: Mapped[list[ComponentRanking]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class ComponentRanking(Base):
    __tablename__ = "component_rankings"
    __table_args__ = (
        UniqueConstraint("run_id", "component_id", name="uq_ranking_run_component"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ranking_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("components.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    gaming_score: Mapped[float] = mapped_column(Float, nullable=False)
    productivity_score: Mapped[float] = mapped_column(Float, nullable=False)
    efficiency_score: Mapped[float] = mapped_column(Float, nullable=False)
    longevity_score: Mapped[float] = mapped_column(Float, nullable=False)
    composite_score: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    tier: Mapped[str] = mapped_column(String(4), nullable=False, index=True)
    confidence_level: Mapped[str] = mapped_column(String(20), nullable=False)
    resolution_scores: Mapped[dict[str, float]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    run: Mapped[RankingRun] = relationship(back_populates="entries")
