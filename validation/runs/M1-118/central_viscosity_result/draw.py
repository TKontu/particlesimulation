#!/usr/bin/env python3
"""Torque and speed profile of the ring with the central viscosity form (M1-118). LLM-built, not expert-reviewed. draw.py RUN: the raw output of the check; writes
torque_and_profile.png. Run by hand for the notes; the command for slices_splash.png stands there."""
import json, pathlib, sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "M1-115/cell_order_first_result"))
import analyse as first

run, plt = pathlib.Path(sys.argv[1]), first.slices.plt
BLUE, GREY, INK = "#257de0", "#8b8a84", "#52514e"

# Torque error and speed profile of the ring. The locked form: the recorded first run (file_cases_first_run).
cases = json.loads((HERE.parent / "file_cases_first_run/summary.json").read_text())
locked = next(c for c in (cases["cases"].values() if isinstance(cases["cases"], dict) else cases["cases"]) if "torque_error_with_sign_pct" in json.dumps(c))
locked = locked["more"]["torque_error_with_sign_pct"]
ring = {n: json.loads((run / n / "record.json").read_text()) for n in ("couette_050", "couette_100")}
ring = {n: r.get("couette", r) for n, r in ring.items()}
fig, (a, b) = plt.subplots(1, 2, figsize=(10, 3.8), constrained_layout=True)
bars = [("locked form, 0.5 mm", locked, GREY), ("central form, 0.5 mm", 100 * ring["couette_050"]["acceptance"]["torque_relative_error"], BLUE), ("central form, 1.0 mm", 100 * ring["couette_100"]["acceptance"]["torque_relative_error"], BLUE)]
a.axhspan(-3, 3, color="#1f8a70", alpha=0.18, lw=0)
a.bar([q[0].replace(", ", "\n") for q in bars], [q[1] for q in bars], color=[q[2] for q in bars], width=0.55)
for i, q in enumerate(bars):
    a.text(i, q[1] + (1 if q[1] > 0 else -1), f"{q[1]:+.1f} %", ha="center", va="bottom" if q[1] > 0 else "top", color=INK)
a.axhline(0, color=INK, lw=0.8)
a.set(ylim=(-44, 8), ylabel="torque error [%]", title="Torque on the inner cylinder (band: limit 3 %)")
for n, mark in (("couette_050", "o"), ("couette_100", "s")):
    p = ring[n]["profile"]
    b.plot([1e3 * q["radius_m"] for q in p], [1e2 * q["error_over_omega_r1"] for q in p], mark + "-", color=BLUE if n == "couette_050" else GREY, label="0.5 mm" if n == "couette_050" else "1.0 mm")
b.axhspan(-3, 3, color="#1f8a70", alpha=0.18, lw=0)
b.axhline(0, color=INK, lw=0.8)
b.set(ylim=(-4, 4), xlabel="radius [mm]", ylabel="speed error [% of wall speed]", title="Speed between the cylinders, central form")
b.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 0.14))
fig.savefig(HERE / "torque_and_profile.png", dpi=130, metadata={"Software": None})
