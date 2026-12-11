from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.core.db import get_db
from bestchoice.core.errors import AppError
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.repository import CatalogRepository, extract_specs_dict
from bestchoice.modules.market.models import SkuMarketMetric
from bestchoice.modules.optimizer.engine import BuildOptimizer
from bestchoice.modules.optimizer.schemas import (
    BuildRecommendRequest,
    BuildRecommendResponse,
    PricedCandidate,
)
from bestchoice.modules.ranking.service import RankingService

router = APIRouter(prefix="/v1/builds", tags=["builds"])


def get_build_optimizer() -> BuildOptimizer:
    return BuildOptimizer()


@router.post("/recommend", response_model=BuildRecommendResponse)
async def recommend_builds(
    request: BuildRecommendRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    optimizer: Annotated[BuildOptimizer, Depends(get_build_optimizer)],
) -> BuildRecommendResponse:
    catalog_repo = CatalogRepository(db)
    ranking_service = RankingService(db)

    rankings_map = await ranking_service.get_latest_rankings_map()
    market_map = {
        m.component_id: m
        for m in (await db.execute(select(SkuMarketMetric))).scalars().all()
    }

    candidates_by_category: dict[ComponentCategory, list[PricedCandidate]] = {}
    for category in ComponentCategory:
        comps = await catalog_repo.load_all_active_for_category(category)
        owned_id = request.owned_parts.get(category)
        cat_candidates: list[PricedCandidate] = []
        for comp in comps:
            ranking = rankings_map.get(comp.id)
            metric = market_map.get(comp.id)
            is_owned = owned_id == comp.id
            price = metric.best_price_now if metric and metric.best_price_now else 0.0

            cat_candidates.append(
                PricedCandidate(
                    component_id=comp.id,
                    category=category,
                    name=comp.canonical_name,
                    specs=extract_specs_dict(comp),
                    composite_score=ranking.composite_score if ranking else 50.0,
                    gaming_score=ranking.gaming_score if ranking else 50.0,
                    productivity_score=ranking.productivity_score if ranking else 50.0,
                    longevity_score=ranking.longevity_score if ranking else 50.0,
                    tier=ranking.tier if ranking else "C",
                    resolution_scores=ranking.resolution_scores if ranking else {},
                    market_status=metric.market_status if metric else "dead_retail",
                    price_brl=price,
                    median_price_30d=metric.median_price_30d if metric else None,
                    p20_price_90d=metric.p20_price_90d if metric else None,
                    is_owned=is_owned,
                )
            )
        if owned_id is not None and not any(c.component_id == owned_id for c in cat_candidates):
            raise AppError(
                code="owned_component_not_found",
                title="Owned Component Not Found",
                detail=f"Owned {category.value} '{owned_id}' was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        candidates_by_category[category] = cat_candidates

    builds = optimizer.recommend(
        candidates_by_category=candidates_by_category,
        request=request,
    )
    return BuildRecommendResponse(
        items=builds,
        total=len(builds),
        budget=request.budget,
        strategy=request.strategy,
    )
