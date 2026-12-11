from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import (
    Component,
    CpuSpec,
    MotherboardSpec,
    RamSpec,
)


def extract_specs_dict(component: Component) -> dict[str, Any]:
    attr_name = {
        ComponentCategory.CPU: "cpu_spec",
        ComponentCategory.GPU: "gpu_spec",
        ComponentCategory.MOTHERBOARD: "motherboard_spec",
        ComponentCategory.RAM: "ram_spec",
        ComponentCategory.SSD: "ssd_spec",
        ComponentCategory.PSU: "psu_spec",
    }.get(component.category)

    spec_obj: object | None = getattr(component, attr_name) if attr_name else None
    if spec_obj is None:
        return {}

    return {
        col.name: getattr(spec_obj, col.name)
        for col in spec_obj.__table__.columns  # type: ignore[attr-defined]
        if col.name != "component_id"
    }


class CatalogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_by_category(
        self,
        *,
        category: ComponentCategory,
        search: str | None = None,
        brand: str | None = None,
        socket: str | None = None,
        memory_type: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Component], int]:
        stmt = (
            select(Component)
            .where(Component.category == category, Component.is_active.is_(True))
            .options(
                selectinload(Component.cpu_spec),
                selectinload(Component.gpu_spec),
                selectinload(Component.motherboard_spec),
                selectinload(Component.ram_spec),
                selectinload(Component.ssd_spec),
                selectinload(Component.psu_spec),
            )
        )

        if search:
            stmt = stmt.where(Component.canonical_name.ilike(f"%{search.strip()}%"))
        if brand:
            stmt = stmt.where(func.lower(Component.brand) == brand.strip().lower())

        if socket:
            norm_socket = socket.strip().lower()
            if category == ComponentCategory.CPU:
                stmt = stmt.join(CpuSpec).where(func.lower(CpuSpec.socket) == norm_socket)
            elif category == ComponentCategory.MOTHERBOARD:
                stmt = stmt.join(MotherboardSpec).where(
                    func.lower(MotherboardSpec.socket) == norm_socket
                )

        if memory_type:
            norm_mem = memory_type.strip().lower()
            if category == ComponentCategory.MOTHERBOARD:
                if socket is None:
                    stmt = stmt.join(MotherboardSpec)
                stmt = stmt.where(func.lower(MotherboardSpec.memory_type) == norm_mem)
            elif category == ComponentCategory.RAM:
                stmt = stmt.join(RamSpec).where(func.lower(RamSpec.generation) == norm_mem)

        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = int((await self.session.execute(count_stmt)).scalar() or 0)

        paged_stmt = stmt.order_by(Component.canonical_name.asc()).limit(limit).offset(offset)
        items = list((await self.session.execute(paged_stmt)).scalars().all())
        return items, total

    async def get_by_id(
        self,
        *,
        category: ComponentCategory,
        component_id: uuid.UUID,
    ) -> Component | None:
        stmt = (
            select(Component)
            .where(Component.id == component_id, Component.category == category)
            .options(
                selectinload(Component.cpu_spec),
                selectinload(Component.gpu_spec),
                selectinload(Component.motherboard_spec),
                selectinload(Component.ram_spec),
                selectinload(Component.ssd_spec),
                selectinload(Component.psu_spec),
                selectinload(Component.aliases),
                selectinload(Component.benchmarks),
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def load_all_active_for_category(self, category: ComponentCategory) -> list[Component]:
        spec_loader = {
            ComponentCategory.CPU: selectinload(Component.cpu_spec),
            ComponentCategory.GPU: selectinload(Component.gpu_spec),
            ComponentCategory.MOTHERBOARD: selectinload(Component.motherboard_spec),
            ComponentCategory.RAM: selectinload(Component.ram_spec),
            ComponentCategory.SSD: selectinload(Component.ssd_spec),
            ComponentCategory.PSU: selectinload(Component.psu_spec),
        }[category]

        stmt = (
            select(Component)
            .where(Component.category == category, Component.is_active.is_(True))
            .options(spec_loader, selectinload(Component.benchmarks))
        )
        return list((await self.session.execute(stmt)).scalars().all())
