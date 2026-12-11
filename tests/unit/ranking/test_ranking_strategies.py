from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bestchoice.core.db import Base
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import BenchmarkMeasurement, Component, CpuSpec
from bestchoice.modules.ranking.service import RankingService
from bestchoice.modules.ranking.strategies import (
    CpuRankingInput,
    GpuRankingInput,
    MotherboardRankingInput,
    PsuRankingInput,
    RamRankingInput,
    SsdRankingInput,
    rank_cpus,
    rank_gpus,
    rank_motherboards,
    rank_psus,
    rank_rams,
    rank_ssds,
)


def test_cpu_ranking_x3d_and_socket_longevity_invariants() -> None:
    id_x3d = uuid.uuid4()
    id_x = uuid.uuid4()
    id_am4 = uuid.uuid4()
    id_anchored = uuid.uuid4()

    ranked = {
        r.component_id: r
        for r in rank_cpus(
            [
                CpuRankingInput(
                    component_id=id_x3d,
                    name="AMD Ryzen 7 9800X3D",
                    socket="AM5",
                    tdp_w=120,
                    has_3d_vcache=True,
                    techpowerup_score=100.0,
                    single_thread_rating=4400.0,
                    multithread_rating=40000.0,
                ),
                CpuRankingInput(
                    component_id=id_x,
                    name="AMD Ryzen 7 9700X",
                    socket="AM5",
                    tdp_w=65,
                    has_3d_vcache=False,
                    techpowerup_score=94.1,
                    single_thread_rating=4350.0,
                    multithread_rating=37000.0,
                ),
                CpuRankingInput(
                    component_id=id_am4,
                    name="AMD Ryzen 5 5600",
                    socket="AM4",
                    tdp_w=65,
                    has_3d_vcache=False,
                    techpowerup_score=65.0,
                    single_thread_rating=3200.0,
                    multithread_rating=21000.0,
                ),
                CpuRankingInput(
                    component_id=id_anchored,
                    name="AMD Ryzen 5 7500F",
                    socket="AM5",
                    tdp_w=65,
                    has_3d_vcache=False,
                    techpowerup_score=None,
                    single_thread_rating=3900.0,
                    multithread_rating=26000.0,
                ),
            ]
        )
    }

    assert ranked[id_x3d].gaming_score > ranked[id_x].gaming_score
    assert ranked[id_x].longevity_score > ranked[id_am4].longevity_score
    assert ranked[id_anchored].confidence_level == "anchored"
    assert ranked[id_x3d].confidence_level == "direct"


def test_gpu_ranking_vram_penalty_at_4k() -> None:
    id_8gb = uuid.uuid4()
    id_16gb = uuid.uuid4()

    ranked = {
        r.component_id: r
        for r in rank_gpus(
            [
                GpuRankingInput(
                    component_id=id_8gb,
                    name="GeForce RTX 5060 Ti 8GB",
                    vram_mb=8192,
                    tdp_w=180,
                    pcie_lanes=8,
                    supports_dlss=True,
                    has_av1_encoder=True,
                    tomshardware_1080p=60.0,
                    g3d_mark=22000.0,
                ),
                GpuRankingInput(
                    component_id=id_16gb,
                    name="GeForce RTX 5060 Ti 16GB",
                    vram_mb=16384,
                    tdp_w=180,
                    pcie_lanes=16,
                    supports_dlss=True,
                    has_av1_encoder=True,
                    tomshardware_1080p=60.9,
                    g3d_mark=22500.0,
                ),
            ]
        )
    }

    assert ranked[id_8gb].resolution_scores["4k"] < ranked[id_8gb].resolution_scores["1080p"]
    assert ranked[id_16gb].resolution_scores["4k"] > ranked[id_8gb].resolution_scores["4k"] + 15.0


