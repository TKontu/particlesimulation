#!/usr/bin/env python3
"""Where the figures of film_roll and film_thin in CASES.md come from (M1-118, build step 3). LLM-built (R26/A59), not expert-reviewed. Host only, about 20 s.

usage: film_theory.py

Prints: the steady film and its torque; what the round wall changes; what the first drawing of film_thin (an independent draw per place) would have
scattered; how torque and thickness answer to a wrong viscosity over the quarter turn; how fast small waves grow where the film hangs."""
import math
import numpy as np

R, U, NU, RHO, G = 0.08, 0.1, 0.002, 885.0, 9.81                                             # cases/couette/film_roll.json
Q = 0.8 * 2 / 3 * U * math.sqrt(U * NU / G)
TURN = 2 * math.pi


def angles(n):
    return (np.arange(n) + 0.5) * TURN / n


def film(a, q=Q, nu=NU):
    h = np.full(np.shape(a), q / U)
    for _ in range(300):
        h = (q + G * h**3 * np.cos(a) / (3 * nu)) / U
    return h


def volume_and_moment(t, a):
    """Per length, for a film whose surface lies t above the round wall."""
    return ((R + t)**2 - R * R).mean() * math.pi, RHO * G * (((R + t)**3 - R**3) / 3 * np.cos(a)).mean() * TURN


def flow_on_the_round_wall(t, slope, a, n=200):
    """Flow per length through films with surfaces t: friction on a cylinder, and the pressure from the weight of the oil above, to the order h / R."""
    y = np.linspace(0, 1, n + 1)[:, None] * t
    r, d = R + y, t / n
    inner = lambda f: np.concatenate([np.zeros((1, t.size)), np.cumsum((f[1:] + f[:-1]) / 2 * d, 0)])
    pull = inner(r * r * (G * np.cos(a) + (G * np.cos(a) * (t - y) + G * np.sin(a) * slope) / r))
    u = r * (U / R + inner((pull - pull[-1]) / (NU * r**3)))
    return ((u[1:] + u[:-1]) / 2 * d).sum(0)


def film_on_the_round_wall(volume, n=720):
    """The steady film of the next order in h / R that holds this volume: surfaces at which the flow is the same everywhere."""
    a, q = angles(n), Q
    t = film(a)
    for _ in range(400):
        slope = (np.roll(t, -1) - np.roll(t, 1)) / (2 * TURN / n)
        t = t + (q - flow_on_the_round_wall(t, slope, a)) / U * 0.5
        q *= 1 + 0.2 * (volume / volume_and_moment(t, a)[0] - 1)
    return a, t, flow_on_the_round_wall(t, slope, a)


def draw_scatter(dp=0.004, layers=10, draws=20000):
    """An independent draw per wall place with probability h / dp: spread of the weight moment over its mean."""
    n = round(TURN * (R + dp / 2) / dp)
    a = angles(n)
    put = np.random.default_rng(1).random((draws, layers * n)) < np.tile(film(a) / dp, layers)
    m = (put * np.tile(np.cos(a), layers)).sum(1)
    return layers * n, put.sum(1).mean(), m.std() / m.mean()


def quarter_turn(factor, n=720, dt=2e-4, end=1.25, window=1.0):
    """The film equation in time with viscosity factor x nu, from the steady film of nu: torque over the steady one and rising over falling, means over the window."""
    edge, a, da = np.arange(n) * TURN / n, angles(n), TURN / n
    h0 = film(a)
    h, rows = h0.copy(), []

    def rate(h):
        before = np.roll(h, 1)
        f = U * (h + before) / 2 - G * ((h + before) / 2)**3 * np.cos(edge) / (3 * NU * factor) - 0.1 * U * (h - before)
        return -(np.roll(f, -1) - f) / (R * da)

    near = lambda c: np.abs((a - c + math.pi) % TURN - math.pi) < math.radians(5)
    for k in range(round(end / dt)):
        k1 = rate(h)
        h = h + dt * (k1 + rate(h + dt * k1)) / 2
        if (k + 1) * dt > window:
            rows.append(((h * np.cos(a)).sum() / (h0 * np.cos(a)).sum(), h[near(0)].mean() / h[near(math.pi)].mean()))
    return np.mean(rows, 0)


def hanging_film():
    """Largest growth of a small wave over the 1.25 s, without surface tension, as a layer of viscous liquid under a wall (slow flow, flat wall), pulled off
    by the part of gravity across it; the wave moves with the mean speed of the film. Also the length of the fastest wave."""
    x = np.linspace(0.05, 6, 6000)
    f = (np.sinh(2 * x) - 2 * x) / (x * (np.cosh(2 * x) + 1 + 2 * x * x))
    grid = angles(3600)
    h = film(grid)
    best = 0.0
    for a in np.linspace(math.pi, TURN, 121):
        total = 0.0
        for _ in range(1250):
            here = np.interp(a % TURN, grid, h)
            total += 1e-3 * G * max(-math.sin(a), 0) * here / (2 * NU) * f.max()
            a += 1e-3 * Q / here / R
        best = max(best, total)
    return math.exp(best), TURN * film(np.array([1.5 * math.pi]))[0] / x[f.argmax()]


def figures():
    a = angles(3600)
    h, (rising, top, falling) = film(a), film(np.array([0, math.pi / 2, math.pi]))
    torque, volume = RHO * G * R * R * (h * np.cos(a)).mean() * TURN, R * h.mean() * TURN
    out = {"rising_mm": 1e3 * rising, "top_mm": 1e3 * top, "falling_mm": 1e3 * falling, "rising_over_falling": rising / falling, "torque_n_per_m": torque,
           "particles_at_half_mm": volume * 0.005 / 0.0005**3, "moment_share": (h * np.cos(a)).mean() / h.mean(),
           "inertia": top**2 * U / (NU * R), "centrifugal": U * U / (G * R), "curvature": top / R, "surface_tension_0.03": 0.03 * top / (RHO * G * R**3), "waves_held_by_0.03_mm": 1e3 * TURN * math.sqrt(0.03 / (RHO * G))}
    v, m = volume_and_moment(h, a)
    out |= {"surface_at_h_volume": v / volume, "surface_at_h_moment": m / torque}
    v, m = volume_and_moment(np.sqrt(R * R + 2 * R * h) - R, a)
    out |= {"volume_at_h_moment": m / torque}
    b, t, q = film_on_the_round_wall(volume)
    v, m = volume_and_moment(t, b)
    per_area = t + t * t / (2 * R)
    out |= {"next_order_volume": v / volume, "next_order_moment": m / torque, "next_order_rising_over_falling": per_area[0] / per_area[len(b) // 2], "next_order_flow_spread": np.ptp(q) / Q}
    places, mean, scatter = draw_scatter()
    out |= {"draw_places": places, "draw_particles": mean, "draw_moment_scatter": scatter}
    for f in (1.0, 0.9, 0.8, 0.65, 1.2):
        out[f"viscosity_x{f:g}_torque"], out[f"viscosity_x{f:g}_rising_over_falling"] = quarter_turn(f)
    out["hanging_growth"], out["hanging_wave_mm"] = hanging_film()
    out["hanging_wave_mm"] *= 1e3
    return out


if __name__ == "__main__":
    for k, v in figures().items():
        print(f"{k:40s} {v:.5g}")
