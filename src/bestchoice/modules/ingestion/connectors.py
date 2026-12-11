from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

import httpx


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


class KabumRetailConnector:
    source_name = "kabum"
    base_url = "https://servicespub.prod.api.aws.grupokabum.com.br/catalog/v2/products-by-category"
    category_paths = (
        "hardware/processadores",
        "hardware/placa-de-video-vga",
        "hardware/placas-mae",
        "hardware/memoria-ram",
        "hardware/ssd-2-5",
        "hardware/fontes",
    )

    def __init__(self, *, http_client: httpx.AsyncClient | None = None) -> None:
        self._http_client = http_client

    async def fetch_recent(self, *, limit: int = 50) -> list[RawOfferPayload]:
        per_category = max(1, min(30, limit // len(self.category_paths) or 5))
        now = datetime.now(UTC)
        payloads: list[RawOfferPayload] = []
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

        own_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(timeout=15.0, headers=headers)
        try:
            for cat_path in self.category_paths:
                url = (
                    f"{self.base_url}/{cat_path}"
                    f"?page_number=1&page_size={per_category}&facet_filters=&sort=most_searched"
                )
                resp = await client.get(url)
                resp.raise_for_status()
                items = resp.json().get("data", [])
                for item in items:
                    attrs = item.get("attributes", {})
                    if not attrs.get("available"):
                        continue
                    title = str(attrs.get("title") or "").strip()
                    price_pix = attrs.get("price_with_discount") or attrs.get("price")
                    price_card = attrs.get("price") or price_pix
                    if not title or not price_pix:
                        continue
                    prod_id = item.get("id")
                    prod_url = f"https://www.kabum.com.br/produto/{prod_id}"
                    pix_str = f"{float(price_pix):.2f}".replace(".", ",")
                    card_str = f"{float(price_card):.2f}".replace(".", ",")
                    raw_text = (
                        f"{title}\n"
                        f"R$ {pix_str} no pix ou R$ {card_str} no cartao\n"
                        f"{prod_url}"
                    )
                    payloads.append(
                        RawOfferPayload(
                            source_connector=self.source_name,
                            external_id=f"kabum:{prod_id}:{now.strftime('%Y%m%d')}",
                            raw_text=raw_text,
                            observed_at=now,
                            url=prod_url,
                        )
                    )
        finally:
            if own_client:
                await client.aclose()

        return payloads[:limit]


class TerabyteRetailConnector:
    source_name = "terabyte"
    base_url = "https://www.terabyteshop.com.br"
    category_paths = (
        "hardware/processadores",
        "hardware/placas-de-video",
        "hardware/placas-mae",
        "hardware/memorias",
        "hardware/hard-disk",
        "hardware/fontes",
    )

    def __init__(self, *, http_client: httpx.AsyncClient | None = None) -> None:
        self._http_client = http_client

    async def fetch_recent(self, *, limit: int = 50) -> list[RawOfferPayload]:
        per_category = max(1, limit // len(self.category_paths))
        now = datetime.now(UTC)
        payloads: list[RawOfferPayload] = []
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        }

        own_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(
            timeout=20.0, headers=headers, follow_redirects=True
        )
        try:
            for cat_path in self.category_paths:
                resp = await client.get(f"{self.base_url}/{cat_path}")
                if resp.status_code != 200:
                    continue
                cards = resp.text.split('<div class="product-item__box">')[1:]
                added = 0
                for card in cards:
                    if added >= per_category:
                        break
                    link_match = re.search(
                        r'class="product-item__name"\s+href="(https://www\.terabyteshop\.com\.br/produto/(\d+)/[^"]+)"\s+title="([^"]+)"',
                        card,
                    )
                    price_match = re.search(
                        r'class="product-item__new-price">\s*<span>\s*R\$\s*([\d\.]+,\d{2})\s*</span>',
                        card,
                    )
                    if not link_match or not price_match:
                        continue
                    prod_url = link_match.group(1)
                    prod_id = link_match.group(2)
                    title = html_lib.unescape(link_match.group(3)).strip()
                    pix_str = price_match.group(1)

                    card_match = re.search(
                        r'class="product-item__juros">\s*<span>(\d+)x</span>\s*<small>[^<]*</small>\s*<span>\s*R\$\s*([\d\.]+,\d{2})\s*</span>',
                        card,
                    )
                    if card_match:
                        installments = int(card_match.group(1))
                        inst_val = float(card_match.group(2).replace(".", "").replace(",", "."))
                        card_str = f"{installments * inst_val:.2f}".replace(".", ",")
                    else:
                        card_str = pix_str

                    raw_text = (
                        f"{title}\n"
                        f"R$ {pix_str} no pix ou R$ {card_str} no cartao\n"
                        f"{prod_url}"
                    )
                    payloads.append(
                        RawOfferPayload(
                            source_connector=self.source_name,
                            external_id=f"terabyte:{prod_id}:{now.strftime('%Y%m%d')}",
                            raw_text=raw_text,
                            observed_at=now,
                            url=prod_url,
                        )
                    )
                    added += 1
        finally:
            if own_client:
                await client.aclose()

        return payloads[:limit]
