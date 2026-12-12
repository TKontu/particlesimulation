#!/usr/bin/env python3
"""M1-039: effect of each option on the layer at the wall, by RULES.md (LLM-built). Reads tracked files only.
Usage: analyse.py --check (synthetic runs with known answers) | analyse.py (-> summary.json)"""
import csv, gzip, importlib.util, json, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
M30 = HERE.parent / "M1-030"
sys.path.append(str(M30))
import ideal
_s = importlib.util.spec_from_file_location("m30", M30 / "analyse.py"); m30 = importlib.util.module_from_spec(_s); _s.loader.exec_module(m30)
RHO, T0, T1, MB, STEADY = m30.RHO, m30.T0, m30.T1, m30.MB, m30.STEADY
FORCE_TOL, FEED_TOL, LAYER_MIN, H = 0.05, 0.05, 0.03, 2 * m30.B


def blocks(t, v):
    """Means of frame values over the three 50 ms blocks of the window (frames every 10 ms, start included)."""
    k = np.floor((np.asarray(t) - T0) / 0.05 + 1e-6).astype(int)
    return np.array([np.mean(np.asarray(v)[k == b]) for b in range(3)])


def stat(b): return {"mean": float(np.mean(b)), "half_range": float(np.ptp(b) / 2), "blocks": [float(x) for x in b]}


def analyse(t, axis, clamped, inc_rows, prof, order, dp):
    """prof: {bin: (t, p, u2)}; order: {name: (t, v)}. -> record of one run"""
    out = {"reaches_window_end": bool(len(t) and t[-1] >= T1 - 1e-4)}
    if not out["reaches_window_end"]: return out | {"level": False, "why": ["record ends before 0.30 s"], "last_time_s": float(t[-1]) if len(t) else 0.0}
    inc = m30.incoming(inc_rows)
    ps = 0.5 * RHO * inc["speed_m_s"] ** 2
    w = lambda q: (np.asarray(q[0]) > T0 - 1e-6) & (np.asarray(q[0]) < T1 - 1e-6)
    z = np.where(np.isfinite(axis), axis, 0.0)
    k = (t >= T0) & (t < T1)
    a, f = m30.block_means(t, z) / ps, m30.block_means(t, clamped) / inc["momentum_flux_N_m"]
    read = ideal.probe_reading(0.0, H, dp, False)
    feed = float(np.mean([float(r["p_mean_pa"]) for r in inc_rows if T0 - 1e-6 < float(r["t_s"]) < T1 - 1e-6]) / ps)
    head = {}
    for n, q in prof.items():
        s = w(q)
        head[n] = blocks(np.asarray(q[0])[s], (np.asarray(q[1])[s] + 0.5 * RHO * np.asarray(q[2])[s]) / ps)
    near = (head["0"] + head["1"]) / 2
    why = [m for bad, m in ((not inc["steady"], "incoming speed or tail"), (np.abs(a - a.mean()).max() > STEADY, "axis level not steady"),
                            (np.abs(f - f.mean()).max() > FORCE_TOL, "clamped force not steady"), (not abs(feed) <= FEED_TOL, "incoming pressure not near zero"),
                            (not np.isfinite(near - head["far"]).all(), "no fluid at the wall")) if bad]
    return out | {"level": not why, "why": why, "incoming": inc, "incoming_pressure_in_window": feed, "stagnation_mb": ps / MB,
                  "axis_mean_mb": float(z[k].mean() / MB), "axis_excess": stat(a - read), "layer": stat(near - head["far"]), "head_far": stat(head["far"]),
                  "head_by_spacing": [float(head[str(i)].mean()) for i in range(8)], "force_clamped": stat(f),
                  "oscillation": {"std_mb": float(z[k].std() / MB), "std_5ms_mean_mb": float(m30.running(t, z)[k].std() / MB)},
                  "order": {n: float(np.mean(np.asarray(q[1])[w(q)])) for n, q in order.items()}}


def change(r, b, key):
    """-> change against the baseline, its uncertainty (sum of both half ranges), and whether it counts as an effect"""
    d, u = r[key]["mean"] - b[key]["mean"], r[key]["half_range"] + b[key]["half_range"]
    return {"change": d, "uncertainty": u, "effect": bool(abs(d) > max(LAYER_MIN, u)), "change_last_block": r[key]["blocks"][2] - b[key]["blocks"][2]}


def judge(r, b):
    if not r["level"] or not b["level"]: return {"word": "no level"}
    c, x, e = change(r, b, "layer"), change(r, b, "axis_excess"), r["layer"]["mean"]
    if not c["effect"]: w = "none" if abs(c["change"]) <= LAYER_MIN else "unresolved"
    elif c["change"] > 0: w = "worse"
    elif e < -LAYER_MIN: w = "reverses"
    else: w = "removes" if e <= LAYER_MIN else "reduces"
    late = c["change_last_block"]
    return {"word": w, "layer": c, "axis_excess": x, "layer_left_over_baseline": e / b["layer"]["mean"],
            "axis_follows": bool(x["effect"] and x["change"] * c["change"] > 0) if c["effect"] else None,
            "last_block_agrees": bool((abs(late) > LAYER_MIN and late * c["change"] > 0) == c["effect"])}


