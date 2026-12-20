#!/usr/bin/env python3
"""Figures of the check of the reach test (M1-115 step 1, PR #288 at 02488bc). LLM-built, not expert-reviewed.

usage: python3 analyse.py RUN OUT      (uses ../cell_order_first_result/analyse.py; numpy, matplotlib; no GPU)
RUN: the raw output of the check (NOTES.md). Writes OUT/summary.json and OUT/slices_oil.png. Caller: none, run by hand for the notes."""
import hashlib, json, pathlib, sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "cell_order_first_result"), str(HERE.parent / "speed_target")]
import analyse as first
import speed_target

CASES = {"fresh_2mm": "fresh oil", "mixed_2mm": "oil mixed for 3 s"}


def state(run, case, leg):
    path, = (run / f"speed/{case}/{leg}/states").glob("*.bin")
    return first.reorder_state.State(path.read_bytes())


def same_liquid(run, case):
    """Every particle array of the last state, old against new, byte for byte. The header differs: it names the option."""
    a, b = (state(run, case, leg).a for leg in ("A2", "B2"))
    names = list(a) if isinstance(a, dict) else a.dtype.names
    return all(np.asarray(a[q]).tobytes() == np.asarray(b[q]).tobytes() for q in names)


def picture(run, result, out):
    plt = first.slices.plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.1), constrained_layout=True)
    for ax, (case, oil) in zip(axes, CASES.items()):
        s = state(run, case, "B2")
        c = s.header["case"]
        x, y, z = (1e3 * s.a[q].view("<f8") for q in "xyz")
        speed = np.sqrt(sum(s.a[q].view("<f8") ** 2 for q in ["vx","vy","vz"]))
        dp, (hx, hy, hz) = 1e3 * c["spacing_m"], (1e3 * v for v in c["housing"]["size_m"])
        cut = np.flatnonzero((s.a["removed"] == 0) & (np.abs(z - hz / 2) <= dp))
        dots = ax.scatter(x[cut], y[cut], c=speed[cut], s=3.2, lw=0, cmap="viridis", vmin=0, vmax=float(np.percentile(speed[cut], 98)), zorder=3)
        first.slices.draw_geometry_xy(ax, c)
        v = result["speed"][case]["psps"]
        ax.set(xlim=(-4, hx + 4), ylim=(-4, hy + 4), aspect="equal", xlabel="x [mm]", ylabel="y [mm]", title=f"{oil}: {v['A'] / 1e6:.2f} to {v['B'] / 1e6:.2f} million/s")
        fig.colorbar(dots, ax=ax, shrink=0.8, label="speed [m/s]", extend="max")
    fig.savefig(out, dpi=130, metadata={"Software": None})


def main(run, out):
    run, out = pathlib.Path(run), pathlib.Path(out)
    result = json.loads((run / "result.json").read_text())
    sha = {str(p.relative_to(run)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted([run / "result.json", *run.glob("speed/*/??/record.json"), *run.glob("off/*/record.json")])}
    hours = {k: round(speed_target.hours_per_s(v), 2) for k, v in result["speed"]["mixed_2mm"]["psps"].items()}
    d = {"note": "LLM-built, not expert-reviewed", "run": "M1-115 reach test, lane m1-115-reach-test-2 (R26/A63), leases ec3529559a (timed) and d9f3ded11d (GPU tests)", "date": "2026-12-20",
         "program_old_A": "93846dc992c442cb6da853488b8625af36a0876b", "program_new_B": "02488bc5e1024a6bcbd000bbcbd35d81c9a858ae", "card": "NVIDIA RTX A2000 12GB, GPU 4 for the timed runs",
         "gpu_hours_per_simulated_second_of_mixed_oil": {"basis": "calculated from the measured rate of this short run by speed_target.py (decision 0033); the look and the sort of a long run are not in it", "old": hours["A"], "new": hours["B"], "target": 1.15},
         "last_state_same_bytes": {c: same_liquid(run, c) for c in CASES},
         "check": result, "stages": {c: first.stages(run, c) for c in ("fresh_2mm", "splash_4mm", "mixed_2mm")}, "sha256_raw": sha}
    (out / "summary.json").write_text(json.dumps(d, indent=1) + "\n")
    picture(run, result, out / "slices_oil.png")
    print(json.dumps(d["gpu_hours_per_simulated_second_of_mixed_oil"]), d["last_state_same_bytes"])
    for c, s in d["stages"].items():
        print(c, s["gpu_stage_sum_s"], {n: (v["seconds"], v["new_over_old"]) for n, v in list(s["stages"].items())[:9]})


if __name__ == "__main__":
    main(*sys.argv[1:])
