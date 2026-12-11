from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.modules.catalog.models import Component
from bestchoice.modules.market.models import PriceObservation, SkuMarketMetric


@dataclass(frozen=True, slots=True)
class ComputedMarketMetrics:
    component_id: uuid.UUID
    market_status: str
    offer_count_30d: int
    offer_count_90d: int
    days_since_last_offer: int | None
    best_price_now: float | None
    median_price_30d: float | None
    p20_price_90d: float | None
    store_count_30d: int


def classify_market_status(offer_count_30d: int, offer_count_90d: int) -> str:
    if offer_count_30d >= 3:
        return "active"
    if offer_count_30d >= 1:
        return "sparse"
    if offer_count_90d >= 1:
        return "stale"
    return "dead_retail"


def _percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    idx = (len(sorted_values) - 1) * p
    low = int(idx)
    high = min(len(sorted_values) - 1, low + 1)
    frac = idx - low
    return sorted_values[low] * (1 - frac) + sorted_values[high] * frac


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def compute_metrics_from_observations(
    *,
    component_id: uuid.UUID,
    observations: list[PriceObservation],
    now: datetime | None = None,
) -> ComputedMarketMetrics:
    ref_now = now or datetime.now(UTC)
    cutoff_30d = ref_now - timedelta(days=30)
    cutoff_90d = ref_now - timedelta(days=90)

    obs_90d = [o for o in observations if _ensure_utc(o.observed_at) >= cutoff_90d]
    obs_30d = [o for o in obs_90d if _ensure_utc(o.observed_at) >= cutoff_30d]

    offer_count_30d = len(obs_30d)
    offer_count_90d = len(obs_90d)
    status = classify_market_status(offer_count_30d, offer_count_90d)

    if not obs_90d:
        return ComputedMarketMetrics(
            component_id=component_id,
            market_status=status,
            offer_count_30d=0,
            offer_count_90d=0,
            days_since_last_offer=None,
            best_price_now=None,
            median_price_30d=None,
            p20_price_90d=None,
            store_count_30d=0,
        )

    latest_obs = max(obs_90d, key=lambda o: _ensure_utc(o.observed_at))
    days_since = max(0, (ref_now - _ensure_utc(latest_obs.observed_at)).days)

    prices_90d = sorted(
        float(o.price_pix if o.price_pix is not None else o.price_card) for o in obs_90d
    )
    prices_30d = [
        float(o.price_pix if o.price_pix is not None else o.price_card) for o in obs_30d
    ]

    recent_window = ref_now - timedelta(days=7)
    recent_obs = [o for o in obs_30d if _ensure_utc(o.observed_at) >= recent_window]
    median_30d = median(prices_30d) if prices_30d else None
    if recent_obs:
        recent_prices = [
            float(o.price_pix if o.price_pix is not None else o.price_card)
            for o in recent_obs
        ]
        # Guard against single-sample extreme low-price outliers (< 35% of 30d median)
        if median_30d is not None and len(prices_30d) >= 3:
            sane_prices = [p for p in recent_prices if p >= median_30d * 0.35]
            if sane_prices:
                recent_prices = sane_prices
        best_now = min(recent_prices)
    else:
        best_now = float(
            latest_obs.price_pix if latest_obs.price_pix is not None else latest_obs.price_card
        )

    return ComputedMarketMetrics(
        component_id=component_id,
        market_status=status,
        offer_count_30d=offer_count_30d,
        offer_count_90d=offer_count_90d,
        days_since_last_offer=days_since,
        best_price_now=round(best_now, 2),
        median_price_30d=round(median_30d, 2) if median_30d is not None else None,
        p20_price_90d=round(_percentile(prices_90d, 0.20), 2),
        store_count_30d=len({o.store_id for o in obs_30d}),
    )


class MarketService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def refresh_all_metrics(self, *, now: datetime | None = None) -> int:
        ref_now = now or datetime.now(UTC)
        cutoff_90d = ref_now - timedelta(days=90)

        comp_ids = list((await self.session.execute(select(Component.id))).scalars().all())
        obs_rows = list(
            (
                await self.session.execute(
                    select(PriceObservation).where(PriceObservation.observed_at >= cutoff_90d)
                )
            )
            .scalars()
            .all()
        )
        by_comp: dict[uuid.UUID, list[PriceObservation]] = {}
        for row in obs_rows:
            by_comp.setdefault(row.component_id, []).append(row)

        existing = {
            m.component_id: m
            for m in (await self.session.execute(select(SkuMarketMetric))).scalars().all()
        }

        for cid in comp_ids:
            computed = compute_metrics_from_observations(
                component_id=cid,
                observations=by_comp.get(cid, []),
                now=ref_now,
            )
            metric = existing.get(cid)
            if metric is None:
                metric = SkuMarketMetric(component_id=cid, market_status=computed.market_status)
                self.session.add(metric)
            metric.market_status = computed.market_status
            metric.offer_count_30d = computed.offer_count_30d
            metric.offer_count_90d = computed.offer_count_90d
            metric.days_since_last_offer = computed.days_since_last_offer
            metric.best_price_now = computed.best_price_now
            metric.median_price_30d = computed.median_price_30d
            metric.p20_price_90d = computed.p20_price_90d
            metric.store_count_30d = computed.store_count_30d

        await self.session.commit()
        return len(comp_ids)
