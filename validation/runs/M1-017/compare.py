#!/usr/bin/env python3
"""M1-017 dam break (copy of validation/runs/M1-016/compare.py, rules unchanged; adds the tensile floor and c0 to the scheme report). M1-016: copy of M1-015, adds the wall pressure options to the scheme report. M1-015: adds the shifting and guard
options to the scheme block, the end time reached and a full-window pressure panel): compare run records against the accepted metric (validation/data/dam_break/README.md).

Metric (LLM-built proposal, operator-accepted 2026-12-11), rules fixed here before any full run was read:
  1. Surge front: v/sqrt(gH) = slope of a least-squares line through front x(t) over t* = t sqrt(g/H) > 1 until
     the front first reaches the far wall (x >= Lx - spacing). Pass: 1.40 <= v/sqrt(gH) <= 1.72 (1.56 +/- 10 %).
  2. Sensor 1 first impact peak: arrival = first sample with p_s1 > 500 Pa (5 mb); peak = max p_s1 over
     [arrival, arrival + 0.5 sqrt(H/g)] (t* window of 0.5), raw samples at the probe rate (>= 20 kHz).
     Pass: 75.06 <= peak <= 130.98 mb. Secondary (reported, gated separately): sensor 3, 39.79-49.62 mb.
     Information only: the same peaks after a 1 ms moving mean (the raw SPH signal carries acoustic noise).
Usage: compare.py <record.json> [<record.json> ...]  -> comparison.json, front_and_pressure.png (in this folder)
"""
import csv, json, math, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONT_REF, FRONT_TOL = 1.56, (1.40, 1.72)
S1_BAND_MB, S3_BAND_MB = (75.06, 130.98), (39.79, 49.62)


def load(record_path):
    if str(record_path).startswith("partial:"):
        # A run that stopped with an error writes no record: partial:<case.json>:<probes.csv>[:<code revision>].
        _, case_p, csv_p, *rev = str(record_path).split(":")
        case = json.loads((HERE.parents[2] / case_p).read_text())["dam_break"]
        rows = list(csv.DictReader(open(HERE.parents[2] / csv_p if "/" in csv_p else HERE / csv_p)))
        g, dp, c0, prm = case["wcsph"]["gravity_m_s2"], case["spacing_m"], case["sound_speed_m_s"], case["wcsph"]
        dt = float(rows[1]["t_s"]) - float(rows[0]["t_s"])
        rec = {"code_revision": rev[0] if rev else "unknown", "partial": True,
               "dam_break": {"probe_output": {"rate_hz": 1.0 / dt}}}
        return rec, case, rows
    rec = json.loads(Path(record_path).read_text())
    db = rec["dam_break"]
    case = rec["case"]
    csv_path = Path(db["probe_output"]["path"])
    if not csv_path.is_absolute():
        csv_path = HERE.parents[2] / csv_path
    rows = list(csv.DictReader(open(csv_path)))
    return rec, case, rows


def col(rows, name):
    return [float(r[name]) if r[name] != "" else None for r in rows]


