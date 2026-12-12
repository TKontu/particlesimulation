#!/usr/bin/env python3
"""M1-028: the stored DualSPHysics sensor-1 history (M1-020) against the Fig. 20 band, beside our 5 mm runs -> summary.json.
LLM-built (R25/A11). Rules: RULES.md. Curves, windows and quantities are the functions of M1-027/compare.py, unchanged.

Usage: compare.py          compare
       compare.py --check  synthetic histories with known answers, no history read
"""
import csv, gzip, importlib.util, json, statistics as st, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("m1027", HERE.parent / "M1-027" / "compare.py")
m27 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m27)

COUNTED = (7.5, 8.75, 10.0, 11.25, 12.5, 13.75, 15.0)
PARTS = {**m27.PARTS, "10-30": (10, 30), "30-88": (30, 88)}
LATER = ("10-88", "10-30", "30-88")
POS = ("inside", "above", "below")
OURS = ("dp5_c50", "dp5_c80")


def position(s):
    return next((k for k in POS if s[k] >= 0.5), "mixed")


def common(v):
    return v[0] if len(set(v)) == 1 else None


def windows(x, raw):
    """raw in mb from arrival on, NaN where the probe has no fluid."""
    p = np.nan_to_num(raw)
    ok = ~np.isnan(raw)
    out = {}
    for k, (a, b) in PARTS.items():
        w = out[k] = m27.window(x, p, raw, a, b, False)
        m = ok & (x >= a) & (x <= b)
        if m.any():  # empty samples as missing; steps are weighted by their length
            dt = np.gradient(x)[m]
            w["missing"] = {**m27.share(x[ok], p[ok], a, b), "mean_over_measured_median": float((dt * p[m]).sum() / (dt * m27.curve(m27.CMED, x[m])).sum())}
        if k in LATER:
            w["smoothed_5ms"] = m27.share(x, m27.smooth(x, p), a, b)
            w["position"], w["smoothed_position"] = position(w), position(w["smoothed_5ms"])
    return out


def oscillation(x, raw, a=30, b=88):
    """Not in RULES.md (added after the results, see NOTES.md): size and main period of p minus the measured median, linear trend removed."""
    g = np.arange(a, b, 0.02)
    d = np.interp(g, x, np.nan_to_num(raw)) - m27.curve(m27.CMED, g)
    d -= np.polyval(np.polyfit(g, d, 1), g)
    f, q = np.fft.rfftfreq(len(g), 0.02), np.abs(np.fft.rfft(d * np.hanning(len(g)))) ** 2
    return {"sd_mb": float(d.std()), "main_period_ms": float(1 / f[1 + np.argmax(q[1:])]), "share_of_variance_slower_than_5ms": float(q[f < 0.2].sum() / q.sum())}


def bins(x, raw):
    p = np.nan_to_num(raw)
    return [m27.integral(x, p, a, b) / m27.med_integral(a, b) for a, b in zip(m27.BINS, m27.BINS[1:])]


def verdict(per, window):
    """Position of the run from the counted offsets: per[offset] = {"windows", "alignment"}."""
    w = [per[o]["windows"][window] for o in COUNTED]
    raw, smoothed = [q["position"] for q in w], [q["smoothed_position"] for q in w]
    why = []
    if "mixed" in raw or raw != smoothed:
        why.append("ringing")
    if common(raw) is None:
        why.append("offset")
    if any(position(s[window]) != r for o, r in zip(COUNTED, raw) for s in per[o]["alignment"].values()):
        why.append("alignment")
    return {"position": "undecided by " + ", ".join(why) if why else raw[0], "raw": raw, "smoothed": smoothed}


def analyse(t, raw):
    """t in ms after release; raw[offset] in mb."""
    arr = {o: float(t[np.flatnonzero(np.nan_to_num(v) > 5.0)[0]]) if np.any(np.nan_to_num(v) > 5.0) else None for o, v in raw.items()}
    a0 = st.median(arr[o] for o in COUNTED)
    k = t >= a0
    x, per = t[k] - a0, {}
    for o, v in raw.items():
        r = v[k]
        p = np.nan_to_num(r)
        e = per[o] = {"counted": o in COUNTED, "arrival_ms_from_release": arr[o], "windows": windows(x, r), "bins": bins(x, r), "oscillation_30_88": oscillation(x, r) if np.any(~np.isnan(r)) else None,
                      "integral_88ms_mb_s": m27.integral(x, p, 0, 88),
                      "later_from_5ms": m27.share(x, p, 5, 88), "later_from_15ms": m27.share(x, p, 15, 88)}
        e["alignment"] = {n: {w: m27.share(x, p, *PARTS[w], s) for w in LATER}
                          for n, s in (("to_early_tests", m27.EARLY), ("to_late_tests", m27.LATE), ("release_is_gate_signal", a0 - m27.A0))}
        if arr[o] is not None:  # arrival per offset: the windows move with it
            j = t >= arr[o]
            e["alignment"]["arrival_per_offset"] = {w: m27.share(t[j] - arr[o], np.nan_to_num(v[j]), *PARTS[w]) for w in LATER}
    return a0, per


