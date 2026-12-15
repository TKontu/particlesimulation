#!/usr/bin/env python3
"""Generate all M1-100 validation cases (Stages 1, 2, and 3). LLM-built.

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


# 1. Stage 1 — Still water (0.50 s, M1-087 standard settings without riemann_dissipation_limiter sloshing,
#    exact_wall_map + particle_shifting=2.0 + shift_wall_tangent_symmetric=true, wall_map_inward_damping=false)
still = json.loads((root / "validation/runs/M1-080/cases/tank_map.json").read_text())
still["wcsph"]["end_time_s"] = 0.50
still["wcsph"]["damping_end_s"] = 0.30
still["wcsph"]["riemann_dissipation_limiter"] = False
still["wcsph"]["particle_shifting"] = 2.0
still["wcsph"]["exact_wall_map"] = True
still["wcsph"]["shift_wall_tangent_symmetric"] = True
still["wcsph"]["wall_map_inward_damping"] = False
write_json("still_sym", still)

# 2. Stage 1 — 2 mm rotating ring (M1-080 ring_2mm_map + shift_wall_tangent_symmetric=true)
ring = json.loads((root / "validation/runs/M1-080/cases/ring_2mm_map.json").read_text())
ring["couette"]["wcsph"]["shift_wall_tangent_symmetric"] = True
ring["couette"]["wcsph"]["wall_map_inward_damping"] = False
write_json("ring_2mm_sym", ring)

# 3. Stage 2 — Flat-plate jets (0.96 s, without guard and with guard + shift_wall_tangent_symmetric=true)
for name, src in (
    ("jet_map_sym", "validation/runs/M1-080/cases/jet_on_map.json"),
    ("jet_guard_sym", "validation/runs/M1-087/cases/jet_on_guard.json"),
):
    c = json.loads((root / src).read_text())
    w = next(iter(c.values()))["wcsph"]
    w["shift_wall_tangent_symmetric"] = True
    w["wall_map_inward_damping"] = False
    write_json(name, c)

# 4. Stage 3 — Bounded 2 mm splash (0.30 s), derived verbatim from M1-097 both_2mm
with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    subprocess.run([sys.executable, root / "validation/runs/M1-097/make_cases.py", t], check=True)
    c_sym = json.loads((t / "both_2mm.json").read_text())

    w_sym = c_sym["scene"]["wcsph"]
    assert w_sym["exact_wall_map"] is True and w_sym["wall_map_guard"] is True
    assert w_sym["density_follows_shift"] == "none"
    w_sym["shift_wall_tangent_symmetric"] = True
    w_sym["wall_map_inward_damping"] = False
    write_json("splash_2mm_sym", c_sym)

    c_comb = json.loads(json.dumps(c_sym))
    w_comb = c_comb["scene"]["wcsph"]
    w_comb["density_follows_shift"] = "first_term"
    w_comb["density_reset_two_sided"] = True
    w_comb["density_reset_interval_steps"] = 20
    write_json("splash_2mm_combined", c_comb)
