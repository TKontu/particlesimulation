#!/usr/bin/env python3
"""M1-030: level and oscillation of the wall pressure under a steady jet, by RULES.md (LLM-built).
Usage: analyse.py --check (synthetic histories with known answers) | analyse.py (-> summary.json)"""
import csv, gzip, json, sys
from pathlib import Path
import numpy as np
import ideal

HERE = Path(__file__).resolve().parent
RHO, U0, B, LX = 997.0, 2.8, 0.05, 1.61
T0, T1, BLOCKS = 0.15, 0.30, 3            # steady window
TU0, TU1 = 0.05, 0.20                     # frames for the incoming speed
TOL, STEADY, SPEED_TOL = 0.10, 0.05, 0.01
MB = 100.0
OFF = {"s1": 0.003, "s2": 0.015, "s3": 0.03, "s4": 0.08, "c": 0.0, "u3": 0.003, "u15": 0.015, "d15": 0.015, "u30": 0.03, "d30": 0.03, "u80": 0.08, "d80": 0.08}


def block_means(t, p):
    e = np.linspace(T0, T1, BLOCKS + 1)
    return np.array([p[(t >= a) & (t < b)].mean() for a, b in zip(e[:-1], e[1:])])


def running(t, p, w=0.005):
    c = np.concatenate([[0], np.cumsum(p)])
    i, j = np.searchsorted(t, t - w / 2), np.searchsorted(t, t + w / 2, side="right")
    return (c[j] - c[i]) / (j - i)


def word(r, half):
    lo, hi = r - half, r + half
    if lo >= 1 - TOL and hi <= 1 + TOL: return "right"
    if lo > 1 + TOL: return "high"
    if hi < 1 - TOL: return "low"
    return "undecided"


def incoming(rows):
    t = np.array([float(r["t_s"]) for r in rows])
    g = lambda k: np.array([float(r[k]) for r in rows])
    k = (t > TU0 - 1e-6) & (t < TU1 + 1e-6)
    u, p, m = g("speed_median_m_s")[k], g("p_mean_pa")[k], g("speed2_mean_m2_s2")[k] * g("thickness_m")[k]
    ok = k.sum() >= 2 and np.isfinite(u).all()
    tail = g("tail_x_m")[t < T1 + 1e-6]
    return {"speed_m_s": float(u.mean()), "speed_spread": float(np.ptp(u) / u.mean()), "mean_u2_over_core_u2": float((g("speed2_mean_m2_s2")[k] / u ** 2).mean()),
            "momentum_flux_N_m": float(RHO * m.mean()), "p_mean_mb": float(p.mean() / MB), "p_range_mb": [float(p.min() / MB), float(p.max() / MB)], "frames": int(k.sum()),
            "thickness_mm": float(g("thickness_m")[k].mean() * 1e3), "tail_distance_at_end_mm": float((LX - tail[-1]) * 1e3) if len(tail) else None,
            "steady": bool(ok and np.ptp(u) / u.mean() <= SPEED_TOL and len(tail) and LX - tail[-1] >= 0.35)}


def analyse(t, probes, force, inc, floor, dp):
    """probes: name -> Pa (NaN = empty, counted as zero). Returns the record for one run."""
    ps = 0.5 * RHO * inc["speed_m_s"] ** 2
    H = 2 * B
    k = (t >= T0) & (t < T1)
    out = {"incoming": inc, "stagnation_mb": ps / MB, "reaches_window_end": bool(t[-1] >= T1 - 1e-4), "probes": {}}
    if not out["reaches_window_end"]: return out | {"steady": False, "why": "record ends inside the window"}
    for n, p in probes.items():
        area = n.startswith("pa_")
        name = n.split("_")[1]
        y = OFF[name]
        z = np.where(np.isfinite(p), p, 0.0)
        bm, w, rm = block_means(t, z), z[k], running(t, z)[k]
        mean, half = w.mean(), np.ptp(bm) / 2
        pi = float(ideal.pressure([0.0], [y], H)[0])
        rd = ideal.probe_reading(y, H, dp, floor, 0.0042 if area else None)
        dev = (mean / ps - rd)
        out["probes"][n] = {"offset_mm": y * 1e3, "ideal": pi, "ideal_as_read": rd, "reading_error_mb": (rd - pi) * ps / MB, "mean_mb": mean / MB,
            "block_means_mb": list(bm / MB), "steady": bool(np.abs(bm - mean).max() <= STEADY * ps), "half_range": half / ps,
            "ratio_to_ideal_as_read": mean / (rd * ps), "excess_over_stagnation": dev, "excess_mb": dev * ps / MB, "excess_against_total_head": mean / ps - rd * (1 + inc["p_mean_mb"] * MB / ps), "empty_share": float(1 - np.isfinite(p[k]).mean()),
            "oscillation": {"std_mb": w.std() / MB, "p5_mb": np.percentile(w, 5) / MB, "p95_mb": np.percentile(w, 95) / MB, "std_5ms_mean_mb": rm.std() / MB}}
    f_ref = inc["momentum_flux_N_m"]
    f_nom = RHO * inc["speed_m_s"] ** 2 * (B if floor else 2 * B)
    g = (np.arange(40) + 0.5) * 0.01
    ideal_sum = float(ideal.pressure(np.zeros(40), g, H).sum() * 0.01 * ps * (1 if floor else 2) / f_nom)
    fb = block_means(t, force)
    out["force"] = {"reference_N_m": f_ref, "core_speed_reference_N_m": f_nom, "ideal_by_gauges": ideal_sum, "mean_over_reference": force[k].mean() / f_ref, "half_range": np.ptp(fb) / 2 / f_ref,
                    "ratio_to_ideal_by_gauges": force[k].mean() / f_ref / ideal_sum, "steady": bool(np.abs(fb - force[k].mean()).max() <= STEADY * f_ref)}
    main = "p_s1_pa" if floor else "p_c_pa"
    out["steady"] = bool(inc["steady"] and out["probes"][main]["steady"] and out["force"]["steady"])
    for q in out["probes"].values():
        q["word"] = word(1 + q["excess_over_stagnation"], q["half_range"]) if inc["steady"] and q["steady"] else "no level"
    fq = out["force"]
    fq["word"] = word(fq["ratio_to_ideal_by_gauges"], fq["half_range"]) if inc["steady"] and fq["steady"] else "no level"
    out["main_probe"], out["verdict"] = main, out["probes"][main]["word"] if out["steady"] else "no level"
    return out