def load_reference():
    with gzip.open(HERE.parent / "M1-020" / "probes_raw.csv.gz", "rt") as fh:
        rows = list(csv.reader(fh))
    cols = {float(n[8:-5]): i for i, n in enumerate(rows[0]) if n.startswith("p_s1_off")}
    assert len(cols) == 17 and set(COUNTED) <= set(cols)
    t = np.array([1e3 * float(r[0]) for r in rows[1:]])
    return t, {o: np.array([float(r[i]) / 100 if r[i] else np.nan for r in rows[1:]]) for o, i in cols.items()}


def load_ours():
    s = json.loads((HERE.parent / "M1-027" / "summary.json").read_text())
    arrival = {e["run"]: e["arrival_s"] for e in json.loads((HERE.parent / "M1-021" / "summary.json").read_text())["runs"]}  # unrounded, as in M1-027
    out = []
    for e in s["runs"]:
        if e["ensemble"] in OURS and e["recorded_after_arrival_ms"] >= 88:
            o = {"run": e["run"], "ensemble": e["ensemble"]}
            for n in m27.PROBES:
                x, p, raw = m27.history(e["run"], arrival[e["run"]], n)
                o[n] = {"windows": windows(x, raw / 100), "bins": bins(x, raw / 100), "oscillation_30_88": oscillation(x, raw / 100)}
                old = e[n]["parts"]["10-88"]
                assert abs(o[n]["windows"]["10-88"]["mean_mb"] - old["mean_mb"]) < 0.01 and abs(o[n]["windows"]["10-88"]["inside"] - old["inside"]) < 0.001, (e["run"], n)
            out.append(o)
    assert len(out) == 10
    return out


def band(a, b):
    """Mean of the lower and upper curve over the mean of the median curve."""
    m = m27.med_integral(a, b)
    return [m27.med_integral(a, b, c) / m for c in (m27.CLO, m27.CHI)]


def main():
    t, raw = load_reference()
    a0, per = analyse(t, raw)
    ours = load_ours()
    res, ratio = {}, lambda w: w["mean_over_measured_median"]
    for k in PARTS:
        r = [ratio(per[o]["windows"][k]) for o in COUNTED]
        mine = {g: {n: m27.spread([ratio(e[n]["windows"][k]) for e in ours if e["ensemble"] == g]) for n in m27.PROBES} for g in OURS}
        lo, hi = min(q["min"] for g in mine.values() for q in g.values()), max(q["max"] for g in mine.values() for q in g.values())
        lb, ub = band(*PARTS[k])
        res[k] = {"reference_mean_ratio_over_counted_offsets": m27.spread(r), "our_mean_ratio": mine, "band_mean_ratio": [lb, ub],
                  "against_ours": "lower than ours" if max(r) < lo else "higher than ours" if min(r) > hi else "not separated from ours",
                  "range_over_counted_offsets": max(r) - min(r), "half_band": (ub - lb) / 2, "offset_range_exceeds_half_band": max(r) - min(r) > (ub - lb) / 2}
        if k in LATER:
            res[k].update(verdict(per, k))
            res[k]["word"] = m27.word(st.median(per[o]["windows"][k]["inside"] for o in COUNTED)) + ", one run"
            res[k]["inside_over_counted_offsets"] = m27.spread([per[o]["windows"][k]["inside"] for o in COUNTED])
            res[k]["our_inside"] = {g: {n: m27.spread([e[n]["windows"][k]["inside"] for e in ours if e["ensemble"] == g]) for n in m27.PROBES} for g in OURS}
            for o in per:
                w = per[o]["windows"][k]
                w["readable_as_level"] = "missing" in w and abs(ratio(w) - ratio(w["missing"])) <= 0.05
    time = [{"ms": [a, b], "reference_counted_offsets": m27.spread([per[o]["bins"][i] for o in COUNTED]),
             "ours": {g: {n: m27.spread([e[n]["bins"][i] for e in ours if e["ensemble"] == g]) for n in m27.PROBES} for g in OURS}, "band": band(a, b) if a >= 5 else None}
            for i, (a, b) in enumerate(zip(m27.BINS, m27.BINS[1:]))]
    s = {"basis": "LLM-built (R25/A11, M1-028); rules in RULES.md; one DualSPHysics run, 5 mm, 2-D, no spread; ranges over offsets are a dependence on probe position, not an uncertainty; "
                  "ratios are to the measured median curve of Fig. 20; not the accepted metric, which has failed for both codes",
         "arrival_ms_from_release": a0, "counted_offsets_mm": COUNTED, "windows": res, "against_time": time,
         "offsets": {f"{o:.2f}": e for o, e in per.items()}, "our_runs": ours}
    (HERE / "summary.json").write_text(json.dumps(m27.rounded(s), indent=1) + "\n")
    report(a0, per, ours, res, time)


