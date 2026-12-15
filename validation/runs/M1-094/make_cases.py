#!/usr/bin/env python3
"""M1-094 cases (LLM-built): the jet and ring cases of M1-080 (map) and M1-087 (map and guard) with wcsph.shift_tangent_at_walls and nothing else. Usage: make_cases.py"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "cases").mkdir(exist_ok=True)
for new, old in (
    ("jet_map_tangent", "M1-080/cases/jet_on_map"),
    ("jet_guard_tangent", "M1-087/cases/jet_on_guard"),
    ("ring_2mm_tangent", "M1-080/cases/ring_2mm_map"),
):
    c = json.loads((HERE.parent / f"{old}.json").read_text())
    next(iter(c.values()))["wcsph"]["shift_tangent_at_walls"] = True
    (HERE / f"cases/{new}.json").write_text(json.dumps(c, indent=1) + "\n")
