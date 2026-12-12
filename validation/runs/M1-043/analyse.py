#!/usr/bin/env python3
"""M1-043 budget by RULES.md (LLM-built).
analyse.py --check              synthetic tracks with known shares
analyse.py collect <out_dir>    raw tracks and pair states -> budget.csv, rates.csv, box.csv, runs.json (one file read at a time)
analyse.py same <base dir> <M1-041 raw base dir>   -> baseline.json: the states are those of M1-041 bit for bit
analyse.py                      -> summary.json, from tracked files only"""
import csv, json, sys
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "M1-041")]
import state as S
import offline as O
TERMS = ["a", "b", "c", "d", "e_ghost", "e_jump", "t"]
T0, T1, START, GATE, NEAR, FAR = 0.15, 0.30, 0.06, 0.05, 0.01, (0.04, 0.06)
BINS = [n for n, _, _ in S.bins(O.DP)]


class Budget:
    """Feed the tracks in time order (every 1 ms): d, |y - axis|, g, sums (n, 7)."""
    def __init__(s): s.rows, s.rates, s.prev = [], [], None

    def feed(s, t, d, y, g, sums):
        n = len(d)
        if s.prev is None: s.g0, s.gs, s.ss, s.tc = g.copy(), np.full(n, np.nan), np.full((n, 7), np.nan), np.full(n, -1.0)
        ok, strip = np.isfinite(sums[:, 0]), y < S.HALF
        if s.prev is not None:                                     # rates over the last ms, by the place at its start
            t1, d1, st1, sum1 = s.prev
            for n_, a, b in S.bins(O.DP):
                m = st1 & (d1 >= a) & (d1 < b) & ok
                if m.any(): s.rates.append([f"{t1:.3f}", n_, int(m.sum()), *((sums[m] - sum1[m]).mean(0) / (t - t1))])
        if abs(t - START) < 1e-6: s.g06, s.s06 = g.copy(), sums.copy()
        up = d >= GATE
        s.tc[up], s.gs[up], s.ss[up] = t, g[up], sums[up]
        s.prev = (t, d, strip, sums.copy())
        if t < START - 1e-6: return
        far = strip & (d >= FAR[0]) & (d < FAR[1])
        near = strip & (d >= 0) & (d < NEAR)
        kf, kn = far & ok, near & ok
        if not kf.any() or not kn.any(): return
        gf = g[kf].mean()
        early = s.tc < START - 1e-6                                # counted from 0.06 s
        g_s, s_s = np.where(early, s.g06, s.gs), np.where(early[:, None], s.s06, s.ss)
        part = early[kn].mean()
        hist = np.where(early[kn], g_s[kn] - gf, 0).mean()
        entry = np.where(early[kn], 0, g_s[kn] - gf).mean()
        s.rows.append([f"{t:.3f}", "far", int(far.sum()), int(kf.sum()), gf, 0.0, s.g06[kf].mean(), s.g0[kf].mean(), *(sums[kf] - s.s06[kf]).mean(0), *s.s06[kf].mean(0)])
        s.rows.append([f"{t:.3f}", "near", int(near.sum()), int(kn.sum()), g[kn].mean() - gf, part, hist, entry, *(sums[kn] - s_s[kn]).mean(0), *np.where(early[kn][:, None], s.s06[kn], 0).mean(0)])


HEAD = ["case", "t_s", "region", "n", "n_followed", "gap", "part_from_start", "history", "entry_or_g0", *TERMS, *(k + "_before_0.06" for k in TERMS)]


def stat(b): return {"mean": float(np.mean(b)), "half_range": float(np.ptp(b) / 2)}


def blocks(t, v):
    t, v = np.asarray(t, float), np.asarray(v, float)
    return np.array([v[(t >= T0 + 0.05 * k - 1e-6) & (t < T0 + 0.05 * (k + 1) - 1e-6)].mean(0) for k in range(3)])


