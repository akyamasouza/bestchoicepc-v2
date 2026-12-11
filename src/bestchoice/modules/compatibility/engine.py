from __future__ import annotations

import math
from typing import Protocol

from bestchoice.modules.compatibility.schemas import (
    BuildSpecsInput,
    CompatibilityIssue,
    CompatibilityReport,
)


def _norm(value: str) -> str:
    return value.upper().replace(" ", "").strip()


class CompatibilityRule(Protocol):
    def evaluate(self, build: BuildSpecsInput) -> list[CompatibilityIssue]: ...


class SocketCompatibilityRule:
    def evaluate(self, build: BuildSpecsInput) -> list[CompatibilityIssue]:
        if _norm(build.cpu_socket) != _norm(build.mobo_socket):
            return [
                CompatibilityIssue(
                    code="socket_mismatch",
                    severity="blocking",
                    message=(
                        f"CPU socket '{build.cpu_socket}' is incompatible with "
                        f"motherboard socket '{build.mobo_socket}'."
                    ),
                    affected_categories=["cpu", "motherboard"],
                )
            ]
        return []


class MemoryCompatibilityRule:
    def evaluate(self, build: BuildSpecsInput) -> list[CompatibilityIssue]:
        issues: list[CompatibilityIssue] = []
        if _norm(build.mobo_memory_type) != _norm(build.ram_generation):
            issues.append(
                CompatibilityIssue(
                    code="memory_type_mismatch",
                    severity="blocking",
                    message=(
                        f"Motherboard requires {build.mobo_memory_type} memory, "
                        f"but RAM is {build.ram_generation}."
                    ),
                    affected_categories=["motherboard", "ram"],
                )
            )
        if build.ram_module_count > build.mobo_memory_slots:
            issues.append(
                CompatibilityIssue(
                    code="memory_slots_exceeded",
                    severity="blocking",
                    message=(
                        f"RAM kit has {build.ram_module_count} modules, exceeding "
                        f"motherboard's {build.mobo_memory_slots} DIMM slots."
                    ),
                    affected_categories=["motherboard", "ram"],
                )
            )
        if build.ram_module_count == 1:
            issues.append(
                CompatibilityIssue(
                    code="single_channel_ram",
                    severity="warning",
                    message="Single-module RAM runs in single-channel mode; 2 modules recommended.",
                    affected_categories=["ram"],
                )
            )
        return issues


class StorageCompatibilityRule:
    def evaluate(self, build: BuildSpecsInput) -> list[CompatibilityIssue]:
        if build.ssd_is_nvme and build.mobo_m2_slots < 1:
            return [
                CompatibilityIssue(
                    code="missing_m2_slot",
                    severity="blocking",
                    message="NVMe SSD requires at least 1 M.2 slot on the motherboard.",
                    affected_categories=["motherboard", "ssd"],
                )
            ]
        return []


class PsuWattageAndQualityRule:
    def evaluate(self, build: BuildSpecsInput) -> list[CompatibilityIssue]:
        issues: list[CompatibilityIssue] = []
        system_tdp = build.cpu_tdp_w + build.gpu_tdp_w + 100
        recommended_w = math.ceil(system_tdp * 1.35)

        if build.psu_wattage_w is not None and build.psu_wattage_w < recommended_w:
            issues.append(
                CompatibilityIssue(
                    code="insufficient_psu_wattage",
                    severity="blocking",
                    message=(
                        f"PSU wattage ({build.psu_wattage_w}W) is below recommended "
                        f"{recommended_w}W for {system_tdp}W estimated system load."
                    ),
                    affected_categories=["psu", "cpu", "gpu"],
                )
            )

        tier = (build.psu_quality_tier or "").upper()
        if tier in ("E", "F") and system_tdp > 350:
            issues.append(
                CompatibilityIssue(
                    code="unsafe_psu_tier",
                    severity="blocking",
                    message=(
                        f"PSU quality tier '{tier}' is blocked for systems above 350W TDP."
                    ),
                    affected_categories=["psu"],
                )
            )

        is_atx3 = bool(
            build.psu_has_12v_2x6
            or (
                build.psu_atx_version
                and ("3.0" in build.psu_atx_version or "3.1" in build.psu_atx_version)
            )
        )
        if build.gpu_tdp_w >= 300 and not is_atx3:
            issues.append(
                CompatibilityIssue(
                    code="missing_atx3_transient_headroom",
                    severity="warning",
                    message=(
                        f"GPU TDP is {build.gpu_tdp_w}W; an ATX 3.0/3.1 PSU with 12V-2x6 "
                        "is recommended to handle transient power spikes."
                    ),
                    affected_categories=["psu", "gpu"],
                )
            )
        return issues


class VrmAndPcieAdvisoryRule:
    def evaluate(self, build: BuildSpecsInput) -> list[CompatibilityIssue]:
        issues: list[CompatibilityIssue] = []
        if build.cpu_tdp_w > build.mobo_vrm_max_tdp_w:
            issues.append(
                CompatibilityIssue(
                    code="vrm_thermal_headroom_warning",
                    severity="warning",
                    message=(
                        f"CPU TDP ({build.cpu_tdp_w}W) exceeds motherboard VRM comfort limit "
                        f"({build.mobo_vrm_max_tdp_w}W); thermal throttling may occur."
                    ),
                    affected_categories=["cpu", "motherboard"],
                )
            )

        if (
            build.gpu_pcie_gen is not None
            and build.gpu_pcie_gen >= 4
            and build.gpu_pcie_lanes is not None
            and build.gpu_pcie_lanes <= 8
            and build.mobo_pcie_x16_gen <= 3
        ):
            issues.append(
                CompatibilityIssue(
                    code="pcie_bandwidth_bottleneck",
                    severity="warning",
                    message=(
                        f"GPU uses PCIe {build.gpu_pcie_gen}.0 x{build.gpu_pcie_lanes} on a "
                        f"PCIe {build.mobo_pcie_x16_gen}.0 motherboard slot, reducing bandwidth."
                    ),
                    affected_categories=["gpu", "motherboard"],
                )
            )
        return issues


class CompatibilityEngine:
    def __init__(self, rules: list[CompatibilityRule] | None = None) -> None:
        self.rules: list[CompatibilityRule] = rules or [
            SocketCompatibilityRule(),
            MemoryCompatibilityRule(),
            StorageCompatibilityRule(),
            PsuWattageAndQualityRule(),
            VrmAndPcieAdvisoryRule(),
        ]

    def validate(self, build: BuildSpecsInput) -> CompatibilityReport:
        blocking: list[CompatibilityIssue] = []
        warnings: list[CompatibilityIssue] = []

        for rule in self.rules:
            for issue in rule.evaluate(build):
                if issue.severity == "blocking":
                    blocking.append(issue)
                else:
                    warnings.append(issue)

        system_tdp = build.cpu_tdp_w + build.gpu_tdp_w + 100
        recommended_psu = math.ceil(system_tdp * 1.35)

        return CompatibilityReport(
            is_compatible=len(blocking) == 0,
            blocking_issues=blocking,
            warnings=warnings,
            estimated_system_tdp_w=system_tdp,
            recommended_psu_w=recommended_psu,
        )
