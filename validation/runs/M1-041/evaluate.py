#!/usr/bin/env python3
"""M1-041: share of the layer each cause explains, by RULES.md (LLM-built). Reads tracked files only.
Usage: evaluate.py --check (synthetic, known answers) | evaluate.py slices (-> slices.json) | evaluate.py (-> summary.json)"""
import csv, gzip, json, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "M1-039")]
import analyse as A
import state as S
HALF_OF_IT = 0.5
BINS = [*map(str, range(8)), "far"]


def lattice(dp, h, layers, nz, p=1.0, sx=1.0, v=None):
    d, y, z = (np.arange(int(0.12 / dp / sx)) + 0.5) * dp * sx, S.AXIS + (np.arange(-int(0.08 / dp), int(0.08 / dp)) + 0.5) * dp, (np.arange(nz) + 0.5) * dp
    x = np.stack(np.meshgrid(S.LX - d, y, z, indexing="ij"), -1).reshape(-1, 3)
    return S.State(x, np.zeros_like(x) if v is None else v(x), np.full(len(x), S.RHO + p / S.C0 ** 2), dp, h, layers, nz)


def verdict(s, u):
    if not np.isfinite(s): return "not testable"
    return "explains at least half" if s - u >= HALF_OF_IT else "not the main cause" if s + u < HALF_OF_IT else "undecided"


def rows(name, case): return [r for r in csv.DictReader(open(HERE / name)) if r["case"] == case]


def by_bin(rs, key):
    """-> {bin: means over the three 50 ms blocks}"""
    out = {}
    for n in BINS:
        q = [(float(r["t_s"]), float(r[key])) for r in rs if r["bin"] == n and 0.15 - 1e-6 < float(r["t_s"]) < 0.3 - 1e-6]
        out[n] = A.blocks(*zip(*q))
    return out


def layer(h): return (h["0"] + h["1"]) / 2 - h["far"]


def share(full, left):
    """Share of the layer that goes away when the head `full` is replaced by `left` (both {bin: blocks})."""
    return A.stat((layer(full) - layer(left)) / layer(full))


def causes(rs, ps, c_lat):
    p, u2, push, dis, den = (by_bin(rs, k) for k in ("p_mean_pa", "speed2_mean_m2_s2", "push_pa", "dissipation_pa", "density"))
    kin = {n: 0.5 * A.RHO * u2[n] / ps for n in BINS}
    head = {n: p[n] / ps + kin[n] for n in BINS}
    pushed = {n: push[n] / c_lat / ps + kin[n] for n in BINS}
    total = {n: pushed[n] + dis[n] / ps for n in BINS}
    thin = {n: p[n] * den[n] ** 2 / ps + kin[n] for n in BINS}
    near = (den["0"] + den["1"]) / 2
    sparser = bool(den["far"].mean() - near.mean() > (np.ptp(near) + np.ptp(den["far"])) / 2)
    h1, h1d = share(head, pushed), share(head, thin)
    h4 = A.stat(-layer(dis) / ps / layer(head))
    v1 = verdict(h1["mean"], h1["half_range"])
    return {"layer_full_state": A.stat(layer(head)), "layer_left_by_push": A.stat(layer(pushed)), "layer_left_by_push_and_dissipation": A.stat(layer(total)),
            "H1": {"share_by_push": h1, "share_by_density_alone": h1d, "density_near": A.stat(near), "density_far": A.stat(den["far"]), "sparser_near_the_wall": sparser,
                   "verdict": v1 if sparser or v1 == "not the main cause" else "undecided"},
            "H4": {"signed_share": h4, "dissipation_over_stagnation_near": float(((dis["0"] + dis["1"]) / 2).mean() / ps), "dissipation_over_stagnation_far": float(dis["far"].mean() / ps),
                   "verdict": verdict(abs(h4["mean"]), h4["half_range"]) if h4["mean"] > 0 or abs(h4["mean"]) + h4["half_range"] < HALF_OF_IT else "not the main cause (wrong sign)"},
            "by_spacing": {k: [round(float(q[n].mean()), 4) for n in BINS] for k, q in (("head", head), ("head_by_push", pushed), ("density", den))}}


