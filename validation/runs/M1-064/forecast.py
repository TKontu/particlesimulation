#!/usr/bin/env python3
"""Premise 3 of M1-064, host only: what the density reset would make of stored M1-065 states. LLM-built.
usage: forecast.py M1_065_RAW WALLS_2MM.bin -> forecast.json   (WALLS: walls/main.rs on the 2 mm case)"""
import json, math, pathlib, sys
import numpy as np
from scipy.spatial import cKDTree

here = pathlib.Path(__file__).resolve().parent
C, RAD, WID, DEEP, OMEGA, RAMP = np.array([0.134, 0.1384, 0.052]), 0.0805, 0.025, 0.0604, 104.71975511965977, 0.1
HOUSING, TANK = np.array([0.394, 0.266, 0.104]), (np.array([0.264, 0.0, 0.02]), np.array([0.344, 0.266, 0.084]))
RHO0, C0, G = 885.0, 100.0, 9.81
EXIT = math.degrees(math.acos(DEEP / RAD))


def shape(q):
    return np.where(q < 2, (1 - 0.5 * q) ** 4 * (2 * q + 1), 0.0)                    # Wendland C2 over its value at 0


def lattice(h_ratio=1.5):
    k = np.arange(-4, 5)
    return shape(np.sqrt((np.stack(np.meshgrid(k, k, k)) ** 2).sum(0)) / h_ratio).sum()


def walls_at(w, t):
    """The disk (group 1) turned about z to its angle at time t."""
    a = 0.5 * OMEGA * t * t / RAMP if t < RAMP else 0.5 * OMEGA * RAMP + OMEGA * (t - RAMP)
    x, m = w[:, :3].copy(), w[:, 3] == 1
    d = x[m, :2] - C[:2]
    x[m, 0], x[m, 1] = C[0] + math.cos(a) * d[:, 0] - math.sin(a) * d[:, 1], C[1] + math.sin(a) * d[:, 0] + math.cos(a) * d[:, 1]
    return x


def summed(x, walls, dp, part=20000):
    """Kernel sum over its lattice value for every liquid particle; the share of the walls beside it."""
    h, trees = 1.5 * dp, (cKDTree(x), cKDTree(walls))
    got = [np.zeros(len(x)), np.zeros(len(x))]
    for s, t in zip(got, trees):
        for a in range(0, len(x), part):                                             # bounded memory
            q = cKDTree(x[a:a + part]).sparse_distance_matrix(t, 2 * h, output_type="coo_matrix")
            s[a:a + part] = np.bincount(q.row, shape(q.data / h), minlength=len(x[a:a + part]))
    # sparse_distance_matrix leaves out the particle itself or keeps it at distance 0; count it once
    own = cKDTree(x[:1]).sparse_distance_matrix(trees[0], 2 * h, output_type="coo_matrix")
    if not (own.data == 0).any():
        got[0] += 1
    return (got[0] + got[1]) / lattice(), got[1] / lattice()


def state(p):
    b = p.read_bytes()
    n, t = np.frombuffer(b, "<f8", 2)
    return float(t), np.frombuffer(b, "<f4", offset=16).reshape(int(n), 7).astype(float)


def r3(x):
    return float(f"{x:.3g}")


def stats(p):
    return dict(mean=r3(p.mean()), median=r3(np.median(p)), std=r3(p.std()), share_below_0=r3((p < 0).mean()), mean_negative_part=r3(np.minimum(p, 0).mean()), p95=r3(np.percentile(p, 95)))


def places(a, dp):
    x = a[:, :3]
    r, z = np.hypot(x[:, 0] - C[0], x[:, 1] - C[1]), np.abs(x[:, 2] - C[2])
    s = np.hypot(np.maximum(r - RAD, 0), np.maximum(z - WID / 2, 0))
    low = np.abs(np.degrees(np.arctan2(x[:, 0] - C[0], C[1] - x[:, 1]))) < EXIT
    rim = (r > RAD) & (s < dp) & (z <= WID / 2)
    wall, tank = np.minimum(x, HOUSING - x).min(1), np.minimum(x - TANK[0], TANK[1] - x).min(1)
    inside = np.maximum(np.minimum(RAD - r, WID / 2 - z), np.maximum(tank, -np.minimum(x, HOUSING - x).min(1)))
    return dict(rim_dipped=rim & low, rim_above=rim & ~low, bath=(s > 10 * dp) & (wall > 3 * dp) & (tank < -3 * dp) & (x[:, 1] < 0.06), in_walls_over_half_a_spacing=inside > 0.5 * dp, in_walls=inside > 0)


if __name__ == "__main__":
    raw, w = pathlib.Path(sys.argv[1]) / "both_off_2mm", np.fromfile(sys.argv[2], "<f8").reshape(-1, 4)
    dp, out = 0.002, {}
    k = C0**2 * RHO0
    for name in ("state_000", "state_020", "state_026", "state_032", "state_999"):
        t, a = state(raw / f"{name}.bin")
        rel, wall = summed(a[:, :3], walls_at(w, t), dp)
        after = k * np.maximum(rel - 1, 0)
        row = out[name] = dict(t_s=r3(t))
        for n, m in places(a, dp).items():
            if m.any():
                row[n] = dict(particles=int(m.sum()), now_pa=stats(a[m, 6]), after_a_reset_pa=stats(after[m]), sum_over_rest=dict(median=r3(np.median(rel[m])), share_above_rest=r3((rel[m] > 1).mean())))
        if name == "state_999":
            ids = np.loadtxt(raw / "frame_stopped.csv", delimiter=",", skiprows=2, usecols=0).astype(int)
            i = int(np.flatnonzero(ids == 125077)[0])
            near = [j for j in cKDTree(a[:, :3]).query_ball_point(a[i, :3], 3 * dp) if j != i]
            row["named_particle"] = dict(id=125077, sum_over_rest=r3(rel[i]), of_it_walls=r3(wall[i]), pressure_now_pa=r3(a[i, 6]), after_a_reset_pa=r3(after[i]),
                                         neighbours=[dict(pressure_now_pa=r3(a[j, 6]), sum_over_rest=r3(rel[j]), after_a_reset_pa=r3(after[j])) for j in near])
        depth = 0.078 - a[:, 1]
        m = places(a, dp)["bath"]
        row["bath"]["hydrostatic_mean_pa"] = r3(RHO0 * G * depth[m].mean())
    doc = dict(note="LLM-built forecast from stored states of M1-065 (2 mm, both settings off, no reset). One reset at once; not a run.", states=out)
    (here / "forecast.json").write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps(out, indent=1))
