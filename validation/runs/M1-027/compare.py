#!/usr/bin/env python3
"""M1-027: the committed M1-021 sensor-1 histories against the Fig. 20 curves -> summary.json. LLM-built (R25/A10). Rules: RULES.md.

Usage: compare.py          compare the histories
       compare.py --check  synthetic histories with known answers, no history read
"""
import json, statistics as st, sys
from pathlib import Path
import numpy as np
from scipy import stats

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "M1-026"))
from score import load, rounded  # noqa: E402  the same reader and rounding as M1-026

REF = json.loads((HERE / "reference.json").read_text())
ARR = REF["arrival_500Pa_ms_from_gate"]
A0 = ARR["median"]
EARLY, LATE = ARR["early_2_5pc_of_tests"] - A0, ARR["late_97_5pc_of_tests"] - A0
HALF_LINE = REF["pixel"]["line_width_px"] / 2 * REF["pixel"]["mb"]
if not (HERE / "fig20_curves.csv").exists():
    sys.exit("fig20_curves.csv is not tracked (M1-075): run validation/data/dam_break/fetch.sh, then read_fig20.py (NOTES.md, Reproduce)")
CT, CLO, CMED, CHI = np.genfromtxt(HERE / "fig20_curves.csv", delimiter=",", skip_header=1, unpack=True)
PARTS = {"0-5": (0, 5), "5-10": (5, 10), "0-10": (0, 10), "10-88": (10, 88)}
BINS = [0, 1, 2, 5, 10, 20, 30, 40, 50, 60, 70, 80, 88]
PROBES = ("line", "area")


def integral(x, p, a, b):
    """mb s over [a, b] in ms."""
    g = np.concatenate(([a], x[(x > a) & (x < b)], [b]))
    return float(np.trapezoid(np.interp(g, x, p), g)) / 1e3


def curve(c, x, shift=0.0):
    return np.interp(x + A0 + shift, CT, c)


def med_integral(a, b, c=CMED):
    return integral(CT - A0, c, a, b)


def smooth(x, p, width=5.0):
    """Centred running mean over width ms on samples from arrival on, cut at both ends."""
    c = np.concatenate(([0.0], np.cumsum(p)))
    i, j = np.searchsorted(x, x - width / 2, "left"), np.searchsorted(x, x + width / 2, "right")
    return (c[j] - c[i]) / (j - i)


def share(x, p, a, b, shift=0.0, widen=0.0):
    k = (x >= a) & (x <= b)
    lo, hi = curve(CLO, x[k], shift) - widen, curve(CHI, x[k], shift) + widen
    above, below = float(np.mean(p[k] > hi)), float(np.mean(p[k] < lo))
    return {"inside": 1 - above - below, "above": above, "below": below}


def window(x, p, raw, a, b, later):
    k = (x >= a) & (x <= b)
    w = {**share(x, p, a, b), "mean_mb": 1e3 * integral(x, p, a, b) / (b - a), "max_mb": float(p[k].max()), "negative": float(np.mean(p[k] < 0)),
         "empty": float(np.mean(np.isnan(raw[k])))}
    w["mean_over_measured_median"] = w["mean_mb"] / (1e3 * med_integral(a, b) / (b - a))
    if later:
        w["smoothed_5ms"] = share(x, smooth(x, p), a, b)
        w["inside_band_widened_by_half_line"] = share(x, p, a, b, widen=HALF_LINE)["inside"]
        w["from_5ms"], w["from_15ms"] = share(x, p, 5, b), share(x, p, 15, b)
    return w


def history(run, arrival_s, probe):
    t, pr = load(run)
    x = 1e3 * (t - arrival_s)
    k = x >= 0
    return x[k], np.nan_to_num(pr[probe][k]) / 100, pr[probe][k]


