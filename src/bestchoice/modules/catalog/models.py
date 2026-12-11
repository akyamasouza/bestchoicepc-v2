from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from bestchoice.core.db import Base
from bestchoice.modules.catalog.enums import ComponentCategory


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Component(Base):
    __tablename__ = "components"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    category: Mapped[ComponentCategory] = mapped_column(
        SqlEnum(
            ComponentCategory,
            name="component_category",
            values_callable=lambda x: [e.value for e in x],
        ),
        nullable=False,
        index=True,
    )
    slug: Mapped[str] = mapped_column(String(200), nullable=False, unique=True, index=True)
    canonical_name: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    brand: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    sku_code: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    release_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    msrp_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    cpu_spec: Mapped[CpuSpec | None] = relationship(
        back_populates="component", uselist=False, cascade="all, delete-orphan"
    )
    gpu_spec: Mapped[GpuSpec | None] = relationship(
        back_populates="component", uselist=False, cascade="all, delete-orphan"
    )
    motherboard_spec: Mapped[MotherboardSpec | None] = relationship(
        back_populates="component", uselist=False, cascade="all, delete-orphan"
    )
    ram_spec: Mapped[RamSpec | None] = relationship(
        back_populates="component", uselist=False, cascade="all, delete-orphan"
    )
    ssd_spec: Mapped[SsdSpec | None] = relationship(
        back_populates="component", uselist=False, cascade="all, delete-orphan"
    )
    psu_spec: Mapped[PsuSpec | None] = relationship(
        back_populates="component", uselist=False, cascade="all, delete-orphan"
    )

    aliases: Mapped[list[ComponentAlias]] = relationship(
        back_populates="component", cascade="all, delete-orphan"
    )
    benchmarks: Mapped[list[BenchmarkMeasurement]] = relationship(
        back_populates="component", cascade="all, delete-orphan"
    )


class CpuSpec(Base):
    __tablename__ = "cpu_specs"

    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("components.id", ondelete="CASCADE"), primary_key=True
    )
    socket: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    cores: Mapped[int | None] = mapped_column(Integer, nullable=True)
    threads: Mapped[int | None] = mapped_column(Integer, nullable=True)
    base_clock_ghz: Mapped[float | None] = mapped_column(Float, nullable=True)
    turbo_clock_ghz: Mapped[float | None] = mapped_column(Float, nullable=True)
    tdp_w: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memory_type_support: Mapped[str | None] = mapped_column(String(30), nullable=True)
    has_3d_vcache: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    integrated_graphics: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    component: Mapped[Component] = relationship(back_populates="cpu_spec")


class GpuSpec(Base):
    __tablename__ = "gpu_specs"

    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("components.id", ondelete="CASCADE"), primary_key=True
    )
    chip_brand: Mapped[str | None] = mapped_column(String(40), nullable=True)
    bus_interface: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pcie_generation: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pcie_lanes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    vram_mb: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    core_clock_mhz: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tdp_w: Mapped[int | None] = mapped_column(Integer, nullable=True)
    supports_dlss: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    supports_fsr: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    has_av1_encoder: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    component: Mapped[Component] = relationship(back_populates="gpu_spec")


class MotherboardSpec(Base):
    __tablename__ = "motherboard_specs"

    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("components.id", ondelete="CASCADE"), primary_key=True
    )
    cpu_brand: Mapped[str | None] = mapped_column(String(30), nullable=True)
    socket: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    chipset: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    form_factor: Mapped[str | None] = mapped_column(String(40), nullable=True)
    memory_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    memory_slots: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    m2_slots: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    pcie_x16_gen: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    vrm_max_tdp_w: Mapped[int] = mapped_column(Integer, nullable=False, default=140)
    wifi: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    bluetooth: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    component: Mapped[Component] = relationship(back_populates="motherboard_spec")


class RamSpec(Base):
    __tablename__ = "ram_specs"

    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("components.id", ondelete="CASCADE"), primary_key=True
    )
    generation: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    form_factor: Mapped[str] = mapped_column(String(20), nullable=False, default="UDIMM")
    capacity_gb: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    module_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    capacity_per_module_gb: Mapped[int] = mapped_column(Integer, nullable=False)
    speed_mts: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    cas_latency: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rgb: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    component: Mapped[Component] = relationship(back_populates="ram_spec")


class SsdSpec(Base):
    __tablename__ = "ssd_specs"

    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("components.id", ondelete="CASCADE"), primary_key=True
    )
    capacity_gb: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    interface: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    is_nvme: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    pcie_gen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    nand_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    has_dram: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    tbw: Mapped[int | None] = mapped_column(Integer, nullable=True)

    component: Mapped[Component] = relationship(back_populates="ssd_spec")


class PsuSpec(Base):
    __tablename__ = "psu_specs"

    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("components.id", ondelete="CASCADE"), primary_key=True
    )
    wattage_w: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    form_factor: Mapped[str | None] = mapped_column(String(30), nullable=True)
    atx_version: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    efficiency_rating: Mapped[str | None] = mapped_column(String(30), nullable=True)
    noise_rating: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quality_tier: Mapped[str | None] = mapped_column(String(10), nullable=True)
    has_12v_2x6: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    component: Mapped[Component] = relationship(back_populates="psu_spec")


class ComponentAlias(Base):
    __tablename__ = "component_aliases"
    __table_args__ = (
        UniqueConstraint("component_id", "normalized_alias", name="uq_component_alias"),
        Index("ix_component_aliases_normalized", "normalized_alias"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("components.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    alias_name: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(300), nullable=False)

    component: Mapped[Component] = relationship(back_populates="aliases")


class BenchmarkMeasurement(Base):
    __tablename__ = "benchmark_measurements"
    __table_args__ = (
        UniqueConstraint(
            "component_id", "source", "metric_name", name="uq_component_benchmark_metric"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    component_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("components.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source: Mapped[str] = mapped_column(String(60), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(80), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    component: Mapped[Component] = relationship(back_populates="benchmarks")