def linfit(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    res = [y - (my + b * (x - mx)) for x, y in zip(xs, ys)]
    return b, my - b * mx, math.sqrt(sum(r * r for r in res) / max(n - 2, 1))


def moving_mean(t, v, width):
    out, j, s = [], 0, 0.0
    q = []
    for i, (ti, vi) in enumerate(zip(t, v)):
        q.append((ti, vi)); s += vi
        while q[0][0] < ti - width:
            s -= q.pop(0)[1]
        out.append(s / len(q))
    return out


def impact(t, p, h, g):
    arr = next((i for i, v in enumerate(p) if v is not None and v > 500.0), None)
    if arr is None:
        return None
    t_end = t[arr] + 0.5 * math.sqrt(h / g)
    idx = [i for i in range(arr, len(t)) if t[i] <= t_end and p[i] is not None]
    k = max(idx, key=lambda i: p[i])
    tt = [t[i] for i in range(len(t)) if p[i] is not None]
    pp = [p[i] for i in range(len(t)) if p[i] is not None]
    sm = moving_mean(tt, pp, 1e-3)
    sm_peak = max(v for ti, v in zip(tt, sm) if t[arr] <= ti <= t_end)
    return {"arrival_s": t[arr], "arrival_t_star": t[arr] * math.sqrt(g / h), "peak_pa": p[k], "peak_mb": p[k] / 100.0,
            "peak_time_s": t[k], "peak_t_star": t[k] * math.sqrt(g / h), "peak_1ms_mean_mb": sm_peak / 100.0}


def analyse(path):
    rec, case, rows = load(path)
    g, h = case["wcsph"]["gravity_m_s2"], case["column_m"][1]
    lx, dp = case["tank_size_m"][0], case["spacing_m"]
    ts = math.sqrt(g / h)
    t = col(rows, "t_s")
    xf = col(rows, "front_x_m")
    reach = next((i for i, x in enumerate(xf) if x is not None and x >= lx - dp), len(t))
    sel = [i for i in range(reach) if t[i] * ts > 1.0 and xf[i] is not None]
    slope, icpt, rms = linfit([t[i] for i in sel], [xf[i] for i in sel])
    v = slope / math.sqrt(g * h)
    s1 = impact(t, col(rows, "p_s1_pa"), h, g)
    end_t_star = t[-1] * ts
    s3 = impact(t, col(rows, "p_s3_pa"), h, g)
    inb = lambda x, b: x is not None and b[0] <= x <= b[1]
    res = {
        "partial_run_stopped_with_error": bool(rec.get("partial")),
        "record": str(path) if str(path).startswith("partial:") else str(Path(path).resolve().relative_to(HERE.parents[2])) if Path(path).resolve().is_relative_to(HERE.parents[2]) else str(path),
        "code_revision": rec["code_revision"],
        "scheme": {k: case["wcsph"].get(k, "default") for k in ("riemann_dissipation_limiter", "density_diffusion_delta", "particle_shifting", "speed_guard_fraction", "wall_pressure", "wall_pressure_non_negative", "tensile_pressure_floor_pa", "viscosity_form", "wall_velocity", "precision")},
        "spacing_m": dp, "sound_speed_m_s": case["sound_speed_m_s"],
        "probe_rate_hz": rec["dam_break"]["probe_output"]["rate_hz"],
        "front": {"v_over_sqrt_gH": v, "fit_t_star": [t[sel[0]] * ts, t[sel[-1]] * ts], "samples": len(sel), "fit_rms_m": rms,
                  "far_wall_t_star": t[reach] * ts if reach < len(t) else None,
                  "reference": FRONT_REF, "tolerance": FRONT_TOL, "pass": inb(v, FRONT_TOL),
                  "rel_error": v / FRONT_REF - 1.0},
        "end_t_star": end_t_star, "end_s": t[-1], "full_window_reached": t[-1] >= case["wcsph"]["end_time_s"] - 1e-9,
        "sensor1": dict(s1 or {}, band_mb=S1_BAND_MB, reference_median_mb=91.44, **{"pass": inb(s1 and s1["peak_mb"], S1_BAND_MB)}),
        "sensor3": dict(s3 or {}, band_mb=S3_BAND_MB, **{"pass": inb(s3 and s3["peak_mb"], S3_BAND_MB)}),
    }
    res["primary_pass"] = res["front"]["pass"] and res["sensor1"]["pass"]
    return res, (t, xf, col(rows, "p_s1_pa"), g, h, lx)


def main(paths):
    results, series = [], []
    for p in paths:
        r, s = analyse(p)
        name = Path(p.split(':')[2]).stem.replace('_probes', '') + ' (stopped)' if p.startswith('partial:') else Path(p).stem
        results.append(r); series.append((name, s))
    out = {"basis": "metric and tolerances: validation/data/dam_break/README.md (LLM-built proposal, operator-accepted 2026-12-11); "
                    "analysis LLM-built (R24/A1, M1-017; rules from M1-012); Lobovsky et al. 2014 Tables 1-2 (H = 300 mm, 100 repetitions)",
           "runs": results}
    (HERE / "comparison.json").write_text(json.dumps(out, indent=2) + "\n")
    try:
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib missing: no plot"); return
    fig, (a1, a2, a3) = plt.subplots(1, 3, figsize=(17, 4.5))
    for (name, (t, xf, p1, g, h, lx)), r in zip(series, results):
        ts = math.sqrt(g / h)
        a1.plot([ti * ts for ti, x in zip(t, xf) if x is not None], [x / h for x in xf if x is not None],
                label=f"{name}: v/√gH = {r['front']['v_over_sqrt_gH']:.3f}")
        a2.plot([ti * ts for ti, v in zip(t, p1) if v is not None], [v / 100 for v in p1 if v is not None], lw=0.6,
                label=f"{name}: peak {r['sensor1'].get('peak_mb', float('nan')):.1f} mb")
        a3.plot([ti * ts for ti, v in zip(t, p1) if v is not None], [v / 100 for v in p1 if v is not None], lw=0.4, label=f"{name}: ends t* {r['end_t_star']:.2f}")
    t0, x0 = 1.0, None
    k0 = next((k for k, r in enumerate(results) if r["front"]["far_wall_t_star"] is not None), 0)
    (name, (t, xf, *_)) = series[k0]
    g, h = series[k0][1][3], series[k0][1][4]
    ts = math.sqrt(g / h)
    i1 = min(range(len(t)), key=lambda i: abs(t[i] * ts - 1.0))
    x0 = xf[i1] / h
    for v, ls in ((FRONT_REF, "--"), (FRONT_TOL[0], ":"), (FRONT_TOL[1], ":")):
        a1.plot([1.0, 3.5], [x0, x0 + v * 2.5], "k" + ls, lw=0.8)
    a1.text(2.2, 2.3, f"black: reference slope 1.56 ±10 % (Lobovský Table 1),\nanchored at {name} at t* = 1", fontsize=7)
    a1.axhline(lx / h, color="grey", lw=0.5)
    a1.set_xlabel("t* = t √(g/H)"); a1.set_ylabel("front x / H (from the left wall)"); a1.legend(fontsize=7); a1.set_xlim(0, 4)
    a2.axhspan(*S1_BAND_MB, color="tab:green", alpha=0.15, label="Lobovský sensor 1, 2.5-97.5 % band")
    a2.axhline(91.44, color="tab:green", lw=0.8)
    a2.set_xlabel("t* = t √(g/H)"); a2.set_ylabel("sensor 1 pressure [mb]"); a2.set_xlim(2.5, 3.0); a2.legend(fontsize=7)
    a3.axhspan(*S1_BAND_MB, color="tab:green", alpha=0.15); a3.set_ylim(-200, 600)
    a3.set_xlabel("t* = t √(g/H)"); a3.set_ylabel("sensor 1 pressure [mb], whole run"); a3.legend(fontsize=7)
    fig.suptitle("M1-017 Lobovský H = 300 mm, quasi-2-D WCSPH (LLM-built analysis)", fontsize=10)
    fig.tight_layout(); fig.savefig(HERE / "front_and_pressure.png", dpi=110)


if __name__ == "__main__":
    main(sys.argv[1:])
