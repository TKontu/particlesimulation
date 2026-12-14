#!/usr/bin/env python3
"""M1-087 cases (LLM-built): the committed map cases of M1-080, unchanged (`_map`), and with wcsph.wall_map_guard and nothing else (`_guard`). Usage: make_cases.py"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
(HERE / "cases").mkdir(exist_ok=True)
for name in ("tank", "ring_4mm", "ring_2mm", "jet_on"):
    c = json.loads((HERE.parent / f"M1-080/cases/{name}_map.json").read_text())
    (c if "wcsph" in c else next(iter(c.values())))["wcsph"]["wall_map_guard"] = True
    (HERE / "cases" / f"{name}_guard.json").write_text(json.dumps(c, indent=1) + "\n")
