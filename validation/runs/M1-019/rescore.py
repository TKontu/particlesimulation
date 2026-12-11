#!/usr/bin/env python3
"""M1-019 probe audit (LLM-built, R24/A4): re-score dam-break probe histories with both sensor-1 probes.

Probes (columns of the probe CSV):
  line  p_s1_pa : current probe (M1-012): Shepard mean of fluid p with weight W(r_xy) V_j about the point
                  (1.61, 0.003) m, i.e. over the gauge line along the periodic z axis (kernels/probes.cu).
  area  pa_s1_pa: M1-019 probe: mean over 13 equal-area points on the 4.2 mm sensing disk (Lobovsky et al. 2014,
                  s.2.5.2, KULITE XTL-190) on the wall plane, each a 3-D Shepard interpolation (ps_dam_break_area_probes).
Time treatments of each probe (all reported; the accepted metric is the first, unchanged):
  raw     : accepted metric rule (validation/data/dam_break/README.md, compare.py): max over [arrival,
            arrival + 0.5 sqrt(H/g)] of the per-step samples (arrival: first sample > 500 Pa).
  20kHz   : the experiment's acquisition (Lobovsky s.2.5.2: 20 kHz): per-step samples averaged in 50 us bins
            aligned at t = 0, then the same peak rule. Models sample-and-hold integration only; no published
            SPH low-pass filter for this case was located (residual, see NOTES.md).
  1ms     : 1 ms trailing moving mean (information only, as in M1-012..M1-017).
Usage: rescore.py <label>=<probes.csv> ...  -> probe_rescore.json, probe_rescore.png (this folder)
"""
import csv, json, math, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
H, G = 0.3, 9.81
S1_BAND_MB = (75.06, 130.98)
WINDOW = 0.5 * math.sqrt(H / G)


def series(rows, name):
    t = [float(r["t_s"]) for r in rows]
    return t, [float(r[name]) if r.get(name, "") != "" else None for r in rows]


def first_peak(t, p):
    arr = next((i for i, v in enumerate(p) if v is not None and v > 500.0), None)
    if arr is None:
        return None
    idx = [i for i in range(arr, len(t)) if t[i] <= t[arr] + WINDOW and p[i] is not None]
    k = max(idx, key=lambda i: p[i])
    return {"arrival_s": t[arr], "peak_mb": p[k] / 100.0, "peak_time_s": t[k]}


def bins(t, p, width):
    acc = {}
    for ti, v in zip(t, p):
        if v is not None:
            acc.setdefault(int(ti // width), []).append(v)
    ks = sorted(acc)
    return [(k + 0.5) * width for k in ks], [sum(acc[k]) / len(acc[k]) for k in ks]


def moving_mean(t, p, width):
    tt = [a for a, v in zip(t, p) if v is not None]
    pp = [v for v in p if v is not None]
    out, q, s, j = [], [], 0.0, 0
    for ti, vi in zip(tt, pp):
        q.append((ti, vi)); s += vi
        while q[0][0] < ti - width:
            s -= q.pop(0)[1]
        out.append(s / len(q))
    return tt, out


def score(t, p):
    if all(v is None for v in p):
        return None
    out = {"raw": first_peak(t, p), "20kHz": first_peak(*bins(t, p, 5e-5)), "1ms": first_peak(*moving_mean(t, p, 1e-3))}
    for v in out.values():
        if v:
            v["in_band"] = S1_BAND_MB[0] <= v["peak_mb"] <= S1_BAND_MB[1]
    return out


def main(args):
    res = []
    curves = []
    for a in args:
        label, path = a.split("=", 1)
        rows = list(csv.DictReader(open(ROOT / path)))
        dt = float(rows[1]["t_s"]) - float(rows[0]["t_s"])
        e = {"label": label, "csv": path, "rate_hz": 1.0 / dt, "end_s": float(rows[-1]["t_s"])}
        for probe, colname in (("line", "p_s1_pa"), ("area", "pa_s1_pa")):
            if colname in rows[0]:
                t, p = series(rows, colname)
                e[probe] = score(t, p)
                curves.append((label, probe, t, p))
        res.append(e)
        print(label, {k: {m: (v[m] or {}).get("peak_mb") for m in v} if isinstance(v, dict) else v for k, v in e.items() if k in ("line", "area")})
    (HERE / "probe_rescore.json").write_text(json.dumps({
        "basis": "LLM-built (R24/A4, M1-019); metric rule and band: validation/data/dam_break/README.md (operator-accepted, unchanged); "
                 "sensor geometry and 20 kHz sampling: Lobovsky et al. 2014 s.2.5.2 (arXiv:1308.0115); peaks in mb",
        "band_mb": S1_BAND_MB, "reference_median_mb": 91.44, "runs": res}, indent=1) + "\n")
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    except ImportError:
        return
    area_labels = sorted({c[0] for c in curves if c[1] == "area"})
    if not area_labels:
        return
    n = len(area_labels)
    fig, axs = plt.subplots((n + 1) // 2, 2, figsize=(12, 2.6 * ((n + 1) // 2)), squeeze=False)
    for ax, lab in zip(axs.flat, area_labels):
        for (l, probe, t, p) in curves:
            if l != lab:
                continue
            tb, pb = bins(t, p, 5e-5)
            ax.plot(tb, [v / 100 for v in pb], lw=0.7, label=f"{probe} (20 kHz bins)")
        ax.axhspan(*S1_BAND_MB, color="g", alpha=0.15, label="Lobovsky 2.5-97.5 %")
        ax.set_xlim(0.42, 0.5); ax.set_title(lab, fontsize=8); ax.set_ylabel("s1 [mb]"); ax.legend(fontsize=6)
    for ax in list(axs.flat)[n:]:
        ax.axis("off")
    fig.tight_layout(); fig.savefig(HERE / "probe_rescore.png", dpi=90)


if __name__ == "__main__":
    main(sys.argv[1:])
