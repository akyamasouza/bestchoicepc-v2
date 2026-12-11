from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import (
    BenchmarkMeasurement,
    Component,
    ComponentAlias,
    PsuSpec,
    SsdSpec,
)
from bestchoice.seeds.import_v1_data import normalize_text, slugify

logger = logging.getLogger("bestchoice.tech_sources")


@dataclass(frozen=True, slots=True)
class FetchedTechComponent:
    category: ComponentCategory
    slug: str
    canonical_name: str
    brand: str | None
    specs: dict[str, Any] = field(default_factory=dict)
    benchmarks: list[tuple[str, str, float]] = field(default_factory=list)


class TechnicalSourceConnector(Protocol):
    source_name: str

    async def fetch_components(
        self, http_client: httpx.AsyncClient
    ) -> list[FetchedTechComponent]: ...


class _HtmlTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_row = False
        self._in_cell = False
        self._current_row: list[str] = []
        self._current_cell: list[str] = []
        self.rows: list[list[str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag == "tr":
            self._in_row = True
            self._current_row = []
        elif self._in_row and tag in ("td", "th"):
            self._in_cell = True
            self._current_cell = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._current_cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._in_cell:
            text = re.sub(r"\s+", " ", "".join(self._current_cell)).strip()
            self._current_row.append(text)
            self._in_cell = False
        elif tag == "tr" and self._in_row:
            if any(self._current_row):
                self.rows.append(self._current_row)
            self._in_row = False


def parse_html_table(html: str) -> list[list[str]]:
    parser = _HtmlTableParser()
    parser.feed(html)
    return parser.rows


class CybeneticsConnector:
    source_name = "cybenetics"
    url = "https://www.cybenetics.com/code/performance-in.php"

    async def fetch_components(
        self, http_client: httpx.AsyncClient
    ) -> list[FetchedTechComponent]:
        resp = await http_client.get(self.url, timeout=20.0)
        resp.raise_for_status()
        rows = parse_html_table(resp.text)
        items: list[FetchedTechComponent] = []
        for row in rows:
            if len(row) < 5:
                continue
            brand = row[0].strip()
            model = row[1].strip()
            if not model or brand.lower() == "manufacturer":
                continue
            name = model if model.lower().startswith(brand.lower()) else f"{brand} {model}"
            score = _extract_float(row[4])
            if score is None:
                continue
            wattage = _extract_wattage(name)
            eff = _extract_efficiency(row[2])
            noise = row[3].strip() or None
            atx_ver = "ATX3.1" if "3.1" in name else ("ATX3.0" if "3.0" in name else None)
            items.append(
                FetchedTechComponent(
                    category=ComponentCategory.PSU,
                    slug=slugify(ComponentCategory.PSU, name, None),
                    canonical_name=name[:300],
                    brand=brand[:100] if brand else None,
                    specs={
                        "wattage_w": wattage,
                        "atx_version": atx_ver,
                        "efficiency_rating": eff,
                        "noise_rating": noise[:20] if noise else None,
                        "has_12v_2x6": atx_ver is not None,
                    },
                    benchmarks=[("cybenetics", "cybenetics_score", score)],
                )
            )
        return items


class SsdTesterConnector:
    source_name = "ssd_tester"
    url = "https://ssd-tester.com/top_ssd.php"

    async def fetch_components(
        self, http_client: httpx.AsyncClient
    ) -> list[FetchedTechComponent]:
        resp = await http_client.get(self.url, timeout=20.0)
        resp.raise_for_status()
        rows = parse_html_table(resp.text)
        items: list[FetchedTechComponent] = []
        for row in rows:
            if len(row) < 10:
                continue
            score = _extract_float(row[0])
            name = row[1].strip()
            if score is None or not name or name.lower() == "product name":
                continue
            cap_gb = _extract_capacity_gb(row[3] or name)
            nand_raw = row[4].strip().upper()
            nand = "TLC" if "TLC" in nand_raw else ("QLC" if "QLC" in nand_raw else None)
            dram_raw = row[5].strip().lower()
            has_dram = (
                True
                if ("yes" in dram_raw or "✓" in dram_raw)
                else (False if ("no" in dram_raw or "✗" in dram_raw or dram_raw == "-") else None)
            )
            tbw = _extract_int(row[6])
            iface = row[9].strip() or "PCIe 4.0 x4"
            is_nvme = "pcie" in iface.lower() or "nvme" in iface.lower()
            pcie_gen = (
                5 if "5.0" in iface else (4 if "4.0" in iface else (3 if "3.0" in iface else None))
            )
            items.append(
                FetchedTechComponent(
                    category=ComponentCategory.SSD,
                    slug=slugify(ComponentCategory.SSD, name, None),
                    canonical_name=name[:300],
                    brand=name.split()[0] if name else None,
                    specs={
                        "capacity_gb": cap_gb,
                        "interface": iface[:40],
                        "is_nvme": is_nvme,
                        "pcie_gen": pcie_gen,
                        "nand_type": nand,
                        "has_dram": has_dram,
                        "tbw": tbw,
                    },
                    benchmarks=[("ssd_tester", "ssd_tester_score", score)],
                )
            )
        return items


def _extract_float(text_val: str) -> float | None:
    match = re.search(r"(\d+(?:[.,]\d+)?)", text_val.replace(",", ""))
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def _extract_int(text_val: str) -> int | None:
    match = re.search(r"(\d+)", text_val.replace(",", "").replace(".", ""))
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _extract_wattage(name: str) -> int | None:
    match = re.search(r"(\d{3,4})\s*w?\b", name.lower())
    if not match:
        return None
    val = int(match.group(1))
    return val if 300 <= val <= 2000 else None


def _extract_capacity_gb(name: str) -> int:
    tb = re.search(r"(\d+)\s*tb\b", name.lower())
    if tb:
        return int(tb.group(1)) * 1024
    gb = re.search(r"(\d+)\s*gb\b", name.lower())
    if gb:
        return int(gb.group(1))
    return 1000


def _extract_efficiency(text_val: str) -> str | None:
    upper = text_val.upper()
    for rating in ("TITANIUM", "PLATINUM", "GOLD", "SILVER", "BRONZE"):
        if rating in upper:
            return rating
    return None


class TechnicalRefreshService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def refresh_from_connectors(
        self,
        connectors: list[TechnicalSourceConnector],
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> dict[str, dict[str, int | str]]:
        report: dict[str, dict[str, int | str]] = {}
        own_client = http_client is None
        client = http_client or httpx.AsyncClient(
            headers={"User-Agent": "BestChoicePC-Bot/2.0"}
        )
        try:
            for connector in connectors:
                try:
                    fetched = await connector.fetch_components(client)
                except Exception as exc:
                    logger.warning("Tech source %s failed: %s", connector.source_name, exc)
                    report[connector.source_name] = {"status": "error", "upserted": 0}
                    continue

                if not fetched:
                    logger.warning(
                        "Tech source %s returned 0 items; skipping", connector.source_name
                    )
                    report[connector.source_name] = {"status": "empty_skipped", "upserted": 0}
                    continue

                upserted = await self._upsert_batch(fetched)
                report[connector.source_name] = {"status": "ok", "upserted": upserted}
        finally:
            if own_client:
                await client.aclose()
        return report

    async def _upsert_batch(self, items: list[FetchedTechComponent]) -> int:
        upserted = 0
        for item in items:
            comp = (
                await self.session.execute(
                    select(Component).where(Component.slug == item.slug)
                )
            ).scalar_one_or_none()

            if comp is None:
                comp = Component(
                    category=item.category,
                    slug=item.slug,
                    canonical_name=item.canonical_name,
                    brand=item.brand,
                )
                self.session.add(comp)
                await self.session.flush()

                norm = normalize_text(item.canonical_name)
                if norm:
                    self.session.add(
                        ComponentAlias(
                            component_id=comp.id,
                            alias_name=item.canonical_name,
                            normalized_alias=norm,
                        )
                    )

                if item.category == ComponentCategory.PSU:
                    self.session.add(PsuSpec(component_id=comp.id, **item.specs))
                elif item.category == ComponentCategory.SSD:
                    self.session.add(SsdSpec(component_id=comp.id, **item.specs))

            for source, metric_name, value in item.benchmarks:
                existing_bm = (
                    await self.session.execute(
                        select(BenchmarkMeasurement).where(
                            BenchmarkMeasurement.component_id == comp.id,
                            BenchmarkMeasurement.source == source,
                            BenchmarkMeasurement.metric_name == metric_name,
                        )
                    )
                ).scalar_one_or_none()
                if existing_bm is None:
                    self.session.add(
                        BenchmarkMeasurement(
                            component_id=comp.id,
                            source=source,
                            metric_name=metric_name,
                            value=value,
                        )
                    )
                else:
                    existing_bm.value = value
            upserted += 1

        await self.session.commit()
        return upserted

    async def import_benchmarks_feed(
        self, entries: list[dict[str, Any]]
    ) -> dict[str, int]:
        updated = 0
        not_found = 0
        for entry in entries:
            norm_name = normalize_text(str(entry.get("name", "")))
            if not norm_name:
                not_found += 1
                continue
            comp_id = (
                await self.session.execute(
                    select(ComponentAlias.component_id)
                    .where(ComponentAlias.normalized_alias == norm_name)
                    .limit(1)
                )
            ).scalar_one_or_none()
            if comp_id is None:
                not_found += 1
                continue

            source = str(entry["source"])
            metric_name = str(entry["metric_name"])
            value = float(entry["value"])
            existing = (
                await self.session.execute(
                    select(BenchmarkMeasurement).where(
                        BenchmarkMeasurement.component_id == comp_id,
                        BenchmarkMeasurement.source == source,
                        BenchmarkMeasurement.metric_name == metric_name,
                    )
                )
            ).scalar_one_or_none()
            if existing is None:
                self.session.add(
                    BenchmarkMeasurement(
                        component_id=comp_id,
                        source=source,
                        metric_name=metric_name,
                        value=value,
                    )
                )
            else:
                existing.value = value
            updated += 1

        await self.session.commit()
        return {"updated": updated, "not_found": not_found}
