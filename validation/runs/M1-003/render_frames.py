"""Render gear_sump CSV frames (written by `run --frames DIR`) to PNG snapshots.

usage: python3 -I render_frames.py FRAMES_DIR OUT_DIR
Side view along the gear axis (x-y plane): fluid coloured by speed, gear wall particles grey.
Only particles within the gear's face width (|z - z_c| <= face/2) are drawn, so the teeth stay visible.
"""
import csv, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

src, dst = sys.argv[1], sys.argv[2]
os.makedirs(dst, exist_ok=True)
ZC, HALF = 0.01, 0.005  # bundled case: gear mid-plane and half face width [m]
for name in sorted(f for f in os.listdir(src) if f.endswith(".csv")):
    with open(os.path.join(src, name)) as fh:
        head = fh.readline().strip("# \n")
        rows = list(csv.DictReader(fh))
    meta = dict(kv.split("=") for kv in head.split())
    fx, fy, fs, gx, gy = [], [], [], [], []
    for r in rows:
        z = float(r["z"])
        if abs(z - ZC) > HALF:
            continue
        if r["kind"] == "f":
            fx.append(float(r["x"]) * 1e3); fy.append(float(r["y"]) * 1e3); fs.append(float(r["speed"]))
        else:
            gx.append(float(r["x"]) * 1e3); gy.append(float(r["y"]) * 1e3)
    fig, ax = plt.subplots(figsize=(6.4, 5.6), dpi=110)
    ax.scatter(gx, gy, s=2, c="0.55", lw=0, label="gear wall particles")
    sc = ax.scatter(fx, fy, s=2, c=fs, cmap="viridis", vmin=0, vmax=0.7, lw=0)
    fig.colorbar(sc, ax=ax, label="fluid speed [m/s]")
    ax.set_xlim(0, 81); ax.set_ylim(0, 70); ax.set_aspect("equal")
    ax.set_xlabel("x [mm]"); ax.set_ylabel("y [mm] (gravity -y)")
    ax.set_title(f"gear_sump t = {float(meta['t_s']):.3f} s, gear angle {float(meta['angle_rad']):.2f} rad\n"
                 f"slice |z - z_c| <= {HALF*1e3:.0f} mm (face width)")
    ax.plot([0, 81, 81, 0, 0], [0, 0, 70, 70, 0], "k-", lw=1)
    fig.tight_layout()
    fig.savefig(os.path.join(dst, name.replace(".csv", ".png")))
    plt.close(fig)
    print("wrote", os.path.join(dst, name.replace(".csv", ".png")))
