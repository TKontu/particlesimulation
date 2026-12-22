#!/usr/bin/env python3
"""Build the 4 controlled splash_4mm & splash_2mm SceneCase JSONs for M1-118 (R26/A98).

Reuses the exact Leprince disk-splash geometry from validation/runs/M1-097/make_cases.py
and the M1-109 winning @100, beta=0.02 locked cure stack, plus wall_map_corner_convex_only
and the M1-115 speed stack (wall_map_half = false required by wall_map.rs:791 for
monaghan_central).

Zero solver edits. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
M1_097_MAKE_CASES = ROOT / "validation" / "runs" / "M1-097" / "make_cases.py"

CASE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "splash_4mm_morris",
        "size": "4mm",
        "dp_mm": 4.0,
        "variant": "morris_locked",
        "viscosity_form": "morris",
        "viscous_cfl": 0.125,
        "end_time_s": 0.15,
        "save_every_s": 0.01,
        "windows": [
            {"name": "steady_010_015", "t0": 0.10, "t1": 0.15},
        ],
    },
    {
        "id": "splash_4mm_central",
        "size": "4mm",
        "dp_mm": 4.0,
        "variant": "monaghan_central",
        "viscosity_form": "monaghan_central",
        "viscous_cfl": 0.05,
        "end_time_s": 0.15,
        "save_every_s": 0.01,
        "windows": [
            {"name": "steady_010_015", "t0": 0.10, "t1": 0.15},
        ],
    },
    {
        "id": "splash_2mm_morris",
        "size": "2mm",
        "dp_mm": 2.0,
        "variant": "morris_locked",
        "viscosity_form": "morris",
        "viscous_cfl": 0.125,
        "end_time_s": 0.30,
        "save_every_s": 0.02,
        "windows": [
            {"name": "parity_010_015", "t0": 0.10, "t1": 0.15},
            {"name": "developed_020_030", "t0": 0.20, "t1": 0.30},
        ],
    },
    {
        "id": "splash_2mm_central",
        "size": "2mm",
        "dp_mm": 2.0,
        "variant": "monaghan_central",
        "viscosity_form": "monaghan_central",
        "viscous_cfl": 0.05,
        "end_time_s": 0.30,
        "save_every_s": 0.02,
        "windows": [
            {"name": "parity_010_015", "t0": 0.10, "t1": 0.15},
            {"name": "developed_020_030", "t0": 0.20, "t1": 0.30},
        ],
    },
)


def apply_locked_m109_and_m115_stack(case_obj: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """Apply M1-109 winning @100, beta=0.02 stack + convex corner + M1-115 speed stack."""
    out = json.loads(json.dumps(case_obj))
    w = out["scene"]["wcsph"]
    assert w["exact_wall_map"] is True and w["wall_map_guard"] is True
    assert w["density_follows_shift"] == "none"

    # M1-109 winning cure stack (@100, beta=0.02)
    w["shift_wall_tangent_symmetric"] = False
    w["shift_wall_tangent_exact_normal"] = True
    w["wall_map_corner_exact_normal"] = True
    w["wall_map_ksum_lattice"] = True
    w["wall_map_inward_damping"] = False
    w["density_reset_two_sided"] = True
    w["density_reset_interval_steps"] = 100
    w["density_reset_relaxation"] = 0.02

    # M1-118 convex corner + M1-115 speed stack (f32 wall maps shared by both variants)
    w["wall_map_corner_convex_only"] = True
    w["reorder_every"] = 1000
    w["wall_map_reach_test"] = True
    w["shift_single_precision"] = True
    w["listless_float4"] = True
    w["wall_map_half"] = False

    # Case-specific duration & viscosity form
    w["end_time_s"] = float(spec["end_time_s"])
    w["viscosity_form"] = str(spec["viscosity_form"])
    w["viscous_cfl"] = float(spec["viscous_cfl"])
    return out


def build_all(out_dir: pathlib.Path) -> list[dict[str, Any]]:
    cases_dir = out_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        t = pathlib.Path(tmp)
        subprocess.run([sys.executable, str(M1_097_MAKE_CASES), str(t)], check=True)
        bases = {
            "4mm": json.loads((t / "both_4mm.json").read_text(encoding="utf-8")),
            "2mm": json.loads((t / "both_2mm.json").read_text(encoding="utf-8")),
        }

    manifest: list[dict[str, Any]] = []
    for spec in CASE_SPECS:
        cid = spec["id"]
        case_obj = apply_locked_m109_and_m115_stack(bases[spec["size"]], spec)
        path = cases_dir / f"{cid}.json"
        path.write_text(json.dumps(case_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        manifest.append(
            {
                **spec,
                "case_path": str(path),
            }
        )

    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out_dir", type=pathlib.Path, help="Output directory for cases/ and manifest.json")
    args = ap.parse_args()
    manifest = build_all(args.out_dir.resolve())
    print(f"Wrote {len(manifest)} splash SceneCase JSONs to {args.out_dir / 'cases'}")


if __name__ == "__main__":
    main()
