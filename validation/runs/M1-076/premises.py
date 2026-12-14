#!/usr/bin/env python3
"""Premises of M1-076, host only: the time step of every run, and how often the shift is cut at its cap in stored states of the base. LLM-built.
usage: premises.py CASES M1_065_RAW WALLS_2MM.bin -> premises.json   (WALLS: m1068-watch walls on the 2 mm case)
The shift is that of `shift_displacement` in crates/particlesimulation/src/wcsph.rs, written again in numpy; the walls and regions are those of validation/runs/M1-064/forecast.py."""
import json, math, pathlib, sys
import numpy as np
from scipy.spatial import cKDTree

here = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(here), str(here.parent / "M1-064")]
import forecast as F
from make_cases import RUNS

cases, raw, w = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]) / "both_off_2mm", np.fromfile(sys.argv[3], "<f8").reshape(-1, 4)
DP, H, RHO0, C0, CAP, END = 0.002, 0.003, 885.0, 100.0, 0.05 * 0.002, 0.3
ALPHA = 21 / (16 * math.pi * H**3)
kernel = lambda r: ALPHA * F.shape(r / H)
slope = lambda r: -5 * ALPHA * (r / H) / H * np.where(r < 2 * H, (1 - 0.5 * r / H) ** 3, 0)


def steps(cfl, c0, mu=0.103545):
    """`SceneCase::derive`: the three limits of the time step and the step taken."""
    limit = dict(acoustic=cfl * H / (1.1 * c0), viscous=0.125 * H * H * RHO0 / mu, body=0.25 * math.sqrt(H / 9.81))
    n = math.ceil(END / min(limit.values()))
    return dict(dt_s=END / n, steps=n, limits_s={k: F.r3(v) for k, v in limit.items()})


def raw_shift(a, t, part=20000):
    """Length of the shift for coefficient 1 and a step of 1 s, before the cap, of every oil particle."""
    x, u = a[:, :3], np.linalg.norm(a[:, 3:6], axis=1)
    y = np.concatenate([x, F.walls_at(w, t)])
    vol = np.concatenate([RHO0 * DP**3 / (RHO0 + a[:, 6] / C0**2), np.full(len(w), DP**3)])
    tree, out = cKDTree(y), np.zeros(len(x))
    for s in range(0, len(x), part):                                                 # bounded memory
        e = min(s + part, len(x))
        q = cKDTree(x[s:e]).sparse_distance_matrix(tree, 2 * H, output_type="coo_matrix")
        i, j, r = q.row, q.col, q.data
        k = r > 1e-12 * H
        i, j, r = i[k], j[k], r[k]
        W, g = kernel(r), -vol[j] * slope(r) / r
        d = y[j] - x[s + i]
        put = lambda v: np.bincount(i, v, minlength=e - s)
        full = vol[s:e] * ALPHA + put(vol[j] * W)
        gg = np.stack([put(g * d[:, c]) for c in range(3)], 1)
        gc = np.stack([put(g * (1 + 0.2 * (W / kernel(DP)) ** 4) * d[:, c]) for c in range(3)], 1)
        n = gg / np.maximum(np.linalg.norm(gg, axis=1), 1e-300)[:, None]
        along = gc - (gc * n).sum(1)[:, None] * n
        v = np.where((full < 0.9)[:, None], along, gc) * (full >= 0.4)[:, None]
        out[s:e] = H * u[s:e] * np.linalg.norm(v, axis=1)
    return out


