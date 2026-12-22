#!/usr/bin/env python3
"""Offline first-principles root-cause diagnosis of tank_h40 still-water motion (M1-118, R26/A88).

LLM-built (R26/A88), not expert-reviewed.

Reads ONLY archived read-only inputs under /work/particlesimulation-data/validation/runs/M1-118/
(10 option_switches/still_* runs + 9 still_water/* runs, handling partial m1_099 explicitly),
evaluates exact Wendland C2 wall-map corner integrals (kernels/wall_map.cu:221-244) at concave
and convex 90-degree edges/corners, evaluates exact interior SPH pressure/Riemann/viscous/shift
force budgets (kernels/wcsph.cu), and writes deterministic summary.json (relative figure paths
only) and slices_tank_h40_cause.png when --render-slices is passed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import pathlib
import struct
import sys
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_DATA_ROOT = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118")

# tank_h40 geometry and physical constants (cases/hydrostatic/tank_h40.json)
TANK_L = 0.05
TANK_W = 0.05
TANK_H = 0.10
DP = 0.0025
H_SMOOTH = 1.5 * DP
REACH = 2.0 * H_SMOOTH
RHO0 = 1000.0
C0 = 14.0
MU = 0.001
G_ACC = 9.81
MASS = RHO0 * (DP ** 3)
DT_STEP = 1.5 / 24653.0  # 6.084452e-5 s (24 653 steps over 1.5 s)
LIMIT_MM_S = 9.90454
AFTER_S = 1.0

ZONES_FINE = (
    "interior",
    "free_surface",
    "fs_wall_meniscus",
    "side_face",
    "bottom_face",
    "vertical_edge",
    "bottom_edge",
    "bottom_corner",
)

OPTION_SWITCHES_RUNS = [
    *(f"still_with_corner_push_{k}" for k in range(3, 8)),
    *(f"still_without_corner_push_{k}" for k in range(3, 8)),
]

STILL_WATER_RUNS = [
    "locked",
    "locked_order_1",
    "locked_order_2",
    "locked_without_corner_push",
    "locked_without_density_reset",
    "locked_without_density_diffusion",
    "locked_with_inward_damping",
    "locked_with_m1_099_shift",
    "m1_099",
]


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_state_list(state_paths: list[pathlib.Path]) -> str:
    lines = [f"{sha256_file(p)}  {p.name}\n" for p in sorted(state_paths)]
    return hashlib.sha256("".join(lines).encode("ascii")).hexdigest()


def read_state(path: pathlib.Path) -> tuple[float, np.ndarray]:
    """Read a binary state_*.bin file: <dd header (float(n_particles), t_s) + float32 (N, 7)."""
    raw = path.read_bytes()
    if len(raw) < 16:
        raise ValueError(f"State file too short ({len(raw)} bytes): {path}")
    n_f, t_s = struct.unpack("<dd", raw[:16])
    n_expected = int(round(n_f))
    arr = np.frombuffer(raw, dtype="<f4", offset=16)
    if arr.size != n_expected * 7:
        raise ValueError(f"Expected {n_expected * 7} float32 values in {path}, got {arr.size}")
    return float(t_s), arr.reshape(n_expected, 7).copy()


def read_history(path: pathlib.Path) -> list[dict[str, float]]:
    with path.open("r", newline="") as f:
        return [{k: float(v) for k, v in row.items()} for row in csv.DictReader(f)]


def classify_zones(pos: np.ndarray, tank_l: float = TANK_L, tank_w: float = TANK_W,
                   fill_h: float = TANK_H, dp: float = DP) -> np.ndarray:
    """Classify every particle into 8 geometric zones using 2 dp wall/surface bands."""
    x, y, z = pos[:, 0], pos[:, 1], pos[:, 2]
    dx = np.minimum(x, tank_l - x)
    dy = np.minimum(y, tank_w - y)
    dz_bot = z
    dz_top = fill_h - z

    band = 2.0 * dp
    near_x = dx < band
    near_y = dy < band
    near_bot = dz_bot < band
    near_top = dz_top < band
    n_side = near_x.astype(np.int32) + near_y.astype(np.int32)

    zones = np.full(len(pos), "interior", dtype=object)
    zones[near_bot & (n_side == 0)] = "bottom_face"
    zones[(~near_bot) & (~near_top) & (n_side == 1)] = "side_face"
    zones[near_bot & (n_side == 1)] = "bottom_edge"
    zones[(~near_bot) & (~near_top) & (n_side == 2)] = "vertical_edge"
    zones[near_bot & (n_side == 2)] = "bottom_corner"
    zones[near_top & (n_side == 0)] = "free_surface"
    zones[near_top & (n_side >= 1)] = "fs_wall_meniscus"
    return zones


# ---- Part 1: Exact Wendland C2 wall-map formulas (kernels/wall_map.cu & wall_map.rs) ----

def wendland_alpha(h: float = H_SMOOTH) -> float:
    return 21.0 / (16.0 * math.pi * (h ** 3))


def s_flat_wendland(q: float) -> float:
    """Exact closed-form 3D Wendland C2 integral over a flat half-space at distance q = d / h.

    S_flat(q) = 0.5 * s^6 * (7 - 9*s + 3*s^2), where s = 1 - q/2 for q in [0, 2].
    """
    if q >= 2.0:
        return 0.0
    if q <= 0.0:
        return 0.5
    s = 1.0 - 0.5 * q
    return 0.5 * (s ** 6) * (7.0 - 9.0 * s + 3.0 * s * s)


def g_flat_wendland_times_h(q: float) -> float:
    """Exact closed-form h * |grad S_flat(d)| = -dS_flat/dq for 3D Wendland C2."""
    if q >= 2.0:
        return 0.0
    if q <= 0.0:
        return 0.75
    s = 1.0 - 0.5 * q
    return 0.75 * (s ** 5) * (14.0 - 21.0 * s + 8.0 * s * s)


def _wendland_radial_integrals(q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Radial integrals int_0^q W u^2 du and int_0^q (-W') u^2 du (alpha=1, h=1), matching wall_map.rs."""
    q = np.minimum(q, 2.0)
    q2 = q * q
    q3 = q2 * q
    r0 = q3 * (1.0 / 3.0 + q2 * (-0.5 + q * (5.0 / 12.0 + q * (-15.0 / 112.0 + q / 64.0))))
    r1 = q2 * q2 * (1.25 + q * (-1.5 + q * (0.625 - q * 5.0 / 56.0)))
    return r0, r1


