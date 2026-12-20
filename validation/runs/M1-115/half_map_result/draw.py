#!/usr/bin/env python3
"""Slices of the half-map check (M1-115 step 4). LLM-built, not expert-reviewed. draw.py RUN: the raw output of the check; writes slices_oil.png. Run by hand for the notes."""
import pathlib, sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "cell_order_first_result"))
import analyse as first

run, plt = pathlib.Path(sys.argv[1]), first.slices.plt
fig, axes = plt.subplots(1, 2, figsize=(11, 4.1), constrained_layout=True)
top = None
for ax, (leg, title) in zip(axes, (("A2", "maps in single precision, peak 1218 MiB"), ("B2", "maps in half precision, peak 770 MiB"))):
    path, = (run / f"speed/mixed_2mm/{leg}/states").glob("*.bin")
    s = first.reorder_state.State(path.read_bytes())
    c = s.header["case"]
    x, y, z = (1e3 * s.a[q].view("<f8") for q in "xyz")
    speed = np.sqrt(sum(s.a[q].view("<f8") ** 2 for q in ("vx", "vy", "vz")))
    dp, (hx, hy, hz) = 1e3 * c["spacing_m"], (1e3 * v for v in c["housing"]["size_m"])
    cut = np.flatnonzero((s.a["removed"] == 0) & (np.abs(z - hz / 2) <= dp))
    top = top or float(np.percentile(speed[cut], 98))
    dots = ax.scatter(x[cut], y[cut], c=speed[cut], s=3.2, lw=0, cmap="viridis", vmin=0, vmax=top, zorder=3)
    first.slices.draw_geometry_xy(ax, c)
    ax.set(xlim=(-4, hx + 4), ylim=(-4, hy + 4), aspect="equal", xlabel="x [mm]", ylabel="y [mm]", title=title)
fig.colorbar(dots, ax=axes, shrink=0.8, label="speed [m/s]", extend="max")
fig.savefig(HERE / "slices_oil.png", dpi=130, metadata={"Software": None})
