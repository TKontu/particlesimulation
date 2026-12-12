#!/usr/bin/env python3
"""M1-042: reading and push at sensor 1 over the measured median, and the share of the excess the reading error explains, by RULES.md (LLM-built).
Usage: evaluate.py --check (synthetic, known answers) | evaluate.py (tracked files only -> summary.json)"""
import csv, gzip, json, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "M1-027")]
import corner as K  # noqa: E402
import compare as R27  # noqa: E402
WINDOWS = {"10-88": (10, 88), "0-10": (0, 10)}
MAIN = "box_10mm"


def verdict(s, u): return "at least half" if s - u >= 0.5 else "less than half" if s + u < 0.5 else "undecided"


def median(a, b, shift=0.0): return 1e3 * R27.med_integral(a + shift, b + shift) / (b - a)


def mean(x, p, a, b): return 1e3 * R27.integral(x, p, a, b) / (b - a)


def table(name, case):
    rs = [r for r in csv.DictReader(open(HERE / name)) if r["case"] == case]
    return [{k: float(v) if k != "case" else v for k, v in r.items()} for r in rs]


def history(case):
    with gzip.open(HERE / "histories" / f"{case}.csv.gz", "rt") as f: q = list(csv.reader(f))
    a = np.array([[float(v) if v else 0.0 for v in r] for r in q[1:]])
    col = {n: a[:, i] for i, n in enumerate(q[0])}
    return col["t_s"], col["p_s1_pa"] / 100, col["pa_s1_pa"] / 100


def series(push, C):
    """-> {definition: (reading, push)} in mb against time, every push over its lattice constant."""
    at = {h: [r for r in push if r["height_m"] == h] for h in K.HEIGHTS}
    g = lambda h, k: np.array([r[k] for r in at[h]]) / 100
    out = {f"box_{round(1e3 * h)}mm": (g(h, "reading_pa"), g(h, "push_pa") / C[h][0]) for h in K.HEIGHTS}
    out["wall_patch_10mm"] = (g(0.01, "reading_pa"), g(0.01, "wall_push_pa") / C[0.01][1])
    out["box_10mm_with_dissipation"] = (g(0.01, "reading_pa"), (g(0.01, "push_pa") + g(0.01, "dissipation_pa")) / C[0.01][0])
    return np.array([r["t_s"] for r in at[0.01]]), out


def shares(x, ser, a, b, M, probes):
    """One run, one window: level of reading and push in mb and the share of the excess, per definition."""
    out = {}
    for n, (r, p) in ser.items():
        r, p = mean(x, r, a, b), mean(x, p, a, b)
        out[n] = {"reading": r, "push": p, "share": (r - p) / (r - M)}
    k = out[MAIN]["push"] / out[MAIN]["reading"]
    for n, r in probes.items(): out[n] = {"reading": r, "push": r * k, "share": r * (1 - k) / (r - M)}
    return out


def one(t, ser, hist, arrival, a, b):
    x, (ht, line, area) = 1e3 * (t - arrival), hist
    hx = 1e3 * (ht - arrival)
    probes = {"line_probe": mean(hx, line, a, b), "area_probe": mean(hx, area, a, b)}
    M = median(a, b)
    main = shares(x, ser, a, b, M, probes)
    half = [shares(x[i::2], {n: (r[i::2], p[i::2]) for n, (r, p) in ser.items()}, a, b, M, probes)[MAIN]["share"] for i in (0, 1)]
    ref = [shares(x, {MAIN: ser[MAIN]}, a, b, median(a, b, s), {})[MAIN]["share"] for s in (R27.EARLY, R27.LATE)]
    return {"definitions": main, "share_even_odd_frames": half, "share_early_late_tests": ref, "line_probe_at_frame_times": mean(x, np.interp(x, hx, line), a, b)}


def combine(runs):
    """-> the share, its uncertainty (sum of four parts) and the verdict word over the runs that cover the window."""
    s = np.array([r["definitions"][MAIN]["share"] for r in runs])
    names = list(runs[0]["definitions"])
    by = {n: float(np.mean([r["definitions"][n]["share"] for r in runs])) for n in names}
    u = {"between_runs": float(np.ptp(s) / 2), "between_definitions": max(abs(by[n] - by[MAIN]) for n in names),
         "frame_sampling": max(abs(np.diff(r["share_even_odd_frames"])[0]) / 2 for r in runs), "measured_alignment": max(abs(np.diff(r["share_early_late_tests"])[0]) / 2 for r in runs)}
    tot = float(sum(u.values()))
    return {"runs": len(runs), "share": float(s.mean()), "uncertainty": tot, "parts": u, "share_by_definition": by, "verdict": verdict(s.mean(), tot) if len(runs) > 1 else "undecided (fewer than two runs)"}