def wave(cfl, dp=0.004, c0=15.0, rho0=1000.0, mu=1e-3):
    """The repository's own test of a stable step: the pressure wave of crates/particlesimulation/tests/update_order.rs (new order), here with the step as input.
    Largest pressure in the first and the last quarter of the time of its 200 steps at cfl 0.25; the test asks for less than half."""
    h, lz, m = 1.5 * dp, 10 * dp, rho0 * dp**3
    dt, top = cfl * h / (1.1 * c0), []
    x = (np.stack(np.meshgrid(range(4), range(4), range(10), indexing="ij"), -1).reshape(-1, 3) + 0.5) * dp
    rho, v = rho0 * (1 + 1e-4 * (1 + 0.3 * np.cos(2 * np.pi * x[:, 2] / lz))), np.zeros_like(x)
    n = round(200 * 0.25 / cfl)
    for _ in range(n):
        d = x[None] - x[:, None]                                                     # [i, j] = x_j - x_i
        d[..., 2] -= lz * np.round(d[..., 2] / lz)
        r = np.linalg.norm(d, axis=2)
        near = (r > 0) & (r < 2 * h)
        r = np.where(near, r, 1.0)
        dw = np.where(near, -5 * 21 / (16 * np.pi * h**4) * (r / h) * (1 - 0.5 * r / h) ** 3, 0)
        e, p, ri, rj = d / r[..., None], c0**2 * (rho - rho0), rho[:, None], rho[None]
        closing = lambda q: ((q[:, None] - q[None]) * e).sum(2)
        du = closing(v)
        star = (rj * p[:, None] + ri * p[None]) / (ri + rj) + 0.25 * np.minimum(3 * np.maximum(du, 0) / c0, 1) * (ri + rj) * c0 * du
        v = v + dt * ((2 * star * m / rj * dw / ri)[..., None] * e + (2 * mu * m / rj * dw / (r * ri))[..., None] * (v[:, None] - v[None])).sum(1)
        rho = rho - dt * (ri * m / rj * (closing(v) - (p[:, None] - p[None]) / (0.5 * (ri + rj) * c0)) * dw).sum(1)
        x = x + dt * v
        top.append(np.abs(c0**2 * (rho - rho0)).max())
    return dict(first_quarter_pa=F.r3(max(top[:n // 4])), last_quarter_pa=F.r3(max(top[-(n // 4):])), passes=bool(max(top[-(n // 4):]) < 0.5 * max(top[:n // 4])))


base = steps(0.25, C0)
assert abs(base["dt_s"] - json.loads((raw / "record.json").read_text())["dt_s"]) < 1e-18
table = {"base": dict(cfl=0.25, c0_m_s=C0, shifting=2.0, **base)}
for name in RUNS:
    s = json.loads((cases / f"{name}_2mm.json").read_text())["scene"]
    cfl, c0 = s["wcsph"].get("cfl", 0.25), s["sound_speed_m_s"]
    table[name] = dict(cfl=cfl, c0_m_s=c0, shifting=s["wcsph"]["particle_shifting"], speed_limit_m_s=F.r3(0.1 * c0), **steps(cfl, c0))
for r in table.values():
    r["dt_over_base"] = F.r3(r["dt_s"] / base["dt_s"])
cut = {}
for name in ("state_004", "state_010", "state_020", "state_024", "state_028", "state_032", "state_999"):
    t, a = F.state(raw / f"{name}.bin")
    d, at, u = raw_shift(a, t), F.places(a, DP), np.linalg.norm(a[:, 3:6], axis=1)
    row = cut[name] = dict(t_s=F.r3(t))
    for region, m in dict(all_oil=u >= 0, first_layer_on_the_rim=at["rim_dipped"] | at["rim_above"], above_8_m_s=u > 8).items():
        if m.any():
            row[region] = dict(particles=int(m.sum()), **{"median_length_for_2_over_the_cap": F.r3(np.median(d[m]) * 2 * base["dt_s"] / CAP)},
                               share_cut={k: F.r3((d[m] * table[k]["shifting"] * table[k]["dt_s"] > CAP).mean()) for k in table})
doc = dict(note="LLM-built, host only, from stored states of the base (M1-065, 2 mm, both floors off). The shares are for the flow of the base with the coefficient and step of each run; not a run.", cap_spacings=0.05, runs=table, pressure_wave_test_by_cfl={str(c): wave(c) for c in (0.0625, 0.125, 0.245, 0.25, 0.255, 0.3, 0.4, 0.5)}, shift_cut_at_the_cap=cut)
(here / "premises.json").write_text(json.dumps(doc, indent=1) + "\n")
print(json.dumps(doc, indent=1))