def test_psu_ranking_atx3_and_tier_penalty() -> None:
    id_atx3 = uuid.uuid4()
    id_legacy = uuid.uuid4()
    id_bad = uuid.uuid4()

    ranked = {
        r.component_id: r
        for r in rank_psus(
            [
                PsuRankingInput(
                    component_id=id_atx3,
                    wattage_w=850,
                    atx_version="ATX3.1",
                    efficiency_rating="GOLD",
                    quality_tier="A",
                    has_12v_2x6=True,
                    cybenetics_score=88.0,
                ),
                PsuRankingInput(
                    component_id=id_legacy,
                    wattage_w=850,
                    atx_version="ATX2.4",
                    efficiency_rating="GOLD",
                    quality_tier="A",
                    has_12v_2x6=False,
                    cybenetics_score=88.0,
                ),
                PsuRankingInput(
                    component_id=id_bad,
                    wattage_w=600,
                    atx_version=None,
                    efficiency_rating="STANDARD",
                    quality_tier="F",
                    has_12v_2x6=False,
                    cybenetics_score=None,
                ),
            ]
        )
    }

    assert ranked[id_atx3].composite_score > ranked[id_legacy].composite_score
    assert ranked[id_bad].tier == "D"


def test_ssd_ranking_prefers_tlc_with_dram_over_qlc_dramless() -> None:
    id_tlc = uuid.uuid4()
    id_qlc = uuid.uuid4()

    ranked = {
        r.component_id: r
        for r in rank_ssds(
            [
                SsdRankingInput(
                    component_id=id_tlc,
                    capacity_gb=1000,
                    is_nvme=True,
                    pcie_gen=4,
                    nand_type="TLC",
                    has_dram=True,
                    ssd_tester_score=9500.0,
                ),
                SsdRankingInput(
                    component_id=id_qlc,
                    capacity_gb=1000,
                    is_nvme=True,
                    pcie_gen=4,
                    nand_type="QLC",
                    has_dram=False,
                    ssd_tester_score=9500.0,
                ),
            ]
        )
    }

    assert ranked[id_tlc].composite_score > ranked[id_qlc].composite_score + 15.0


def test_ram_and_motherboard_ranking_invariants() -> None:
    id_ram_good = uuid.uuid4()
    id_ram_single = uuid.uuid4()

    rams = {
        r.component_id: r
        for r in rank_rams(
            [
                RamRankingInput(
                    component_id=id_ram_good,
                    generation="DDR5",
                    capacity_gb=32,
                    module_count=2,
                    speed_mts=6000,
                    cas_latency=30,
                ),
                RamRankingInput(
                    component_id=id_ram_single,
                    generation="DDR5",
                    capacity_gb=16,
                    module_count=1,
                    speed_mts=4800,
                    cas_latency=40,
                ),
            ]
        )
    }
    assert rams[id_ram_good].composite_score > rams[id_ram_single].composite_score
    assert rams[id_ram_good].breakdown["effective_latency_ns"] == 10.0

    id_b650 = uuid.uuid4()
    id_a520 = uuid.uuid4()
    mobos = {
        r.component_id: r
        for r in rank_motherboards(
            [
                MotherboardRankingInput(
                    component_id=id_b650,
                    socket="AM5",
                    vrm_max_tdp_w=170,
                    m2_slots=3,
                    pcie_x16_gen=5,
                    wifi=True,
                ),
                MotherboardRankingInput(
                    component_id=id_a520,
                    socket="AM4",
                    vrm_max_tdp_w=105,
                    m2_slots=1,
                    pcie_x16_gen=3,
                    wifi=False,
                ),
            ]
        )
    }
    assert mobos[id_b650].composite_score > mobos[id_a520].composite_score


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session
    await engine.dispose()


async def test_ranking_service_recompute_and_fetch_latest(db_session: AsyncSession) -> None:
    cpu = Component(
        category=ComponentCategory.CPU,
        slug="cpu-test-9800x3d",
        canonical_name="AMD Ryzen 7 9800X3D",
        brand="AMD",
    )
    db_session.add(cpu)
    await db_session.flush()
    db_session.add(CpuSpec(component_id=cpu.id, socket="AM5", tdp_w=120, has_3d_vcache=True))
    db_session.add(
        BenchmarkMeasurement(
            component_id=cpu.id,
            source="techpowerup",
            metric_name="relative_application_score",
            value=100.0,
        )
    )
    await db_session.commit()

    service = RankingService(db_session)
    run = await service.recompute_all(version="2.0.0-test")
    assert run.version == "2.0.0-test"

    latest = await service.get_latest_rankings_map()
    assert cpu.id in latest
    assert latest[cpu.id].tier in ("S", "A")