def one(run, arrival_s):
    """Everything per run; None for a part the record does not cover."""
    out = {}
    for n in PROBES:
        x, p, raw = history(run, arrival_s, n)
        end = float(x[-1])
        o = {"parts": {k: window(x, p, raw, *ab, k == "10-88") if end >= ab[1] else None for k, ab in PARTS.items()},
             "bins": [integral(x, p, a, b) / med_integral(a, b) if end >= b else None for a, b in zip(BINS, BINS[1:])]}
        if end >= 88:
            o["integral_88ms_mb_s"] = integral(x, p, 0, 88)
            gate = 1e3 * arrival_s - A0
            o["later_shifted"] = {k: share(x, p, 10, 88, s) for k, s in (("to_early_tests", EARLY), ("to_late_tests", LATE), ("release_is_gate_signal", gate))}
            o["first_0_10_above_shifted"] = {k: share(x, p, 0, 10, s)["above"] for k, s in (("to_early_tests", EARLY), ("to_late_tests", LATE), ("release_is_gate_signal", gate))}
        out[n] = o
    return out, end


def spread(v):
    return {"n": len(v), "min": min(v), "median": st.median(v), "max": max(v)} if v else {"n": 0}


def welch(x, y):
    """As in M1-026, but defined when the first mean is zero (no time inside the band)."""
    ci = stats.ttest_ind(y, x, equal_var=False).confidence_interval(0.95)
    return {"n": [len(x), len(y)], "means": [st.fmean(x), st.fmean(y)], "ratio_of_means": st.fmean(y) / st.fmean(x) if st.fmean(x) else None,
            "difference": st.fmean(y) - st.fmean(x), "welch_95": [float(ci.low), float(ci.high)], "resolved": bool(ci.low > 0 or ci.high < 0)}


def word(s):
    return "agrees" if s >= 0.95 else "partly" if s >= 0.5 else "disagrees"