def verdict(s, u):
    if s - u >= 0.5: return "main source"
    if s + u < 0: return "works against the gap"
    return "not the main source" if s + u < 0.5 else "undecided"


def shares(rows, region):
    """rows: budget rows without the case name."""
    q = [r for r in rows if r[1] == region and T0 - 1e-6 < float(r[0]) < T1 - 1e-6]
    b = blocks([r[0] for r in q], [[float(x) for x in r[2:]] for r in q])      # 3 blocks x columns
    gap = b[:, 2]
    part = {"f_history": b[:, 4], **{k: b[:, 6 + i] for i, k in enumerate(TERMS)}}
    part["e"] = part.pop("e_ghost") + part.pop("e_jump")
    if region == "near": part["entry"] = b[:, 5]
    part["unexplained"] = gap - sum(part.values())
    out = {"gap": stat(gap), "not_followed": float(1 - (b[:, 1] / b[:, 0]).min()), "part_of_region_counted_from_0.06_s": stat(b[:, 3]), "shares": {}}
    for k, v in part.items():
        s = stat(v / gap.mean())
        out["shares"][k] = s | {"amount": float(v.mean())} | ({} if k in ("entry", "unexplained") else {"verdict": verdict(s["mean"], s["half_range"])})
    out["e_parts"] = {k: stat(b[:, 6 + TERMS.index(k)] / gap.mean()) for k in ("e_ghost", "e_jump")}
    if region == "near": out["terms_before_0.06_s_of_the_particles_counted_from_there"] = {k: float(b[:, 13 + i].mean()) for i, k in enumerate(TERMS)}
    if region == "far": out["terms_before_0.06_s"] = {k: float(b[:, 13 + i].mean()) for i, k in enumerate(TERMS)} | {"g_at_0": float(b[:, 5].mean())}
    return out


def check():
    """A uniform stream towards the wall that slows near it; every particle gets known rates far, near and during the start."""
    rng = np.random.default_rng(1)
    n, k = 60000, 25.0
    d0, y = rng.uniform(0.005, 1.0, n), rng.uniform(0, 0.02, n)
    up, down = np.array([0.02, 0.0, -0.01, 0.06, 0.0, 0.0, 0.003]), np.array([0.1, 0.0, -0.05, 0.2, 0.7, 0.05, 0.0])   # 1/s beyond 50 mm and within
    start, g0 = 0.1, 0.0
    b, g, sums = Budget(), np.full(n, g0), np.zeros((n, 7))
    d = d0.copy()
    gone = y > 0.0195
    for ms in range(301):
        b.feed(ms * 1e-3, d, y, g.copy(), np.where(gone[:, None], np.nan, sums))
        r = np.where((d >= GATE)[:, None], up, down) + (np.array([0, 0, 0, 0, 0, 0, start]) if ms < 60 else 0)
        sums += r * 1e-3; g = g0 + sums.sum(1); d = np.where(d > GATE, d - 2.8e-3, d * np.exp(-k * 1e-3))
    f, w = shares(b.rows, "far"), shares(b.rows, "near")
    ok = []
    # far: particles there have been beyond 50 mm almost all the time
    ok.append(("far, history = start rate x 0.06 s", abs(f["shares"]["f_history"]["amount"] - 0.06 * (up.sum() + start)) < 2e-3))
    ok.append(("far, d", abs(f["shares"]["d"]["amount"] - up[3] * (0.225 - 0.06)) < 2e-3))
    # near: the time since the gate, from the gap itself; the terms must come in the ratio of their rates
    s = w["shares"]
    since = s["e"]["amount"] / (down[4] + down[5])
    ok.append(("near, a:b:c:d:e as put in", max(abs(s[q]["amount"] / since - v) for q, v in (("a", 0.1), ("b", 0), ("c", -0.05), ("d", 0.2), ("e", 0.75), ("t", 0))) < 2e-3))   # up to 1 ms of the outer rates
    ok.append(("both close", max(abs(q["shares"]["unexplained"]["mean"]) for q in (f, w)) < 1e-3))
    ok.append(("e named main source, c against", s["e"]["verdict"] == "main source" and s["c"]["verdict"] == "works against the gap" and s["d"]["verdict"] == "not the main source"))
    ok.append(("not followed seen", f["not_followed"] == 0 and w["not_followed"] == 0))
    # a layer stuck at the wall since the start, with the gap it had at 0.06 s, must come out as history
    b, g, d = Budget(), np.where(d0 < 0.03, 0.1, 0.02), np.where(d0 < 0.03, 0.005, 0.05)
    for ms in range(301): b.feed(ms * 1e-3, d, y, g, np.zeros((n, 7)))
    q = shares(b.rows, "near")["shares"]
    ok.append(("stuck layer is history", q["f_history"]["verdict"] == "main source" and abs(q["f_history"]["mean"] - 1) < 1e-9))
    # the lattice has no gap rate at rest, and a uniform approach to the wall gives e_ghost = the wall part of the sum rate
    z = (np.arange(10) + 0.5) * O.DP
    x = np.stack(np.meshgrid(S.LX - (np.arange(24) + 0.5) * O.DP, S.AXIS + (np.arange(-14, 14) + 0.5) * O.DP, z, indexing="ij"), -1).reshape(-1, 3)
    v = np.zeros_like(x); v[:, 0] = 1.0
    s_, r = O.rates(x, v, np.full(len(x), S.RHO), v, 3.4e-5, shift=0)
    m = O.regions(s_)
    near1 = r["e_ghost"][m["0"]]
    ok.append(("approach: ghost adds density next to the wall only", near1.min() > 10 and abs(r["e_ghost"][m["4"]]).max() == 0 and abs(r["b"]).max() == 0 and abs(r["c"]).max() == 0))
    for n_, o in ok: print("ok  " if o else "FAIL", n_)
    sys.exit(0 if all(o for _, o in ok) else 1)


