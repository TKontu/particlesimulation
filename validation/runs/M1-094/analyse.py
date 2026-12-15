#!/usr/bin/env python3
"""M1-094 summary by RULES.md (LLM-built). usage: analyse.py <runs dir of run_jobs.sh> <raw runs of M1-087> <raw M1-047 walldens>
Writes summary.json, records/, histories/, raw_sha256.txt and checks.png.
The readings of count, wall and ring are those of M1-087/M1-092 (M1-052, M1-055, M1-056 code); clumps as in M1-062/M1-072/M1-092."""
import gzip, hashlib, importlib.util, json, sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
raw, old, m47 = map(Path, sys.argv[1:4])
sys.path.insert(0, str(HERE.parent / "M1-055"))
import reading as W
DP, LX, LZ, LIQUID, DT = 0.005, 3.31, 0.05, 116000, 0.96 / 28161
GAP, LAYER, FORCE, CLUMPS = 0.0265, 0.065, 0.05, 0.05
SHARE, GROWTH, FEW = 0.1, 1.2, 0.001  # guard: percent per step, last 0.1 s over whole run, percent below which growth is not judged
n4 = lambda v: float(f"{v:.4g}")
load = lambda p: json.loads(Path(p).read_text())


def states(d):
    return [(round(float(f.stem[7:]), 3), np.fromfile(f, "<f4")[2:].reshape(-1, 7).astype(float)) for f in sorted(d.glob("state_t*.bin"))]


def clumps(d):
    """Liquid in front of the plate and less than two spacings from it, all states from 0.10 s together: share with other liquid nearer than half a spacing."""
    rows = []
    for t, a in states(d):
        if t < 0.1 - 1e-6:
            continue
        x = a[:, :3].copy()
        x[:, 2] %= LZ
        n = (LX - x[:, 0] > 0) & (LX - x[:, 0] < 2 * DP)
        q = cKDTree(x, boxsize=[0, 0, LZ]).query(x[n], 2)[0][:, 1] / DP
        rows.append((t, n.sum(), (q < 0.5).sum(), *np.percentile(q, (10, 50)), q[np.abs(x[n, 1] - 6.0) < 0.1]))
    total = lambda k, pick=lambda t: True: sum(int(r[k]) for r in rows if pick(r[0]))
    late = lambda t: t > 0.86 - 1e-6
    axis = np.concatenate([r[5] for r in rows])
    return {
        "states": len(rows),
        "particles_per_state": n4(total(1) / len(rows)),
        "clump_share": n4(total(2) / total(1)),
        "last_0.1_s": n4(total(2, late) / total(1, late)),
        "worst_state": n4(max(r[2] / r[1] for r in rows)),
        "within_0.1_m_of_the_jet_axis": n4((axis < 0.5).mean()),
        "nearest_other_liquid_spacings_p10_p50_mean_of_states": [n4(np.mean([r[k] for r in rows])) for k in (3, 4)],
        "by_state_every_50_ms": [[r[0], int(r[1]), n4(r[2] / r[1])] for r in rows if round(1e3 * r[0]) % 50 == 0],
    }


