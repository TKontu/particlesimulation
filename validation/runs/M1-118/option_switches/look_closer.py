#!/usr/bin/env python3
"""A closer look at the second series after its judge had spoken (M1-118): how the water stands at the plate of the jet, and the pictures of the notes.
LLM-built (R26 planner), not expert-reviewed. It judges nothing.

usage: python3 look_closer.py SERIES OUT      (numpy, matplotlib; no GPU)
SERIES: the raw output of the series. Writes OUT/plate_layer.json, OUT/slices_still.png and OUT/slices_jet_wall.png. Caller: none, run by hand."""
import json, pathlib, struct, sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

WINDOW_S, HALF_M = (0.15, 0.30), 0.05                                                        # the window of RULES.md; the 100 mm round the axis of the jet


def state(path):
    b = path.read_bytes()
    return struct.unpack("<d", b[8:16])[0], np.frombuffer(b[16:], "<f4").reshape(-1, 7)


def layer(folder):
    """Share of the places that are filled, by distance from the plate in spacings, mean over the saved states of the window."""
    c = json.loads((folder / "record.json").read_text())["case"]
    (wide, high), dp = c["tank_size_m"], c["spacing_m"]
    full, rows = 2 * HALF_M / dp * c["slab_layers"], []
    for p in sorted((folder / "record_states").glob("state_*.bin")):
        t, a = state(p)
        if WINDOW_S[0] - 1e-6 <= t <= WINDOW_S[1] + 1e-6:
            d = (wide - a[np.abs(a[:, 1] - high / 2) < HALF_M, 0]) / dp
            rows.append(np.histogram(d, bins=[0, 0.5, 1, 2, 3, 4])[0])
    m = np.mean(rows, 0) / (full * np.array([0.5, 0.5, 1, 1, 1]))
    return {"states": len(rows), "filled_0_to_1": round(float((m[0] + m[1]) / 2), 3), "filled_0_to_0.5": round(float(m[0]), 3), "filled_0.5_to_1": round(float(m[1]), 3),
            "filled_1_to_2": round(float(m[2]), 3), "filled_2_to_3": round(float(m[3]), 3), "filled_3_to_4": round(float(m[4]), 3)}


def jet_picture(series, out):
    f, axes = plt.subplots(1, 2, figsize=(8.6, 4.6), sharey=True)
    for x, n, label in zip(axes, ("jet_locked", "jet_inward_damping"), ("locked scheme", "with inward damping")):
        c = json.loads((series / n / "record.json").read_text())["case"]
        (wide, high), dp = c["tank_size_m"], c["spacing_m"]
        t, a = state(sorted((series / n / "record_states").glob("state_*.bin"))[240])
        s = a[(a[:, 2] < dp) & (np.abs(a[:, 1] - high / 2) < HALF_M) & (wide - a[:, 0] < 0.06)]
        dots = x.scatter(1e3 * (wide - s[:, 0]), 1e3 * (s[:, 1] - high / 2), c=1e-3 * s[:, 6], s=42, cmap="viridis", vmin=0, vmax=6)
        x.axvline(0, color="black", lw=3)
        x.set(xlim=(60, -2), ylim=(-50, 50), aspect="equal", title=f"{label}, {t:.2f} s", xlabel="distance from the plate [mm]")
    axes[0].set_ylabel("height from the jet axis [mm]")
    f.colorbar(dots, ax=axes, label="pressure [kPa]", shrink=0.85)
    f.savefig(out, dpi=130, bbox_inches="tight", metadata={"Software": None})


def still_picture(series, out):
    """The layer of particles beside one side wall at the last saved state before the end in which the locked run still moves, and the fastest particle in time."""
    f, axes = plt.subplots(1, 3, figsize=(10.5, 4.6), width_ratios=[1, 1, 1.7], constrained_layout=True)
    for x, n, label in zip(axes, ("still_with_corner_push_6", "still_without_corner_push_6"), ("with the corner push", "without it")):
        c = json.loads((series / f"cases/{n}.json").read_text())
        t, a = state(sorted((series / n).glob("state_*.bin"))[-2])
        s = a[a[:, 1] < 1.5 * c["spacing_m"]]
        v = 1e3 * np.linalg.norm(s[:, 3:6], axis=1)
        o = np.argsort(v)
        dots = x.scatter(1e3 * s[o, 0], 1e3 * s[o, 2], c=np.maximum(v[o], 0.1), s=13, cmap="viridis", norm=matplotlib.colors.LogNorm(1, 300))
        x.plot([0, 0, 50, 50], [120, 0, 0, 120], color="black", lw=2)
        x.set(aspect="equal", xlim=(-3, 53), ylim=(-3, 122), title=f"{label}\n{t:.2f} s", xlabel="x [mm]", ylabel="height [mm]")
    f.colorbar(dots, ax=axes[1], label="speed [mm/s]", shrink=0.8)
    for n, colour, label in (("with", "#dc3c3d", "with the corner push"), ("without", "#257de0", "without it")):
        for k in range(3, 8):
            h = np.genfromtxt(series / f"still_{n}_corner_push_{k}/history.csv", delimiter=",", names=True)
            axes[2].semilogy(h["t_s"], 1e3 * h["fastest_m_s"], color=colour, lw=1, label=label if k == 3 else None)
    axes[2].axhline(9.9, color="black", ls="--", lw=1)
    axes[2].text(0.02, 8.6, "limit 9.9 at the end", fontsize=8, va="top")
    axes[2].set(xlabel="time [s]", ylabel="fastest particle [mm/s]", title="five orders in memory each")
    axes[2].legend(fontsize=8, frameon=False)
    f.savefig(out, dpi=130, metadata={"Software": None})


def main(series, out):
    series, out = pathlib.Path(series), pathlib.Path(out)
    q = {n: layer(series / n) for n in sorted(p.name for p in series.glob("jet_*") if p.is_dir())}
    (out / "plate_layer.json").write_text(json.dumps({"note": "LLM-built, not expert-reviewed", "what": "share of the particle places that are filled, by distance from the plate in spacings, 100 mm round the axis, 0.15 to 0.30 s", "runs": q}, indent=1) + "\n")
    print(json.dumps(q, indent=0))
    jet_picture(series, out / "slices_jet_wall.png")
    still_picture(series, out / "slices_still.png")


if __name__ == "__main__":
    main(*sys.argv[1:])