def collect(out):
    bud, rat, box, rec = [], [], [], {}
    for j in sorted((HERE / "cases").glob("*.json")):
        c, o = j.stem, out / j.stem
        if not (o / "rc").exists(): continue
        b = Budget()
        for f in sorted(o.glob("track_t*.bin")):
            q = np.fromfile(f, "<f4")[1:].reshape(-1, 15).astype(float)
            b.feed(float(f.stem[7:]), S.LX - q[:, 0], np.abs(q[:, 1] - S.AXIS), np.log1p(q[:, 6] / S.RHO) - q[:, 7], q[:, 8:])
        fm = lambda r: [x if isinstance(x, (str, int)) else f"{x:.6g}" for x in r]
        bud += [[c] + fm(r) for r in b.rows]
        for k in range(-1, 3):                                      # -1: the early time 0.06-0.15 s
            lo, hi = (START, T0) if k < 0 else (T0 + 0.05 * k, T0 + 0.05 * (k + 1))
            for n in BINS:
                q = np.array([r[2:] for r in b.rates if r[1] == n and lo - 1e-6 < float(r[0]) < hi - 1e-6], float)
                if len(q): rat.append([c, f"{lo:.2f}", n] + fm([float(x) for x in (q[:, :1] * q[:, 1:]).sum(0) / q[:, 0].sum()]))
        for f in sorted(o.glob("pair_t*.bin")):
            a, *_ = O.read_pair(f)
            if float(f.stem[6:]) < 0.05 - 1e-6: continue
            m, _ = S.State(a[:, :3], a[:, 3:6], a[:, 6], O.DP, O.H, O.LAYERS, O.NZ, c == "shepard").measure()
            box += [[c, f.stem[6:], n, q["n"]] + fm([float(q[k]) for k in ("p", "u2", "push", "density")]) for n, q in m.items()]
        r = {"rc": int((o / "rc").read_text())}
        if (o / "r.json").exists(): r |= {k: v for k, v in json.loads((o / "r.json").read_text()).items() if k != "params"}
        rec[c] = r
    for name, head, rows in (("budget.csv", HEAD, bud), ("rates.csv", ["case", "from_s", "bin", *TERMS], rat), ("box.csv", ["case", "t_s", "bin", "n", "p_mean_pa", "speed2_mean_m2_s2", "push_pa", "density"], box)):
        with open(HERE / name, "w") as o: csv.writer(o, lineterminator="\n").writerows([head] + rows)
    (HERE / "runs.json").write_text(json.dumps(rec, indent=1) + "\n")