def integrate_wall_corner(
    p: tuple[float, float, float] | list[float],
    h: float = H_SMOOTH,
    concave: bool = True,
    dims: int = 2,
    n_cos: int = 48,
    n_phi: int = 48,
    p_hydro_pa: float = RHO0 * G_ACC * TANK_H,
    rho_i: float = RHO0,
) -> dict[str, Any]:
    """Evaluate exact WallMap fields (S, G, d, n_exact) and wall_map_rates_impl pressure push
    with corner_exact_normal = 0 vs 1 at a concave (WallShape::Outside) or convex (WallShape::Box)
    90-degree edge (dims=2) or 3-wall corner (dims=3).
    """
    pt = np.asarray(p, dtype=np.float64)
    cx, cw = np.polynomial.legendre.leggauss(n_cos)
    phis = (np.arange(n_phi) + 0.5) * 2.0 * math.pi / n_phi
    dphi = 2.0 * math.pi / n_phi

    ex = np.repeat(cx, n_phi)
    sin_th = np.sqrt(np.maximum(0.0, 1.0 - cx * cx))
    ey = np.outer(sin_th, np.cos(phis)).ravel()
    ez = np.outer(sin_th, np.sin(phis)).ravel()
    wt = np.repeat(cw * dphi, n_phi)
    dirs = np.stack([ex, ey, ez], axis=1)

    reach = 2.0 * h
    alpha = wendland_alpha(h)
    cs, cg = alpha * (h ** 3), alpha * (h ** 2)

    def box_interval(lo: list[float], hi: list[float]) -> tuple[np.ndarray, np.ndarray]:
        a = np.zeros(len(dirs), dtype=np.float64)
        b = np.full(len(dirs), reach, dtype=np.float64)
        for k in range(3):
            if math.isinf(lo[k]) and math.isinf(hi[k]):
                continue
            ek = dirs[:, k]
            small = np.abs(ek) < 1e-14
            out = small & ((pt[k] < lo[k]) | (pt[k] > hi[k]))
            b = np.where(out, -1.0, b)
            safe = np.where(small, 1.0, ek)
            t1 = (lo[k] - pt[k]) / safe
            t2 = (hi[k] - pt[k]) / safe
            a = np.where(~small, np.maximum(a, np.minimum(t1, t2)), a)
            b = np.where(~small, np.minimum(b, np.maximum(t1, t2)), b)
        return a, b

    def part_contrib(lo: list[float], hi: list[float], sign: float) -> tuple[float, np.ndarray]:
        a, b = box_interval(lo, hi)
        m = b > a
        if not np.any(m):
            return 0.0, np.zeros(3, dtype=np.float64)
        u0, u1 = _wendland_radial_integrals(a[m] / h)
        v0, v1 = _wendland_radial_integrals(b[m] / h)
        f = sign * wt[m]
        s_val = cs * float(np.sum(f * (v0 - u0)))
        g_fac = f * (v1 - u1)
        g_vec = cg * np.sum(g_fac[:, None] * dirs[m], axis=0)
        return s_val, g_vec

    inf = float("inf")
    if concave:
        s_all, g_all = part_contrib([-inf, -inf, -inf], [inf, inf, inf], 1.0)
        lo = [0.0, 0.0, -inf] if dims == 2 else [0.0, 0.0, 0.0]
        s_cav, g_cav = part_contrib(lo, [inf, inf, inf], -1.0)
        s_val, g_vec = s_all + s_cav, g_all + g_cav
        if dims == 2:
            d = float(min(pt[0], pt[1]))
            n_exact = np.array([1.0, 0.0, 0.0]) if pt[0] <= pt[1] else np.array([0.0, 1.0, 0.0])
        else:
            d = float(min(pt[0], pt[1], pt[2]))
            idx = int(np.argmin(pt[:3]))
            n_exact = np.zeros(3, dtype=np.float64)
            n_exact[idx] = 1.0
    else:
        hi = [0.0, 0.0, inf] if dims == 2 else [0.0, 0.0, 0.0]
        s_val, g_vec = part_contrib([-inf, -inf, -inf], hi, 1.0)
        if dims == 2:
            q_vec = np.array([max(pt[0], 0.0), max(pt[1], 0.0), 0.0], dtype=np.float64)
        else:
            q_vec = np.array([max(pt[0], 0.0), max(pt[1], 0.0), max(pt[2], 0.0)], dtype=np.float64)
        d = float(np.linalg.norm(q_vec))
        n_exact = q_vec / d if d > 0.0 else np.zeros(3, dtype=np.float64)

    g_norm = float(np.linalg.norm(g_vec))
    n_g = -g_vec / g_norm if g_norm > 0.0 else np.zeros(3, dtype=np.float64)
    cos_theta = float(np.dot(n_g, n_exact))

    # Exact kernels/wall_map.cu:218-246 logic at rest (du = 0, a = b = p_hydro_pa):
    push = -(2.0 * p_hydro_pa) / rho_i
    a_wall_off = push * g_vec  # corner_exact_normal = 0
    fires = bool(g_norm > 0.0 and push < 0.0 and cos_theta < 0.98)
    if fires:
        inv_cos = 1.0 / max(cos_theta, 0.5)
        pg = (-g_norm * inv_cos) * n_exact
    else:
        inv_cos = 1.0
        pg = g_vec.copy()
    a_wall_on = push * pg
    delta_a = a_wall_on - a_wall_off

    q_d = d / h
    s_flat = s_flat_wendland(q_d)
    g_flat = g_flat_wendland_times_h(q_d) / h
    s_ratio = s_val / s_flat if s_flat > 0.0 else float("inf")
    # Proposed convex-only gate: w.s < 0.95 * S_flat(w.d / h)
    fires_with_convex_gate = bool(fires and (s_val < 0.95 * s_flat))

    return {
        "p_dp": [round(float(v / DP), 4) for v in pt],
        "geometry": f"{'concave' if concave else 'convex'}_{dims}wall",
        "d_dp": round(d / DP, 4),
        "S": round(s_val, 6),
        "S_flat": round(s_flat, 6),
        "S_minus_S_flat": round(s_val - s_flat, 6),
        "S_over_S_flat": round(s_ratio, 4),
        "G_norm_over_G_flat": round(g_norm / g_flat, 4) if g_flat > 0 else 0.0,
        "n_G": [round(float(v), 4) for v in n_g],
        "n_exact": [round(float(v), 4) for v in n_exact],
        "cos_theta": round(cos_theta, 4),
        "inv_cos": round(inv_cos, 4),
        "corner_exact_normal_fires": fires,
        "fires_with_convex_gate": fires_with_convex_gate,
        "a_wall_off_m_s2": [round(float(v), 2) for v in a_wall_off],
        "a_wall_on_m_s2": [round(float(v), 2) for v in a_wall_on],
        "delta_a_m_s2": [round(float(v), 2) for v in delta_a],
        "delta_a_mag_m_s2": round(float(np.linalg.norm(delta_a)), 2),
        "nearest_axis_amplification": round(
            float(np.dot(a_wall_on, n_exact) / max(np.dot(a_wall_off, n_exact), 1e-12)), 4
        ) if np.dot(a_wall_off, n_exact) > 0 else None,
    }


