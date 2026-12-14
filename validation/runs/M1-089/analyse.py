#!/usr/bin/env python3
"""Analysis of M1-089 by RULES.md: analyse.py RAW_OF_M1_058 RAW_OF_M1_081 RAW_OF_M1_086 RAW_OF_M1_085_LONG [premises] -> summary.json, cut.png, series.png. LLM-built.
Cover and level: the functions of validation/runs/M1-086/analyse.py; oil in walls: those of M1-058. Read from there and not copied. With "premises" only the first DualSPHysics frames are read."""
import csv, hashlib, importlib.util, json, math, pathlib, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from scipy.spatial import cKDTree
from split import F, Split

here = pathlib.Path(__file__).resolve().parent
dsph, raw81, raw86, raw85 = (pathlib.Path(a).resolve() for a in sys.argv[1:5])
CENTRE = {0.002: 0.1384, 0.004: 0.1364}
FLOOR = 0.394 * 0.104 - 0.080 * 0.064                                                   # m2, housing without the tank
EARLY, LAST, LATE = (0.10, 0.145), (0.15, 0.155), (0.165, 0.30)
KNOWN = json.loads((here.parent / "M1-086/summary.json").read_text())


def cut(code, start, end):
    assert code.count(end) == 1 and (start is None or code.count(start) == 1), (start, end)
    code = code.split(end)[0]
    return code if start is None else start + code.split(start)[1]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


code = (here.parent / "M1-086/analyse.py").read_text()
sys.path[:0] = [str(here.parent / "M1-086"), str(here.parent / "M1-058")]
M = {"__file__": str(here.parent / "M1-086/x.py")}
keep, sys.argv = sys.argv, ["x", "x", "x", "0", "x", "/dev/null", "/dev/null"]
exec(cut(code, None, "\ntwo = Run("), M)
exec(cut(code, "# ---- measure, level, entry, inside", "\ndef over("), M)
W = load("m058", here.parent / "M1-058/analyse.py")                                     # shape, geometry, read
sys.argv = keep
num, mean = M["num"], M["mean"]


# ---- the states: time, places and velocities in our axes
def theirs(dp):
    d = dsph / f"splash_mdbc_{1e3 * dp:.0f}mm"
    t = {int(r[0]): float(r[1]) for r in csv.reader((d / "run/RunPARTs.csv").read_text().splitlines(), delimiter=";") if r and r[0].isdigit()}
    return [(f, t[int(f.stem.split("_")[1])]) for f in sorted((d / "vtk").glob("fluid_*.vtk"))]


def mine(files):
    return [(f, float(np.frombuffer(f.open("rb").read(16), "<f8")[1])) for f in files]


def load_state(f):
    if f.suffix == ".vtk":
        a = W.read(f)
        return a["points"].astype(float)[:, [0, 2, 1]], a["Vel"].astype(float)[:, [0, 2, 1]]
    a = F.state(f)[1]
    return a[:, :3], a[:, 3:6]


class One:
    """What rows() of M1-086 needs, for one state and the start it is compared with."""
    def __init__(self, dp, t, x0, x):
        self.dp, self.t, self.x = dp, [0.0, t], [x0, x]


def look(job):
    """All measures of one state."""
    f, t, f0, dp = job
    c = np.array([0.134, CENTRE[dp], 0.052])
    (p0, _), (p, v) = load_state(f0), load_state(f)
    r = M["rows"](One(dp, t, p0 - c, p - c))[1]
    _, in_disk, in_wall, in_house, tank = W.shape(p[:, [0, 2, 1]], W.geometry(dp))
    mL = dp**3 * 1e6
    free = ~tank & (in_disk == 0) & (in_house == 0)
    r |= dict(in_the_disk_mL=float((in_disk > 0).sum() * mL), in_the_tank_or_its_wall_mL=float(tank.sum() * mL), in_the_housing_wall_mL=float((in_house > 0).sum() * mL), out_of_the_run_mL=float((len(p0) - len(p)) * mL))
    r["missing_oil_as_level_mm"] = 1e3 * float((len(p0) - free.sum()) * dp**3 / FLOOR)
    r["sinking_mm"] = -r["left_mean_mm"]
    r["sinking_without_missing_oil_mm"] = r["sinking_mm"] - r["missing_oil_as_level_mm"]
    r["gap"] = r["low_outer"] - r["low_middle"]
    r["patches_covered"] = 1 - r["patch_bare"]
    x = p - c
    s, an, w = M["polar"](x)
    near = np.flatnonzero((in_disk == 0) & (np.abs(x[:, 2]) < M["HALF"] + 2 * dp) & (s < 2 * dp))
    layer = w & (s > 0) & (s < dp) & (np.abs(an) < M["REST"])
    r["clumps_near_the_disk"] = float((cKDTree(p).query(p[near], 2)[0][:, 1] < 0.5 * dp).mean()) if len(near) else 0.0
    r["fastest_m_s"] = float(np.linalg.norm(v, axis=1).max())
    r["speed_in_the_layer_m_s"] = float(np.linalg.norm(v[layer], axis=1).mean()) if layer.any() else np.nan
    return r