def main():
    src = json.loads((HERE.parent / "M1-021" / "summary.json").read_text())
    old = {e["run"]: e for e in json.loads((HERE.parent / "M1-026" / "summary.json").read_text())["runs"]}
    info = {e["run"]: e for e in src["runs"]}
    runs, ensembles = [], {}
    for g, ens in src["ensembles"].items():
        for m in ens["members"]:
            r, end = one(m, info[m]["arrival_s"])
            e = {"run": m, "ensemble": g, "stopped": info[m]["stopped"], "arrival_ms_from_release": 1e3 * info[m]["arrival_s"], "recorded_after_arrival_ms": end, **r}
            for n in PROBES:  # the same integral as M1-026 definition (b)
                b = old[m][n]["b"]
                assert (b is None) == ("integral_88ms_mb_s" not in r[n])
                assert b is None or abs(b["impulse"] - r[n]["integral_88ms_mb_s"]) < 1e-3, (m, n)
            runs.append(e)
        es = [e for e in runs if e["ensemble"] == g]
        full = [e for e in es if e["recorded_after_arrival_ms"] >= 88]
        out = ensembles[g] = {"runs": len(es), "full_window": len(full)}
        for n in PROBES:
            o = out[n] = {"parts": {}}
            for k in PARTS:
                w = [e[n]["parts"][k] for e in full]
                q = o["parts"][k] = {f: spread([x[f] for x in w]) for f in ("inside", "above", "below", "mean_mb", "mean_over_measured_median", "max_mb", "negative", "empty")}
                if k in ("5-10", "10-88"):
                    q["word"] = word(q["inside"]["median"])
                if k == "10-88":
                    for f in ("inside", "above", "below"):
                        q["smoothed_" + f] = spread([x["smoothed_5ms"][f] for x in w])
                    q["smoothed_word"] = word(q["smoothed_inside"]["median"])
                    q["widened_inside"] = spread([x["inside_band_widened_by_half_line"] for x in w])
                    for f in ("from_5ms", "from_15ms"):
                        q[f + "_inside"] = spread([x[f]["inside"] for x in w])
                    for s in ("to_early_tests", "to_late_tests", "release_is_gate_signal"):
                        q[s + "_inside"] = spread([e[n]["later_shifted"][s]["inside"] for e in full])
                        q[s + "_above"] = spread([e[n]["later_shifted"][s]["above"] for e in full])
                if k == "0-10":
                    for s in ("to_early_tests", "to_late_tests", "release_is_gate_signal"):
                        q[s + "_above"] = spread([e[n]["first_0_10_above_shifted"][s] for e in full])
                part = [e[n]["parts"][k] for e in es if e not in full and e[n]["parts"][k]]
                if k != "10-88":
                    q["stopped_runs"] = {f: spread([x[f] for x in part]) for f in ("inside", "above", "max_mb", "mean_over_measured_median")}
            o["integral_88ms_mb_s"] = spread([e[n]["integral_88ms_mb_s"] for e in full])
            o["integral_88ms_over_measured_median_curve"] = o["integral_88ms_mb_s"]["median"] / med_integral(0, 88)
            o["ratio_to_measured_median_against_time"] = [
                {"ms": [a, b], "all_runs": spread([e[n]["bins"][i] for e in es if e[n]["bins"][i] is not None]), "full_window_runs": spread([e[n]["bins"][i] for e in full])}
                for i, (a, b) in enumerate(zip(BINS, BINS[1:]))]
    dep = {}
    for name, a, b in (("spacing 5 to 3.33 mm, c0 50", "dp5_c50", "dp333_c50"), ("c0 50 to 80 m/s, 5 mm", "dp5_c50", "dp5_c80")):
        dep[name] = {n: {k: {f: welch(*[[e[n]["parts"][k][f] for e in runs if e["ensemble"] == g and e["recorded_after_arrival_ms"] >= 88] for g in (a, b)])
                             for f in ("mean_mb", "inside")} for k in ("0-10", "10-88")} for n in PROBES}
    ref = {"arrival_ms_from_gate": A0, "integral_88ms_mb_s": {"median_curve": med_integral(0, 88), "lower_curve": med_integral(0, 88, CLO), "upper_curve": med_integral(0, 88, CHI), "paper_text_median_impulse": 5.15},
           "median_curve_mean_mb": {k: 1e3 * med_integral(*ab) / (ab[1] - ab[0]) for k, ab in PARTS.items()}, "half_line_mb": HALF_LINE}
    s = {"basis": "LLM-built (R25/A10, M1-027); rules in RULES.md; shares are fractions of time; not the accepted metric, which has failed; integrals of pointwise curves are not percentiles of integrals",
         "reference": ref, "ensembles": ensembles, "dependence": dep, "runs": runs}
    (HERE / "summary.json").write_text(json.dumps(rounded(s), indent=1) + "\n")
    f = lambda q, k="median": " ".join(f"{q[z]:.2f}" for z in ("median", "min", "max")) if q["n"] else "-"
    for g, o in ensembles.items():
        for n in PROBES:
            print(f"\n{g} {n}: {o['full_window']} of {o['runs']} full; int88 {f(o[n]['integral_88ms_mb_s'])} x{o[n]['integral_88ms_over_measured_median_curve']:.2f}")
            for k, q in o[n]["parts"].items():
                print("  ", k, *(f"{z}: {f(q[z])} |" for z in q if isinstance(q[z], dict) and z != "stopped_runs"), q.get("word"), q.get("smoothed_word"))
                if "stopped_runs" in q: print("      stopped n", q["stopped_runs"]["inside"]["n"], {z: f(v) for z, v in q["stopped_runs"].items()})
            print("   ratio", *(f"{b['ms'][0]}-{b['ms'][1]}: {b['all_runs']['median']:.2f} n{b['all_runs']['n']} full {b['full_window_runs']['median']:.2f};" for b in o[n]["ratio_to_measured_median_against_time"]))
    print(json.dumps(rounded(dep), indent=None)); print(json.dumps(rounded(ref)))


def check():
    x = np.arange(0, 90, 0.02)
    for c, want in ((CMED, "inside"), (1.5 * CHI, "above"), (0.5 * CLO, "below")):
        w = window(x, curve(c, x), curve(c, x), 10, 88, True)
        assert w[want] == 1 and w["smoothed_5ms"][want] == 1, want
    assert abs(window(x, curve(CMED, x), x, 10, 88, False)["mean_over_measured_median"] - 1) < 1e-3
    noisy = curve(CMED, x) + 100 * np.sin(2 * np.pi * x / 1.0)  # oscillation about the right level: raw mostly outside, smoothed inside
    w = window(x, noisy, noisy, 10, 88, True)
    assert w["inside"] < 0.3 and w["smoothed_5ms"]["inside"] > 0.95 and abs(w["mean_over_measured_median"] - 1) < 0.01, w
    late = curve(CMED, x, 3.0)  # a history that is the median, 3 ms later: exact again when the shift is undone
    assert np.allclose(late, curve(CMED, x + 3.0))
    print("check passed")


if __name__ == "__main__":
    check() if "--check" in sys.argv else main()
