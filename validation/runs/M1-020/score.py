#!/usr/bin/env python3
"""M1-020: score the DualSPHysics v5.4.0 Lobovsky H = 300 mm reference run against the M1-012 bands.

LLM-built (R24/A5). Reuses the fixed M1-012 rules (validation/runs/M1-012/compare.py: linfit, impact) unchanged:
  front v/sqrt(gH): slope of front x(t) for t* > 1 until the front first reaches x >= Lx - dp; pass 1.40-1.72.
  sensor 1 first peak: arrival p > 500 Pa, max raw p within t* + 0.5; pass 75.06-130.98 mb (sensor 3: 39.79-49.62).
Inputs (from run.sh):
  <out>/front.csv          t_s,front_x_m  (max x of fluid with z < band, from the saved parts every 2 ms)
  <out>/run/P_s<k>*.csv    DualSPHysics mesh-gauge density at every step along a line into the fluid
  <out>/run/Run.out        for the speed of sound and B
Pressure from density with the run's equation of state: p = B ((rho/rho0)^7 - 1), B = c0^2 rho0 / 7.
Each probe offset (0 = on the right-wall particle line x = 1.61) is scored; probes_raw.csv keeps every sample.
Usage: score.py <out dir>  -> scores.json, probes_raw.csv(.gz), front.csv, front_and_pressure.png (in this folder)
"""
import csv, glob, gzip, json, math, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M1-012"))
from compare import linfit, impact, FRONT_REF, FRONT_TOL, S1_BAND_MB, S3_BAND_MB  # noqa: E402

G, H, LX, DP, RHO0, GAMMA = 9.81, 0.3, 1.61, 0.005, 997.0, 7.0
# Far-wall reach: our rule is x >= Lx - dp. Under DualSPHysics' dynamic boundary (DBC) the fluid stops about 1.8 dp
# short of the wall particle line (max fluid x 1.6007-1.6020 for t > 0.45 s), so x >= Lx - dp is never met and the
# fit would run through the stagnant phase. The reach threshold here is Lx - 2 dp (deviation, recorded in NOTES.md).
REACH_GAP = 2 * DP


def read_c0(out):
    txt = (out / "run" / "Run.out").read_text(errors="replace")
    m = re.search(r"Cs0=([0-9.eE+-]+)", txt) or re.search(r"[Ss]peed[Ss]ound=([0-9.eE+-]+)", txt)
    return float(m.group(1))


def read_mesh(path):
    """DualSPHysics mesh-gauge CSV (JMeshTDatas): header with PtRef and Vec1 (step between points), then
    'time [s];v(0:0:0);...' rows. Returns (times, point x positions, rows[t][point] density)."""
    lines = [l for l in open(path).read().splitlines() if l.strip()]
    meta = [f.strip() for f in lines[1].split(";")]
    npt1, x0, dx = int(meta[5]), float(meta[8]), float(meta[11])
    xs = [x0 + i * dx for i in range(npt1)]
    t, rows = [], []
    for l in lines[3:]:
        f = l.split(";")
        t.append(float(f[0]))
        rows.append([float(v) for v in f[1:1 + npt1]])
    return t, xs, rows, None


