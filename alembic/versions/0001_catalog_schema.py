"""Initial catalog schema with pg_trgm support.

Revision ID: 0001_catalog_schema
Revises:
Create Date: 2026-12-11
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_catalog_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    category_enum = sa.Enum(
        "cpu",
        "gpu",
        "motherboard",
        "ram",
        "ssd",
        "psu",
        name="component_category",
    )

    op.create_table(
        "components",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("category", category_enum, nullable=False),
        sa.Column("slug", sa.String(200), nullable=False, unique=True),
        sa.Column("canonical_name", sa.String(300), nullable=False),
        sa.Column("brand", sa.String(100), nullable=True),
        sa.Column("sku_code", sa.String(120), nullable=True),
        sa.Column("release_year", sa.Integer(), nullable=True),
        sa.Column("msrp_usd", sa.Float(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_components_category", "components", ["category"])
    op.create_index("ix_components_slug", "components", ["slug"], unique=True)
    op.create_index("ix_components_canonical_name", "components", ["canonical_name"])
    op.create_index("ix_components_brand", "components", ["brand"])
    op.create_index("ix_components_sku_code", "components", ["sku_code"])

    op.create_table(
        "cpu_specs",
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("socket", sa.String(40), nullable=False),
        sa.Column("cores", sa.Integer(), nullable=True),
        sa.Column("threads", sa.Integer(), nullable=True),
        sa.Column("base_clock_ghz", sa.Float(), nullable=True),
        sa.Column("turbo_clock_ghz", sa.Float(), nullable=True),
        sa.Column("tdp_w", sa.Integer(), nullable=True),
        sa.Column("memory_type_support", sa.String(30), nullable=True),
        sa.Column("has_3d_vcache", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("integrated_graphics", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_cpu_specs_socket", "cpu_specs", ["socket"])

    op.create_table(
        "gpu_specs",
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("chip_brand", sa.String(40), nullable=True),
        sa.Column("bus_interface", sa.String(40), nullable=True),
        sa.Column("pcie_generation", sa.Integer(), nullable=True),
        sa.Column("pcie_lanes", sa.Integer(), nullable=True),
        sa.Column("vram_mb", sa.Integer(), nullable=True),
        sa.Column("core_clock_mhz", sa.Integer(), nullable=True),
        sa.Column("tdp_w", sa.Integer(), nullable=True),
        sa.Column("supports_dlss", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("supports_fsr", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("has_av1_encoder", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_gpu_specs_vram_mb", "gpu_specs", ["vram_mb"])

    op.create_table(
        "motherboard_specs",
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("cpu_brand", sa.String(30), nullable=True),
        sa.Column("socket", sa.String(40), nullable=False),
        sa.Column("chipset", sa.String(40), nullable=True),
        sa.Column("form_factor", sa.String(40), nullable=True),
        sa.Column("memory_type", sa.String(20), nullable=False),
        sa.Column("memory_slots", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("m2_slots", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("pcie_x16_gen", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("vrm_max_tdp_w", sa.Integer(), nullable=False, server_default="140"),
        sa.Column("wifi", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("bluetooth", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_motherboard_specs_socket", "motherboard_specs", ["socket"])
    op.create_index("ix_motherboard_specs_chipset", "motherboard_specs", ["chipset"])
    op.create_index("ix_motherboard_specs_memory_type", "motherboard_specs", ["memory_type"])

    op.create_table(
        "ram_specs",
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("generation", sa.String(20), nullable=False),
        sa.Column("form_factor", sa.String(20), nullable=False, server_default="UDIMM"),
        sa.Column("capacity_gb", sa.Integer(), nullable=False),
        sa.Column("module_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("capacity_per_module_gb", sa.Integer(), nullable=False),
        sa.Column("speed_mts", sa.Integer(), nullable=False),
        sa.Column("cas_latency", sa.Integer(), nullable=True),
        sa.Column("rgb", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_ram_specs_generation", "ram_specs", ["generation"])
    op.create_index("ix_ram_specs_capacity_gb", "ram_specs", ["capacity_gb"])
    op.create_index("ix_ram_specs_speed_mts", "ram_specs", ["speed_mts"])

    op.create_table(
        "ssd_specs",
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("capacity_gb", sa.Integer(), nullable=False),
        sa.Column("interface", sa.String(40), nullable=False),
        sa.Column("is_nvme", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("pcie_gen", sa.Integer(), nullable=True),
        sa.Column("nand_type", sa.String(20), nullable=True),
        sa.Column("has_dram", sa.Boolean(), nullable=True),
        sa.Column("tbw", sa.Integer(), nullable=True),
    )
    op.create_index("ix_ssd_specs_capacity_gb", "ssd_specs", ["capacity_gb"])
    op.create_index("ix_ssd_specs_interface", "ssd_specs", ["interface"])

    op.create_table(
        "psu_specs",
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("wattage_w", sa.Integer(), nullable=True),
        sa.Column("form_factor", sa.String(30), nullable=True),
        sa.Column("atx_version", sa.String(20), nullable=True),
        sa.Column("efficiency_rating", sa.String(30), nullable=True),
        sa.Column("noise_rating", sa.String(20), nullable=True),
        sa.Column("quality_tier", sa.String(10), nullable=True),
        sa.Column("has_12v_2x6", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_psu_specs_wattage_w", "psu_specs", ["wattage_w"])
    op.create_index("ix_psu_specs_atx_version", "psu_specs", ["atx_version"])

    op.create_table(
        "component_aliases",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("alias_name", sa.String(300), nullable=False),
        sa.Column("normalized_alias", sa.String(300), nullable=False),
        sa.UniqueConstraint("component_id", "normalized_alias", name="uq_component_alias"),
    )
    op.create_index("ix_component_aliases_component_id", "component_aliases", ["component_id"])
    op.create_index("ix_component_aliases_normalized", "component_aliases", ["normalized_alias"])
    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX ix_component_aliases_trgm ON component_aliases "
            "USING gin (normalized_alias gin_trgm_ops)"
        )

    op.create_table(
        "benchmark_measurements",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "component_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("components.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source", sa.String(60), nullable=False),
        sa.Column("metric_name", sa.String(80), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "component_id", "source", "metric_name", name="uq_component_benchmark_metric"
        ),
    )
    op.create_index(
        "ix_benchmark_measurements_component_id", "benchmark_measurements", ["component_id"]
    )


def downgrade() -> None:
    op.drop_table("benchmark_measurements")
    op.drop_table("component_aliases")
    op.drop_table("psu_specs")
    op.drop_table("ssd_specs")
    op.drop_table("ram_specs")
    op.drop_table("motherboard_specs")
    op.drop_table("gpu_specs")
    op.drop_table("cpu_specs")
    op.drop_table("components")
    sa.Enum(name="component_category").drop(op.get_bind(), checkfirst=True)
