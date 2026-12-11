from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bestchoice.core.db import Base, get_db
from bestchoice.main import create_app
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import (
    BenchmarkMeasurement,
    Component,
    CpuSpec,
    GpuSpec,
    MotherboardSpec,
    PsuSpec,
    RamSpec,
    SsdSpec,
)
from bestchoice.modules.market.models import PriceObservation, Store
from bestchoice.modules.market.service import MarketService
from bestchoice.modules.optimizer.engine import BuildOptimizer
from bestchoice.modules.optimizer.schemas import BuildRecommendRequest, PricedCandidate
from bestchoice.modules.ranking.service import RankingService


def _cand(
    category: ComponentCategory,
    name: str,
    price: float,
    score: float,
    specs: dict[str, object],
    *,
    market_status: str = "active",
    longevity: float = 70.0,
    is_owned: bool = False,
    cid: uuid.UUID | None = None,
) -> PricedCandidate:
    return PricedCandidate(
        component_id=cid or uuid.uuid4(),
        category=category,
        name=name,
        specs=specs,
        composite_score=score,
        gaming_score=score,
        productivity_score=score,
        longevity_score=longevity,
        tier="A",
        resolution_scores={"1080p": score, "1440p": score, "4k": score},
        market_status=market_status,
        price_brl=price,
        is_owned=is_owned,
    )


def test_dead_retail_excluded_and_budget_enforced() -> None:
    cpu_ok = _cand(ComponentCategory.CPU, "Ryzen 5 5600", 750, 72, {"socket": "AM4", "tdp_w": 65})
    gpu_ok = _cand(ComponentCategory.GPU, "RX 7600", 1700, 72, {"tdp_w": 165})
    gpu_dead = _cand(
        ComponentCategory.GPU, "RX 6800 XT", 1500, 92, {"tdp_w": 300}, market_status="dead_retail"
    )
    mobo = _cand(
        ComponentCategory.MOTHERBOARD,
        "B550M",
        650,
        70,
        {
            "socket": "AM4",
            "memory_type": "DDR4",
            "memory_slots": 4,
            "m2_slots": 2,
            "pcie_x16_gen": 4,
            "vrm_max_tdp_w": 140,
        },
    )
    ram = _cand(
        ComponentCategory.RAM, "16GB DDR4", 260, 70, {"generation": "DDR4", "module_count": 2}
    )
    ssd = _cand(ComponentCategory.SSD, "1TB NVMe", 400, 75, {"is_nvme": True})
    psu = _cand(
        ComponentCategory.PSU, "650W Bronze", 350, 72, {"wattage_w": 650, "quality_tier": "B"}
    )

    pool = {
        ComponentCategory.CPU: [cpu_ok],
        ComponentCategory.GPU: [gpu_ok, gpu_dead],
        ComponentCategory.MOTHERBOARD: [mobo],
        ComponentCategory.RAM: [ram],
        ComponentCategory.SSD: [ssd],
        ComponentCategory.PSU: [psu],
    }

    optimizer = BuildOptimizer()
    builds = optimizer.recommend(
        candidates_by_category=pool,
        request=BuildRecommendRequest(budget=4500.0, use_case="value", resolution="1080p"),
    )
    assert len(builds) == 1
    assert builds[0].parts["gpu"].name == "RX 7600"
    assert builds[0].total_build_cost_brl <= 4500.0

    # Tight budget that only fits CPU+GPU alone, but NOT total build
    no_builds = optimizer.recommend(
        candidates_by_category=pool,
        request=BuildRecommendRequest(budget=3000.0, use_case="value", resolution="1080p"),
    )
    assert no_builds == []


