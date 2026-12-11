from __future__ import annotations

import argparse
import asyncio
import importlib.util
import re
import unicodedata
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bestchoice.core.db import async_session_factory
from bestchoice.modules.catalog.enums import ComponentCategory
from bestchoice.modules.catalog.models import (
    BenchmarkMeasurement,
    Component,
    ComponentAlias,
    CpuSpec,
    GpuSpec,
    MotherboardSpec,
    PsuSpec,
    RamSpec,
    SsdSpec,
)

DEFAULT_V1_DATA_DIR = Path(
    r"c:\Users\akyama.vieira\Documents\Projetos\bestchoicepc-backend\app\data"
)


def normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", ascii_only.lower()).strip()
    return re.sub(r"\s+", " ", cleaned)


def slugify(category: ComponentCategory, name: str, sku: str | None) -> str:
    base = normalize_text(name).replace(" ", "-")[:140]
    if sku:
        sku_part = normalize_text(sku).replace(" ", "-")[:40]
        if sku_part and sku_part not in base:
            return f"{category.value}-{base}-{sku_part}"[:195]
    return f"{category.value}-{base}"[:195]


def _load_module_attr(file_path: Path, attr_name: str) -> Any:
    spec = importlib.util.spec_from_file_location(file_path.stem, file_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load dataset module: {file_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, attr_name)


def _infer_cpu_brand(name: str) -> str | None:
    lower = name.lower()
    if "ryzen" in lower or "amd" in lower or "athlon" in lower:
        return "AMD"
    if "intel" in lower or "core" in lower or "pentium" in lower or "celeron" in lower:
        return "Intel"
    return None


def _infer_cpu_memory_support(socket: str) -> str:
    upper = socket.upper()
    if upper == "AM5" or "1851" in upper:
        return "DDR5"
    if upper == "AM4" or "1200" in upper:
        return "DDR4"
    if "1700" in upper:
        return "DDR4/DDR5"
    return "DDR4"


def _parse_gpu_bus(bus_interface: str | None) -> tuple[int | None, int | None]:
    if not bus_interface:
        return None, None
    gen_match = re.search(r"pcie\s*(\d+)", bus_interface.lower())
    lanes_match = re.search(r"x(\d+)", bus_interface.lower())
    return (
        int(gen_match.group(1)) if gen_match else None,
        int(lanes_match.group(1)) if lanes_match else None,
    )


def _parse_ssd_interface(interface: str | None) -> tuple[bool, int | None]:
    if not interface:
        return False, None
    lower = interface.lower()
    if "pcie" in lower or "nvme" in lower:
        gen_match = re.search(r"pcie\s*(\d+)", lower)
        return True, int(gen_match.group(1)) if gen_match else 4
    return False, None


def _infer_mobo_memory_type(socket: str, raw_mem: str | None, name: str) -> str:
    if raw_mem:
        return raw_mem.upper()
    lower = name.lower()
    if "ddr5" in lower:
        return "DDR5"
    if "ddr4" in lower:
        return "DDR4"
    upper_socket = socket.upper()
    if upper_socket == "AM5" or "1851" in upper_socket:
        return "DDR5"
    return "DDR4"


def _infer_mobo_vrm_max_tdp(chipset: str | None) -> int:
    if not chipset:
        return 125
    upper = chipset.upper()
    if any(prefix in upper for prefix in ("X870", "X670", "Z890", "Z790", "Z690", "X570")):
        return 250
    if any(prefix in upper for prefix in ("B850", "B650", "B760", "B660", "B550", "B860")):
        return 170
    return 105


async def _upsert_component(
    session: AsyncSession,
    *,
    category: ComponentCategory,
    slug: str,
    canonical_name: str,
    brand: str | None,
    sku_code: str | None,
    aliases: list[str],
    benchmarks: list[tuple[str, str, float]],
    existing_slugs: set[str],
) -> Component | None:
    if slug in existing_slugs:
        return None
    existing_slugs.add(slug)

    component = Component(
        category=category,
        slug=slug,
        canonical_name=canonical_name,
        brand=brand,
        sku_code=sku_code,
    )
    session.add(component)
    await session.flush()

    seen_aliases: set[str] = set()
    for alias in [canonical_name, *aliases]:
        norm = normalize_text(alias)
        if norm and norm not in seen_aliases:
            seen_aliases.add(norm)
            session.add(
                ComponentAlias(
                    component_id=component.id,
                    alias_name=alias[:300],
                    normalized_alias=norm[:300],
                )
            )

    for source, metric_name, value in benchmarks:
        session.add(
            BenchmarkMeasurement(
                component_id=component.id,
                source=source,
                metric_name=metric_name,
                value=float(value),
            )
        )

    return component


async def import_v1_datasets(
    session: AsyncSession,
    *,
    data_dir: Path = DEFAULT_V1_DATA_DIR,
) -> dict[str, int]:
    existing_slugs = set((await session.execute(select(Component.slug))).scalars().all())
    counts: dict[str, int] = {cat.value: 0 for cat in ComponentCategory}

    # 1. CPUs
    cpus: list[dict[str, Any]] = _load_module_attr(data_dir / "cpus.py", "CPUS")
    tpu_cpu_scores: dict[str, float] = _load_module_attr(
        data_dir / "cpu_techpowerup.py", "TECHPOWERUP_CPU_APPLICATION_SCORES"
    )
    for row in cpus:
        name = str(row["name"]).strip()
        slug = slugify(ComponentCategory.CPU, name, row.get("sku"))
        norm_name = normalize_text(name)
        benchmarks: list[tuple[str, str, float]] = []
        bench = row.get("benchmark") or {}
        if bench.get("multithread_rating") is not None:
            benchmarks.append(
                ("passmark", "multithread_rating", float(bench["multithread_rating"]))
            )
        if bench.get("single_thread_rating") is not None:
            benchmarks.append(
                ("passmark", "single_thread_rating", float(bench["single_thread_rating"]))
            )
        if norm_name in tpu_cpu_scores:
            benchmarks.append(
                ("techpowerup", "relative_application_score", float(tpu_cpu_scores[norm_name]))
            )

        aliases = [str(row["other_names"])] if row.get("other_names") else []
        comp = await _upsert_component(
            session,
            category=ComponentCategory.CPU,
            slug=slug,
            canonical_name=name,
            brand=_infer_cpu_brand(name),
            sku_code=row.get("sku"),
            aliases=aliases,
            benchmarks=benchmarks,
            existing_slugs=existing_slugs,
        )
        if comp is None:
            continue
        socket = str(row.get("socket") or "UNKNOWN")
        session.add(
            CpuSpec(
                component_id=comp.id,
                socket=socket,
                cores=row.get("cores"),
                threads=row.get("threads"),
                base_clock_ghz=row.get("clockspeed_ghz"),
                turbo_clock_ghz=row.get("turbo_speed_ghz"),
                tdp_w=row.get("typical_tdp_w"),
                memory_type_support=_infer_cpu_memory_support(socket),
                has_3d_vcache="x3d" in name.lower(),
                integrated_graphics="radeon graphics" in str(row.get("description") or "").lower(),
            )
        )
        counts[ComponentCategory.CPU.value] += 1

    # 2. GPUs
    gpus: list[dict[str, Any]] = _load_module_attr(data_dir / "gpus.py", "GPUS")
    toms_gpu_scores: dict[str, float] = _load_module_attr(
        data_dir / "gpus_tomshardware.py", "TOMSHARDWARE_GPU_1080P_MEDIUM_SCORES"
    )
    for row in gpus:
        name = str(row["name"]).strip()
        slug = slugify(ComponentCategory.GPU, name, row.get("sku"))
        norm_name = normalize_text(name)
        benchmarks = []
        bench = row.get("benchmark") or {}
        if bench.get("g3d_mark") is not None:
            benchmarks.append(("passmark", "g3d_mark", float(bench["g3d_mark"])))
        if norm_name in toms_gpu_scores:
            benchmarks.append(
                ("tomshardware", "1080p_medium_relative", float(toms_gpu_scores[norm_name]))
            )

        aliases = [str(row["other_names"])] if row.get("other_names") else []
        comp = await _upsert_component(
            session,
            category=ComponentCategory.GPU,
            slug=slug,
            canonical_name=name,
            brand=row.get("brand"),
            sku_code=row.get("sku"),
            aliases=aliases,
            benchmarks=benchmarks,
            existing_slugs=existing_slugs,
        )
        if comp is None:
            continue
        pcie_gen, pcie_lanes = _parse_gpu_bus(row.get("bus_interface"))
        chip_brand = str(row.get("brand") or "").upper()
        session.add(
            GpuSpec(
                component_id=comp.id,
                chip_brand=row.get("brand"),
                bus_interface=row.get("bus_interface"),
                pcie_generation=pcie_gen,
                pcie_lanes=pcie_lanes,
                vram_mb=row.get("memory_size_mb"),
                core_clock_mhz=row.get("core_clock_mhz"),
                tdp_w=row.get("max_tdp_w"),
                supports_dlss=chip_brand == "NVIDIA" and "rtx" in name.lower(),
                supports_fsr=True,
                has_av1_encoder=any(
                    tag in name.lower() for tag in ("rtx 40", "rtx 50", "rx 7", "rx 9", "arc")
                ),
            )
        )
        counts[ComponentCategory.GPU.value] += 1

    # 3. Motherboards
    mobos: list[dict[str, Any]] = _load_module_attr(data_dir / "motherboards.py", "MOTHERBOARDS")
    for row in mobos:
        name = str(row["name"]).strip()
        slug = slugify(ComponentCategory.MOTHERBOARD, name, row.get("sku"))
        comp = await _upsert_component(
            session,
            category=ComponentCategory.MOTHERBOARD,
            slug=slug,
            canonical_name=name,
            brand=row.get("brand"),
            sku_code=row.get("sku"),
            aliases=[],
            benchmarks=[],
            existing_slugs=existing_slugs,
        )
        if comp is None:
            continue
        socket = str(row.get("socket") or "UNKNOWN")
        chipset = row.get("chipset")
        mem_type = _infer_mobo_memory_type(socket, row.get("memory_generation"), name)
        session.add(
            MotherboardSpec(
                component_id=comp.id,
                cpu_brand=row.get("cpu_brand"),
                socket=socket,
                chipset=chipset,
                form_factor=row.get("form_factor"),
                memory_type=mem_type,
                memory_slots=2
                if "2xddr" in name.lower() or "itx" in str(row.get("form_factor") or "").lower()
                else 4,
                m2_slots=1
                if any(c in str(chipset or "").upper() for c in ("A320", "A520", "H510", "H610"))
                else 2,
                pcie_x16_gen=5
                if any(
                    c in str(chipset or "").upper()
                    for c in ("X870", "B850", "Z890", "X670E", "B650E")
                )
                else 4,
                vrm_max_tdp_w=_infer_mobo_vrm_max_tdp(chipset),
                wifi=bool(row.get("wifi")),
                bluetooth=bool(row.get("bluetooth")),
            )
        )
        counts[ComponentCategory.MOTHERBOARD.value] += 1

    # 4. RAMs
    rams: list[dict[str, Any]] = _load_module_attr(data_dir / "rams.py", "RAMS")
    for row in rams:
        if row.get("device") == "notebook":
            continue
        name = str(row["name"]).strip()
        slug = slugify(ComponentCategory.RAM, name, row.get("sku"))
        comp = await _upsert_component(
            session,
            category=ComponentCategory.RAM,
            slug=slug,
            canonical_name=name,
            brand=row.get("brand"),
            sku_code=row.get("sku"),
            aliases=[],
            benchmarks=[],
            existing_slugs=existing_slugs,
        )
        if comp is None:
            continue
        capacity_gb = int(row.get("capacity_gb") or 16)
        module_count = int(row.get("module_count") or 1)
        cap_per_mod = int(row.get("capacity_per_module_gb") or max(1, capacity_gb // module_count))
        session.add(
            RamSpec(
                component_id=comp.id,
                generation=str(row.get("generation") or "DDR4").upper(),
                form_factor=str(row.get("form_factor") or "UDIMM"),
                capacity_gb=capacity_gb,
                module_count=module_count,
                capacity_per_module_gb=cap_per_mod,
                speed_mts=int(row.get("speed_mhz") or 3200),
                cas_latency=row.get("cl"),
                rgb=bool(row.get("rgb")),
            )
        )
        counts[ComponentCategory.RAM.value] += 1

    # 5. SSDs
    ssds: list[dict[str, Any]] = _load_module_attr(data_dir / "ssds.py", "SSDS")
    for row in ssds:
        name = str(row["name"]).strip()
        slug = slugify(ComponentCategory.SSD, name, row.get("sku"))
        benchmarks = []
        bench = row.get("benchmark") or {}
        if bench.get("ssd_tester_score") is not None:
            benchmarks.append(("ssd_tester", "ssd_tester_score", float(bench["ssd_tester_score"])))
        comp = await _upsert_component(
            session,
            category=ComponentCategory.SSD,
            slug=slug,
            canonical_name=name,
            brand=row.get("brand"),
            sku_code=row.get("sku"),
            aliases=[],
            benchmarks=benchmarks,
            existing_slugs=existing_slugs,
        )
        if comp is None:
            continue
        interface = str(row.get("interface") or "PCIe 4.0 x4")
        is_nvme, pcie_gen = _parse_ssd_interface(interface)
        session.add(
            SsdSpec(
                component_id=comp.id,
                capacity_gb=int(row.get("capacity_gb") or 1000),
                interface=interface,
                is_nvme=is_nvme,
                pcie_gen=pcie_gen,
                nand_type=row.get("nand"),
                has_dram=row.get("dram"),
            )
        )
        counts[ComponentCategory.SSD.value] += 1

    # 6. PSUs
    psus: list[dict[str, Any]] = _load_module_attr(data_dir / "psus.py", "PSUS")
    for row in psus:
        name = str(row["name"]).strip()
        slug = slugify(ComponentCategory.PSU, name, row.get("sku"))
        benchmarks = []
        bench = row.get("benchmark") or {}
        if bench.get("cybenetics_score") is not None:
            benchmarks.append(("cybenetics", "cybenetics_score", float(bench["cybenetics_score"])))
        comp = await _upsert_component(
            session,
            category=ComponentCategory.PSU,
            slug=slug,
            canonical_name=name,
            brand=row.get("brand"),
            sku_code=row.get("sku"),
            aliases=[],
            benchmarks=benchmarks,
            existing_slugs=existing_slugs,
        )
        if comp is None:
            continue
        atx_ver = row.get("atx_version")
        wattage = row.get("wattage_w")
        if wattage is None:
            w_match = re.search(r"(\d{3,4})\s*w?\b", name.lower())
            if w_match:
                candidate_w = int(w_match.group(1))
                if 300 <= candidate_w <= 2000:
                    wattage = candidate_w
        session.add(
            PsuSpec(
                component_id=comp.id,
                wattage_w=wattage,
                form_factor=row.get("form_factor"),
                atx_version=atx_ver,
                efficiency_rating=row.get("efficiency_rating"),
                noise_rating=row.get("noise_rating"),
                has_12v_2x6=bool(atx_ver and ("3.0" in atx_ver or "3.1" in atx_ver)),
            )
        )
        counts[ComponentCategory.PSU.value] += 1

    await session.commit()
    return counts


async def _main() -> None:
    parser = argparse.ArgumentParser(description="Import v1 reference datasets into v2 database")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_V1_DATA_DIR)
    args = parser.parse_args()

    async with async_session_factory() as session:
        counts = await import_v1_datasets(session, data_dir=args.data_dir)
    print(f"Imported components: {counts}")


if __name__ == "__main__":
    asyncio.run(_main())
