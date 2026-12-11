from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bestchoice.core.config import settings
from bestchoice.core.db import Base, get_db
from bestchoice.main import create_app
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import Component, ComponentAlias
from bestchoice.modules.ingestion.ai_fallback import (
    CircuitBreakerOpenError,
    OpenRouterFallbackClient,
)
from bestchoice.modules.ingestion.connectors import RawOfferPayload
from bestchoice.modules.ingestion.jobs import IngestionPipelineService, JobQueueService
from bestchoice.modules.ingestion.matcher import (
    DeterministicCatalogMatcher,
    parse_offer_text,
    passes_variant_guardrail,
)
from bestchoice.modules.ingestion.models import CatalogCandidate
from bestchoice.modules.market.models import PriceObservation


def test_parse_offer_text_and_variant_guardrail() -> None:
    raw = (
        "Placa de Video RTX 4060 8GB - KaBuM!\n"
        "R$ 1.899,90 no Pix ou R$ 2.199,00 no cartao\n"
        "https://www.kabum.com.br/produto/12345"
    )
    parsed = parse_offer_text(raw)
    assert parsed.store_slug == "kabum"
    assert parsed.price_pix == 1899.90
    assert parsed.price_card == 2199.00
    assert parsed.url == "https://www.kabum.com.br/produto/12345"

    assert passes_variant_guardrail("RTX 4060 8GB", "GeForce RTX 4060") is True
    assert passes_variant_guardrail("RTX 4060 8GB", "GeForce RTX 4060 Ti") is False
    assert passes_variant_guardrail("RTX 5070 12GB GDDR7 Gaming OC", "GeForce RTX 5070") is True
    assert passes_variant_guardrail("RTX 5070 12GB GDDR7 Gaming OC", "GeForce RTX 5070 Ti") is False
    assert passes_variant_guardrail("Fonte XPG Core Reactor II VE, 850W, 80 Plus Gold", "XPG Core Reactor II VE 850") is True
    assert passes_variant_guardrail("Fonte XPG Core Reactor II VE, 850W", "XPG Core Reactor II VE 750") is False
    assert passes_variant_guardrail(
        "Memoria Kingston Fury Beast, RGB, 8GB (1x8GB), DDR5, 5600MHz",
        "Memória RAM Kingston Fury Beast, 128GB (4x32GB), 5600MHz, DDR5",
    ) is False
    assert passes_variant_guardrail("Ryzen 5 5600", "AMD Ryzen 5 5600X3D") is False


async def test_ai_fallback_retry_and_circuit_breaker() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            return httpx.Response(429, json={"error": "rate limit"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "category": "gpu",
                                    "canonical_name": "Radeon RX 9070 XT",
                                    "specs": {"vram_mb": 16384},
                                    "confidence": 0.91,
                                }
                            )
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = OpenRouterFallbackClient(
            api_key="test-key",
            max_retries=2,
            failure_threshold=2,
            http_client=http_client,
        )
        candidate = await client.extract_candidate("Radeon RX 9070 XT 16GB R$ 4.999")
        assert candidate is not None
        assert candidate.canonical_name == "Radeon RX 9070 XT"
        assert attempts == 2

    def failing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "down"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(failing_handler)) as http_client:
        client = OpenRouterFallbackClient(
            api_key="test-key",
            max_retries=0,
            failure_threshold=2,
            http_client=http_client,
        )
        assert await client.extract_candidate("x") is None
        assert await client.extract_candidate("y") is None
        assert client.is_circuit_open is True
        with pytest.raises(CircuitBreakerOpenError):
            await client.extract_candidate("z")


class _StubConnector:
    source_name = "stub"

    def __init__(self, payloads: list[RawOfferPayload]) -> None:
        self._payloads = payloads

    async def fetch_recent(self, *, limit: int = 50) -> list[RawOfferPayload]:
        return self._payloads[:limit]


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session
    await engine.dispose()


async def test_ingestion_pipeline_and_admin_endpoints(db_session: AsyncSession) -> None:
    gpu = Component(
        category=ComponentCategory.GPU,
        slug="gpu-rtx-4060",
        canonical_name="GeForce RTX 4060",
        sku_code="RTX4060-8G",
    )
    db_session.add(gpu)
    await db_session.flush()
    db_session.add(
        ComponentAlias(
            component_id=gpu.id,
            alias_name="GeForce RTX 4060",
            normalized_alias="geforce rtx 4060",
        )
    )
    await db_session.commit()

    def ai_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "category": "ssd",
                                    "canonical_name": "SSD Novo 2TB",
                                    "specs": {"capacity_gb": 2000},
                                    "confidence": 0.85,
                                }
                            )
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(ai_handler)) as http_client:
        ai_client = OpenRouterFallbackClient(api_key="test-key", http_client=http_client)
        pipeline = IngestionPipelineService(
            db_session,
            matcher=DeterministicCatalogMatcher(db_session),
            ai_client=ai_client,
        )
        connector = _StubConnector(
            [
                RawOfferPayload(
                    source_connector="stub",
                    external_id="1",
                    raw_text="GeForce RTX 4060\nR$ 1.850,00 no Pix na Pichau",
                    observed_at=datetime.now(UTC),
                ),
                RawOfferPayload(
                    source_connector="stub",
                    external_id="2",
                    raw_text="SSD Desconhecido 2TB Gen5\nR$ 999,00 na Kabum",
                    observed_at=datetime.now(UTC),
                ),
            ]
        )
        stats = await pipeline.run_connector(connector)

    assert stats["matched"] == 1
    assert stats["candidates"] == 1

    obs = (await db_session.execute(select(PriceObservation))).scalars().all()
    assert len(obs) == 1
    assert obs[0].price_pix == 1850.0

    cands = (await db_session.execute(select(CatalogCandidate))).scalars().all()
    assert len(cands) == 1
    assert cands[0].proposed_name == "SSD Novo 2TB"

    # Test JobQueue + Admin API Key
    app = create_app()

    async def _override_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        unauth = await client.post("/v1/admin/ingestion/sync", json={"limit": 10})
        assert unauth.status_code == 401
        assert unauth.json()["code"] == "unauthorized"

        auth = await client.post(
            "/v1/admin/ranking/recompute",
            json={"version": "2.0.1"},
            headers={"X-API-Key": settings.admin_api_key},
        )
        assert auth.status_code == 202
        job_id = auth.json()["job_id"]

    claimed = await JobQueueService(db_session).claim_next()
    assert claimed is not None
    assert str(claimed.id) == job_id
