#!/usr/bin/env python3
"""M1-027: median and 2.5/97.5 % curves of Lobovsky et al. (2014) Fig. 20 from the raster -> fig20_curves.csv, reference.json.

LLM-built (R25/A10). Reads no simulation history. Needs pymupdf and the PDF from validation/data/dam_break/fetch.sh (not committed).
Usage: read_fig20.py <lobovsky2014_arxiv1308.0115.pdf> [overlay.png]   (the overlay contains the figure: do not commit it)
"""
import csv, hashlib, json, math, sys
from pathlib import Path
import numpy as np
import pymupdf
from scipy.special import erfinv

HERE = Path(__file__).resolve().parent
TS, P0 = math.sqrt(0.3 / 9.81), 997 * 9.81 * 0.3 / 100  # s per t* unit, mb per P* unit
THRESH = 5.0 / P0  # 500 Pa, the M1-021 arrival level
NAMES = ("p2_5", "median", "p97_5")
pdf = Path(sys.argv[1])
doc = pymupdf.open(pdf)


def runs(v):
    e = np.flatnonzero(np.diff(np.r_[0, v.astype(int), 0]))
    return [(int(a), int(b) - 1) for a, b in zip(e[::2], e[1::2])]


pm = pymupdf.Pixmap(doc, doc[24].get_images(full=True)[0][0])
assert (pm.width, pm.height, pm.n) == (3092, 1797, 3)
rgb = np.frombuffer(pm.samples, np.uint8).reshape(1797, 3092, 3).astype(int)
dark = rgb.max(2) < 60  # the curves are pure black, the traces are saturated colours

# Axes: least squares over all tick marks (3 px wide), inside the frame on the top and right sides
tx = [(a + b) / 2 for a, b in runs(dark[100]) if 215 < a < 2975 and b - a == 2]
ty = [(a + b) / 2 for a, b in runs(dark[:, 2958]) if b - a == 2 and b < 1550]
vx, vy = np.arange(2.2, 3.41, 0.2), np.array([7, 6, 5, 4, 3, 2, 0])  # the tick at 1 is hidden by the curves
assert len(tx) == 7, tx
ty = [y for y in ty if min(abs(y - (1534 - 206.6 * v)) for v in vy) < 3]
assert len(ty) == 7, ty
cx, cy = np.polyfit(tx, vx, 1), np.polyfit(ty, vy, 1)
X, Y = (lambda c: np.polyval(cx, c)), (lambda r: np.polyval(cy, r))
res = [float(np.abs(X(np.array(tx)) - vx).max()), float(np.abs(Y(np.array(ty)) - vy).max())]
px_ms, px_mb = float(cx[0] * TS * 1e3), float(-cy[0] * P0)

# Steep rise: centre of the dark run in each pixel row. rows, column window
RISE = {"p97_5": (1012, 1525, 712, 742), "median": (1020, 1525, 776, 808), "p2_5": (1125, 1525, 838, 864)}
# Crest, where the line doubles back on itself: middle of all dark pixels per column. first col, last col, row window
CREST = {"p97_5": [(742, 790, 700, 1017), (791, 860, 700, 960), (861, 920, 700, 1000)], "median": [(810, 870, 962, 1090), (871, 920, 1015, 1090)], "p2_5": [(864, 920, 1085, 1150)]}
points, spread = {}, {}
for n in NAMES:
    r0, r1, c0, c1 = RISE[n]
    pts = []
    for r in range(r1, r0, -1):
        w = [(a + b) / 2 for a, b in runs(dark[r, c0:c1]) if 7 <= b - a + 1 <= 10]
        if len(w) == 1:
            pts.append((c0 + w[0], r))
    rise = np.array(pts)
    crest, half = [], []
    for a, b, lo, hi in CREST[n]:
        for c in range(a, b + 1):
            w = [k for k in runs(dark[lo:hi, c]) if k[1] - k[0] >= 7]
            if w:
                crest.append((c, lo + (w[0][0] + w[-1][1]) / 2)); half.append((w[-1][1] - w[0][0] + 1 - 9.4) / 2)
    # Smooth part: follow the dash from column to column, skip the gaps and cut dash ends
    last, tail = crest[-1][1], []
    miss = 0
    for c in range(921, 2967):
        w = [(a + b) / 2 for a, b in runs(dark[92:1530, c]) if 7 <= b - a <= 13]
        w = [92 + y for y in w if abs(92 + y - last) < 5 + 1.2 * miss]
        miss = 0 if w else miss + 1
        assert miss < 40, (n, c)
        if w:
            last = min(w, key=lambda y: abs(y - last)); tail.append((c, last))
    k = rise[:, 0] < crest[0][0]
    flat = [(x, float(np.mean(rise[k][rise[k][:, 0] == x][:, 1]))) for x in np.unique(rise[k][:, 0])]
    points[n] = np.array(flat + crest + tail)
    i = np.argmin(abs(Y(rise[:, 1]) - THRESH))
    spread[n] = {"rise_t_star": float(X(rise[i, 0])), "crest_half_height_px_max": float(max(half)), "crest_last_col": crest[-1][0],
                 "columns_read_in_tail": len(tail), "columns_in_tail": 2967 - 921}

