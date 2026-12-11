from __future__ import annotations

from math import log

from bestchoice.modules.compatibility.schemas import CompatibilityReport
from bestchoice.modules.optimizer.schemas import (
    BuildScoreBreakdown,
    PricedCandidate,
)

STRATEGY_WEIGHTS: dict[str, tuple[float, float, float, float, float]] = {
    "best_value_now": (0.25, 0.40, 0.15, 0.10, 0.10),
    "balanced": (0.35, 0.25, 0.15, 0.12, 0.13),
    "upgrade_path": (0.30, 0.15, 0.12, 0.15, 0.28),
}

PAIR_WEIGHTS: dict[str, dict[str, tuple[float, float]]] = {
    "competitive": {"1080p": (0.55, 0.45), "1440p": (0.45, 0.55), "4k": (0.30, 0.70)},
    "aaa": {"1080p": (0.40, 0.60), "1440p": (0.32, 0.68), "4k": (0.22, 0.78)},
    "hybrid": {"1080p": (0.48, 0.52), "1440p": (0.38, 0.62), "4k": (0.28, 0.72)},
    "value": {"1080p": (0.42, 0.58), "1440p": (0.34, 0.66), "4k": (0.24, 0.76)},
}

IDEAL_RATIO: dict[str, dict[str, float]] = {
    "competitive": {"1080p": 1.10, "1440p": 1.00, "4k": 0.85},
    "aaa": {"1080p": 0.95, "1440p": 0.88, "4k": 0.75},
    "hybrid": {"1080p": 1.02, "1440p": 0.92, "4k": 0.80},
    "value": {"1080p": 0.95, "1440p": 0.86, "4k": 0.75},
}


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return round(max(low, min(high, value)), 2)


def label_for_build_score(score: float) -> str:
    if score >= 84.0:
        return "ideal"
    if score >= 72.0:
        return "forte"
    if score >= 60.0:
        return "aceitavel"
    return "situacional"


