#!/usr/bin/env python3
"""M1-039: checks chosen AFTER the results were seen (LLM-built). Not part of RULES.md; they change no word there.
Usage: posthoc.py <out_dir>  (needs the raw frames) -> posthoc.json

jet_only: the RULES.md analysis with the fluid ahead of the wall taken within 60 mm of the jet axis. Condition 4 and the incoming speed
otherwise include stray droplets more than 1 m from the jet (strays: their number and lowest pressure over the window frames).
first_block: layer, head at 40-60 mm and axis excess in 0.15-0.20 s, for every run that reaches 0.20 s, stopped runs included."""
import json, sys
from pathlib import Path
import numpy as np
import analyse as A
from compact import AXIS, FAR, HERE, LX, NEAR, read_frame

if __name__ == "__main__":
    out, S, res, cells = Path(sys.argv[1]), json.loads((HERE / "summary.json").read_text())["runs"], {}, {}
    real = A.table
    for c in sorted((c for c in S if c != "ref_dp25"), key=lambda c: c != "base"):
        dp, rows, stray, low = 0.0025 if "dp25" in c else 0.005, [], 0, 0.0
        for fr in sorted((out / c / "frames").glob("frame_t*.csv")):
            a, t = read_frame(fr), float(fr.stem[7:])
            jet = np.abs(a[:, 1] - AXIS) < 0.06
            zone = (LX - a[:, 0] > NEAR) & (LX - a[:, 0] < FAR)
            s, o = a[zone & jet], a[zone & ~jet]
            if A.T0 - 1e-6 < t < A.T1 - 1e-6 and len(o): stray, low = max(stray, len(o)), min(low, o[:, 3].min())
            m = (lambda i, f: f(s[:, i]) if len(s) else np.nan)
            rows.append({"t_s": t, "thickness_m": len(s) * dp ** 2 / (FAR - NEAR), "speed_median_m_s": m(2, np.median), "speed2_mean_m2_s2": m(2, lambda v: np.mean(v ** 2)),
                         "p_mean_pa": m(3, np.mean), "tail_x_m": a[jet, 0].min()})
        A.table = lambda name, case, rows=rows: rows if name == "incoming.csv" else real(name, case)
        cells[c] = A.run(c, dp)
        res[c] = {"strays": {"most_in_a_frame": stray, "lowest_p_mb": low / A.MB}, "jet_only": {k: cells[c][k] for k in ("level", "why", "incoming_pressure_in_window") if k in cells[c]}}
        if c != "base": res[c]["jet_only"]["effect_on_layer"] = A.judge(cells[c], cells["base"])
        A.table = real
        t, h = A.load(c)
        if t[-1] < 0.2: continue
        u = np.mean([r["speed_median_m_s"] for r in rows if 0.05 - 1e-6 < r["t_s"] < 0.2 + 1e-6])
        ps = 0.5 * A.RHO * u * u
        f = {}
        for r in real("profile.csv", c):
            if 0.15 - 1e-6 < float(r["t_s"]) < 0.2 - 1e-6: f.setdefault(r["bin"], []).append((float(r["p_mean_pa"]) + 0.5 * A.RHO * float(r["speed2_mean_m2_s2"])) / ps)
        f = {k: float(np.mean(v)) for k, v in f.items()}
        k = (t >= 0.15) & (t < 0.2)
        res[c]["first_block"] = {"core_speed_m_s": u, "layer": (f["0"] + f["1"]) / 2 - f["far"], "head_far": f["far"],
                                 "axis_excess": float(np.nan_to_num(h["p_c_pa"][k]).mean() / ps - A.ideal.probe_reading(0.0, A.H, dp, False))}
    res = A.m30.rounded(res)
    (HERE / "posthoc.json").write_text(json.dumps({"made_by": "LLM-built (R25/A19), chosen after the results", "runs": res}, indent=1) + "\n")
    for c, r in res.items(): print(c, json.dumps(r))
