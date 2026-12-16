#!/usr/bin/env python3
"""Generate all M1-109 Stage 1 & Stage 2 validation cases. LLM-built (R26/A39).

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


CANDIDATES = [
    ("rel005_50", 50, 0.05),
    ("rel005_100", 100, 0.05),
    ("rel010_50", 50, 0.10),
    ("rel002_100", 100, 0.02),
]

# Ring template for Stage 2 winning config check
ring_base = json.loads((root / "validation/runs/M1-080/cases/ring_2mm_map.json").read_text())
wr_base = ring_base["couette"]["wcsph"]
wr_base["wall_map_guard"] = True
wr_base["shift_wall_tangent_symmetric"] = False
wr_base["shift_wall_tangent_exact_normal"] = True
wr_base["wall_map_corner_exact_normal"] = True
wr_base["wall_map_ksum_lattice"] = True
wr_base["density_reset_two_sided"] = True

for tag, iv, beta in CANDIDATES:
    ring = json.loads(json.dumps(ring_base))
    ring["couette"]["wcsph"]["density_reset_interval_steps"] = iv
    ring["couette"]["wcsph"]["density_reset_relaxation"] = beta
    write_json(f"ring_2mm_{tag}", ring)

with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    subprocess.run([sys.executable, root / "validation/runs/M1-097/make_cases.py", t], check=True)
    c4 = json.loads((t / "both_4mm.json").read_text())
    c2 = json.loads((t / "both_2mm.json").read_text())

    # Base 4 mm splash with exact M1-108 cure stack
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

    # Stage 1: 4 mm splash sweep
    for tag, iv, beta in CANDIDATES:
        c = json.loads(json.dumps(c4))
        c["scene"]["wcsph"]["density_reset_interval_steps"] = iv
        c["scene"]["wcsph"]["density_reset_relaxation"] = beta
        write_json(f"splash_4mm_{tag}", c)

    # Base 2 mm splash with exact M1-108 cure stack
    w2 = c2["scene"]["wcsph"]
    assert w2["exact_wall_map"] is True and w2["wall_map_guard"] is True
    assert w2["density_follows_shift"] == "none"
    w2["shift_wall_tangent_symmetric"] = False
    w2["shift_wall_tangent_exact_normal"] = True
    w2["wall_map_corner_exact_normal"] = True
    w2["wall_map_ksum_lattice"] = True
    w2["wall_map_inward_damping"] = False
    w2["density_reset_two_sided"] = True
    w2["end_time_s"] = 1.0

    # Stage 2: 1.0 s 2 mm splash candidates (top 2 passing Stage 1 selected after Stage 1 gate)
    for tag, iv, beta in CANDIDATES:
        c = json.loads(json.dumps(c2))
        c["scene"]["wcsph"]["density_reset_interval_steps"] = iv
        c["scene"]["wcsph"]["density_reset_relaxation"] = beta
        write_json(f"splash_2mm_1s_{tag}", c)
