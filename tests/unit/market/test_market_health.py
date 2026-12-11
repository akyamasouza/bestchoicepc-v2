from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bestchoice.core.db import Base
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import Component
from bestchoice.modules.market.models import PriceObservation, SkuMarketMetric, Store
from bestchoice.modules.market.service import (
    MarketService,
    classify_market_status,
    compute_metrics_from_observations,
)


def _obs(
    comp_id: uuid.UUID, store_id: uuid.UUID, price: float, days_ago: int, now: datetime
) -> PriceObservation:
    return PriceObservation(
        component_id=comp_id,
        store_id=store_id,
        price_pix=price,
        price_card=price * 1.1,
        source_connector="test",
        observed_at=now - timedelta(days=days_ago),
    )


def test_market_status_classification_and_percentiles() -> None:
    now = datetime(2026, 12, 11, tzinfo=UTC)
    cid = uuid.uuid4()
    s1, s2 = uuid.uuid4(), uuid.uuid4()

    assert classify_market_status(3, 3) == "active"
    assert classify_market_status(1, 2) == "sparse"
    assert classify_market_status(0, 1) == "stale"
    assert classify_market_status(0, 0) == "dead_retail"

    metrics = compute_metrics_from_observations(
        component_id=cid,
        observations=[
            _obs(cid, s1, 1000.0, 2, now),
            _obs(cid, s2, 1100.0, 5, now),
            _obs(cid, s1, 1200.0, 12, now),
            _obs(cid, s2, 1400.0, 50, now),
        ],
        now=now,
    )
    assert metrics.market_status == "active"
    assert metrics.offer_count_30d == 3
    assert metrics.offer_count_90d == 4
    assert metrics.store_count_30d == 2
    assert metrics.best_price_now == 1000.0
    assert metrics.median_price_30d == 1100.0
    assert metrics.p20_price_90d == 1060.0


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session
    await engine.dispose()


async def test_market_service_refresh_all_metrics(db_session: AsyncSession) -> None:
    now = datetime(2026, 12, 11, tzinfo=UTC)
    store = Store(slug="kabum", name="KaBuM!")
    c_active = Component(category=ComponentCategory.CPU, slug="c-act", canonical_name="CPU Active")
    c_stale = Component(category=ComponentCategory.CPU, slug="c-stl", canonical_name="CPU Stale")
    c_dead = Component(category=ComponentCategory.CPU, slug="c-ded", canonical_name="CPU Dead")
    db_session.add_all([store, c_active, c_stale, c_dead])
    await db_session.flush()

    db_session.add_all(
        [
            _obs(c_active.id, store.id, 900.0, 1, now),
            _obs(c_active.id, store.id, 950.0, 3, now),
            _obs(c_active.id, store.id, 990.0, 10, now),
            _obs(c_stale.id, store.id, 1200.0, 45, now),
        ]
    )
    await db_session.commit()

    service = MarketService(db_session)
    updated = await service.refresh_all_metrics(now=now)
    assert updated == 3

    metrics = {
        m.component_id: m
        for m in (await db_session.execute(select(SkuMarketMetric))).scalars().all()
    }
    assert metrics[c_active.id].market_status == "active"
    assert metrics[c_stale.id].market_status == "stale"
    assert metrics[c_dead.id].market_status == "dead_retail"
