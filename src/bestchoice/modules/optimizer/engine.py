from __future__ import annotations

import uuid
from collections import defaultdict

from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.compatibility.engine import CompatibilityEngine
from bestchoice.modules.compatibility.schemas import BuildSpecsInput
from bestchoice.modules.optimizer.pareto import select_pareto_frontier
from bestchoice.modules.optimizer.schemas import (
    BuildRecommendRequest,
    PricedCandidate,
    RecommendedBuild,
    RecommendedPart,
)
from bestchoice.modules.optimizer.scoring import (
    label_for_build_score,
    score_complete_build,
)


def _norm(value: str) -> str:
    return value.upper().replace(" ", "").strip()


def _to_part(candidate: PricedCandidate) -> RecommendedPart:
    return RecommendedPart(
        component_id=candidate.component_id,
        category=candidate.category,
        name=candidate.name,
        price_brl=round(candidate.price_brl, 2),
        owned=candidate.is_owned,
        market_status=candidate.market_status,
        composite_score=candidate.composite_score,
        tier=candidate.tier,
    )


def _build_specs_input(
    cpu: PricedCandidate,
    gpu: PricedCandidate,
    mobo: PricedCandidate,
    ram: PricedCandidate,
    ssd: PricedCandidate,
    psu: PricedCandidate,
) -> BuildSpecsInput:
    return BuildSpecsInput(
        cpu_name=cpu.name,
        cpu_socket=str(cpu.specs.get("socket") or "UNKNOWN"),
        cpu_tdp_w=int(cpu.specs.get("tdp_w") or 65),
        gpu_name=gpu.name,
        gpu_tdp_w=int(gpu.specs.get("tdp_w") or 180),
        gpu_pcie_gen=gpu.specs.get("pcie_generation"),
        gpu_pcie_lanes=gpu.specs.get("pcie_lanes"),
        mobo_name=mobo.name,
        mobo_socket=str(mobo.specs.get("socket") or "UNKNOWN"),
        mobo_memory_type=str(mobo.specs.get("memory_type") or "DDR4"),
        mobo_memory_slots=int(mobo.specs.get("memory_slots") or 4),
        mobo_m2_slots=int(mobo.specs.get("m2_slots") or 2),
        mobo_pcie_x16_gen=int(mobo.specs.get("pcie_x16_gen") or 4),
        mobo_vrm_max_tdp_w=int(mobo.specs.get("vrm_max_tdp_w") or 140),
        ram_name=ram.name,
        ram_generation=str(ram.specs.get("generation") or "DDR4"),
        ram_module_count=int(ram.specs.get("module_count") or 2),
        ssd_name=ssd.name,
        ssd_is_nvme=bool(ssd.specs.get("is_nvme", True)),
        psu_name=psu.name,
        psu_wattage_w=psu.specs.get("wattage_w"),
        psu_atx_version=psu.specs.get("atx_version"),
        psu_quality_tier=psu.specs.get("quality_tier"),
        psu_has_12v_2x6=bool(psu.specs.get("has_12v_2x6", False)),
    )


def _ram_sort_key(
    ram: PricedCandidate, *, target_capacity_gb: int
) -> tuple[int, int, float]:
    module_count = int(ram.specs.get("module_count") or 1)
    capacity_gb = int(ram.specs.get("capacity_gb") or 8)
    dual_penalty = 0 if module_count >= 2 else 1
    cap_penalty = 0 if capacity_gb >= target_capacity_gb else 1
    return (dual_penalty, cap_penalty, ram.price_brl / max(ram.composite_score, 1.0))


def _select_psu_candidates(pool: list[PricedCandidate]) -> list[PricedCandidate]:
    bands: dict[str, list[PricedCandidate]] = {"entry": [], "mid": [], "high": []}
    for psu in pool:
        wattage = int(psu.specs.get("wattage_w") or 0)
        if wattage >= 850:
            bands["high"].append(psu)
        elif wattage >= 700:
            bands["mid"].append(psu)
        else:
            bands["entry"].append(psu)

    selected: list[PricedCandidate] = []
    for band_items in bands.values():
        band_items.sort(key=lambda p: p.price_brl / max(p.composite_score, 1.0))
        selected.extend(band_items[:4])
    return selected


