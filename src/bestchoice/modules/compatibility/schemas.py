from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel


class CompatibilityIssue(BaseModel):
    code: str
    severity: Literal["blocking", "warning"]
    message: str
    affected_categories: list[str]


class CompatibilityReport(BaseModel):
    is_compatible: bool
    blocking_issues: list[CompatibilityIssue]
    warnings: list[CompatibilityIssue]
    estimated_system_tdp_w: int
    recommended_psu_w: int


class BuildValidateRequest(BaseModel):
    cpu_id: uuid.UUID
    gpu_id: uuid.UUID
    motherboard_id: uuid.UUID
    ram_id: uuid.UUID
    ssd_id: uuid.UUID
    psu_id: uuid.UUID


class BuildValidateResponse(BaseModel):
    report: CompatibilityReport
    components: dict[str, str]


@dataclass(frozen=True, slots=True)
class BuildSpecsInput:
    cpu_name: str
    cpu_socket: str
    cpu_tdp_w: int
    gpu_name: str
    gpu_tdp_w: int
    gpu_pcie_gen: int | None
    gpu_pcie_lanes: int | None
    mobo_name: str
    mobo_socket: str
    mobo_memory_type: str
    mobo_memory_slots: int
    mobo_m2_slots: int
    mobo_pcie_x16_gen: int
    mobo_vrm_max_tdp_w: int
    ram_name: str
    ram_generation: str
    ram_module_count: int
    ssd_name: str
    ssd_is_nvme: bool
    psu_name: str
    psu_wattage_w: int | None
    psu_atx_version: str | None
    psu_quality_tier: str | None
    psu_has_12v_2x6: bool
