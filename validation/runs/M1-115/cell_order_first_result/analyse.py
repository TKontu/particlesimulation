#!/usr/bin/env python3
"""Figures of the first whole check of the cell order (M1-115, PR #287 at 4317e9a). LLM-built, not expert-reviewed.

usage: python3 analyse.py RUN OUT      (numpy, matplotlib, a C compiler; no GPU)
RUN: the raw output of the check (NOTES.md). Writes OUT/summary.json and OUT/slices_place_in_memory.png. Caller: none, run by hand for the notes."""
import hashlib, json, pathlib, sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "order_test"), str(HERE.parents[3] / "scripts")]
import render_2d_slices as slices
import reorder_state

LEGS = ("A1", "A2", "B1", "B2")


def stages(run, case):
    p = {k: json.loads((run / f"speed/{case}/{k}/record.json").read_text())["scene"]["performance"] for k in LEGS}
    s = {k: {n: v["total_s_estimate"] for n, v in q["stages"].items() if "total_s_estimate" in v} for k, q in p.items()}
    rows = {n: {"seconds": {k: round(s[k].get(n, 0.0), 4) for k in LEGS},
                "new_over_old": [round(s[b][n] / s[a][n], 3) for a, b in (("A1", "B1"), ("A2", "B2"))] if n in s["A1"] else None} for n in s["B1"]}
    return {"gpu_stage_sum_s": {k: round(q["gpu_stage_sum_s_estimate"], 2) for k, q in p.items()}, "stages": dict(sorted(rows.items(), key=lambda r: -r[1]["seconds"]["B1"]))}


def picture(run, result, out):
    plt = slices.plt
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.4), constrained_layout=True)
    for row, (case, oil) in zip(axes, (("fresh_2mm", "fresh oil"), ("mixed_2mm", "oil mixed for 3 s"))):
        for ax, leg, how in zip(row, ("A2", "B2"), ("not sorted", "sorted")):
            path, = (run / f"speed/{case}/{leg}/states").glob("*.bin")
            s = reorder_state.State(path.read_bytes())
            c = s.header["case"]
            x, y, z = (1e3 * s.a[q].view("<f8") for q in "xyz")
            dp, (hx, hy, hz) = 1e3 * c["spacing_m"], (1e3 * v for v in c["housing"]["size_m"])
            cut = np.flatnonzero((s.a["removed"] == 0) & (np.abs(z - hz / 2) <= dp))
            dots = ax.scatter(x[cut], y[cut], c=cut / s.n, s=3.2, lw=0, cmap="viridis", vmin=0, vmax=1, zorder=3)
            slices.draw_geometry_xy(ax, c)
            speed = result["speed"][case]["psps"][leg[0]] / 1e6
            ax.set(xlim=(-4, hx + 4), ylim=(-4, hy + 4), aspect="equal", xlabel="x [mm]", ylabel="y [mm]", title=f"{oil}, {how}: {speed:.2f} million/s")
    fig.colorbar(dots, ax=axes, shrink=0.6, label="place in memory (0 first, 1 last)")
    fig.savefig(out, dpi=130, metadata={"Software": None})


def main(run, out):
    run, out = pathlib.Path(run), pathlib.Path(out)
    result = json.loads((run / "result.json").read_text())
    sha = {str(p.relative_to(run)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted([*run.glob("speed/*/??/record.json"), *run.glob("off/*/record.json"), *run.glob("long/*/record.json")])}
    d = {"note": "LLM-built, not expert-reviewed", "run": "M1-115 cell order, lane m1-115-cell-order-2 (R26/A61), lease 00be6daf45", "date": "2026-12-20",
         "program_old_A": "95b726eec5e95a50a57ddbf64487affd2e6b4c84", "program_new_B": "4317e9a025f19349b860bba50fdb1b3a1ba573aa", "card": "NVIDIA RTX A2000 12GB, GPU 4, alone",
         "check": result, "stages": {c: stages(run, c) for c in ("fresh_2mm", "splash_4mm", "mixed_2mm")}, "sha256_raw_records": sha}
    (out / "summary.json").write_text(json.dumps(d, indent=1) + "\n")
    picture(run, result, out / "slices_place_in_memory.png")


if __name__ == "__main__":
    main(*sys.argv[1:])