def rounded(x):
    if isinstance(x, dict): return {k: rounded(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [rounded(v) for v in x]
    return round(float(x), 4) if isinstance(x, (float, np.floating)) else x


def load(case):
    with gzip.open(HERE / "histories" / f"{case}.csv.gz", "rt") as f: rows = list(csv.reader(f))
    a = np.array([[float(v) if v else np.nan for v in r] for r in rows[1:]])
    return a[:, 0], {n: a[:, i] for i, n in enumerate(rows[0]) if n.startswith("p")}, a[:, rows[0].index("force_N_m")]


def check():
    print("ideal", ideal.check())
    t = np.arange(0, 0.32, 6e-5)
    u = 2.7
    ps = 0.5 * RHO * u * u
    rows = [{"t_s": f"{0.01 * i:.2f}", "speed_median_m_s": u, "speed2_mean_m2_s2": u * u, "thickness_m": B, "p_mean_pa": 0, "tail_x_m": 0.39 + u * 0.01 * i} for i in range(33)]
    inc = incoming(rows)
    assert inc["steady"] and abs(inc["speed_m_s"] - u) < 1e-12
    rd = ideal.probe_reading(0.003, 2 * B, 0.005, True)
    wave = 500 * np.sin(2 * np.pi * 700 * t)
    f_id = analyse(t, {"p_s1_pa": rd * ps + 0 * t}, 0 * t, inc, True, 0.005)["force"]["ideal_by_gauges"] * RHO * u * u * B
    run = lambda p, f=f_id: analyse(t, {"p_s1_pa": p}, f + 0 * t, inc, True, 0.005)
    for e, w in ((0.0, "right"), (0.08, "right"), (0.5, "high"), (-0.3, "low")):
        r = run((rd + e) * ps + wave)
        q = r["probes"]["p_s1_pa"]
        assert r["verdict"] == w and abs(q["excess_over_stagnation"] - e) < 2e-3, (e, r["verdict"], q)
        assert abs(q["oscillation"]["std_mb"] - 500 / 2 ** 0.5 / MB) < 0.05 and q["oscillation"]["std_5ms_mean_mb"] < 0.4
        assert abs(r["force"]["ratio_to_ideal_by_gauges"] - 1) < 1e-9
    assert run((rd + 0.5 * (t - T0) / (T1 - T0)) * ps)["verdict"] == "no level"                      # drifting
    assert run((rd + 0.10 + 0.06 * (t - 0.225) / (T1 - T0)) * ps)["verdict"] == "undecided"          # on the limit
    assert run(rd * ps + 0 * t, f_id * (1 + 0.4 * (t - T0) / (T1 - T0)))["verdict"] == "no level"     # force drifting
    short = t < 0.2
    assert analyse(t[short], {"p_s1_pa": t[short]}, t[short], inc, True, 0.005)["steady"] is False    # stopped run
    slow = [dict(r, speed_median_m_s=u * (1 - 0.1 * i / 33)) for i, r in enumerate(rows)]
    assert not incoming(slow)["steady"]
    print("synthetic checks passed")


if __name__ == "__main__":
    if "--check" in sys.argv: check(); sys.exit()
    inc = {}
    for r in csv.DictReader(open(HERE / "incoming.csv")): inc.setdefault(r["case"], []).append(r)
    runs = json.loads((HERE / "runs.json").read_text())
    res = {}
    for c in sorted(inc):
        res[c] = rounded(analyse(*load(c), incoming(inc[c]), c.startswith("floor"), 0.0025 if "dp25" in c else 0.005)) | {"rc": runs[c]["rc"]}
    (HERE / "summary.json").write_text(json.dumps({"made_by": "LLM-built (R25/A13)", "window_s": [T0, T1], "tolerance": TOL, "runs": res}, indent=1) + "\n")
    for c, r in res.items():
        print(c, r.get("verdict", r.get("why")), "u", r["incoming"]["speed_m_s"], "stag", r["stagnation_mb"], r["incoming"]["steady"])
        for n, q in r["probes"].items():
            print(f"   {n:9s} {q['word']:9s} mean {q['mean_mb']:.1f} mb ratio {q['ratio_to_ideal_as_read']:.3f} excess {q['excess_over_stagnation']:+.3f} +-{q['half_range']:.3f} std {q['oscillation']['std_mb']:.1f} std5 {q['oscillation']['std_5ms_mean_mb']:.1f} empty {q['empty_share']}")
        if "force" in r: print("   force", r["force"])
