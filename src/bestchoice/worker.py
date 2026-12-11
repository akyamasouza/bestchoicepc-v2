import asyncio
import contextlib
import logging
import signal
import time

from bestchoice.core.config import settings
from bestchoice.core.db import async_session_factory
from bestchoice.core.logging import configure_logging
from bestchoice.modules.ingestion.cloakbrowser_pichau import PichauCloakBrowserConnector
from bestchoice.modules.ingestion.connectors import (
    KabumRetailConnector,
    OfferConnector,
    TelegramConnector,
    TerabyteRetailConnector,
)
from bestchoice.modules.ingestion.jobs import IngestionPipelineService, JobQueueService
from bestchoice.modules.ingestion.tech_sources import (
    CybeneticsConnector,
    SsdTesterConnector,
    TechnicalRefreshService,
)
from bestchoice.modules.market.service import MarketService
from bestchoice.modules.ranking.service import RankingService

logger = logging.getLogger("bestchoice.worker")
_DAILY_SYNC_SECONDS = 24 * 3600
_WEEKLY_TECH_SECONDS = 7 * 24 * 3600


async def process_next_job() -> bool:
    async with async_session_factory() as session:
        queue = JobQueueService(session)
        job = await queue.claim_next()
        if job is None:
            return False

        try:
            if job.job_type == "sync_offers":
                connector_name = str(job.payload.get("connector", "telegram"))
                connector: OfferConnector
                if connector_name == "kabum":
                    connector = KabumRetailConnector()
                elif connector_name == "terabyte":
                    connector = TerabyteRetailConnector()
                elif connector_name == "pichau":
                    connector = PichauCloakBrowserConnector(
                        license_key=(
                            settings.cloakbrowser_license_key
                            or settings.cloakbrowser_api_key
                        ),
                    )
                else:
                    connector = TelegramConnector(
                        api_id=settings.telegram_api_id,
                        api_hash=settings.telegram_api_hash,
                        session_path=settings.telegram_session_path,
                        channel=settings.telegram_default_channel,
                    )
                limit = int(job.payload.get("limit", 50))
                stats = await IngestionPipelineService(session).run_connector(
                    connector, limit=limit
                )
                logger.info(
                    "Job %s sync_offers (%s) finished: %s", job.id, connector_name, stats
                )
            elif job.job_type == "recompute_ranking":
                version = str(job.payload.get("version", "2.0.0"))
                notes = job.payload.get("notes")
                run = await RankingService(session).recompute_all(version=version, notes=notes)
                logger.info("Job %s recompute_ranking finished: run=%s", job.id, run.id)
            elif job.job_type == "refresh_market":
                count = await MarketService(session).refresh_all_metrics()
                logger.info("Job %s refresh_market finished: %d skus", job.id, count)
            elif job.job_type == "refresh_technical_sources":
                report = await TechnicalRefreshService(session).refresh_from_connectors(
                    [CybeneticsConnector(), SsdTesterConnector()]
                )
                logger.info("Job %s refresh_technical_sources finished: %s", job.id, report)
                if any(v.get("status") == "ok" for v in report.values()):
                    run = await RankingService(session).recompute_all(
                        version="2.0.0",
                        notes="Auto recompute after technical sources refresh",
                    )
                    logger.info("Auto recompute_ranking finished: run=%s", run.id)
            else:
                raise ValueError(f"Unknown job_type: {job.job_type}")

            await queue.mark_done(job.id)
        except Exception as exc:
            logger.exception("Job %s failed", job.id)
            await queue.mark_failed(job.id, str(exc))
        return True


async def _enqueue_periodic_jobs(
    last_daily: float, last_weekly: float
) -> tuple[float, float]:
    now = time.monotonic()
    if now - last_daily >= _DAILY_SYNC_SECONDS:
        async with async_session_factory() as session:
            queue = JobQueueService(session)
            await queue.enqueue(job_type="sync_offers", payload={"connector": "kabum", "limit": 60})
            await queue.enqueue(
                job_type="sync_offers", payload={"connector": "terabyte", "limit": 60}
            )
            await queue.enqueue(
                job_type="sync_offers", payload={"connector": "pichau", "limit": 40}
            )
            await queue.enqueue(
                job_type="sync_offers", payload={"connector": "telegram", "limit": 100}
            )
        last_daily = now
    if now - last_weekly >= _WEEKLY_TECH_SECONDS:
        async with async_session_factory() as session:
            await JobQueueService(session).enqueue(job_type="refresh_technical_sources")
        last_weekly = now
    return last_daily, last_weekly


async def run_worker_loop(stop_event: asyncio.Event) -> None:
    logger.info("Worker started in env=%s", settings.app_env)
    last_daily = time.monotonic()
    last_weekly = time.monotonic()

    while not stop_event.is_set():
        processed = await process_next_job()
        if processed:
            continue
        last_daily, last_weekly = await _enqueue_periodic_jobs(last_daily, last_weekly)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=5.0)
    logger.info("Worker stopped gracefully")


def main() -> None:
    configure_logging(settings.log_level)
    stop_event = asyncio.Event()

    async def _runner() -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(sig, stop_event.set)
        await run_worker_loop(stop_event)

    asyncio.run(_runner())


if __name__ == "__main__":
    main()
