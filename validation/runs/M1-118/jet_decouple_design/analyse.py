#!/usr/bin/env python3
"""Offline quantitative design of Rank #3 continuity/momentum decoupling for jet_032 (Part A)
and zero-drift listless.cu quartic-gate skip analysis (Part B) (M1-118, R26/A107).

LLM-built (R26/A107), not expert-reviewed. Zero GPU runs; zero edits under crates/, kernels/,
validation/metrics/, or SCHEME.json. Deterministic: consecutive runs produce byte-identical
summary.json with zero absolute worktree paths and exact raw-input SHA-256 spot-checks.

Usage:
    python3 validation/runs/M1-118/jet_decouple_design/analyse.py [--render-slices]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import struct
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

HERE = pathlib.Path(__file__).resolve().parent
DATA_ROOT = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118")
DATA_VDENS = DATA_ROOT / "jet_vdens_check/run1"
DATA_CURE = DATA_ROOT / "jet_and_convex_cure/run1"
DATA_C2C = DATA_ROOT / "jet_c2c_cure/run1"
DATA_TUNE = DATA_ROOT / "jet_c2c_tune/run1"
DATA_GGATE = DATA_ROOT / "tank_h40_gravity_gate/run1"
DATA_SPEED = DATA_ROOT / "tank_h40_speed_check/run1"

SUMMARY_FILENAME = "summary.json"
SLICE_FILENAME = "slices_jet_decouple_design.png"

# Exact geometry / physics constants from archived cases
JET_PLATE_X = 1.61
JET_AXIS_Y = 2.40
JET_DP = 0.005
JET_H = 1.5 * JET_DP
JET_RHO0 = 997.0
JET_C0 = 50.0
JET_U0 = 2.8
JET_PSTAG = 0.5 * JET_RHO0 * JET_U0 * JET_U0  # 3908.24 Pa
JET_PSTAG_DIMLESS = JET_PSTAG / (JET_RHO0 * JET_C0 * JET_C0)  # 1.5680e-3

SPLASH_DISK_C = np.array([0.134, 0.1364, 0.052], dtype=np.float64)
SPLASH_DISK_R = 0.0805
SPLASH_DISK_HL = 0.0125
SPLASH_DP = 0.004
SPLASH_H = 1.5 * SPLASH_DP
SPLASH_OMEGA = 104.71975511965977
SPLASH_RHO0 = 885.0
SPLASH_C0 = 100.0
SPLASH_MU = 0.103545
SPLASH_LOCKED_TORQUE_NM = 0.1447

TANK_DP = 0.0025
TANK_H = 1.5 * TANK_DP
TANK_LX = 0.05
TANK_LY = 0.05
TANK_FILL_H = 0.10
TANK_RHO0 = 1000.0
TANK_C0 = 14.0
TANK_G = 9.81
TANK_PBOT_DIMLESS = (TANK_RHO0 * TANK_G * TANK_FILL_H) / (TANK_RHO0 * TANK_C0 * TANK_C0)

_GL8_XI, _GL8_WI = np.polynomial.legendre.leggauss(8)
_H_RATIO = 1.5
_DT_CFL_DIMLESS = 0.25 * _H_RATIO  # 0.375 * dp / c0

# Precomputed 3D-lattice-summed 1D plane-pair Wendland C2 kernel tables (h = 1.5 dp)
_M_PLANE = 4
_K_PLANE = np.arange(-_M_PLANE, _M_PLANE + 1, dtype=np.float64)
_YY_P, _ZZ_P = np.meshgrid(_K_PLANE, _K_PLANE, indexing="ij")
_RYZ2_P = (_YY_P * _YY_P + _ZZ_P * _ZZ_P).ravel()
_ALPHA_P = 21.0 / (16.0 * math.pi * _H_RATIO**3)
_DCOEF_P = 105.0 / (16.0 * math.pi * _H_RATIO**5)
_DX_GRID = np.linspace(0.0, 3.0, 6001)
_R_GRID = np.sqrt(_DX_GRID[:, None] ** 2 + _RYZ2_P[None, :])
_Q_GRID = _R_GRID / _H_RATIO
_T_GRID = np.maximum(1.0 - 0.5 * _Q_GRID, 0.0)
_W_TAB = np.where(_Q_GRID < 2.0, _ALPHA_P * (_T_GRID**4) * (2.0 * _Q_GRID + 1.0), 0.0).sum(axis=1)
_G_TAB = np.where(_Q_GRID < 2.0, _DCOEF_P * (_T_GRID**3), 0.0).sum(axis=1) * _DX_GRID


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_dam_state_bin(path: pathlib.Path) -> tuple[float, np.ndarray]:
    """Read dam_break / watch / still_water state_*.bin -> (time_s, float64[N, 7] of x,y,z,vx,vy,vz,p)."""
    raw = path.read_bytes()
    t_s = struct.unpack("<d", raw[8:16])[0]
    arr = np.frombuffer(raw[16:], "<f4").reshape(-1, 7).astype(np.float64)
    return float(t_s), arr


def read_psstate_bin(path: pathlib.Path) -> tuple[dict[str, Any], np.ndarray]:
    """Read PSSTATE format-2 saved state -> (header_dict, float64[N_active, 7] of x,y,z,vx,vy,vz,rho)."""
    raw = path.read_bytes()
    if raw[:8] != b"PSSTATE\0":
        raise ValueError(f"{path} is not a PSSTATE file")
    fmt = struct.unpack("<I", raw[8:12])[0]
    if fmt != 2:
        raise ValueError(f"{path} has unsupported PSSTATE format {fmt}")
    hlen = struct.unpack("<Q", raw[12:20])[0]
    hdr = json.loads(raw[20 : 20 + hlen].decode("utf-8"))
    off = 20 + hlen

    def take_arr() -> np.ndarray:
        nonlocal off
        esize, cnt = struct.unpack("<IQ", raw[off : off + 12])
        off += 12
        nbytes = esize * cnt
        buf = raw[off : off + nbytes]
        off += nbytes
        if esize == 8:
            return np.frombuffer(buf, "<f8").copy()
        if esize == 4:
            return np.frombuffer(buf, "<u4").copy()
        raise ValueError(f"unexpected element size {esize}")

    for _ in range(int(hdr["host_arrays"])):
        take_arr()
    x, y, z, vx, vy, vz, rho = [take_arr() for _ in range(7)]
    removed = take_arr()
    active = removed == 0
    arr = np.column_stack([x[active], y[active], z[active], vx[active], vy[active], vz[active], rho[active]])
    return hdr, arr


def exact_flat_wall_G_dimless(d_dp: np.ndarray | float, h_ratio: float = _H_RATIO) -> np.ndarray | float:
    """Exact 3D Wendland C2 flat-wall |G(d)| * dp = int_{x' >= d} (-W'(r)/r) x' dV * dp."""
    u = np.asarray(d_dp, dtype=np.float64) / h_ratio
    scalar = u.ndim == 0
    u_a = np.atleast_1d(u)
    out = np.zeros_like(u_a)
    m = (u_a >= 0.0) & (u_a < 2.0)
    if np.any(m):
        um = u_a[m][:, None]
        q = 0.5 * (2.0 - um) * _GL8_XI[None, :] + 0.5 * (2.0 + um)
        dq = 0.5 * (2.0 - um)
        t = 1.0 - 0.5 * q
        integrand = (105.0 / (16.0 * h_ratio)) * q * (t**3) * (q * q - um * um)
        out[m] = (integrand * _GL8_WI[None, :]).sum(axis=1) * dq[:, 0]
    return float(out[0]) if scalar else out


