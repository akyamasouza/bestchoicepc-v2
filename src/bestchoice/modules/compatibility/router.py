from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.core.db import get_db
from bestchoice.core.errors import AppError
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import Component
from bestchoice.modules.catalog.repository import CatalogRepository
from bestchoice.modules.compatibility.engine import CompatibilityEngine
from bestchoice.modules.compatibility.schemas import (
    BuildSpecsInput,
    BuildValidateRequest,
    BuildValidateResponse,
)

router = APIRouter(prefix="/v1/builds", tags=["builds"])


def get_compatibility_engine() -> CompatibilityEngine:
    return CompatibilityEngine()


async def _require_component(
    repo: CatalogRepository,
    category: ComponentCategory,
    component_id: uuid.UUID,
) -> Component:
    comp = await repo.get_by_id(category=category, component_id=component_id)
    if comp is None:
        raise AppError(
            code="component_not_found",
            title="Component Not Found",
            detail=f"{category.value} '{component_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return comp


@router.post("/validate", response_model=BuildValidateResponse)
async def validate_build(
    payload: BuildValidateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    engine: Annotated[CompatibilityEngine, Depends(get_compatibility_engine)],
) -> BuildValidateResponse:
    repo = CatalogRepository(db)
    cpu = await _require_component(repo, ComponentCategory.CPU, payload.cpu_id)
    gpu = await _require_component(repo, ComponentCategory.GPU, payload.gpu_id)
    mobo = await _require_component(repo, ComponentCategory.MOTHERBOARD, payload.motherboard_id)
    ram = await _require_component(repo, ComponentCategory.RAM, payload.ram_id)
    ssd = await _require_component(repo, ComponentCategory.SSD, payload.ssd_id)
    psu = await _require_component(repo, ComponentCategory.PSU, payload.psu_id)

    if (
        cpu.cpu_spec is None
        or gpu.gpu_spec is None
        or mobo.motherboard_spec is None
        or ram.ram_spec is None
        or ssd.ssd_spec is None
        or psu.psu_spec is None
    ):
        raise AppError(
            code="incomplete_component_specs",
            title="Incomplete Component Specs",
            detail="One or more selected components are missing technical specifications.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    build_input = BuildSpecsInput(
        cpu_name=cpu.canonical_name,
        cpu_socket=cpu.cpu_spec.socket,
        cpu_tdp_w=cpu.cpu_spec.tdp_w or 65,
        gpu_name=gpu.canonical_name,
        gpu_tdp_w=gpu.gpu_spec.tdp_w or 180,
        gpu_pcie_gen=gpu.gpu_spec.pcie_generation,
        gpu_pcie_lanes=gpu.gpu_spec.pcie_lanes,
        mobo_name=mobo.canonical_name,
        mobo_socket=mobo.motherboard_spec.socket,
        mobo_memory_type=mobo.motherboard_spec.memory_type,
        mobo_memory_slots=mobo.motherboard_spec.memory_slots,
        mobo_m2_slots=mobo.motherboard_spec.m2_slots,
        mobo_pcie_x16_gen=mobo.motherboard_spec.pcie_x16_gen,
        mobo_vrm_max_tdp_w=mobo.motherboard_spec.vrm_max_tdp_w,
        ram_name=ram.canonical_name,
        ram_generation=ram.ram_spec.generation,
        ram_module_count=ram.ram_spec.module_count,
        ssd_name=ssd.canonical_name,
        ssd_is_nvme=ssd.ssd_spec.is_nvme,
        psu_name=psu.canonical_name,
        psu_wattage_w=psu.psu_spec.wattage_w,
        psu_atx_version=psu.psu_spec.atx_version,
        psu_quality_tier=psu.psu_spec.quality_tier,
        psu_has_12v_2x6=psu.psu_spec.has_12v_2x6,
    )
    report = engine.validate(build_input)
    return BuildValidateResponse(
        report=report,
        components={
            "cpu": cpu.canonical_name,
            "gpu": gpu.canonical_name,
            "motherboard": mobo.canonical_name,
            "ram": ram.canonical_name,
            "ssd": ssd.canonical_name,
            "psu": psu.canonical_name,
        },
    )