# ---- Part 2: Exact interior SPH force and damping-rate budget ----

def eval_interior_sph_budget(
    pos: np.ndarray,
    vel: np.ndarray,
    pressure: np.ndarray,
    max_samples: int = 800,
) -> dict[str, Any]:
    """Evaluate exact kernels/wcsph.cu fluid-fluid pressure, limited-Riemann, full-Riemann,
    Morris laminar viscosity, and particle-shifting terms on pure interior particles (> 3.1 dp
    from all walls and the free surface, so wall-map contribution is identically zero).
    """
    pos64 = pos.astype(np.float64, copy=False)
    vel64 = vel.astype(np.float64, copy=False)
    p64 = pressure.astype(np.float64, copy=False)
    rho = RHO0 + p64 / (C0 * C0)

    margin = 3.1 * DP
    mask = (
        (pos64[:, 0] > margin) & (pos64[:, 0] < TANK_L - margin) &
        (pos64[:, 1] > margin) & (pos64[:, 1] < TANK_W - margin) &
        (pos64[:, 2] > margin) & (pos64[:, 2] < TANK_H - margin)
    )
    idx_int = np.where(mask)[0]
    stride = max(1, len(idx_int) // max_samples)
    sample_idx = idx_int[::stride]

    tree = cKDTree(pos64)
    nbrs_list = tree.query_ball_point(pos64[sample_idx], REACH)

    alpha = wendland_alpha(H_SMOOTH)
    q_dp = DP / H_SMOOTH
    w_dp = alpha * ((1.0 - 0.5 * q_dp) ** 4) * (2.0 * q_dp + 1.0)

    n_s = len(sample_idx)
    a_pres = np.zeros((n_s, 3), dtype=np.float64)
    a_rlim = np.zeros((n_s, 3), dtype=np.float64)
    a_rfull = np.zeros((n_s, 3), dtype=np.float64)
    a_visc = np.zeros((n_s, 3), dtype=np.float64)
    shift_mag = np.zeros(n_s, dtype=np.float64)

    for ii, i in enumerate(sample_idx):
        js = np.array([j for j in nbrs_list[ii] if j != i], dtype=np.int64)
        if js.size == 0:
            continue
        d = pos64[js] - pos64[i]
        r = np.linalg.norm(d, axis=1)
        m = (r > 1e-12 * H_SMOOTH) & (r < REACH)
        js, d, r = js[m], d[m], r[m]
        q = r / H_SMOOTH
        t = 1.0 - 0.5 * q
        W = alpha * (t ** 4) * (2.0 * q + 1.0)
        dw = (alpha / H_SMOOTH) * (-5.0 * q) * (t ** 3)
        e = d / r[:, None]

        ri = rho[i]
        rj = rho[js]
        pi = p64[i]
        pj = p64[js]
        Vj = MASS / rj
        ui = vel64[i]
        uj = vel64[js]
        uL = np.sum(ui[None, :] * e, axis=1)
        uR = np.sum(uj * e, axis=1)
        du = uL - uR
        rbar = 0.5 * (ri + rj)
        p_avg = (rj * pi + ri * pj) / (ri + rj)
        beta_lim = np.minimum(3.0 * np.maximum(du, 0.0) / C0, 1.0)

        p_rl = 0.5 * beta_lim * rbar * C0 * du
        p_rf = 0.5 * rbar * C0 * du

        a_pres[ii] = np.sum((2.0 * p_avg * Vj * dw / ri)[:, None] * e, axis=0) + np.array([0.0, 0.0, -G_ACC])
        a_rlim[ii] = np.sum((2.0 * p_rl * Vj * dw / ri)[:, None] * e, axis=0)
        a_rfull[ii] = np.sum((2.0 * p_rf * Vj * dw / ri)[:, None] * e, axis=0)
        a_visc[ii] = np.sum((2.0 * MU * Vj * dw / (r * ri))[:, None] * (ui[None, :] - uj), axis=0)

        g_fac = -Vj * dw / r
        tens = 1.0 + 0.2 * ((W / w_dp) ** 4)
        gC = np.sum((g_fac * tens)[:, None] * d, axis=0)
        D = 2.0 * H_SMOOTH * float(np.linalg.norm(ui)) * DT_STEP
        shift_mag[ii] = float(np.linalg.norm(-D * gC))

    v = vel64[sample_idx]
    v2_mean = float(np.mean(np.sum(v * v, axis=1)))
    ke_per_kg = 0.5 * v2_mean

    def damp_rate(acc: np.ndarray) -> float:
        if ke_per_kg <= 1e-24:
            return 0.0
        power = float(np.mean(np.sum(v * acc, axis=1)))
        return -power / (2.0 * ke_per_kg)

    g_rlim = damp_rate(a_rlim)
    g_rfull = damp_rate(a_rfull)
    g_visc = damp_rate(a_visc)
    g_tot_lim = g_rlim + g_visc

    return {
        "sample_count": int(n_s),
        "v_rms_mm_s": round(math.sqrt(v2_mean) * 1e3, 4),
        "a_pres_rms_m_s2": round(float(np.sqrt(np.mean(np.sum(a_pres ** 2, axis=1)))), 5),
        "a_rlim_rms_m_s2": round(float(np.sqrt(np.mean(np.sum(a_rlim ** 2, axis=1)))), 6),
        "a_rfull_rms_m_s2": round(float(np.sqrt(np.mean(np.sum(a_rfull ** 2, axis=1)))), 4),
        "a_visc_rms_m_s2": round(float(np.sqrt(np.mean(np.sum(a_visc ** 2, axis=1)))), 6),
        "gamma_rlim_inv_s": round(g_rlim, 4),
        "gamma_rfull_inv_s": round(g_rfull, 2),
        "gamma_visc_inv_s": round(g_visc, 4),
        "gamma_total_limited_inv_s": round(g_tot_lim, 4),
        "damping_ratio_full_over_limited": round(g_rfull / g_tot_lim, 1) if g_tot_lim > 0 else None,
        "shift_vel_rms_mm_s": round(float(np.sqrt(np.mean((shift_mag / DT_STEP) ** 2))) * 1e3, 4),
    }


def summarize_state_zones(pos: np.ndarray, vel: np.ndarray, pressure: np.ndarray) -> dict[str, Any]:
    spd = np.linalg.norm(vel.astype(np.float64), axis=1) * 1000.0
    p_hyd = RHO0 * G_ACC * (TANK_H - pos[:, 2].astype(np.float64))
    perr = pressure.astype(np.float64) - p_hyd
    zones = classify_zones(pos)
    out: dict[str, Any] = {}
    for zn in ZONES_FINE:
        m = zones == zn
        n = int(m.sum())
        if n == 0:
            out[zn] = {"count": 0, "max_mm_s": 0.0, "p99_mm_s": 0.0, "rms_mm_s": 0.0,
                       "perr_mean_pa": 0.0, "perr_rms_pa": 0.0, "above_limit": 0}
            continue
        s = spd[m]
        pe = perr[m]
        out[zn] = {
            "count": n,
            "max_mm_s": round(float(s.max()), 3),
            "p99_mm_s": round(float(np.percentile(s, 99)), 3),
            "rms_mm_s": round(float(np.sqrt(np.mean(s * s))), 3),
            "perr_mean_pa": round(float(np.mean(pe)), 2),
            "perr_rms_pa": round(float(np.sqrt(np.mean(pe * pe))), 2),
            "above_limit": int((s > LIMIT_MM_S).sum()),
        }
    return out


def analyze_run(group: str, name: str, run_dir: pathlib.Path,
                detailed_states: bool = False) -> dict[str, Any]:
    hist_path = run_dir / "history.csv"
    res_path = run_dir / "result.json"
    end_path = run_dir / "end.txt"
    state_paths = sorted(run_dir.glob("state_*.bin"))

    hist = read_history(hist_path)
    late = [r for r in hist if r["t_s"] > AFTER_S]
    pre_end = [r for r in hist if r["t_s"] <= AFTER_S]
    end_txt = end_path.read_text().strip() if end_path.exists() else ""

    has_result = res_path.exists()
    res_json = json.loads(res_path.read_text()) if has_result else None
    is_complete = bool(
        has_result and res_json is not None and not res_json.get("stopped")
        and res_json.get("steps_done") == res_json.get("steps")
        and end_txt == "exit 0"
    )

    t_end = hist[-1]["t_s"]
    late_speeds = [r["fastest_m_s"] * 1000.0 for r in late]
    late_mean = float(np.mean(late_speeds)) if late_speeds else None
    late_max = float(np.max(late_speeds)) if late_speeds else None
    end_fastest = hist[-1]["fastest_m_s"] * 1000.0
    end_rms = hist[-1]["rms_m_s"] * 1000.0
    pre_damping_end_rms = pre_end[-1]["rms_m_s"] * 1000.0 if pre_end else None

    worst_p_err_pct = None
    order_seed = None
    if res_json is not None:
        order_seed = res_json.get("order_seed")
        errs = [abs(q["relative_error"]) for q in res_json.get("pressure_samples", []) if q.get("relative_error") is not None]
        if errs:
            worst_p_err_pct = round(100.0 * max(errs), 3)

    # Read state timestamps and final state zone summary
    state_times = []
    top20_zone_counts: dict[str, int] = {z: 0 for z in ZONES_FINE}
    state_timeline = []
    pos0 = None
    last_state_zones = None
    last_state_top5 = []
    t75_peak = None

    for idx_s, sp in enumerate(state_paths):
        t_s, arr = read_state(sp)
        state_times.append(round(t_s, 6))
        pos, vel, pres = arr[:, :3], arr[:, 3:6], arr[:, 6]
        if idx_s == 0:
            pos0 = pos.astype(np.float64)
            continue
        spd = np.linalg.norm(vel.astype(np.float64), axis=1) * 1000.0
        zs = classify_zones(pos)
        top20 = np.argsort(spd)[::-1][:20]
        for k in top20:
            top20_zone_counts[str(zs[k])] += 1

        if idx_s == 1:
            k0 = int(top20[0])
            t75_peak = {
                "t_s": round(t_s, 6),
                "particle": k0,
                "zone": str(zs[k0]),
                "speed_mm_s": round(float(spd[k0]), 3),
                "xyz_mm": [round(float(v * 1e3), 3) for v in pos[k0]],
                "v_mm_s": [round(float(v * 1e3), 3) for v in vel[k0]],
                "p_pa": round(float(pres[k0]), 2),
            }

        if detailed_states:
            disp_dp = np.linalg.norm(pos.astype(np.float64) - pos0, axis=1) / DP
            tree = cKDTree(pos.astype(np.float64))
            dists, nbrs = tree.query(pos.astype(np.float64), k=7)
            d1_dp = dists[:, 1] / DP
            v64 = vel.astype(np.float64)
            v_nbr = v64[nbrs[:, 1:7]].mean(axis=1)
            v_corr = float((v64 * v_nbr).sum() / ((v64 * v64).sum() + 1e-30))
            m_int = zs == "interior"
            state_timeline.append({
                "t_s": round(t_s, 6),
                "max_mm_s": round(float(spd.max()), 3),
                "p99_mm_s": round(float(np.percentile(spd, 99)), 3),
                "rms_mm_s": round(float(np.sqrt(np.mean(spd * spd))), 3),
                "interior_max_mm_s": round(float(spd[m_int].max()), 3),
                "interior_rms_mm_s": round(float(np.sqrt(np.mean(spd[m_int] ** 2))), 3),
                "disp_rms_dp": round(float(np.sqrt(np.mean(disp_dp ** 2))), 4),
                "nn1_min_dp": round(float(d1_dp.min()), 4),
                "nn1_p01_dp": round(float(np.percentile(d1_dp, 1)), 4),
                "nn1_median_dp": round(float(np.median(d1_dp)), 4),
                "nbr_vel_corr": round(v_corr, 4),
            })

        if idx_s == len(state_paths) - 1:
            last_state_zones = summarize_state_zones(pos, vel, pres)
            p_hyd = RHO0 * G_ACC * (TANK_H - pos[:, 2].astype(np.float64))
            for k in top20[:5]:
                ki = int(k)
                last_state_top5.append({
                    "particle": ki,
                    "zone": str(zs[ki]),
                    "speed_mm_s": round(float(spd[ki]), 3),
                    "xyz_mm": [round(float(v * 1e3), 3) for v in pos[ki]],
                    "v_mm_s": [round(float(v * 1e3), 3) for v in vel[ki]],
                    "p_pa": round(float(pres[ki]), 2),
                    "p_err_pa": round(float(pres[ki] - p_hyd[ki]), 2),
                })

    entry: dict[str, Any] = {
        "group": group,
        "name": name,
        "status": "complete" if is_complete else "partial",
        "end_txt": end_txt,
        "order_seed": order_seed,
        "history_samples": len(hist),
        "t_end_s": round(t_end, 6),
        "n_states": len(state_paths),
        "state_times_s": state_times,
        "late_mean_fastest_mm_s": round(late_mean, 3) if late_mean is not None else None,
        "late_max_fastest_mm_s": round(late_max, 3) if late_max is not None else None,
        "end_fastest_mm_s": round(end_fastest, 3),
        "end_rms_mm_s": round(end_rms, 3),
        "pre_damping_end_rms_mm_s": round(pre_damping_end_rms, 3) if pre_damping_end_rms is not None else None,
        "worst_pressure_error_pct": worst_p_err_pct,
        "t_0_0075s_peak": t75_peak,
        "top20_zone_counts_all_states": top20_zone_counts,
        "last_state_zones": last_state_zones,
        "last_state_top5": last_state_top5,
        "input_sha256": {
            "history_csv": sha256_file(hist_path),
            "result_json": sha256_file(res_path) if has_result else None,
            "states_list": sha256_state_list(state_paths),
        },
    }
    if detailed_states:
        entry["state_timeline"] = state_timeline
    return entry


def build_summary(data_root: pathlib.Path) -> dict[str, Any]:
    inventory: dict[str, Any] = {}
    detailed_set = {
        "still_with_corner_push_3",
        "still_with_corner_push_6",
        "still_without_corner_push_3",
        "locked_without_corner_push",
        "m1_099",
    }

    for name in OPTION_SWITCHES_RUNS:
        run_dir = data_root / "option_switches" / name
        inventory[f"option_switches/{name}"] = analyze_run(
            "option_switches", name, run_dir, detailed_states=(name in detailed_set)
        )
    for name in STILL_WATER_RUNS:
        run_dir = data_root / "still_water" / name
        inventory[f"still_water/{name}"] = analyze_run(
            "still_water", name, run_dir, detailed_states=(name in detailed_set)
        )

    # Part 1: exact wall-map concave vs convex 90-degree probes
    corner_probes = [
        ("concave_2wall_edge_x_lt_y", [0.50 * DP, 0.51 * DP, 0.0], True, 2),
        ("concave_2wall_edge_y_lt_x", [0.51 * DP, 0.50 * DP, 0.0], True, 2),
        ("concave_3wall_corner", [0.50 * DP, 0.51 * DP, 0.52 * DP], True, 3),
        ("concave_2wall_offdiag", [0.50 * DP, 1.00 * DP, 0.0], True, 2),
        ("convex_2wall_edge_diag", [0.3536 * DP, 0.3536 * DP, 0.0], False, 2),
        ("convex_2wall_edge_asym", [0.50 * DP, 0.10 * DP, 0.0], False, 2),
        ("convex_2wall_edge_past", [0.50 * DP, -0.10 * DP, 0.0], False, 2),
        ("convex_3wall_corner_diag", [0.2887 * DP, 0.2887 * DP, 0.2887 * DP], False, 3),
    ]
    wall_map_probes = {
        label: integrate_wall_corner(pt, H_SMOOTH, concave=conc, dims=dm)
        for label, pt, conc, dm in corner_probes
    }

    # Aggregate Part 1 top-20 corner/edge share across the 5 option_switches with_corner_push runs
    p1_keys = [f"option_switches/still_with_corner_push_{k}" for k in range(3, 8)]
    p1_corner_edge_zones = ("bottom_corner", "bottom_edge", "vertical_edge")
    p1_tot_top20 = 0
    p1_ce_top20 = 0
    for k in p1_keys:
        zc = inventory[k]["top20_zone_counts_all_states"]
        p1_tot_top20 += sum(zc.values())
        p1_ce_top20 += sum(zc[z] for z in p1_corner_edge_zones)

    # Part 2: aggregate without_corner_push_3..7 + locked_without_corner_push + m1_099
    p2_keys = [f"option_switches/still_without_corner_push_{k}" for k in range(3, 8)]
    p2_end_speeds = [inventory[k]["end_fastest_mm_s"] for k in p2_keys]
    p2_late_means = [inventory[k]["late_mean_fastest_mm_s"] for k in p2_keys]

    # Exact interior SPH force & damping-rate budget on archived states
    budget_targets = [
        ("still_without_corner_push_3", data_root / "option_switches/still_without_corner_push_3",
         ["state_0000.bin", "state_0004.bin", "state_0009.bin"]),
        ("m1_099", data_root / "still_water/m1_099",
         ["state_0000.bin", "state_0004.bin", "state_0006.bin"]),
    ]
    interior_sph_budget: dict[str, Any] = {}
    for label, rdir, st_names in budget_targets:
        rows_b = []
        for sn in st_names:
            t_s, arr = read_state(rdir / sn)
            b = eval_interior_sph_budget(arr[:, :3], arr[:, 3:6], arr[:, 6])
            b["state"] = sn
            b["t_s"] = round(t_s, 6)
            rows_b.append(b)
        interior_sph_budget[label] = rows_b

    # Damping-off jump ratio at t = 1.0 s across all 5 without_corner_push + m1_099
    damping_jump = {}
    for key in [*p2_keys, "still_water/locked_without_corner_push", "still_water/m1_099"]:
        r = inventory[key]
        pre = r["pre_damping_end_rms_mm_s"]
        end = r["end_rms_mm_s"]
        damping_jump[key] = {
            "pre_1s_rms_mm_s": pre,
            "end_rms_mm_s": end,
            "jump_factor": round(end / pre, 3) if pre and pre > 0 else None,
        }

    return {
        "meta": {
            "assignment": "R26/A88",
            "item": "M1-118-tank-h40-cause",
            "authorship": "LLM-built (R26/A88), not expert-reviewed",
            "case": "tank_h40",
            "n_runs_archived": len(inventory),
            "n_complete": sum(1 for v in inventory.values() if v["status"] == "complete"),
            "n_partial": sum(1 for v in inventory.values() if v["status"] == "partial"),
            "limit_mm_s": LIMIT_MM_S,
            "figure_relpath": "slices_tank_h40_cause.png",
        },
        "runs": inventory,
        "part1_corner_push": {
            "with_corner_push_late_mean_range_mm_s": [
                min(inventory[k]["late_mean_fastest_mm_s"] for k in p1_keys),
                max(inventory[k]["late_mean_fastest_mm_s"] for k in p1_keys),
            ],
            "locked_3orders_late_mean_range_mm_s": [
                min(inventory[f"still_water/{n}"]["late_mean_fastest_mm_s"]
                    for n in ("locked", "locked_order_1", "locked_order_2")),
                max(inventory[f"still_water/{n}"]["late_mean_fastest_mm_s"]
                    for n in ("locked", "locked_order_1", "locked_order_2")),
            ],
            "top20_corner_edge_share_pct": round(100.0 * p1_ce_top20 / max(p1_tot_top20, 1), 2),
            "t_0_0075s_peak_mm_s": inventory[p1_keys[0]]["t_0_0075s_peak"]["speed_mm_s"],
            "wall_map_probes": wall_map_probes,
            "proposed_cure": {
                "condition": "w.s < R(0.95) * s_flat_wendland(w.d / h)",
                "closed_form_s_flat": "0.5 * s^6 * (7 - 9*s + 3*s^2), s = 1 - w.d / (2*h)",
                "blocks_all_concave_probes": all(
                    not v["fires_with_convex_gate"] for k, v in wall_map_probes.items() if k.startswith("concave_")
                ),
                "preserves_all_firing_convex_probes": all(
                    v["fires_with_convex_gate"] == v["corner_exact_normal_fires"]
                    for k, v in wall_map_probes.items() if k.startswith("convex_")
                ),
            },
        },
        "part2_residual_motion": {
            "without_corner_push_late_mean_range_mm_s": [min(p2_late_means), max(p2_late_means)],
            "without_corner_push_end_range_mm_s": [min(p2_end_speeds), max(p2_end_speeds)],
            "m1_099_partial_late_mean_mm_s": inventory["still_water/m1_099"]["late_mean_fastest_mm_s"],
            "m1_099_partial_t_end_s": inventory["still_water/m1_099"]["t_end_s"],
            "damping_shutoff_jump_at_1s": damping_jump,
            "interior_sph_budget": interior_sph_budget,
            "reference_comparisons": {
                "M1_001_beta1_wall_particles": {"max_mm_s": 0.0326, "riemann_dissipation_limiter": False},
                "M1_001_limiter_diagnostic": {"max_mm_s_range": [30.0, 50.0], "riemann_dissipation_limiter": True},
                "M1_100_still_sym_0_5s": {
                    "interior_max_mm_s": 0.14,
                    "interior_rms_mm_s": 0.08,
                    "overall_max_mm_s": 4.07,
                    "riemann_dissipation_limiter": False,
                },
                "M1_099_still_both_0_5s": {"overall_max_mm_s": 22.68, "riemann_dissipation_limiter": True},
                "M1_099_still_both_neworder_0_5s": {"overall_max_mm_s": 23.01, "riemann_dissipation_limiter": True},
            },
            "proposed_cure": {
                "immediate_diagnostic_test": (
                    "Run tank_h40 with locked scheme minus wall_map_corner_exact_normal "
                    "and with riemann_dissipation_limiter=false (1 run, then 5 memory orders)"
                ),
                "minimal_opt_in_fix_if_limiter_kept": (
                    "Add a small linear floor beta_min (e.g. 0.02-0.05) to Zhang limiter "
                    "beta = min(max(3*max(du,0)/c0, beta_min), 1), raising low-speed damping "
                    "from ~1 s^-1 to ~25-125 s^-1 while staying 20-50x below beta=1"
                ),
            },
        },
    }


def render_slices(data_root: pathlib.Path, summary: dict[str, Any], out_png: pathlib.Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 10.2), dpi=160)
    fig.suptitle(
        "M1-118 tank_h40 Still-Water Root-Cause Anatomy (R26/A88, LLM-built)",
        fontsize=13, fontweight="bold", y=0.98,
    )

    # Panel (a): 2D spatial slice of still_with_corner_push_6 at the side wall containing its fastest particle
    ax = axes[0, 0]
    t_a, arr_a = read_state(data_root / "option_switches/still_with_corner_push_6/state_0009.bin")
    pos_a, vel_a = arr_a[:, :3] * 1e3, arr_a[:, 3:6] * 1e3
    spd_a = np.linalg.norm(vel_a, axis=1)
    k_max_a = int(np.argmax(spd_a))
    if pos_a[k_max_a, 1] <= 25.0:
        slab_a = pos_a[:, 1] <= 2.0 * DP * 1e3
        slab_lbl = "y <= 5 mm"
    else:
        slab_a = pos_a[:, 1] >= (TANK_W - 2.0 * DP) * 1e3
        slab_lbl = "y >= 45 mm"
    order_a = np.argsort(spd_a[slab_a])
    sc_a = ax.scatter(
        pos_a[slab_a, 0][order_a], pos_a[slab_a, 2][order_a],
        c=spd_a[slab_a][order_a], s=16, cmap="inferno", vmin=0.0, vmax=60.0, edgecolors="none",
    )
    fast_a = np.where(slab_a & (spd_a > 25.0))[0]
    if fast_a.size > 0:
        ax.quiver(
            pos_a[fast_a, 0], pos_a[fast_a, 2],
            vel_a[fast_a, 0], vel_a[fast_a, 2],
            color="cyan", scale=1000.0, width=0.0045, headwidth=3.5, zorder=5,
        )
    ax.scatter(
        [pos_a[k_max_a, 0]], [pos_a[k_max_a, 2]],
        marker="*", s=110, color="cyan", edgecolor="black", linewidth=0.7, zorder=6,
    )
    ax.plot([0, 50, 50, 0, 0], [0, 0, 100, 100, 0], color="black", lw=1.2)
    ax.set_xlim(-2, 52)
    ax.set_ylim(-3, 105)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("z [mm]")
    ax.set_title(
        f"(a) Cause 1: with_corner_push_6 ({slab_lbl}, t={t_a:.2f} s)\n"
        f"max={spd_a.max():.1f} mm/s (cyan star) in concave bottom corner",
        fontsize=9.5,
    )
    cb_a = fig.colorbar(sc_a, ax=ax, fraction=0.046, pad=0.03)
    cb_a.set_label("|v| [mm/s] (capped 60)")

    # Panel (b): 2D spatial slice of still_without_corner_push_3 mid-slab at t = 1.5 s
    ax = axes[0, 1]
    t_b, arr_b = read_state(data_root / "option_switches/still_without_corner_push_3/state_0009.bin")
    pos_b, vel_b = arr_b[:, :3] * 1e3, arr_b[:, 3:6] * 1e3
    spd_b = np.linalg.norm(vel_b, axis=1)
    slab_b = np.abs(pos_b[:, 1] - 25.0) <= 5.0  # mid-tank slab 20 <= y <= 30 mm
    order_b = np.argsort(spd_b[slab_b])
    sc_b = ax.scatter(
        pos_b[slab_b, 0][order_b], pos_b[slab_b, 2][order_b],
        c=spd_b[slab_b][order_b], s=14, cmap="viridis", vmin=0.0, vmax=15.0, edgecolors="none",
    )
    # Overlay fastest particle locations at t=1.5s across all 5 without_corner_push runs + locked_without + m1_099
    for key, marker, col in [
        ("option_switches/still_without_corner_push_3", "*", "red"),
        ("option_switches/still_without_corner_push_4", "D", "red"),
        ("option_switches/still_without_corner_push_5", "^", "red"),
        ("option_switches/still_without_corner_push_6", "s", "red"),
        ("option_switches/still_without_corner_push_7", "v", "red"),
        ("still_water/m1_099", "P", "orange"),
    ]:
        top1 = summary["runs"][key]["last_state_top5"][0]
        ax.scatter(
            [top1["xyz_mm"][0]], [top1["xyz_mm"][2]],
            marker=marker, s=70, color=col, edgecolor="white", linewidth=0.7, zorder=6,
        )
    ax.plot([0, 50, 50, 0, 0], [0, 0, 100, 100, 0], color="black", lw=1.2)
    ax.set_xlim(-2, 52)
    ax.set_ylim(-3, 105)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("z [mm]")
    ax.set_title(
        f"(b) Cause 2: without_corner_push_3 (|y-25|<=5 mm, t={t_b:.2f} s)\n"
        f"bulk disorder (max={spd_b.max():.1f} mm/s); stars=top-1 across 5 orders + m1_099",
        fontsize=9.5,
    )
    cb_b = fig.colorbar(sc_b, ax=ax, fraction=0.046, pad=0.03)
    cb_b.set_label("|v| [mm/s] (capped 15)")

    # Panel (c): Time evolution of fastest_mm_s (and rms_mm_s) from history.csv
    ax = axes[1, 0]
    for k in range(3, 8):
        h_w = read_history(data_root / f"option_switches/still_with_corner_push_{k}/history.csv")
        ax.plot(
            [r["t_s"] for r in h_w], [r["fastest_m_s"] * 1e3 for r in h_w],
            color="#d62728", alpha=0.45, lw=1.0,
            label="with_corner_push (5 orders)" if k == 3 else None,
        )
        h_wo = read_history(data_root / f"option_switches/still_without_corner_push_{k}/history.csv")
        ax.plot(
            [r["t_s"] for r in h_wo], [r["fastest_m_s"] * 1e3 for r in h_wo],
            color="#1f77b4", alpha=0.65, lw=1.1,
            label="without_corner_push (5 orders)" if k == 3 else None,
        )
        if k == 3:
            ax.plot(
                [r["t_s"] for r in h_wo], [r["rms_m_s"] * 1e3 for r in h_wo],
                color="#1f77b4", ls="--", lw=1.4, label="without_corner_push_3 RMS",
            )
    h_99 = read_history(data_root / "still_water/m1_099/history.csv")
    ax.plot(
        [r["t_s"] for r in h_99], [r["fastest_m_s"] * 1e3 for r in h_99],
        color="#ff7f0e", lw=1.5, label="m1_099 (partial, f64, no reset/diff)",
    )
    ax.axvline(1.0, color="gray", ls=":", lw=1.3, label="damping_end_s = 1.0 s")
    ax.axhline(LIMIT_MM_S, color="green", ls="-.", lw=1.3, label="limit = 9.9 mm/s")
    ax.set_yscale("log")
    ax.set_ylim(0.5, 1000.0)
    ax.set_xlim(0.0, 1.52)
    ax.set_xlabel("t [s]")
    ax.set_ylabel("Speed [mm/s] (log scale)")
    ax.set_title("(c) Time evolution: t=7.5 ms corner jump & t=1.0 s damping-off jump", fontsize=9.5)
    ax.grid(True, which="both", alpha=0.25)
    ax.legend(fontsize=7.5, loc="upper right", framealpha=0.9)

    # Panel (d): Concave vs Convex S / S_flat(d) separation (Cure 1 proof) + Zone max speeds
    ax = axes[1, 1]
    probes = summary["part1_corner_push"]["wall_map_probes"]
    labels = [
        "Concave\n3-wall",
        "Concave\n2-wall (diag)",
        "Concave\n2-wall (off)",
        "Convex\n2-wall (past)",
        "Convex\n2-wall (asym)",
        "Convex\n2-wall (diag)",
        "Convex\n3-wall",
    ]
    keys_p = [
        "concave_3wall_corner",
        "concave_2wall_edge_x_lt_y",
        "concave_2wall_offdiag",
        "convex_2wall_edge_past",
        "convex_2wall_edge_asym",
        "convex_2wall_edge_diag",
        "convex_3wall_corner_diag",
    ]
    ratios = [probes[k]["S_over_S_flat"] for k in keys_p]
    colors = ["#d62728" if k.startswith("concave_") else "#2ca02c" for k in keys_p]
    x_pos = np.arange(len(labels))
    bars = ax.bar(x_pos, ratios, color=colors, edgecolor="black", linewidth=0.7)
    ax.axhline(1.0, color="black", ls="--", lw=1.0, label="Flat wall: S / S_flat(d) = 1.0")
    ax.axhline(0.95, color="#1f77b4", ls="-.", lw=1.3, label="Cure 1 gate: S / S_flat(d) < 0.95")
    for bar, val in zip(bars, ratios):
        ax.text(bar.get_x() + bar.get_width() / 2.0, val + 0.05, f"{val:.2f}",
                ha="center", va="bottom", fontsize=8)
    ax.set_xticks(x_pos)
    ax.set_xticklabels(labels, fontsize=7.8)
    ax.set_ylim(0.0, 2.6)
    ax.set_ylabel("Wall kernel sum ratio  S / S_flat(d)")
    ax.set_title("(d) Half-space inclusion theorem: S < 0.95 S_flat(d) separates convex/concave", fontsize=9.5)
    ax.grid(True, axis="y", alpha=0.25)
    ax.legend(fontsize=8, loc="upper right")

    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.95))
    fig.savefig(out_png, dpi=160)
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-root", type=pathlib.Path, default=DEFAULT_DATA_ROOT)
    ap.add_argument("--out-dir", type=pathlib.Path, default=HERE)
    ap.add_argument("--render-slices", action="store_true")
    args = ap.parse_args(argv)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary = build_summary(args.data_root)
    summary_path = args.out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    if args.render_slices:
        render_slices(args.data_root, summary, args.out_dir / "slices_tank_h40_cause.png")

    print(f"Wrote {summary_path} (sha256={sha256_file(summary_path)})")
    if args.render_slices:
        png = args.out_dir / "slices_tank_h40_cause.png"
        print(f"Wrote {png} (sha256={sha256_file(png)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