def same(new, old):
    r = {}
    for f in sorted(old.glob("state_t*.bin")):
        x, v, rho, v1, *_ = S.read_state(f)
        g = new / f.name.replace("state", "pair")
        if g.exists():
            a, b, *_ = O.read_pair(g)
            r[f.stem[7:]] = bool(np.array_equal(a, np.column_stack([x, v, rho])) and np.array_equal(b[:, 3:6], v1))
    (HERE / "baseline.json").write_text(json.dumps({"states_identical_to_M1-041_raw": r}, indent=1) + "\n")
    print(r)


def box_gaps(rows):
    den = {n: blocks(*zip(*[(float(r["t_s"]), float(r["density"])) for r in rows if r["bin"] == n])) for n in ("0", "1", "far")}
    return np.log(den["far"] / ((den["0"] + den["1"]) / 2)), -np.log(den["far"]), den


def evaluate():
    bud, box = list(csv.reader(open(HERE / "budget.csv")))[1:], list(csv.DictReader(open(HERE / "box.csv")))
    res, keep = {}, {}
    for c in dict.fromkeys(r[0] for r in bud):
        rows = [r[1:] for r in bud if r[0] == c]
        if float(rows[-1][0]) < T1 - 2e-3: res[c] = {"level": "stopped"}; continue
        wall, jet, den = box_gaps([r for r in box if r["case"] == c])
        near, far = shares(rows, "near"), shares(rows, "far")
        keep[c] = {"wall_gap": (wall, blocks(*zip(*[(r[0], float(r[4])) for r in rows if r[1] == "near"]))), "whole_jet_gap": (jet, blocks(*zip(*[(r[0], float(r[4])) for r in rows if r[1] == "far"])))}
        res[c] = {"box_density_near": stat((den["0"] + den["1"]) / 2), "box_density_far": stat(den["far"]),
                  "wall_gap": near | {"box_value": stat(wall), "g_over_box": float(near["gap"]["mean"] / wall.mean())},
                  "whole_jet_gap": far | {"box_value": stat(jet), "g_over_box": float(far["gap"]["mean"] / jet.mean())}}
    for c in keep:
        if c == "base" or "base" not in keep: continue
        for k in ("wall_gap", "whole_jet_gap"):
            for name, i in (("box", 0), ("g", 1)):
                a, b = keep["base"][k][i], keep[c][k][i]
                s, u = 1 - b.mean() / a.mean(), (np.ptp(a) + np.ptp(b)) / 2 / abs(a.mean())
                word = "falls by at least half" if s - u >= 0.5 else "does not fall by half" if s + u < 0.5 else "undecided"
                res[c][k][f"fall_against_base_{name}"] = {"share": float(s), "uncertainty": float(u), "word": word}
    def rnd(x): return {k: rnd(v) for k, v in x.items()} if isinstance(x, dict) else [rnd(v) for v in x] if isinstance(x, list) else float(f"{x:.4g}") if isinstance(x, float) else x
    (HERE / "summary.json").write_text(json.dumps({"made_by": "LLM-built (R25/A23)", "runs": rnd(res)}, indent=1) + "\n")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--check"]: check()
    elif sys.argv[1:2] == ["collect"]: collect(Path(sys.argv[2]))
    elif sys.argv[1:2] == ["same"]: same(Path(sys.argv[2]), Path(sys.argv[3]))
    else: evaluate()
