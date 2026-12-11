from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bestchoice.core.db import Base
from bestchoice.modules.catalog.models import Component
from bestchoice.seeds.import_v1_data import DEFAULT_V1_DATA_DIR, import_v1_datasets


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session
    await engine.dispose()


@pytest.mark.skipif(not DEFAULT_V1_DATA_DIR.exists(), reason="v1 dataset directory not present")
async def test_import_v1_datasets_is_idempotent(db_session: AsyncSession) -> None:
    first_counts = await import_v1_datasets(db_session, data_dir=DEFAULT_V1_DATA_DIR)
    assert first_counts["cpu"] > 10
    assert first_counts["gpu"] > 10
    assert first_counts["motherboard"] > 10
    assert first_counts["ram"] > 10
    assert first_counts["ssd"] > 10
    assert first_counts["psu"] > 10

    total_after_first = (await db_session.execute(select(func.count(Component.id)))).scalar_one()

    second_counts = await import_v1_datasets(db_session, data_dir=DEFAULT_V1_DATA_DIR)
    assert all(count == 0 for count in second_counts.values())

    total_after_second = (await db_session.execute(select(func.count(Component.id)))).scalar_one()
    assert total_after_second == total_after_first