def balance(rows, arrival, a, b, L, Hb):
    """Window mean of the momentum balance of one box, mb on the wall patch. needed = push on the wall that the momentum of the fluid calls for."""
    q = [r for r in rows if r["length_m"] == L and r["height_m"] == Hb and a <= 1e3 * (r["t_s"] - arrival) <= b]
    t = np.array([r["t_s"] for r in q])
    m = {k: float(np.trapezoid([r[k] for r in q], t) / np.ptp(t) / 100) for k in ("wall", "far", "floor", "top", "flux_far", "flux_top", "sum_ma")}
    m["momentum_change"] = (q[-1]["momentum"] - q[0]["momentum"]) / float(np.ptp(t)) / 100
    m["needed"] = m["momentum_change"] - sum(m[k] for k in ("far", "floor", "top", "flux_far", "flux_top"))
    m["largest_pair_sum_error"] = max(abs(r["wall"] + r["far"] + r["floor"] + r["top"] - r["sum_ma"]) for r in q) / 100
    return m


def check():
    C = K.constants()
    for D in (0.3, 0.1):                                        # still water in the corner, both corners: reading = push = rho g depth
        s = K.lattice(lambda y: K.RHO * K.G * (D - y))
        for h in K.HEIGHTS:
            want, b = K.RHO * K.G * (D - h / 2), s.box(h)
            assert abs(b["reading"] / want - 1) < 1e-9 and abs(b["push"] / C[h][0] / want - 1) < 0.005 and abs(s.patch(h)[0] / C[h][1] / want - 1) < 0.005 and abs(b["density"] - 1) < 2e-3, (D, h, b, s.patch(h))
            assert abs(b["dissipation"]) < 1e-9 and b["empty"] == 0
        for q in K.CONTROL:
            c = s.control(*q)
            assert abs(c["sum_ma"]) < 0.002 * K.RHO * K.G * D, c
    thin = K.lattice(lambda y: 0 * y + 5000.0, stretch=1.1, gravity=0.0)   # particles 10 % further apart than their density says: the push follows density squared
    b = thin.box(0.01)
    assert abs(b["reading"] - 5000) < 1e-6 and abs(b["push"] / C[0.01][0] / 5000 - b["density"] ** 2) < 0.02 and b["density"] < 0.97, b
    g = np.random.default_rng(1)                                 # disordered and moving: the faces add up to the particles' accelerations; right corner = mirrored left corner
    d, y, z = (np.arange(30) + 0.5) * K.DP, (np.arange(20) + 0.5) * K.DP, (np.arange(10) + 0.5) * K.DP
    x = np.stack(np.meshgrid(d, y, z, indexing="ij"), -1).reshape(-1, 3)
    x = np.abs(x + g.normal(0, 0.0008, x.shape)); v = g.normal(0, 0.5, x.shape); rho = K.RHO + g.uniform(-0.5, 3, len(x))
    left = K.Corner(x, v, rho, left=True)
    right = K.Corner(np.c_[K.LX - x[:, 0], x[:, 1:]], np.c_[-v[:, 0], v[:, 1:]], rho)
    for q in K.CONTROL:
        c, e = left.control(*q), right.control(*q)
        assert abs(c["wall"] + c["far"] + c["floor"] + c["top"] - c["sum_ma"]) < 1e-6 * abs(c["wall"]) and all(abs(c[k] - e[k]) < 1e-6 * abs(c["wall"]) for k in c), (c, e)
    t = 0.44 + 0.001 * np.arange(95)                             # the share: a reading of 1.6 medians that should be 1.3 has half its excess explained
    arr, M = 0.4421, median(10, 88)
    def fake(r, p):
        n = np.ones(95)
        ser = {k: (r * M * n, p * M * n) for k in ("box_5mm", "box_10mm", "box_15mm", "wall_patch_10mm", "box_10mm_with_dissipation")}
        ht = np.linspace(0.42, 0.56, 4000)
        return one(t, ser, (ht, r * M * np.ones(4000), r * M * np.ones(4000)), arr, 10, 88)
    r = fake(1.6, 1.3)
    assert all(abs(q["share"] - 0.5) < 1e-9 for q in r["definitions"].values()) and abs(r["line_probe_at_frame_times"] / M - 1.6) < 1e-9, r
    assert combine([fake(1.6, 1.1)] * 2)["verdict"] == "at least half" and combine([fake(1.6, 1.55)] * 2)["verdict"] == "less than half"
    assert combine([fake(1.6, 1.2), fake(1.6, 1.45)])["verdict"] == "undecided" and combine([fake(1.6, 1.1)])["verdict"].startswith("undecided")
    w = [{"t_s": a, "length_m": 0.04, "height_m": 0.01, "momentum": -1000 * (a - 0.45), "wall": 300.0, "far": -500.0, "floor": 20.0, "top": 30.0, "flux_far": -900.0, "flux_top": 50.0, "sum_ma": -150.0} for a in t]
    q = balance(w, arr, 10, 88, 0.04, 0.01)
    assert abs(q["needed"] - (-1000 + 1300) / 100) < 1e-9 and q["largest_pair_sum_error"] < 1e-9, q
    print("synthetic checks passed")


