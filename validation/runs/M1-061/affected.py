#!/usr/bin/env python3
"""Committed tank cases and records whose sound speed is below 10 x the corrected speed scale. No device. LLM-built (M1-061). Usage: affected.py -> affected.json
Same rule as TankDrainCase::speed_scale: the larger of free fall from the tank top and v^2 = v_e^2 + 2 g h from the highest emitting point."""
import json, math, subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def cases(x):
    if isinstance(x, dict):
        if "tank_size_m" in x and "emitters" in x:
            yield x
        for v in x.values():
            yield from cases(v)
    elif isinstance(x, list):
        for v in x:
            yield from cases(v)


def scales(c):
    """(old rule, corrected rule)"""
    up, g, dp = 1 if c.get("slot") else 2, c["wcsph"]["gravity_m_s2"] if "gravity_m_s2" in c["wcsph"] else 9.81, c["spacing_m"]
    low = c["outlets"][0]["centre_m"][1] if c.get("slot") else min(c["head_reference_z_m"], 0.0)
    old = new = 2 * g * (c["tank_size_m"][up] - low)
    for e in c["emitters"]:
        n, u, (a, b) = e["normal"], e["axis_u"], e["half_extents_m"]
        v = [n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0]]
        ve2 = (e["flow_m3_s"] / (4 * a * b)) ** 2
        top = e["centre_m"][up] + abs(u[up]) * (a - dp / 2) + abs(v[up]) * (b - dp / 2)
        old, new = max(old, ve2), max(new, ve2 + 2 * g * (top - low))
    return math.sqrt(old), math.sqrt(new)


out = {"rule": "sound speed >= 10 x speed scale", "seen": 0, "below": []}
for f in sorted(subprocess.run(["git", "ls-files", "cases/*.json", "validation/*.json"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()):
    if f.startswith("validation/runs/M1-061/"):
        continue
    for c in cases(json.loads((ROOT / f).read_text())):
        old, new = scales(c)
        out["seen"] += 1
        c0 = c["sound_speed_m_s"]
        if c0 < 10 * new:
            out["below"].append({"file": f, "sound_speed_m_s": c0, "old_scale_m_s": round(old, 4), "corrected_scale_m_s": round(new, 4), "needs_m_s": round(10 * new, 2)})
(HERE / "affected.json").write_text(json.dumps(out, indent=1) + "\n")
print(out["seen"], "seen,", len(out["below"]), "below:", *(x["file"] for x in out["below"]), sep="\n")
