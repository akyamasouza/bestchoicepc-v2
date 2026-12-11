from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from bestchoice.modules.ranking.schemas import RankedComponentOutput


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return round(max(low, min(high, value)), 2)


def tier_for_score(score: float) -> str:
    if score >= 90.0:
        return "S"
    if score >= 78.0:
        return "A"
    if score >= 62.0:
        return "B"
    if score >= 45.0:
        return "C"
    return "D"


def _socket_longevity_score(socket: str | None) -> float:
    if not socket:
        return 40.0
    upper = socket.upper().strip()
    if upper == "AM5":
        return 95.0
    if "1851" in upper:
        return 85.0
    if "1700" in upper:
        return 62.0
    if upper == "AM4":
        return 45.0
    if "1200" in upper:
        return 25.0
    return 40.0


# ---------------------------------------------------------------------------
# CPU Ranking
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class CpuRankingInput:
    component_id: uuid.UUID
    name: str
    socket: str
    tdp_w: int | None
    has_3d_vcache: bool
    techpowerup_score: float | None
    single_thread_rating: float | None
    multithread_rating: float | None


def rank_cpus(items: list[CpuRankingInput]) -> list[RankedComponentOutput]:
    if not items:
        return []

    max_st = max((i.single_thread_rating or 0.0 for i in items), default=0.0) or 1.0
    max_mt = max((i.multithread_rating or 0.0 for i in items), default=0.0) or 1.0
    max_tpu = max((i.techpowerup_score or 0.0 for i in items), default=0.0) or 100.0

    anchors = [
        i
        for i in items
        if i.techpowerup_score is not None and i.single_thread_rating is not None
    ]

    results: list[RankedComponentOutput] = []
    for item in items:
        if item.techpowerup_score is not None:
            base_gaming = (item.techpowerup_score / max_tpu) * 92.0
            confidence = "direct"
        elif item.single_thread_rating is not None and anchors:
            anchor = min(
                anchors,
                key=lambda a: abs(
                    (a.single_thread_rating or 0.0) - (item.single_thread_rating or 0.0)
                ),
            )
            ratio = (item.single_thread_rating or 0.0) / max(
                anchor.single_thread_rating or 1.0, 1.0
            )
            base_gaming = ((anchor.techpowerup_score or 0.0) / max_tpu) * 92.0 * ratio
            confidence = "anchored"
        elif item.single_thread_rating is not None:
            base_gaming = (item.single_thread_rating / max_st) * 85.0
            confidence = "spec_estimated"
        else:
            base_gaming = 35.0
            confidence = "spec_estimated"

        if item.has_3d_vcache:
            base_gaming += 8.0

        gaming_score = _clamp(base_gaming)

        if item.multithread_rating is not None and item.single_thread_rating is not None:
            prod_raw = (
                0.75 * ((item.multithread_rating / max_mt) * 100.0)
                + 0.25 * ((item.single_thread_rating / max_st) * 100.0)
            )
        elif item.multithread_rating is not None:
            prod_raw = (item.multithread_rating / max_mt) * 100.0
        else:
            prod_raw = gaming_score * 0.85
        productivity_score = _clamp(prod_raw)

        tdp = float(item.tdp_w) if item.tdp_w and item.tdp_w > 0 else 95.0
        eff_raw = ((gaming_score * 0.5 + productivity_score * 0.5) / tdp) * 115.0
        efficiency_score = _clamp(eff_raw)
        longevity_score = _socket_longevity_score(item.socket)

        composite = _clamp(
            0.40 * gaming_score
            + 0.30 * productivity_score
            + 0.15 * efficiency_score
            + 0.15 * longevity_score
        )
        results.append(
            RankedComponentOutput(
                component_id=item.component_id,
                gaming_score=gaming_score,
                productivity_score=productivity_score,
                efficiency_score=efficiency_score,
                longevity_score=longevity_score,
                composite_score=composite,
                tier=tier_for_score(composite),
                confidence_level=confidence,
                breakdown={
                    "has_3d_vcache": item.has_3d_vcache,
                    "socket": item.socket,
                    "tdp_w": tdp,
                },
            )
        )
    return results


