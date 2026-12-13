#!/usr/bin/env python3
"""The first layers of the emitted jet alone, without tank, walls or liquid, with the formulas of kernels/wcsph.cu on the host. LLM-built (M1-054).
Not part of the solver. It answers one question: does the stop come from the order of the update? Two orders, everything else the same:
  old  what the solver does: density rate from the velocity before the step, velocity from the density before the step (forward Euler for sound)
  new  density rate from the velocity after the kick (semi-implicit); positions as before
Usage: jet_model.py [--out FILE]   prints the table and writes it, with the pressure history of two runs (.csv); needs numpy, no device."""
import json, math, sys
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
G, MU = 9.81, 1e-3


def run(flow, limiter=True, delta=0.0, order="old", cfl=0.25, t_end=0.0682):
    c = json.loads((ROOT / f"cases/tank_drain/tank_drain_{flow}.json").read_text())["tank_drain"]
    dp, rho0, c0, e = c["spacing_m"], c["density_kg_m3"], c["sound_speed_m_s"], c["emitters"][0]
    h = 1.5 * dp
    end = c["wcsph"]["end_time_s"]
    dt = end / math.ceil(end / (cfl * h / (1.1 * c0)))
    alpha, m = 21 / (16 * math.pi * h**3), rho0 * dp**3
    q = (np.arange(6) - 2.5) * dp
    layer = np.array([[x, y, e["centre_m"][2]] for y in q for x in q])
    area = 36 * dp * dp
    speed = lambda t: e["flow_m3_s"] / area * min(1.0, t / e["ramp_s"])
    X, U, R = np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0)
    travel, step, hist = 0.0, 0, []

    def pairs(U):
        D = X[None] - X[:, None]  # r_j - r_i
        r = np.sqrt((D**2).sum(2)); np.fill_diagonal(r, 1.0)
        s = r / h; t = 1 - 0.5 * s
        dw = np.where(s < 2, alpha / h * -5 * s * t**3, 0.0); np.fill_diagonal(dw, 0.0)
        E = D / r[..., None]
        du = ((U[:, None] - U[None]) * E).sum(2)
        return D, r, dw, E, du

    def density_rate(U):
        D, r, dw, E, du = pairs(U)
        P = c0**2 * (R - rho0); Ri, Rj = R[:, None], R[None]
        rb, gd, V = 0.5 * (Ri + Rj), -G * D[..., 2], m / Rj
        dP = P[:, None] - P[None] + rb * gd
        out = Ri * V * (du - dP / (rb * c0)) * -dw
        if delta:
            out = out + delta * h * c0 * 2 * ((Rj - Ri) - rho0 * gd / c0**2) * V * -dw / r
        return out.sum(1)

    def acceleration():
        D, r, dw, E, du = pairs(U)
        P = c0**2 * (R - rho0); Ri, Rj = R[:, None], R[None]
        beta = np.minimum(3 * np.maximum(du, 0) / c0, 1) if limiter else 1.0
        ps = (Rj * P[:, None] + Ri * P[None]) / (Ri + Rj) + 0.5 * beta * 0.5 * (Ri + Rj) * c0 * du
        V = m / Rj
        a = (2 * ps * V * dw / Ri)[..., None] * E + (2 * MU * V * dw / (r * Ri))[..., None] * (U[:, None] - U[None])
        return a.sum(1) - np.array([0, 0, G])

    while step * dt < t_end:
        v = speed((step + 0.5) * dt)
        travel += v * dt
        while travel >= dp:
            travel -= dp
            X = np.vstack([X, layer - [0, 0, travel]]); U = np.vstack([U, np.tile([0, 0, -v], (36, 1))]); R = np.append(R, np.full(36, rho0))
        if len(X):
            rate = density_rate(U) if order == "old" else None
            U = U + dt * acceleration()
            if order == "new":
                rate = density_rate(U)
            R = R + dt * rate
            X = X + dt * U
        step += 1
        if len(X):
            top = float(np.sqrt((U**2).sum(1)).max()); p = c0**2 * (R - rho0)
            hist.append([step, step * dt, len(X) // 36, top, float(p.min()), float(p.max())])
            if top > 0.1 * c0:
                break
    return {"flow": flow, "limiter": limiter, "delta": delta, "order": order, "cfl": cfl, "dt_s": dt, "stopped": hist[-1][3] > 0.1 * c0, "step": step, "t_s": step * dt, "layers": hist[-1][2],
            "fastest_m_s": max(x[3] for x in hist), "largest_pressure_pa": max(max(-x[4], x[5]) for x in hist)}, hist


CASES = [("q55", True, 0.0, "old", 0.25), ("q55", True, 0.1, "old", 0.25), ("flood", True, 0.0, "old", 0.25), ("flood", True, 0.1, "old", 0.25),
         ("q55", True, 0.0, "old", 0.125), ("q55", True, 0.0, "old", 0.0625),
         ("q55", True, 0.0, "new", 0.25), ("q55", True, 0.1, "new", 0.25), ("flood", True, 0.0, "new", 0.25), ("flood", True, 0.1, "new", 0.25),
         ("q55", False, 0.0, "old", 0.25), ("flood", False, 0.0, "old", 0.25)]
if __name__ == "__main__":
    res, history = [], []
    for flow, lim, delta, order, cfl in CASES:
        r, hist = run(flow, lim, delta, order, cfl)
        res.append(r)
        if flow == "q55" and lim and not delta and cfl == 0.25:
            history += [f"model_{order},{t:.6e},{max(-a, b):.4e}" for _, t, _, _, a, b in hist]
        print(r, flush=True)
    if "--out" in sys.argv:
        Path(sys.argv[sys.argv.index("--out") + 1]).with_suffix(".csv").write_text("\n".join(["run,t_s,largest_pressure_pa", *history]) + "\n")
        f = lambda v: float(f"{v:.6g}") if isinstance(v, float) else v
        Path(sys.argv[sys.argv.index("--out") + 1]).write_text(json.dumps([{k: f(v) for k, v in r.items()} for r in res], indent=1) + "\n")
