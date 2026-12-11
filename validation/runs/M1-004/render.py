"""Render M1-004 collector frames and plot the cumulative capture curves.

usage:
  python3 -I render.py frames FRAMES_DIR OUT_DIR CASE_JSON   # `run --frames` CSVs -> PNG snapshots
  python3 -I render.py curves OUT_PNG CSV_A LABEL_A CSV_B LABEL_B

Frames: side view along the gear axis (x-y), fluid within the face width coloured by speed, gear wall
particles grey, the collector opening (a line in this view) red, captured particles red at their
position at capture (all z).
"""
import csv, json, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ZC, HALF = 0.01, 0.005  # bundled case: gear mid-plane and half face width [m]


def frames(src, dst, case_path):
    col = json.load(open(case_path))["gear_sump"]["collector"]
    c, h = col["centre_m"], col["half_extents_m"]
    os.makedirs(dst, exist_ok=True)
    for name in sorted(f for f in os.listdir(src) if f.endswith(".csv")):
        with open(os.path.join(src, name)) as fh:
            head = fh.readline().strip("# \n")
            rows = list(csv.DictReader(fh))
        meta = dict(kv.split("=") for kv in head.split())
        fx, fy, fs, gx, gy, cx, cy = [], [], [], [], [], [], []
        for r in rows:
            x, y, z = float(r["x"]) * 1e3, float(r["y"]) * 1e3, float(r["z"])
            if r["kind"] == "c":
                cx.append(x); cy.append(y); continue
            if abs(z - ZC) > HALF:
                continue
            if r["kind"] == "f":
                fx.append(x); fy.append(y); fs.append(float(r["speed"]))
            else:
                gx.append(x); gy.append(y)
        fig, ax = plt.subplots(figsize=(6.4, 5.6), dpi=110)
        ax.scatter(gx, gy, s=2, c="0.55", lw=0)
        sc = ax.scatter(fx, fy, s=2, c=fs, cmap="viridis", vmin=0, vmax=0.7, lw=0)
        ax.scatter(cx, cy, s=3, c="tab:red", lw=0, label=f"captured ({len(cx)}), at capture")
        # Opening (normal +y in the bundled cases): the segment |x - cx| <= half extent at y = cy.
        ax.plot([(c[0] - h[0]) * 1e3, (c[0] + h[0]) * 1e3], [c[1] * 1e3] * 2, "-", c="tab:red", lw=2.5, label="collector opening (+y)")
        fig.colorbar(sc, ax=ax, label="fluid speed [m/s]")
        ax.set_xlim(0, 81); ax.set_ylim(0, 70); ax.set_aspect("equal")
        ax.set_xlabel("x [mm]"); ax.set_ylabel("y [mm] (gravity -y)")
        ax.set_title(f"gear_sump collector t = {float(meta['t_s']):.3f} s, gear angle {float(meta['angle_rad']):.2f} rad\n"
                     f"fluid slice |z - z_c| <= {HALF*1e3:.0f} mm; captured: all z")
        ax.plot([0, 81, 81, 0, 0], [0, 0, 70, 70, 0], "k-", lw=1)
        ax.legend(loc="upper left", fontsize=7)
        fig.tight_layout()
        out = os.path.join(dst, name.replace(".csv", ".png"))
        fig.savefig(out)
        plt.close(fig)
        print("wrote", out)


def curves(out, pairs):
    fig, ax = plt.subplots(figsize=(6.4, 4.2), dpi=110)
    for path, label in pairs:
        with open(path) as fh:
            rows = list(csv.DictReader(fh))
        t = [float(r["t_s"]) for r in rows]
        m = [float(r["captured_mass_kg"]) * 1e3 for r in rows]
        n = int(rows[-1]["captured_count"])
        ax.plot(t, m, label=f"{label}: {n} particles, {m[-1]:.3f} g at end")
    ax.set_xlabel("simulated time t [s] (observation window)")
    ax.set_ylabel("cumulative captured mass [g]")
    ax.set_title("gear_sump collector: cumulative captured mass")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out)
    print("wrote", out)


if __name__ == "__main__":
    if sys.argv[1] == "frames":
        frames(sys.argv[2], sys.argv[3], sys.argv[4])
    elif sys.argv[1] == "curves":
        a = sys.argv[3:]
        curves(sys.argv[2], list(zip(a[0::2], a[1::2])))
    else:
        sys.exit(__doc__)
