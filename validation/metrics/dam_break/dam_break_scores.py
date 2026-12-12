#!/usr/bin/env python3
"""Scores of decision 0012 for dam-break probe histories (Lobovsky 2014, H = 300 mm, sensor 1). LLM-built (M1-031). Rules: DEFINITIONS.md.

Usage: dam_break_scores.py HISTORY --spacing M --c0 M_S [--line COL] [--area COL]   one history (.csv or .csv.gz) -> JSON on stdout
       dam_break_scores.py --manifest MANIFEST.json --out SUMMARY.json               run sets, read one history at a time (format: README.md)
       dam_break_scores.py --check                                                   synthetic histories with known answers
"""
import argparse, csv, gzip, importlib.util, json, math, statistics as st
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
RUNS = ROOT / "validation" / "runs"


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


m12 = module("m1012_compare", RUNS / "M1-012" / "compare.py")  # front fit, bands
m26 = module("m1026_score", RUNS / "M1-026" / "score.py")  # impulses, in Pa and s
m27 = module("m1027_compare", RUNS / "M1-027" / "compare.py")  # Fig. 20 curves, in mb and ms after arrival

G, H, LX, RHO = 9.81, 0.3, 1.61, 997.0
TS, U = math.sqrt(G / H), 1.56 * math.sqrt(G * H)
NO_FRONT_T_STAR = 5.0
FRONT_BAND, PEAK_BAND, WINDOW = m12.FRONT_TOL, m12.S1_BAND_MB, m26.PEAK_WINDOW
_ref = json.loads((RUNS / "M1-026" / "reference.json").read_text())["impulse"]
IMPULSE_BAND = (_ref["p2_5"], _ref["p97_5"])
SPAN, LATER, SETTLED = 88.0, (10.0, 88.0), (30.0, 88.0)
LATER_BAND = tuple(m27.med_integral(*LATER, c) / m27.med_integral(*LATER) for c in (m27.CLO, m27.CHI))
ENVELOPE = tuple(m27.med_integral(0, SPAN, c) for c in (m27.CLO, m27.CHI))
WIDTHS_MS = (0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20)
SCORES = ("front", "impulse", "area_peak", "later")


def inside(v, band):
    return band[0] <= v <= band[1]


def word(ok):
    return "pass" if ok else "fail"


def skip(why, **kw):
    return {"verdict": "not scored", "reason": why, **kw}


def read(path, columns):
    """Named columns as float arrays, NaN where empty."""
    with (gzip.open if str(path).endswith(".gz") else open)(path, "rt") as f:
        r = csv.reader(f)
        at = [(c, i) for i, c in enumerate(next(r)) if c in columns]
        if missing := set(columns) - {c for c, _ in at}:
            raise SystemExit(f"{path}: no column {sorted(missing)}")
        rows = [[float(row[i]) if row[i] else math.nan for _, i in at] for row in r]
    return dict(zip([c for c, _ in at], np.array(rows).T))


def front(t, x, reach):
    ok = ~np.isnan(x)
    t, x = t[ok], x[ok]
    if not len(t) or t[0] * TS > 1:
        return skip("history starts after t* = 1")
    hit = np.flatnonzero(x >= reach)
    k = t * TS > 1
    if len(hit):
        k &= np.arange(len(t)) < hit[0]
    if k.sum() < 3:
        return skip("too few samples after t* = 1")
    v = m12.linfit(t[k].tolist(), x[k].tolist())[0] / math.sqrt(G * H)
    if not len(hit) and t[-1] * TS < NO_FRONT_T_STAR:
        return skip("record ends before the front reaches the wall", partial_speed=v)
    return {"verdict": word(inside(v, FRONT_BAND)), "speed": v, "reached_wall": bool(len(hit)), "source": "fitted"}


def recorded_front(r):
    if not r["reached_wall"]:
        return skip("record ends before the front reaches the wall", partial_speed=r["speed"])
    return {"verdict": word(inside(r["speed"], FRONT_BAND)), "speed": r["speed"], "reached_wall": True, "source": "recorded, " + r["source"]}