# ---------------------------------------------------------------------------
# GPU Ranking
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class GpuRankingInput:
    component_id: uuid.UUID
    name: str
    vram_mb: int | None
    tdp_w: int | None
    pcie_lanes: int | None
    supports_dlss: bool
    has_av1_encoder: bool
    tomshardware_1080p: float | None
    g3d_mark: float | None


def _vram_multiplier(vram_gb: float, resolution: str) -> float:
    thresholds = {
        "1080p": (8.0, 12.0),
        "1440p": (12.0, 16.0),
        "4k": (16.0, 24.0),
    }
    minimum, ideal = thresholds[resolution]
    if vram_gb >= ideal:
        return 1.03
    if vram_gb >= minimum:
        return 1.0
    if vram_gb >= minimum * 0.66:
        return 0.84
    return 0.62


def rank_gpus(items: list[GpuRankingInput]) -> list[RankedComponentOutput]:
    if not items:
        return []

    max_g3d = max((i.g3d_mark or 0.0 for i in items), default=0.0) or 1.0
    max_toms = max((i.tomshardware_1080p or 0.0 for i in items), default=0.0) or 100.0
    anchors = [
        i for i in items if i.tomshardware_1080p is not None and i.g3d_mark is not None
    ]

    results: list[RankedComponentOutput] = []
    for item in items:
        if item.tomshardware_1080p is not None:
            base_raster = (item.tomshardware_1080p / max_toms) * 97.0
            confidence = "direct"
        elif item.g3d_mark is not None and anchors:
            anchor = min(
                anchors,
                key=lambda a: abs((a.g3d_mark or 0.0) - (item.g3d_mark or 0.0)),
            )
            ratio = (item.g3d_mark or 0.0) / max(anchor.g3d_mark or 1.0, 1.0)
            base_raster = ((anchor.tomshardware_1080p or 0.0) / max_toms) * 97.0 * ratio
            confidence = "anchored"
        elif item.g3d_mark is not None:
            base_raster = (item.g3d_mark / max_g3d) * 90.0
            confidence = "spec_estimated"
        else:
            base_raster = 30.0
            confidence = "spec_estimated"

        vram_gb = (item.vram_mb or 8192) / 1024.0
        lane_penalty = 0.94 if (item.pcie_lanes is not None and item.pcie_lanes <= 8) else 1.0

        score_1080 = _clamp(base_raster * _vram_multiplier(vram_gb, "1080p"))
        score_1440 = _clamp(base_raster * _vram_multiplier(vram_gb, "1440p") * lane_penalty)
        score_4k = _clamp(base_raster * _vram_multiplier(vram_gb, "4k") * lane_penalty)

        feature_bonus = (4.0 if item.supports_dlss else 0.0) + (
            3.0 if item.has_av1_encoder else 0.0
        )
        gaming_score = _clamp(0.45 * score_1080 + 0.35 * score_1440 + 0.20 * score_4k)
        productivity_score = _clamp(
            0.65 * base_raster + 0.20 * min(100.0, vram_gb * 5.0) + feature_bonus * 2.0
        )

        tdp = float(item.tdp_w) if item.tdp_w and item.tdp_w > 0 else 180.0
        efficiency_score = _clamp((gaming_score / tdp) * 240.0)
        longevity_score = _clamp(
            min(100.0, (vram_gb / 16.0) * 75.0) + (15.0 if item.supports_dlss else 5.0)
            + (10.0 if item.has_av1_encoder else 0.0)
        )

        composite = _clamp(
            0.50 * gaming_score
            + 0.20 * productivity_score
            + 0.15 * efficiency_score
            + 0.15 * longevity_score
        )
        results.append(
            RankedComponentOutput(
                component_id=item.component_id,
                gaming_score=gaming_score,
                productivity_score=productivity_score,
                efficiency_score=efficiency_score,
                longevity_score=longevity_score,
                composite_score=composite,
                tier=tier_for_score(composite),
                confidence_level=confidence,
                resolution_scores={
                    "1080p": score_1080,
                    "1440p": score_1440,
                    "4k": score_4k,
                },
                breakdown={
                    "vram_gb": round(vram_gb, 1),
                    "supports_dlss": item.supports_dlss,
                    "has_av1_encoder": item.has_av1_encoder,
                },
            )
        )
    return results


