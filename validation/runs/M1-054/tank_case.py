#!/usr/bin/env python3
"""Write one tank case of scheme_change with the given options. LLM-built (M1-054). Usage: tank_case.py q55|flood [OPTION=VALUE ...] [case:PATH=VALUE ...]
case:PATH changes another field of the tank block and is for exploration only, for example case:emitters.0.ramp_s=0"""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "metrics/scheme_change"))
from run_set import OPTIONS, make_cases, option

opts = [x for x in sys.argv[2:] if not x.startswith("case:")]
case = make_cases({**OPTIONS, **dict(option(x) for x in opts)}, "dp5_c80", 1, None, False)[f"tank_{sys.argv[1]}"]
for x in sys.argv[2:]:
    if x.startswith("case:"):
        path, _, v = x[5:].partition("=")
        b, *keys = case["tank_drain"], *path.split(".")
        for k in keys[:-1]:
            b = b[int(k) if isinstance(b, list) else k]
        assert keys[-1] in b or isinstance(b, list), path
        b[keys[-1]] = json.loads(v)
print(json.dumps(case, indent=1))
