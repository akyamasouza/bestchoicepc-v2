from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bestchoice.core.db import Base, get_db
from bestchoice.main import create_app
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import (
    BenchmarkMeasurement,
    Component,
    ComponentAlias,
    CpuSpec,
    MotherboardSpec,
)


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session
    await engine.dispose()


async def test_catalog_list_and_detail_endpoints(db_session: AsyncSession) -> None:
    cpu = Component(
        category=ComponentCategory.CPU,
        slug="cpu-amd-ryzen-7-9800x3d",
        canonical_name="AMD Ryzen 7 9800X3D",
        brand="AMD",
        sku_code="100-100001084WOF",
    )
    db_session.add(cpu)
    await db_session.flush()
    db_session.add(
        CpuSpec(
            component_id=cpu.id,
            socket="AM5",
            cores=8,
            threads=16,
            tdp_w=120,
            memory_type_support="DDR5",
            has_3d_vcache=True,
        )
    )
    db_session.add(
        ComponentAlias(
            component_id=cpu.id,
            alias_name="Ryzen 7 9800X3D",
            normalized_alias="ryzen 7 9800x3d",
        )
    )
    db_session.add(
        BenchmarkMeasurement(
            component_id=cpu.id,
            source="techpowerup",
            metric_name="relative_application_score",
            value=100.0,
        )
    )

    mobo = Component(
        category=ComponentCategory.MOTHERBOARD,
        slug="motherboard-b650m-pro",
        canonical_name="MSI PRO B650M-P",
        brand="MSI",
    )
    db_session.add(mobo)
    await db_session.flush()
    db_session.add(
        MotherboardSpec(
            component_id=mobo.id,
            socket="AM5",
            chipset="B650",
            memory_type="DDR5",
        )
    )
    await db_session.commit()

    app = create_app()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)

    list_resp = client.get("/v1/components/cpu?socket=AM5")
    assert list_resp.status_code == 200
    data = list_resp.json()
    assert data["total"] == 1
    assert data["items"][0]["canonical_name"] == "AMD Ryzen 7 9800X3D"
    assert data["items"][0]["specs"]["has_3d_vcache"] is True

    detail_resp = client.get(f"/v1/components/cpu/{cpu.id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["aliases"] == ["Ryzen 7 9800X3D"]
    assert len(detail["benchmarks"]) == 1
    assert detail["benchmarks"][0]["source"] == "techpowerup"

    missing_resp = client.get(f"/v1/components/cpu/{uuid.uuid4()}")
    assert missing_resp.status_code == 404
    assert missing_resp.json()["code"] == "component_not_found"
