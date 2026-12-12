#!/usr/bin/env python3
"""M1-026: sensor-1 pressure impulse of the committed M1-021 histories -> summary.json. LLM-built (R25/A9). Rules: DEFINITIONS.md.

Usage: score.py          score the histories
       score.py --check  synthetic pulses with known answers, no history read
"""
import csv, gzip, json, math, statistics as st, sys
from pathlib import Path
import numpy as np
from scipy import stats

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "M1-021"
PEAK_WINDOW, FIXED = 0.5 * math.sqrt(0.3 / 9.81), 0.088
PROBES = {"line": "p_s1_pa", "area": "pa_s1_pa"}
PEAK_MEDIAN, PEAK_BAND = 91.44, (75.06, 130.98)


def integral(t, p, a, b):
    """Trapezoid over [a, b] in mb s; a before the first sample is not allowed, b past the last is the caller's check."""
    assert t[0] <= a < b
    k = (t > a) & (t < b)
    x = np.concatenate(([a], t[k], [b]))
    return float(np.trapezoid(np.interp(x, t, p), x)) / 100


def cross(t, p, i, level):
    """Time at which p passes level between samples i and i + 1."""
    return float(t[i] + (level - p[i]) / (p[i + 1] - p[i]) * (t[i + 1] - t[i]))


def definition_a(t, p, filled, raw, arr, outermost=False):
    """None if the record ends before t_down or before t_peak + st."""
    w = np.flatnonzero((t >= arr) & (t <= arr + PEAK_WINDOW))
    k = int(w[np.argmax(p[w])])
    half = p[k] / 2
    above = p >= half
    up = [i for i in range(k) if not above[i] and above[i + 1]]
    down = [i for i in range(k, int(w[-1])) if above[i] and not above[i + 1]]
    if not down:
        return None
    rt = 2 * (t[k] - cross(t, p, up[0 if outermost else -1], half))
    sd = 2 * (cross(t, p, down[-1 if outermost else 0], half) - t[k])
    a, b = t[k] - rt, t[k] + sd
    if b > t[-1] or a < t[0]:
        return None
    return {"impulse": integral(t, p, a, b), "rt_ms": 1e3 * rt, "st_ms": 1e3 * sd, "triangular": p[k] / 100 * (rt + sd) / 2,
            "peak_mb": p[k] / 100, "down_crossings": len(down), "starts_after_arrival_ms": 1e3 * (a - arr),
            **variants(t, p, filled, raw, a, b)}


def variants(t, p, filled, raw, a, b):
    k = (t >= a) & (t <= b)
    return {"impulse_gap_filled": integral(t, filled, a, b), "impulse_positive_part": integral(t, np.maximum(p, 0), a, b),
            "empty_samples": int(np.isnan(raw[k]).sum())}


def score(t, raw, arr):
    """raw: the probe's samples with NaN where it found no fluid."""
    empty = np.isnan(raw)
    p = np.where(empty, 0.0, raw)
    after = t >= t[~empty][0]  # fill gaps between wet samples only
    filled = np.where(empty & after, np.interp(t, t[~empty], raw[~empty]), p)
    out = {"a": definition_a(t, p, filled, raw, arr), "a_outermost": definition_a(t, p, filled, raw, arr, True), "b": None}
    if t[-1] >= arr + FIXED:
        out["b"] = {"impulse": integral(t, p, arr, arr + FIXED), **variants(t, p, filled, raw, arr, arr + FIXED)}
    return out


def spread(v):
    return {"n": len(v), "min": min(v), "median": st.median(v), "mean": st.fmean(v), "sd": st.stdev(v) if len(v) > 1 else None, "max": max(v)} if v else {"n": 0}


def welch(x, y):
    ci = stats.ttest_ind(y, x, equal_var=False).confidence_interval(0.95)
    return {"n": [len(x), len(y)], "ratio_of_means": st.fmean(y) / st.fmean(x), "difference": st.fmean(y) - st.fmean(x),
            "welch_95": [float(ci.low), float(ci.high)], "resolved": bool(ci.low > 0 or ci.high < 0)}


