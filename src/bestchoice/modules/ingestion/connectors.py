from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class RawOfferPayload:
    source_connector: str
    external_id: str
    raw_text: str
    observed_at: datetime
    url: str | None = None


class OfferConnector(Protocol):
    source_name: str

    async def fetch_recent(self, *, limit: int = 50) -> list[RawOfferPayload]: ...


class TelegramConnector:
    source_name = "telegram"

    def __init__(
        self,
        *,
        api_id: int | None,
        api_hash: str,
        session_path: str,
        channel: str,
    ) -> None:
        self.api_id = api_id
        self.api_hash = api_hash
        self.session_path = session_path
        self.channel = channel

    async def fetch_recent(self, *, limit: int = 50) -> list[RawOfferPayload]:
        if not self.api_id or not self.api_hash:
            return []

        from telethon import TelegramClient  # type: ignore[import-untyped]

        payloads: list[RawOfferPayload] = []
        async with TelegramClient(self.session_path, self.api_id, self.api_hash) as client:
            async for msg in client.iter_messages(self.channel, limit=limit):
                text = getattr(msg, "message", None)
                if not text:
                    continue
                payloads.append(
                    RawOfferPayload(
                        source_connector=self.source_name,
                        external_id=f"{self.channel}:{msg.id}",
                        raw_text=text,
                        observed_at=msg.date,
                    )
                )
        return payloads
