#!/usr/bin/env python3
"""M1-092 summary by RULES.md (LLM-built). usage: analyse.py <runs dir of run_jobs.sh> <raw runs of M1-087> <raw M1-047 walldens>
Writes summary.json, records/, histories/, raw_sha256.txt and checks.png. With --baseline before the paths: only the stored runs are read and baseline.json is written.
The readings of count, wall and ring are those of M1-087 (M1-052, M1-055, M1-056 code); clumps as in M1-062/M1-072, at the plate instead of the disk."""
import gzip, hashlib, importlib.util, json, sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
only_baseline = sys.argv[1] == "--baseline"
raw, old, m47 = map(Path, sys.argv[2 if only_baseline else 1:][:3])
sys.path.insert(0, str(HERE.parent / "M1-055"))
import reading as W
DP, LX, LZ, LIQUID, DT = 0.005, 3.31, 0.05, 116000, 0.96 / 28161
GAP, LAYER, FORCE, CLUMPS = 0.0265, 0.065, 0.05, 0.05
SHARE, GROWTH, FEW = 0.1, 1.2, 0.001                                                     # guard: percent per step, last 0.1 s over the whole run, percent below which growth is not judged
n4 = lambda v: float(f"{v:.4g}")
load = lambda p: json.loads(Path(p).read_text())


def states(d): return [(round(float(f.stem[7:]), 3), np.fromfile(f, "<f4")[2:].reshape(-1, 7).astype(float)) for f in sorted(d.glob("state_t*.bin"))]


def clumps(d):
    """Liquid in front of the plate and less than two spacings from it, all states from 0.10 s together: share with other liquid nearer than half a spacing."""
    rows = []
    for t, a in states(d):
        if t < 0.1 - 1e-6: continue
        x = a[:, :3].copy(); x[:, 2] %= LZ
        n = (LX - x[:, 0] > 0) & (LX - x[:, 0] < 2 * DP)
        q = cKDTree(x, boxsize=[0, 0, LZ]).query(x[n], 2)[0][:, 1] / DP
        rows.append((t, n.sum(), (q < 0.5).sum(), *np.percentile(q, (10, 50)), q[np.abs(x[n, 1] - 6.0) < 0.1]))
    total = lambda k, pick=lambda t: True: sum(int(r[k]) for r in rows if pick(r[0]))
    late = lambda t: t > 0.86 - 1e-6
    axis = np.concatenate([r[5] for r in rows])
    return {"states": len(rows), "particles_per_state": n4(total(1) / len(rows)), "clump_share": n4(total(2) / total(1)), "last_0.1_s": n4(total(2, late) / total(1, late)), "worst_state": n4(max(r[2] / r[1] for r in rows)),
            "within_0.1_m_of_the_jet_axis": n4((axis < 0.5).mean()), "nearest_other_liquid_spacings_p10_p50_mean_of_states": [n4(np.mean([r[k] for r in rows])) for k in (3, 4)],
            "by_state_every_50_ms": [[r[0], int(r[1]), n4(r[2] / r[1])] for r in rows if round(1e3 * r[0]) % 50 == 0]}


def gap_later(d):
    """Not a limit: the wall gap of M1-055 in every 50 ms block from 0.15 s to 0.95 s (the limit is read over the first three)."""
    out = {}
    for t, a in states(d):
        if not 0.15 - 1e-6 < t < 0.95 - 1e-6: continue
        s = a - [W.DX, W.DY, 0, 0, 0, 0, 0]
        m, _ = W.S.State(s[:, :3], s[:, 3:6], s[:, 6], DP, W.H, W.LAYERS, W.NZ).measure()
        out.setdefault(int((t - 0.15) / 0.05 + 1e-6), []).append([m[k]["density"] for k in ("0", "1", "far")])
    v = [np.mean(out[k], 0) for k in sorted(out)]
    b = np.array([np.log(q[2] / ((q[0] + q[1]) / 2)) for q in v])
    return {"blocks_from_0.15_s": [n4(x) for x in b], "mean_from_0.20_s": n4(b[1:].mean()), "standard_deviation_of_blocks_from_0.20_s": n4(b[1:].std(ddof=1)), "half_range_from_0.20_s": n4(np.ptp(b[1:]) / 2)}


def guard_windows(d):
    g = np.loadtxt(d / "guard.csv", delimiter=",", skiprows=1)
    edges = [0.0] + [round(0.06 + 0.1 * k, 2) for k in range(10)]
    uses = lambda a, b: np.interp(b, g[:, 0], g[:, 1]) - (np.interp(a, g[:, 0], g[:, 1]) if a else 0.0)
    return {f"{a:.2f}-{b:.2f}": n4(100 * uses(a, b) * DT / (b - a) / LIQUID) for a, b in zip(edges, edges[1:])}


def wall_words(d):
    w = W.read(d)
    word = lambda v, u, limit: "kept" if abs(v) + u <= limit else "not kept" if abs(v) - u > limit else "cannot be told"
    words = {"wall gap": "cannot be told", "pressure layer": "cannot be told", "wall force": "cannot be told"}
    if "wall_gap" in w:
        words["wall gap"] = word(w["wall_gap"]["mean"], w["wall_gap"]["half_range"], GAP)
        if w["level"]: words |= {"pressure layer": word(w["pressure_layer"]["mean"], w["pressure_layer"]["half_range"], LAYER), "wall force": word(w["wall_force_over_momentum_flux"]["mean"] - 1, w["wall_force_over_momentum_flux"]["half_range"], FORCE)}
    short = lambda q: None if q is None else {"mean": n4(q["mean"]), "half_range": n4(q["half_range"]), "blocks": [n4(v) for v in q["blocks"]]}
    return {"level": w["level"], "why_not_level": w["why_not_level"], "wall_gap": short(w.get("wall_gap")), "pressure_layer": short(w.get("pressure_layer")), "wall_force": short(w.get("wall_force_over_momentum_flux"))}, words


STORED = {"map (M1-087)": old / "watch_jet_on_map", "map and guard (M1-087)": old / "watch_jet_on_guard"}
if only_baseline:
    res = {"made_by": "LLM-built (R26/A21), read from the stored runs of M1-087 before RULES.md"} | {k: {"clumps": clumps(d), "wall_gap_later": gap_later(d)} | ({"guard_percent_of_liquid_per_step": guard_windows(d)} if (d / "guard.csv").exists() else {}) for k, d in STORED.items()}
    (HERE / "baseline.json").write_text(json.dumps(res, indent=1) + "\n")
    print(json.dumps(res, indent=1)); sys.exit()
