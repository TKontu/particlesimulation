#!/usr/bin/env python3
"""Premises 2 and 3 of M1-073, host only. LLM-built.
usage: premises.py RUNS_R25 -> premises.json   (RUNS_R25: folder with M1-065-out, M1-068-out)

Premise 2: pair sums at a flat lattice wall (three layers, h = 1.5 spacings) for one oil particle at a given height; the linear ghost velocity over the mirror.
Premise 3: how often the pressure is below a cavitation floor of -100 kPa in the stored replay of M1-068 and the stored states of M1-065."""
import json, pathlib, sys
import numpy as np

here, FLOOR = pathlib.Path(__file__).resolve().parent, -1e5
r3 = lambda x: float(f"{x:.3g}")


def at_wall(y):
    """Factors by which the linear ghost velocity changes what one oil particle at height y [spacings] gets from a flat wall, against the mirror."""
    k = np.arange(-4, 5)
    x, j, z = (a.ravel().astype(float) for a in np.meshgrid(k, (0.5, 1.5, 2.5), k, indexing="ij"))
    r = np.sqrt(x**2 + (y + j) ** 2 + z**2)
    w = np.where(r < 3, -(1 - r / 3) ** 3 * r, 0.0)                                   # dW/dr, Wendland C2, up to a constant
    ny = (y + j) / r                                                                  # -n.e
    a = (1 + j / max(y, 0.5)) / 2                                                     # (u_i - u_ghost) over that of the mirror
    out = dict(viscous_drag=(a * w / r).sum() / (w / r).sum(),
               dissipation_when_closing=(a**2 * w * ny**3).sum() / (w * ny**3).sum(),  # limiter: beta grows with the approach speed
               density_rate_when_closing=(a * w * ny**2).sum() / (w * ny**2).sum())
    return {n: r3(v) for n, v in out.items()}


def state(p):
    b = p.read_bytes()
    n, t = np.frombuffer(b, "<f8", 2)
    return float(t), np.frombuffer(b, "<f4", offset=16).reshape(int(n), 7).astype(float)


def reach(folder):
    rows = [(t, a[:, 6], np.linalg.norm(a[:, 3:6], axis=1)) for t, a in map(state, sorted(folder.glob("state_*.bin")))]
    return dict(states=len(rows), particles_in_a_state=len(rows[0][1]), lowest_pa=r3(min(p.min() for _, p, _ in rows)), below_the_floor=[dict(t_s=r3(t), particles=int((p < FLOOR).sum()), fastest_of_them_m_s=r3(u[p < FLOOR].max())) for t, p, u in rows if (p < FLOOR).any()],
                below_the_floor_all_states=int(sum((p < FLOOR).sum() for _, p, _ in rows)), above_9_m_s_at_the_end=[r3(v) for v in sorted(rows[-1][1][rows[-1][2] > 9])])


if __name__ == "__main__":
    src = pathlib.Path(sys.argv[1])
    q = np.genfromtxt(src / "M1-068-out/raw/thin_2mm/replay.csv", delimiter=",", names=True)
    fast = []
    for i in np.unique(q["id"]):
        p = q["p_pa"][q["id"] == i]
        fast.append(dict(id=int(i), steps=len(p), median_pa=r3(np.median(p)), lowest_pa=r3(p.min()), steps_below_minus_2500_pa=int((p < -2500).sum()), steps_below_the_floor=int((p < FLOOR).sum())))
    doc = dict(note="LLM-built. Host only, stored data; no run.", floor_pa=FLOOR,
               linear_over_mirror_at_a_flat_wall={f"height_{y}_spacings": at_wall(y) for y in (0.25, 0.5, 0.75, 1.0, 1.5, 2.0)},
               fast_particles_of_m1_068=fast, states_of_m1_065={k: reach(src / f"M1-065-out/raw/{k}") for k in ("both_off_2mm", "both_off_4mm")})
    (here / "premises.json").write_text(json.dumps(doc, indent=1) + "\n")
    print(json.dumps(doc, indent=1))
