#!/usr/bin/env python3
"""Cases of M1-062 (RULES.md): the M1-056 splash cases with one or both no-suction settings off. LLM-built.

usage: python3 make_cases.py REPO_ROOT OUT_DIR"""
import json, pathlib, subprocess, sys, tempfile

root, out = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
OFF = {"base": (), "wall_off": ("wall_pressure_non_negative",), "tensile_off": ("tensile_pressure_floor_pa",), "both_off": ("wall_pressure_non_negative", "tensile_pressure_floor_pa")}
with tempfile.TemporaryDirectory() as t:
    subprocess.run([sys.executable, "-I", str(root / "validation/runs/M1-056/make_cases.py"), str(root), t], check=True)
    for s in ("4mm", "2mm"):
        for name, keys in OFF.items():
            c = json.loads((pathlib.Path(t) / f"splash/new_{s}.json").read_text())
            for k in keys:
                del c["scene"]["wcsph"][k]
            (out / f"{name}_{s}.json").write_text(json.dumps(c, indent=1))
