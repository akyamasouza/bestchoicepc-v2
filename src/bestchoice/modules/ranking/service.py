from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.repository import CatalogRepository
from bestchoice.modules.ranking.models import ComponentRanking, RankingRun
from bestchoice.modules.ranking.schemas import RankedComponentOutput
from bestchoice.modules.ranking.strategies import (
    CpuRankingInput,
    GpuRankingInput,
    MotherboardRankingInput,
    PsuRankingInput,
    RamRankingInput,
    SsdRankingInput,
    benchmark_map,
    rank_cpus,
    rank_gpus,
    rank_motherboards,
    rank_psus,
    rank_rams,
    rank_ssds,
)


class RankingService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.catalog_repo = CatalogRepository(session)

    async def recompute_all(
        self, *, version: str = "2.0.0", notes: str | None = None
    ) -> RankingRun:
        run = RankingRun(version=version, notes=notes)
        self.session.add(run)
        await self.session.flush()

        outputs: list[RankedComponentOutput] = []
        outputs.extend(await self._rank_cpus())
        outputs.extend(await self._rank_gpus())
        outputs.extend(await self._rank_psus())
        outputs.extend(await self._rank_ssds())
        outputs.extend(await self._rank_rams())
        outputs.extend(await self._rank_motherboards())

        for out in outputs:
            self.session.add(
                ComponentRanking(
                    run_id=run.id,
                    component_id=out.component_id,
                    gaming_score=out.gaming_score,
                    productivity_score=out.productivity_score,
                    efficiency_score=out.efficiency_score,
                    longevity_score=out.longevity_score,
                    composite_score=out.composite_score,
                    tier=out.tier,
                    confidence_level=out.confidence_level,
                    resolution_scores=out.resolution_scores,
                    breakdown=out.breakdown,
                )
            )

        await self.session.commit()
        return run

    async def get_latest_rankings_map(self) -> dict[uuid.UUID, ComponentRanking]:
        latest_run = (
            await self.session.execute(
                select(RankingRun).order_by(RankingRun.created_at.desc()).limit(1)
            )
        ).scalar_one_or_none()
        if latest_run is None:
            return {}

        rows = (
            await self.session.execute(
                select(ComponentRanking).where(ComponentRanking.run_id == latest_run.id)
            )
        ).scalars().all()
        return {row.component_id: row for row in rows}

    async def _rank_cpus(self) -> list[RankedComponentOutput]:
        comps = await self.catalog_repo.load_all_active_for_category(ComponentCategory.CPU)
        inputs: list[CpuRankingInput] = []
        for comp in comps:
            if comp.cpu_spec is None:
                continue
            b = benchmark_map(comp.benchmarks)
            inputs.append(
                CpuRankingInput(
                    component_id=comp.id,
                    name=comp.canonical_name,
                    socket=comp.cpu_spec.socket,
                    tdp_w=comp.cpu_spec.tdp_w,
                    has_3d_vcache=comp.cpu_spec.has_3d_vcache,
                    techpowerup_score=b.get(("techpowerup", "relative_application_score")),
                    single_thread_rating=b.get(("passmark", "single_thread_rating")),
                    multithread_rating=b.get(("passmark", "multithread_rating")),
                )
            )
        return rank_cpus(inputs)

    async def _rank_gpus(self) -> list[RankedComponentOutput]:
        comps = await self.catalog_repo.load_all_active_for_category(ComponentCategory.GPU)
        inputs: list[GpuRankingInput] = []
        for comp in comps:
            if comp.gpu_spec is None:
                continue
            b = benchmark_map(comp.benchmarks)
            inputs.append(
                GpuRankingInput(
                    component_id=comp.id,
                    name=comp.canonical_name,
                    vram_mb=comp.gpu_spec.vram_mb,
                    tdp_w=comp.gpu_spec.tdp_w,
                    pcie_lanes=comp.gpu_spec.pcie_lanes,
                    supports_dlss=comp.gpu_spec.supports_dlss,
                    has_av1_encoder=comp.gpu_spec.has_av1_encoder,
                    tomshardware_1080p=b.get(("tomshardware", "1080p_medium_relative")),
                    g3d_mark=b.get(("passmark", "g3d_mark")),
                )
            )
        return rank_gpus(inputs)

    async def _rank_psus(self) -> list[RankedComponentOutput]:
        comps = await self.catalog_repo.load_all_active_for_category(ComponentCategory.PSU)
        inputs = []
        for comp in comps:
            if comp.psu_spec is None:
                continue
            b = benchmark_map(comp.benchmarks)
            inputs.append(
                PsuRankingInput(
                    component_id=comp.id,
                    wattage_w=comp.psu_spec.wattage_w,
                    atx_version=comp.psu_spec.atx_version,
                    efficiency_rating=comp.psu_spec.efficiency_rating,
                    quality_tier=comp.psu_spec.quality_tier,
                    has_12v_2x6=comp.psu_spec.has_12v_2x6,
                    cybenetics_score=b.get(("cybenetics", "cybenetics_score")),
                )
            )
        return rank_psus(inputs)

    async def _rank_ssds(self) -> list[RankedComponentOutput]:
        comps = await self.catalog_repo.load_all_active_for_category(ComponentCategory.SSD)
        inputs = []
        for comp in comps:
            if comp.ssd_spec is None:
                continue
            b = benchmark_map(comp.benchmarks)
            inputs.append(
                SsdRankingInput(
                    component_id=comp.id,
                    capacity_gb=comp.ssd_spec.capacity_gb,
                    is_nvme=comp.ssd_spec.is_nvme,
                    pcie_gen=comp.ssd_spec.pcie_gen,
                    nand_type=comp.ssd_spec.nand_type,
                    has_dram=comp.ssd_spec.has_dram,
                    ssd_tester_score=b.get(("ssd_tester", "ssd_tester_score")),
                )
            )
        return rank_ssds(inputs)

    async def _rank_rams(self) -> list[RankedComponentOutput]:
        comps = await self.catalog_repo.load_all_active_for_category(ComponentCategory.RAM)
        inputs = [
            RamRankingInput(
                component_id=comp.id,
                generation=comp.ram_spec.generation,
                capacity_gb=comp.ram_spec.capacity_gb,
                module_count=comp.ram_spec.module_count,
                speed_mts=comp.ram_spec.speed_mts,
                cas_latency=comp.ram_spec.cas_latency,
            )
            for comp in comps
            if comp.ram_spec is not None
        ]
        return rank_rams(inputs)

    async def _rank_motherboards(self) -> list[RankedComponentOutput]:
        comps = await self.catalog_repo.load_all_active_for_category(ComponentCategory.MOTHERBOARD)
        inputs = [
            MotherboardRankingInput(
                component_id=comp.id,
                socket=comp.motherboard_spec.socket,
                vrm_max_tdp_w=comp.motherboard_spec.vrm_max_tdp_w,
                m2_slots=comp.motherboard_spec.m2_slots,
                pcie_x16_gen=comp.motherboard_spec.pcie_x16_gen,
                wifi=comp.motherboard_spec.wifi,
            )
            for comp in comps
            if comp.motherboard_spec is not None
        ]
        return rank_motherboards(inputs)