def score_complete_build(
    *,
    cpu: PricedCandidate,
    gpu: PricedCandidate,
    mobo: PricedCandidate,
    ram: PricedCandidate,
    ssd: PricedCandidate,
    psu: PricedCandidate,
    use_case: str,
    resolution: str,
    strategy: str,
    budget: float,
    compat_report: CompatibilityReport,
) -> tuple[float, BuildScoreBreakdown, list[str]]:
    w_cpu, w_gpu = PAIR_WEIGHTS[use_case][resolution]
    cpu_perf = (
        cpu.productivity_score * 0.4 + cpu.gaming_score * 0.6
        if use_case == "hybrid"
        else cpu.gaming_score
    )
    gpu_perf = gpu.resolution_scores.get(resolution, gpu.gaming_score)

    raw_pair_perf = cpu_perf * w_cpu + gpu_perf * w_gpu

    # Bottleneck balance
    if cpu_perf > 0 and gpu_perf > 0:
        ratio = cpu_perf / gpu_perf
        ideal = IDEAL_RATIO[use_case][resolution]
        distance = abs(log(ratio / ideal))
        balance_score = _clamp(100.0 - distance * 90.0)
    else:
        balance_score = 50.0

    build_perf = _clamp(raw_pair_perf * 0.80 + balance_score * 0.20)

    total_cost = sum(p.price_brl for p in (cpu, gpu, mobo, ram, ssd, psu))
    purchase_cost = sum(0.0 if p.is_owned else p.price_brl for p in (cpu, gpu, mobo, ram, ssd, psu))
    effective_cost = max(purchase_cost if purchase_cost > 0 else total_cost, 1.0)

    # Value for money: performance per 1000 BRL relative to budget efficiency
    perf_per_k = (build_perf / effective_cost) * 1000.0
    budget_utilization = min(1.0, effective_cost / max(budget, 1.0))
    value_score = _clamp((perf_per_k * 5.2) + (15.0 * (1.0 - abs(0.92 - budget_utilization))))

    # Market health across non-owned parts
    parts = (cpu, gpu, mobo, ram, ssd, psu)
    market_scores: list[float] = []
    stale_parts: list[str] = []
    good_deals: list[str] = []

    for part in parts:
        if part.is_owned:
            continue
        base_m = {"active": 90.0, "sparse": 72.0, "stale": 30.0, "dead_retail": 5.0}.get(
            part.market_status, 50.0
        )
        if part.market_status == "stale":
            stale_parts.append(part.name)
        if part.p20_price_90d is not None and part.price_brl <= part.p20_price_90d:
            base_m = min(100.0, base_m + 10.0)
            good_deals.append(part.name)
        elif part.median_price_30d is not None and part.price_brl > part.median_price_30d * 1.15:
            base_m = max(10.0, base_m - 15.0)
        market_scores.append(base_m)

    market_health = _clamp(sum(market_scores) / len(market_scores)) if market_scores else 85.0

    # Component quality (supporting cast) + dynamic PSU headroom
    ram_modules = int(ram.specs.get("module_count") or 1)
    ram_capacity = int(ram.specs.get("capacity_gb") or 8)
    ram_penalty = 0.0
    if ram_modules < 2:
        ram_penalty += 12.0
    if ram_capacity < 16:
        ram_penalty += 15.0

    psu_wattage = int(psu.specs.get("wattage_w") or 0)
    psu_atx = str(psu.specs.get("atx_version") or "")
    psu_atx3 = bool(psu.specs.get("has_12v_2x6")) or ("3.0" in psu_atx or "3.1" in psu_atx)
    gpu_tdp = int(gpu.specs.get("tdp_w") or 0)
    psu_adj = 0.0
    if psu_wattage > 0 and compat_report.estimated_system_tdp_w > 0:
        ratio = psu_wattage / compat_report.estimated_system_tdp_w
        if ratio < 1.35:
            psu_adj -= 12.0
        elif 1.55 <= ratio <= 2.30:
            psu_adj += 6.0
    if budget >= 7500.0 or gpu_tdp >= 220:
        if 0 < psu_wattage < 750:
            psu_adj -= 10.0
        if psu_atx3:
            psu_adj += 5.0

    quality_score = _clamp(
        0.35 * psu.composite_score
        + 0.25 * mobo.composite_score
        + 0.20 * ssd.composite_score
        + 0.20 * ram.composite_score
        - ram_penalty
        + psu_adj
    )

    # Longevity (platform + GPU VRAM + PSU ATX3)
    longevity_score = _clamp(
        0.35 * mobo.longevity_score
        + 0.35 * gpu.longevity_score
        + 0.15 * cpu.longevity_score
        + 0.15 * psu.longevity_score
    )

    w_perf, w_val, w_mkt, w_qual, w_long = STRATEGY_WEIGHTS[strategy]
    if strategy == "balanced" and use_case in ("competitive", "aaa") and budget >= 8000.0:
        w_perf, w_val = 0.42, 0.18
    final_score = _clamp(
        w_perf * build_perf
        + w_val * value_score
        + w_mkt * market_health
        + w_qual * quality_score
        + w_long * longevity_score
        - (len(compat_report.warnings) * 2.0)
    )

    breakdown = BuildScoreBreakdown(
        build_performance_score=build_perf,
        value_for_money_score=value_score,
        market_health_score=market_health,
        component_quality_score=quality_score,
        longevity_score=longevity_score,
    )

    sock = cpu.specs.get("socket", "")
    gen = ram.specs.get("generation", "")
    reasons: list[str] = [
        f"Performance estimada para {resolution} ({use_case}): {build_perf:.1f}/100.",
        f"Plataforma {sock} / {gen} com custo total de R$ {total_cost:,.2f}.",
    ]
    if good_deals:
        reasons.append(f"Bom momento de compra (<= P20 90d): {', '.join(good_deals[:2])}.")
    if stale_parts:
        reasons.append(f"Atencao: oferta antiga (>30d) em {', '.join(stale_parts[:2])}.")
    if strategy == "upgrade_path" and mobo.longevity_score >= 80:
        reasons.append("Plataforma com alto potencial de upgrade futuro.")
    elif strategy == "best_value_now":
        reasons.append("Otimizada para maximo desempenho por real gasto no mercado atual.")

    return final_score, breakdown, reasons
