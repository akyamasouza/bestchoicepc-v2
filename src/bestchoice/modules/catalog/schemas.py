from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from bestchoice.modules.catalog.enums import ComponentCategory


class BenchmarkItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    metric_name: str
    value: float
    measured_at: datetime


class ComponentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: ComponentCategory
    slug: str
    canonical_name: str
    brand: str | None = None
    sku_code: str | None = None
    is_active: bool
    specs: dict[str, Any] = {}


class ComponentDetail(ComponentSummary):
    release_year: int | None = None
    msrp_usd: float | None = None
    aliases: list[str] = []
    benchmarks: list[BenchmarkItem] = []


class ComponentListResponse(BaseModel):
    items: list[ComponentSummary]
    total: int
    limit: int
    offset: int
