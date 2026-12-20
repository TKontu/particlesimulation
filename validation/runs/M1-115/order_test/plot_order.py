#!/usr/bin/env python3
"""The same oil at 3.0 s, coloured by its place in memory: as the run left it, and in cell order (LLM-built, not expert-reviewed).

usage: python3 plot_order.py SAVED_STATE CELL_ORDER_STATE OUT.png      (numpy, matplotlib, a C compiler; no GPU)
Pictures of the two start states of the order test. Caller: none, run by hand for the notes and the review page."""
import pathlib, sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[3] / "scripts")]
import reorder_state
import render_2d_slices as slices

plt = slices.plt


def main(saved, ordered, out):
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.2), constrained_layout=True)
    for ax, path, title in zip(axes, (saved, ordered), ("as the run left it: 3.54 steps/s", "in cell order: 10.14 steps/s")):
        s = reorder_state.State(pathlib.Path(path).read_bytes())
        case = s.header["case"]
        x, y, z = (1e3 * s.a[q].view("<f8") for q in "xyz")
        dp, (hx, hy, hz) = 1e3 * case["spacing_m"], (1e3 * v for v in case["housing"]["size_m"])
        cut = np.flatnonzero((s.a["removed"] == 0) & (np.abs(z - hz / 2) <= dp))
        dots = ax.scatter(x[cut], y[cut], c=cut / s.n, s=3.2, lw=0, cmap="viridis", vmin=0, vmax=1, zorder=3)
        slices.draw_geometry_xy(ax, case)
        ax.set(xlim=(-4, hx + 4), ylim=(-4, hy + 4), aspect="equal", xlabel="x [mm]", ylabel="y [mm]", title=title)
    fig.colorbar(dots, ax=axes, shrink=0.8, label="place in memory (0 first, 1 last)")
    fig.savefig(out, dpi=140, metadata={"Software": None})


if __name__ == "__main__":
    main(*sys.argv[1:])
