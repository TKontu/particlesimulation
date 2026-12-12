#!/usr/bin/env python3
"""M1-021 analysis (LLM-built, R25/A1). Metric rules and band: validation/data/dam_break/README.md, unchanged.

Usage: analyse.py <runs dir> <device dir>/<run> ...  -> summary.json, gzipped sensor-1 histories in histories/
For each run: end/stop, arrival (first line-probe sample > 500 Pa), sensor-1 peak over [arrival, arrival + 0.5 sqrt(H/g)]
for the line and the 4.2 mm area probe (raw and 1 ms moving mean), and the mean front speed (slope of x(t) for t* > 1
until x >= Lx - dp, over sqrt(gH)). A run that stops inside the window gives a lower bound (`window_complete` false).
Pairs: byte comparison and first differing row; because t_s itself changes with dt, perturbed runs are compared by
step index, over all columns except t_s.
"""
import csv, gzip, hashlib, json, math, statistics as st, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
H, G, LX, BAND = 0.3, 9.81, 1.61, (75.06, 130.98)
WINDOW = 0.5 * math.sqrt(H / G)


def f(v):
    return float(v) if v else None


def moving_mean(t, p, width):
    out, q, s = [], [], 0.0
    j = 0
    for ti, v in zip(t, p):
        if v is None:
            out.append(None); continue
        q.append((ti, v)); s += v
        while q[j][0] < ti - width:
            s -= q[j][1]; j += 1
        out.append(s / (len(q) - j))
    return out


def peak(t, p, arr):
    c = [(v, a) for a, v in zip(t, p) if v is not None and arr <= a <= arr + WINDOW]
    v, a = max(c)
    return {"mb": v / 100, "t_s": a}


def score(path):
    case = json.loads((HERE / "cases" / (case_of(path.name) + ".json")).read_text())["dam_break"]
    rows = list(csv.DictReader(open(path.with_name(path.name + ".csv"))))
    t = [float(r["t_s"]) for r in rows]
    x = [f(r["front_x_m"]) for r in rows]
    line, area = [f(r["p_s1_pa"]) for r in rows], [f(r["pa_s1_pa"]) for r in rows]
    rc = int(path.with_name(path.name + ".rc").read_text())
    log = path.with_name(path.name + ".log").read_text().splitlines()
    e = {"run": f"{path.parent.name}/{path.name}", "spacing_m": case["spacing_m"], "c0_m_s": case["sound_speed_m_s"],
         "end_time_s": case["wcsph"]["end_time_s"], "last_sample_s": t[-1], "rows": len(rows), "stopped": rc != 0,
         "stop_message": next((l for l in log if l.startswith("error")), None) if rc else None,
         "csv_sha256": hashlib.sha256(path.with_name(path.name + ".csv").read_bytes()).hexdigest()}
    fit = []
    for a, b in zip(t, x):
        if b is not None and b >= LX - case["spacing_m"]:
            e["front_reached_s"] = a
            break
        if a * math.sqrt(G / H) > 1 and b is not None:
            fit.append((a, b))
    mx, my = st.fmean(a for a, _ in fit), st.fmean(b for _, b in fit)
    e["front_speed"] = sum((a - mx) * (b - my) for a, b in fit) / sum((a - mx) ** 2 for a, _ in fit) / math.sqrt(G * H)
    e["front_fit_to_wall"] = "front_reached_s" in e
    arr = next((a for a, v in zip(t, line) if v is not None and v > 500), None)
    e["arrival_s"] = arr
    if arr is not None:
        half = max(v for a, v in zip(t, line) if v is not None and arr <= a <= arr + WINDOW) / 2
        # Line-probe time above half the peak within 20 ms of arrival [ms]; only meaningful for runs that did not stop.
        e["line_time_above_half_ms"] = None if rc else 1e3 * (t[1] - t[0]) * sum(v is not None and v > half and a < arr + 0.02 for a, v in zip(t, line))
        e["window_complete"] = t[-1] >= arr + WINDOW - 1e-4
        e["recorded_after_arrival_s"] = t[-1] - arr
        for n, p in (("line", line), ("area", area)):
            e[n] = peak(t, p, arr)
            e[n + "_1ms"] = peak(t, moving_mean(t, p, 1e-3), arr)
            e[n]["in_band"] = BAND[0] <= e[n]["mb"] <= BAND[1]
        (HERE / "histories").mkdir(exist_ok=True)
        with open(HERE / "histories" / (e["run"].replace("/", "__") + "_s1.csv.gz"), "wb") as raw, \
                gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as g:
            g.write(b"t_s,front_x_m,p_s1_pa,pa_s1_pa\n")
            for r in rows:
                if float(r["t_s"]) >= arr - 0.02:
                    g.write(f'{r["t_s"]},{r["front_x_m"]},{r["p_s1_pa"]},{r["pa_s1_pa"]}\n'.encode())
    return e, rows


