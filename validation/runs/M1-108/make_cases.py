#!/usr/bin/env python3
"""Generate all M1-108 Stage 1 & Stage 2 validation cases. LLM-built (R26/A38).

Usage: python3 make_cases.py OUT_DIR"""
import json
import pathlib
import subprocess
import sys
import tempfile

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)


def write_json(name: str, obj: dict) -> None:
    (out / f"{name}.json").write_text(json.dumps(obj, indent=1) + "\n")


# 1. Stage 1 — 2 mm turning ring with all cures + two_sided@20 + relaxation 0.10
ring = json.loads((root / "validation/runs/M1-080/cases/ring_2mm_map.json").read_text())
wr = ring["couette"]["wcsph"]
wr["wall_map_guard"] = True
wr["shift_wall_tangent_symmetric"] = False
wr["shift_wall_tangent_exact_normal"] = True
wr["wall_map_corner_exact_normal"] = True
wr["wall_map_ksum_lattice"] = True
wr["density_reset_two_sided"] = True
wr["density_reset_interval_steps"] = 20
wr["density_reset_relaxation"] = 0.10
write_json("ring_2mm_cure", ring)

with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    subprocess.run([sys.executable, root / "validation/runs/M1-097/make_cases.py", t], check=True)
    c4 = json.loads((t / "both_4mm.json").read_text())
    c2 = json.loads((t / "both_2mm.json").read_text())

    # Base 4 mm splash with all cures (cylindrical S_lat + Cure 2 + Cure 2b + two_sided)
    w4 = c4["scene"]["wcsph"]
    assert w4["exact_wall_map"] is True and w4["wall_map_guard"] is True
    assert w4["density_follows_shift"] == "none"
    w4["shift_wall_tangent_symmetric"] = False
    w4["shift_wall_tangent_exact_normal"] = True
    w4["wall_map_corner_exact_normal"] = True
    w4["wall_map_ksum_lattice"] = True
    w4["wall_map_inward_damping"] = False
    w4["density_reset_two_sided"] = True
    w4["end_time_s"] = 0.15

    # Stage 1: splash_4mm_cure_rel010_20, splash_4mm_cure_rel020_20, splash_4mm_cure_rel100_50
    for name, iv, beta in [
        ("splash_4mm_cure_rel010_20", 20, 0.10),
        ("splash_4mm_cure_rel020_20", 20, 0.20),
        ("splash_4mm_cure_rel100_50", 50, 1.00),
    ]:
        c = json.loads(json.dumps(c4))
        c["scene"]["wcsph"]["density_reset_interval_steps"] = iv
        if beta < 1.0:
            c["scene"]["wcsph"]["density_reset_relaxation"] = beta
        write_json(name, c)

    # Stage 1: still_4mm_rel010_20 (housing-only still box + wall_map_ksum_lattice + two_sided@20 + rel 0.10)
    c4_still = json.loads(json.dumps(c4))
    ws = c4_still["scene"]["wcsph"]
    ws["density_reset_interval_steps"] = 20
    ws["density_reset_relaxation"] = 0.10
    ws["shift_wall_tangent_exact_normal"] = False
    ws["shift_wall_tangent_symmetric"] = True
    ws["wall_map_corner_exact_normal"] = False
    c4_still["scene"]["bodies"] = [
        {
            "label": "dummy_high_disk",
            "shape": {
                "cylinder": {
                    "centre_m": [0.197, 0.210, 0.052],
                    "radius_m": 0.020,
                    "length_m": 0.020,
                }
            },
            "omega_rad_s": 0.0,
            "ramp_s": 0.1,
        }
    ]
    c4_still["scene"].pop("circulation", None)
    ws["end_time_s"] = 0.05
    write_json("still_4mm_rel010_20", c4_still)

    # Base 2 mm splash with Cure 2 + Cure 2b
    w2 = c2["scene"]["wcsph"]
    assert w2["exact_wall_map"] is True and w2["wall_map_guard"] is True
    assert w2["density_follows_shift"] == "none"
    w2["shift_wall_tangent_symmetric"] = False
    w2["shift_wall_tangent_exact_normal"] = True
    w2["wall_map_corner_exact_normal"] = True
    w2["wall_map_inward_damping"] = False

    # Stage 2: splash_2mm_exact_corner_030s (0.30 s, Cure 2 + Cure 2b only, no density reset)
    c2_ex = json.loads(json.dumps(c2))
    c2_ex["scene"]["wcsph"]["end_time_s"] = 0.30
    write_json("splash_2mm_exact_corner_030s", c2_ex)

    # Stage 2: splash_2mm_cure_1s candidates (winning (iv, beta) selected after Stage 1 gate)
    for tag, iv, beta in [
        ("rel010_20", 20, 0.10),
        ("rel020_20", 20, 0.20),
        ("rel100_50", 50, 1.00),
    ]:
        c2_cure = json.loads(json.dumps(c2))
        w = c2_cure["scene"]["wcsph"]
        w["wall_map_ksum_lattice"] = True
        w["density_reset_two_sided"] = True
        w["density_reset_interval_steps"] = iv
        if beta < 1.0:
            w["density_reset_relaxation"] = beta
        w["end_time_s"] = 1.0
        write_json(f"splash_2mm_cure_1s_{tag}", c2_cure)