def pressure(t, raw, arr, is_area):
    """Scores 2-4 of one probe; raw in Pa with NaN where the probe found no fluid."""
    s = m26.score(t, raw, arr)
    x = 1e3 * (t - arr)
    k = x >= 0
    x, r, p = x[k], raw[k] / 100, np.nan_to_num(raw[k]) / 100
    w = x <= 1e3 * WINDOW
    complete = x[-1] >= 1e3 * WINDOW - 0.1  # M1-021's tolerance, 0.1 ms
    peak = float(p[w].max())
    out = {"raw_peak_mb": peak, "peak_window_complete": bool(complete),
           "peak_mb_by_mean_width_ms": {f"{d:g}": float(m27.smooth(x, p, d)[w].max()) for d in WIDTHS_MS}}
    if not is_area:
        out["area_peak"] = skip("no sensor-area probe")
    elif complete or peak > PEAK_BAND[1]:
        out["area_peak"] = {"verdict": word(inside(peak, PEAK_BAND)), "mb": peak, "lower_bound": not complete}
    else:
        out["area_peak"] = skip("record stops inside the peak window", mb=peak, lower_bound=True)
    a = s["a"] and {"a_mb_s": s["a"]["impulse"], "a_in_range": inside(s["a"]["impulse"], IMPULSE_BAND), "rt_ms": s["a"]["rt_ms"], "st_ms": s["a"]["st_ms"]} or {}
    if not s["b"]:
        out["impulse"], out["later"] = skip("record ends before 88 ms", **a), skip("record ends before 88 ms")
        return out
    if not a:
        out["impulse"] = skip("(a) not defined: no half-peak crossing inside the record", b_mb_s=s["b"]["impulse"])
    else:
        b = s["b"]["impulse"]
        out["impulse"] = {"verdict": word(a["a_in_range"] and inside(b, IMPULSE_BAND)), **a, "b_mb_s": b, "b_in_range": inside(b, IMPULSE_BAND), "b_in_fig20_envelope": inside(b, ENVELOPE)}
    q, q30 = (m27.window(x, p, r, *ab, False) for ab in (LATER, SETTLED))
    v = q["mean_over_measured_median"]
    out["later"] = {"verdict": word(inside(v, LATER_BAND)), "mean_over_measured_median": v, "share_inside_band": q["inside"], "from_30ms": q30["mean_over_measured_median"]}
    if a:
        out["impulse"]["cancellation"] = a["a_in_range"] and "fail" in (out["impulse"]["verdict"], out["later"]["verdict"])
    return out


def agree(v):
    return v[0] if len(set(v)) == 1 else "undecided by gauge distance"


def overall(v):
    return "fail" if "fail" in v else "pass" if set(v) == {"pass"} else "not decided"


def score_run(t, probes, c0, front_score):
    """probes: label -> Pa. Labels "line" and "area", or point gauges under any other label."""
    first = {n: t[np.flatnonzero(np.nan_to_num(p) > 500)[:1]] for n, p in probes.items()}
    use = [first["line"]] if "line" in first else list(first.values())
    out = {"front": front_score, "last_sample_s": float(t[-1])}
    if not all(len(a) for a in use):
        out.update(arrival_s=None, probe=None, **{k: skip("no impact in the record") for k in SCORES[1:]})
    else:
        arr = float(st.median(float(a[0]) for a in use))
        per = out["probes"] = {n: pressure(t, p, arr, n == "area") for n, p in probes.items()}
        for p in per.values():
            p["raw_peak_over_91.44"] = p["raw_peak_mb"] / m26.PEAK_MEDIAN
            p["raw_peak_over_rho_c0_U"] = 100 * p["raw_peak_mb"] / (RHO * c0 * U)
        out["arrival_s"], out["recorded_after_arrival_ms"] = arr, 1e3 * (float(t[-1]) - arr)
        out["probe"] = next((n for n in ("area", "line") if n in per), None)
        for k in SCORES[1:]:
            out[k] = per[out["probe"]][k] if out["probe"] else {"verdict": agree([p[k]["verdict"] for p in per.values()])}
            if not out["probe"] and out[k]["verdict"] == "not scored":
                out[k]["reason"] = next(iter(per.values()))[k]["reason"]
    out["verdict"] = overall([out[k]["verdict"] for k in SCORES])
    return out


