#!/usr/bin/env python3
"""Figures and summary for the RTX A2000 card check of particle shift in single precision (M1-115 milestone 2, PR #319 at 196be30).

LLM-built, not expert-reviewed.
usage: python3 analyse.py RUN OUT      (uses ../cell_order_first_result/analyse.py; numpy, matplotlib; no GPU)
RUN: raw output folder of run_shift_check.sh. Writes OUT/summary.json, OUT/slices_mixed_2mm.png, OUT/slices_splash_4mm.png.
Caller: run by hand for NOTES.md and review/index.html.
"""
import hashlib
import json
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "cell_order_first_result"), str(HERE.parent / "speed_target")]
import analyse as first
import speed_target


def state(run: pathlib.Path, case: str, leg: str):
    path, = (run / f"speed/{case}/{leg}/states").glob("*.bin")
    return first.reorder_state.State(path.read_bytes())


def render_pair(run: pathlib.Path, case: str, title_prefix: str, result: dict, out: pathlib.Path):
    plt = first.slices.plt
    fig, axes = plt.subplots(1, 2, figsize=(11.2, 4.1), constrained_layout=True)
    sa, sb = state(run, case, "A1"), state(run, case, "B1")
    vmax = max(
        float(
            np.percentile(
                np.sqrt(sum(s.a[q].view("<f8") ** 2 for q in ("vx", "vy", "vz")))[s.a["removed"] == 0],
                98,
            )
        )
        for s in (sa, sb)
    )
    psps = result["speed"][case]["psps"]
    panels = [
        (axes[0], sa, f"{title_prefix} — A: f64 shift ({psps['A'] / 1e6:.2f} M/s)"),
        (axes[1], sb, f"{title_prefix} — B: f32 shift ({psps['B'] / 1e6:.2f} M/s, {result['speed'][case]['pairs'][0]:.2f}x)"),
    ]
    for ax, s, title in panels:
        c = s.header["case"]
        x, y, z = (1e3 * s.a[q].view("<f8") for q in "xyz")
        speed = np.sqrt(sum(s.a[q].view("<f8") ** 2 for q in ("vx", "vy", "vz")))
        dp = 1e3 * c["spacing_m"]
        hx, hy, hz = (1e3 * v for v in c["housing"]["size_m"])
        cut = np.flatnonzero((s.a["removed"] == 0) & (np.abs(z - hz / 2) <= dp))
        dots = ax.scatter(x[cut], y[cut], c=speed[cut], s=3.2, lw=0, cmap="viridis", vmin=0, vmax=vmax, zorder=3)
        first.slices.draw_geometry_xy(ax, c)
        ax.set(xlim=(-4, hx + 4), ylim=(-4, hy + 4), aspect="equal", xlabel="x [mm]", ylabel="y [mm]")
        ax.set_title(title, fontsize=9.5)
        fig.colorbar(dots, ax=ax, shrink=0.8, label="speed [m/s]", extend="max")
    fig.savefig(out, dpi=130, metadata={"Software": None})
    plt.close(fig)


def main(run_dir: str, out_dir: str):
    run, out = pathlib.Path(run_dir), pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    result = json.loads((run / "result.json").read_text())
    raw_files = sorted(
        [
            run / "result.json",
            run / "table.md",
            run / "card.log",
            run / "tests.log",
            run / "gpu_tests.log",
            *run.glob("speed/*/??/record.json"),
            *run.glob("limits/*/*/record.json"),
        ]
    )
    sha = {str(p.relative_to(run)): hashlib.sha256(p.read_bytes()).hexdigest() for p in raw_files if p.exists()}
    hours = {k: round(speed_target.hours_per_s(v), 2) for k, v in result["speed"]["mixed_2mm"]["psps"].items()}
    summary = {
        "note": "LLM-built, not expert-reviewed",
        "run": "M1-115 shift_single_precision card check, lane m1-115-shift-f32 (R26/A78, PR #319), leases 10bc96987b (GPU tests) and 5e2d7940cb (timed + limits)",
        "date": "2026-12-21",
        "program_revision": result["revision"],
        "card": "NVIDIA RTX A2000 12GB, GPU 2, alone for timed + limits",
        "gpu_hours_per_simulated_second_of_mixed_oil": {
            "basis": "calculated from measured mixed_2mm 400-step rate by speed_target.py (decision 0033); both sides use wall_map_reach_test and --reorder-every 1000",
            "A_double_shift": hours["A"],
            "B_f32_shift": hours["B"],
            "milestone_2": 2.3,
            "target": 1.15,
            "default_baseline": 11.65,
            "speedup_over_default": round(11.65 / hours["B"], 2),
        },
        "check": result,
        "stages": {c: first.stages(run, c) for c in ("mixed_2mm", "fresh_2mm", "splash_4mm")},
        "sha256_raw": sha,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    render_pair(run, "mixed_2mm", "mixed_2mm (3.0 s + 400 steps)", result, out / "slices_mixed_2mm.png")
    render_pair(run, "splash_4mm", "splash_4mm (0.15 s)", result, out / "slices_splash_4mm.png")
    print(json.dumps(summary["gpu_hours_per_simulated_second_of_mixed_oil"], indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