def test_am4_beats_am5_in_best_value_now_when_am5_platform_expensive() -> None:
    cpu_am4 = _cand(
        ComponentCategory.CPU, "Ryzen 5 5600", 700, 74, {"socket": "AM4", "tdp_w": 65}, longevity=45
    )
    cpu_am5 = _cand(
        ComponentCategory.CPU,
        "Ryzen 5 7600",
        1300,
        82,
        {"socket": "AM5", "tdp_w": 65},
        longevity=95,
    )
    gpu = _cand(ComponentCategory.GPU, "RTX 4060", 1900, 74, {"tdp_w": 115}, longevity=75)
    mobo_am4 = _cand(
        ComponentCategory.MOTHERBOARD,
        "B550M",
        600,
        70,
        {
            "socket": "AM4",
            "memory_type": "DDR4",
            "memory_slots": 4,
            "m2_slots": 2,
            "pcie_x16_gen": 4,
            "vrm_max_tdp_w": 140,
        },
        longevity=45,
    )
    mobo_am5 = _cand(
        ComponentCategory.MOTHERBOARD,
        "B650M",
        1150,
        82,
        {
            "socket": "AM5",
            "memory_type": "DDR5",
            "memory_slots": 4,
            "m2_slots": 2,
            "pcie_x16_gen": 4,
            "vrm_max_tdp_w": 170,
        },
        longevity=95,
    )
    ram_ddr4 = _cand(
        ComponentCategory.RAM, "32GB DDR4", 420, 72, {"generation": "DDR4", "module_count": 2}
    )
    ram_ddr5 = _cand(
        ComponentCategory.RAM, "32GB DDR5", 880, 86, {"generation": "DDR5", "module_count": 2}
    )
    ssd = _cand(ComponentCategory.SSD, "1TB NVMe", 400, 76, {"is_nvme": True})
    psu = _cand(
        ComponentCategory.PSU,
        "650W Gold ATX3",
        450,
        84,
        {"wattage_w": 650, "atx_version": "ATX3.0", "quality_tier": "A", "has_12v_2x6": True},
        longevity=92,
    )

    pool = {
        ComponentCategory.CPU: [cpu_am4, cpu_am5],
        ComponentCategory.GPU: [gpu],
        ComponentCategory.MOTHERBOARD: [mobo_am4, mobo_am5],
        ComponentCategory.RAM: [ram_ddr4, ram_ddr5],
        ComponentCategory.SSD: [ssd],
        ComponentCategory.PSU: [psu],
    }

    optimizer = BuildOptimizer()
    value_builds = optimizer.recommend(
        candidates_by_category=pool,
        request=BuildRecommendRequest(budget=6500.0, strategy="best_value_now"),
    )
    assert value_builds[0].platform == "AM4/DDR4"

    upgrade_builds = optimizer.recommend(
        candidates_by_category=pool,
        request=BuildRecommendRequest(budget=6500.0, strategy="upgrade_path"),
    )
    assert upgrade_builds[0].platform == "AM5/DDR5"


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session
    await engine.dispose()