def apart(job):
    f, t, f0, dp = job
    return dict(t=t) | Split(load_state(f0)[0], dp, [0.134, CENTRE[dp], 0.052])(load_state(f)[0])


# ---- the rules
def at(rows, w):
    return [r for r in rows if w[0] - 1e-3 <= r["t"] <= w[1] + 1e-3]


def halves(rows, w):
    r = at(rows, w)
    return [r, r[:len(r) // 2], r[len(r) // 2:]]


def by_points(o, d):
    return "the same in both" if abs(d - o) <= 0.10 else "lower in ours" if o < d else "lower in DualSPHysics"


def by_size(o, d, there):
    a, b = o >= there, d >= there
    if not a and not b:
        return "in neither"
    if a and b and 0.5 <= d / o <= 2:
        return "the same in both"
    if a and not b and d < o / 2:
        return "only in ours"
    if b and not a and o < d / 2:
        return "only in DualSPHysics"
    return "cannot be told"


SIGNS = dict(cover=(["fixed", "with_inside", "patches_covered"], by_points), gap=(["gap"], lambda o, d: by_size(o, d, 0.10)), sinking=(["sinking_without_missing_oil_mm", "sinking_mm"], lambda o, d: by_size(o, d, 1.0)))


def words(ours, their, w):
    out = {}
    for sign, (keys, rule) in SIGNS.items():
        got = {k: [rule(mean([r[k] for r in a]), mean([r[k] for r in b])) for a, b in zip(halves(ours, w), halves(their, w)) if a and b] for k in keys}
        every = {v for q in got.values() for v in q}
        out[sign] = dict(word=every.pop() if len(every) == 1 else "cannot be told", by_reading_whole_first_half_second_half=got)
    return out


def digest(files):
    return hashlib.sha256("".join(hashlib.sha256(f.read_bytes()).hexdigest() + "\n" for f in files).encode()).hexdigest()


def main():
    run = {("ours", 0.002): mine(sorted(raw81.glob("both_2mm/state_*.bin"))[:61]), ("ours", 0.004): mine(sorted(raw86.glob("both_4mm/state_*.bin"))), ("dualsphysics", 0.002): theirs(0.002), ("dualsphysics", 0.004): theirs(0.004)}
    later = mine([raw85 / f"state_{k:03}.bin" for k in range(61, 201)])
    name = lambda k: f"{k[0]}_{1e3 * k[1]:.0f}mm"
    # ---- premises
    first = {}
    for dp in CENTRE:
        order = lambda x: x[np.lexsort(np.round(x / dp - 0.5).T)]
        a, b = (order(load_state(run[k, dp][0][0])[0]) for k in ("ours", "dualsphysics"))
        assert len(a) == len(b)
        first[f"{1e3 * dp:.0f}mm"] = dict(particles=len(a), largest_difference_m=float(np.abs(a - b).max()))
    jobs = {k: [(f, t, q[0][0], k[1]) for f, t in q if t > 0.04] for k, q in run.items() if k[0] == "ours" or "premises" not in sys.argv}
    with ProcessPoolExecutor(4) as pool:
        R = {k: list(pool.map(look, q)) for k, q in jobs.items()}
        over = lambda rows, w: {q: num(mean([r[q] for r in at(rows, w)])) for q in rows[0] if q != "t"}
        for dp, n in ((0.002, "2mm"), (0.004, "4mm")):                                  # the published numbers of M1-086
            for w, q in ((EARLY, "before"), (LATE, "after")):
                got, want = over(R["ours", dp], w), KNOWN["means"][n][q]
                assert all(got[k] == v or (got[k] != got[k]) for k, v in want.items()), (n, q, {k: (got[k], v) for k, v in want.items() if got[k] != v})
        print(json.dumps(first), "published numbers of M1-086 repeated: 2 and 4 mm, both windows")
        if "premises" in sys.argv:
            return
        B = {k: list(pool.map(apart, q)) for k, q in jobs.items()}
        B["long"] = B["ours", 0.002] + list(pool.map(apart, [(f, t, run["ours", 0.002][0][0], 0.002) for f, t in later]))

    # ---- A
    pairs = [("2mm", EARLY), ("2mm", LAST), ("4mm", EARLY), ("4mm", LATE)]
    side = [dict(spacing=n, from_s=w[0], to_s=w[1], words=words(*(R[c, float(n[0]) / 1e3] for c in ("ours", "dualsphysics")), w),
                 **{c: dict(states=len(at(R[c, float(n[0]) / 1e3], w)), **over(R[c, float(n[0]) / 1e3], w), cover_lowest_highest=[num(f([r["fixed"] for r in at(R[c, float(n[0]) / 1e3], w)])) for f in (min, max)]) for c in ("ours", "dualsphysics")}) for n, w in pairs]
    # ---- B
    long = B["long"]
    late = [r for r in long if r["t"] >= 0.5349]
    worst = max(long, key=lambda r: r["loss"])
    assert num(worst["loss"], 2) == 0.042

    def word(r):
        s = {k: r[k] / r["loss"] for k in ("surface", "edge", "spread", "holes", "rest")}
        w = "spread" if s["spread"] >= 0.5 else "bookkeeping" if s["surface"] + s["edge"] >= 2 / 3 and s["spread"] < 1 / 3 and abs(s["rest"]) + s["holes"] <= 0.25 else "cannot be told"
        return dict(word=w, share_of_the_loss={k: num(v) for k, v in s.items()})
    avg = {k: mean([r[k] for r in late]) for k in late[0]}
    both = [word(avg), word(worst)]
    b = dict(word=both[0]["word"] if both[0]["word"] == both[1]["word"] else "cannot be told", mean_from_0_535_s={k: num(v, 4) for k, v in avg.items()} | both[0], worst_state={k: num(v, 4) for k, v in worst.items()} | both[1],
             largest_spread_alone=num(max(r["spread"] for r in long)), series=dict(columns=list(long[0]), rows=[[num(v) for v in r.values()] for r in long[::4]]),
             beside={name(k): {f"{w[0]}_to_{w[1]}_s": {q: num(mean([r[q] for r in at(B[k], w)])) for q in B[k][0] if q != "t"} for w in (EARLY, LATE) if at(B[k], w) and not (k == ("dualsphysics", 0.002) and w == LATE)} for k in run})
    out = dict(note="LLM-built, not expert-reviewed. Rules: RULES.md. DualSPHysics is a comparison, not the truth. No flow is compared with the measurement.", premises=dict(first_frames=first, published_numbers_of_m1_086_repeated=True),
               side_by_side=side, fixed_region=b, series={name(k): dict(columns=["t_s", "cover", "gap", "sinking_mm", "sinking_without_missing_oil_mm"], rows=[[num(r[q]) for q in ("t", "fixed", "gap", "sinking_mm", "sinking_without_missing_oil_mm")] for r in q_]) for k, q_ in R.items()},
               sha256_of_the_list_of_digests={name(k): dict(files=len(q), sha256=digest([f for f, _ in q])) for k, q in run.items()} | dict(m1_085=dict(files=len(later), sha256=digest([f for f, _ in later]))))
    (here / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    import pictures89
    pictures89.draw(here, run, R, B, load_state, CENTRE)


if __name__ == "__main__":
    main()
