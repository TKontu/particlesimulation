"""Tests 4, 3, 2 and 5 of M1-059 (LLM-built, rules: RULES.md). `compare.py host` fills the raw runs of the host program (8 processes), `compare.py gpu` those of our
solver and of DualSPHysics (leased GPU); `compare.py` reads them all and writes summary.json and curves.json (report.py makes the tables and the plot). Finished raw runs are reused."""
import hashlib
import json
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

import dsph
import refterms as rt
import setups as st

HERE = Path(__file__).parent
DP, C, RHO = st.DP, st.C, st.RHO
STEP = 0.25 * 1.5 * DP / (1.1 * C)            # our time step [s]
LIM = dict(riemann_dissipation_limiter=True)
VW = dict(wall_density_prescribed_velocity=True)
KINDS = {"one": "one, over a wall particle", "one_between": "one, between four", "layer": "whole layer", "followed": "whole layer, followed"}
RUN2 = {"ours": {}, "ours, limiter": LIM, "ours, limiter, v_w": {**LIM, **VW}}
HOST2 = {"S": ("S", {}), "S, 1.5": ("S", dict(hr=1.5)), "ours + reset": ("ours", dict(reset_every=10)), "ours + reset, limiter": ("ours", dict(reset_every=10, limiter=True))}
STILL = [("lattice", 0.0, 0)] + [(f"{int(j * 100)} %, seed {k}", j, k) for j in (0.05, 0.1) for k in (1, 2, 3)]
SPEEDS = (0.2, 1.0, 2.0)
RUN5 = {"ours, ghost": {}, "ours, ghost, limiter": LIM, "ours, v_w": VW, "ours, v_w, limiter": {**LIM, **VW}}
HOST5 = {"S": ("S", {}), "S, 1.5": ("S", dict(hr=1.5)), "S without reset": ("S", dict(reset=False)), "S, other sign of the limiter": ("S", dict(flip=True)),
         **{f"ours, M1-055 at {a}{b}": ("ours", dict(wall_vdens=True, near=a * DP, limiter=bool(b))) for b in ("", ", limiter") for a in (1.0, 1.25)},
         **{f"ours, v_w + reset{b}": ("ours", dict(wall_vdens=True, reset_every=10, limiter=bool(b))) for b in ("", ", limiter")}}
NOPEN = {"D": 0, "D, no-penetration": 1}


def drift(u):
    return st.with_liquid(st.plate(), [0, 0, 1.5 * DP], [0, 0, -u]), np.array([0]), 4.5 * DP / u


def nudged(u):
    s = st.box()
    i = np.flatnonzero((np.round(s.x / DP - 0.5) == [5, 5, 0]).all(1))
    s.u[i, 2] = -u
    return s, i, 0.03


def outside(x):
    """liquid in or behind the walls; spray above their upper edge does not count"""
    return int((((x[:, 2] < 0) | (x[:, :2] < 0).any(1) | (x[:, :2] > st.NX * DP).any(1)) & (x[:, 2] < (st.NZ + 4) * DP)).sum())


# --- raw runs -------------------------------------------------------------------------------------------------------------------------

def host_jobs():
    for k in KINDS:
        for n, (code, o) in HOST2.items():
            s, i = st.layer_in(k)
            yield f"2a {k} | {n}", code, s, i, 0.03, o
    for n, j, seed in STILL:
        for m, (code, o) in HOST2.items():
            yield f"2b {n} | {m}", code, st.box(j, seed), np.arange(0), 0.1, o
    for place, f in (("alone", drift), ("in liquid", nudged)):
        for u in SPEEDS:
            for n, (code, o) in HOST5.items():
                yield f"5 {place} {u} | {n}", code, *f(u), o


