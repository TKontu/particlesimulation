#!/usr/bin/env python3
"""Cases of M1-097: M1-081/M1-073 splash cases (4 mm to 0.15 s, 2 mm to 0.30 s) with exact_wall_map + wall_map_guard + default mirror wall velocity. LLM-built.

Usage: python3 make_cases.py OUT_DIR"""
import json, pathlib, subprocess, sys, tempfile

here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]
out = pathlib.Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp)
    c56, c62, c65, c73 = (t / k for k in ("c56", "c62", "c65", "c73"))
    subprocess.run([sys.executable, root / "validation/runs/M1-056/make_cases.py", root, c56], check=True)
    subprocess.run([sys.executable, root / "validation/runs/M1-062/make_cases.py", root, c62], check=True)
    subprocess.run([sys.executable, root / "validation/runs/M1-065/make_cases.py", c62, c65], check=True)
    subprocess.run([sys.executable, root / "validation/runs/M1-073/make_cases.py", c65, c56, c73], check=True)

    for size in ("4mm", "2mm"):
        c = json.loads((c73 / f"both_{size}.json").read_text())
        w = c["scene"]["wcsph"]
        # Verify M1-081 / M1-073 baseline settings before switching wall model.
        assert w["tensile_pressure_floor_pa"] == -100000.0
        assert w["wall_dissipation_normal_only"] is True
        assert w["density_rate_from_new_velocity"] is True
        assert w["particle_shifting"] == 2.0
        assert w["wall_velocity"] == "extrapolated"
        # Switch to exact_wall_map + wall_map_guard with default mirror wall velocity (full shifting).
        w.pop("wall_velocity")
        w["exact_wall_map"] = True
        w["wall_map_guard"] = True
        w["no_shift_at_walls"] = False
        w["shift_tangent_at_walls"] = False
        w["density_follows_shift"] = "none"
        (out / f"both_{size}.json").write_text(json.dumps(c, indent=1) + "\n")