def spread(v):
    return {"n": len(v), "min": min(v), "median": st.median(v), "max": max(v)} if v else {"n": 0}


def counted(v, band):
    return {**spread(v), "inside": sum(inside(x, band) for x in v)} if v else {"n": 0}


def score_set(runs):
    """Medians over the scored runs of one setting."""
    def probe_set(n):
        P = [r["probes"][n] for r in runs if n in r.get("probes", {})]
        done = lambda k: [p[k] for p in P if p[k]["verdict"] in ("pass", "fail")]
        o = {"impulse_a_mb_s": counted([p["a_mb_s"] for p in done("impulse")], IMPULSE_BAND), "impulse_b_mb_s": counted([p["b_mb_s"] for p in done("impulse")], IMPULSE_BAND),
             "impulse_b_inside_fig20_envelope": sum(p["b_in_fig20_envelope"] for p in done("impulse")),
             "later_mean_over_measured_median": counted([p["mean_over_measured_median"] for p in done("later")], LATER_BAND),
             "later_share_inside_band": spread([p["share_inside_band"] for p in done("later")]), "later_from_30ms": spread([p["from_30ms"] for p in done("later")]),
             "raw_peak_mb_complete_window": spread([p["raw_peak_mb"] for p in P if p["peak_window_complete"]]),
             "raw_peak_mb_lower_bounds": spread([p["raw_peak_mb"] for p in P if not p["peak_window_complete"]]),
             "raw_peak_over_rho_c0_U": spread([p["raw_peak_over_rho_c0_U"] for p in P if p["peak_window_complete"]]),
             "peak_mb_by_mean_width_ms": {f"{d:g}": spread([p["peak_mb_by_mean_width_ms"][f"{d:g}"] for p in P if p["peak_window_complete"]]) for d in WIDTHS_MS}}
        v = {"impulse": skip("no run covers it"), "later": skip("no run covers it"), "area_peak": skip("no run covers it") if n == "area" else skip("no sensor-area probe")}
        if o["impulse_a_mb_s"]["n"]:
            v["impulse"] = {"verdict": word(inside(o["impulse_a_mb_s"]["median"], IMPULSE_BAND) and inside(o["impulse_b_mb_s"]["median"], IMPULSE_BAND)), "n": o["impulse_a_mb_s"]["n"]}
        if o["later_mean_over_measured_median"]["n"]:
            v["later"] = {"verdict": word(inside(o["later_mean_over_measured_median"]["median"], LATER_BAND)), "n": o["later_mean_over_measured_median"]["n"]}
        if o["impulse_a_mb_s"]["n"]:
            v["impulse"]["cancellation"] = inside(o["impulse_a_mb_s"]["median"], IMPULSE_BAND) and "fail" in (v["impulse"]["verdict"], v["later"]["verdict"])
        if n == "area":
            full, low = o["raw_peak_mb_complete_window"], o["raw_peak_mb_lower_bounds"]
            if full["n"]:
                v["area_peak"] = {"verdict": word(inside(full["median"], PEAK_BAND)), "n": full["n"], "lower_bounds_above_band": sum(p["area_peak"]["verdict"] == "fail" for p in P if not p["peak_window_complete"])}
            elif low["n"] and low["median"] > PEAK_BAND[1]:
                v["area_peak"] = {"verdict": "fail", "n": low["n"], "lower_bounds_only": True}
        return {**o, "verdicts": v}

    labels = list(dict.fromkeys(n for r in runs for n in r.get("probes", {})))
    speeds = [r["front"]["speed"] for r in runs if "speed" in r["front"]]
    out = {"runs": len(runs), "stopped": sum(r["stopped"] for r in runs), "reached_impact": sum(r["arrival_s"] is not None for r in runs),
           "cover_88ms": sum(r.get("recorded_after_arrival_ms", 0) >= SPAN for r in runs), "front_speed": counted(speeds, FRONT_BAND), "probes": {n: probe_set(n) for n in labels}}
    v = {"front": {"verdict": word(inside(st.median(speeds), FRONT_BAND)), "n": len(speeds)} if speeds else skip("no run covers it")}
    chosen = next((n for n in ("area", "line") if n in labels), None)
    for k in SCORES[1:]:
        if chosen:
            v[k] = out["probes"][chosen]["verdicts"][k]
        elif labels:
            each = [out["probes"][n]["verdicts"][k] for n in labels]
            v[k] = {**{z: y for z, y in each[0].items() if z in ("n", "reason")}, "verdict": agree([e["verdict"] for e in each])}
        else:
            v[k] = skip("no impact in any record")
    for e in v.values():
        if e.get("n", 3) < 3:
            e["n_below_3"] = True
    out["probe_for_verdicts"], out["scores"] = chosen or ("all gauges must agree" if labels else None), v
    total = overall([e["verdict"] for e in v.values()])
    out["verdict"] = "not decided" if total == "pass" and out["stopped"] else total
    return out


