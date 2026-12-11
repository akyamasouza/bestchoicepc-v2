from __future__ import annotations

import asyncio
import hashlib
import html as html_lib
import logging
import os
import re
import threading
from datetime import UTC, datetime
from urllib.parse import quote_plus

from cloakbrowser import launch

from bestchoice.modules.ingestion.connectors import RawOfferPayload

logger = logging.getLogger("bestchoice.ingestion.pichau_cloak")

_CLOAK_LOCK = threading.Lock()
_PICHAU_BASE_URL = "https://www.pichau.com.br"
_CATEGORIES = (
    "hardware/processadores",
    "hardware/placa-de-video",
    "hardware/memorias",
    "hardware/fonte",
    "hardware/ssd",
)
_ANCHOR_RE = re.compile(
    r'<a[^>]+href=["\'](/[^"\']+)["\'][^>]*>(.*?)</a>',
    re.DOTALL | re.IGNORECASE,
)
_PRICE_RE = re.compile(r"R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2})")
_PIX_PRICE_RE = re.compile(
    r"(?:por\s+)?R\$\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2})\s*(?:À\s*vista|no\s*pix)",
    re.IGNORECASE,
)
_TAG_RE = re.compile(r"<[^>]+>")
_TITLE_TAG_RE = re.compile(r"<h[1-6][^>]*>(.*?)</h[1-6]>", re.DOTALL | re.IGNORECASE)


def _strip_tags(fragment: str) -> str:
    text = _TAG_RE.sub(" ", fragment)
    return " ".join(html_lib.unescape(text).split())


def _parse_pichau_cards(
    page_html: str,
    *,
    source_name: str,
    observed_at: datetime,
    limit: int,
) -> list[RawOfferPayload]:
    payloads: list[RawOfferPayload] = []
    seen_urls: set[str] = set()
    unescaped_html = html_lib.unescape(page_html)

    for match in _ANCHOR_RE.finditer(unescaped_html):
        if len(payloads) >= limit:
            break

        rel_url, inner_html = match.group(1), match.group(2)
        if rel_url.startswith("//") or "?" in rel_url:
            continue

        card_text = _strip_tags(inner_html)
        price_match = _PIX_PRICE_RE.search(card_text) or _PRICE_RE.search(card_text)
        if not price_match:
            continue

        title_match = _TITLE_TAG_RE.search(inner_html)
        title = _strip_tags(title_match.group(1)) if title_match else card_text
        if len(title) < 8:
            continue

        prod_url = f"{_PICHAU_BASE_URL}{rel_url}"
        if prod_url in seen_urls:
            continue
        seen_urls.add(prod_url)

        pix_str = price_match.group(1)
        prod_slug = hashlib.sha1(prod_url.encode("utf-8")).hexdigest()[:12]
        raw_text = f"{title}\nR$ {pix_str} no pix\n{prod_url}"

        payloads.append(
            RawOfferPayload(
                source_connector=source_name,
                external_id=f"pichau:{prod_slug}:{observed_at.strftime('%Y%m%d')}",
                raw_text=raw_text,
                observed_at=observed_at,
                url=prod_url,
            )
        )

    return payloads


class PichauCloakBrowserConnector:
    source_name = "pichau"

    def __init__(
        self,
        *,
        api_key: str = "",
        license_key: str = "",
        http_client: object | None = None,
    ) -> None:
        self._license_key = (
            license_key
            or api_key
            or os.environ.get("CLOAKBROWSER_LICENSE_KEY", "")
        )
        self._http_client = http_client

    def _fetch_html_sync(self, url: str, *, wait_ms: int = 4000) -> str:
        with _CLOAK_LOCK:
            browser = launch(
                headless=True,
                license_key=self._license_key or None,
            )
            try:
                page = browser.new_page()
                page.goto(url, wait_until="load", timeout=60_000)
                page.wait_for_timeout(wait_ms)
                return str(page.content())
            finally:
                browser.close()

    async def fetch_page_html(self, url: str, *, wait_ms: int = 4000) -> str:
        return await asyncio.to_thread(self._fetch_html_sync, url, wait_ms=wait_ms)

    async def search(self, query: str, *, limit: int = 20) -> list[RawOfferPayload]:
        url = f"{_PICHAU_BASE_URL}/search?q={quote_plus(query)}"
        now = datetime.now(UTC)
        page_html = await self.fetch_page_html(url)
        return _parse_pichau_cards(
            page_html,
            source_name=self.source_name,
            observed_at=now,
            limit=limit,
        )

    async def fetch_recent(self, *, limit: int = 50) -> list[RawOfferPayload]:
        now = datetime.now(UTC)
        payloads: list[RawOfferPayload] = []
        per_category = max(1, (limit + len(_CATEGORIES) - 1) // len(_CATEGORIES))

        for category in _CATEGORIES:
            if len(payloads) >= limit:
                break
            cat_added = 0
            max_pages = 2 if per_category > 24 else 1
            for page_num in range(1, max_pages + 1):
                if cat_added >= per_category or len(payloads) >= limit:
                    break
                url = (
                    f"{_PICHAU_BASE_URL}/{category}"
                    if page_num == 1
                    else f"{_PICHAU_BASE_URL}/{category}?page={page_num}"
                )
                try:
                    page_html = await self.fetch_page_html(url)
                    remaining = min(per_category - cat_added, limit - len(payloads))
                    parsed = _parse_pichau_cards(
                        page_html,
                        source_name=self.source_name,
                        observed_at=now,
                        limit=remaining,
                    )
                    payloads.extend(parsed)
                    cat_added += len(parsed)
                except Exception:
                    logger.exception(
                        "Pichau CloakBrowser fetch failed for %s page=%d",
                        category,
                        page_num,
                    )

        return payloads[:limit]
