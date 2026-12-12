#!/usr/bin/env python3
"""Compare summary.json with the values recorded by M1-012, M1-020, M1-021, M1-026, M1-027 and M1-028. LLM-built (M1-031).

crosscheck.py [DIR]   DIR: the uncommitted full M1-021 CSVs (<device>/<run>.csv); when given, the recorded front speeds are fitted again from them
"""
import importlib.util, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = HERE.parent
J = lambda p: json.loads((R / p).read_text())
new = {r["run"]: r for s in J("M1-031/summary.json")["sets"] for r in s["per_run"]}
worst = {}


def same(what, a, b):
    if (a is None) != (b is None):
        sys.exit(f"{what}: {a} against {b}")
    if a is not None:
        n, d = worst.get(what, (0, 0.0))
        worst[what] = (n + 1, max(d, abs(a - b) / max(abs(b), 1e-12)))


for e in J("M1-026/summary.json")["runs"]:
    for n in ("line", "area"):
        p, i = new[e["run"]]["probes"][n], new[e["run"]]["probes"][n]["impulse"]
        same("M1-026 impulse (a)", i.get("a_mb_s"), e[n]["a"] and e[n]["a"]["impulse"])
        same("M1-026 impulse (b)", i.get("b_mb_s"), e[n]["b"] and e[n]["b"]["impulse"])
        same("M1-026 rise time", i.get("rt_ms"), e[n]["a"] and e[n]["a"]["rt_ms"])
        same("M1-026 decay time", i.get("st_ms"), e[n]["a"] and e[n]["a"]["st_ms"])
        same("M1-021/M1-026 raw peak", p["raw_peak_mb"], e[n]["peak_mb"])
for e in J("M1-027/summary.json")["runs"]:
    for n in ("line", "area"):
        l, w = new[e["run"]]["probes"][n]["later"], e[n]["parts"]["10-88"]
        same("M1-027 later part, mean ratio", l.get("mean_over_measured_median"), w and w["mean_over_measured_median"])
        same("M1-027 later part, share inside", l.get("share_inside_band"), w and w["inside"])
for s in J("M1-012/comparison.json")["runs"]:
    r = new[s["record"].split(":")[2].replace("_probes.csv", "") if s["record"].startswith("partial") else "lobovsky_h300"]
    same("M1-012 front speed", r["front"].get("speed", r["front"].get("partial_speed")), s["front"]["v_over_sqrt_gH"])
    if r["arrival_s"]:
        same("M1-012 raw peak", r["probes"]["line"]["raw_peak_mb"], s["sensor1"]["peak_mb"])
same("M1-020 front speed", new["dualsphysics"]["front"]["speed"], J("M1-020/scores.json")["front"]["v_over_sqrt_gH"])
old = J("M1-028/summary.json")["windows"]["10-88"]["reference_mean_ratio_over_counted_offsets"]
v = sorted(p["later"]["mean_over_measured_median"] for p in new["dualsphysics"]["probes"].values())
for a, b in zip((v[0], v[3], v[-1]), (old["min"], old["median"], old["max"])):
    same("M1-028 later part, mean ratio", a, b)
if len(sys.argv) > 1:
    spec = importlib.util.spec_from_file_location("dbs", R.parent / "metrics" / "dam_break" / "dam_break_scores.py")
    d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)
    for s in J("M1-031/manifest.json")["sets"]:
        for r in s["runs"] if s["item"] == "M1-021" else []:
            q = d.read(Path(sys.argv[1]) / (r["run"] + ".csv"), ["t_s", "front_x_m"])
            f = d.front(q["t_s"], q["front_x_m"], d.LX - s["spacing_m"])
            assert ("speed" in f) == r["recorded_front"]["reached_wall"], r["run"]
            same("M1-021 front speed, fitted again from the full CSVs", f.get("speed", f.get("partial_speed")), r["recorded_front"]["speed"])
for k, (n, d) in worst.items():
    print(f"{k}: {n} values, largest relative difference {d:.1e}")
