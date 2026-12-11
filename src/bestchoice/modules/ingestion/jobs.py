from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.modules.ingestion.ai_fallback import OpenRouterFallbackClient
from bestchoice.modules.ingestion.connectors import OfferConnector
from bestchoice.modules.ingestion.matcher import DeterministicCatalogMatcher, parse_offer_text
from bestchoice.modules.ingestion.models import CatalogCandidate, IngestionJob, RawIngestionItem
from bestchoice.modules.market.models import PriceObservation, Store
from bestchoice.modules.market.service import MarketService


class JobQueueService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def enqueue(
        self,
        *,
        job_type: str,
        payload: dict[str, Any] | None = None,
    ) -> IngestionJob:
        job = IngestionJob(job_type=job_type, payload=payload or {}, status="queued")
        self.session.add(job)
        await self.session.commit()
        await self.session.refresh(job)
        return job

    async def claim_next(self) -> IngestionJob | None:
        now = datetime.now(UTC)
        stmt = (
            select(IngestionJob)
            .where(IngestionJob.status == "queued", IngestionJob.run_after <= now)
            .order_by(IngestionJob.created_at.asc())
            .limit(1)
        )
        dialect = self.session.bind.dialect.name if self.session.bind else "sqlite"
        if dialect == "postgresql":
            stmt = stmt.with_for_update(skip_locked=True)

        job = (await self.session.execute(stmt)).scalar_one_or_none()
        if job is None:
            return None

        job.status = "running"
        job.attempts += 1
        job.updated_at = now
        await self.session.commit()
        return job

    async def mark_done(self, job_id: uuid.UUID) -> None:
        job = await self.session.get(IngestionJob, job_id)
        if job is not None:
            job.status = "done"
            job.updated_at = datetime.now(UTC)
            await self.session.commit()

    async def mark_failed(self, job_id: uuid.UUID, error: str) -> None:
        job = await self.session.get(IngestionJob, job_id)
        if job is None:
            return
        job.last_error = error[:2000]
        now = datetime.now(UTC)
        if job.attempts < job.max_attempts:
            job.status = "queued"
            job.run_after = now + timedelta(seconds=30 * job.attempts)
        else:
            job.status = "failed"
        job.updated_at = now
        await self.session.commit()


class IngestionPipelineService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        matcher: DeterministicCatalogMatcher | None = None,
        ai_client: OpenRouterFallbackClient | None = None,
    ) -> None:
        self.session = session
        self.matcher = matcher or DeterministicCatalogMatcher(session)
        self.ai_client = ai_client or OpenRouterFallbackClient()

    async def run_connector(
        self,
        connector: OfferConnector,
        *,
        limit: int = 50,
    ) -> dict[str, int]:
        payloads = await connector.fetch_recent(limit=limit)
        stats = {"fetched": len(payloads), "matched": 0, "candidates": 0, "skipped": 0}

        for item in payloads:
            exists = (
                await self.session.execute(
                    select(RawIngestionItem.id).where(
                        RawIngestionItem.source_connector == item.source_connector,
                        RawIngestionItem.external_id == item.external_id,
                    )
                )
            ).scalar_one_or_none()
            if exists is not None:
                stats["skipped"] += 1
                continue

            parsed = parse_offer_text(item.raw_text, fallback_url=item.url)
            outcome = await self.matcher.match(parsed)

            raw_row = RawIngestionItem(
                source_connector=item.source_connector,
                external_id=item.external_id,
                raw_text=item.raw_text,
                parsed_title=parsed.title,
                parsed_store=parsed.store_slug,
                parsed_price_pix=parsed.price_pix,
                parsed_price_card=parsed.price_card,
                parsed_url=parsed.url,
                status="matched" if outcome.component_id else "candidate",
                matched_component_id=outcome.component_id,
            )
            self.session.add(raw_row)
            await self.session.flush()

            if outcome.component_id is not None and (
                parsed.price_card is not None or parsed.price_pix is not None
            ):
                store_slug = parsed.store_slug or "unknown"
                store = (
                    await self.session.execute(select(Store).where(Store.slug == store_slug))
                ).scalar_one_or_none()
                if store is None:
                    store = Store(slug=store_slug, name=store_slug.capitalize())
                    self.session.add(store)
                    await self.session.flush()

                price_card = float(parsed.price_card or parsed.price_pix or 0.0)
                if price_card > 0:
                    self.session.add(
                        PriceObservation(
                            component_id=outcome.component_id,
                            store_id=store.id,
                            price_pix=parsed.price_pix,
                            price_card=price_card,
                            url=parsed.url,
                            source_connector=item.source_connector,
                            observed_at=item.observed_at,
                        )
                    )
                stats["matched"] += 1
            else:
                ai_cand = None
                try:
                    ai_cand = await self.ai_client.extract_candidate(item.raw_text)
                except Exception:
                    ai_cand = None

                if ai_cand is not None:
                    self.session.add(
                        CatalogCandidate(
                            raw_item_id=raw_row.id,
                            proposed_category=ai_cand.category,
                            proposed_name=ai_cand.canonical_name,
                            proposed_specs=ai_cand.specs,
                            confidence=ai_cand.confidence,
                            status="pending_review",
                        )
                    )
                    stats["candidates"] += 1

        await self.session.commit()
        if stats["matched"] > 0:
            await MarketService(self.session).refresh_all_metrics()
        return stats