def case_of(name):
    p = name.split("_")
    return "_".join(p[:3])


def first_diff(a, b, skip_time):
    cols = [c for c in a[0] if not (skip_time and c == "t_s")]
    first = {}
    for k, (ra, rb) in enumerate(zip(a, b)):
        for c in cols:
            if ra[c] != rb[c] and c not in first:
                first[c] = {"row": k, "t_s": float(ra["t_s"]), "a": ra[c], "b": rb[c]}
    k = min((v["row"] for v in first.values()), default=None)
    return {"first_differing_row": k, "per_column": first, "rows": [len(a), len(b)]}


def spread(es):
    out = {"runs": len(es), "stopped": sum(e["stopped"] for e in es), "impact_reached": sum(e["arrival_s"] is not None for e in es)}
    out["window_complete"] = sum(bool(e.get("window_complete")) for e in es)
    def s(v):
        v = [a for a in v if a is not None]
        if not v:
            return None
        return {"n": len(v), "min": min(v), "median": st.median(v), "max": max(v), "mean": st.fmean(v), "sd": st.stdev(v) if len(v) > 1 else None}
    for n in ("line", "area", "line_1ms", "area_1ms"):
        out[n + "_mb_all"] = s([e[n]["mb"] for e in es if n in e])
        out[n + "_mb_complete_window"] = s([e[n]["mb"] for e in es if e.get("window_complete")])
    out["front_speed"] = s([e["front_speed"] for e in es if e["front_fit_to_wall"]])
    out["line_time_above_half_ms"] = s([e.get("line_time_above_half_ms") for e in es])
    out["arrival_s"] = s([e["arrival_s"] for e in es])
    out["stop_s"] = s([e["last_sample_s"] for e in es if e["stopped"]])
    return out


def main(root, names):
    runs, data = [], {}
    for n in names:
        e, rows = score(Path(root) / n)
        runs.append(e); data[e["run"]] = rows
    pairs = []
    by = {}
    for e in runs:
        dev, name = e["run"].split("/")
        by.setdefault(dev + "/" + "_".join(name.split("_")[:2]), []).append(e)
    for k, es in by.items():
        ref = next((e for e in es if "_nom" in e["run"]), None)
        for e in es:
            if ref and e is not ref:
                exact = case_of(e["run"].split("/")[1]) == case_of(ref["run"].split("/")[1])
                pairs.append({"a": ref["run"], "b": e["run"], "kind": "exact repeat" if exact else "perturbed dt",
                              "csv_identical": e["csv_sha256"] == ref["csv_sha256"],
                              **first_diff(data[ref["run"]], data[e["run"]], not exact)})
    refs = {}
    for e in runs:
        dev, name = e["run"].split("/")
        refs.setdefault(case_of(name), {}).setdefault(dev, e)
    for c, d in refs.items():
        devs = sorted(d, reverse=True)
        for o in devs[1:]:
            a, b = d[devs[0]], d[o]
            pairs.append({"a": a["run"], "b": b["run"], "kind": "device", "csv_identical": a["csv_sha256"] == b["csv_sha256"],
                          **first_diff(data[a["run"]], data[b["run"]], False)})
    # Ensemble: one member per distinct dt (exact repeats add no information when identical).
    groups = {}
    # Devices are pooled: a run repeated on the other GPU model counts once when its CSV is identical.
    pooled = {}
    for k, es in by.items():
        pooled.setdefault(k.split("/")[1], []).extend(es)
    for k, es in pooled.items():
        seen, uniq = set(), []
        for e in es:
            if e["csv_sha256"] not in seen:
                seen.add(e["csv_sha256"]); uniq.append(e)
        groups[k] = {"members": [e["run"] for e in uniq], **spread(uniq)}
    (HERE / "summary.json").write_text(json.dumps({
        "basis": "LLM-built (R25/A1, M1-021); metric rules and band validation/data/dam_break/README.md (unchanged); peaks in mb",
        "band_mb": BAND, "window_s": WINDOW, "runs": runs, "pairs": pairs, "ensembles": groups}, indent=1) + "\n")
    for e in runs:
        print(f'{e["run"]:34s} end {e["last_sample_s"]:.4f}{" STOP" if e["stopped"] else "     "} arr {e["arrival_s"] or 0:.4f} '
              f'{"full" if e.get("window_complete") else "part"} line {e.get("line", {}).get("mb", 0):7.1f} area {e.get("area", {}).get("mb", 0):7.1f} '
              f'1ms {e.get("line_1ms", {}).get("mb", 0):7.1f} {e.get("area_1ms", {}).get("mb", 0):7.1f} front {e["front_speed"]:.4f} {e["csv_sha256"][:8]}')
    for p in pairs:
        print(p["kind"], p["a"], p["b"], "identical" if p["csv_identical"] else p["first_differing_row"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