def gap_later(d):
    """Not a limit: the wall gap of M1-055 in every 50 ms block from 0.15 s to 0.95 s (the limit is read over the first three)."""
    out = {}
    for t, a in states(d):
        if not 0.15 - 1e-6 < t < 0.95 - 1e-6:
            continue
        s = a - [W.DX, W.DY, 0, 0, 0, 0, 0]
        m, _ = W.S.State(s[:, :3], s[:, 3:6], s[:, 6], DP, W.H, W.LAYERS, W.NZ).measure()
        out.setdefault(int((t - 0.15) / 0.05 + 1e-6), []).append([m[k]["density"] for k in ("0", "1", "far")])
    v = [np.mean(out[k], 0) for k in sorted(out)]
    b = np.array([np.log(q[2] / ((q[0] + q[1]) / 2)) for q in v])
    return {
        "blocks_from_0.15_s": [n4(x) for x in b],
        "mean_from_0.20_s": n4(b[1:].mean()),
        "standard_deviation_of_blocks_from_0.20_s": n4(b[1:].std(ddof=1)),
        "half_range_from_0.20_s": n4(np.ptp(b[1:]) / 2),
    }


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
        if w["level"]:
            words |= {
                "pressure layer": word(w["pressure_layer"]["mean"], w["pressure_layer"]["half_range"], LAYER),
                "wall force": word(w["wall_force_over_momentum_flux"]["mean"] - 1, w["wall_force_over_momentum_flux"]["half_range"], FORCE),
            }
    short = lambda q: None if q is None else {"mean": n4(q["mean"]), "half_range": n4(q["half_range"]), "blocks": [n4(v) for v in q["blocks"]]}
    return {
        "level": w["level"],
        "why_not_level": w["why_not_level"],
        "wall_gap": short(w.get("wall_gap")),
        "pressure_layer": short(w.get("pressure_layer")),
        "wall_force": short(w.get("wall_force_over_momentum_flux")),
    }, words


STORED = {"map (M1-087)": old / "watch_jet_on_map", "map and guard (M1-087)": old / "watch_jet_on_guard"}

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

for d in ("records", "histories"):
    (HERE / d).mkdir(exist_ok=True)
src = (HERE.parent / "M1-056/analyse.py").read_text()
R56, keep = {"__file__": str(HERE.parent / "M1-056/analyse.py"), "__name__": "m56"}, sys.argv
sys.argv = ["", ".", "."]
exec(compile(src[:src.index("VOLATILE")], "M1-056/analyse.py", "exec"), R56)
sys.argv = keep
spec = importlib.util.spec_from_file_location("m52", HERE.parent / "M1-052/analyse.py")
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)
M.HERE = HERE
before = load(HERE.parent / "M1-087/summary.json")
MASS, PUSH = 997 * DP**3, 997 * 2.8**2 * 0.1 * 0.05 * 0.96


def count(d, case):
    """Liquid behind the plate, read as in M1-087/M1-092."""
    b = np.loadtxt(d / "count.csv", delimiter=",", skiprows=1, usecols=(0, 1, 2, 3), ndmin=2)
    (HERE / "histories" / f"{case}_count.csv.gz").write_bytes(
        gzip.compress(("t_s,beyond\n" + "".join(f"{t:.6f},{int(n)}\n" for t, n in b[14::29, :2])).encode(), mtime=0)
    )
    j = load(d / "r.json") if (d / "r.json").exists() else {}
    out = {
        "rc": int((d / "rc").read_text()),
        "most_any_step": int(b[:, 1].max()),
        "at_end": int(b[-1, 1]),
        "deepest_spacings": n4(max(b[:, 3].max(), 0) / DP),
        "last_time_s": n4(b[-1, 0]),
    } | {k: j.get(k) for k in ("steps", "dt_s", "max_speed_m_s", "wall_time_s", "peak_device_bytes")}
    if b[:, 1].max() > 0:
        M.gz = lambda *a: None
        r = M.jet(d, case, m47 / "p.csv", "walldens")
        out |= {
            "word": r["count"]["word"],
            "most_every_ms": r["count"]["most_at_once"],
            "most_by_80_ms": r["count"]["most_by_80_ms"],
            "still_a_jet_until_ms": r["jet"]["still_a_jet_until_ms"],
        }
        a = np.loadtxt(d / "beyond.csv", delimiter=",", skiprows=1, ndmin=2)
        if a.size > 0:
            a = a[np.lexsort((a[:, 0], a[:, 1]))]
            k = (a[:-1, 1] == a[1:, 1]) & (a[1:, 0] - a[:-1, 0] == 1)
            way, flown = (a[1:, 2] - a[:-1, 2])[k].sum(), 5e-4 * (a[1:, 5] + a[:-1, 5])[k].sum()
            e = a[a[:, 0] == a[:, 0].max()]
            out |= {
                "way_into_the_plate_by_velocity": n4(flown / way) if k.any() and way != 0 else None,
                "different_particles": len(set(a[:, 1])),
                "distance_from_the_jet_axis_at_end_m_p10_50_90": [n4(v) for v in np.percentile(np.abs(e[:, 3] - 6.0), (10, 50, 90))],
                "speed_at_end_m_s_p50": n4(np.median(np.linalg.norm(e[:, 5:8], axis=1))),
                "at_or_below_rest_density_at_end": n4((e[:, 8] <= 997.0).mean()),
            }
    else:
        out |= {"word": "kept", "most_every_ms": 0}
    return out