def slices():
    s39, res = json.loads((HERE.parent / "M1-039/summary.json").read_text())["runs"], {}
    for c, r in s39.items():
        rs = rows("slices.csv", c)
        if "stagnation_mb" not in r or not rs: continue
        prof = [q for q in A.table("profile.csv", c)]
        ps = r["stagnation_mb"] * A.MB
        p, u2, den = by_bin(prof, "p_mean_pa"), by_bin(prof, "speed2_mean_m2_s2"), by_bin(rs, "density")
        kin = {n: 0.5 * A.RHO * u2[n] / ps for n in BINS}
        head, thin = {n: p[n] / ps + kin[n] for n in BINS}, {n: p[n] * den[n] ** 2 / ps + kin[n] for n in BINS}
        res[c] = {"level_in_M1-039": r["level"], "layer": A.stat(layer(head)), "share_by_density_alone": share(head, thin), "density_near": A.stat((den["0"] + den["1"]) / 2),
                  "density_far": A.stat(den["far"]), "density_by_spacing": [float(den[n].mean()) for n in BINS]}
    res = A.m30.rounded(res)
    (HERE / "slices.json").write_text(json.dumps({"made_by": "LLM-built (R25/A20)", "runs": res}, indent=1) + "\n")
    for c, r in res.items(): print(f"{c:15s} layer {r['layer']['mean']:+.3f} share {r['share_by_density_alone']['mean']:+.2f} +-{r['share_by_density_alone']['half_range']:.2f} density near {r['density_near']['mean']} +-{r['density_near']['half_range']} far {r['density_far']['mean']} +-{r['density_far']['half_range']}", r["density_by_spacing"])


def run(c, case):
    """The M1-039 analysis unchanged, with the jet-only incoming rows; the axis excess uses the ideal reading at this run's smoothing length."""
    with gzip.open(HERE / "histories" / f"{c}.csv.gz", "rt") as f: q = list(csv.reader(f))
    a = np.array([[float(v) if v else np.nan for v in r] for r in q[1:]])
    col = {n: a[:, i] for i, n in enumerate(q[0])}
    prof = {}
    for n in BINS:
        s = [r for r in rows("profile.csv", c) if r["bin"] == n]
        prof[n] = tuple([float(r[k]) for r in s] for k in ("t_s", "p_mean_pa", "speed2_mean_m2_s2"))
    r = A.analyse(a[:, 0], col["p_c_pa"], col["force_clamped_N_m"], rows("incoming.csv", c), prof, {}, case["spacing_m"])
    if "axis_excess" in r:
        shift = A.ideal.probe_reading(0.0, A.H, 0.005, False) - A.ideal.probe_reading(0.0, A.H, 0.005, False, h_ratio=case["wcsph"]["h_ratio"])
        r["axis_excess"] = A.stat(np.array(r["axis_excess"]["blocks"]) + shift)
    return r