def report(a0, per, ours, res, time):
    pc = lambda s: "/".join(f"{100 * s[k]:.0f}" for k in POS)
    print(f"arrival {a0:.2f} ms; shares inside/above/below in %")
    for k in LATER:
        print(f"\n{k} ms: offset, empty %, raw, smoothed, missing | ratio zero, missing | negative % | early, late, gate, per offset | from 5, from 15")
        for o, e in per.items():
            w = e["windows"][k]
            m = w.get("missing")
            print(f"{'*' if e['counted'] else ' '}{o:6.2f} {100 * w['empty']:5.1f} {pc(w):>10} {pc(w['smoothed_5ms']):>10} {pc(m) if m else '-':>10} | {w['mean_over_measured_median']:.3f}",
                  f"{m['mean_over_measured_median']:.3f}" if m else "-", f"| {100 * w['negative']:.1f} |", *(pc(s[k]) for s in e["alignment"].values()), "|", pc(e["later_from_5ms"]), pc(e["later_from_15ms"]))
    for k, q in res.items():
        print("\n" + k, json.dumps(m27.rounded(q)))
    print("\noscillation 30-88 ms (not in RULES.md):")
    for o, e in per.items():
        print(f"{o:6.2f}", e["oscillation_30_88"] and m27.rounded(e["oscillation_30_88"]))
    for e in ours:
        print(e["run"], m27.rounded(e["line"]["oscillation_30_88"]))
    print("\nfirst pulse: offset, max 0-10 mb, shares 0-5, 5-10, integral 88 ms")
    for o, e in per.items():
        print(f"{o:6.2f} {e['windows']['0-10']['max_mb']:.0f} {pc(e['windows']['0-5'])} {pc(e['windows']['5-10'])} {e['integral_88ms_mb_s']:.2f}")
    print()
    for b in time:
        f = lambda q: f"{q['median']:.2f} ({q['min']:.2f}-{q['max']:.2f})"
        print(b["ms"], "ref", f(b["reference_counted_offsets"]), "| ours", *(f"{g} {n} {f(q)};" for g, d in b["ours"].items() for n, q in d.items()), "band", b["band"] and [round(z, 2) for z in b["band"]])


def check():
    t = np.arange(0, 560, 0.04)
    base = np.interp(t, m27.CT, m27.CMED)  # the measured median itself, arriving with the median test
    offs = [0.0, 5.0, *COUNTED, 20.0]

    def run(f):
        raw = {o: f(o).copy() for o in offs}
        raw[0.0][:] = np.nan
        return analyse(t, raw)
    a0, per = run(lambda o: base)
    assert abs(a0 - m27.A0) < 0.05 and abs(per[10.0]["windows"]["10-88"]["mean_over_measured_median"] - 1) < 1e-3
    assert verdict(per, "10-88")["position"] == verdict(per, "30-88")["position"] == "inside"
    assert per[0.0]["arrival_ms_from_release"] is None and per[0.0]["windows"]["10-88"]["empty"] == 1 and "missing" not in per[0.0]["windows"]["10-88"]
    for f, want in ((1.6, "above"), (0.5, "below")):
        a, q = run(lambda o: f * base)
        assert verdict(q, "10-88")["position"] == want, want
        assert abs(q[10.0]["windows"]["30-88"]["mean_over_measured_median"] - f) < 0.02
    _, q = run(lambda o: base * (1.6 if o > 11 else 1.0))  # the answer changes with the offset
    assert verdict(q, "30-88")["position"] == "undecided by offset"
    ring = np.where((t > m27.A0 + 2) & (t < m27.A0 + 25), 400 * np.sin(2 * np.pi * t), 0)  # ringing about the right level, then settled
    _, q = run(lambda o: base + ring)
    o = oscillation(t[t >= m27.A0] - m27.A0, (base + 30 * np.sin(2 * np.pi * t / 4))[t >= m27.A0])
    assert abs(o["sd_mb"] - 30 / np.sqrt(2)) < 1 and abs(o["main_period_ms"] - 4) < 0.2, o
    assert "ringing" in verdict(q, "10-30")["position"] and verdict(q, "30-88")["position"] == "inside"
    gap = base.copy(); gap[::2] = np.nan  # a probe that is empty half the time must not pass as low pressure
    _, q = run(lambda o: gap if o == 5.0 else base)
    w = q[5.0]["windows"]["30-88"]
    assert abs(w["mean_over_measured_median"] - 0.5) < 0.01 and abs(w["missing"]["mean_over_measured_median"] - 1) < 0.01 and w["missing"]["inside"] == 1
    print("check passed")


if __name__ == "__main__":
    check() if "--check" in sys.argv else main()