def host(a):
    """one run of the host program: time, height and speed of the chosen particles, liquid in walls, fastest particle, vertical force on the walls, false pressure of the lowest layer"""
    name, code, s, ids, end, o = a
    low = np.flatnonzero(np.round(s.x[:, 2] / DP - 0.5) == 0)
    key = hashlib.sha256((json.dumps([name, code, end, o] + (["spray not counted"] if name.startswith("2a") else [])) + (HERE / "refterms.py").read_text()).encode() + s.x.tobytes() + s.u.tobytes() + s.rho.tobytes()).hexdigest()[:16]
    f = st.RAW / "host" / f"{key}.npz"
    if not f.exists():
        log, top = [], s.x[:, 2].max() + DP / 2

        def sample(t, q, r):
            fp = (C**2 * (q.rho[low] - RHO) - RHO * 9.81 * (top - q.x[low, 2])).mean() if len(low) else 0.0
            log.append([t, q.x[ids, 2].mean() / DP if len(ids) else 0, q.x[ids, 2].min() / DP if len(ids) else 0, q.u[ids, 2].mean() if len(ids) else 0,
                        outside(q.x), np.linalg.norm(q.u, axis=1).max(), r["wall_force"][2], fp])
        with np.errstate(all="raise", under="ignore"):
            try:
                (rt.run_ours if code == "ours" else rt.run_sphinxsys)(s, end, sample, **o)
            except FloatingPointError as e:
                print(name, "broke down:", e, flush=True)
        f.parent.mkdir(parents=True, exist_ok=True)
        np.savez(f, log=np.array(log))
        print(name, flush=True)
    return np.load(f)["log"]


def solver_log(r, s, ids):
    """the same columns from a run of our solver that tracked every particle"""
    x, u, rho = (np.array(r[k]) for k in ("pos", "vel", "rho"))
    low = np.flatnonzero(np.round(s.x[:, 2] / DP - 0.5) == 0)
    top = s.x[:, 2].max() + DP / 2
    z, v = x[:, ids, 2] / DP, u[:, ids, 2]
    fp = (C**2 * (rho[:, low] - RHO) - RHO * 9.81 * (top - x[:, low, 2])).mean(1) if len(low) else np.zeros(len(x))
    one = np.zeros(len(x))
    return np.column_stack([r["t"], z.mean(1) if len(ids) else one, z.min(1) if len(ids) else one, v.mean(1) if len(ids) else one, [outside(a) for a in x],
                            np.linalg.norm(u, axis=2).max(1), np.array(r["wall_force"])[:, 2], fp])


def solver_runs():
    jobs = []
    for k in KINDS:
        s, i = st.layer_in(k)
        jobs += [st.job(f"2a {k} | {n}", s, steps=int(0.03 / STEP), every=8, track=range(len(s.x)), **o) for n, o in RUN2.items()]
    for n, j, seed in STILL:
        s = st.box(j, seed)
        jobs += [st.job(f"2b {n} | {m}", s, steps=int(0.1 / STEP), every=20, track=range(len(s.x)), **RUN2[m]) for m in ("ours", "ours, limiter")]
    for place, f in (("alone", drift), ("in liquid", nudged)):
        for u in SPEEDS:
            s, i, end = f(u)
            jobs += [st.job(f"5 {place} {u} | {n}", s, steps=int(end / STEP), every=8, track=range(len(s.x)), **o) for n, o in RUN5.items()]
    return st.solver("runs", jobs)


def dsph_log(r, s, ids):
    """the same columns from DualSPHysics; ids are ours, matched by the start position"""
    f0 = r["frames"][0]
    x0 = np.column_stack([f0[f"Pos.{c}"] for c in "xyz"])
    pid = {i: int(f0["Idp"][np.linalg.norm(x0 - s.x[i], axis=1).argmin()]) for i in range(len(s.x))} if len(s.x) > 1 else {0: int(f0["Idp"][0])}
    low = [pid[i] for i in np.flatnonzero(np.round(s.x[:, 2] / DP - 0.5) == 0)]
    top, out = s.x[:, 2].max() + DP / 2, []
    for t, f in zip(r["t"], r["frames"]):
        at = {int(p): k for k, p in enumerate(f["Idp"])}
        m = [at[pid[i]] for i in ids if pid[i] in at]
        lo = [at[p] for p in low if p in at]
        x, u = (np.column_stack([f[f"{q}.{c}"] for c in "xyz"]) for q in ("Pos", "Vel"))
        p = C**2 * RHO / 7 * ((f["Rhop"][lo] / RHO) ** 7 - 1)
        out.append([t, x[m, 2].mean() / DP if m else np.nan, x[m, 2].min() / DP if m else np.nan, u[m, 2].mean() if m else np.nan, outside(x), np.linalg.norm(u, axis=1).max(), np.nan,
                    (p - RHO * 9.81 * (top - x[lo, 2])).mean() if lo else 0.0])
    return np.array(out)