def load_run(r, s, base):
    h = base / r["history"]
    probes = r.get("probes", s.get("probes", {"line": "p_s1_pa"}))
    own_front = "recorded_front" not in r and "front_history" not in r
    d = read(h, ["t_s", *probes.values()] + (["front_x_m"] if own_front else []))
    if "recorded_front" in r:
        f = recorded_front(r["recorded_front"])
    else:
        q = d if own_front else read(base / r["front_history"], ["t_s", "front_x_m"])
        f = front(q["t_s"], q["front_x_m"], LX - s.get("reach_gap_spacings", 1) * s["spacing_m"] - 1e-9)
    return {"run": r["run"], "history": r["history"], "stopped": r["stopped"], **score_run(d["t_s"], {n: d[c] for n, c in probes.items()}, s["c0_m_s"], f)}


def manifest(path, out):
    m = json.loads(Path(path).read_text())
    sets = []
    for s in m["sets"]:
        runs = [load_run(r, s, ROOT) for r in s["runs"]]
        sets.append({**{k: s[k] for k in ("name", "item", "scheme", "spacing_m", "c0_m_s")}, **score_set(runs), "per_run": runs})
    res = {"basis": "LLM-built (M1-031); rules: validation/metrics/dam_break/DEFINITIONS.md; reference: Lobovsky et al. 2014, H = 300 mm, sensor 1, 100 tests",
           "bands": {"front_speed": FRONT_BAND, "impulse_mb_s": IMPULSE_BAND, "impulse_b_fig20_envelope_mb_s": ENVELOPE, "area_peak_mb": PEAK_BAND, "later_mean_over_measured_median": LATER_BAND},
           "sets": sets}
    Path(out).write_text(json.dumps(m26.rounded(json.loads(json.dumps(res))), indent=1) + "\n")
    for s in sets:
        print(f"{s['item']} {s['name']}: {s['runs']} runs, {s['stopped']} stopped ->", ", ".join(f"{k} {v['verdict']}" for k, v in s["scores"].items()), "=>", s["verdict"])