def load(case):
    with gzip.open(HERE / "histories" / f"{case}.csv.gz", "rt") as f: rows = list(csv.reader(f))
    a = np.array([[float(v) if v else np.nan for v in r] for r in rows[1:]])
    return a[:, 0], {n: a[:, i] for i, n in enumerate(rows[0])}


def table(name, case): return [r for r in csv.DictReader(open(HERE / name)) if r["case"] == case]


def run(case, dp):
    t, h = load(case)
    col = lambda rows, k: [float(r[k]) for r in rows]
    prof, order = {}, {}
    for n in [*map(str, range(8)), "far"]:
        s = [r for r in table("profile.csv", case) if r["bin"] == n]
        prof[n] = (col(s, "t_s"), col(s, "p_mean_pa"), col(s, "speed2_mean_m2_s2"))
    o = table("order.csv", case)
    for n in ("fill_near", "fill_far", "nn_spread_near", "nn_spread_far"): order[n] = (col(o, "t_s"), col(o, n))
    return analyse(t, h["p_c_pa"], h["force_clamped_N_m"], table("incoming.csv", case), prof, order, dp)


def check():
    ideal.check()
    u, ps = 2.8, 0.5 * RHO * 2.8 ** 2
    t, tf = np.arange(0, 0.32, 6e-5), [round(0.01 * i, 2) for i in range(33)]
    read = ideal.probe_reading(0.0, H, 0.005, False)
    def fake(layer=0.12, drift=0.0, force=1.02, fdrift=0.0, feed=0.0, end=0.33, tail0=0.39):
        s = lambda x: (np.asarray(x) - 0.225) / 0.15
        inc = [{"t_s": f"{x:.2f}", "speed_median_m_s": u, "speed2_mean_m2_s2": u * u, "thickness_m": H, "p_mean_pa": feed * ps, "tail_x_m": tail0 + u * x} for x in tf if x < end]
        prof = {str(i): (tf, (1.03 + (layer if i < 2 else 0) + drift * s(tf) - 0.01) * ps, np.full(33, 0.01 * u * u)) for i in range(8)}
        prof["far"] = (tf, np.full(33, 0.9 * ps), np.full(33, 0.13 * u * u))
        k = t < end
        return analyse(t[k], ((read + 0.03 + layer + drift * s(t)) * ps)[k], ((force + fdrift * s(t)) * RHO * u * u * H)[k], inc, prof, {"fill_near": (tf, np.full(33, 0.9))}, 0.005)
    b = fake()
    assert b["level"] and abs(b["layer"]["mean"] - 0.12) < 1e-9 and abs(b["axis_excess"]["mean"] - 0.15) < 1e-6 and abs(b["force_clamped"]["mean"] - 1.02) < 1e-6, b
    for kw, word in (({}, "none"), ({"layer": 0.10}, "none"), ({"layer": 0.06}, "reduces"), ({"layer": 0.02}, "removes"), ({"layer": -0.02}, "removes"), ({"layer": -0.05}, "reverses"),
                     ({"layer": 0.2}, "worse"), ({"layer": 0.08, "drift": -0.14}, "unresolved"), ({"end": 0.2}, "no level"), ({"fdrift": 0.2}, "no level"),
                     ({"feed": -0.2}, "no level"), ({"drift": 0.3}, "no level"), ({"tail0": 0.5}, "no level")):
        j = judge(fake(**kw), b)
        assert j["word"] == word, (kw, word, j)
    assert judge(fake(layer=0.06), b)["axis_follows"] and judge(fake(layer=0.06), b)["last_block_agrees"]
    from compact import profile
    g = (np.arange(40) + 0.5) * 0.005
    X, Y = np.meshgrid(1.61 - g, 2.4 - 0.1 + g, indexing="ij")
    rows, q = profile(np.column_stack([X.ravel(), Y.ravel(), np.full(1600, 2.0), np.full(1600, 7.0)]), 0.005)
    assert rows[0][1:] == (4, 7.0, 4.0) and rows[8][1] == 16 and np.allclose(q, [1, 1, 0, 0], atol=1e-9), (rows, q)
    print("synthetic checks passed")


if __name__ == "__main__":
    if "--check" in sys.argv: check(); sys.exit()
    runs, res = json.loads((HERE / "runs.json").read_text()), {}
    for c in runs:
        fine = "dp25" in c
        res[c] = run(c, 0.0025 if fine else 0.005) | {"compared_with": None if c in ("base", "ref_dp25") else "ref_dp25" if fine else "base", "run": runs[c]}
    for c, r in res.items():
        if r["compared_with"]: r["effect_on_layer"] = judge(r, res[r["compared_with"]])
    res = m30.rounded(res)
    (HERE / "summary.json").write_text(json.dumps({"made_by": "LLM-built (R25/A19)", "window_s": [T0, T1], "runs": res}, indent=1) + "\n")
    for c, r in res.items():
        e = r.get("effect_on_layer", {})
        print(f"{c:12s} {e.get('word', 'reference'):10s} level {r['level']} {r['why']}", "rc", r["run"]["rc"])
        if "layer" in r:
            for k in ("layer", "axis_excess", "head_far", "force_clamped"): print(f"    {k:14s} {r[k]['mean']:+.3f} +-{r[k]['half_range']:.3f} {r[k]['blocks']}", e.get(k, ""))
            print("    head", r["head_by_spacing"], "feed", r["incoming_pressure_in_window"], r["oscillation"], r["order"], e.get("axis_follows"), e.get("last_block_agrees"))