def guard(d):
    g = load(d / "guard.json")
    w = guard_windows(d)
    whole, last = 100 * g["share_of_liquid_per_step"], w["0.86-0.96"]
    ever, push = 100 * g["liquid_particles_ever_put_back"] / LIQUID, 100 * abs(sum(t["impulse_n_s"][0] for t in g["totals"])) / PUSH
    uses, moved, taken = g["uses"], sum(t["moved_m"] for t in g["totals"]), sum(t["impulse_n_s"][0] for t in g["totals"])
    ok = {
        "uses per step at most 0.1 %": whole <= SHARE,
        "ever put back at most 1 %": ever <= 1,
        "impulse at most 1 %": push <= 1,
        "no growth": last < FEW or (last <= GROWTH * whole and last <= SHARE),
    }
    return {
        "uses": uses,
        "percent_of_liquid_per_step": n4(whole),
        "last_0.1_s": last,
        "last_over_whole": n4(last / whole) if whole else None,
        "by_window": w,
        "particles_ever_put_back": g["liquid_particles_ever_put_back"],
        "percent_ever_put_back": n4(ever),
        "most_uses_of_one_particle": g["most_uses_of_one_particle"],
        "percent_of_jet_impulse": n4(push),
        "mean_way_per_use_m, margin off": n4(moved / uses - 5e-8) if uses else None,
        "way_by_velocity": n4(taken / uses / MASS * DT / (moved / uses - 5e-8)) if uses and (moved / uses - 5e-8) != 0 else None,
        "limits_met": ok,
        "word": "a backstop" if all(ok.values()) else "not a backstop",
    }


jets = {}
for name, d, case in (
    *[(n, p, None) for n, p in STORED.items()],
    ("map, tangent shift", raw / "jet_map_tangent", "jet_map_tangent"),
    ("map, guard, tangent shift", raw / "jet_guard_tangent", "jet_guard_tangent"),
):
    wall, words = wall_words(d)
    b = before["jet"]["map and guard" if "guard" in name else "map"]
    c = {"word": b["count"]["word"], "most_every_ms": b["count"]["most_at_once"], "at_end": b["count"]["at_end"]} if case is None else count(d, case)
    q = clumps(d)
    jets[name] = {
        "count": c,
        "wall": wall,
        "words": {"liquid behind the plate": c["word"], **words, "clumps below 5 %": "kept" if q["clump_share"] < CLUMPS else "not kept"},
        "clumps": q,
        "wall_gap_later": gap_later(d),
        "guard": guard(d) if (d / "guard.json").exists() else None,
    }
    if case and (d / "guard.json").exists():
        (HERE / "records" / f"{case}_guard.json").write_text((d / "guard.json").read_text())

ring = {}
p = raw / "ring_2mm_tangent/r.json"
c = load(p)
if "case_path" in c:
    c["case_path"] = Path(c["case_path"]).name