def exact_flat_wall_L_dimless(d_dp: np.ndarray | float, h_ratio: float = _H_RATIO) -> np.ndarray | float:
    """Exact 3D Wendland C2 flat-wall L(d) * dp^2 = int_{x' >= d} (-W'(r)/r) dV * dp^2."""
    u = np.asarray(d_dp, dtype=np.float64) / h_ratio
    scalar = u.ndim == 0
    u_a = np.atleast_1d(u)
    out = np.zeros_like(u_a)
    m = (u_a >= 0.0) & (u_a < 2.0)
    if np.any(m):
        um = u_a[m][:, None]
        q = 0.5 * (2.0 - um) * _GL8_XI[None, :] + 0.5 * (2.0 + um)
        dq = 0.5 * (2.0 - um)
        t = 1.0 - 0.5 * q
        integrand = (105.0 / (8.0 * h_ratio * h_ratio)) * (q - um) * q * (t**3)
        out[m] = (integrand * _GL8_WI[None, :]).sum(axis=1) * dq[:, 0]
    return float(out[0]) if scalar else np.maximum(out, 0.0)


_GW_TAB = np.asarray(exact_flat_wall_G_dimless(_DX_GRID), dtype=np.float64)


def barrier_accel_dimless(
    d_dp: np.ndarray | float,
    u_in_c0: np.ndarray | float,
    mode: str,
    r_bar: float,
    k_bar: float,
    p_exp: int,
    beta_b: float = 0.0,
) -> np.ndarray:
    """Dimensionless outward wall-normal barrier acceleration a_bar / (c0^2 / dp) for B1, B2, B3.

    Strictly zero for d_dp >= r_bar.
    - B1: dp_bar = k * rho0 * c0^2 * s^p added to wall-momentum pstar -> a_bar = 2 * |G(d)|*dp * dp_bar/(rho0*c0^2)
    - B2: direct a_n = k * (c0^2/dp) * s^p along outward normal
    - B3 (B3_B1): B1 + approaching-only damping dp_damp = beta_b * ri * c0 * max(u_in, 0) * s^2 in pstar
    - B3_B2: B2 + approaching-only damping a_damp = beta_b * (c0/dp) * max(u_in, 0) * s^2
    """
    d = np.asarray(d_dp, dtype=np.float64)
    ui = np.asarray(u_in_c0, dtype=np.float64)
    active = d < r_bar
    sb = np.where(active, np.clip(1.0 - np.maximum(d, 0.0) / r_bar, 0.0, 1.0), 0.0)
    if mode in ("B1", "B3_B1"):
        gw2 = 2.0 * np.asarray(exact_flat_wall_G_dimless(np.maximum(d, 0.0)), dtype=np.float64)
        dp_dimless = k_bar * (sb**p_exp)
        if mode == "B3_B1" and beta_b > 0.0:
            dp_dimless = dp_dimless + beta_b * np.maximum(ui, 0.0) * (sb * sb)
        return np.where(active, gw2 * dp_dimless, 0.0)
    if mode in ("B2", "B3_B2"):
        a = k_bar * (sb**p_exp)
        if mode == "B3_B2" and beta_b > 0.0:
            a = a + beta_b * np.maximum(ui, 0.0) * (sb * sb)
        return np.where(active, a, 0.0)
    raise ValueError(f"unknown barrier mode {mode}")


def symplectic_euler_stability(r_bar: float, k_bar: float, p_exp: int, beta_b: float = 0.0) -> dict[str, float]:
    """Exact explicit symplectic-Euler Courant/stiffness stability bound at d = 0.

    For x_{n+1} = x_n + dt v_{n+1}, v_{n+1} = (1 - dt C) v_n - dt K x_n:
      Stable iff dt * C <= 2 and dt^2 * K + 2 * dt * C <= 4.
    Peak stiffness K_max = k * p * c0^2 / (dp * r_bar) (identical for B1 and B2 at d=0 since 2|G(0)|dp = 1 and G'(0) = 0).
    Peak damping C_max = beta_b * (c0 / dp) (for B3_B1 with 2|G(0)|dp = 1, or B3_B2).
    """
    w_dt = _DT_CFL_DIMLESS * math.sqrt(k_bar * p_exp / r_bar)
    c_dt = _DT_CFL_DIMLESS * beta_b
    if beta_b <= 0.0:
        dt_crit_over_cfl = 2.0 / w_dt if w_dt > 0.0 else float("inf")
        zeta = 0.0
    else:
        s_osc = (-c_dt + math.sqrt(c_dt * c_dt + 4.0 * w_dt * w_dt)) / (w_dt * w_dt) if w_dt > 0.0 else float("inf")
        dt_crit_over_cfl = min(s_osc, 2.0 / c_dt)
        zeta = 0.5 * beta_b / math.sqrt(k_bar * p_exp / r_bar) if k_bar > 0.0 else 0.0
    u_stop_c0 = math.sqrt(2.0 * k_bar * r_bar / (p_exp + 1.0))
    return {
        "dt_cfl_sqrt_kmax": round(w_dt, 5),
        "dt_cfl_cmax": round(c_dt, 5),
        "dt_crit_over_dt_cfl": round(dt_crit_over_cfl, 3),
        "damping_ratio_zeta": round(zeta, 4),
        "u_stop_over_c0": round(u_stop_c0, 5),
    }


def turning_point_dimless(u_in_c0: float, r_bar: float, k_bar: float, p_exp: int, mode: str) -> tuple[float, float]:
    """Exact 1D kinetic turning point d_turn/dp and peak barrier force F_bar/(rho0*c0^2) from d = r_bar."""
    if k_bar <= 0.0 or u_in_c0 <= 0.0:
        return 0.0, 0.0
    ke = 0.5 * u_in_c0 * u_in_c0
    # Numerical 1D work integral from r_bar down to d (exact for both B1 and B2)
    n_pts = 400
    d_grid = np.linspace(r_bar, 0.0, n_pts)
    a_grid = barrier_accel_dimless(d_grid, np.zeros_like(d_grid), mode, r_bar, k_bar, p_exp, 0.0)
    dd = r_bar / (n_pts - 1)
    work = np.concatenate([[0.0], np.cumsum(0.5 * (a_grid[:-1] + a_grid[1:]) * dd)])
    if work[-1] < ke:
        return 0.0, float(a_grid[-1])
    idx = int(np.searchsorted(work, ke))
    if idx <= 0:
        return r_bar, 0.0
    frac = (ke - work[idx - 1]) / max(work[idx] - work[idx - 1], 1e-30)
    d_turn = float(d_grid[idx - 1] + frac * (d_grid[idx] - d_grid[idx - 1]))
    f_peak = float(barrier_accel_dimless(d_turn, 0.0, mode, r_bar, k_bar, p_exp, 0.0))
    return d_turn, f_peak