def main(out):
    out = Path(out)
    c0 = read_c0(out)
    B = c0 * c0 * RHO0 / GAMMA
    p_of = lambda r: None if r is None or r <= 0 else B * ((r / RHO0) ** GAMMA - 1.0)
    ts = math.sqrt(G / H)
    res = {"basis": "DualSPHysics v5.4.0 run scored with the M1-012 rules (validation/data/dam_break/README.md, LLM-built "
                    "proposal, operator-accepted 2026-12-11); Lobovsky et al. 2014 Tables 1-2; analysis LLM-built (R24/A5)",
           "speed_of_sound_m_s": c0, "B_pa": B}
    # Front
    fr = list(csv.DictReader(open(out / "front.csv")))
    t = [float(r["t_s"]) for r in fr]
    xf = [float(r["front_x_m"]) if r["front_x_m"] else None for r in fr]
    reach = next((i for i, x in enumerate(xf) if x is not None and x >= LX - REACH_GAP), len(t))
    sel = [i for i in range(reach) if t[i] * ts > 1.0 and xf[i] is not None]
    slope, _, rms = linfit([t[i] for i in sel], [xf[i] for i in sel])
    v = slope / math.sqrt(G * H)
    res["front"] = {"v_over_sqrt_gH": v, "fit_t_star": [t[sel[0]] * ts, t[sel[-1]] * ts], "samples": len(sel),
                    "fit_rms_m": rms, "far_wall_t_star": t[reach] * ts if reach < len(t) else None,
                    "sample_interval_s": t[1] - t[0], "reach_threshold_m": LX - REACH_GAP, "reference": FRONT_REF, "tolerance": FRONT_TOL,
                    "pass": FRONT_TOL[0] <= v <= FRONT_TOL[1], "rel_error": v / FRONT_REF - 1.0}
    (HERE / "front.csv").write_text("t_s,front_x_m\n" + "".join(f"{a},{'' if b is None else b}\n" for a, b in zip(t, xf)))
    # Pressure probes
    raw_cols, raw_t, probes = [], None, {}
    for k in ("s1", "s2", "s3", "s4"):
        f = sorted(glob.glob(str(out / "run" / f"GaugesMesh_P_{k}_Rhop.csv")))
        if not f:
            raise SystemExit(f"no gauge csv for {k}")
        tt, xs, rows, names = read_mesh(f[0])
        raw_t = raw_t or tt
        per = []
        for j, x in enumerate(xs):
            p = [p_of(r[j]) for r in rows]
            imp = impact(tt, [q if q is not None else 0.0 for q in p], H, G)
            per.append({"offset_m": None if x is None else round(LX - x, 6), "impact": imp})
            raw_cols.append((f"p_{k}_off{(LX - x) * 1000:.2f}mm_pa" if x is not None else f"p_{k}_{j}_pa", p))
        probes[k] = per
    rate = 1.0 / ((raw_t[-1] - raw_t[0]) / (len(raw_t) - 1))
    res["probe_rate_mean_hz"] = rate
    inb = lambda x, b: x is not None and b[0] <= x <= b[1]
    for k, band in (("s1", S1_BAND_MB), ("s3", S3_BAND_MB)):
        res[k] = [{"offset_m": e["offset_m"], **(e["impact"] or {}), "band_mb": band,
                   "pass": inb(e["impact"] and e["impact"]["peak_mb"], band)} for e in probes[k]]
    with gzip.open(HERE / "probes_raw.csv.gz", "wt") as fh:
        w = csv.writer(fh)
        w.writerow(["t_s"] + [n for n, _ in raw_cols])
        for i, ti in enumerate(raw_t):
            w.writerow([ti] + ["" if c[i] is None else f"{c[i]:.3f}" for _, c in raw_cols])
    (HERE / "scores.json").write_text(json.dumps(res, indent=2) + "\n")
    plot(res, t, xf, raw_t, raw_cols, ts)
    print(json.dumps({"front": res["front"]["v_over_sqrt_gH"],
                      "s1": [(e["offset_m"], e.get("peak_mb")) for e in res["s1"]]}, indent=1))


def plot(res, t, xf, raw_t, raw_cols, ts):
    try:
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib missing: no plot"); return
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.5))
    a1.plot([a * ts for a, b in zip(t, xf) if b is not None], [b / H for b in xf if b is not None],
            label=f"DualSPHysics 5.4: v/√gH = {res['front']['v_over_sqrt_gH']:.3f}")
    i1 = min(range(len(t)), key=lambda i: abs(t[i] * ts - 1.0))
    x0 = xf[i1] / H
    for v, ls in ((FRONT_REF, "--"), (FRONT_TOL[0], ":"), (FRONT_TOL[1], ":")):
        a1.plot([1.0, 3.5], [x0, x0 + v * 2.5], "k" + ls, lw=0.8)
    a1.axhline(LX / H, color="grey", lw=0.5)
    a1.set_xlabel("t* = t √(g/H)"); a1.set_ylabel("front x / H"); a1.set_xlim(0, 4); a1.legend(fontsize=7)
    a1.set_title("black: Lobovský slope 1.56 ±10 %", fontsize=8)
    for e in res["s1"]:
        if e["offset_m"] is not None and any(abs(e["offset_m"] - o) < 1e-6 for o in (0.0, 0.005, 0.01)):
            name = next(n for n, _ in raw_cols if n.startswith("p_s1_off") and abs(float(n[8:].split("mm")[0]) / 1000 - e["offset_m"]) < 1e-6)
            c = dict(raw_cols)[name]
            a2.plot([a * ts for a, q in zip(raw_t, c) if q is not None], [q / 100 for q in c if q is not None], lw=0.6,
                    label=f"offset {e['offset_m'] * 1000:.2f} mm: peak {e.get('peak_mb', float('nan')):.1f} mb")
    a2.axhspan(*S1_BAND_MB, color="tab:green", alpha=0.15, label="Lobovský sensor 1, 2.5-97.5 % band")
    a2.set_xlabel("t* = t √(g/H)"); a2.set_ylabel("sensor 1 pressure [mb]"); a2.set_xlim(2.4, 3.2); a2.legend(fontsize=7)
    fig.suptitle("M1-020 DualSPHysics v5.4.0 reference, Lobovský H = 300 mm, 2-D, dp 5 mm (LLM-built analysis)", fontsize=10)
    fig.tight_layout(); fig.savefig(HERE / "front_and_pressure.png", dpi=110)


if __name__ == "__main__":
    main(sys.argv[1])