(HERE / "records/ring_2mm_tangent.json").write_text(json.dumps(c) + "\n")
c = c["couette"]
v, deep = R56["ring"](p), c["wall_map"]["deepest_oil_in_a_wall_spacings"]
ring["map (M1-087)"] = {k: before["ring"]["2 mm, map"][k] for k in ("drag_D", "drag_D_28ms", "fastest_m_s", "deepest_oil_in_a_wall_spacings", "ms_per_step")}
ring["map, tangent shift"] = {
    "drag_D": v["D"],
    "drag_D_28ms": v["D_28ms"],
    "fastest_m_s": v["fastest_m_s"],
    "deepest_oil_in_a_wall_spacings": n4(deep),
    "ms_per_step": n4(1e3 * c["wall_time_s"] / c["steps"]),
    "words": {"drag 0.75 to 1.25": v["right"], "no oil deeper than 0.5 spacings": deep <= 0.5},
}
res = {
    "made_by": "LLM-built (R26/A24); not expert-reviewed; one run per setting",
    "code_revision_of_the_ring_run": load(p)["code_revision"],
    "jet": jets,
    "ring_2mm": ring,
    "device_time_h": n4(sum(jets[k]["count"]["wall_time_s"] or 0 for k in list(jets)[2:]) / 3600 + c["wall_time_s"] / 3600),
}
(HERE / "summary.json").write_text(json.dumps(res, indent=1) + "\n")
digest = lambda f: hashlib.sha256(f.read_bytes()).hexdigest()
(HERE / "raw_sha256.txt").write_text("".join(f"{digest(f)}  {f.relative_to(raw)}\n" for f in sorted(raw.glob("*/*")) if f.name not in ("log", "rc")))

# --- plot
INK, SOFT, GRID = "#0b0b0b", "#52514e", "#e1e0d9"
COL = dict(zip(jets, ("#1baf7a", "#4a3aa7", "#eb6834", "#2a78d6")))
plt.rcParams.update({
    "font.size": 10, "text.color": INK, "axes.edgecolor": GRID, "axes.labelcolor": SOFT,
    "xtick.color": SOFT, "ytick.color": SOFT, "figure.facecolor": "#fcfcfb", "axes.facecolor": "#fcfcfb",
    "axes.spines.top": False, "axes.spines.right": False,
})
fig, ax = plt.subplots(1, 3, figsize=(12.5, 4.1), constrained_layout=True)
for name, d in (("map (M1-087)", STORED["map (M1-087)"]), ("map, tangent shift", raw / "jet_map_tangent")):
    b = np.loadtxt(d / "count.csv", delimiter=",", skiprows=1, usecols=(0, 1))
    ax[0].plot(b[::29, 0], b[::29, 1], color=COL[name], lw=2)
for name, q in jets.items():
    if q["guard"]:
        w = q["guard"]["by_window"]
        ax[1].plot([np.mean([float(v) for v in k.split("-")]) for k in w], list(w.values()), color=COL[name], lw=2, marker="o", ms=4)
    s = np.array(q["clumps"]["by_state_every_50_ms"])
    ax[2].plot(s[:, 0], 100 * s[:, 2], color=COL[name], lw=2, ls="--" if "M1-087" in name and "guard" in name else "-")
for a, y, text in ((ax[0], 4, "limit 4"), (ax[1], SHARE, "limit 0.1 (mean of the run)"), (ax[2], 100 * CLUMPS, "limit 5")):
    a.axhline(y, color=SOFT, lw=1, ls=":")
    a.annotate(text, (0, y), xytext=(0, 3), textcoords="offset points", color=SOFT)
    a.set_xlabel("time [s]")
    a.grid(axis="y", color=GRID, lw=0.6)
    a.set_axisbelow(True)
    a.set_xlim(0, 0.97)
for a, t in zip(ax, ("Particles behind the plate, no guard", "Liquid the guard acts on per step [%]", "Clumped liquid at the plate [%]")):
    a.set_title(t, loc="left", fontsize=11)
for a in ax:
    a.set_ylim(bottom=0)
fig.legend([plt.Line2D([], [], color=c, lw=2) for c in COL.values()], list(COL), loc="outside lower center", ncol=4, frameon=False)
fig.savefig(HERE / "checks.png", dpi=130, metadata={"Software": None})
print(json.dumps(res, indent=1))