def main():
    C, recs, res = K.constants(), json.loads((HERE / "runs.json").read_text()), {"runs": {}}
    src = {"nom": "3090_0/dp5_c50_nom_r1", "p1e-6": "3090_0/dp5_c50_p1e-6", "m2e-5": "3090_0/dp5_c50_m2e-5"}
    cover, bins = {w: [] for w in WINDOWS}, []
    for c in recs:
        hist = history(c)
        arrival = float(hist[0][np.argmax(hist[1] > 5)])         # 500 Pa, M1-021's rule
        push, bal = table("push.csv", c), table("balance.csv", c)
        t, ser = series(push, C)
        o = res["runs"][c] = {"M1-021_run": src[c], "stopped": recs[c]["rc"] != 0, "arrival_s": arrival, "windows": {}}
        for w, (a, b) in WINDOWS.items():
            if 1e3 * (min(t[-1], hist[0][-1]) - arrival) < b: continue
            x = 1e3 * (t - arrival)
            k = (x >= a) & (x <= b)
            r = one(t, ser, hist, arrival, a, b)
            cover[w].append(r)
            f = lambda n, h=0.01: np.array([q[n] for q in push if q["height_m"] == h])[k]
            o["windows"][w] = r | {"frames": int(k.sum()), "density": float(f("density").mean()), "reading_times_density_squared": float((f("reading_pa") * f("density") ** 2).mean() / 100), "largest_empty_part": float(f("empty").max()),
                                   "push_yy": mean(x, np.array([q["push_yy_pa"] for q in push if q["height_m"] == 0.01]) / 100 / C[0.01][0], a, b),
                                   "wall_viscous": float(f("wall_viscous_pa").mean() / 100), "wall_patch_raw": float(f("wall_push_pa").mean() / 100),
                                   "balance": {f"{round(1e3 * L)}x{round(1e3 * Hb)}mm": balance(bal, arrival, a, b, L, Hb) for L, Hb in K.CONTROL}}
        x = 1e3 * (t - arrival)
        bins.append([[mean(x, ser[MAIN][i], a, b) / median(a, b) if x[-1] >= b else None for a, b in zip(R27.BINS, R27.BINS[1:])] for i in (0, 1)]
                    + [[mean(1e3 * (hist[0] - arrival), hist[1], a, b) / median(a, b) if 1e3 * (hist[0][-1] - arrival) >= b else None for a, b in zip(R27.BINS, R27.BINS[1:])]])
    for w, (a, b) in WINDOWS.items():
        if not cover[w]: continue
        q = res[w] = {"measured_median_mb": median(a, b)} | combine(cover[w])
        q["over_measured_median"] = {n: {k: [float(f([r["definitions"][n][k] / median(a, b) for r in cover[w]])) for f in (np.mean, np.min, np.max)] for k in ("reading", "push")} for n in cover[w][0]["definitions"]}
        if w == "0-10": q["verdict"] = "side result, no verdict: " + q["verdict"]
    res["over_measured_median_against_time"] = {"bins_ms": R27.BINS, "runs": {c: dict(zip(("reading_box", "push_box", "line_probe"), b)) for c, b in zip(recs, bins)}}
    res["lattice_constants"] = {str(h): [float(v) for v in q] for h, q in C.items()}
    out = {"made_by": "LLM-built (R25/A22, M1-042); rules in RULES.md; pressures in mb; not the accepted metric, which has failed"} | R27.rounded(res)
    (HERE / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "runs"}, indent=1))


if __name__ == "__main__": check() if "--check" in sys.argv else main()