async def test_recommend_builds_endpoint_with_owned_cpu(db_session: AsyncSession) -> None:
    now = datetime.now(UTC)
    store = Store(slug="pichau", name="Pichau")
    cpu = Component(category=ComponentCategory.CPU, slug="c1", canonical_name="Ryzen 5 7600")
    gpu = Component(category=ComponentCategory.GPU, slug="g1", canonical_name="RTX 4060")
    mobo = Component(category=ComponentCategory.MOTHERBOARD, slug="m1", canonical_name="B650M")
    ram = Component(category=ComponentCategory.RAM, slug="r1", canonical_name="32GB DDR5")
    ssd = Component(category=ComponentCategory.SSD, slug="s1", canonical_name="1TB NVMe")
    psu = Component(category=ComponentCategory.PSU, slug="p1", canonical_name="650W Gold")
    db_session.add_all([store, cpu, gpu, mobo, ram, ssd, psu])
    await db_session.flush()

    db_session.add_all(
        [
            CpuSpec(component_id=cpu.id, socket="AM5", tdp_w=65),
            GpuSpec(component_id=gpu.id, vram_mb=8192, tdp_w=115, pcie_generation=4, pcie_lanes=8),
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
                cas_latency=30,
            ),
            SsdSpec(component_id=ssd.id, capacity_gb=1000, interface="PCIe 4.0 x4", is_nvme=True),
            PsuSpec(component_id=psu.id, wattage_w=650, atx_version="ATX3.0", quality_tier="A"),
            BenchmarkMeasurement(
                component_id=cpu.id,
                source="techpowerup",
                metric_name="relative_application_score",
                value=73.9,
            ),
            BenchmarkMeasurement(
                component_id=gpu.id,
                source="tomshardware",
                metric_name="1080p_medium_relative",
                value=42.5,
            ),
        ]
    )

    prices = {
        cpu.id: 1300.0,
        gpu.id: 1900.0,
        mobo.id: 950.0,
        ram.id: 750.0,
        ssd.id: 420.0,
        psu.id: 450.0,
    }
    for cid, price in prices.items():
        for _ in range(3):
            db_session.add(
                PriceObservation(
                    component_id=cid,
                    store_id=store.id,
                    price_pix=price,
                    price_card=price * 1.1,
                    source_connector="test",
                    observed_at=now,
                )
            )
    await db_session.commit()

    await RankingService(db_session).recompute_all()
    await MarketService(db_session).refresh_all_metrics(now=now)

    app = create_app()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/v1/builds/recommend",
            json={
                "budget": 5000.0,
                "use_case": "value",
                "resolution": "1080p",
                "strategy": "balanced",
                "owned_parts": {"cpu": str(cpu.id)},
            },
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    build = data["items"][0]
    assert build["parts"]["cpu"]["owned"] is True
    assert build["purchase_cost_brl"] == 4470.0
    assert build["total_build_cost_brl"] == 5770.0


def test_high_budget_selects_850w_atx3_psu_even_with_cheaper_650w_options() -> None:
    cpu = _cand(ComponentCategory.CPU, "Ryzen 7 9800X3D", 3000, 92, {"socket": "AM5", "tdp_w": 120})
    gpu = _cand(ComponentCategory.GPU, "RTX 5070", 4000, 88, {"tdp_w": 250})
    mobo = _cand(
        ComponentCategory.MOTHERBOARD,
        "B850M",
        900,
        82,
        {
            "socket": "AM5",
            "memory_type": "DDR5",
            "memory_slots": 4,
            "m2_slots": 2,
            "pcie_x16_gen": 5,
            "vrm_max_tdp_w": 180,
        },
    )
    ram = _cand(
        ComponentCategory.RAM,
        "32GB (2x16GB) DDR5",
        850,
        85,
        {"generation": "DDR5", "module_count": 2, "capacity_gb": 32},
    )
    ssd = _cand(ComponentCategory.SSD, "1TB NVMe", 420, 75, {"is_nvme": True})

    cheap_psus = [
        _cand(
            ComponentCategory.PSU,
            f"Budget 600W #{i}",
            250 + i * 10,
            60,
            {"wattage_w": 600, "atx_version": "2.4", "quality_tier": "C"},
        )
        for i in range(7)
    ]
    psu_850_atx3 = _cand(
        ComponentCategory.PSU,
        "XPG Core Reactor II VE 850",
        550,
        88,
        {"wattage_w": 850, "atx_version": "3.1", "has_12v_2x6": True, "quality_tier": "A"},
        longevity=92.0,
    )

    pool = {
        ComponentCategory.CPU: [cpu],
        ComponentCategory.GPU: [gpu],
        ComponentCategory.MOTHERBOARD: [mobo],
        ComponentCategory.RAM: [ram],
        ComponentCategory.SSD: [ssd],
        ComponentCategory.PSU: [*cheap_psus, psu_850_atx3],
    }

    builds = BuildOptimizer().recommend(
        candidates_by_category=pool,
        request=BuildRecommendRequest(budget=10000.0, use_case="competitive", resolution="1080p"),
    )
    assert len(builds) == 1
    assert builds[0].parts["psu"].name == "XPG Core Reactor II VE 850"
