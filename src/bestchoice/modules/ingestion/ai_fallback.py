from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
from pydantic import BaseModel, Field

from bestchoice.core.config import settings


class AiExtractedCandidate(BaseModel):
    category: str = Field(..., pattern="^(cpu|gpu|motherboard|ram|ssd|psu)$")
    canonical_name: str
    specs: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(..., ge=0.0, le=1.0)


class CircuitBreakerOpenError(RuntimeError):
    pass


class OpenRouterFallbackClient:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        max_retries: int = 2,
        failure_threshold: int = 3,
        daily_budget_calls: int | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.openrouter_api_key
        self.model = model or settings.openrouter_model
        self.base_url = (base_url or settings.openrouter_base_url).rstrip("/")
        self.max_retries = max_retries
        self.failure_threshold = failure_threshold
        self.daily_budget_calls = (
            daily_budget_calls
            if daily_budget_calls is not None
            else settings.openrouter_daily_budget_calls
        )
        self._http_client = http_client
        self._consecutive_failures = 0
        self._calls_today = 0

    @property
    def is_circuit_open(self) -> bool:
        return self._consecutive_failures >= self.failure_threshold

    async def extract_candidate(self, raw_text: str) -> AiExtractedCandidate | None:
        if not self.api_key:
            return None
        if self.is_circuit_open:
            raise CircuitBreakerOpenError("OpenRouter circuit breaker is open.")
        if self._calls_today >= self.daily_budget_calls:
            return None

        payload = {
            "model": self.model,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Extract PC hardware component details as strict JSON with keys: "
                        "category (cpu|gpu|motherboard|ram|ssd|psu), "
                        "canonical_name, specs, confidence."
                    ),
                },
                {"role": "user", "content": raw_text[:1000]},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                self._calls_today += 1
                if self._http_client is not None:
                    resp = await self._http_client.post(
                        f"{self.base_url}/chat/completions", json=payload, headers=headers
                    )
                else:
                    async with httpx.AsyncClient(timeout=15.0) as client:
                        resp = await client.post(
                            f"{self.base_url}/chat/completions", json=payload, headers=headers
                        )
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                parsed = json.loads(content)
                result = AiExtractedCandidate.model_validate(parsed)
                self._consecutive_failures = 0
                return result
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(0.05 * (2**attempt))

        self._consecutive_failures += 1
        if last_exc is not None:
            return None
        return None