grid_ms = np.round(np.arange(405.0, 594.0, 0.1), 1)
curve = {}
for n in NAMES:
    xp, yp = X(points[n][:, 0]) * TS * 1e3, Y(points[n][:, 1]) * P0
    curve[n] = np.where(grid_ms < xp[0], 0.0, np.interp(grid_ms, xp, yp))
assert all((curve["p2_5"] <= curve["median"]) & (curve["median"] <= curve["p97_5"]) | (curve["p97_5"] < 1))
with open(HERE / "fig20_curves.csv", "w", newline="") as f:
    w = csv.writer(f, lineterminator="\n"); w.writerow(["t_ms_from_gate", *(n + "_mb" for n in NAMES)])
    for i, t in enumerate(grid_ms):
        w.writerow([f"{t:.1f}", *(f"{curve[n][i]:.2f}" for n in NAMES)])

# Checks that do not depend on timing: highest single traces against the single-test peaks drawn as vectors in Fig. 19
page = doc[23].get_drawings()
fit19 = np.polyfit([669.78, 642.87, 615.95, 589.04, 562.12, 535.21], np.arange(2, 8), 1)  # y ticks of Fig. 19
c19 = [d["rect"] for d in page if d["type"] == "f" and len(d["items"]) == 4 and d["rect"].y0 > 520 and d["rect"].y1 < 672]
leg = [r for r in c19 if 194 < r.x0 < 210 and 558 < r.y0 < 599]  # legend marker
p19 = sorted((float(np.polyval(fit19, (r.y0 + r.y1) / 2)) for r in c19 if r not in leg), reverse=True)
ink = (rgb.min(2) < 200) & ~dark
top = {}
for name, (a, b) in {"highest": (850, 880), "second": (790, 820), "third": (838, 849)}.items():
    rows = np.flatnonzero(ink[92:1500, a:b].any(1)) + 92
    top[name] = float(Y(rows[0] + 1.0))  # trace is 3 px wide: the centre is 1 px below its top edge

# Typical single test of Fig. 17 (vector, sensor 1 = black): does it lie in the band as read, at the same absolute time?
tr = [d for d in page if d["type"] == "s" and d["color"] == (0, 0, 0) and len(d["items"]) > 15000][0]
q = np.array([(i[2].x, i[2].y) for i in tr["items"] if i[0] == "l"])
t17 = np.polyval(np.polyfit([168.09, 226.13, 284.17, 342.22, 400.26, 458.3], range(2, 8), 1), q[:, 0]) * TS * 1e3
p17 = np.polyval(np.polyfit([240.19, 214.82, 189.45, 164.08, 138.68, 113.31, 87.94], np.arange(0, 3.1, 0.5), 1), q[:, 1]) * P0
arr = {n: spread[n]["rise_t_star"] * TS * 1e3 for n in NAMES}  # ms; p97_5 = early tests, p2_5 = late tests
a17 = float(t17[np.flatnonzero(p17 > 5)[0]])
typ = lambda t: np.interp(t, t17, p17)
k = (grid_ms > arr["p2_5"] + 5) & (grid_ms < 590)
inside17 = float(np.mean((typ(grid_ms[k]) >= curve["p2_5"][k] - px_mb) & (typ(grid_ms[k]) <= curve["p97_5"][k] + px_mb)))

# Is the low crest of the pointwise median a timing effect? 100 copies of the typical test, shifted by arrival times with the read
# 2.5/50/97.5 % points (two half-normals), without and with the single-test peaks of Fig. 19 as amplitude factors.
rng = np.random.default_rng(0)
z = np.array([math.sqrt(2) * float(erfinv(2 * (i + 0.5) / 100 - 1)) for i in range(100)])
early, late = (arr["median"] - arr["p97_5"]) / 1.96, (arr["p2_5"] - arr["median"]) / 1.96
shift = np.where(z < 0, z * early, z * late)
tt = np.arange(-8, 30, 0.05)
amp = np.array(p19[:100]) / np.median(p19)
syn = {}
for label, f in (("shift_only", lambda r: np.ones(100)), ("amplitude_only", lambda r: r.permutation(amp)), ("shift_and_amplitude", lambda r: r.permutation(amp))):
    v = []
    for _ in range(1 if label == "shift_only" else 50):
        g = f(rng); s = 0 * shift if label == "amplitude_only" else shift
        v.append(float(np.median([g[i] * typ(a17 + tt - s[i]) for i in range(100)], axis=0).max()))
    syn[label] = {"crest_of_pointwise_median_mb": round(float(np.mean(v)), 2), "over_typical_peak": round(float(np.mean(v) / p17.max()), 3)}