# ---------------------------------------------------------------------------
# PSU Ranking
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class PsuRankingInput:
    component_id: uuid.UUID
    wattage_w: int | None
    atx_version: str | None
    efficiency_rating: str | None
    quality_tier: str | None
    has_12v_2x6: bool
    cybenetics_score: float | None


def rank_psus(items: list[PsuRankingInput]) -> list[RankedComponentOutput]:
    if not items:
        return []

    max_cyb = max((i.cybenetics_score or 0.0 for i in items), default=0.0) or 100.0
    eff_map = {
        "TITANIUM": 98.0,
        "PLATINUM": 92.0,
        "GOLD": 85.0,
        "SILVER": 72.0,
        "BRONZE": 62.0,
        "STANDARD": 45.0,
    }
    tier_penalty = {"E": 0.45, "F": 0.25}

    results: list[RankedComponentOutput] = []
    for item in items:
        if item.cybenetics_score is not None:
            quality = (item.cybenetics_score / max_cyb) * 95.0
            confidence = "direct"
        else:
            quality = eff_map.get((item.efficiency_rating or "").upper(), 58.0)
            confidence = "spec_estimated"

        is_atx3 = bool(
            item.has_12v_2x6
            or (item.atx_version and ("3.0" in item.atx_version or "3.1" in item.atx_version))
        )
        longevity = 92.0 if is_atx3 else 62.0
        eff_score = eff_map.get((item.efficiency_rating or "").upper(), quality)
        if item.quality_tier and item.quality_tier.upper() in tier_penalty:
            quality *= tier_penalty[item.quality_tier.upper()]
            longevity *= 0.4

        composite = _clamp(0.55 * quality + 0.25 * eff_score + 0.20 * longevity)
        results.append(
            RankedComponentOutput(
                component_id=item.component_id,
                gaming_score=composite,
                productivity_score=composite,
                efficiency_score=_clamp(eff_score),
                longevity_score=_clamp(longevity),
                composite_score=composite,
                tier=tier_for_score(composite),
                confidence_level=confidence,
                breakdown={"atx3_ready": is_atx3, "quality_tier": item.quality_tier},
            )
        )
    return results


# ---------------------------------------------------------------------------
# SSD Ranking
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class SsdRankingInput:
    component_id: uuid.UUID
    capacity_gb: int
    is_nvme: bool
    pcie_gen: int | None
    nand_type: str | None
    has_dram: bool | None
    ssd_tester_score: float | None


def rank_ssds(items: list[SsdRankingInput]) -> list[RankedComponentOutput]:
    if not items:
        return []

    max_score = max((i.ssd_tester_score or 0.0 for i in items), default=0.0) or 1.0
    results: list[RankedComponentOutput] = []

    for item in items:
        if item.ssd_tester_score is not None:
            base = (item.ssd_tester_score / max_score) * 90.0
            confidence = "direct"
        else:
            gen_base = {5: 85.0, 4: 72.0, 3: 55.0}.get(item.pcie_gen or 3, 40.0)
            base = gen_base if item.is_nvme else 32.0
            confidence = "spec_estimated"

        nand = (item.nand_type or "").upper()
        nand_adj = 6.0 if nand == "TLC" else (-10.0 if nand == "QLC" else 0.0)
        dram_adj = 6.0 if item.has_dram is True else (-7.0 if item.has_dram is False else 0.0)

        perf = _clamp(base + nand_adj + dram_adj)
        longevity = _clamp(
            (85.0 if nand == "TLC" else 50.0 if nand == "QLC" else 65.0)
            + (10.0 if item.has_dram else 0.0)
        )
        eff = _clamp(75.0 if item.is_nvme else 60.0)
        composite = _clamp(0.65 * perf + 0.25 * longevity + 0.10 * eff)

        results.append(
            RankedComponentOutput(
                component_id=item.component_id,
                gaming_score=perf,
                productivity_score=perf,
                efficiency_score=eff,
                longevity_score=longevity,
                composite_score=composite,
                tier=tier_for_score(composite),
                confidence_level=confidence,
                breakdown={"nand_type": nand or None, "has_dram": item.has_dram},
            )
        )
    return results


