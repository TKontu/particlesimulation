#!/usr/bin/env python3
"""Where the threshold of cell_order.rs (IN_ORDER_FROM) comes from: its measure on saved states and frames, beside the speed known at those times.

LLM-built (R26/A68), not expert-reviewed. No card. Reads the data folders and writes order_threshold.json beside this file; CALIBRATION.md explains it.
usage: python3 order_threshold.py [--runs /work/particlesimulation/.agent-runs/R26]

Measure: of the slots that follow each other in memory and both hold a particle, the share whose particles lie in the same grid cell or in two that touch."""
import argparse, concurrent.futures, hashlib, json, pathlib, re, sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "order_test"))
import reorder_state as r

CHECK = "M1-115-cell-order/run2"                                                             # the check of 4317e9a, rejected for speed alone
STATES = {                                                                                   # name: file below the runs folder
    "fresh_2mm, 999 steps from the lattice": f"{CHECK}/speed/fresh_2mm/A1/states/record.state_0000000999.bin",
    "splash_4mm, 10999 steps": f"{CHECK}/speed/splash_4mm/A1/states/record.state_0000010999.bin",
    "base_3mm, 3.0 s": "M1-035-out/base_3mm.state_0000293339.bin",
    "base_3mm, 5.0 s": "M1-035-out/ext5/base_3mm.state_0000488899.bin",
    "base_2mm, 2.95 s": "M1-035-out/base_2mm.state_0000432706.bin",
    "base_2mm, 3.0 s (start of mixed_2mm)": "M1-035-out/base_2mm.state_0000439999.bin",
    "base_2mm, 4.3 s": "M1-035-out/ext5/base_2mm.state_0000630724.bin",
    "mixed_2mm, sorted by the solver 399 steps before": f"{CHECK}/speed/mixed_2mm/B1/states/record.state_0000440398.bin",
    "splash_4mm, sorted by the solver 999 steps before": f"{CHECK}/speed/splash_4mm/B1/states/record.state_0000010999.bin",
}
FRAMES = {"base_2mm": ("M1-035-out", 2e-3, 344068), "base_3mm": ("M1-035-out", 3e-3, 98731), "base_1.5mm": ("M1-035-1.5mm-out", 1.5e-3, 807514)}


def threshold():
    """[numerator, denominator] in cell_order.rs."""
    text = (HERE.parents[3] / "crates/particlesimulation/src/cell_order.rs").read_text()
    return [int(v) for v in re.search(r"IN_ORDER_FROM: \[u64; 2\] = \[(\d+), (\d+)\]", text).groups()]


def count(key, live, dims):
    """[pairs, near], as ps_order_seen counts them (kernels/cell_order.cu)."""
    nx, ny, _ = dims
    both = live[1:] & live[:-1]
    c = np.array([key % nx, key // nx % ny, key // nx // ny])
    return [int(both.sum()), int(((np.abs(np.diff(c, axis=1)) <= 1).all(axis=0) & both).sum())]


def seen(s):
    return count(r.keys(s), s.a["removed"] == 0, s.grid["dims"])


def share(q):
    return round(q[1] / q[0], 4)


def of_state(job):
    """As saved, and after reorder_state.py put it in cell order."""
    b = job.read_bytes()
    s = r.State(b)
    saved = seen(s)
    r.apply(s, r.order(s))
    return saved, seen(s), hashlib.sha256(b).hexdigest()


def of_frame(job):
    """A frame lists the particles in the order of their slots and leaves the empty slots out, so it has a few pairs more than the solver counts."""
    path, dp = job
    x = np.loadtxt(path, delimiter=",", skiprows=2, usecols=(1, 2, 3)).T
    c = np.maximum(np.floor((x + 3 * dp) / (2 * 1.5 * dp * (1 + 1e-6))).astype(np.int64), 0)  # three wall layers, h = 1.5 spacings: the scheme of every case here
    dims = c.max(axis=1) + 1
    return count(c[0] + dims[0] * (c[1] + dims[1] * c[2]), np.ones(x.shape[1], bool), dims)


def crossing(shares, ratio):
    """Straight line of ratio against share, and the share at which it reaches 1."""
    k, c = np.polyfit(shares, ratio, 1)
    return round(float((1 - c) / k), 3)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", type=pathlib.Path, default=pathlib.Path("/work/particlesimulation/.agent-runs/R26"))
    root = ap.parse_args(argv).runs
    moved_below = threshold()
    speed = json.loads((root / CHECK / "result.json").read_text())["speed"]
    past = json.loads((HERE.parents[1] / "M1-035/step34_summary.json").read_text())
    with concurrent.futures.ProcessPoolExecutor(3) as pool:
        rows = [dict(state=n, file=f, sha256=sha, near_share=share(a), near_share_in_cell_order=share(b), pairs=a[0])
                for (n, f), (a, b, sha) in zip(STATES.items(), pool.map(of_state, [root / f for f in STATES.values()]))]

        # Runs in their first order: speed of every stretch between two frames, at the mean of the measure at its ends.
        runs = {}
        for run, (folder, dp, n) in FRAMES.items():
            at = {round(q["time_s"], 4): root / q["file"] for q in past["memory_order"][run]}
            m = dict(zip(at, map(share, pool.map(of_frame, [(p, dp) for p in at.values()]))))
            runs[run] = {"near_share_at_s": m, "stretches": [dict(from_s=q["from_s"], to_s=q["to_s"], near_share=round((m[a] + m[b]) / 2, 4), million_particle_steps_per_s=round(q["steps_per_s"] * n / 1e6, 3))
                         for q in past["time_per_step"] if q["run"] == run and (a := min(m, key=lambda t: abs(t - q["from_s"]))) < (b := min(m, key=lambda t: abs(t - q["to_s"])))]}

        # The splash, quarter by quarter: the times at which its frames were written, unsorted (A) against sorted every 1000 steps (B), two runs each.
        legs = {q: sorted((root / CHECK / "speed/splash_4mm" / q / "frames").glob("frame_*.csv")) for q in ("A1", "A2", "B1", "B2")}
        m = [share(q) for q in pool.map(of_frame, [(p, 4e-3) for p in legs["A1"]])]
    took = {q: np.diff([p.stat().st_mtime for p in v]) for q, v in legs.items()}
    ratio = (took["B1"] + took["B2"]) / (took["A1"] + took["A2"])
    quarters = [dict(near_share=round((a + b) / 2, 4), unsorted_over_sorted_speed=round(float(v), 3)) for a, b, v in zip(m, m[1:], ratio)]

    sorted_2mm = speed["fresh_2mm"]["psps"]["B"] / 1e6
    early = [q for q in runs["base_2mm"]["stretches"] if q["to_s"] <= 0.31]
    out = dict(note="LLM-built (R26/A68), not expert-reviewed; CALIBRATION.md explains it", moved_below=moved_below[0] / moved_below[1], states=rows, runs_never_sorted=runs,
               splash_4mm=dict(near_share_of_frames=m, quarters=quarters),
               sorting_begins_to_pay=dict(
                   base_2mm=crossing([q["near_share"] for q in early], [q["million_particle_steps_per_s"] / sorted_2mm for q in early]),
                   splash_4mm=crossing([q["near_share"] for q in quarters], [q["unsorted_over_sorted_speed"] for q in quarters]),
                   basis=f"straight lines; base_2mm: its first 0.3 s against fresh_2mm sorted, {sorted_2mm:.3f} million; splash_4mm: its quarters, a little beyond the last of them"))
    (HERE / "order_threshold.json").write_text(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