# Timing width: the 2.5-97.5 % width of the 100 shifted, otherwise equal, copies against the width of the band as read
m = curve["median"]; width = curve["p97_5"] - curve["p2_5"]
copies = np.array([typ(grid_ms - arr["median"] + a17 - s) for s in shift])
tw = np.percentile(copies, 97.5, axis=0) - np.percentile(copies, 2.5, axis=0)
after = grid_ms - arr["median"]
over = lambda t, v, a: round(float(np.trapezoid(np.interp(np.arange(0, 88.05, 0.1), t - a, v), dx=0.1) / 1e3), 3)  # 88 ms from a, mb s
int17 = {"typical_test_from_its_arrival_mb_s": over(t17, p17, a17), "pointwise_median_of_shifted_copies_mb_s": over(grid_ms, np.median(copies, axis=0), arr["median"])}
table = [{"after_arrival_ms": a, "median_mb": round(float(np.interp(a, after, m)), 2), "p2_5_mb": round(float(np.interp(a, after, curve["p2_5"])), 2),
          "p97_5_mb": round(float(np.interp(a, after, curve["p97_5"])), 2), "timing_width_over_band_width": round(float(np.interp(a, after, tw / np.maximum(width, 1e-9))), 2)}
         for a in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30, 35, 40, 50, 60, 70, 80, 88)]
w = (after >= 0) & (after <= 88)
# The paper's own impulse definition (Fig. 21) on the typical test, and the time the median curve needs to reach the paper's 5.15 mb s
ip = int(p17.argmax()); up = t17[:ip][p17[:ip] < p17[ip] / 2][-1]; down = t17[ip:][p17[ip:] < p17[ip] / 2][0]
rt, sd = 2 * (t17[ip] - up), 2 * (down - t17[ip])
g = np.arange(t17[ip] - rt, t17[ip] + sd, 0.1)
paper_def = {"rt_ms": round(float(rt), 2), "st_ms": round(float(sd), 2), "impulse_mb_s": round(float(np.trapezoid(typ(g), g)) / 1e3, 3)}
cum = np.cumsum(np.where(after >= 0, m, 0)) * 0.1 / 1e3
need = round(float(after[np.argmax(cum >= 5.15)]), 1) if cum[-1] >= 5.15 else None
out = {"basis": "LLM-built (R25/A10, M1-027) reading of Lobovsky et al. 2014 (arXiv:1308.0115) Fig. 20; sensor 1, H = 300 mm, 100 tests; pointwise curves in absolute time from the gate signal",
       "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(), "rho_g_H_mb": round(P0, 3), "sqrt_H_over_g_ms": round(1e3 * TS, 3),
       "pixel": {"ms": round(px_ms, 4), "mb": round(px_mb, 4), "line_width_px": 9.4}, "tick_fit_max_residual": {"t_star": round(res[0], 5), "P_star": round(res[1], 4)},
       "arrival_500Pa_ms_from_gate": {"early_2_5pc_of_tests": round(arr["p97_5"], 2), "median": round(arr["median"], 2), "late_97_5pc_of_tests": round(arr["p2_5"], 2)},
       "curves": {n: {"crest_mb": round(float(curve[n].max()), 2), "crest_ms_from_gate": round(float(grid_ms[curve[n].argmax()]), 1),
                      "crest_half_height_mb_max": round(spread[n]["crest_half_height_px_max"] * px_mb, 2),
                      "tail_columns_read": spread[n]["columns_read_in_tail"], "tail_columns": spread[n]["columns_in_tail"],
                      "integral_88ms_mb_s": round(float(np.trapezoid(curve[n][w], grid_ms[w]) / 1e3), 3)} for n in NAMES},
       "table2_single_peaks_mb": {"median": 91.44, "p2_5": 75.06, "p97_5": 130.98},
       "highest_single_traces_P_star": {k: round(v, 3) for k, v in top.items()},
       "fig19": {"n": len(p19), "highest": [round(v, 3) for v in p19[:4]], "median_mb": round(float(np.median(p19)) * P0, 2)},
       "fig17_typical_test": {"peak_mb": round(float(p17.max()), 2), "arrival_ms_from_gate": round(a17, 2), "share_inside_band_from_late_arrival_plus_5ms": round(inside17, 3), "integral_88ms": int17, "paper_definition": paper_def},
       "ms_after_arrival_for_median_curve_to_reach_5.15_mb_s": need,
       "synthetic_pointwise_median": syn, "after_median_arrival": table}
(HERE / "reference.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps(out, indent=1))
if len(sys.argv) > 2:
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(2, 1, figsize=(16, 22)); 
    for a, e in zip(ax, ((690, 1150, 1540, 740), (900, 2975, 1330, 950))):
        a.imshow(rgb.astype(np.uint8), interpolation="nearest", aspect="auto")
        for n in NAMES: a.plot((grid_ms / 1e3 / TS - cx[1]) / cx[0], (curve[n] / P0 - cy[1]) / cy[0], color="white", lw=1.2)
        a.set_xlim(e[0], e[1]); a.set_ylim(e[2], e[3])
    fig.savefig(sys.argv[2], dpi=90, bbox_inches="tight")
