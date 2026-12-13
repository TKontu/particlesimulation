#!/usr/bin/env python3
"""Premise check of M1-056, made before any run: what a wall does to oil by the pair formulas of kernels/wcsph.cu, old and new rule. LLM-built.

Wall pairs, dissipation part of p* with the limiter: du = (u_i - u_ghost).e today; with the option du = ((u_i - u_ghost).n)(n.e), n = wall normal into the oil.
Cubic lattice, 3 wall layers, mirror ghost velocity 2 v_w - u_i, pressure 0, mean over positions along the lattice.
usage: wall_push.py -> wall_push.json"""
import json, math, pathlib
import numpy as np

NU, C0, RIM, RAD = 0.103545 / 885, 100.0, 8.43, 0.0805
DRAG_S = 0.014                                     # time the oil passes the disk (M1-051)
G8 = (np.arange(8) + 0.5) / 8 - 0.5


def dwendland(r, h):
    q = r / h
    return np.where(q < 2, 21 / (16 * np.pi * h**3) / h * (-5 * q) * (1 - q / 2) ** 3, 0.0)


def wall_acceleration(dp, height, rule, oil=(0.0, 0.0, 0.0), wall=(0.0, 0.0, 0.0), radius=None):
    """Riemann dissipation term of the wall pairs on one oil particle at `height` over the wall [m/s^2], (x along the motion, y, z away from the wall).
    radius: the wall is a cylinder about the y axis, centre below the oil, its surface moving along +x with wall[0]; None: flat."""
    h, out = 1.5 * dp, np.zeros(3)
    oil, wall = np.array(oil), np.array(wall)
    for ox in G8:
        for oy in G8:
            i = np.arange(-5, 6)
            s, y, k = (v.ravel() for v in np.meshgrid((i + ox) * dp, (i + oy) * dp, -(np.arange(3) + 0.5) * dp, indexing="ij"))
            if radius is None:
                d, n, vw = np.stack([s, y, k - height], 1), np.tile([0.0, 0.0, 1.0], (len(s), 1)), np.tile(wall, (len(s), 1))
            else:                                     # rings at the depth k, arc length s on the surface
                a, r = s / radius, radius + k
                d = np.stack([r * np.sin(a), y, r * np.cos(a) - radius - height], 1)
                n = np.stack([np.sin(a), 0 * a, np.cos(a)], 1)
                vw = wall[0] / radius * np.stack([r * np.cos(a), 0 * a, -r * np.sin(a)], 1)
            r = np.linalg.norm(d, axis=1)
            e, rel = d / r[:, None], 2 * (oil - vw)   # u_i - u_ghost
            du = (rel * e).sum(1) if rule == "today" else (rel * n).sum(1) * (n * e).sum(1)
            beta = np.minimum(3 * np.maximum(du, 0) / C0, 1)
            out += ((beta * C0 * du * dp**3 * dwendland(r, h))[:, None] * e).sum(0)
    return out / len(G8) ** 2


def layer_drag(dp, wall_rule, oil_limiter, layers=8):
    """Start-up of a wall under `layers` flat layers of oil that only slide: (impulse of the wall in 14 ms) / (exact, 2 rho U sqrt(nu t / pi)).
    Wall: real viscosity, plus the limited term if wall_rule = today. Between layers: real viscosity, plus the limited term if oil_limiter."""
    h, n = 1.5 * dp, max(layers, round(0.012 / dp))
    i = np.arange(-4, 5)
    visc, lim = {}, {}
    for m in range(-3, 4):                            # layer m spacings away
        v = q = 0.0
        for ox in (G8 if m else [0.0]):
            x, y = np.meshgrid((i + ox) * dp, i * dp, indexing="ij")
            r = np.sqrt(x**2 + y**2 + (m * dp) ** 2)
            with np.errstate(divide="ignore", invalid="ignore"):
                w = np.where(r > 0, -dwendland(r, h) * dp**3, 0.0)
                v += np.nansum(np.where(r > 0, 2 * NU * w / r, 0)) / len(G8 if m else [0])
                ex = np.where(r > 0, np.abs(x) / r, 0)
            q += 0.5 * (3 * w * ex**3).sum() / len(G8 if m else [0])     # half of the pairs approach
        visc[m], lim[m] = v, q                         # a = -visc (u_k - u_l) and -lim |u_k - u_l| (u_k - u_l)
    u, J, t, dt = np.zeros(n), 0.0, 0.0, 2e-6
    while t < DRAG_S:
        a, aw = np.zeros(n), np.zeros(n)
        for m in range(-3, 4):
            k = np.arange(n)
            l = k + m
            oil = (l >= 0) & (l < n)
            du = u[k[oil]] - u[l[oil]]
            a[oil] -= visc[m] * du + (lim[m] * np.abs(du) * du if oil_limiter else 0)
            wall = l < 0
            dw = 2 * (u[wall] - RIM)
            aw[wall] -= visc[m] * dw + (lim[m] * np.abs(dw) * dw if wall_rule == "today" else 0)
        J += aw.sum() * dp * dt                        # per density and area
        u += (a + aw) * dt
        t += dt
    return J / (2 * RIM * math.sqrt(NU * DRAG_S / math.pi))


if __name__ == "__main__":
    num = lambda v: float(f"{v:.3g}") if abs(v) > 1e-6 else 0.0
    out = dict(note="LLM-built, made before any run of M1-056, pair formulas only. m/s^2; gravity 9.81; turning with the rim needs 883 towards the axis.",
               flat_wall_columns=["height_over_spacing", "away_today", "away_new", "drag_today", "drag_new"], flat_wall_sliding={}, oil_hits_wall_2m_s={}, disk={}, layer_model={})
    for dp in (4, 2):
        d = dp / 1e3
        out["flat_wall_sliding"][f"{dp}mm"] = [[q, *(num(a[k]) for k in (2, 0) for a in (wall_acceleration(d, q * d, r, wall=(RIM, 0, 0)) for r in ("today", "new")))] for q in (0.5, 1.0, 1.5, 1.7, 2.0, 2.25)]
        out["oil_hits_wall_2m_s"][f"{dp}mm"] = dict(columns=["height_over_spacing", "away_today", "away_new"], rows=[[q, *(num(wall_acceleration(d, q * d, r, oil=(0, 0, -2))[2]) for r in ("today", "new"))] for q in (0.5, 1.0, 1.5)])
        out["disk"][f"{dp}mm"] = dict(columns=["oil_speed_over_rim_speed", "height_over_spacing", "away_today", "away_new", "drag_today", "drag_new"],
            rows=[[f, q, *(num(a[k]) for k in (2, 0) for a in (wall_acceleration(d, q * d, r, oil=(f * RIM * (1 + q * d / RAD), 0, 0), wall=(RIM, 0, 0), radius=RAD) for r in ("today", "new")))] for f in (0, 0.5, 1) for q in (0.5, 1.0, 1.5)])
    for dp in (4, 2, 1.5, 1):
        out["layer_model"][f"{dp}mm"] = {k: num(layer_drag(dp / 1e3, *v)) for k, v in dict(today=("today", True), new=("new", True), new_and_no_dissipation_between_oil_layers=("new", False)).items()}
    (pathlib.Path(__file__).parent / "wall_push.json").write_text(json.dumps(out, indent=1) + "\n")