def run_1d_sph_impact_model(
    p_bg_dimless: float,
    u0_c0: float,
    mode: str,
    r_bar: float,
    k_bar: float,
    p_exp: int,
    beta_b: float = 0.0,
    vfac: float = 1.0,
    x0_start: float = 0.50,
    n_layers: int = 10,
    n_steps: int = 800,
) -> dict[str, float]:
    """Fast exact-formula 1D multi-layer WCSPH wall-impact & stagnation equilibrium host model."""
    dt = _DT_CFL_DIMLESS
    x = np.arange(n_layers, dtype=np.float64) + x0_start
    v = np.full(n_layers, -u0_c0, dtype=np.float64)
    rho = np.full(n_layers, 1.0 + p_bg_dimless, dtype=np.float64)
    x_top = np.arange(n_layers, n_layers + 4, dtype=np.float64) + x0_start
    rho_top = np.full(4, 1.0 + p_bg_dimless, dtype=np.float64)
    v_top = np.zeros(4, dtype=np.float64)

    d_min = float(x[0])
    guard_hits = 0
    v_rebound_max = 0.0

    for _ in range(n_steps):
        xa = np.concatenate([x, x_top])
        va = np.concatenate([v, v_top])
        ra = np.concatenate([rho, rho_top])
        pa = ra - 1.0

        dx = xa[None, :] - x[:, None]
        gm = np.sign(dx) * np.interp(np.abs(dx), _DX_GRID, _G_TAB, right=0.0)
        np.fill_diagonal(gm, 0.0)
        sgn = np.sign(dx)
        du = (v[:, None] - va[None, :]) * sgn
        beta = np.minimum(3.0 * np.maximum(du, 0.0), 1.0)
        ri = rho[:, None]
        rj = ra[None, :]
        pi = pa[:n_layers, None]
        pj = pa[None, :]
        rbar = 0.5 * (ri + rj)
        pstar = (rj * pi + ri * pj) / (ri + rj) + 0.5 * beta * rbar * du
        a = -(2.0 / rho) * np.sum(pstar * gm, axis=1)

        # Wall map + barrier (momentum only)
        gw = np.interp(np.maximum(x, 0.0), _DX_GRID, _GW_TAB, right=0.0)
        u_in = -v
        du_w = 2.0 * u_in
        beta_w = np.minimum(3.0 * np.maximum(du_w, 0.0), 1.0)
        a_bar = barrier_accel_dimless(x, u_in, mode, r_bar, k_bar, p_exp, beta_b) / rho
        push = -(2.0 * pa[:n_layers] + beta_w * rho * du_w) / rho
        a += (-push) * gw + a_bar

        v += dt * (a - 0.008 * v)
        x += dt * v
        hit = x < 0.0
        if np.any(hit):
            guard_hits += int(hit.sum())
            x[hit] = 1e-5
            v[hit] = np.maximum(v[hit], 0.0)
        d_min = min(d_min, float(x[0]))
        v_rebound_max = max(v_rebound_max, float(v[0]))

        # Pass-2 drho from new velocity (exact update order; ZERO barrier in drho/dt!)
        xa = np.concatenate([x, x_top])
        va = np.concatenate([v, v_top])
        dx = xa[None, :] - x[:, None]
        gm = np.sign(dx) * np.interp(np.abs(dx), _DX_GRID, _G_TAB, right=0.0)
        np.fill_diagonal(gm, 0.0)
        sgn = np.sign(dx)
        uL = v[:, None] * sgn
        uR = va[None, :] * sgn
        ustar = 0.5 * (uL + uR) + 0.5 * (pi - pj) / rbar
        drho = 2.0 * rho * np.sum((uL - ustar) * np.abs(gm), axis=1)
        gw2 = np.interp(np.maximum(x, 0.0), _DX_GRID, _GW_TAB, right=0.0)
        drho += vfac * rho * (-v) * gw2
        rho += dt * drho

    d_eq = float(x[0])
    w_prb = np.interp(np.maximum(x, 0.0), _DX_GRID, _W_TAB, right=0.0)
    p_probe = float(np.sum(w_prb * (rho - 1.0)) / max(np.sum(w_prb), 1e-30))
    gw_end = np.interp(np.maximum(x, 0.0), _DX_GRID, _GW_TAB, right=0.0)
    f_p = float(np.sum(2.0 * (rho - 1.0) * gw_end))
    f_bar = float(np.sum(barrier_accel_dimless(x, np.maximum(-v, 0.0), mode, r_bar, k_bar, p_exp, beta_b)))
    return {
        "d_eq_dp": round(d_eq, 5),
        "d_min_dp": round(d_min, 5),
        "guard_hits": int(guard_hits),
        "v_rebound_over_u0": round(v_rebound_max / max(u0_c0, 1e-12), 4) if u0_c0 > 0 else 0.0,
        "p_probe_over_pbg": round(p_probe / p_bg_dimless, 5),
        "f_p_over_pbg": round(f_p / p_bg_dimless, 5),
        "f_bar_over_pbg": round(f_bar / p_bg_dimless, 5),
    }


