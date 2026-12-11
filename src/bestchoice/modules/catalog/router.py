from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.core.db import get_db
from bestchoice.core.errors import AppError
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.repository import CatalogRepository, extract_specs_dict
from bestchoice.modules.catalog.schemas import (
    BenchmarkItem,
    ComponentDetail,
    ComponentListResponse,
    ComponentSummary,
)

router = APIRouter(prefix="/v1/components", tags=["catalog"])


def get_catalog_repository(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> CatalogRepository:
    return CatalogRepository(db)


@router.get("/{category}", response_model=ComponentListResponse)
async def list_components(
    category: ComponentCategory,
    repo: Annotated[CatalogRepository, Depends(get_catalog_repository)],
    search: str | None = Query(default=None, min_length=1, max_length=120),
    brand: str | None = Query(default=None, min_length=1, max_length=60),
    socket: str | None = Query(default=None, min_length=1, max_length=40),
    memory_type: str | None = Query(default=None, min_length=1, max_length=20),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ComponentListResponse:
    items, total = await repo.list_by_category(
        category=category,
        search=search,
        brand=brand,
        socket=socket,
        memory_type=memory_type,
        limit=limit,
        offset=offset,
    )
    return ComponentListResponse(
        items=[
            ComponentSummary(
                id=item.id,
                category=item.category,
                slug=item.slug,
                canonical_name=item.canonical_name,
                brand=item.brand,
                sku_code=item.sku_code,
                is_active=item.is_active,
                specs=extract_specs_dict(item),
            )
            for item in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{category}/{component_id}", response_model=ComponentDetail)
async def get_component_detail(
    category: ComponentCategory,
    component_id: uuid.UUID,
    repo: Annotated[CatalogRepository, Depends(get_catalog_repository)],
) -> ComponentDetail:
    component = await repo.get_by_id(category=category, component_id=component_id)
    if component is None:
        raise AppError(
            code="component_not_found",
            title="Component Not Found",
            detail=f"{category.value} '{component_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    return ComponentDetail(
        id=component.id,
        category=component.category,
        slug=component.slug,
        canonical_name=component.canonical_name,
        brand=component.brand,
        sku_code=component.sku_code,
        is_active=component.is_active,
        release_year=component.release_year,
        msrp_usd=component.msrp_usd,
        specs=extract_specs_dict(component),
        aliases=[alias.alias_name for alias in component.aliases],
        benchmarks=[BenchmarkItem.model_validate(b) for b in component.benchmarks],
    )