# ---------------------------------------------------------------------------
# RAM Ranking
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class RamRankingInput:
    component_id: uuid.UUID
    generation: str
    capacity_gb: int
    module_count: int
    speed_mts: int
    cas_latency: int | None


def rank_rams(items: list[RamRankingInput]) -> list[RankedComponentOutput]:
    results: list[RankedComponentOutput] = []
    for item in items:
        gen = item.generation.upper()
        cl = item.cas_latency or (36 if gen == "DDR5" else 18)
        latency_ns = (cl / max(item.speed_mts, 1)) * 2000.0

        # Lower latency_ns is better: 10ns = ~95, 15ns = ~70
        latency_score = _clamp(125.0 - (latency_ns * 3.5))
        dual_channel_bonus = 10.0 if item.module_count >= 2 else -12.0

        sweet_spot_bonus = 0.0
        if gen == "DDR5" and item.speed_mts >= 6000 and cl <= 32:
            sweet_spot_bonus = 8.0
        elif gen == "DDR4" and item.speed_mts >= 3200 and cl <= 18:
            sweet_spot_bonus = 6.0

        cap_score = _clamp(min(100.0, (item.capacity_gb / 32.0) * 85.0))
        perf = _clamp(latency_score + dual_channel_bonus + sweet_spot_bonus)
        longevity = _clamp((90.0 if gen == "DDR5" else 55.0) * 0.5 + cap_score * 0.5)
        composite = _clamp(0.55 * perf + 0.25 * cap_score + 0.20 * longevity)

        results.append(
            RankedComponentOutput(
                component_id=item.component_id,
                gaming_score=perf,
                productivity_score=_clamp(0.5 * perf + 0.5 * cap_score),
                efficiency_score=80.0,
                longevity_score=longevity,
                composite_score=composite,
                tier=tier_for_score(composite),
                confidence_level="spec_estimated",
                breakdown={
                    "effective_latency_ns": round(latency_ns, 2),
                    "dual_channel": item.module_count >= 2,
                },
            )
        )
    return results


# ---------------------------------------------------------------------------
# Motherboard Ranking
# ---------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class MotherboardRankingInput:
    component_id: uuid.UUID
    socket: str
    vrm_max_tdp_w: int
    m2_slots: int
    pcie_x16_gen: int
    wifi: bool


def rank_motherboards(items: list[MotherboardRankingInput]) -> list[RankedComponentOutput]:
    results: list[RankedComponentOutput] = []
    for item in items:
        vrm_score = _clamp((item.vrm_max_tdp_w / 250.0) * 100.0)
        connectivity = _clamp(
            40.0
            + min(3, item.m2_slots) * 12.0
            + (14.0 if item.pcie_x16_gen >= 5 else 6.0)
            + (10.0 if item.wifi else 0.0)
        )
        longevity = _socket_longevity_score(item.socket)
        composite = _clamp(0.45 * vrm_score + 0.30 * connectivity + 0.25 * longevity)

        results.append(
            RankedComponentOutput(
                component_id=item.component_id,
                gaming_score=composite,
                productivity_score=composite,
                efficiency_score=vrm_score,
                longevity_score=longevity,
                composite_score=composite,
                tier=tier_for_score(composite),
                confidence_level="spec_estimated",
                breakdown={
                    "vrm_max_tdp_w": item.vrm_max_tdp_w,
                    "m2_slots": item.m2_slots,
                    "pcie_x16_gen": item.pcie_x16_gen,
                },
            )
        )
    return results


def benchmark_map(benchmarks: list[Any]) -> dict[tuple[str, str], float]:
    return {(b.source, b.metric_name): float(b.value) for b in benchmarks}
