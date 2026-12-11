from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bestchoice.core.db import Base
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import BenchmarkMeasurement, Component, ComponentAlias
from bestchoice.modules.ingestion.tech_sources import (
    CybeneticsConnector,
    SsdTesterConnector,
    TechnicalRefreshService,
)

_CYBENETICS_HTML = """
<table>
  <tr><th>Model</th><th>Efficiency</th><th>Noise</th><th>Score</th></tr>
  <tr><td>Corsair RM850x ATX 3.1</td><td>GOLD</td><td>A-</td><td>91.5</td></tr>
</table>
"""

_SSD_TESTER_HTML = """
<table>
  <tr><th>#</th><th>Model</th><th>Details</th><th>Score</th></tr>
  <tr><td>1</td><td>Kingston KC3000 2TB</td><td>PCIe 4.0 TLC DRAM YES</td><td>11200</td></tr>
</table>
"""


@pytest.fixture
async def db_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session
    await engine.dispose()


async def test_refresh_from_connectors_and_resilience(db_session: AsyncSession) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "cybenetics" in str(request.url):
            return httpx.Response(200, text=_CYBENETICS_HTML)
        if "ssd-tester" in str(request.url):
            return httpx.Response(500, text="error")
        return httpx.Response(404)

    service = TechnicalRefreshService(db_session)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        report = await service.refresh_from_connectors(
            [CybeneticsConnector(), SsdTesterConnector()],
            http_client=http_client,
        )

    assert report["cybenetics"] == {"status": "ok", "upserted": 1}
    assert report["ssd_tester"] == {"status": "error", "upserted": 0}

    comps = (await db_session.execute(select(Component))).scalars().all()
    assert len(comps) == 1
    assert comps[0].canonical_name == "Corsair RM850x ATX 3.1"

    # Now test SSD-Tester succeeding
    def handler_ssd(request: httpx.Request) -> httpx.Response:
        if "ssd-tester" in str(request.url):
            return httpx.Response(200, text=_SSD_TESTER_HTML)
        return httpx.Response(200, text="<html></html>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_ssd)) as http_client:
        report2 = await service.refresh_from_connectors(
            [CybeneticsConnector(), SsdTesterConnector()],
            http_client=http_client,
        )

    assert report2["cybenetics"] == {"status": "empty_skipped", "upserted": 0}
    assert report2["ssd_tester"] == {"status": "ok", "upserted": 1}


async def test_import_benchmarks_feed(db_session: AsyncSession) -> None:
    cpu = Component(
        category=ComponentCategory.CPU,
        slug="cpu-r7-9800x3d",
        canonical_name="AMD Ryzen 7 9800X3D",
    )
    db_session.add(cpu)
    await db_session.flush()
    db_session.add(
        ComponentAlias(
            component_id=cpu.id,
            alias_name="AMD Ryzen 7 9800X3D",
            normalized_alias="amd ryzen 7 9800x3d",
        )
    )
    await db_session.commit()

    result = await TechnicalRefreshService(db_session).import_benchmarks_feed(
        [
            {
                "name": "AMD Ryzen 7 9800X3D",
                "source": "techpowerup",
                "metric_name": "relative_application_score",
                "value": 102.5,
            },
            {
                "name": "Unknown CPU 9999",
                "source": "techpowerup",
                "metric_name": "relative_application_score",
                "value": 50.0,
            },
        ]
    )
    assert result == {"updated": 1, "not_found": 1}
    bm = (await db_session.execute(select(BenchmarkMeasurement))).scalar_one()
    assert bm.value == 102.5