class BuildOptimizer:
    def __init__(self, compat_engine: CompatibilityEngine | None = None) -> None:
        self.compat_engine = compat_engine or CompatibilityEngine()

    def recommend(
        self,
        *,
        candidates_by_category: dict[ComponentCategory, list[PricedCandidate]],
        request: BuildRecommendRequest,
    ) -> list[RecommendedBuild]:
        effective_budget = max(500.0, request.budget - request.reserve_for_case_cooler_brl)
        target_ram_gb = 32 if effective_budget >= 8000.0 else 16

        filtered: dict[ComponentCategory, list[PricedCandidate]] = {}
        for category in ComponentCategory:
            owned_id = request.owned_parts.get(category)
            pool = candidates_by_category.get(category, [])
            eligible: list[PricedCandidate] = []
            for item in pool:
                if owned_id is not None:
                    if item.component_id != owned_id:
                        continue
                    eligible.append(item)
                    continue

                if item.market_status == "dead_retail":
                    continue
                if item.market_status == "stale" and not request.include_stale:
                    continue
                if item.price_brl <= 0 or item.price_brl > effective_budget:
                    continue
                eligible.append(item)

            if not eligible:
                return []
            if category == ComponentCategory.CPU:
                by_sock: dict[str, list[PricedCandidate]] = defaultdict(list)
                for item in eligible:
                    by_sock[_norm(str(item.specs.get("socket") or ""))].append(item)
                filtered[category] = [
                    p
                    for group in by_sock.values()
                    for p in select_pareto_frontier(group, max_items=6)
                ]
            elif category == ComponentCategory.MOTHERBOARD:
                by_plat: dict[tuple[str, str], list[PricedCandidate]] = defaultdict(list)
                for item in eligible:
                    key = (
                        _norm(str(item.specs.get("socket") or "")),
                        _norm(str(item.specs.get("memory_type") or "")),
                    )
                    by_plat[key].append(item)
                filtered[category] = [
                    p
                    for group in by_plat.values()
                    for p in select_pareto_frontier(group, max_items=6)
                ]
            elif category == ComponentCategory.RAM:
                by_gen: dict[str, list[PricedCandidate]] = defaultdict(list)
                for item in eligible:
                    by_gen[_norm(str(item.specs.get("generation") or ""))].append(item)
                filtered[category] = [
                    p
                    for group in by_gen.values()
                    for p in select_pareto_frontier(group, max_items=6)
                ]
            else:
                filtered[category] = select_pareto_frontier(eligible, max_items=10)

        # Group motherboards by (socket, memory_type) and RAM by memory_type
        mobos_by_platform: dict[tuple[str, str], list[PricedCandidate]] = defaultdict(list)
        for mobo in filtered[ComponentCategory.MOTHERBOARD]:
            key = (
                _norm(str(mobo.specs.get("socket") or "")),
                _norm(str(mobo.specs.get("memory_type") or "")),
            )
            mobos_by_platform[key].append(mobo)

        rams_by_gen: dict[str, list[PricedCandidate]] = defaultdict(list)
        for ram in filtered[ComponentCategory.RAM]:
            rams_by_gen[_norm(str(ram.specs.get("generation") or ""))].append(ram)

        ssds = sorted(filtered[ComponentCategory.SSD], key=lambda s: s.price_brl)[:6]
        psus = _select_psu_candidates(filtered[ComponentCategory.PSU])

        results: list[RecommendedBuild] = []
        seen_pairs: set[tuple[uuid.UUID, uuid.UUID, str]] = set()

        for cpu in filtered[ComponentCategory.CPU]:
            cpu_socket = _norm(str(cpu.specs.get("socket") or ""))
            matching_platforms = [
                (sock, mem)
                for (sock, mem) in mobos_by_platform
                if sock == cpu_socket and rams_by_gen.get(mem)
            ]
            if not matching_platforms:
                continue

            for gpu in filtered[ComponentCategory.GPU]:
                for sock, mem in matching_platforms:
                    mobo = min(
                        mobos_by_platform[(sock, mem)],
                        key=lambda m: m.price_brl / max(m.composite_score, 1.0),
                    )
                    ram = min(
                        rams_by_gen[mem],
                        key=lambda r: _ram_sort_key(r, target_capacity_gb=target_ram_gb),
                    )

                    # Pick cheapest compatible SSD + PSU, or best-value within budget
                    best_for_combo: RecommendedBuild | None = None
                    for ssd in ssds:
                        for psu in psus:
                            parts = (cpu, gpu, mobo, ram, ssd, psu)
                            purchase_cost = sum(0.0 if p.is_owned else p.price_brl for p in parts)
                            if purchase_cost > effective_budget:
                                continue

                            specs_input = _build_specs_input(cpu, gpu, mobo, ram, ssd, psu)
                            compat_report = self.compat_engine.validate(specs_input)
                            if not compat_report.is_compatible:
                                continue

                            final_score, breakdown, reasons = score_complete_build(
                                cpu=cpu,
                                gpu=gpu,
                                mobo=mobo,
                                ram=ram,
                                ssd=ssd,
                                psu=psu,
                                use_case=request.use_case,
                                resolution=request.resolution,
                                strategy=request.strategy,
                                budget=effective_budget,
                                compat_report=compat_report,
                            )
                            if request.reserve_for_case_cooler_brl > 0:
                                reasons.append(
                                    "Reserva para gabinete/cooler aplicada: "
                                    f"R$ {request.reserve_for_case_cooler_brl:,.2f}."
                                )
                            else:
                                reasons.append(
                                    "Nota: orçamento cobre as 6 peças principais "
                                    "(reserve margem para gabinete e cooler)."
                                )
                            total_cost = round(sum(p.price_brl for p in parts), 2)
                            candidate_build = RecommendedBuild(
                                final_score=final_score,
                                label=label_for_build_score(final_score),
                                total_build_cost_brl=total_cost,
                                purchase_cost_brl=round(purchase_cost, 2),
                                platform=f"{cpu_socket}/{mem}",
                                score_breakdown=breakdown,
                                parts={
                                    "cpu": _to_part(cpu),
                                    "gpu": _to_part(gpu),
                                    "motherboard": _to_part(mobo),
                                    "ram": _to_part(ram),
                                    "ssd": _to_part(ssd),
                                    "psu": _to_part(psu),
                                },
                                warnings=compat_report.warnings,
                                reasons=reasons,
                            )
                            if (
                                best_for_combo is None
                                or candidate_build.final_score > best_for_combo.final_score
                            ):
                                best_for_combo = candidate_build

                    if best_for_combo is not None:
                        pair_key = (cpu.component_id, gpu.component_id, mem)
                        if pair_key not in seen_pairs:
                            seen_pairs.add(pair_key)
                            results.append(best_for_combo)

        results.sort(key=lambda b: b.final_score, reverse=True)
        return results[: request.limit]