def rounded(o):
    if isinstance(o, dict):
        return {k: rounded(v) for k, v in o.items()}
    if isinstance(o, list):
        return [rounded(v) for v in o]
    return float(f"{o:.5g}") if isinstance(o, float) else o


def load(run):
    with gzip.open(SRC / "histories" / (run.replace("/", "__") + "_s1.csv.gz"), "rt") as f:
        rows = list(csv.DictReader(f))
    t = np.array([float(r["t_s"]) for r in rows])
    return t, {n: np.array([float(r[c]) if r[c] else np.nan for r in rows]) for n, c in PROBES.items()}


def main():
    src = json.loads((SRC / "summary.json").read_text())
    ref = json.loads((HERE / "reference.json").read_text())["impulse"]
    info = {e["run"]: e for e in src["runs"]}
    runs, ensembles = [], {}
    for g, ens in src["ensembles"].items():
        for m in ens["members"]:
            t, probes = load(m)
            arr = float(t[np.flatnonzero(np.nan_to_num(probes["line"]) > 500)[0]])
            assert abs(arr - info[m]["arrival_s"]) < 1e-9
            e = {"run": m, "ensemble": g, "stopped": info[m]["stopped"], "arrival_s": info[m]["arrival_s"],
                 "recorded_after_arrival_ms": 1e3 * (t[-1] - arr)}
            for n, raw in probes.items():
                e[n] = {"peak_mb": info[m][n]["mb"], **score(t, raw, arr)}
                assert e[n]["a"] is None or abs(e[n]["a"]["peak_mb"] - e[n]["peak_mb"]) < 1e-6
            runs.append(e)
        es = [e for e in runs if e["ensemble"] == g]
        full = [e for e in es if e["line"]["b"]]
        out = ensembles[g] = {"runs": len(es), "stopped": sum(e["stopped"] for e in es), "full_window": len(full)}
        for n in PROBES:
            o = out[n] = {}
            ok = [e[n] for e in full if e[n]["a"]]
            outer = [e[n]["a_outermost"] for e in full if e[n]["a_outermost"]]
            o["a_mb_s"], o["b_mb_s"] = spread([e["a"]["impulse"] for e in ok]), spread([e[n]["b"]["impulse"] for e in full])
            for k in ("a_mb_s", "b_mb_s"):
                v = [e["a"]["impulse"] for e in ok] if k[0] == "a" else [e[n]["b"]["impulse"] for e in full]
                o[k]["median_over_5.15"] = o[k]["median"] / 5.15
                o[k]["in_range"] = sum(ref["p2_5"] <= x <= ref["p97_5"] for x in v)
            o["peak_mb_same_runs"] = spread([e[n]["peak_mb"] for e in full])
            o["peak_mb_same_runs"]["median_over_91.44"] = o["peak_mb_same_runs"]["median"] / PEAK_MEDIAN
            o["peak_mb_same_runs"]["in_band"] = sum(PEAK_BAND[0] <= e[n]["peak_mb"] <= PEAK_BAND[1] for e in full)
            o["rt_ms"], o["st_ms"] = spread([e["a"]["rt_ms"] for e in ok]), spread([e["a"]["st_ms"] for e in ok])
            o["triangular_mb_s"] = spread([e["a"]["triangular"] for e in ok])
            o["sensitivity"] = {"a_outermost_mb_s": spread([e["impulse"] for e in outer]), "a_outermost_st_ms": spread([e["st_ms"] for e in outer])}
            for k in ("impulse_gap_filled", "impulse_positive_part"):
                o["sensitivity"]["a_" + k] = spread([e["a"][k] for e in ok])
                o["sensitivity"]["b_" + k] = spread([e[n]["b"][k] for e in full])
            part = [e[n]["a"]["impulse"] for e in es if not e["line"]["b"] and e[n]["a"]]
            o["a_stopped_runs_mb_s"] = {**spread(part), "stopped_without_a": out["runs"] - len(full) - len(part)}
    dep = {}
    for name, x, y in (("spacing 5 to 3.33 mm, c0 50", "dp5_c50", "dp333_c50"), ("c0 50 to 80 m/s, 5 mm", "dp5_c50", "dp5_c80")):
        pick = {"peak": lambda e, n: e[n]["peak_mb"], "a": lambda e, n: e[n]["a"] and e[n]["a"]["impulse"], "b": lambda e, n: e[n]["b"]["impulse"]}
        dep[name] = {n: {q: welch(*[[v for e in runs if e["ensemble"] == g and e["line"]["b"] and (v := fn(e, n)) is not None] for g in (x, y)])
                         for q, fn in pick.items()} for n in PROBES}
    s = {"basis": "LLM-built (R25/A9, M1-026); definitions in DEFINITIONS.md; impulses in mb s; examined after the raw peak had failed; not the accepted metric",
         "reference_mb_s": {"median_text": 5.15, "range_fig24": [ref["p2_5"], ref["p97_5"]], "triangular_median_text": 4.04, "rt_ms": 3.0, "st_ms": 85.0, "tests": 100},
         "ensembles": ensembles, "dependence": dep, "runs": runs}
    (HERE / "summary.json").write_text(json.dumps(rounded(s), indent=1) + "\n")
    for e in runs:
        print(e["run"], *(f'{n}: a {e[n]["a"]["impulse"]:.2f} rt {e[n]["a"]["rt_ms"]:.2f} st {e[n]["a"]["st_ms"]:.2f} ' if e[n]["a"] else f"{n}: a - " for n in PROBES),
              *(f'b {e[n]["b"]["impulse"]:.2f}' if e[n]["b"] else "b -" for n in PROBES))