def dsph_runs():
    out = {}
    for n, np_ in NOPEN.items():
        for k in ("one_between", "layer"):
            s, i = st.layer_in(k)
            out[f"2a {k} | {n}"] = dsph_log(dsph.run(f"2a_{k}_{np_}", 0.03, 0.001, np_, g=-9.81, liquid_box=True, x=s.x, u=s.u), s, i)
        for u in SPEEDS:
            for place, f in (("alone", drift), ("in liquid", nudged)):
                s, i, end = f(u)
                box = place == "in liquid"
                x = s.x if box else s.x + [6 * DP, 6 * DP, 0]
                r = dsph.run(f"5_{place.replace(' ', '_')}_{int(10 * u)}_{np_}", end, end / 100, np_, g=-9.81 if box else 0.0, liquid_box=box, x=x, u=s.u)
                s.x = x
                out[f"5 {place} {u} | {n}"] = dsph_log(r, s, i)
    for n, j, seed in (STILL[0], STILL[4]):
        s = st.box(j, seed)
        out[f"2b {n} | D"] = dsph_log(dsph.run(f"2b_{int(100 * j)}_{seed}", 0.1, 0.002, 0, g=-9.81, liquid_box=True, x=s.x, u=s.u), s, np.arange(0))
    return out


# --- tests 4 and 3: single evaluations -----------------------------------------------------------------------------------------------

def verdict(a, b, floor):
    """(equal or different, a over b) by the rules"""
    a, b = np.asarray(a, float), np.asarray(b, float)
    big = max(np.abs(a).max(), np.abs(b).max())
    same = big < floor or np.abs(a - b).max() <= 0.01 * big
    return "equal" if same else "different"


def sheets():
    x = np.vstack([st.grid(np.arange(8), np.arange(8), [0]), st.grid(np.arange(8), np.arange(8), [1])]) * DP
    e = np.zeros((0, 3))
    out = {}
    for what, v in (("approaching", 0.5), ("separating", -0.5)):
        u = np.zeros_like(x)
        u[:64, 2], u[64:, 2] = v, -v
        out[what] = rt.Setup(x, u, np.full(128, RHO), e, e, e, DP, C, RHO)
    return out


def flat3(h, u):
    d = 0.004
    p = st.plate(d, 14, 100.0, 885.0)
    a = np.array([[5 * i + i / 4 - 8, 5 * k + k / 4 - 8, h] for i in range(4) for k in range(4)]) * d
    n = np.tile([0.0, 0, 1], (16, 1))
    t = np.tile([1.0, 0, 0], (16, 1))
    s = st.with_liquid(p, a, u[0] * n - u[1] * t)  # the wall slides at u[1] along t: the same as liquid sliding the other way
    return s, n, t, None


