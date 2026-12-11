from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bestchoice.core.db import Base, get_db
from bestchoice.main import create_app
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import (
    Component,
    CpuSpec,
    GpuSpec,
    MotherboardSpec,
    PsuSpec,
    RamSpec,
    SsdSpec,
)
from bestchoice.modules.compatibility.engine import CompatibilityEngine
from bestchoice.modules.compatibility.schemas import BuildSpecsInput


def _base_build(**overrides: object) -> BuildSpecsInput:
    defaults: dict[str, object] = {
        "cpu_name": "Ryzen 5 7600",
        "cpu_socket": "AM5",
        "cpu_tdp_w": 65,
        "gpu_name": "RTX 4070 Super",
        "gpu_tdp_w": 220,
        "gpu_pcie_gen": 4,
        "gpu_pcie_lanes": 16,
        "mobo_name": "MSI B650M",
        "mobo_socket": "AM5",
        "mobo_memory_type": "DDR5",
        "mobo_memory_slots": 4,
        "mobo_m2_slots": 2,
        "mobo_pcie_x16_gen": 4,
        "mobo_vrm_max_tdp_w": 170,
        "ram_name": "Corsair 32GB (2x16) DDR5",
        "ram_generation": "DDR5",
        "ram_module_count": 2,
        "ssd_name": "WD SN850X 1TB",
        "ssd_is_nvme": True,
        "psu_name": "Corsair RM750e",
        "psu_wattage_w": 750,
        "psu_atx_version": "ATX3.0",
        "psu_quality_tier": "A",
        "psu_has_12v_2x6": True,
    }
    defaults.update(overrides)
    return BuildSpecsInput(**defaults)  # type: ignore[arg-type]


def test_valid_build_passes_without_issues() -> None:
    engine = CompatibilityEngine()
    report = engine.validate(_base_build())
    assert report.is_compatible is True
    assert report.blocking_issues == []
    assert report.warnings == []
    assert report.estimated_system_tdp_w == 385
    assert report.recommended_psu_w == 520


def test_socket_and_memory_type_and_slots_blocking() -> None:
    engine = CompatibilityEngine()
    report = engine.validate(
        _base_build(
            cpu_socket="AM4",
            mobo_socket="AM5",
            mobo_memory_type="DDR5",
            ram_generation="DDR4",
            mobo_memory_slots=2,
            ram_module_count=4,
        )
    )
    assert report.is_compatible is False
    codes = {issue.code for issue in report.blocking_issues}
    assert "socket_mismatch" in codes
    assert "memory_type_mismatch" in codes
    assert "memory_slots_exceeded" in codes


def test_nvme_missing_m2_and_insufficient_or_unsafe_psu_blocking() -> None:
    engine = CompatibilityEngine()
    report = engine.validate(
        _base_build(
            ssd_is_nvme=True,
            mobo_m2_slots=0,
            cpu_tdp_w=170,
            gpu_tdp_w=450,
            psu_wattage_w=650,
            psu_quality_tier="F",
        )
    )
    assert report.is_compatible is False
    codes = {issue.code for issue in report.blocking_issues}
    assert "missing_m2_slot" in codes
    assert "insufficient_psu_wattage" in codes
    assert "unsafe_psu_tier" in codes


def test_advisory_warnings_for_vrm_atx3_pcie_and_single_channel() -> None:
    engine = CompatibilityEngine()
    report = engine.validate(
        _base_build(
            cpu_tdp_w=170,
            mobo_vrm_max_tdp_w=125,
            gpu_tdp_w=320,
            psu_wattage_w=850,
            psu_atx_version="ATX2.4",
            psu_has_12v_2x6=False,
            gpu_pcie_gen=4,
            gpu_pcie_lanes=8,
            mobo_pcie_x16_gen=3,
            ram_module_count=1,
        )
    )
    assert report.is_compatible is True
    warning_codes = {w.code for w in report.warnings}
    assert "vrm_thermal_headroom_warning" in warning_codes
    assert "missing_atx3_transient_headroom" in warning_codes
    assert "pcie_bandwidth_bottleneck" in warning_codes
    assert "single_channel_ram" in warning_codes


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session
    await engine.dispose()


async def test_validate_build_endpoint(db_session: AsyncSession) -> None:
    cpu = Component(category=ComponentCategory.CPU, slug="c1", canonical_name="Ryzen 5 7600")
    gpu = Component(category=ComponentCategory.GPU, slug="g1", canonical_name="RTX 4070")
    mobo = Component(category=ComponentCategory.MOTHERBOARD, slug="m1", canonical_name="B650M")
    ram = Component(category=ComponentCategory.RAM, slug="r1", canonical_name="32GB DDR5")
    ssd = Component(category=ComponentCategory.SSD, slug="s1", canonical_name="1TB NVMe")
    psu = Component(category=ComponentCategory.PSU, slug="p1", canonical_name="750W Gold")
    db_session.add_all([cpu, gpu, mobo, ram, ssd, psu])
    await db_session.flush()

    db_session.add_all(
        [
            CpuSpec(component_id=cpu.id, socket="AM5", tdp_w=65),
            GpuSpec(component_id=gpu.id, tdp_w=200, pcie_generation=4, pcie_lanes=16),
            MotherboardSpec(
                component_id=mobo.id,
                socket="AM5",
                memory_type="DDR5",
                memory_slots=4,
                m2_slots=2,
                pcie_x16_gen=4,
                vrm_max_tdp_w=170,
            ),
            RamSpec(
                component_id=ram.id,
                generation="DDR5",
                capacity_gb=32,
                module_count=2,
                capacity_per_module_gb=16,
                speed_mts=6000,
            ),
            SsdSpec(component_id=ssd.id, capacity_gb=1000, interface="PCIe 4.0 x4", is_nvme=True),
            PsuSpec(
                component_id=psu.id,
                wattage_w=750,
                atx_version="ATX3.0",
                quality_tier="A",
                has_12v_2x6=True,
            ),
        ]
    )
    await db_session.commit()

    app = create_app()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)

    resp = client.post(
        "/v1/builds/validate",
        json={
            "cpu_id": str(cpu.id),
            "gpu_id": str(gpu.id),
            "motherboard_id": str(mobo.id),
            "ram_id": str(ram.id),
            "ssd_id": str(ssd.id),
            "psu_id": str(psu.id),
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["report"]["is_compatible"] is True
    assert body["components"]["cpu"] == "Ryzen 5 7600"