def check():
    t = np.arange(0, 0.2, 2e-5)
    tri = np.interp(t, [0.05, 0.053, 0.138], [0, 9144.0, 0])
    arr = float(t[tri > 500][0])
    r = score(t, tri, arr)
    close = lambda x, y, tol=1e-3: abs(x - y) <= tol * abs(y) or sys.exit(f"check failed: {x} != {y}")
    close(r["a"]["rt_ms"], 3); close(r["a"]["st_ms"], 85); close(r["a"]["impulse"], 91.44 * 0.044); close(r["a"]["triangular"], 91.44 * 0.044)
    close(r["b"]["impulse"], 91.44 * 0.044, 2e-3)
    wet = tri.copy(); wet[(t > 0.08) & (t < 0.09)] = np.nan  # a gap counts as zero; the fill restores the line
    r = score(t, np.where(t < 0.0499, np.nan, wet), arr)
    close(r["b"]["impulse_gap_filled"], 91.44 * 0.044, 2e-3)
    close(r["b"]["impulse"], 91.44 * 0.044 - 0.01 * float(np.interp(0.085, t, tri)) / 100, 5e-3)
    osc = np.interp(t, [0.05, 0.051, 0.052, 0.053, 0.054], [0, 1000, 0, 800, 0]) * 10.0  # two pulses: the nearest crossings belong to the first
    r = score(t, osc, 0.05 + 2e-4)
    close(r["a"]["st_ms"], 1, 2e-2); close(r["a_outermost"]["st_ms"], 2 * 2.375, 2e-2); assert r["a"]["down_crossings"] == 2
    assert score(t[t < 0.07], tri[t < 0.07], arr)["a"] is None and score(t[t < 0.1], tri[t < 0.1], arr)["a"] is None
    assert score(t[t < 0.1], tri[t < 0.1], arr)["b"] is None
    print("check passed")


if __name__ == "__main__":
    check() if "--check" in sys.argv else main()
