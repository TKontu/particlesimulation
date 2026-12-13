#!/usr/bin/env python3
"""Cases of M1-063 (RULES.md): the 4 mm splash case of M1-056, and the same with a cfl that gives 0.1 s and 0.15 s one step size. LLM-built.

usage: python3 -I make_cases.py REPO_ROOT OUT_DIR"""
import json, pathlib, subprocess, sys, tempfile

root, out = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as t:
    subprocess.run([sys.executable, "-I", str(root / "validation/runs/M1-056/make_cases.py"), str(root), t], check=True)
    case = json.loads((pathlib.Path(t) / "splash/new_4mm.json").read_text())
(out / "off.json").write_text(json.dumps(case, indent=1))
case["scene"]["wcsph"]["cfl"] = 0.24984782
(out / "live.json").write_text(json.dumps(case, indent=1))
case["scene"]["bodies"][0]["omega_rad_s"] *= 1.01
(out / "other.json").write_text(json.dumps(case, indent=1))
