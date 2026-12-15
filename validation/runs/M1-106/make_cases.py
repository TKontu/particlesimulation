#!/usr/bin/env python3
"""Generate all M1-106 Stage 1 & Stage 2 validation cases. LLM-built (R26/A36).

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


# 1. Stage 1 — Flat-plate jet with guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal
jet = json.loads((root / "validation/runs/M1-087/cases/jet_on_guard.json").read_text())
wj = next(iter(jet.values()))["wcsph"]
wj["shift_wall_tangent_symmetric"] = False
wj["shift_wall_tangent_exact_normal"] = True
wj["wall_map_corner_exact_normal"] = True
wj["wall_map_inward_damping"] = False
write_json("jet_guard_corner", jet)

# 2. Stage 1 — 2 mm turning ring with all cures + wall_map_guard + density_reset_two_sided@20
ring = json.loads((root / "validation/runs/M1-080/cases/ring_2mm_map.json").read_text())
wr = ring["couette"]["wcsph"]
wr["wall_map_guard"] = True
wr["shift_wall_tangent_symmetric"] = False
wr["shift_wall_tangent_exact_normal"] = True
wr["wall_map_corner_exact_normal"] = True
wr["wall_map_ksum_lattice"] = True
wr["density_reset_two_sided"] = True
wr["density_reset_interval_steps"] = 20
write_json("ring_2mm_cure", ring)

with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    subprocess.run([sys.executable, root / "validation/runs/M1-097/make_cases.py", t], check=True)
    c4 = json.loads((t / "both_4mm.json").read_text())
    c2 = json.loads((t / "both_2mm.json").read_text())

    # Base 4 mm splash with all cures (Cure 1b + Cure 2 + Cure 2b + two_sided)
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

    # Stage 1: splash_4mm_cure_20 & splash_4mm_cure_50
    c4_20 = json.loads(json.dumps(c4))
    c4_20["scene"]["wcsph"]["density_reset_interval_steps"] = 20
    write_json("splash_4mm_cure_20", c4_20)

    c4_50 = json.loads(json.dumps(c4))
    c4_50["scene"]["wcsph"]["density_reset_interval_steps"] = 50
    write_json("splash_4mm_cure_50", c4_50)

    # Stage 1: still_4mm_fixed_lat_20 (housing-only still box + wall-fixed wall_map_ksum_lattice + two_sided@20)
    c4_still = json.loads(json.dumps(c4_20))
    c4_still["scene"]["wcsph"]["shift_wall_tangent_exact_normal"] = False
    c4_still["scene"]["wcsph"]["shift_wall_tangent_symmetric"] = True
    c4_still["scene"]["wcsph"]["wall_map_corner_exact_normal"] = False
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
    c4_still["scene"]["wcsph"]["end_time_s"] = 0.05
    write_json("still_4mm_fixed_lat_20", c4_still)

    # Base 2 mm splash with Cure 2 + Cure 2b
    w2 = c2["scene"]["wcsph"]
    assert w2["exact_wall_map"] is True and w2["wall_map_guard"] is True
    assert w2["density_follows_shift"] == "none"
    w2["shift_wall_tangent_symmetric"] = False
    w2["shift_wall_tangent_exact_normal"] = True
    w2["wall_map_corner_exact_normal"] = True
    w2["wall_map_inward_damping"] = False

    # Stage 1: replay_high_095s_corner (2 mm 1.0 s case with Cure 2 + Cure 2b for 0.950 s replay)
    c2_rep = json.loads(json.dumps(c2))
    c2_rep["scene"]["wcsph"]["end_time_s"] = 1.0
    write_json("replay_high_095s_corner", c2_rep)

    # Stage 2: splash_2mm_exact_corner_030s (0.30 s, Cure 2 + Cure 2b only, no density reset)
    c2_ex = json.loads(json.dumps(c2))
    c2_ex["scene"]["wcsph"]["end_time_s"] = 0.30
    write_json("splash_2mm_exact_corner_030s", c2_ex)

    # Stage 2: splash_2mm_cure_1s candidates (@20 and @50; winning interval selected after Stage 1 gate)
    for iv in (20, 50):
        c2_cure = json.loads(json.dumps(c2))
        w = c2_cure["scene"]["wcsph"]
        w["wall_map_ksum_lattice"] = True
        w["density_reset_two_sided"] = True
        w["density_reset_interval_steps"] = iv
        w["end_time_s"] = 1.0
        write_json(f"splash_2mm_cure_1s_iv{iv}", c2_cure)
