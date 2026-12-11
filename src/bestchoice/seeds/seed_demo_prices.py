from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.core.db import async_session_factory
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import Component
from bestchoice.modules.market.models import PriceObservation, Store
from bestchoice.modules.market.service import MarketService

DEMO_OFFERS: list[tuple[ComponentCategory, str, float, list[int]]] = [
    (ComponentCategory.CPU, "Ryzen 5 5600", 749.90, [1, 4, 12]),
    (ComponentCategory.CPU, "Ryzen 7 5700X3D", 1349.90, [2, 8, 15]),
    (ComponentCategory.CPU, "Ryzen 5 7600", 1299.90, [1, 5, 10]),
    (ComponentCategory.CPU, "Ryzen 7 9800X3D", 3299.90, [2, 9, 18]),
    (ComponentCategory.CPU, "Core i5-14600K", 1699.90, [3, 11, 20]),
    (ComponentCategory.GPU, "Radeon RX 7600", 1699.90, [1, 3, 9]),
    (ComponentCategory.GPU, "GeForce RTX 4060", 1899.90, [1, 6, 14]),
    (ComponentCategory.GPU, "GeForce RTX 4070 SUPER", 3999.90, [2, 7, 16]),
    (ComponentCategory.GPU, "Radeon RX 6800 XT", 2999.90, [45]),
    (ComponentCategory.MOTHERBOARD, "B550", 649.90, [1, 5, 11]),
    (ComponentCategory.MOTHERBOARD, "B650", 1099.90, [2, 6, 13]),
    (ComponentCategory.MOTHERBOARD, "B760", 899.90, [3, 8, 17]),
    (ComponentCategory.RAM, "DDR4", 289.90, [1, 4, 10]),
    (ComponentCategory.RAM, "DDR5", 799.90, [2, 7, 14]),
    (ComponentCategory.SSD, "1TB", 419.90, [1, 5, 12]),
    (ComponentCategory.SSD, "2TB", 829.90, [2, 8, 19]),
    (ComponentCategory.PSU, "650", 389.90, [1, 6, 11]),
    (ComponentCategory.PSU, "850", 699.90, [2, 7, 15]),
]


async def seed_demo_prices(session: AsyncSession) -> int:
    existing_count = int(
        (await session.execute(select(func.count(PriceObservation.id)))).scalar() or 0
    )
    if existing_count > 0:
        await MarketService(session).refresh_all_metrics()
        return 0

    stores_data = [
        ("kabum", "KaBuM!"),
        ("pichau", "Pichau"),
        ("terabyte", "TerabyteShop"),
    ]
    stores: list[Store] = []
    for slug, name in stores_data:
        store = (
            await session.execute(select(Store).where(Store.slug == slug))
        ).scalar_one_or_none()
        if store is None:
            store = Store(slug=slug, name=name)
            session.add(store)
            await session.flush()
        stores.append(store)

    now = datetime.now(UTC)
    inserted = 0
    for category, pattern, base_price, days_list in DEMO_OFFERS:
        comp = (
            await session.execute(
                select(Component)
                .where(
                    Component.category == category,
                    Component.canonical_name.ilike(f"%{pattern}%"),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if comp is None:
            continue

        for idx, days_ago in enumerate(days_list):
            store = stores[idx % len(stores)]
            price_pix = round(base_price * (1.0 + (idx * 0.03)), 2)
            session.add(
                PriceObservation(
                    component_id=comp.id,
                    store_id=store.id,
                    price_pix=price_pix,
                    price_card=round(price_pix * 1.12, 2),
                    source_connector="demo_seed",
                    observed_at=now - timedelta(days=days_ago),
                )
            )
            inserted += 1

    await session.commit()
    await MarketService(session).refresh_all_metrics(now=now)
    return inserted


async def _main() -> None:
    async with async_session_factory() as session:
        count = await seed_demo_prices(session)
    print(f"Inserted demo price observations: {count}")


if __name__ == "__main__":
    asyncio.run(_main())
