#!/usr/bin/env python3
"""Premise 1 of M1-078, host only: what the switch would reach in the stored 2 mm run of M1-073. LLM-built.
usage: premises.py RAW_OF_M1_073 WALLS_2MM.bin -> premises.json   (WALLS: m1068-watch walls on the 2 mm case)"""
import json, pathlib, subprocess, sys, types
import numpy as np
from scipy.spatial import cKDTree
import surface as S

here = pathlib.Path(__file__).resolve().parent
F = types.ModuleType("forecast")
F.__file__ = str(here / "x.py")
exec(subprocess.run(["git", "show", "2659dfe:validation/runs/M1-064/forecast.py"], cwd=here, check=True, capture_output=True, text=True).stdout, F.__dict__)
DP, RHO0, C0 = 0.002, 885.0, 100.0
MASS, H = RHO0 * DP**3, 1.5 * DP
r3 = lambda v: float(f"{v:.3g}")


def films():
    """Oil layers on a flat wall and free films on the rest lattice, unit spacing: which layers are in the region."""
    k, out = np.arange(-6, 7), {}
    grid = lambda ys: np.stack([a.ravel() for a in np.meshgrid(k, ys, k, indexing="ij")], 1).astype(float)
    for name, layers, wall in [(f"on_a_wall_{n}_layers", n, True) for n in range(1, 7)] + [("free_film_1_layer", 1, False), ("free_film_5_layers", 5, False)]:
        x = grid(np.arange(layers) + 0.5)
        w = grid(np.array([-0.5, -1.5, -2.5])) if wall else np.zeros((0, 3))
        c = S.classify(x, np.ones(len(x)), w, 1.0, 1.0)
        mid = (x[:, 0] == 0) & (x[:, 2] == 0)
        o = np.argsort(x[mid, 1])
        out[name] = dict(lambda_from_the_bottom=[r3(v) for v in c["lam"][mid][o]], surface=c["surface"][mid][o].tolist(), region=c["region"][mid][o].tolist())
    return out


def oil_force(x, p, rho, i):
    """Acceleration of particle i by suction of oil pairs as it is, and what the switch would take away from it."""
    near = [j for j in cKDTree(x).query_ball_point(x[i], 2 * H) if j != i]
    d = x[near] - x[i]
    g = -S.slope_over_r(np.linalg.norm(d, axis=1), H)[:, None] * d * (MASS / rho[near])[:, None] * 2 / rho[i]
    mean = (rho[near] * p[i] + rho[i] * p[near]) / (rho[i] + rho[near])
    return (g * np.minimum(mean, 0)[:, None]).sum(0), (g * p[i]).sum(0)


