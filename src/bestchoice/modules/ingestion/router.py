from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.core.db import get_db
from bestchoice.core.security import require_admin_api_key
from bestchoice.modules.ingestion.jobs import JobQueueService
from bestchoice.modules.ingestion.tech_sources import TechnicalRefreshService

router = APIRouter(
    prefix="/v1/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin_api_key)],
)


class SyncTriggerRequest(BaseModel):
    connector: Literal["telegram", "kabum", "terabyte"] = "telegram"
    limit: int = Field(default=50, ge=1, le=200)


class RankingTriggerRequest(BaseModel):
    version: str = "2.0.0"
    notes: str | None = None


class JobQueuedResponse(BaseModel):
    job_id: uuid.UUID
    job_type: str
    status: str


class BenchmarkFeedItem(BaseModel):
    name: str
    source: str
    metric_name: str
    value: float


class BenchmarkImportRequest(BaseModel):
    items: list[BenchmarkFeedItem] = Field(..., min_length=1, max_length=500)


class BenchmarkImportResponse(BaseModel):
    updated: int
    not_found: int


@router.post(
    "/ingestion/sync",
    response_model=JobQueuedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_ingestion_sync(
    payload: SyncTriggerRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JobQueuedResponse:
    job = await JobQueueService(db).enqueue(
        job_type="sync_offers",
        payload=payload.model_dump(),
    )
    return JobQueuedResponse(job_id=job.id, job_type=job.job_type, status=job.status)


@router.post(
    "/ranking/recompute",
    response_model=JobQueuedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_ranking_recompute(
    payload: RankingTriggerRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JobQueuedResponse:
    job = await JobQueueService(db).enqueue(
        job_type="recompute_ranking",
        payload=payload.model_dump(),
    )
    return JobQueuedResponse(job_id=job.id, job_type=job.job_type, status=job.status)


@router.post(
    "/catalog/refresh-sources",
    response_model=JobQueuedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def trigger_tech_sources_refresh(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JobQueuedResponse:
    job = await JobQueueService(db).enqueue(job_type="refresh_technical_sources", payload={})
    return JobQueuedResponse(job_id=job.id, job_type=job.job_type, status=job.status)


@router.post(
    "/catalog/import-benchmarks",
    response_model=BenchmarkImportResponse,
)
async def import_benchmarks_feed(
    payload: BenchmarkImportRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BenchmarkImportResponse:
    result = await TechnicalRefreshService(db).import_benchmarks_feed(
        [item.model_dump() for item in payload.items]
    )
    return BenchmarkImportResponse(**result)
