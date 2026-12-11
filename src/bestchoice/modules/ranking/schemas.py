from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict


@dataclass(frozen=True, slots=True)
class RankedComponentOutput:
    component_id: uuid.UUID
    gaming_score: float
    productivity_score: float
    efficiency_score: float
    longevity_score: float
    composite_score: float
    tier: str
    confidence_level: str
    resolution_scores: dict[str, float] = field(default_factory=dict)
    breakdown: dict[str, Any] = field(default_factory=dict)


class ComponentRankingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    component_id: uuid.UUID
    gaming_score: float
    productivity_score: float
    efficiency_score: float
    longevity_score: float
    composite_score: float
    tier: str
    confidence_level: str
    resolution_scores: dict[str, float]
    breakdown: dict[str, Any]
