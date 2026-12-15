#!/usr/bin/env python3
"""Generate all M1-102 diagnostic cases (Track A 4 mm ablations + still_water + Track B 2 mm replay). LLM-built (R26/A32).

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


with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    subprocess.run([sys.executable, root / "validation/runs/M1-097/make_cases.py", t], check=True)
    c4 = json.loads((t / "both_4mm.json").read_text())
    c2 = json.loads((t / "both_2mm.json").read_text())

    # Base 2 mm splash_2mm_sym_1s (exact M1-101 Track A case, for Track B replays)
    w2 = c2["scene"]["wcsph"]
    assert w2["exact_wall_map"] is True and w2["wall_map_guard"] is True
    assert w2["density_follows_shift"] == "none"
    w2["shift_wall_tangent_symmetric"] = True
    w2["wall_map_inward_damping"] = False
    w2["end_time_s"] = 1.0
    write_json("splash_2mm_sym_1s", c2)

    # Base 4 mm splash_4mm_sym
    w4 = c4["scene"]["wcsph"]
    assert w4["exact_wall_map"] is True and w4["wall_map_guard"] is True
    assert w4["density_follows_shift"] == "none"
    w4["shift_wall_tangent_symmetric"] = True
    w4["wall_map_inward_damping"] = False
    w4["end_time_s"] = 0.15

    # Track A audit case: exact M1-101 split_4mm_two_sided (exact_wall_map + two_sided@20, c0=100 m/s)
    c4_ts20 = json.loads(json.dumps(c4))
    c4_ts20["scene"]["wcsph"]["density_reset_two_sided"] = True
    c4_ts20["scene"]["wcsph"]["density_reset_interval_steps"] = 20
    write_json("audit_4mm_map_two_sided_20", c4_ts20)

    # Track A ablation 1: one-sided reset @ 20 on exact_wall_map
    c4_os20 = json.loads(json.dumps(c4))
    c4_os20["scene"]["wcsph"]["density_reset_two_sided"] = False
    c4_os20["scene"]["wcsph"]["density_reset_interval_steps"] = 20
    write_json("reset_4mm_one_sided_20", c4_os20)

    # Track A ablation 2: two-sided reset @ 100 on exact_wall_map
    c4_ts100 = json.loads(json.dumps(c4))
    c4_ts100["scene"]["wcsph"]["density_reset_two_sided"] = True
    c4_ts100["scene"]["wcsph"]["density_reset_interval_steps"] = 100
    write_json("reset_4mm_two_sided_100", c4_ts100)

    # Track A ablation 3: wall_particles control with two-sided reset @ 20 at c0=100 m/s
    c4_wp = json.loads(json.dumps(c4))
    c4_wp["scene"]["wcsph"]["exact_wall_map"] = False
    c4_wp["scene"]["wcsph"]["wall_map_guard"] = False
    c4_wp["scene"]["wcsph"]["shift_wall_tangent_symmetric"] = False
    c4_wp["scene"]["wcsph"]["wall_map_inward_damping"] = False
    c4_wp["scene"]["wcsph"]["density_reset_two_sided"] = True
    c4_wp["scene"]["wcsph"]["density_reset_interval_steps"] = 20
    write_json("reset_4mm_wall_particles_two_sided_20", c4_wp)

    # Track A control 4: still_4mm_map_two_sided_20 (0.05 s) — housing-only sump at c0=100 m/s
    # (stationary small disk high above fill height so zero internal bodies touch the sump, separating H1 from H2)
    c4_still = json.loads(json.dumps(c4_ts20))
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
    write_json("still_4mm_map_two_sided_20", c4_still)
