from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from bestchoice.core.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Store(Base):
    __tablename__ = "stores"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(300), nullable=True)

    observations: Mapped[list[PriceObservation]] = relationship(back_populates="store")


class PriceObservation(Base):
    __tablename__ = "price_observations"
    __table_args__ = (
        Index("ix_price_observations_comp_obs", "component_id", "observed_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("components.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    price_pix: Mapped[float | None] = mapped_column(Float, nullable=True)
    price_card: Mapped[float] = mapped_column(Float, nullable=False)
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_connector: Mapped[str] = mapped_column(String(60), nullable=False, default="manual")
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )

    store: Mapped[Store] = relationship(back_populates="observations")


class SkuMarketMetric(Base):
    __tablename__ = "sku_market_metrics"

    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("components.id", ondelete="CASCADE"),
        primary_key=True,
    )
    market_status: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    offer_count_30d: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    offer_count_90d: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    days_since_last_offer: Mapped[int | None] = mapped_column(Integer, nullable=True)
    best_price_now: Mapped[float | None] = mapped_column(Float, nullable=True)
    median_price_30d: Mapped[float | None] = mapped_column(Float, nullable=True)
    p20_price_90d: Mapped[float | None] = mapped_column(Float, nullable=True)
    store_count_30d: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