if __name__ == "__main__":
    raw, w = pathlib.Path(sys.argv[1]) / "both_2mm", np.fromfile(sys.argv[2], "<f8").reshape(-1, 4)
    q = np.genfromtxt(raw / "replay.csv", delimiter=",", names=True)
    ids = np.unique(q["id"]).astype(int)
    over = json.loads((raw / "record.json").read_text())["first_exceed_slot_and_step"][1]
    states, hits, cells, where = {}, [], {}, np.arange(0, 100, 10)
    for name in ["state_010", "state_016", "state_020", "state_024", "state_026", "state_027", "state_028", "state_029", "state_999"]:
        t, a = F.state(raw / f"{name}.bin")
        x, p = a[:, :3], a[:, 6]
        rho, walls, speed = RHO0 + p / C0**2, F.walls_at(w, t), np.linalg.norm(a[:, 3:6], axis=1)
        c = S.classify(x, rho, walls, DP, MASS)
        sw, at = S.switched(p, c["region"]), F.places(a, DP)
        r, z = np.hypot(x[:, 0] - F.C[0], x[:, 1] - F.C[1]), np.abs(x[:, 2] - F.C[2])
        off = np.hypot(np.maximum(r - F.RAD, 0), np.maximum(z - F.WID / 2, 0))
        above = x[:, 1] > 0.078 + 3 * DP
        row = states[name] = dict(t_s=r3(t), surface_particles=int(c["surface"].sum()))
        for n, m in dict(all_oil=speed >= 0, bath=at["bath"], rim_dipped=at["rim_dipped"], rim_above=at["rim_above"], within_3_spacings_of_the_disk_above_the_level=(off < 3 * DP) & above, in_walls=at["in_walls"], above_9_m_s=speed > 9).items():
            neg = m & (p < 0)
            row[n] = dict(particles=int(m.sum()), in_region=r3(c["region"][m].mean()), under_suction=int(neg.sum()), switched=int((sw & m).sum()), share_of_suction_switched=r3(p[sw & m].sum() / p[neg].sum())) if neg.any() else dict(particles=int(m.sum()), under_suction=0)
        row["region_other_if_upper_limit_0_8"] = int((S.classify(x, rho, walls, DP, MASS, high=0.8)["region"] != c["region"]).sum())
        # For the steps between the states: how often oil with so many oil and wall neighbours is in the region.
        if t > 0.12:
            tx, tw = cKDTree(x), cKDTree(walls)
            some = np.flatnonzero((off < 4 * DP) & (p < 0))
            no, nw = tx.query_ball_point(x[some], 2 * H, return_length=True) - 1, tw.query_ball_point(x[some], 2 * H, return_length=True)
            for o, b, reg in zip(no, nw, c["region"][some]):
                k = cells.setdefault((int(o) // 4, int(b) // 10), [0, 0]); k[0] += 1; k[1] += bool(reg)
        if name in ("state_028", "state_029", "state_999"):
            for i in ids:
                s = q[q["id"] == i]
                b = s[np.argmin(np.abs(s["t_s"] - t))]
                if abs(b["t_s"] - t) > 1.5e-5:
                    continue
                e, j = cKDTree(x).query([b["x"], b["y"], b["z"]])
                if e > 0.2 * DP:
                    continue
                as_is, taken = oil_force(x, p, rho, j)
                hits.append(dict(id=int(i), state=name, pressure_pa=r3(p[j]), lam=r3(c["lam"][j]), surface=bool(c["surface"][j]), in_region=bool(c["region"][j]), switched=bool(sw[j]),
                                 suction_from_oil_m_s2=[r3(v) for v in as_is], check_replay_m_s2=[r3(b[f"suction_oil_{k}"]) for k in "xyz"], the_switch_would_take_m_s2=[r3(v) for v in taken * sw[j]]))
    dt, path = float(np.diff(np.unique(q["t_s"]))[0]), []
    for i in ids:
        s = q[(q["id"] == i) & (q["step"] <= over)]
        total = np.stack([s[f"dv_dt_{k}"] for k in "xyz"], 1)
        mid = np.stack([s["u"], s["v"], s["w"]], 1) + 0.5 * dt * total
        work = {n: (np.stack([s[f"{n}_{k}"] for k in "xyz"], 1) * mid).sum(1) * dt for n in ("suction_oil", "suction_wall")}
        got = [cells.get((int(o) // 4, int(b) // 10), [0, 0]) for o, b in zip(s["oil_neighbours"], s["wall_neighbours"])]
        outside = np.array([1 - g[1] / g[0] if g[0] >= 20 else np.nan for g in got])
        path.append(dict(id=int(i), most_oil_neighbours=int(s["oil_neighbours"].max()), oil_neighbours_median=float(np.median(s["oil_neighbours"])), steps_without_a_like=int(np.isnan(outside).sum()), likely_share_of_steps_outside_the_region=r3(np.nanmean(outside)) if np.isfinite(outside).any() else None,
                         work_j_kg={n: r3(v.sum()) for n, v in work.items()}, likely_size_of_the_work_the_switch_reaches_j_kg={n: r3(np.nansum(np.abs(v) * outside)) for n, v in work.items()}))
    doc = dict(note="LLM-built. Host only, stored data of M1-073 both_2mm; no run. Between the stored states the neighbours are not known: 'likely' takes the share of oil near the disk under suction with as many oil and wall neighbours that was outside the region in the states from 0.12 s.",
               films_on_the_rest_lattice=films(), states=states, fast_particles_in_stored_states=hits, fast_particles_on_their_path=path)
    (here / "premises.json").write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps(doc, indent=1))
