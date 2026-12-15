#!/usr/bin/env python3
"""Cases for M1-098: 4 mm splash ablations (0.15 s) derived from M1-097 both_4mm + M1-097 2 mm replay case. LLM-built.

Usage: python3 make_cases.py OUT_DIR"""
import copy, json, pathlib, subprocess, sys, tempfile

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    subprocess.run([sys.executable, root / "validation/runs/M1-097/make_cases.py", t], check=True)
    base4 = json.loads((t / "both_4mm.json").read_text())
    base2 = json.loads((t / "both_2mm.json").read_text())

# Verify M1-097 baseline settings before deriving ablations.
w4 = base4["scene"]["wcsph"]
assert w4["exact_wall_map"] is True
assert w4["wall_map_guard"] is True
assert w4["particle_shifting"] == 2.0
assert w4["shift_tangent_at_walls"] is False
assert w4["no_shift_at_walls"] is False
assert w4.get("wall_pressure_non_negative", False) is False
assert w4["riemann_dissipation_limiter"] is True

(out / "both_2mm.json").write_text(json.dumps(base2, indent=1) + "\n")

ABLATIONS = {
    "A1_tangent_shift": {"shift_tangent_at_walls": True},
    "A2_no_wall_suction": {"wall_pressure_non_negative": True},
    "A3_tangent_plus_no_suction": {"shift_tangent_at_walls": True, "wall_pressure_non_negative": True},
    "A4_no_shifting": {"particle_shifting": 0.0, "shift_tangent_at_walls": False, "no_shift_at_walls": False},
    "A5_unlimited_riemann": {"riemann_dissipation_limiter": False, "wall_dissipation_normal_only": False},
}

for name, overrides in ABLATIONS.items():
    c = copy.deepcopy(base4)
    c["scene"]["wcsph"].update(overrides)
    (out / f"{name}.json").write_text(json.dumps(c, indent=1) + "\n")

# Short 0.16 s jet case (same as M1-087 jet_on_guard, truncated to 0.16 s for per-step crossing diagnostic in 0.11-0.16 s).
jet = json.loads((root / "validation/runs/M1-087/cases/jet_on_guard.json").read_text())
jet["dam_break"]["wcsph"]["end_time_s"] = 0.16
(out / "jet_diag_160ms.json").write_text(json.dumps(jet, indent=1) + "\n")
