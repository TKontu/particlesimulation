#!/usr/bin/env python3
"""Build M1-035 base_1mm study cases (2.0, 1.5, 1.0 mm) on cuda-floor-030 + optional wall_map_sparse.

LLM-built (R26/A132), not expert-reviewed. Reuses cases/splash_collector/splash_collector.json,
validation/runs/M1-035/SCHEME.json, and validation/runs/M1-035/verdict.py geometry invariants
without duplicating physics constants or mutating any existing M1-035 files.

Usage:
  python3 -I build_cases.py --out-dir OUT_DIR [--spacings 2,1.5,1] [--dp-mm 1.0]
                            [--sparse | --no-sparse] [--end-time-s 3.0] [--pinch-relief]
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import math
import pathlib
import sys
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
DEFAULT_BASE_CASE = REPO_ROOT / "cases/splash_collector/splash_collector.json"
DEFAULT_SCHEME = REPO_ROOT / "validation/runs/M1-035/SCHEME.json"
VERDICT_PATH = REPO_ROOT / "validation/runs/M1-035/verdict.py"

ALLOWED_SPACINGS_MM: tuple[float, ...] = (2.0, 1.5, 1.0)
UP_M: float = 0.002  # axis 136.4 -> 138.4 mm, fill 76 -> 78 mm (exact M1-050/RULES.md)
FILL_HEIGHT_M: float = 0.078
MAX_PARTICLES: int = 10_000_000
DEFAULT_END_TIME_S: float = 3.0

# M1-115 cuda-floor-030 wcsph overlay (verified against crates/particlesimulation/src/wcsph.rs)
CUDA_FLOOR_030_OVERLAY: dict[str, Any] = {
    "cfl": 0.41,
    "shift_interval_steps": 3,
    "shift_single_precision": True,
    "reorder_every": 1000,
    "wall_map_corner_convex_only": True,
    "wall_map_reach_test": True,
    "wall_map_half": True,
    "wall_map_fast_f32": True,
    "listless_float4": True,
    "listless_slim_f32": True,
    "riemann_dissipation_min_beta": 0.5,
    "riemann_dissipation_gravity_cut": 0.018,
    "riemann_dissipation_froude_scale": 40.0,
}


def _load_verdict_module() -> Any:
    """Load validation/runs/M1-035/verdict.py without mutating sys.path."""
    spec = importlib.util.spec_from_file_location("m1_035_verdict", VERDICT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load verdict module from {VERDICT_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


VERDICT = _load_verdict_module()


def spacing_tag(dp_mm: float) -> str:
    """Canonical filename tag for a spacing in mm (e.g. 2.0 -> '2mm', 1.5 -> '1.5mm', 1.0 -> '1mm')."""
    return f"{dp_mm:g}mm"


def case_name(dp_mm: float) -> str:
    """Canonical case stem (e.g. 'base_2mm', 'base_1.5mm', 'base_1mm')."""
    return f"base_{spacing_tag(dp_mm)}"


def validate_case_invariants(case_obj: dict[str, Any], expected_dp_mm: float) -> dict[str, float]:
    """Verify exact M1-050/RULES.md geometry and base parameters via verdict.py."""
    if not isinstance(case_obj, dict) or "scene" not in case_obj:
        raise ValueError("Case object must contain top-level 'scene' dict")
    scene = case_obj["scene"]
    role_name, geom = VERDICT.role(scene)
    if role_name != "base":
        raise ValueError(f"Expected verdict.role == 'base', got {role_name!r}")

    for k, want in VERDICT.FIXED.items():
        if abs(geom[k] - want) > 1e-3:
            raise ValueError(f"FIXED invariant mismatch for {k}: got {geom[k]}, want {want}")
    for k, want in VERDICT.BASE.items():
        if abs(geom[k] - want) > 1e-3:
            raise ValueError(f"BASE invariant mismatch for {k}: got {geom[k]}, want {want}")

    if abs(scene["spacing_m"] * 1e3 - expected_dp_mm) > 1e-9:
        raise ValueError(f"spacing_m mismatch: {scene['spacing_m']} vs {expected_dp_mm} mm")
    if abs(scene["fill_height_m"] - FILL_HEIGHT_M) > 1e-9:
        raise ValueError(f"fill_height_m mismatch: {scene['fill_height_m']} vs {FILL_HEIGHT_M}")
    if scene["housing"]["size_m"] != [0.394, 0.266, 0.104]:
        raise ValueError(f"housing size_m mismatch: {scene['housing']['size_m']}")
    if abs(scene["sound_speed_m_s"] - 100.0) > 1e-9:
        raise ValueError(f"sound_speed_m_s mismatch: {scene['sound_speed_m_s']}")
    if abs(scene["clearance_spacings"] - 0.49) > 1e-9:
        raise ValueError(f"clearance_spacings mismatch: {scene['clearance_spacings']}")
    if scene["max_particles"] != MAX_PARTICLES:
        raise ValueError(f"max_particles mismatch: {scene['max_particles']} vs {MAX_PARTICLES}")

    wcsph = scene["wcsph"]
    if not math.isfinite(wcsph["end_time_s"]) or wcsph["end_time_s"] <= 0.0:
        raise ValueError(f"end_time_s must be finite and > 0, got {wcsph['end_time_s']}")
    for k, want in CUDA_FLOOR_030_OVERLAY.items():
        if wcsph.get(k) != want:
            raise ValueError(f"cuda-floor-030 field {k!r} mismatch: got {wcsph.get(k)!r}, want {want!r}")
    return geom


def build_case(
    dp_mm: float,
    *,
    base_case: dict[str, Any] | None = None,
    scheme: dict[str, Any] | None = None,
    sparse: bool = True,
    end_time_s: float = DEFAULT_END_TIME_S,
    pinch_relief: bool = False,
) -> dict[str, Any]:
    """Build one validated M1-035 base_1mm-study SceneCase dict."""
    if not isinstance(dp_mm, (int, float)) or not math.isfinite(dp_mm):
        raise ValueError(f"dp_mm must be finite, got {dp_mm!r}")
    dp_val = float(dp_mm)
    if all(abs(dp_val - allowed) > 1e-9 for allowed in ALLOWED_SPACINGS_MM):
        raise ValueError(f"Unsupported spacing {dp_mm} mm; allowed spacings: {ALLOWED_SPACINGS_MM}")
    if not isinstance(end_time_s, (int, float)) or not math.isfinite(end_time_s) or end_time_s <= 0.0:
        raise ValueError(f"end_time_s must be finite and > 0, got {end_time_s!r}")

    src_case = copy.deepcopy(base_case if base_case is not None else json.loads(DEFAULT_BASE_CASE.read_text()))
    src_scheme = copy.deepcopy(scheme if scheme is not None else json.loads(DEFAULT_SCHEME.read_text()))
    if "end_time_s" in src_scheme:
        raise ValueError("SCHEME.json must not specify end_time_s; pass --end-time-s instead")

    scene = src_case["scene"]
    scene["spacing_m"] = round(dp_val / 1000.0, 9)
    scene["fill_height_m"] = FILL_HEIGHT_M
    scene["max_particles"] = MAX_PARTICLES

    # Exact M1-050/make_cases.py vertical shift (+2 mm) so fill_height=78 mm and window/axis stay exact
    scene["bodies"][0]["shape"]["cylinder"]["centre_m"][1] = round(
        scene["bodies"][0]["shape"]["cylinder"]["centre_m"][1] + UP_M, 7
    )
    scene["circulation"]["window"]["centre_m"][1] = round(
        scene["circulation"]["window"]["centre_m"][1] + UP_M, 7
    )
    scene["circulation"]["return"]["centre_m"][1] = round(
        scene["circulation"]["return"]["centre_m"][1] + UP_M, 7
    )

    wcsph = scene["wcsph"]
    wcsph["end_time_s"] = float(end_time_s)
    wcsph.update(src_scheme)
    wcsph.update(CUDA_FLOOR_030_OVERLAY)

    if sparse:
        wcsph["wall_map_sparse"] = True
    else:
        wcsph.pop("wall_map_sparse", None)

    if pinch_relief:
        wcsph["wall_map_pinch_relief"] = True
    else:
        wcsph.pop("wall_map_pinch_relief", None)

    validate_case_invariants(src_case, dp_val)
    return src_case


def parse_spacings(spec: str) -> list[float]:
    """Parse comma-separated spacings in mm with strict validation."""
    parts = [p.strip() for p in spec.split(",") if p.strip()]
    if not parts:
        raise ValueError("At least one spacing must be specified")
    out: list[float] = []
    seen: set[float] = set()
    for p in parts:
        val = float(p)
        matched = next((a for a in ALLOWED_SPACINGS_MM if abs(val - a) <= 1e-9), None)
        if matched is None:
            raise ValueError(f"Unsupported spacing {p!r}; allowed: {ALLOWED_SPACINGS_MM}")
        if matched not in seen:
            seen.add(matched)
            out.append(matched)
    return out


def build_all(
    out_dir: pathlib.Path,
    spacings_mm: list[float],
    *,
    base_case_path: pathlib.Path = DEFAULT_BASE_CASE,
    scheme_path: pathlib.Path = DEFAULT_SCHEME,
    sparse: bool = True,
    end_time_s: float = DEFAULT_END_TIME_S,
    pinch_relief: bool = False,
) -> dict[str, pathlib.Path]:
    """Generate and write validated case JSON files into out_dir."""
    base_case = json.loads(base_case_path.read_text())
    scheme = json.loads(scheme_path.read_text())
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, pathlib.Path] = {}
    for dp in spacings_mm:
        name = case_name(dp)
        case_obj = build_case(
            dp,
            base_case=base_case,
            scheme=scheme,
            sparse=sparse,
            end_time_s=end_time_s,
            pinch_relief=pinch_relief,
        )
        dst = out_dir / f"{name}.json"
        dst.write_text(json.dumps(case_obj, indent=2, sort_keys=True) + "\n")
        written[name] = dst
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build M1-035 base_1mm study cases (cuda-floor-030 + optional wall_map_sparse)."
    )
    parser.add_argument("--out-dir", type=pathlib.Path, required=True, help="Output directory for case JSON files")
    parser.add_argument("--spacings", default="2,1.5,1", help="Comma-separated spacings in mm (default: 2,1.5,1)")
    parser.add_argument("--dp-mm", type=float, default=None, help="Single spacing in mm (overrides --spacings)")
    parser.add_argument(
        "--sparse",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Emit wall_map_sparse=true (default: --sparse; use --no-sparse for pre-A131 --init-only)",
    )
    parser.add_argument("--end-time-s", type=float, default=DEFAULT_END_TIME_S, help="Simulation end time in s (default: 3.0)")
    parser.add_argument(
        "--pinch-relief",
        action="store_true",
        default=False,
        help="Enable wall_map_pinch_relief (default: off for smooth disk)",
    )
    parser.add_argument("--base-case", type=pathlib.Path, default=DEFAULT_BASE_CASE, help="Base splash_collector.json")
    parser.add_argument("--scheme", type=pathlib.Path, default=DEFAULT_SCHEME, help="Base SCHEME.json")
    args = parser.parse_args(argv)

    spacings = [args.dp_mm] if args.dp_mm is not None else parse_spacings(args.spacings)
    written = build_all(
        args.out_dir,
        spacings,
        base_case_path=args.base_case,
        scheme_path=args.scheme,
        sparse=args.sparse,
        end_time_s=args.end_time_s,
        pinch_relief=args.pinch_relief,
    )
    for name, path in written.items():
        print(f"{name}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
