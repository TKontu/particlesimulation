#!/usr/bin/env python3
"""Checks the laminar torque estimate of M1-051 (0.28 N m) by formula: estimate.py -> estimate.json. LLM-built, no run, no reference value."""
import json, pathlib
import numpy as np

NU, RHO, W, R, DEEP, B, G = 0.103545 / 885, 885.0, 104.71975511965977, 0.0805, 0.0604, 0.025, 9.81   # oil, disk speed, radius, axis above the level, disk width
DIP, CLEAR_BELOW, CLEAR_SIDE, CLEAR_AHEAD = R - DEEP, 0.1384 - R, (0.104 - B) / 2, 0.264
n = lambda x: float(f"{x:.3g}")
trap = lambda y, x: float(((y[1:] + y[:-1]) * np.diff(x)).sum() / 2)
arc = lambda r: 2 * np.arccos(DEEP / r) * r
r = np.linspace(DEEP, R, 4001)[1:]
tau = lambda r: 0.8875 * RHO * (W * r) ** 2 / np.sqrt(W * r * arc(r) / NU)                  # Sakiadis 1961, mean over a moving surface of length arc
rim, faces = tau(R) * arc(R) * B * R, 2 * trap(tau(r) * arc(r) * r, r)
karman = 2 * trap(0.6159 * RHO * np.sqrt(NU * W**3) * r * r * arc(r), r)                      # faces as part of a fully wetted disk in still oil (von Karman 1921)
U, L = W * R, arc(R)

# Sakiadis layer: f''' + f f''/2 = 0, f(0) = 0, f'(0) = 1, f''(0) = -0.44375
h, y, f = 0.001, 0.0, np.array([0.0, 1.0, -0.44375])
rhs = lambda f: np.array([f[1], f[2], -f[0] * f[2] / 2])
ys, us = [0.0], [1.0]
while y < 16:
    a = rhs(f); b = rhs(f + h / 2 * a); c = rhs(f + h / 2 * b); d = rhs(f + h * c)
    f = f + h / 6 * (a + 2 * b + 2 * c + d); y += h
    ys.append(y); us.append(f[1])
ys, us = np.array(ys), np.array(us)
scale = np.sqrt(NU * L / U)                                                                  # [m] at the end of the wetted arc
suction = RHO * U**2 / R * scale * trap(us**2, ys)                                           # pressure drop across the layer that bends it round the rim
d50, d99 = (scale * ys[np.argmax(us < q)] for q in (0.5, 0.01))
total = rim + faces
force = total / R
bath = RHO * (CLEAR_AHEAD * 0.104 * 0.078)                                                  # oil between the wall and the tank
out = dict(
    note="LLM-built. Formulas for a flat moving surface in still oil; not a reference value.",
    torque_nm=dict(total=n(total), rim=n(rim), two_faces=n(faces), two_faces_by_the_rotating_disk_formula=n(karman)),
    wetted_mm2=dict(rim=n(L * B * 1e6), two_faces=n(2 * trap(arc(r), r) * 1e6)),
    reynolds_along_the_rim=n(U * L / NU), time_to_pass_ms=n(L / U * 1e3),
    layer_at_the_end_of_the_arc_mm=dict(half_speed=n(d50 * 1e3), one_percent=n(d99 * 1e3)),
    room_mm=dict(dip=n(DIP * 1e3), below=n(CLEAR_BELOW * 1e3), each_side=n(CLEAR_SIDE * 1e3)),
    pressure_pa=dict(drop_across_the_layer_at_the_end_of_the_arc=n(suction), at_mid_arc=n(suction / 2**0.5), oil_weight_at_the_lowest_point=n(RHO * G * DIP)),
    drop_across_one_spacing_at_rim_speed_pa={f"{s} mm": n(RHO * U**2 / R * s * 1e-3) for s in (4, 2, 1)},
    arc_share_where_the_weight_is_enough=None,
    ramp=dict(note="full speed from 0.10 s; during the ramp the torque grows with speed^1.5", torque_nm={f"{t} s": n(total * (t / 0.1) ** 1.5) for t in (0.025, 0.05, 0.075, 0.1)}),
    bath=dict(mass_ahead_of_the_tank_kg=n(bath), mean_speed_after_0_2_s_at_full_torque_m_s=n(force * 0.2 / bath), share_of_rim_speed=n(force * 0.2 / bath / U)))
# along the arc from where the rim dips in: weight against the suction the layer needs there
q = np.linspace(0, 1, 2001)[1:]
half = L / R / 2
weight = RHO * G * (R * np.cos(half * (2 * q - 1)) - DEEP)
out["arc_share_where_the_weight_is_enough"] = n(float((weight >= suction * np.sqrt(q)).mean()))
pathlib.Path(__file__).with_name("estimate.json").write_text(json.dumps(out, indent=1) + "\n")