def check():
    dt = 2e-5
    t = np.arange(0, 0.56, dt)
    arr = 0.43
    ms = 1e3 * (t - arr)
    x = np.where(t * TS < 1, 0.6, 0.6 + 1.56 * math.sqrt(G * H) * (t - 1 / TS))
    x = np.where(ms >= 0, np.maximum(x, LX), np.minimum(x, LX - 0.02))
    med = m27.curve(m27.CMED, ms)
    # A paper-like test: rise 3 ms to the measured median peak, then the measured median curve with its crest lifted.
    good = np.where(ms < 0, 0, np.maximum(med, np.interp(ms, [0, 1.5, 3, 4.5], [5.1, 60, 91.44, 70], right=0))) * 100
    f = front(t, x, LX - 0.005)
    r = score_run(t, {"line": good, "area": good}, 50.0, f)
    assert abs(f["speed"] - 1.56) < 0.03 and r["verdict"] == "pass", r
    assert r["probe"] == "area" and not r["impulse"]["cancellation"]
    # Short high pulse on a level 1.7 times too high: (a) in range by cancellation; no score but the front passes.
    bad = np.where(ms < 0, 0, 1.7 * med + np.interp(ms, [0, 1.5, 3], [5.1, 1300, 0], right=0)) * 100
    q = score_run(t, {"line": bad, "area": bad}, 50.0, f)
    assert q["impulse"]["a_in_range"] and not q["impulse"]["b_in_range"] and q["impulse"]["cancellation"] and q["verdict"] == "fail"
    assert [q[k]["verdict"] for k in SCORES] == ["pass", "fail", "fail", "fail"] and abs(q["later"]["mean_over_measured_median"] - 1.7) < 0.01
    w = q["probes"]["area"]["peak_mb_by_mean_width_ms"]
    assert all(w[f"{a:g}"] >= w[f"{b:g}"] for a, b in zip(WIDTHS_MS, WIDTHS_MS[1:]))
    # Missing parts are not scored, and a missing part never passes.
    k = ms < 40
    c = score_run(t[k], {"line": good[k], "area": good[k]}, 50.0, f)
    assert [c[s]["verdict"] for s in SCORES] == ["pass", "not scored", "not scored", "not scored"] and c["verdict"] == "not decided"
    c = score_run(t[k], {"line": bad[k], "area": bad[k]}, 50.0, f)
    assert c["area_peak"]["verdict"] == "fail" and c["area_peak"]["lower_bound"]
    c = score_run(t, {"line": good}, 50.0, f)
    assert c["area_peak"]["verdict"] == "not scored" and c["impulse"]["verdict"] == "pass" and c["verdict"] == "not decided"
    k = ms < -5
    c = score_run(t[k], {"line": good[k]}, 50.0, front(t[k], x[k], LX - 0.005))
    assert c["arrival_s"] is None and {c[s]["verdict"] for s in SCORES} == {"not scored"}
    assert front(t[ms > -20], x[ms > -20], LX - 0.005)["verdict"] == "not scored"
    slow = np.arange(0, 1.2, 1e-3)
    assert front(slow, 0.6 + 0.5 * slow, LX - 0.005)["verdict"] == "fail" and front(slow[:300], 0.6 + 0.5 * slow[:300], LX - 0.005)["verdict"] == "not scored"
    # Gauges that disagree give no verdict; a set with a stopped run never passes.
    c = score_run(t, {"near": good, "far": bad}, 34.0, f)
    assert c["later"]["verdict"] == "undecided by gauge distance"
    s = score_set([{**r, "stopped": False}] * 3)
    assert s["verdict"] == "pass" and score_set([{**r, "stopped": i == 0} for i in range(3)])["verdict"] == "not decided"
    assert score_set([{**r, "stopped": False}, *[{**q, "stopped": False}] * 2])["verdict"] == "fail"
    print("check passed")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("history", nargs="?")
    p.add_argument("--spacing", type=float); p.add_argument("--c0", type=float)
    p.add_argument("--line", default="p_s1_pa"); p.add_argument("--area", help="column of the 4.2 mm area probe, e.g. pa_s1_pa")
    p.add_argument("--manifest"); p.add_argument("--out"); p.add_argument("--check", action="store_true")
    a = p.parse_args()
    if a.check:
        check()
    elif a.manifest and a.out:
        manifest(a.manifest, a.out)
    elif a.history and a.spacing and a.c0:
        probes = {"line": a.line, **({"area": a.area} if a.area else {})}
        d = read(a.history, ["t_s", "front_x_m", *probes.values()])
        r = score_run(d["t_s"], {n: d[c] for n, c in probes.items()}, a.c0, front(d["t_s"], d["front_x_m"], LX - a.spacing - 1e-9))
        print(json.dumps(m26.rounded(json.loads(json.dumps(r))), indent=1))
    else:
        p.error("give a history with --spacing and --c0, or --manifest with --out, or --check")


if __name__ == "__main__":
    main()
