from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from difflib import SequenceMatcher

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.modules.catalog.models import Component, ComponentAlias
from bestchoice.seeds.import_v1_data import normalize_text

_STORE_ALIASES = {
    "kabum": ("kabum", "kabum.com.br"),
    "pichau": ("pichau", "pichau.com.br"),
    "terabyte": ("terabyte", "terabyteshop", "terabyteshop.com.br"),
    "amazon": ("amazon", "amazon.com.br", "amzn.to"),
    "mercadolivre": ("mercado livre", "mercadolivre", "mercadolivre.com.br"),
    "patoloco": ("patoloco", "patoloco.com.br"),
}

_VARIANT_MARKERS = ("ti", "super", "xt", "xtx", "x3d", "gre", "ultra", "max")


@dataclass(frozen=True, slots=True)
class ParsedOffer:
    title: str
    store_slug: str | None
    price_pix: float | None
    price_card: float | None
    url: str | None
    sku_hint: str | None


@dataclass(frozen=True, slots=True)
class MatchOutcome:
    component_id: uuid.UUID | None
    strategy: str
    confidence: float


def _parse_brl_number(raw: str) -> float | None:
    cleaned = raw.replace(".", "").replace(",", ".").strip()
    try:
        val = float(cleaned)
        return val if val > 0 else None
    except ValueError:
        return None


def normalize_store(text_value: str) -> str | None:
    lower = text_value.lower()
    for slug, aliases in _STORE_ALIASES.items():
        if any(alias in lower for alias in aliases):
            return slug
    return None


def parse_offer_text(raw_text: str, *, fallback_url: str | None = None) -> ParsedOffer:
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    title = lines[0] if lines else raw_text[:180].strip()
    title = re.sub(r"https?://\S+", "", title).strip(" -|:")

    url_match = re.search(r"(https?://\S+)", raw_text)
    url = url_match.group(1) if url_match else fallback_url

    pix_match = re.search(
        r"r\$\s*([\d\.]+,\d{2}|\d{3,5})\s*(?:no\s*pix|a\s*vista|à\s*vista)?",
        raw_text.lower(),
    )
    card_match = re.search(
        r"(?:cartao|cartão|parcelado|x\s*de).*?r\$\s*([\d\.]+,\d{2}|\d{3,5})",
        raw_text.lower(),
    )
    generic_prices = [
        p
        for m in re.findall(r"r\$\s*([\d\.]+,\d{2}|\d{3,5})", raw_text.lower())
        if (p := _parse_brl_number(m)) is not None
    ]

    price_pix = _parse_brl_number(pix_match.group(1)) if pix_match else None
    price_card = _parse_brl_number(card_match.group(1)) if card_match else None

    if price_pix is None and generic_prices:
        price_pix = min(generic_prices)
    if price_card is None:
        price_card = max(generic_prices) if generic_prices else price_pix

    sku_match = re.search(r"\b([A-Z0-9]{4,}-[A-Z0-9-]{2,})\b", raw_text)
    return ParsedOffer(
        title=title[:300],
        store_slug=normalize_store(f"{raw_text} {url or ''}"),
        price_pix=price_pix,
        price_card=price_card,
        url=url,
        sku_hint=sku_match.group(1) if sku_match else None,
    )


def passes_variant_guardrail(query_text: str, candidate_name: str) -> bool:
    q_norm = normalize_text(query_text)
    c_norm = normalize_text(candidate_name)
    q_tokens = set(q_norm.split())
    c_tokens = set(c_norm.split())

    for marker in _VARIANT_MARKERS:
        if (marker in q_tokens) != (marker in c_tokens):
            return False

    q_models = set(re.findall(r"\b\d{3,5}[a-z0-9]*\b", q_norm))
    c_models = set(re.findall(r"\b\d{3,5}[a-z0-9]*\b", c_norm))
    return not (q_models and c_models and q_models.isdisjoint(c_models))


class DeterministicCatalogMatcher:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def match(self, parsed: ParsedOffer) -> MatchOutcome:
        # 1. Exact SKU match
        if parsed.sku_hint:
            comp_id = (
                await self.session.execute(
                    select(Component.id).where(
                        func.lower(Component.sku_code) == parsed.sku_hint.lower()
                    )
                )
            ).scalar_one_or_none()
            if comp_id is not None:
                return MatchOutcome(component_id=comp_id, strategy="exact_sku", confidence=1.0)

        norm_title = normalize_text(parsed.title)
        if not norm_title:
            return MatchOutcome(component_id=None, strategy="no_match", confidence=0.0)

        # 2. Exact alias match
        alias_hit = (
            await self.session.execute(
                select(ComponentAlias.component_id)
                .where(ComponentAlias.normalized_alias == norm_title)
                .limit(1)
            )
        ).scalar_one_or_none()
        if alias_hit is not None:
            return MatchOutcome(component_id=alias_hit, strategy="exact_alias", confidence=0.98)

        # 3. Fuzzy match (pg_trgm on Postgres, SequenceMatcher fallback elsewhere)
        dialect_name = self.session.bind.dialect.name if self.session.bind else "sqlite"
        if dialect_name == "postgresql":
            stmt = text(
                "SELECT ca.component_id, c.canonical_name, "
                "similarity(ca.normalized_alias, :q) AS sim "
                "FROM component_aliases ca "
                "JOIN components c ON c.id = ca.component_id "
                "WHERE similarity(ca.normalized_alias, :q) >= 0.55 "
                "ORDER BY sim DESC LIMIT 5"
            )
            rows = (await self.session.execute(stmt, {"q": norm_title})).all()
            for comp_id, canonical_name, sim in rows:
                if passes_variant_guardrail(norm_title, canonical_name):
                    return MatchOutcome(
                        component_id=comp_id,
                        strategy="pg_trgm",
                        confidence=round(float(sim), 3),
                    )
            return MatchOutcome(component_id=None, strategy="no_match", confidence=0.0)

        # Pure-Python fallback for SQLite/tests
        all_aliases = (
            await self.session.execute(
                select(
                    ComponentAlias.component_id,
                    ComponentAlias.normalized_alias,
                    Component.canonical_name,
                ).join(Component, Component.id == ComponentAlias.component_id)
            )
        ).all()

        best_score = 0.0
        best_id: uuid.UUID | None = None
        for comp_id, norm_alias, canonical_name in all_aliases:
            if not passes_variant_guardrail(norm_title, canonical_name):
                continue
            sim = SequenceMatcher(None, norm_title, norm_alias).ratio()
            if norm_alias in norm_title or norm_title in norm_alias:
                sim = max(sim, 0.85)
            if sim > best_score:
                best_score = sim
                best_id = comp_id

        if best_id is not None and best_score >= 0.72:
            return MatchOutcome(
                component_id=best_id,
                strategy="fuzzy_fallback",
                confidence=round(best_score, 3),
            )
        return MatchOutcome(component_id=None, strategy="no_match", confidence=0.0)
