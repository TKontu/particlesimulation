"""Host only (LLM-built, added after the ring runs, no role in the verdict): the radial push that the wall's own acceleration gives to oil at rest, first step of the ring.
The reference sets p_w = p_m - 2 d rho0 (g - a_w).n. The inner cylinder turns at once, so a_w = -omega^2 r (towards the axis) while the oil still rests (p_m = 0, u = 0)."""
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

OMEGA, R1, GAP, RHO, MU, C = 104.71975511965977, 0.0805, 0.016, 885.0, 0.103545, 100.0


def rings(radii, dp, nz):                                  # as ring_points in couette.rs: full circles, dp along and between the layers
    out = []
    for r in radii:
        n = round(2 * math.pi * r / dp)
        a = 2 * math.pi * np.arange(n) / n
        for k in range(nz):
            out.append(np.column_stack([r * np.cos(a), r * np.sin(a), np.full(n, (k + 0.5) * dp)]))
    return np.vstack(out)


def start(dp):
    h, nz = 1.5 * dp, 12
    gap = GAP if dp == 0.002 else 0.032
    n = round(gap / dp)
    oil = rings([R1 + (k + 0.5) * gap / n for k in range(n)], dp, nz)
    wall = rings([R1 - (k + 0.5) * dp for k in range(3)], dp, nz)
    r = np.hypot(oil[:, 0], oil[:, 1])
    mid = (r < R1 + dp) & (np.abs(oil[:, 2] - 6 * dp) < dp)             # first layer, middle height (walls reach 2h = 3 dp up and down)
    t = cKDTree(wall)
    rw = np.hypot(wall[:, 0], wall[:, 1])
    d = R1 - rw
    pw = -2 * d * RHO * OMEGA**2 * rw                                   # g = 0, (g - a_w).n = +omega^2 r
    rhow = RHO + pw / C**2
    uw = OMEGA * np.column_stack([-wall[:, 1], wall[:, 0], 0 * rw])
    push, drag = [], []
    for x, rr in zip(oil[mid], r[mid]):
        j = np.array(t.query_ball_point(x, 2 * h))
        e = wall[j] - x
        s = np.linalg.norm(e, axis=1)
        q = s / h
        dw = -5 * 21 / (16 * math.pi * h**3) * q * (1 - q / 2) ** 3 / h   # Wendland C2
        V = RHO * dp**3 / rhow[j]
        pstar = RHO * pw[j] / (RHO + rhow[j])                            # p_i = 0
        a = (2 * pstar * V * dw / RHO / s)[:, None] * e                  # + = towards the wall particle if pstar < 0
        f = (2 * MU * V * dw / (s * RHO))[:, None] * (0 - 2 * uw[j])     # no-slip velocity 2 v_w - 0
        er = x * [1, 1, 0] / rr
        et = np.array([-er[1], er[0], 0])
        push.append((a.sum(0) @ er))
        drag.append((f.sum(0) @ et))
    return dict(spacing_mm=dp * 1e3, wall_pressure_by_layer_pa=[round(float(v), 1) for v in sorted(set(np.round(pw, 6)), reverse=True)],
                radial_acceleration_first_layer_m_s2=round(float(np.mean(push)), 1), along_the_wall_from_friction_m_s2=round(float(np.mean(drag)), 1), turning_with_the_rim_needs_m_s2=round(OMEGA**2 * R1, 1))


if __name__ == "__main__":
    out = dict(note="LLM-built, host only, at the first step; negative = towards the cylinder", rows=[start(0.004), start(0.002)])
    Path(__file__).with_name("ring_start.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
