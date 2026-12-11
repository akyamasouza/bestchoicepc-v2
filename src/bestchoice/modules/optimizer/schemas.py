from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.compatibility.schemas import CompatibilityIssue


class BuildRecommendRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "budget": 6000,
                "use_case": "aaa",
                "resolution": "1080p",
                "strategy": "balanced",
                "reserve_for_case_cooler_brl": 0.0,
                "limit": 5,
            }
        }
    )

    budget: float = Field(..., gt=500.0, description="Total PC budget in BRL")
    use_case: Literal["competitive", "aaa", "hybrid", "value"] = "value"
    resolution: Literal["1080p", "1440p", "4k"] = "1080p"
    strategy: Literal["best_value_now", "balanced", "upgrade_path"] = "balanced"
    reserve_for_case_cooler_brl: float = Field(
        default=0.0,
        ge=0.0,
        description="Optional BRL reserve for case and CPU cooler outside the 6 core parts",
    )
    owned_parts: dict[ComponentCategory, uuid.UUID] = Field(default_factory=dict)
    limit: int = Field(default=5, ge=1, le=10)
    include_stale: bool = False


class RecommendedPart(BaseModel):
    component_id: uuid.UUID
    category: ComponentCategory
    name: str
    price_brl: float
    owned: bool
    market_status: str
    composite_score: float
    tier: str


class BuildScoreBreakdown(BaseModel):
    build_performance_score: float
    value_for_money_score: float
    market_health_score: float
    component_quality_score: float
    longevity_score: float


class RecommendedBuild(BaseModel):
    final_score: float
    label: str
    total_build_cost_brl: float
    purchase_cost_brl: float
    platform: str
    score_breakdown: BuildScoreBreakdown
    parts: dict[str, RecommendedPart]
    warnings: list[CompatibilityIssue]
    reasons: list[str]


class BuildRecommendResponse(BaseModel):
    items: list[RecommendedBuild]
    total: int
    budget: float
    strategy: str


@dataclass(frozen=True, slots=True)
class PricedCandidate:
    component_id: uuid.UUID
    category: ComponentCategory
    name: str
    specs: dict[str, Any]
    composite_score: float
    gaming_score: float
    productivity_score: float
    longevity_score: float
    tier: str
    resolution_scores: dict[str, float] = field(default_factory=dict)
    market_status: str = "active"
    price_brl: float = 0.0
    median_price_30d: float | None = None
    p20_price_90d: float | None = None
    is_owned: bool = False