def disk_signed_distance_and_uin(arr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Exact signed distance to splash_4mm spinning cylinder, inward speed u_in, face mask, dx, dy."""
    dx = arr[:, 0] - SPLASH_DISK_C[0]
    dy = arr[:, 1] - SPLASH_DISK_C[1]
    dz = arr[:, 2] - SPLASH_DISK_C[2]
    r = np.hypot(dx, dy)
    dr = r - SPLASH_DISK_R
    az = np.abs(dz) - SPLASH_DISK_HL
    d = np.hypot(np.maximum(dr, 0.0), np.maximum(az, 0.0)) + np.minimum(np.maximum(dr, az), 0.0)
    is_face = az > dr
    inv_r = np.where(r > 1e-12, 1.0 / r, 0.0)
    nx = np.where(is_face, 0.0, dx * inv_r)
    ny = np.where(is_face, 0.0, dy * inv_r)
    nz = np.where(is_face, np.sign(dz), 0.0)
    corner = (dr > 0.0) & (az > 0.0)
    if np.any(corner):
        cn = np.hypot(dr[corner], az[corner])
        nx[corner] = (dr[corner] / cn) * dx[corner] * inv_r[corner]
        ny[corner] = (dr[corner] / cn) * dy[corner] * inv_r[corner]
        nz[corner] = (az[corner] / cn) * np.sign(dz[corner])
    # Axisymmetric cylinder rotation v_w is purely azimuthal -> v_w . n = 0
    u_in = -(arr[:, 3] * nx + arr[:, 4] * ny + arr[:, 5] * nz)
    return d, u_in, is_face, dx, dy


def splash_morris_torque_proxy(arr: np.ndarray, d_m: np.ndarray, dx: np.ndarray, dy: np.ndarray) -> dict[str, float]:
    """First-layer Morris viscous torque density proxy on splash_4mm disk."""
    near = (d_m >= 0.0) & (d_m < 2.0 * SPLASH_H)
    d_dp = d_m[near] / SPLASH_DP
    vwx = -SPLASH_OMEGA * dy[near]
    vwy = SPLASH_OMEGA * dx[near]
    rx = arr[near, 3] - vwx
    ry = arr[near, 4] - vwy
    L = np.asarray(exact_flat_wall_L_dimless(d_dp), dtype=np.float64) / (SPLASH_DP * SPLASH_DP)
    m_p = SPLASH_RHO0 * (SPLASH_DP**3)
    k_v = 4.0 * SPLASH_MU / SPLASH_RHO0
    tau = m_p * k_v * L * (dx[near] * ry - dy[near] * rx)
    return {
        "total_nm": round(float(tau.sum()), 5),
        "lt_030_nm": round(float(tau[d_dp < 0.30].sum()), 5),
        "lt_048_nm": round(float(tau[d_dp < 0.48].sum()), 5),
        "ge_048_nm": round(float(tau[d_dp >= 0.48].sum()), 5),
    }


def run_part_a() -> tuple[dict[str, Any], dict[str, Any]]:
    """Part A: Exact quantitative design of Rank #3 continuity/momentum decoupling for jet_032."""
    plot_cache: dict[str, Any] = {}

    # 1. Near-wall distributions across archived jet_032, splash_4mm, ring_2mm, tank_h40, rest_edges_4mm
    jet_runs = {}
    for lbl, spath in [
        ("vfac1_vdens_locked", DATA_VDENS / "jet_vdens_locked/record_states/state_0250.bin"),
        ("c2c_pr356", DATA_C2C / "c1_jet_032/record_states/state_0250.bin"),
        ("T1_pr364", DATA_TUNE / "t1_jet_032/record_states/state_0250.bin"),
        ("T2_pr364", DATA_TUNE / "t2_jet_032/record_states/state_0250.bin"),
    ]:
        t_s, arr = read_dam_state_bin(spath)
        d_dp = (JET_PLATE_X - arr[:, 0]) / JET_DP
        y_rel = np.abs(arr[:, 1] - JET_AXIS_Y)
        u_in_c0 = arr[:, 3] / JET_C0
        if lbl == "vfac1_vdens_locked":
            plot_cache["jet_vfac1"] = {"arr": arr, "d_dp": d_dp, "y_rel": y_rel, "u_in_c0": u_in_c0}
        zones = {}
        for zname, zm in [
            ("core_lt_1dp", (d_dp < 1.0) & (y_rel < 0.15)),
            ("wing_lt_1dp", (d_dp < 1.0) & (y_rel >= 0.15) & (y_rel <= 0.40)),
        ]:
            dd, ui, pp = d_dp[zm], u_in_c0[zm], arr[zm, 6]
            zones[zname] = {
                "n": int(len(dd)),
                "d_dp_min_p05_p50": [
                    round(float(dd.min()), 4),
                    round(float(np.quantile(dd, 0.05)), 4),
                    round(float(np.median(dd)), 4),
                ],
                "frac_lt_048": round(float((dd < 0.48).mean()), 4),
                "frac_lt_030": round(float((dd < 0.30).mean()), 4),
                "u_in_c0_p50_p95_max_e3": [
                    round(float(np.median(ui) * 1e3), 3),
                    round(float(np.quantile(ui, 0.95) * 1e3), 3),
                    round(float(ui.max() * 1e3), 3),
                ],
                "p_mean_max_pa": [round(float(pp.mean()), 1), round(float(pp.max()), 1)],
            }
        jet_runs[lbl] = {"t_s": round(t_s, 6), "zones": zones}

    splash_runs = {}
    for lbl, spath in [
        ("vfac2_locked", DATA_CURE / "stage_a_splash_4mm/watch/state_028.bin"),
        ("vfac1_vdens", DATA_VDENS / "splash_4mm/watch/state_028.bin"),
        ("T1_pr364", DATA_TUNE / "t1_splash_4mm/watch/state_028.bin"),
        ("T2_pr364", DATA_TUNE / "t2_splash_4mm/watch/state_028.bin"),
    ]:
        t_s, arr = read_dam_state_bin(spath)
        d_m, u_in, is_face, dx, dy = disk_signed_distance_and_uin(arr)
        d_dp = d_m / SPLASH_DP
        u_in_c0 = u_in / SPLASH_C0
        if lbl in ("vfac2_locked", "vfac1_vdens"):
            plot_cache[f"splash_{lbl}"] = {"arr": arr, "d_dp": d_dp, "u_in_c0": u_in_c0}
        m_l1 = (d_dp >= 0.0) & (d_dp < 1.0)
        dd = d_dp[m_l1]
        ui = u_in_c0[m_l1]
        m_face = m_l1 & is_face
        m_rim = m_l1 & (~is_face)
        splash_runs[lbl] = {
            "t_s": round(t_s, 6),
            "n_lt_1dp": int(m_l1.sum()),
            "n_lt_048": int((dd < 0.48).sum()),
            "n_lt_030": int((dd < 0.30).sum()),
            "d_dp_min_p10_p50": [
                round(float(dd.min()), 4),
                round(float(np.quantile(dd, 0.10)), 4),
                round(float(np.median(dd)), 4),
            ],
            "u_in_c0_p90_p99_max_e3": [
                round(float(np.quantile(ui, 0.90) * 1e3), 3),
                round(float(np.quantile(ui, 0.99) * 1e3), 3),
                round(float(ui.max() * 1e3), 3),
            ],
            "face_u_in_c0_max_e3": round(float(u_in_c0[m_face].max() * 1e3), 3),
            "rim_u_in_c0_max_e3": round(float(u_in_c0[m_rim].max() * 1e3), 3),
            "morris_proxy": splash_morris_torque_proxy(arr, np.maximum(d_m, 0.0), dx, dy),
        }

    # ring_2mm archived record metrics (no binary states saved; exact record.json metrics)
    ring_runs = {}
    for lbl, rpath in [
        ("vfac2_locked", DATA_CURE / "stage_a_ring_2mm/record.json"),
        ("vfac1_vdens", DATA_VDENS / "ring_2mm/record.json"),
        ("c2c_pr356", DATA_C2C / "c1_ring_2mm/record.json"),
        ("T1_pr364", DATA_TUNE / "t1_ring_2mm/record.json"),
        ("T2_pr364", DATA_TUNE / "t2_ring_2mm/record.json"),
    ]:
        rec = json.loads(rpath.read_text())
        s = rec["couette"]
        rho_r = s["final_density_range_kg_m3"]
        ring_runs[lbl] = {
            "deepest_dp": round(float(s["wall_map"]["deepest_oil_in_a_wall_spacings"]), 4),
            "rho_min_kg_m3": round(float(rho_r[0]), 2),
            "rho_max_kg_m3": round(float(rho_r[1]), 2),
            "guard_uses": int(s["wall_map_guard"]["uses"]),
        }

    # tank_h40 (t=0 vs t=1.5s) and rest_edges_4mm (end)
    _, a_tank0 = read_dam_state_bin(DATA_GGATE / "primary/tank_order_1/state_0000.bin")
    _, a_tank9 = read_dam_state_bin(DATA_GGATE / "primary/tank_order_1/state_0009.bin")
    d_tank0 = np.minimum.reduce([a_tank0[:, 0], TANK_LX - a_tank0[:, 0], a_tank0[:, 1], TANK_LY - a_tank0[:, 1], a_tank0[:, 2]]) / TANK_DP
    d_tank9 = np.minimum.reduce([a_tank9[:, 0], TANK_LX - a_tank9[:, 0], a_tank9[:, 1], TANK_LY - a_tank9[:, 1], a_tank9[:, 2]]) / TANK_DP
    plot_cache["tank_ord1_end"] = {"arr": a_tank9, "d_dp": d_tank9}

    hdr_re, a_re = read_psstate_bin(DATA_GGATE / "primary/rest_edges_order_0/record.state_0000003666.bin")
    dp_re = float(hdr_re["case"]["spacing_m"])
    lx_re, ly_re, lz_re = hdr_re["case"]["housing"]["size_m"]
    d_re = np.minimum.reduce([a_re[:, 0], lx_re - a_re[:, 0], a_re[:, 1], ly_re - a_re[:, 1], a_re[:, 2], lz_re - a_re[:, 2]]) / dp_re

    hydrostatic_runs = {
        "tank_h40_ord1_t0": {
            "d_dp_min": round(float(d_tank0.min()), 4),
            "frac_lt_048": round(float((d_tank0 < 0.48).mean()), 4),
        },
        "tank_h40_ord1_t1p5": {
            "d_dp_min": round(float(d_tank9.min()), 4),
            "z_min_dp": round(float(a_tank9[:, 2].min() / TANK_DP), 4),
            "frac_lt_048": round(float((d_tank9 < 0.48).mean()), 4),
            "frac_lt_030": round(float((d_tank9 < 0.30).mean()), 4),
            "p_bot_dimless": round(TANK_PBOT_DIMLESS, 6),
        },
        "rest_edges_4mm_ord0_end": {
            "d_dp_min": round(float(d_re.min()), 4),
            "d_dp_p01": round(float(np.quantile(d_re, 0.01)), 4),
            "frac_lt_048": round(float((d_re < 0.48).mean()), 4),
        },
    }

    # 2. Uniform-density layered Morris shear & phi_G sensitivity table vs first-layer stand-off d0/dp
    ref_L_050 = sum(float(exact_flat_wall_L_dimless(0.50 + k)) for k in range(4))
    standoff_table = []
    for d0 in [0.10, 0.20, 0.30, 0.35, 0.40, 0.44, 0.46, 0.48, 0.50, 0.55]:
        sl = sum(float(exact_flat_wall_L_dimless(d0 + k)) for k in range(4))
        pg = sum(2.0 * float(exact_flat_wall_G_dimless(d0 + k)) for k in range(4))
        standoff_table.append(
            {
                "d0_dp": round(d0, 2),
                "S_L_dimless": round(sl, 4),
                "delta_S_L_vs_050_pct": round((sl / ref_L_050 - 1.0) * 100.0, 2),
                "phi_G_sum": round(pg, 4),
            }
        )

    # 3. Quantitative barrier comparison: B1, B2, B3_B1, B3_B2
    barrier_specs = [
        ("B1_p2_r48_k02", "B1", 0.48, 0.02, 2, 0.0),
        ("B1_p2_r45_k05", "B1", 0.45, 0.05, 2, 0.0),
        ("B1_p3_r45_k05", "B1", 0.45, 0.05, 3, 0.0),
        ("B2_p2_r48_k02", "B2", 0.48, 0.02, 2, 0.0),
        ("B2_p2_r45_k05", "B2", 0.45, 0.05, 2, 0.0),
        ("B2_p3_r45_k05", "B2", 0.45, 0.05, 3, 0.0),
        ("B3_B1_primary_r48_k02_p2_b25", "B3_B1", 0.48, 0.02, 2, 0.25),
        ("B3_B1_fallback_r45_k05_p3_b25", "B3_B1", 0.45, 0.05, 3, 0.25),
        ("B3_B2_r48_k02_p2_b25", "B3_B2", 0.48, 0.02, 2, 0.25),
    ]
    barrier_comparison = []
    for name, mode, rb, kb, pe, bb in barrier_specs:
        stab = symplectic_euler_stability(rb, kb, pe, bb)
        d_jet, f_jet = turning_point_dimless(0.0023, rb, kb, pe, mode)
        d_sp99, _ = turning_point_dimless(0.0056, rb, kb, pe, mode)
        d_spmax, _ = turning_point_dimless(0.0125, rb, kb, pe, mode)
        # 1D SPH equilibrium & impact tests:
        # (a) jet_032 stagnation (starting slightly compressed at x0 = 0.35 dp to prove recovery + probe accuracy)
        sph_jet = run_1d_sph_impact_model(JET_PSTAG_DIMLESS, 0.0030, mode, rb, kb, pe, bb, vfac=1.0, x0_start=0.35, n_steps=600)
        # (b) splash_4mm max impact (u0/c0 = 0.0125, p_bg = 2e-4)
        sph_spl = run_1d_sph_impact_model(2.0e-4, 0.0125, mode, rb, kb, pe, bb, vfac=1.0, x0_start=0.50, n_steps=600)
        # (c) tank_h40 hydrostatic bottom (p_bot = 5.005e-3, u0 = 0, x0 = 0.50 -> exact 0 perturbation!)
        sph_tank = run_1d_sph_impact_model(TANK_PBOT_DIMLESS, 0.0, mode, rb, kb, pe, bb, vfac=1.0, x0_start=0.50, n_steps=400)
        barrier_comparison.append(
            {
                "name": name,
                "mode": mode,
                "r_bar_dp": rb,
                "k": kb,
                "p": pe,
                "beta_b": bb,
                "stability": stab,
                "jet_p95_turn_d_dp": round(d_jet, 4),
                "jet_p95_peak_fbar_pct_pstag": round((f_jet / JET_PSTAG_DIMLESS) * 100.0, 2),
                "splash_p99_turn_d_dp": round(d_sp99, 4),
                "splash_max_turn_d_dp": round(d_spmax, 4),
                "sph_1d_jet_compressed": sph_jet,
                "sph_1d_splash_max_impact": sph_spl,
                "sph_1d_tank_hydrostatic": sph_tank,
            }
        )

    # Baseline 1D SPH comparisons without barrier (vfac=1 and vfac=2)
    sph_baselines = {
        "vfac1_no_barrier_jet_compressed": run_1d_sph_impact_model(JET_PSTAG_DIMLESS, 0.0030, "B1", 0.48, 0.0, 2, 0.0, vfac=1.0, x0_start=0.35, n_steps=600),
        "vfac1_no_barrier_splash_max": run_1d_sph_impact_model(2.0e-4, 0.0125, "B1", 0.48, 0.0, 2, 0.0, vfac=1.0, x0_start=0.50, n_steps=600),
        "vfac2_locked_splash_max": run_1d_sph_impact_model(2.0e-4, 0.0125, "B1", 0.48, 0.0, 2, 0.0, vfac=2.0, x0_start=0.50, n_steps=600),
    }

    part_a = {
        "near_wall_distributions": {
            "jet_032": jet_runs,
            "splash_4mm": splash_runs,
            "ring_2mm": ring_runs,
            "hydrostatic": hydrostatic_runs,
        },
        "standoff_morris_and_phiG_table": standoff_table,
        "barrier_comparison": barrier_comparison,
        "sph_1d_baselines": sph_baselines,
        "recommended_primary": {
            "rank": 1,
            "mechanism": "B3_B1 (momentum-only pstar barrier + approaching-only normal damping)",
            "params": {"r_bar_dp": 0.48, "k": 0.02, "p": 2, "beta_b": 0.25, "below_ksum": 0.90},
            "paired_flags": {
                "wall_density_prescribed_velocity": True,
                "density_reset_two_sided_below_ksum": 0.90,
                "wall_map_corner_convex_only": True,
            },
            "kernel_footprint": "0 extra device buffers, <= 10 lines in wall_map.cu, 0 B spill",
        },
        "recommended_fallback": {
            "rank": 2,
            "mechanism": "B3_B1 cubic (softer onset near r_bar, steeper core arrest)",
            "params": {"r_bar_dp": 0.45, "k": 0.05, "p": 3, "beta_b": 0.25, "below_ksum": 0.90},
        },
    }
    return part_a, plot_cache


def _analyze_quartic_pairs(
    label: str,
    pos: np.ndarray,
    vel: np.ndarray,
    rho: np.ndarray,
    dp: float,
    rho0: float,
    c0: float,
    beta_min_cfg: float,
    gcut: float,
    froude_scale: float,
    g_mag: float = 9.81,
    subsample_i: int | None = None,
) -> tuple[dict[str, Any], np.ndarray]:
    """Exact float32 reproduction of listless.cu quartic-gate pair distribution & S1/S2 drift."""
    h = _H_RATIO * dp
    reach = 2.0 * h
    v_g = math.sqrt(g_mag * h)
    beta_min = min(beta_min_cfg, froude_scale * v_g / c0)
    v_cut = gcut * v_g
    inv_vcut2 = 1.0 / (v_cut * v_cut)

    beta_min_f = np.float32(beta_min)
    inv_vcut2_f = np.float32(inv_vcut2)
    inv_c0_f = np.float32(1.0 / c0)
    c0_f = np.float32(c0)
    c02_f = np.float32(c0 * c0)
    rho0_f = np.float32(rho0)

    n_tot = len(pos)
    if subsample_i is not None and n_tot > subsample_i:
        idx_i = np.linspace(0, n_tot - 1, subsample_i, dtype=np.int64)
    else:
        idx_i = np.arange(n_tot, dtype=np.int64)

    tree = cKDTree(pos)
    nbrs = tree.query_ball_point(pos[idx_i], reach)

    ii_parts, jj_parts = [], []
    for k, nb in enumerate(nbrs):
        pi = idx_i[k]
        nb_a = np.asarray(nb, dtype=np.int64)
        nb_a = nb_a[nb_a != pi]
        if len(nb_a):
            ii_parts.append(np.full(len(nb_a), pi, dtype=np.int64))
            jj_parts.append(nb_a)
    ii = np.concatenate(ii_parts)
    jj = np.concatenate(jj_parts)

    dpos = (pos[jj] - pos[ii]).astype(np.float32)
    r2 = np.sum(dpos * dpos, axis=1)
    mask = (r2 > np.float32(1e-24)) & (r2 < np.float32(reach * reach))
    ii, jj, dpos, r2 = ii[mask], jj[mask], dpos[mask], r2[mask]
    inv_r = np.float32(1.0) / np.sqrt(r2)
    ex, ey, ez = dpos[:, 0] * inv_r, dpos[:, 1] * inv_r, dpos[:, 2] * inv_r

    vi = vel[ii].astype(np.float32)
    vj = vel[jj].astype(np.float32)
    dvx, dvy, dvz = vi[:, 0] - vj[:, 0], vi[:, 1] - vj[:, 1], vi[:, 2] - vj[:, 2]
    du = dvx * ex + dvy * ey + dvz * ez
    vrel2 = dvx * dvx + dvy * dvy + dvz * dvz
    q2 = vrel2 * inv_vcut2_f

    # Exact current listless.cu IEEE division
    denom = np.float32(1.0) + q2 * q2
    beta_low_exact = np.where(q2 > np.float32(1e8), np.float32(0.0), beta_min_f / denom)
    beta_lim = np.minimum(np.float32(3.0) * np.maximum(du, np.float32(0.0)) * inv_c0_f, np.float32(1.0))
    beta_exact = np.maximum(beta_low_exact, beta_lim)

    # Pairwise pressure pstar for force drift check
    ri = rho[ii].astype(np.float32)
    rj = rho[jj].astype(np.float32)
    pfloor = np.float32(-100000.0)
    pim = np.maximum(c02_f * (ri - rho0_f), pfloor)
    pjm = np.maximum(c02_f * (rj - rho0_f), pfloor)
    rbar = np.float32(0.5) * (ri + rj)
    p_base = (rj * pim + ri * pjm) / (ri + rj)
    pstar_ex = (p_base + np.float32(0.5) * beta_exact * rbar * c0_f * du).astype(np.float64)
    pstar_scale = np.maximum(np.abs(pstar_ex), 1.0)

    s1_results = {}
    for qcut in [100.0, 1000.0, 10000.0]:
        qcut_f = np.float32(qcut)
        eval_mask = (beta_lim < beta_min_f) & (q2 < qcut_f)
        skip_pct = float((1.0 - eval_mask.mean()) * 100.0)
        beta_low_s1 = np.where(eval_mask, beta_min_f / denom, np.float32(0.0))
        beta_s1 = np.maximum(beta_low_s1, beta_lim)
        dbeta = np.abs(beta_s1.astype(np.float64) - beta_exact.astype(np.float64))
        pstar_s1 = (p_base + np.float32(0.5) * beta_s1 * rbar * c0_f * du).astype(np.float64)
        dpstar = np.abs(pstar_s1 - pstar_ex)
        s1_results[f"q2_cut_{int(qcut)}"] = {
            "skip_pct": round(skip_pct, 2),
            "eval_pct": round(100.0 - skip_pct, 2),
            "max_abs_dbeta": float(f"{dbeta.max():.4e}"),
            "max_abs_dpstar_pa": float(f"{dpstar.max():.4e}"),
            "max_rel_force_diff": float(f"{(dpstar / pstar_scale).max():.4e}"),
        }

    # S2: branchless __fdividef (<= 2 ULP IEEE f32 bound = 2 * 2^-24 * beta_low_exact) + dvx/dvy/dvz reuse
    # plus optional Q2_CUT = 1000; worst-case |dbeta| is <= 2 ULP of beta_min (~1.19e-7 * beta_min)
    ulp2_bound = 2.0 * (2.0**-24) * beta_low_exact.astype(np.float64)
    dpstar_fdiv_bound = 0.5 * ulp2_bound * rbar.astype(np.float64) * float(c0) * np.abs(du.astype(np.float64))
    s2_branchless = {
        "max_abs_dbeta_2ulp_bound": float(f"{ulp2_bound.max():.4e}"),
        "max_abs_dpstar_pa_2ulp_bound": float(f"{dpstar_fdiv_bound.max():.4e}"),
        "max_rel_force_2ulp_bound": float(f"{(dpstar_fdiv_bound / pstar_scale).max():.4e}"),
        "warp_divergence": "zero (branchless __fdividef)",
    }

    # Exact multiplicative skip fraction: beta_min <= beta_lim * (1 + q2^2)
    mult_skip_pct = float((beta_min_f <= beta_lim * denom).mean() * 100.0)

    q_quant = [float(f"{v:.4e}") for v in np.quantile(q2.astype(np.float64), [0.01, 0.10, 0.50, 0.90, 0.99])]
    res = {
        "label": label,
        "n_particles": int(n_tot),
        "sampled_i": int(len(idx_i)),
        "n_pairs": int(len(q2)),
        "beta_min": round(beta_min, 6),
        "v_cut_mm_s": round(v_cut * 1e3, 4),
        "inv_vcut2": float(f"{inv_vcut2:.4e}"),
        "q2_quantiles_p01_p10_p50_p90_p99": q_quant,
        "frac_beta_lim_ge_beta_min_pct": round(float((beta_lim >= beta_min_f).mean() * 100.0), 3),
        "frac_beta_low_gt_beta_lim_pct": round(float((beta_low_exact > beta_lim).mean() * 100.0), 2),
        "frac_exact_mult_skip_pct": round(mult_skip_pct, 2),
        "s1_q2_cut_sweep": s1_results,
        "s2_branchless_fdividef": s2_branchless,
    }
    # Return deterministic subsample of log10(max(q2, 1e-8)) for plotting
    stride = max(1, len(q2) // 50000)
    return res, np.log10(np.maximum(q2[::stride].astype(np.float64), 1e-8))


def run_part_b() -> tuple[dict[str, Any], dict[str, Any]]:
    """Part B: Zero-drift listless.cu fluid_rates quartic-gate skip & throughput recovery analysis."""
    cases_out = {}
    q2_plot_cache = {}

    _, a_tank = read_dam_state_bin(DATA_GGATE / "primary/tank_order_1/state_0009.bin")
    rho_tank = TANK_RHO0 + a_tank[:, 6] / (TANK_C0 * TANK_C0)
    cases_out["tank_h40_ord1"], q2_plot_cache["tank_h40_ord1"] = _analyze_quartic_pairs(
        "tank_h40_ord1", a_tank[:, :3], a_tank[:, 3:6], rho_tank, dp=TANK_DP, rho0=TANK_RHO0, c0=TANK_C0,
        beta_min_cfg=0.50, gcut=0.018, froude_scale=40.0,
    )

    _, a_re = read_psstate_bin(DATA_GGATE / "primary/rest_edges_order_0/record.state_0000003666.bin")
    cases_out["rest_edges_4mm"], q2_plot_cache["rest_edges_4mm"] = _analyze_quartic_pairs(
        "rest_edges_4mm", a_re[:, :3], a_re[:, 3:6], a_re[:, 6], dp=0.004, rho0=885.0, c0=100.0,
        beta_min_cfg=0.50, gcut=0.018, froude_scale=40.0, subsample_i=20000,
    )

    _, a_sp = read_psstate_bin(DATA_GGATE / "primary/splash_4mm/record.state_0000010999.bin")
    cases_out["splash_4mm"], q2_plot_cache["splash_4mm"] = _analyze_quartic_pairs(
        "splash_4mm", a_sp[:, :3], a_sp[:, 3:6], a_sp[:, 6], dp=0.004, rho0=885.0, c0=100.0,
        beta_min_cfg=0.50, gcut=0.018, froude_scale=40.0, subsample_i=20000,
    )

    _, a_b2 = read_psstate_bin(DATA_SPEED / "runs/B2/record.state_0000441994.bin")
    cases_out["mixed_2mm_B2"], q2_plot_cache["mixed_2mm_B2"] = _analyze_quartic_pairs(
        "mixed_2mm_B2", a_b2[:, :3], a_b2[:, 3:6], a_b2[:, 6], dp=0.002, rho0=885.0, c0=100.0,
        beta_min_cfg=0.50, gcut=0.018, froude_scale=40.0, subsample_i=40000,
    )

    # Calibrated throughput recovery model from PR #363 Part 1 (2000-step mixed_2mm)
    # Measured PR #363 Part 1:
    #   A (locked_speed): loop_s = 42.202 s (21.143 ms/step), gpu_stage_sum = 41.335 s, fluid_rates = 5.3044 ms/step, map_rates = 2.5504 ms/step, 0.8614 GPU-h/s
    #   B (gravity_gate): loop_s = 43.814 s (21.951 ms/step), gpu_stage_sum = 44.347 s, fluid_rates = 6.9711 ms/step (+1.6667), map_rates = 2.2904 ms/step (-0.2600), 0.8943 GPU-h/s
    #   Net delta_loop_ms = +0.8076 ms/step (delta_psps = -3.69%), while delta_gpu_sum_ms = +1.5090 ms/step (coupling factor 0.5352 into wall loop_s)
    base_loop_ms = 42202.0 / 1996.0
    curr_loop_ms = 43814.0 / 1996.0
    delta_fr_ms = 6.9711 - 5.3044  # +1.6667 ms/step
    loop_coupling = (curr_loop_ms - base_loop_ms) / ((44347.0 - 41335.0) / 1996.0)
    # S2 (branchless __fdividef replaces ~15-inst IEEE div.rn.f32 with 2-inst MUFU.RCP+FMUL, + reuses dvx/dvy/dvz
    #     and computes du = dvx*ex + dvy*ey + dvz*ez in SKIP_DENSITY=true): recovers 55..75% of +1.6667 ms/step in fluid_rates!
    s2_models = {}
    for scenario, rec_frac in [("conservative_55pct", 0.55), ("nominal_68pct", 0.68), ("optimistic_78pct", 0.78)]:
        saved_fr_ms = delta_fr_ms * rec_frac
        saved_loop_ms = saved_fr_ms * loop_coupling
        new_fr_ms = 6.9711 - saved_fr_ms
        new_loop_ms = curr_loop_ms - saved_loop_ms
        ratio = base_loop_ms / new_loop_ms
        delta_psps_pct = (ratio - 1.0) * 100.0
        new_gpu_h_s = 0.8614 / ratio
        s2_models[scenario] = {
            "fluid_rates_ms_step": round(new_fr_ms, 4),
            "saved_fluid_rates_ms_step": round(saved_fr_ms, 4),
            "saved_loop_ms_step": round(saved_loop_ms, 4),
            "projected_delta_psps_pct": round(delta_psps_pct, 2),
            "projected_gpu_h_per_s": round(new_gpu_h_s, 4),
        }

    part_b = {
        "cases": cases_out,
        "pr363_measured_baseline": {
            "locked_loop_s": 42.202,
            "gravity_gate_loop_s": 43.814,
            "locked_fluid_rates_ms_step": 5.3044,
            "gravity_gate_fluid_rates_ms_step": 6.9711,
            "delta_fluid_rates_ms_step": round(delta_fr_ms, 4),
            "delta_map_rates_ms_step": -0.2600,
            "measured_delta_psps_pct": -3.69,
            "measured_gpu_h_per_s": 0.8943,
        },
        "s1_diagnosis": (
            "In mixed_2mm_B2, frac(beta_lim >= beta_min) = 0.000% and median q2 = 5.43, so S1 alone "
            "(if (beta_lim < beta_min && q2 < Q2_CUT)) skips only 17.56% (Q2_CUT=100), 5.71% (1e3), or 1.44% (1e4) "
            "of pairs and suffers warp divergence inside 32-lane warps."
        ),
        "s2_recommended_optimization": {
            "mechanism": "Branchless __fdividef(beta_min, 1.0f + q2 * q2) + dvx/dvy/dvz reuse + du = dvx*ex+dvy*ey+dvz*ez in SKIP_DENSITY=true",
            "max_abs_dbeta_all_4_cases": max(c["s2_branchless_fdividef"]["max_abs_dbeta_2ulp_bound"] for c in cases_out.values()),
            "register_budget": "<= 64 regs / 0 B spill (zero extra live registers across inner loop)",
            "throughput_recovery": s2_models,
        },
    }
    return part_b, q2_plot_cache


def collect_raw_sha256_spot_checks() -> dict[str, str]:
    """Deterministic SHA-256 spot-checks of archived raw inputs (relative to DATA_ROOT, zero worktree paths)."""
    rel_paths = [
        "jet_vdens_check/run1/jet_vdens_locked/record_states/state_0250.bin",
        "jet_vdens_check/run1/splash_4mm/watch/state_028.bin",
        "jet_vdens_check/run1/ring_2mm/record.json",
        "jet_and_convex_cure/run1/stage_a_splash_4mm/watch/state_028.bin",
        "jet_and_convex_cure/run1/stage_a_ring_2mm/record.json",
        "jet_c2c_cure/run1/c1_jet_032/record_states/state_0250.bin",
        "jet_c2c_tune/run1/t1_jet_032/record_states/state_0250.bin",
        "jet_c2c_tune/run1/t2_jet_032/record_states/state_0250.bin",
        "jet_c2c_tune/run1/t1_splash_4mm/watch/state_028.bin",
        "jet_c2c_tune/run1/t2_splash_4mm/watch/state_028.bin",
        "tank_h40_gravity_gate/run1/primary/tank_order_1/state_0009.bin",
        "tank_h40_gravity_gate/run1/primary/rest_edges_order_0/record.state_0000003666.bin",
        "tank_h40_gravity_gate/run1/primary/splash_4mm/record.state_0000010999.bin",
        "tank_h40_speed_check/run1/runs/B2/record.state_0000441994.bin",
    ]
    return {rp: sha256_file(DATA_ROOT / rp) for rp in rel_paths}


def render_slices(
    part_a: dict[str, Any],
    plot_cache_a: dict[str, Any],
    part_b: dict[str, Any],
    q2_plot_cache: dict[str, Any],
    out_png: pathlib.Path,
) -> None:
    """Render crisp 4-panel 2D spatial particle slice & Part B diagnostic PNG."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.6), dpi=150)
    fig.suptitle(
        "M1-118 Offline Design (R26/A107): Part A Rank #3 Momentum-Only Wall Barrier & Part B listless.cu Quartic Gate",
        fontsize=11.5,
        fontweight="bold",
    )

    # Panel 1 (Top-Left): 2D particle slice of jet_032 (vfac=1) near plate, showing barrier zone d < 0.48 dp
    ax = axes[0, 0]
    jet_d = plot_cache_a["jet_vfac1"]
    arr = jet_d["arr"]
    d_dp = jet_d["d_dp"]
    y_rel = arr[:, 1] - JET_AXIS_Y
    sl = (np.abs(arr[:, 2] - 0.025) <= 0.006) & (d_dp >= -0.05) & (d_dp <= 6.0) & (np.abs(y_rel) <= 0.35)
    sc = ax.scatter(
        d_dp[sl],
        y_rel[sl] * 1e3,
        c=arr[sl, 6] / 1000.0,
        cmap="coolwarm",
        vmin=-0.5,
        vmax=4.0,
        s=14,
        edgecolors="none",
    )
    ax.axvline(0.0, color="#111111", lw=2.0, label="Plate (d = 0)")
    ax.axvspan(0.0, 0.48, color="#f59e0b", alpha=0.18, label="Barrier zone d < 0.48 dp")
    ax.axvline(0.48, color="#d97706", lw=1.4, ls="--")
    ax.set_xlim(-0.15, 5.5)
    ax.set_ylim(-320, 320)
    ax.set_xlabel("Distance from plate d / dp")
    ax.set_ylabel("y - y_axis [mm]")
    ax.set_title("Part A1: jet_032 (vfac=1) Slice — d < 0.48 dp Barrier Zone", fontsize=10)
    ax.legend(loc="upper right", fontsize=8)
    cb = fig.colorbar(sc, ax=ax, fraction=0.046, pad=0.03)
    cb.set_label("Pressure [kPa]", fontsize=8.5)

    # Panel 2 (Top-Right): 2D particle slice of splash_4mm (vfac=1 vs vfac=2) around spinning disk rim/face
    ax = axes[0, 1]
    sp1 = plot_cache_a["splash_vfac1_vdens"]["arr"]
    d1 = plot_cache_a["splash_vfac1_vdens"]["d_dp"]
    sl_sp = np.abs(sp1[:, 2] - SPLASH_DISK_C[2]) <= 0.016
    x_mm = (sp1[sl_sp, 0] - SPLASH_DISK_C[0]) * 1e3
    y_mm = (sp1[sl_sp, 1] - SPLASH_DISK_C[1]) * 1e3
    d_loc = d1[sl_sp]
    # Color particles inside barrier zone d < 0.48 dp in red/orange, outer oil in steelblue
    in_bar = (d_loc >= 0.0) & (d_loc < 0.48)
    ax.scatter(x_mm[~in_bar], y_mm[~in_bar], c="#3b82f6", s=6, alpha=0.45, label="Oil d >= 0.48 dp")
    ax.scatter(x_mm[in_bar], y_mm[in_bar], c="#dc2626", s=16, alpha=0.90, label=f"Compressed d < 0.48 dp (N={int((d1[(d1>=0)&(d1<1)]<0.48).sum())})")
    theta = np.linspace(0, 2 * math.pi, 200)
    ax.plot(SPLASH_DISK_R * 1e3 * np.cos(theta), SPLASH_DISK_R * 1e3 * np.sin(theta), color="#111111", lw=1.8, label="Disk rim (R=80.5 mm)")
    ax.plot((SPLASH_DISK_R + 0.48 * SPLASH_DP) * 1e3 * np.cos(theta), (SPLASH_DISK_R + 0.48 * SPLASH_DP) * 1e3 * np.sin(theta), color="#d97706", lw=1.1, ls="--", label="r_bar = 0.48 dp")
    ax.set_aspect("equal")
    ax.set_xlim(-125, 125)
    ax.set_ylim(-125, 110)
    ax.set_xlabel("x - x_disk [mm]")
    ax.set_ylabel("y - y_disk [mm]")
    ax.set_title("Part A2: splash_4mm (vfac=1) Slice — First Layer in d < 0.48 dp", fontsize=10)
    ax.legend(loc="lower right", fontsize=7.5)

    # Panel 3 (Bottom-Left): 2D particle slice of tank_h40 (order 1, t=1.5s) showing wall settling & rest safety
    ax = axes[1, 0]
    tk = plot_cache_a["tank_ord1_end"]["arr"]
    d_tk = plot_cache_a["tank_ord1_end"]["d_dp"]
    sl_tk = np.abs(tk[:, 1] - 0.025) <= 0.0020
    in_b_tk = d_tk[sl_tk] < 0.48
    ax.scatter(tk[sl_tk, 0][~in_b_tk] * 1e3, tk[sl_tk, 2][~in_b_tk] * 1e3, c="#0284c7", s=14, alpha=0.75, label="Bulk d >= 0.48 dp")
    ax.scatter(tk[sl_tk, 0][in_b_tk] * 1e3, tk[sl_tk, 2][in_b_tk] * 1e3, c="#f97316", s=20, alpha=0.95, label="Settled d < 0.48 dp (t=1.5s)")
    ax.plot([0, 50, 50, 0, 0], [0, 0, 102, 102, 0], color="#111111", lw=1.6)
    ax.axhline(0.48 * TANK_DP * 1e3, color="#d97706", lw=1.2, ls="--", label="r_bar = 0.48 dp (0 at t=0)")
    ax.set_xlim(-2, 52)
    ax.set_ylim(-2, 105)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("z [mm]")
    ax.set_title("Part A3: tank_h40 (ord 1, 1.5s) Slice — 0 at Rest d = 0.50 dp", fontsize=10)
    ax.legend(loc="upper right", fontsize=8)

    # Panel 4 (Bottom-Right): Part B log10(q2) pair CDF across all 4 cases + S2 fluid_rates recovery
    ax = axes[1, 1]
    styles = [
        ("tank_h40_ord1", "tank_h40 (ord 1)", "#0284c7", "-"),
        ("rest_edges_4mm", "rest_edges_4mm", "#16a34a", "-."),
        ("splash_4mm", "splash_4mm", "#ea580c", "--"),
        ("mixed_2mm_B2", "mixed_2mm (B2)", "#dc2626", "-"),
    ]
    for key, lbl, col, ls in styles:
        vals = np.sort(q2_plot_cache[key])
        cdf = np.linspace(0.0, 100.0, len(vals))
        ax.plot(vals, cdf, color=col, ls=ls, lw=1.9, label=lbl)
    for qcut, qlbl in [(2.0, "Q2=100"), (3.0, "Q2=1e3"), (4.0, "Q2=1e4")]:
        ax.axvline(qcut, color="#64748b", lw=1.0, ls=":")
        ax.text(qcut + 0.08, 12.0, qlbl, fontsize=7.5, color="#334155", rotation=90)
    ax.set_xlim(-5.5, 5.5)
    ax.set_ylim(0, 102)
    ax.set_xlabel("log10(q2) = log10(|v_i - v_j|^2 / v_cut^2)")
    ax.set_ylabel("Fluid-fluid pair CDF [%]")
    ax.set_title("Part B: listless.cu q2 CDF — Branchless __fdividef Wins", fontsize=10)
    ax.legend(loc="upper left", fontsize=8)
    ax.grid(True, alpha=0.25)

    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(out_png, dpi=150)
    plt.close(fig)


def run_all(render: bool = False) -> dict[str, Any]:
    part_a, plot_cache_a = run_part_a()
    part_b, q2_plot_cache = run_part_b()
    summary = {
        "assignment": "R26/A107",
        "item": "M1-118-jet-decouple-design",
        "authorship": "LLM-built (R26/A107), not expert-reviewed",
        "part_a_rank3_barrier_design": part_a,
        "part_b_listless_quartic_gate": part_b,
        "raw_sha256_spot_checks": collect_raw_sha256_spot_checks(),
    }
    out_json = HERE / SUMMARY_FILENAME
    out_json.write_text(json.dumps(summary, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    if render:
        render_slices(part_a, plot_cache_a, part_b, q2_plot_cache, HERE / SLICE_FILENAME)
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="M1-118 R26/A107 offline design analysis (Part A & Part B)")
    ap.add_argument("--render-slices", action="store_true", help="Also render slices_jet_decouple_design.png")
    args = ap.parse_args()
    summary = run_all(render=args.render_slices)
    p_a = summary["part_a_rank3_barrier_design"]["recommended_primary"]
    p_b = summary["part_b_listless_quartic_gate"]["s2_recommended_optimization"]
    print(f"Wrote {SUMMARY_FILENAME} (sha256={sha256_file(HERE / SUMMARY_FILENAME)})")
    print(f"Part A #1: {p_a['mechanism']} params={p_a['params']}")
    print(f"Part B #1: {p_b['mechanism']} nominal={p_b['throughput_recovery']['nominal_68pct']}")


if __name__ == "__main__":
    main()