def check():
    for hr, layers, nz in ((1.2, 3, 10), (1.5, 3, 10), (1.8, 4, 11)):
        dp, h = 0.005, hr * 0.005
        m = lattice(dp, h, layers, nz).measure()[0]
        assert all(abs(m[n]["push"] - 1) < 0.02 and abs(m[n]["density"] - 1) < 2e-3 for n in BINS) and abs(np.ptp([m[n]["push"] for n in BINS])) < 2e-3, m
        t = lattice(dp, h, layers, nz, sx=1.06).measure()[0]
        for n in BINS: assert abs(t[n]["push"] / m[n]["push"] - t[n]["density"] ** 2) < 0.015, (hr, n, t[n])   # 6 % sparser: push follows density squared
        g = lattice(dp, h, layers, nz, p=0.0, v=lambda x: np.stack([20 * (S.LX - x[:, 0]), 0 * x[:, 0], 0 * x[:, 0]], 1)).measure()[0]
        assert g["far"]["dissipation"] > 0 and abs(g["far"]["push"]) < 1e-9
    x = lattice(0.005, 0.0075, 3, 10).x
    k = (x[:, 2] < 0.005) & (x[:, 0] < S.LX)
    d = S.slice_density(np.column_stack([x[k, :2], np.zeros((k.sum(), 2))]), 0.005, 0.0075, 3)
    assert all(abs(v - 1) < 2e-3 for v in d.values()), d
    ps, t = 4000.0, [round(0.15 + 0.01 * i, 2) for i in range(15)]
    def fake(push, dis, den):
        out = []
        for a in t:
            for i, n in enumerate(BINS):
                p = (1.15 if i < 2 else 1.03) * ps
                out.append({"t_s": a, "bin": n, "p_mean_pa": p, "speed2_mean_m2_s2": 0.0, "push_pa": push(i, p), "dissipation_pa": dis(i) * ps, "density": den(i)})
        return causes(out, ps, 1.0)
    r = fake(lambda i, p: 1.03 * ps, lambda i: 0.0, lambda i: (1.03 / 1.15) ** 0.5 if i < 2 else 1.0)
    assert abs(r["H1"]["share_by_push"]["mean"] - 1) < 1e-9 and abs(r["H1"]["share_by_density_alone"]["mean"] - 1) < 1e-9 and r["H1"]["verdict"] == "explains at least half" and r["H4"]["verdict"] == "not the main cause", r
    r = fake(lambda i, p: p, lambda i: -0.09 if i < 2 else 0.0, lambda i: 1.0)
    assert abs(r["H1"]["share_by_push"]["mean"]) < 1e-9 and r["H1"]["verdict"] == "not the main cause" and abs(r["H4"]["signed_share"]["mean"] - 0.75) < 1e-9 and r["H4"]["verdict"] == "explains at least half", r
    r = fake(lambda i, p: 1.03 * ps, lambda i: 0.09 if i < 2 else 0.0, lambda i: 1.0)
    assert r["H1"]["verdict"] == "undecided" and r["H4"]["verdict"] == "not the main cause (wrong sign)", r
    assert [verdict(*q) for q in ((0.8, 0.2), (0.6, 0.2), (0.2, 0.2))] == ["explains at least half", "undecided", "not the main cause"]
    print("synthetic checks passed")


if __name__ == "__main__":
    if "--check" in sys.argv: check(); sys.exit()
    if "slices" in sys.argv: slices(); sys.exit()
    recs, res = json.loads((HERE / "runs.json").read_text()), {}
    for c in sorted(recs, key=lambda c: c != "base"):
        case = json.loads((HERE / f"cases/{c}.json").read_text())["dam_break"]
        w = case["wcsph"]
        r = res[c] = {"run": recs[c], "h_ratio": w["h_ratio"], "wall_velocity": w.get("wall_velocity", "mirror")} | run(c, case)
        if not r["reaches_window_end"]: continue
        c_lat = lattice(0.005, w["h_ratio"] * 0.005, w["wall_layers"], case["slab_layers"]).measure()[0]["far"]["push"]
        pr = rows("push.csv", c)
        wall = [q for q in pr if q["bin"] == "wall"]
        r["pairs"] = causes(pr, r["stagnation_mb"] * A.MB, c_lat) | {"lattice_constant": float(c_lat), "max_acceleration_error_m_s2": max(float(q["max_acceleration_error_m_s2"]) for q in wall)}
        r["wall_push_within_10mm_over_stagnation"] = A.stat(A.blocks([float(q["t_s"]) for q in wall if float(q["t_s"]) < 0.3 - 1e-6], [float(q["push_pa"]) + float(q["dissipation_pa"]) for q in wall if float(q["t_s"]) < 0.3 - 1e-6]) / (r["stagnation_mb"] * A.MB))
        if c != "base":
            r["effect_on_layer"] = A.judge(r, res["base"])
            if r["level"] and res["base"]["level"]:
                ch = r["effect_on_layer"]["layer"]
                s, u = -ch["change"] / res["base"]["layer"]["mean"], ch["uncertainty"] / res["base"]["layer"]["mean"]
                r["share_removed"] = {"mean": s, "uncertainty": u, "verdict": verdict(s, u)}
    res = A.m30.rounded(res)
    (HERE / "summary.json").write_text(json.dumps({"made_by": "LLM-built (R25/A20)", "window_s": [A.T0, A.T1], "runs": res}, indent=1) + "\n")
    print(json.dumps(res, indent=1))