def disk3(h, u):
    d, R = 0.004, 0.0805
    xw, n = [], []
    for k in range(3):
        r = R - (k + 0.5) * d
        a = np.arange(m := round(2 * np.pi * r / d)) * 2 * np.pi / m
        for z in (np.arange(10) + 0.5) * d:
            n.append(np.column_stack([np.cos(a), np.sin(a), 0 * a]))
            xw.append(r * n[-1] + [0, 0, z])
    xw, n = np.vstack(xw), np.vstack(n)
    om = u[1] / R
    a = 2 * np.pi * np.arange(16) / 16 + np.arange(16) % 4 / 4 * d / R
    rad = np.column_stack([np.cos(a), np.sin(a), 0 * a])
    x = (R + h * d) * rad
    x[:, 2] = (4 + np.arange(16) // 4 / 4) * d
    uw = om * np.column_stack([-xw[:, 1], xw[:, 0], 0 * xw[:, 0]])
    s = rt.Setup(x, u[0] * rad, np.full(16, 885.0), xw, n, uw, d, 100.0, 885.0, period=np.array([0, 0, 10 * d]))
    return s, rad, np.column_stack([-rad[:, 1], rad[:, 0], 0 * a]), ([0.0, 0, 0], [0.0, 0, 1], om)


MOTIONS = {"sliding 8.43 m/s": (0.0, 8.43), "approaching 0.2 m/s": (-0.2, 0.0), "approaching 2 m/s": (-2.0, 0.0), "receding 2 m/s": (2.0, 0.0)}
WALLS = {"flat": flat3, "disk": disk3}


def rate_jobs():
    jobs = [st.job(f"4 {k}{n}", s, **o) for k, s in sheets().items() for n, o in (("", {}), (", limiter", LIM))]
    for wn, f in WALLS.items():
        for h in (0.5, 1.0, 1.5):
            for m, u in MOTIONS.items():
                s, _, _, body = f(h, u)
                jobs += [st.job(f"3 {wn} {h} {m}{n}", s, body=body if u[1] else None, **o) for n, o in (("", {}), (", limiter", LIM))]
    return st.solver("rates", jobs)


def single(rates):
    t4, t3 = {}, []
    m = RHO * DP**3
    for k, s in sheets().items():
        q = rt.Pairs(s, 1.5 * DP)
        acc = {"ours, run": np.array(rates[f"4 {k}"]["acc"]), "ours, limiter, run": np.array(rates[f"4 {k}, limiter"]["acc"]),
               "S, evaluated": rt.sphinxsys(s, q)["dissipation"], "S, InterfaceState sign, evaluated": rt.sphinxsys(s, q, flip=True)["dissipation"]}
        t4[k] = {n: {"acceleration of the lower sheet [m/s2], + = towards the other": float(a[:64, 2].mean()), "work of the term [W], - = damping": float(m * (a * s.u).sum())} for n, a in acc.items()}
        t4[k]["density rate, S against ours"] = verdict(rt.sphinxsys(s, q)["drho_velocity"], rates[f"4 {k}"]["drho"], 0.1)
    for wn, f in WALLS.items():
        for h in (0.5, 1.0, 1.5):
            for mo, u in MOTIONS.items():
                s, n, t, _ = f(h, u)
                q = rt.Pairs(s, 1.5 * s.dp)
                a = {"ours": np.array(rates[f"3 {wn} {h} {mo}"]["acc"]), "ours, limiter": np.array(rates[f"3 {wn} {h} {mo}, limiter"]["acc"]),
                     "M1-056": rt.ours(s, q, limiter=True, normal_rule=True)["acc"], "S": rt.sphinxsys(s, q)["acc"], "S, other sign": rt.sphinxsys(s, q, flip=True)["acc"]}
                row = dict(wall=wn, height=h, motion=mo, push={k: float(rt.dot(v, n).mean()) for k, v in a.items()}, drag={k: float(rt.dot(v, t).mean()) for k, v in a.items()})
                row["against S"] = {k: verdict(a[k], a["S"], 1.0) for k in a if k != "S"}
                row["against S, other sign"] = {k: verdict(a[k], a["S, other sign"], 1.0) for k in ("ours, limiter", "M1-056")}
                sd = rt.sphinxsys(s, q)["drho_velocity"]
                row["density rate"] = {"ours, ghost": verdict(rates[f"3 {wn} {h} {mo}"]["drho"], sd, 0.1), "v_w over S": None if np.abs(sd).max() < 0.1 else float(rt.ours(s, q, wall_vdens=True)["drho"].sum() / sd.sum())}
                t3.append(row)
    return t4, t3


def all_terms():
    """everything at once: term by term, rms of the difference over rms of S"""
    s = st.box(0.1, 1)
    g = np.random.default_rng(2)
    s.u = g.uniform(-0.5, 0.5, s.x.shape)
    s.rho = s.rho + g.uniform(-5, 5, len(s.x))
    q = rt.Pairs(s, 1.5 * DP)
    b, out = rt.sphinxsys(s, q), {}
    f = rt.sphinxsys(s, q, flip=True)
    rms = lambda v: float(np.sqrt((np.asarray(v) ** 2).mean()))
    for n, a in (("ours, limiter", rt.ours(s, q, limiter=True)), ("M1-056", rt.ours(s, q, limiter=True, normal_rule=True)), ("ours", rt.ours(s, q))):
        out[n] = {k: {"rms ours": rms(a[k]), "rms S": rms(b[k]), "difference over larger": rms(a[k] - b[k]) / max(rms(a[k]), rms(b[k])),
                      "the same, S with the other sign": rms(a[k] - f[k]) / max(rms(a[k]), rms(f[k]))} for k in ("pressure", "dissipation", "viscosity", "drho_velocity", "drho_jump")}
    return out


# --- tests 2 and 5 ------------------------------------------------------------------------------------------------------------------

def sums():
    """density from the positions at the start, minus the hydrostatic density, as false pressure"""
    inside, normal = [], {}
    for k in KINDS:
        for depth in (0.1, 0.3, 0.6, 0.9):
            s, i = st.layer_in(k, depth)
            row = dict(kind=k, depth=depth)
            for hr in (1.3, 1.5):
                q = rt.Pairs(s, hr * DP)
                row[f"h {hr}"] = float((rt.density_sum(s, q, hr * DP)[i] / RHO - 1).mean())
            inside.append(row)
    for n, j, seed in STILL:
        s = st.box(j, seed)
        low = np.flatnonzero(np.round(st.box().x[:, 2] / DP - 0.5) == 0)
        for hr in (1.3, 1.5):
            q = rt.Pairs(s, hr * DP)
            fp = C**2 * (np.maximum(rt.density_sum(s, q, hr * DP), RHO) - s.rho)[low]
            normal[f"{n}, h {hr}"] = {"mean [Pa]": float(fp.mean()), "scatter [Pa]": float(fp.std()), "largest [Pa]": float(fp.max())}
    return inside, normal


def read2a(v):
    t, z, lo, n, um = v[:, 0], v[:, 1], v[:, 2], v[:, 4], v[:, 5]
    below = np.flatnonzero(lo < 0)
    out = len(below) == 0 or below[-1] < len(lo) - 1
    return {"pushed out": bool(out), "out at [ms]": float(1e3 * t[below[-1] + 1]) if out else None, "height at the end": float(z[-1]), "highest": float(z.max()), "end [ms]": float(1e3 * t[-1]),
            "liquid in walls at the end": int(n[-1]), "most liquid in walls": int(n.max()), "fastest [m/s]": float(um.max())}


def read2b(v, weight):
    k = (v[:, 0] >= 0.05) & (v[:, 0] <= 0.1)
    f = -v[k, 6] / weight
    return {"false pressure of the lowest layer [Pa]": float(v[k, 7].mean()), "floor force over weight": None if np.isnan(f).any() else float(f.mean()),
            "its swing (std)": None if np.isnan(f).any() else float(f.std()), "most liquid in walls": int(v[:, 4].max()), "fastest after 0.05 s [m/s]": float(v[k, 5].max())}


def read5(v):
    z = v[:, 2]
    k = int(np.nanargmin(z))
    return {"depth": float(-z[k]), "lost": bool(np.isnan(z).any() or z[-1] < -3), "still going in": bool(k == len(z) - 1), "height at the end": float(z[-1]), "speed at the end [m/s], + = away": float(v[-1, 3])}


def main():
    (st.RAW / "host").mkdir(parents=True, exist_ok=True)
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    jobs = list(host_jobs())
    if mode == "host":
        with Pool(8) as p:
            p.map(host, jobs, chunksize=1)
        return
    rates, runs = rate_jobs(), solver_runs()
    d = dsph_runs()
    if mode == "gpu":
        return
    log = {j[0]: host(j) for j in jobs} | d
    for k in runs:
        test, rest = k.split(" ", 1)
        s, i = st.layer_in(rest.split(" | ")[0]) if test == "2a" else (st.box(*next(a[1:] for a in STILL if a[0] == rest.split(" | ")[0])), np.arange(0)) if test == "2b" else \
            (drift if rest.startswith("alone") else nudged)(float(rest.split(" | ")[0].split()[-1]))[:2]
        log[k] = solver_log(runs[k], s, i)
    t4, t3 = single(rates)
    inside, normal = sums()
    weight = RHO * DP**3 * st.NX**2 * st.NZ * 9.81
    out = {"basis": "LLM-built (M1-059), not expert-reviewed; rules: RULES.md. 'ours' and 'D' were run; S, 'M1-055', 'M1-056' and '+ reset' were evaluated by refterms.py",
           "test 4": t4, "test 3": t3, "all terms at once": all_terms(), "test 2a, sum over rest density minus 1": inside, "test 2b, false pressure of the sum at once": normal,
           "test 2a": {k[3:]: read2a(v) for k, v in sorted(log.items()) if k.startswith("2a")}, "test 2b": {k[3:]: read2b(v, weight) for k, v in sorted(log.items()) if k.startswith("2b")},
           "test 5": {k[2:]: read5(v) for k, v in sorted(log.items()) if k.startswith("5")},
           "stopped runs of our solver": {k: v["stop"] for k, v in runs.items() if v["stop"]}}
    (HERE / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    keep = {k: v[:: max(1, len(v) // 150), :3].round(6).tolist() for k, v in sorted(log.items()) if k.startswith(("2a layer", "2a one_between", "5 alone 1.0"))}
    (HERE / "curves.json").write_text(json.dumps(keep) + "\n")


if __name__ == "__main__":
    main()
