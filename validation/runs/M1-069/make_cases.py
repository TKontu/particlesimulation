#!/usr/bin/env python3
"""Cases of M1-069 (RULES.md): stored cases with `wall_no_penetration` on and nothing else, beside the unchanged ones. LLM-built.
usage: make_cases.py M1_065_CASES OUT_DIR"""
import json, pathlib, sys

src, out = map(pathlib.Path, sys.argv[1:3])
root = pathlib.Path(__file__).resolve().parents[3]
out.mkdir(parents=True, exist_ok=True)
for name, f in (("splash", src / "both_off_4mm.json"), ("jet", root / "validation/runs/M1-055/cases/jet_1.0.json"), ("still", root / "cases/hydrostatic/tank_h40.json")):
    c = json.loads(f.read_text())
    w = (c.get("scene") or c.get("dam_break") or c)["wcsph"]
    assert "wall_no_penetration" not in w
    (out / f"{name}_off.json").write_text(json.dumps(c, indent=1) + "\n")
    w["wall_no_penetration"] = True
    (out / f"{name}_on.json").write_text(json.dumps(c, indent=1) + "\n")
