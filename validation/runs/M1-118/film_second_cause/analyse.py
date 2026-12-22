#!/usr/bin/env python3
"""Offline first-principles root-cause diagnosis for M1-118 (R26/A93):
  Part A: Thin-film second detachment cause (4 mm & 1-2 mm) + Decision 0033 §7 fast-wheel spec.
  Part B: tank_h40 Cause-2 zero-dynamic-regression cure analysis & ranking.

LLM-built (R26/A93), not expert-reviewed.
100% offline (ZERO GPU runs, ZERO solver edits). Deterministic summary.json output.

Usage:
    python3 validation/runs/M1-118/film_second_cause/analyse.py [--render-slices]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pathlib
import struct
from typing import Any

os.environ.setdefault("NUMBA_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import numpy as np
from numba import njit
from scipy.spatial import cKDTree

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_DATA_ROOT = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118")

# Film physical constants (cases/couette/film_thin.json, film_roll.json)
FILM_R = 0.08
FILM_G = 9.81
FILM_RHO0 = 885.0
FILM_NU = 0.002
FILM_MU = FILM_RHO0 * FILM_NU
FILM_OMEGA = 1.25
FILM_U = FILM_OMEGA * FILM_R
FILM_C0 = 10.0
FILM_SIGMA_OIL = 0.0305  # FVA3 oil surface tension (Hildebrand et al. 2022)

# tank_h40 / splash_4mm / ring_2mm constants
TANK_DP = 0.0025
TANK_C0 = 14.0
TANK_RHO0 = 1000.0
TANK_MU = 0.001

SPLASH_DP = 0.004
SPLASH_C0 = 80.0
SPLASH_RHO0 = 885.0
SPLASH_MU = 0.103545
SPLASH_DISK_XY = (0.134, 0.1364)

RING_DP = 0.002
RING_C0 = 100.0
RING_RHO0 = 885.0
RING_MU = 0.103545
RING_R1 = 0.080
RING_R2 = 0.097
RING_U1 = 10.0
RING_T_EVAL = 0.014


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_bin_state(path: pathlib.Path) -> tuple[float, np.ndarray]:
    """Read <dd header (float(N), t_s) + float32 (N, 7) [x,y,z,vx,vy,vz,p]."""
    raw = path.read_bytes()
    if len(raw) < 16:
        raise ValueError(f"State file too short: {path}")
    n_f, t_s = struct.unpack("<dd", raw[:16])
    n = int(round(n_f))
    arr = np.frombuffer(raw, dtype="<f4", offset=16)
    if arr.size != n * 7:
        raise ValueError(f"Unexpected payload size in {path}: {arr.size} != {n * 7}")
    return float(t_s), arr.reshape(n, 7).copy()


def film_thickness(angle_rad: float, flow_over_largest: float = 0.8) -> float:
    q = flow_over_largest * (2.0 / 3.0) * FILM_U * math.sqrt(FILM_U * FILM_NU / FILM_G)
    lo, hi = 0.0, 1.5 * q / FILM_U
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        res = FILM_U * mid - FILM_G * (mid ** 3) * math.cos(angle_rad) / (3.0 * FILM_NU) - q
        if res < 0.0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def film_surface(angle_rad: float, flow_over_largest: float = 0.8) -> float:
    h = film_thickness(angle_rad, flow_over_largest)
    return math.sqrt(FILM_R * FILM_R + 2.0 * FILM_R * h) - FILM_R


def film_speed(angle_rad: float, y_above_wall: float, flow_over_largest: float = 0.8) -> float:
    h = film_thickness(angle_rad, flow_over_largest)
    yc = max(0.0, min(y_above_wall, h))
    return FILM_U - (FILM_G * math.cos(angle_rad) / FILM_NU) * (h * yc - 0.5 * yc * yc)


def make_film_start(dp: float, length_z: float, flow: float = 0.8) -> tuple[np.ndarray, np.ndarray]:
    """Exact reproduction of crates/particlesimulation/src/film.rs::start."""
    nz = round(length_z / dp)
    rings = math.ceil(film_surface(0.0, flow) / dp)
    want = max(1, round(0.3 * nz))
    stride = want
    while math.gcd(stride, nz) != 1:
        stride += 1
    pos, vel = [], []
    for kz in range(nz):
        z = (kz + 0.5) * dp
        for k in range(rings):
            low = k * dp
            r = FILM_R + (k + 0.5) * dp
            n = max(1, round(2.0 * math.pi * r / dp))
            off = 0.5 if (k + kz) % 2 == 1 else 0.0
            s_acc = ((stride * kz) % nz) / nz + 0.5 / nz
            for i in range(n):
                a = 2.0 * math.pi * (i + off) / n
                surf = film_surface(a, flow)
                if surf < low + dp:
                    s_acc += ((FILM_R + max(surf, low)) ** 2 - (FILM_R + low) ** 2) * math.pi / n / (dp * dp)
                    if s_acc < 1.0:
                        continue
                    s_acc -= 1.0
                u = film_speed(a, r - FILM_R, flow)
                pos.append([r * math.cos(a), r * math.sin(a), z])
                vel.append([-u * math.sin(a), u * math.cos(a), 0.0])
    return np.array(pos, dtype=np.float64), np.array(vel, dtype=np.float64)


def cyl_wall_table(h: float, r_cyl: float, n_d: int = 401) -> np.ndarray:
    """Exact Wendland C2 wall integrals outside a cylinder of radius r_cyl.
    Columns: S, G_r, L, M, T_rr, T_tt, T_zz, K_rr, K_tt, K_zz.
    """
    al = 21.0 / (16.0 * math.pi * h ** 3)

    def rad(q: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        q = np.minimum(q, 2.0)
        return (
            q ** 3 * (1.0 / 3.0 + q ** 2 * (-0.5 + q * (5.0 / 12.0 + q * (-15.0 / 112.0 + q / 64.0)))),
            q ** 4 * (1.25 + q * (-1.5 + q * (0.625 - q * 5.0 / 56.0))),
            q ** 3 * (5.0 / 3.0 + q * (-1.875 + q * (0.75 - q * 5.0 / 48.0))),
            q ** 5 * (1.0 + q * (-1.25 + q * (15.0 / 28.0 - q * 5.0 / 64.0))),
        )

    cx, cw = np.polynomial.legendre.leggauss(24)
    px, pw = np.polynomial.legendre.leggauss(24)
    mu = 0.5 * (cx + 1.0)
    w_mu = 0.5 * cw
    phi = 0.25 * math.pi * (px + 1.0)
    w_phi = 0.25 * math.pi * pw
    mu_g, phi_g = np.meshgrid(mu, phi, indexing="ij")
    w_g = np.outer(w_mu, w_phi) * 4.0
    sin_a = np.sqrt(np.maximum(0.0, 1.0 - mu_g ** 2))
    ex = mu_g
    ey = sin_a * np.cos(phi_g)
    ez = sin_a * np.sin(phi_g)
    a_coef = ex ** 2 + ey ** 2
    ds = np.linspace(0.0, 2.0 * h, n_d)
    out = np.zeros((n_d, 10), dtype=np.float64)
    for idx, d in enumerate(ds):
        b_half = (r_cyl + d) * ex
        c_coef = 2.0 * r_cyl * d + d * d
        disc = b_half ** 2 - a_coef * c_coef
        valid = (disc > 0.0) & (a_coef > 1e-15)
        if not np.any(valid):
            continue
        sq = np.sqrt(np.where(valid, disc, 0.0))
        safe_a = np.where(valid, a_coef, 1.0)
        s1 = np.where(valid, (b_half - sq) / safe_a, 2.0 * h)
        s2 = np.where(valid, (b_half + sq) / safe_a, 2.0 * h)
        q1 = np.minimum(s1 / h, 2.0)
        q2 = np.minimum(s2 / h, 2.0)
        mask = q2 > q1
        if not np.any(mask):
            continue
        r1 = rad(q1)
        r2 = rad(q2)
        d0 = np.where(mask, r2[0] - r1[0], 0.0) * w_g
        d1 = np.where(mask, r2[1] - r1[1], 0.0) * w_g
        d2 = np.where(mask, r2[2] - r1[2], 0.0) * w_g
        d3 = np.where(mask, r2[3] - r1[3], 0.0) * w_g
        out[idx, 0] = d0.sum() * al * h ** 3
        out[idx, 1] = (d1 * ex).sum() * al * h ** 2
        out[idx, 2] = d2.sum() * al * h
        out[idx, 3] = d1.sum() * al * h ** 2
        out[idx, 4] = (d3 * ex * ex).sum() * al * h ** 3
        out[idx, 5] = (d3 * ey * ey).sum() * al * h ** 3
        out[idx, 6] = (d3 * ez * ez).sum() * al * h ** 3
        out[idx, 7] = (d2 * ex * ex).sum() * al * h
        out[idx, 8] = (d2 * ey * ey).sum() * al * h
        out[idx, 9] = (d2 * ez * ez).sum() * al * h
    return out


def flat_wall_table(h: float, n: int = 1001) -> np.ndarray:
    """Flat-wall Wendland C2 integrals S, G, L, M, T_nn for 1D host model."""
    q = np.linspace(0.0, 2.0, n)
    gx, gw = np.polynomial.legendre.leggauss(64)
    al = 21.0 / (16.0 * math.pi * h ** 3)

    def rad(qv: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        qv = np.minimum(qv, 2.0)
        return (
            qv ** 3 * (1.0 / 3.0 + qv ** 2 * (-0.5 + qv * (5.0 / 12.0 + qv * (-15.0 / 112.0 + qv / 64.0)))),
            qv ** 4 * (1.25 + qv * (-1.5 + qv * (0.625 - qv * 5.0 / 56.0))),
            qv ** 3 * (5.0 / 3.0 + qv * (-1.875 + qv * (0.75 - qv * 5.0 / 48.0))),
            qv ** 5 * (1.0 + qv * (-1.25 + qv * (15.0 / 28.0 - qv * 5.0 / 64.0))),
        )

    out = np.zeros((n, 5), dtype=np.float64)
    for idx, d in enumerate(q):
        lo = d / 2.0
        c = lo + (1.0 - lo) * (gx + 1.0) / 2.0
        wt = (1.0 - lo) / 2.0 * gw * 2.0 * math.pi
        a = rad(d / c)
        b = rad(np.full(c.size, 2.0))
        s, g, l, t = ((b[k] - a[k]) * wt for k in range(4))
        out[idx] = s.sum(), (g * c).sum(), l.sum(), g.sum(), (t * c * c).sum()
    return out * al * np.array([h ** 3, h ** 2, h, h ** 2, h ** 3])


@njit(cache=False)
def _pairs_cyl(x: np.ndarray, lz: float, reach: float) -> np.ndarray:
    n = x.shape[0]
    out = np.empty((n * 128, 2), np.int32)
    m = 0
    r2_max = reach * reach
    for i in range(n):
        for j in range(i + 1, n):
            dx = x[j, 0] - x[i, 0]
            if abs(dx) >= reach:
                continue
            dy = x[j, 1] - x[i, 1]
            if abs(dy) >= reach:
                continue
            dz = x[j, 2] - x[i, 2]
            dz -= lz * np.rint(dz / lz)
            if dx * dx + dy * dy + dz * dz < r2_max:
                if m < out.shape[0]:
                    out[m, 0] = i
                    out[m, 1] = j
                    m += 1
    return out[:m].copy()


@njit(cache=False)
def _shift_cyl(
    x: np.ndarray,
    v: np.ndarray,
    rho: np.ndarray,
    pairs: np.ndarray,
    lz: float,
    dp: float,
    h: float,
    al: float,
    mass: float,
    dt: float,
    table: np.ndarray,
    out: np.ndarray,
) -> None:
    n = x.shape[0]
    top = table.shape[0] - 1
    gam = np.empty(n)
    gg = np.zeros((n, 3))
    gc = np.zeros((n, 3))
    wdp = al * (1.0 - 0.5 * dp / h) ** 4 * (2.0 * dp / h + 1.0)
    for i in range(n):
        gam[i] = mass / rho[i] * al
        rad_i = math.hypot(x[i, 0], x[i, 1])
        d = rad_i - FILM_R
        f = d / (2.0 * h) * top
        if f < top:
            k = max(int(f), 0)
            fr = max(f - k, 0.0)
            if k >= top:
                k = top - 1
                fr = 1.0
            sw = table[k, 0] * (1.0 - fr) + table[k + 1, 0] * fr
            gw = table[k, 1] * (1.0 - fr) + table[k + 1, 1] * fr
            rx = x[i, 0] / rad_i
            ry = x[i, 1] / rad_i
            gam[i] += sw
            gg[i, 0] -= gw * rx
            gg[i, 1] -= gw * ry
            gc[i, 0] -= gw * rx
            gc[i, 1] -= gw * ry
    for q in range(pairs.shape[0]):
        i, j = pairs[q, 0], pairs[q, 1]
        dx = x[j, 0] - x[i, 0]
        dy = x[j, 1] - x[i, 1]
        dz = x[j, 2] - x[i, 2]
        dz -= lz * np.rint(dz / lz)
        r = math.sqrt(dx * dx + dy * dy + dz * dz)
        if r >= 2.0 * h or r <= 1e-12 * h:
            continue
        s = 1.0 - 0.5 * r / h
        w_val = al * s ** 4 * (2.0 * r / h + 1.0)
        k_val = al / h * (5.0 * r / h) * s ** 3 / r
        t_val = 1.0 + 0.2 * (w_val / wdp) ** 4
        vi_vol = mass / rho[j]
        vj_vol = mass / rho[i]
        gam[i] += vi_vol * w_val
        gam[j] += vj_vol * w_val
        ei = k_val * vi_vol
        ej = -k_val * vj_vol
        gg[i, 0] += ei * dx
        gg[i, 1] += ei * dy
        gg[i, 2] += ei * dz
        gc[i, 0] += ei * t_val * dx
        gc[i, 1] += ei * t_val * dy
        gc[i, 2] += ei * t_val * dz
        gg[j, 0] += ej * dx
        gg[j, 1] += ej * dy
        gg[j, 2] += ej * dz
        gc[j, 0] += ej * t_val * dx
        gc[j, 1] += ej * t_val * dy
        gc[j, 2] += ej * t_val * dz
    for i in range(n):
        out[i, 0] = 0.0
        out[i, 1] = 0.0
        out[i, 2] = 0.0
        if gam[i] < 0.4:
            continue
        spd = math.sqrt(v[i, 0] ** 2 + v[i, 1] ** 2 + v[i, 2] ** 2)
        d_coef = 2.0 * h * spd * dt
        ex = -d_coef * gc[i, 0]
        ey = -d_coef * gc[i, 1]
        ez = -d_coef * gc[i, 2]
        if gam[i] < 0.9:
            gn = math.sqrt(gg[i, 0] ** 2 + gg[i, 1] ** 2 + gg[i, 2] ** 2)
            if gn == 0.0:
                continue
            nx = -gg[i, 0] / gn
            ny = -gg[i, 1] / gn
            nz = -gg[i, 2] / gn
            dot = ex * nx + ey * ny + ez * nz
            ex -= dot * nx
            ey -= dot * ny
            ez -= dot * nz
        en = math.sqrt(ex * ex + ey * ey + ez * ez)
        if en > 0.05 * dp:
            sc = 0.05 * dp / en
            ex *= sc
            ey *= sc
            ez *= sc
        rad_i = math.hypot(x[i, 0], x[i, 1])
        if rad_i - FILM_R < 2.0 * h:
            rx = x[i, 0] / rad_i
            ry = x[i, 1] / rad_i
            dot = ex * rx + ey * ry
            ex -= dot * rx
            ey -= dot * ry
        out[i, 0] = ex
        out[i, 1] = ey
        out[i, 2] = ez


@njit(cache=False)
def _eval_budget_cyl(
    x: np.ndarray,
    v: np.ndarray,
    rho: np.ndarray,
    pairs: np.ndarray,
    lz: float,
    dp: float,
    h: float,
    al: float,
    mass: float,
    table: np.ndarray,
    suction_ev: bool,
    central: bool,
) -> np.ndarray:
    """Return per-particle 16-column force & drho budget:
    [0:theta_rad, 1:d_m, 2:p_pa,
     3:g_r, 4:fp_r, 5:wp_r, 6:wt_r, 7:fv_r, 8:wv_r,
     9:g_t, 10:fp_t, 11:wt_t, 12:wv_t,
     13:dr_motion, 14:dr_jump, 15:dr_diff]
    """
    n = x.shape[0]
    top = table.shape[0] - 1
    c02 = FILM_C0 * FILM_C0
    out = np.zeros((n, 16), dtype=np.float64)
    fp_x = np.zeros(n)
    fp_y = np.zeros(n)
    fv_x = np.zeros(n)
    fv_y = np.zeros(n)
    for q in range(pairs.shape[0]):
        i, j = pairs[q, 0], pairs[q, 1]
        dx = x[j, 0] - x[i, 0]
        dy = x[j, 1] - x[i, 1]
        dz = x[j, 2] - x[i, 2]
        dz -= lz * np.rint(dz / lz)
        r = math.sqrt(dx * dx + dy * dy + dz * dz)
        if r >= 2.0 * h or r <= 1e-12 * h:
            continue
        s = 1.0 - 0.5 * r / h
        dw = al / h * (-5.0 * r / h) * s * s * s
        ex, ey, ez = dx / r, dy / r, dz / r
        ri, rj = rho[i], rho[j]
        pi, pj = c02 * (ri - FILM_RHO0), c02 * (rj - FILM_RHO0)
        dvx, dvy, dvz = v[i, 0] - v[j, 0], v[i, 1] - v[j, 1], v[i, 2] - v[j, 2]
        du = dvx * ex + dvy * ey + dvz * ez
        rbar = 0.5 * (ri + rj)
        beta = min(3.0 * max(du, 0.0) / FILM_C0, 1.0)
        pstar = (rj * max(pi, -1e5) + ri * max(pj, -1e5)) / (ri + rj) + 0.5 * beta * rbar * FILM_C0 * du
        fp = 2.0 * mass * dw / (ri * rj)
        fv = 2.0 * FILM_MU * mass * dw / (r * ri * rj)
        fp_x[i] += fp * pstar * ex
        fp_y[i] += fp * pstar * ey
        fp_x[j] -= fp * pstar * ex
        fp_y[j] -= fp * pstar * ey
        if central:
            cc = 5.0 * fv * du
            fv_x[i] += cc * ex
            fv_y[i] += cc * ey
            fv_x[j] -= cc * ex
            fv_y[j] -= cc * ey
        else:
            fv_x[i] += fv * dvx
            fv_y[i] += fv * dvy
            fv_x[j] -= fv * dvx
            fv_y[j] -= fv * dvy
        gdx = -FILM_G * dy
        jump = ((pi - pj) + rbar * gdx) / (2.0 * rbar * FILM_C0)
        psi = 0.1 * h * FILM_C0 * 2.0 * ((rj - ri) - FILM_RHO0 * gdx / c02) / r
        if suction_ev and (pi + pj < 0.0):
            jump = 0.0
            psi = 0.0
        fac_i = (-dw) * (mass / rj)
        fac_j = (-dw) * (mass / ri)
        out[i, 13] += fac_i * ri * du
        out[j, 13] += fac_j * rj * du
        out[i, 14] += fac_i * (-2.0 * ri * jump)
        out[j, 14] += fac_j * (2.0 * rj * jump)
        out[i, 15] += fac_i * psi
        out[j, 15] -= fac_j * psi
    for i in range(n):
        rad_i = math.hypot(x[i, 0], x[i, 1])
        d = rad_i - FILM_R
        rx = x[i, 0] / rad_i
        ry = x[i, 1] / rad_i
        tx = -ry
        ty = rx
        ri = rho[i]
        p = c02 * (ri - FILM_RHO0)
        out[i, 0] = math.atan2(x[i, 1], x[i, 0])
        out[i, 1] = d
        out[i, 2] = p
        out[i, 3] = -FILM_G * ry
        out[i, 4] = fp_x[i] * rx + fp_y[i] * ry
        out[i, 7] = fv_x[i] * rx + fv_y[i] * ry
        out[i, 9] = -FILM_G * ty
        out[i, 10] = fp_x[i] * tx + fp_y[i] * ty
        f = d / (2.0 * h) * top
        if f < top:
            k = max(int(f), 0)
            fr = max(f - k, 0.0)
            if k >= top:
                k = top - 1
                fr = 1.0
            g_r = table[k, 1] * (1.0 - fr) + table[k + 1, 1] * fr
            l_w = table[k, 2] * (1.0 - fr) + table[k + 1, 2] * fr
            t_rr = table[k, 4] * (1.0 - fr) + table[k + 1, 4] * fr
            t_tt = table[k, 5] * (1.0 - fr) + table[k + 1, 5] * fr
            k_rr = table[k, 7] * (1.0 - fr) + table[k + 1, 7] * fr
            k_tt = table[k, 8] * (1.0 - fr) + table[k + 1, 8] * fr
            if l_w > 0.0:
                vwx = -FILM_OMEGA * x[i, 1]
                vwy = FILM_OMEGA * x[i, 0]
                vrx = v[i, 0] - vwx
                vry = v[i, 1] - vwy
                vr_n = vrx * rx + vry * ry
                vr_t = vrx * tx + vry * ty
                into = -vr_n * g_r
                out[i, 13] += 2.0 * ri * into
                du = 2.0 * into / g_r if g_r > 0.0 else 0.0
                beta = min(3.0 * max(du, 0.0) / FILM_C0, 1.0)
                push = -(2.0 * p + beta * ri * FILM_C0 * du) / ri
                out[i, 5] = -push * g_r
                out[i, 6] = -t_rr * (-FILM_G * ry)
                out[i, 11] = -t_tt * (-FILM_G * ty)
                if central:
                    k5 = 20.0 * FILM_MU / ri
                    out[i, 8] = -k5 * k_rr * vr_n
                    out[i, 12] = -k5 * k_tt * vr_t
                else:
                    k4 = 4.0 * FILM_MU / ri
                    out[i, 8] = -k4 * l_w * vr_n
                    out[i, 12] = -k4 * l_w * vr_t
    return out


@njit(cache=False)
def _run_film_cyl_ablation(
    x0: np.ndarray,
    v0: np.ndarray,
    dp: float,
    lz: float,
    dt: float,
    n_steps: int,
    table: np.ndarray,
    suction_ev: bool,
    central: bool,
    use_shift: bool,
    no_gt: bool,
    reset_on: bool,
    scale_l_n: float,
    scale_l_t: float,
    snap_steps: np.ndarray,
) -> tuple[float, float, float, float, float, np.ndarray, np.ndarray, np.ndarray]:
    n = x0.shape[0]
    top = table.shape[0] - 1
    x = x0.copy()
    v = v0.copy()
    rho = np.full(n, FILM_RHO0)
    h = 1.5 * dp
    al = 21.0 / (16.0 * math.pi * h ** 3)
    mass = FILM_RHO0 * dp ** 3
    acc = np.zeros((n, 3))
    dr = np.zeros(n)
    sh = np.zeros((n, 3))
    seen = x.copy()
    skin = 0.5 * dp
    pairs = _pairs_cyl(x, lz, 2.0 * h + skin)
    c02 = FILM_C0 * FILM_C0
    first_off = -1.0
    first_off_theta = 0.0
    w_at_06 = 0.0
    max_d_06 = 0.0
    n_snaps = snap_steps.shape[0]
    snap_x = np.zeros((n_snaps, n, 3), dtype=np.float64)
    snap_v = np.zeros((n_snaps, n, 3), dtype=np.float64)
    snap_rho = np.zeros((n_snaps, n), dtype=np.float64)

    for s_idx in range(n_snaps):
        if snap_steps[s_idx] == 0:
            snap_x[s_idx] = x
            snap_v[s_idx] = v
            snap_rho[s_idx] = rho

    for step in range(n_steps):
        far = 0.0
        for i in range(n):
            a = x[i, 0] - seen[i, 0]
            b = x[i, 1] - seen[i, 1]
            c = x[i, 2] - seen[i, 2]
            d2 = a * a + b * b + c * c
            if d2 > far:
                far = d2
        if far > (0.45 * skin) ** 2:
            pairs = _pairs_cyl(x, lz, 2.0 * h + skin)
            seen[:] = x
        if reset_on and step % 100 == 0:
            ks = np.full(n, al)
            for q in range(pairs.shape[0]):
                i, j = pairs[q, 0], pairs[q, 1]
                dx = x[j, 0] - x[i, 0]
                dy = x[j, 1] - x[i, 1]
                dz = x[j, 2] - x[i, 2]
                dz -= lz * np.rint(dz / lz)
                r = math.sqrt(dx * dx + dy * dy + dz * dz) / h
                if r < 2.0:
                    w = al * (1.0 - 0.5 * r) ** 4 * (2.0 * r + 1.0)
                    ks[i] += w
                    ks[j] += w
            for i in range(n):
                d = math.hypot(x[i, 0], x[i, 1]) - FILM_R
                f = d / (2.0 * h) * top
                wall_s = table[max(int(f), 0), 0] if f < top else 0.0
                rho[i] = 0.98 * rho[i] + 0.02 * FILM_RHO0 * max(1.0, ks[i] * dp ** 3 + wall_s)
        for pass_id in range(2):
            density_only = pass_id == 1
            if not density_only:
                acc[:] = 0.0
            dr[:] = 0.0
            for q in range(pairs.shape[0]):
                i, j = pairs[q, 0], pairs[q, 1]
                dx = x[j, 0] - x[i, 0]
                dy = x[j, 1] - x[i, 1]
                dz = x[j, 2] - x[i, 2]
                dz -= lz * np.rint(dz / lz)
                r = math.sqrt(dx * dx + dy * dy + dz * dz)
                if r >= 2.0 * h or r <= 1e-12 * h:
                    continue
                s = 1.0 - 0.5 * r / h
                dw = al / h * (-5.0 * r / h) * s * s * s
                ex, ey, ez = dx / r, dy / r, dz / r
                ri, rj = rho[i], rho[j]
                pi, pj = c02 * (ri - FILM_RHO0), c02 * (rj - FILM_RHO0)
                dvx, dvy, dvz = v[i, 0] - v[j, 0], v[i, 1] - v[j, 1], v[i, 2] - v[j, 2]
                du = dvx * ex + dvy * ey + dvz * ez
                rbar = 0.5 * (ri + rj)
                if not density_only:
                    beta = min(3.0 * max(du, 0.0) / FILM_C0, 1.0)
                    pstar = (rj * max(pi, -1e5) + ri * max(pj, -1e5)) / (ri + rj) + 0.5 * beta * rbar * FILM_C0 * du
                    fp = 2.0 * mass * dw / (ri * rj)
                    fv = 2.0 * FILM_MU * mass * dw / (r * ri * rj)
                    if central:
                        cc = 5.0 * fv * du
                        pax, pay, paz = (fp * pstar + cc) * ex, (fp * pstar + cc) * ey, (fp * pstar + cc) * ez
                    else:
                        pax, pay, paz = fp * pstar * ex + fv * dvx, fp * pstar * ey + fv * dvy, fp * pstar * ez + fv * dvz
                    acc[i, 0] += pax
                    acc[i, 1] += pay
                    acc[i, 2] += paz
                    acc[j, 0] -= pax
                    acc[j, 1] -= pay
                    acc[j, 2] -= paz
                if no_gt:
                    mx = 0.5 * (x[i, 0] + x[j, 0])
                    my = 0.5 * (x[i, 1] + x[j, 1])
                    mr = math.hypot(mx, my)
                    gr_mag = -FILM_G * (my / mr)
                    gdx = gr_mag * ((mx / mr) * dx + (my / mr) * dy)
                else:
                    gdx = -FILM_G * dy
                jump = ((pi - pj) + rbar * gdx) / (2.0 * rbar * FILM_C0)
                psi = 0.1 * h * FILM_C0 * 2.0 * ((rj - ri) - FILM_RHO0 * gdx / c02) / r
                if suction_ev and (pi + pj < 0.0):
                    jump = 0.0
                    psi = 0.0
                dr[i] += (-dw) * (mass / rj) * (2.0 * ri * (0.5 * du - jump) + psi)
                dr[j] += (-dw) * (mass / ri) * (2.0 * rj * (0.5 * du + jump) - psi)
            for i in range(n):
                rad_i = math.hypot(x[i, 0], x[i, 1])
                d = rad_i - FILM_R
                f = d / (2.0 * h) * top
                rx_hat = x[i, 0] / rad_i
                ry_hat = x[i, 1] / rad_i
                tx_hat = -ry_hat
                ty_hat = rx_hat
                if f < top:
                    k = max(int(f), 0)
                    fr = max(f - k, 0.0)
                    if k >= top:
                        k = top - 1
                        fr = 1.0
                    g_r = table[k, 1] * (1.0 - fr) + table[k + 1, 1] * fr
                    l_w = table[k, 2] * (1.0 - fr) + table[k + 1, 2] * fr
                    t_rr = table[k, 4] * (1.0 - fr) + table[k + 1, 4] * fr
                    t_tt = table[k, 5] * (1.0 - fr) + table[k + 1, 5] * fr
                    k_rr = table[k, 7] * (1.0 - fr) + table[k + 1, 7] * fr
                    k_tt = table[k, 8] * (1.0 - fr) + table[k + 1, 8] * fr
                    k_zz = table[k, 9] * (1.0 - fr) + table[k + 1, 9] * fr
                    if l_w > 0.0:
                        vwx = -FILM_OMEGA * x[i, 1]
                        vwy = FILM_OMEGA * x[i, 0]
                        vrx = v[i, 0] - vwx
                        vry = v[i, 1] - vwy
                        vrz = v[i, 2]
                        vr_n = vrx * rx_hat + vry * ry_hat
                        vr_t = vrx * tx_hat + vry * ty_hat
                        into = -vr_n * g_r
                        ri = rho[i]
                        p = c02 * (ri - FILM_RHO0)
                        dr[i] += 2.0 * ri * into
                        if not density_only:
                            bg_r = -FILM_G * ry_hat
                            bg_t = 0.0 if no_gt else (-FILM_G * ty_hat)
                            c_r = t_rr * bg_r
                            c_t = t_tt * bg_t
                            du = 2.0 * into / g_r if g_r > 0.0 else 0.0
                            beta = min(3.0 * max(du, 0.0) / FILM_C0, 1.0)
                            push = -(2.0 * p + beta * ri * FILM_C0 * du) / ri
                            ap_r = -push * g_r - c_r
                            ap_t = -c_t
                            if central:
                                k5 = 20.0 * FILM_MU / ri
                                av_r = -k5 * k_rr * vr_n
                                av_t = -k5 * k_tt * vr_t
                                av_z = -k5 * k_zz * vrz
                            else:
                                k4 = 4.0 * FILM_MU / ri
                                av_r = -k4 * l_w * scale_l_n * vr_n
                                av_t = -k4 * l_w * scale_l_t * vr_t
                                av_z = -k4 * l_w * vrz
                            acc[i, 0] += (ap_r + av_r) * rx_hat + (ap_t + av_t) * tx_hat
                            acc[i, 1] += (ap_r + av_r) * ry_hat + (ap_t + av_t) * ty_hat
                            acc[i, 2] += av_z
                if not density_only:
                    if no_gt:
                        gr_mag = -FILM_G * ry_hat
                        acc[i, 0] += gr_mag * rx_hat
                        acc[i, 1] += gr_mag * ry_hat
                    else:
                        acc[i, 1] -= FILM_G
            if not density_only:
                v += dt * acc
            else:
                rho += dt * dr
        x += dt * v
        if use_shift:
            _shift_cyl(x, v, rho, pairs, lz, dp, h, al, mass, dt, table, sh)
            x += sh
        for i in range(n):
            rad_i = math.hypot(x[i, 0], x[i, 1])
            if rad_i < FILM_R + 1e-5 * dp:
                s = (FILM_R + 1e-5 * dp) / rad_i
                x[i, 0] *= s
                x[i, 1] *= s
        t = (step + 1) * dt
        if abs(t - 0.6) < 0.5 * dt:
            w_at_06 = FILM_RHO0 * FILM_G * dp ** 3 * x[:, 0].sum() / lz
            for i in range(n):
                dd = math.hypot(x[i, 0], x[i, 1]) - FILM_R
                if dd > max_d_06:
                    max_d_06 = dd
        if first_off < 0.0:
            for i in range(n):
                rad_i = math.hypot(x[i, 0], x[i, 1])
                if rad_i - FILM_R > 0.00275 + 3.0 * dp:
                    first_off = t
                    first_off_theta = math.degrees(math.atan2(x[i, 1], x[i, 0]))
                    break
        for s_idx in range(n_snaps):
            if snap_steps[s_idx] == step + 1:
                snap_x[s_idx] = x
                snap_v[s_idx] = v
                snap_rho[s_idx] = rho
    w_end = FILM_RHO0 * FILM_G * dp ** 3 * x[:, 0].sum() / lz
    return first_off, first_off_theta, w_at_06, max_d_06 * 1000.0, w_end, snap_x, snap_v, snap_rho


@njit(cache=False)
def _pairs_1d(x: np.ndarray, lx: float, ly: float, reach: float) -> np.ndarray:
    n = x.shape[0]
    out = np.empty((n * (n - 1) // 2, 2), np.int32)
    m = 0
    for i in range(n):
        for j in range(i + 1, n):
            dz = x[j, 2] - x[i, 2]
            if abs(dz) >= reach:
                continue
            dx = x[j, 0] - x[i, 0]
            dx -= lx * np.rint(dx / lx)
            dy = x[j, 1] - x[i, 1]
            dy -= ly * np.rint(dy / ly)
            if dx * dx + dy * dy + dz * dz < reach * reach:
                out[m, 0] = i
                out[m, 1] = j
                m += 1
    return out[:m].copy()


@njit(cache=False)
def _run_1d_flat_2mm(
    x0: np.ndarray,
    out_mask: np.ndarray,
    dp: float,
    lx: float,
    ly: float,
    dt: float,
    n_steps: int,
    table: np.ndarray,
    jump_on: bool,
    diff_on: bool,
    reset_on: bool,
    shift_on: bool,
    suction_ev: bool,
) -> tuple[float, np.ndarray]:
    """1D flat-wall host model (matching film_release.py) extended to 1.25 s at 2 mm.
    Returns (first_off_s, trajectory[K, 7]: t, z_mean_mm, z_std_mm, z_max_mm, p_mean_pa, p_min_pa, frac_pos_pairs).
    """
    n = x0.shape[0]
    h = 1.5 * dp
    al = 21.0 / (16.0 * math.pi * h ** 3)
    mass = FILM_RHO0 * dp ** 3
    top = table.shape[0] - 1
    c02 = FILM_C0 * FILM_C0
    x = x0.copy()
    v = np.zeros_like(x)
    v[:, 0] = FILM_U
    rho = np.full(n, FILM_RHO0)
    acc = np.zeros((n, 3))
    dr = np.zeros(n)
    sh = np.zeros((n, 3))
    seen = x.copy()
    skin = 0.5 * dp
    pairs = _pairs_1d(x, lx, ly, 2.0 * h + skin)
    first_off = -1.0
    h_ref = 0.80 * (2.0 / 3.0) * math.sqrt(FILM_U * FILM_NU / FILM_G)
    wdp = al * (1.0 - 0.5 * dp / h) ** 4 * (2.0 * dp / h + 1.0)
    n_rec = 25
    rec = np.zeros((n_rec, 7), dtype=np.float64)
    rec_stride = max(1, n_steps // n_rec)
    rec_i = 0

    for step in range(n_steps):
        far = 0.0
        for i in range(n):
            a = x[i, 0] - seen[i, 0]
            b = x[i, 1] - seen[i, 1]
            c = x[i, 2] - seen[i, 2]
            d2 = a * a + b * b + c * c
            if d2 > far:
                far = d2
        if far > (0.45 * skin) ** 2:
            pairs = _pairs_1d(x, lx, ly, 2.0 * h + skin)
            seen[:] = x
        if reset_on and step % 100 == 0:
            ks = np.full(n, al)
            for q in range(pairs.shape[0]):
                i, j = pairs[q, 0], pairs[q, 1]
                dx = x[j, 0] - x[i, 0]
                dx -= lx * np.rint(dx / lx)
                dy = x[j, 1] - x[i, 1]
                dy -= ly * np.rint(dy / ly)
                dz = x[j, 2] - x[i, 2]
                r = math.sqrt(dx * dx + dy * dy + dz * dz) / h
                if r < 2.0:
                    w = al * (1.0 - 0.5 * r) ** 4 * (2.0 * r + 1.0)
                    ks[i] += w
                    ks[j] += w
            for i in range(n):
                f = x[i, 2] / (2.0 * h) * top
                ws = table[max(int(f), 0), 0] if f < top else 0.0
                rho[i] = 0.98 * rho[i] + 0.02 * FILM_RHO0 * max(1.0, ks[i] * dp ** 3 + ws)
        for pass_id in range(2):
            density_only = pass_id == 1
            if not density_only:
                acc[:] = 0.0
            dr[:] = 0.0
            for q in range(pairs.shape[0]):
                i, j = pairs[q, 0], pairs[q, 1]
                dx = x[j, 0] - x[i, 0]
                dx -= lx * np.rint(dx / lx)
                dy = x[j, 1] - x[i, 1]
                dy -= ly * np.rint(dy / ly)
                dz = x[j, 2] - x[i, 2]
                r = math.sqrt(dx * dx + dy * dy + dz * dz)
                if r >= 2.0 * h or r <= 1e-12 * h:
                    continue
                s = 1.0 - 0.5 * r / h
                dw = al / h * (-5.0 * r / h) * s * s * s
                ex, ey, ez = dx / r, dy / r, dz / r
                ri, rj = rho[i], rho[j]
                pi, pj = c02 * (ri - FILM_RHO0), c02 * (rj - FILM_RHO0)
                a, b, c = v[i, 0] - v[j, 0], v[i, 1] - v[j, 1], v[i, 2] - v[j, 2]
                du = a * ex + b * ey + c * ez
                rbar = 0.5 * (ri + rj)
                if not density_only:
                    beta = min(3.0 * max(du, 0.0) / FILM_C0, 1.0)
                    pstar = (rj * max(pi, -1e5) + ri * max(pj, -1e5)) / (ri + rj) + 0.5 * beta * rbar * FILM_C0 * du
                    k_f = 2.0 * mass * dw / (ri * rj)
                    f_v = FILM_MU / r
                    acc[i, 0] += k_f * (pstar * ex + f_v * a)
                    acc[i, 1] += k_f * (pstar * ey + f_v * b)
                    acc[i, 2] += k_f * (pstar * ez + f_v * c)
                    acc[j, 0] -= k_f * (pstar * ex + f_v * a)
                    acc[j, 1] -= k_f * (pstar * ey + f_v * b)
                    acc[j, 2] -= k_f * (pstar * ez + f_v * c)
                jump = (((pi - pj) + rbar * FILM_G * dz) / (2.0 * rbar * FILM_C0)) if jump_on else 0.0
                psi = (0.1 * h * FILM_C0 * 2.0 * ((rj - ri) - FILM_RHO0 * FILM_G * dz / c02) / r) if diff_on else 0.0
                if suction_ev and (pi + pj < 0.0):
                    jump = 0.0
                    psi = 0.0
                dr[i] += (-dw) * (mass / rj) * (2.0 * ri * (0.5 * du - jump) + psi)
                dr[j] += (-dw) * (mass / ri) * (2.0 * rj * (0.5 * du + jump) - psi)
            for i in range(n):
                f = x[i, 2] / (2.0 * h) * top
                if f < top:
                    k = max(int(f), 0)
                    fr = max(f - k, 0.0)
                    if k >= top:
                        k = top - 1
                        fr = 1.0
                    g_w = table[k, 1] * (1.0 - fr) + table[k + 1, 1] * fr
                    l_w = table[k, 2] * (1.0 - fr) + table[k + 1, 2] * fr
                    t_w = table[k, 4] * (1.0 - fr) + table[k + 1, 4] * fr
                    ri = rho[i]
                    if g_w > 0.0:
                        p = c02 * (ri - FILM_RHO0)
                        into = -v[i, 2] * g_w
                        dr[i] += 2.0 * ri * into
                        if not density_only:
                            du = 2.0 * into / g_w
                            beta = min(3.0 * max(du, 0.0) / FILM_C0, 1.0)
                            acc[i, 2] += (2.0 * p + beta * ri * FILM_C0 * du) / ri * g_w - t_w * FILM_G
                            fv_w = 4.0 * FILM_MU / ri * l_w
                            acc[i, 0] -= fv_w * (v[i, 0] - FILM_U)
                            acc[i, 1] -= fv_w * v[i, 1]
                            acc[i, 2] -= fv_w * v[i, 2]
            if not density_only:
                acc[:, 2] += FILM_G
                v += dt * acc
            else:
                rho += dt * dr
        x += dt * v
        if shift_on:
            gam = np.empty(n)
            gg = np.zeros((n, 3))
            gc = np.zeros((n, 3))
            for i in range(n):
                gam[i] = mass / rho[i] * al
                f = x[i, 2] / (2.0 * h) * top
                if f < top:
                    k = max(int(f), 0)
                    gam[i] += table[k, 0]
                    gg[i, 2] -= table[k, 1]
                    gc[i, 2] -= table[k, 1]
            for q in range(pairs.shape[0]):
                i, j = pairs[q, 0], pairs[q, 1]
                dx = x[j, 0] - x[i, 0]
                dx -= lx * np.rint(dx / lx)
                dy = x[j, 1] - x[i, 1]
                dy -= ly * np.rint(dy / ly)
                dz = x[j, 2] - x[i, 2]
                r = math.sqrt(dx * dx + dy * dy + dz * dz)
                if r >= 2.0 * h or r <= 1e-12 * h:
                    continue
                s = 1.0 - 0.5 * r / h
                w_val = al * s ** 4 * (2.0 * r / h + 1.0)
                k_val = al / h * (5.0 * r / h) * s ** 3 / r
                t_val = 1.0 + 0.2 * (w_val / wdp) ** 4
                vi_vol = mass / rho[j]
                vj_vol = mass / rho[i]
                gam[i] += vi_vol * w_val
                gam[j] += vj_vol * w_val
                ei = k_val * vi_vol
                ej = -k_val * vj_vol
                gg[i, 0] += ei * dx
                gg[i, 1] += ei * dy
                gg[i, 2] += ei * dz
                gc[i, 0] += ei * t_val * dx
                gc[i, 1] += ei * t_val * dy
                gc[i, 2] += ei * t_val * dz
                gg[j, 0] += ej * dx
                gg[j, 1] += ej * dy
                gg[j, 2] += ej * dz
                gc[j, 0] += ej * t_val * dx
                gc[j, 1] += ej * t_val * dy
                gc[j, 2] += ej * t_val * dz
            for i in range(n):
                sh[i, 0] = 0.0
                sh[i, 1] = 0.0
                sh[i, 2] = 0.0
                if gam[i] < 0.4:
                    continue
                spd = math.sqrt(v[i, 0] ** 2 + v[i, 1] ** 2 + v[i, 2] ** 2)
                d_c = 2.0 * h * spd * dt
                ex, ey, ez = -d_c * gc[i, 0], -d_c * gc[i, 1], -d_c * gc[i, 2]
                if gam[i] < 0.9:
                    gn = math.sqrt(gg[i, 0] ** 2 + gg[i, 1] ** 2 + gg[i, 2] ** 2)
                    if gn == 0.0:
                        continue
                    nx, ny, nz = -gg[i, 0] / gn, -gg[i, 1] / gn, -gg[i, 2] / gn
                    dot = ex * nx + ey * ny + ez * nz
                    ex -= dot * nx
                    ey -= dot * ny
                    ez -= dot * nz
                en = math.sqrt(ex * ex + ey * ey + ez * ez)
                if en > 0.05 * dp:
                    sc = 0.05 * dp / en
                    ex *= sc
                    ey *= sc
                    ez *= sc
                if x[i, 2] < 2.0 * h:
                    ez = 0.0
                sh[i, 0], sh[i, 1], sh[i, 2] = ex, ey, ez
            x += sh
        for i in range(n):
            if x[i, 2] < 0.0:
                x[i, 2] = 1e-5 * dp
        t = (step + 1) * dt
        zmax = 0.0
        for i in range(n):
            if x[i, 2] > zmax:
                zmax = x[i, 2]
        if first_off < 0.0 and zmax > h_ref + 3.0 * dp:
            first_off = t
        if (step + 1) % rec_stride == 0 and rec_i < n_rec:
            cnt = 0
            zs = 0.0
            zs2 = 0.0
            ps = 0.0
            pmin = 1e9
            for i in range(n):
                if out_mask[i]:
                    cnt += 1
                    zz = x[i, 2] * 1000.0
                    zs += zz
                    zs2 += zz * zz
                    pp = c02 * (rho[i] - FILM_RHO0)
                    ps += pp
                    if pp < pmin:
                        pmin = pp
            zm = zs / cnt
            zsd = math.sqrt(max(0.0, zs2 / cnt - zm * zm))
            n_out_p = 0
            n_pos_p = 0
            for q in range(pairs.shape[0]):
                i, j = pairs[q, 0], pairs[q, 1]
                if out_mask[i] or out_mask[j]:
                    n_out_p += 1
                    if c02 * (rho[i] - FILM_RHO0) + c02 * (rho[j] - FILM_RHO0) >= 0.0:
                        n_pos_p += 1
            rec[rec_i, 0] = t
            rec[rec_i, 1] = zm
            rec[rec_i, 2] = zsd
            rec[rec_i, 3] = zmax * 1000.0
            rec[rec_i, 4] = ps / cnt
            rec[rec_i, 5] = pmin
            rec[rec_i, 6] = n_pos_p / max(1, n_out_p)
            rec_i += 1
        if zmax > 0.03:
            break
    return first_off, rec[:rec_i].copy()


def make_1d_start_2mm(flow: float = 0.80, dp: float = 0.002, nx: int = 20, ny: int = 10) -> tuple[np.ndarray, np.ndarray]:
    t = flow * (2.0 / 3.0) * math.sqrt(FILM_U * FILM_NU / FILM_G)
    at = []
    for ky in range(ny):
        for k in range(math.ceil(t / dp)):
            share = min(1.0, t / dp - k)
            total = ((3 * ky) % ny + 0.5) / ny
            for i in range(nx):
                if share < 1.0:
                    total += share
                    if total < 1.0:
                        continue
                    total -= 1.0
                at.append(((i + 0.5 * ((k + ky) % 2)) * dp, (ky + 0.5) * dp, (k + 0.5) * dp, k))
    arr = np.array(at, dtype=np.float64)
    rows = arr[:, 3].astype(np.int64)
    return arr[:, :3].copy(), (rows == rows.max())


def stokes_rt_analysis() -> dict[str, Any]:
    """Exact Stokes-flow Rayleigh-Taylor dispersion relation for a hanging viscous film."""
    h_bot = film_thickness(-0.5 * math.pi, 0.80)
    kh = np.linspace(0.01, 10.0, 20000)
    k = kh / h_bot
    s0 = (FILM_G / (2.0 * FILM_NU * k)) * (np.sinh(kh) * np.cosh(kh) - kh) / (np.cosh(kh) ** 2 + kh ** 2)
    i0 = int(np.argmax(s0))
    s_max_0 = float(s0[i0])
    lam_0 = float(2.0 * math.pi / k[i0])

    s_cap = s0 * np.maximum(0.0, 1.0 - (FILM_SIGMA_OIL / (FILM_RHO0 * FILM_G)) * (k ** 2))
    ic = int(np.argmax(s_cap))
    s_max_c = float(s_cap[ic])
    lam_c = float(2.0 * math.pi / k[ic])
    l_cap = math.sqrt(FILM_SIGMA_OIL / (FILM_RHO0 * FILM_G))
    return {
        "h_bottom_mm": round(h_bot * 1000.0, 4),
        "sigma_zero": {
            "s_max_inv_s": round(s_max_0, 4),
            "tau_rt_s": round(1.0 / s_max_0, 4),
            "kh_max": round(float(kh[i0]), 4),
            "lambda_max_mm": round(lam_0 * 1000.0, 3),
            "amp_0p60s": round(math.exp(s_max_0 * 0.60), 3),
            "amp_0p70s": round(math.exp(s_max_0 * 0.70), 3),
            "amp_1p25s": round(math.exp(s_max_0 * 1.25), 3),
        },
        "sigma_fva3_oil": {
            "sigma_n_m": FILM_SIGMA_OIL,
            "capillary_length_mm": round(l_cap * 1000.0, 3),
            "cutoff_wavelength_mm": round(2.0 * math.pi * l_cap * 1000.0, 3),
            "s_max_inv_s": round(s_max_c, 4),
            "tau_rt_s": round(1.0 / s_max_c, 4),
            "lambda_max_mm": round(lam_c * 1000.0, 3),
            "amp_1p25s": round(math.exp(s_max_c * 1.25), 3),
        },
        "wendland_c2_softening_peak_dp": 0.75,
        "outer_row_initial_sep_dp": 1.00,
    }


def design_fast_wheel_spec() -> dict[str, Any]:
    """Decision 0033 §7 small fast-wheel case spec matching FZG C-PT OP-11 & OP-03."""
    r_cyl = 0.050
    l_cyl = 0.014
    wx, hy, dz = 0.160, 0.140, 0.030
    cx, cy, cz = 0.080, 0.070, 0.015
    e_imm = 0.015
    h_oil = (cy - r_cyl) + e_imm
    th = math.acos((r_cyl - e_imm) / r_cyl)
    a_seg = r_cyl * r_cyl * (th - math.sin(th) * math.cos(th))
    v_fluid = wx * h_oil * dz - a_seg * l_cyl
    rho = 864.0
    nu = 95e-6
    mu = rho * nu
    g = 9.81

    points = {}
    for pt_key, omega, t_sim, ramp_s, avg_from, fzg_ref in [
        ("fast_wheel_op11", 350.0, 0.050, 0.010, 0.030, "OP-11 (490-780 g)"),
        ("fast_wheel_op03", 46.5, 0.250, 0.025, 0.150, "OP-03 (9-13 g)"),
    ]:
        v_tip = omega * r_cyl
        a_c_g = v_tip ** 2 / (r_cyl * g)
        c0 = 10.0 * v_tip
        revs = omega * (t_sim - 0.5 * ramp_s) / (2.0 * math.pi)
        spacings = {}
        for dp_mm in (2.0, 1.0):
            dp = dp_mm / 1000.0
            h = 1.5 * dp
            n_p = int(round(v_fluid / dp ** 3))
            dt = min(0.25 * h / c0, 0.125 * h * h / nu, 0.25 * math.sqrt(h / g))
            steps = int(math.ceil(t_sim / dt))
            step_m = 0.5 * dp
            nx = int(math.ceil((wx + 4.0 * h) / step_m)) + 2
            ny = int(math.ceil((hy + 4.0 * h) / step_m)) + 2
            nz = int(math.ceil((dz + 4.0 * h) / step_m)) + 2
            nodes = nx * ny * nz
            map_gb = nodes * 14 * 4 / (1024 ** 3)
            # RTX A2000 listless_float4 throughput range: 5.0 M/s (conservative) to 8.0 M/s (observed mixed_2mm)
            t_min_fast = (n_p * steps) / 8.0e6 / 60.0
            t_min_cons = (n_p * steps) / 5.0e6 / 60.0
            spacings[f"{int(dp_mm)}mm"] = {
                "dp_m": dp,
                "h_m": round(h, 6),
                "fluid_particles": n_p,
                "dt_us": round(dt * 1e6, 3),
                "steps": steps,
                "wall_map_nodes": nodes,
                "wall_map_gb": round(map_gb, 4),
                "a2000_listless_float4_min_range": [round(t_min_fast, 2), round(t_min_cons, 2)],
            }
        points[pt_key] = {
            "fzg_match": fzg_ref,
            "omega_rad_s": omega,
            "v_tip_m_s": round(v_tip, 3),
            "centrifugal_g": round(a_c_g, 2),
            "c0_m_s": round(c0, 2),
            "end_time_s": t_sim,
            "ramp_s": ramp_s,
            "average_from_s": avg_from,
            "revolutions": round(revs, 2),
            "spacings": spacings,
        }
    return {
        "geometry": {
            "housing_m": [wx, hy, dz],
            "cylinder_centre_m": [cx, cy, cz],
            "cylinder_radius_m": r_cyl,
            "cylinder_length_m": l_cyl,
            "immersion_m": e_imm,
            "sump_height_m": round(h_oil, 4),
            "fluid_volume_l": round(v_fluid * 1000.0, 5),
        },
        "fluid_fva3_40c": {"density_kg_m3": rho, "kinematic_viscosity_m2_s": nu, "viscosity_pa_s": round(mu, 6)},
        "operating_points": points,
        "precommitted_gates": {
            "torque_delta_pct_limit": 5.0,
            "oil_carried_delta_pct_limit": 10.0,
            "oil_carried_definition": "mean fluid mass fraction above shaft axis (y > cy = 0.070 m) over [average_from_s, end_time_s]",
            "ablation_pair": "locked SCHEME.json (with wall_map_corner_convex_only) vs +suction_evening vs +wall_pressure_non_negative",
        },
    }


def make_ring_2mm_stokes_state() -> tuple[np.ndarray, np.ndarray]:
    """Deterministic 3D ring_2mm lattice with exact t=14 ms Stokes boundary-layer velocity."""
    lz = 0.010
    nu = RING_MU / RING_RHO0
    delta = math.sqrt(4.0 * nu * RING_T_EVAL)
    pos, vel = [], []
    nz = round(lz / RING_DP)
    nr = int((RING_R2 - RING_R1) / RING_DP)
    for kz in range(nz):
        z = (kz + 0.5) * RING_DP
        for k in range(nr):
            r = RING_R1 + (k + 0.5) * RING_DP
            n = max(1, round(2.0 * math.pi * r / RING_DP))
            u = RING_U1 * math.erfc((r - RING_R1) / delta)
            for i in range(n):
                a = 2.0 * math.pi * (i + 0.5 * ((k + kz) % 2)) / n
                pos.append([r * math.cos(a), r * math.sin(a), z])
                vel.append([-u * math.sin(a), u * math.cos(a), 0.0])
    return np.array(pos, dtype=np.float64), np.array(vel, dtype=np.float64)


def compute_pair_distributions(
    pos: np.ndarray,
    vel: np.ndarray,
    dp: float,
    c0: float,
    mu: float,
    rho0: float,
    axis_xy: tuple[float, float] | None = None,
    r_cut: float | None = None,
) -> tuple[dict[str, Any], np.ndarray]:
    """Compute exact pair-wise (du, |v_rel|, |v_i|, Ma_rel) stats & candidate dissipation ratios."""
    h = 1.5 * dp
    reach = 2.0 * h
    al = 21.0 / (16.0 * math.pi * h ** 3)
    tree = cKDTree(pos)
    pairs = tree.query_pairs(r=reach, output_type="ndarray")
    i, j = pairs[:, 0], pairs[:, 1]
    d = pos[j] - pos[i]
    r = np.linalg.norm(d, axis=1)
    m = r > 1e-12
    i, j, d, r = i[m], j[m], d[m], r[m]
    e = d / r[:, None]
    dv = vel[i] - vel[j]
    du = np.sum(dv * e, axis=1)
    vrel = np.linalg.norm(dv, axis=1)
    vi_all = np.linalg.norm(vel, axis=1)
    vmax_pair = np.maximum(np.linalg.norm(vel[i], axis=1), np.linalg.norm(vel[j], axis=1))
    ma_rel = vrel / c0
    ma_abs = vmax_pair / c0
    q = r / h
    adw = al / h * 5.0 * q * (1.0 - 0.5 * q) ** 3

    if axis_xy is not None and r_cut is not None:
        cx, cy = axis_xy
        rm = np.hypot(0.5 * (pos[i, 0] + pos[j, 0]) - cx, 0.5 * (pos[i, 1] + pos[j, 1]) - cy)
        mask = rm < r_cut
    else:
        mask = np.ones(len(i), dtype=bool)

    p_visc = float(((2.0 * mu / (r * rho0)) * adw * (vrel ** 2))[mask].sum())
    beta_lim = np.minimum(3.0 * np.maximum(du, 0.0) / c0, 1.0)
    p_lim = float(((beta_lim * c0) * adw * (du ** 2))[mask].sum())

    cands_def = [
        ("locked_limiter", beta_lim),
        ("a89_const_0p05_all", np.maximum(beta_lim, 0.05)),
        ("b1_const_0p05_approaching", np.where(du > 0.0, np.maximum(beta_lim, 0.05), beta_lim)),
        ("b2_rel_rat4_b1p0_ma2e4", np.maximum(beta_lim, 1.0 / (1.0 + (ma_rel / 2e-4) ** 4))),
        ("b2_rel_rat4_b0p5_ma2e4", np.maximum(beta_lim, 0.5 / (1.0 + (ma_rel / 2e-4) ** 4))),
        ("b2_rel_rat4_b1p0_ma3e4", np.maximum(beta_lim, 1.0 / (1.0 + (ma_rel / 3e-4) ** 4))),
        ("b2_rel_rat4_b0p5_ma3e4", np.maximum(beta_lim, 0.5 / (1.0 + (ma_rel / 3e-4) ** 4))),
        ("b3_abs_rat4_b1p0_ma5e4", np.maximum(beta_lim, 1.0 / (1.0 + (ma_abs / 5e-4) ** 4))),
        ("b4_rel_rat4_approaching_b1p0_ma3e4", np.where(du > 0.0, np.maximum(beta_lim, 1.0 / (1.0 + (ma_rel / 3e-4) ** 4)), beta_lim)),
    ]
    cand_out = {}
    for cname, beta in cands_def:
        b_add = np.maximum(beta - beta_lim, 0.0)
        p_add = float(((b_add * c0) * adw * (du ** 2))[mask].sum())
        cand_out[cname] = {
            "mean_beta": round(float(beta[mask].mean()), 6),
            "added_p_diss_over_p_visc": round(p_add / max(p_visc, 1e-30), 6),
        }

    ma_m = ma_rel[mask]
    vr_m = vrel[mask]
    du_m = du[mask]
    stats = {
        "n_particles": int(len(pos)),
        "n_pairs_eval": int(mask.sum()),
        "c0_m_s": float(c0),
        "nu_m2_s": round(mu / rho0, 8),
        "v_i_m_s": {
            "p50": round(float(np.percentile(vi_all, 50)), 6),
            "p90": round(float(np.percentile(vi_all, 90)), 6),
            "p99": round(float(np.percentile(vi_all, 99)), 6),
            "max": round(float(vi_all.max()), 6),
        },
        "v_rel_m_s": {
            "p50": round(float(np.percentile(vr_m, 50)), 6),
            "p90": round(float(np.percentile(vr_m, 90)), 6),
            "p99": round(float(np.percentile(vr_m, 99)), 6),
            "max": round(float(vr_m.max()), 6),
        },
        "ma_rel": {
            "p50": float(f"{np.percentile(ma_m, 50):.4e}"),
            "p90": float(f"{np.percentile(ma_m, 90):.4e}"),
            "p99": float(f"{np.percentile(ma_m, 99):.4e}"),
            "max": float(f"{ma_m.max():.4e}"),
            "frac_below_2e4": round(float(np.mean(ma_m < 2e-4)), 5),
            "frac_below_5e4": round(float(np.mean(ma_m < 5e-4)), 5),
            "frac_below_1e3": round(float(np.mean(ma_m < 1e-3)), 5),
        },
        "frac_du_positive": round(float(np.mean(du_m > 0.0)), 5),
        "p_lim_over_p_visc": round(p_lim / max(p_visc, 1e-30), 5),
        "candidates": cand_out,
    }
    return stats, ma_m


def summarize_sector_budget(budget: np.ndarray) -> list[dict[str, float]]:
    """Aggregate 16-col per-particle budget into 12 30-degree sectors (-180..+180 deg)."""
    theta_deg = np.degrees(budget[:, 0])
    edges = np.linspace(-180.0, 180.0, 13)
    rows = []
    for k in range(12):
        lo, hi = edges[k], edges[k + 1]
        m = (theta_deg >= lo) & (theta_deg < hi)
        cnt = int(m.sum())
        if cnt == 0:
            rows.append({"sector_center_deg": round(0.5 * (lo + hi), 1), "count": 0})
            continue
        b = budget[m]
        rows.append({
            "sector_center_deg": round(0.5 * (lo + hi), 1),
            "count": cnt,
            "mean_d_mm": round(float(b[:, 1].mean() * 1000.0), 3),
            "max_d_mm": round(float(b[:, 1].max() * 1000.0), 3),
            "mean_p_pa": round(float(b[:, 2].mean()), 2),
            "g_r": round(float(b[:, 3].mean()), 3),
            "fp_r": round(float(b[:, 4].mean()), 3),
            "wp_r": round(float(b[:, 5].mean()), 3),
            "wt_r": round(float(b[:, 6].mean()), 3),
            "wv_r": round(float(b[:, 8].mean()), 3),
            "g_t": round(float(b[:, 9].mean()), 3),
            "wt_t": round(float(b[:, 11].mean()), 3),
            "wv_t": round(float(b[:, 12].mean()), 3),
            "dr_motion": round(float(b[:, 13].mean()), 3),
            "dr_jump": round(float(b[:, 14].mean()), 3),
            "dr_diff": round(float(b[:, 15].mean()), 3),
        })
    return rows


def render_slices_figure(
    out_png: pathlib.Path,
    data_root: pathlib.Path,
    pre_release_budget: list[dict[str, float]],
    ma_samples: dict[str, np.ndarray],
) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 10.5), dpi=150)

    # Panel A (top-left): 2D spatial particle slices of 4 mm film_thin (last_layer)
    ax = axes[0, 0]
    thin_runs = [
        ("morris locked (t=1.11s)", "suction_evening/thin_080_without/record.json", "#d62728", "o", 18),
        ("suction_evening (t=1.16s)", "suction_evening/thin_080_with/record.json", "#1f77b4", "^", 16),
        ("monaghan_central (t=1.25s)", "central_set/run1/film_thin_with/record.json", "#2ca02c", "s", 14),
    ]
    cyl = Circle((0.0, 0.0), FILM_R * 1000.0, facecolor="#e8ecef", edgecolor="#333333", lw=1.2, zorder=1)
    ax.add_patch(cyl)
    for lbl, rel, col, mk, sz in thin_runs:
        d = json.loads((data_root / rel).read_text())["couette"]
        pts = np.array(d["film"]["last_layer"], dtype=np.float64)
        ax.scatter(pts[:, 0] * 1000.0, pts[:, 1] * 1000.0, s=sz, c=col, marker=mk, alpha=0.80, label=lbl, zorder=3)
    ax.set_xlim(-105, 105)
    ax.set_ylim(-140, 100)
    ax.set_aspect("equal")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_title("A1: 4 mm film_thin 2D slice — rising-side pile-up & detachment (-60..-85 deg)")
    ax.legend(loc="upper right", fontsize=8, framealpha=0.9)
    ax.grid(True, alpha=0.25)

    # Panel B (top-right): 2D spatial particle slices of 1 mm film_roll (locked vs suction_evening) + force budget inset
    ax = axes[0, 1]
    cyl2 = Circle((0.0, 0.0), FILM_R * 1000.0, facecolor="#e8ecef", edgecolor="#333333", lw=1.2, zorder=1)
    ax.add_patch(cyl2)
    for lbl, rel, col in [
        ("1mm locked (t=0.57s)", "suction_evening/roll_1mm_080_without/record.json", "#d62728"),
        ("1mm suction_evening (t=0.91s)", "suction_evening/roll_1mm_080_with/record.json", "#1f77b4"),
    ]:
        d = json.loads((data_root / rel).read_text())["couette"]
        pts = np.array(d["film"]["last_layer"], dtype=np.float64)
        ax.scatter(pts[:, 0] * 1000.0, pts[:, 1] * 1000.0, s=4, c=col, alpha=0.65, label=lbl, zorder=3)
    ax.set_xlim(-105, 105)
    ax.set_ylim(-140, 100)
    ax.set_aspect("equal")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_title("A2: 1 mm film_roll 2D slice — locked vs suction_evening RT/tensile drops")
    ax.legend(loc="upper right", fontsize=8, framealpha=0.9)
    ax.grid(True, alpha=0.25)

    # Inset: 4 mm pre-release radial height d(theta) around cylinder
    ins = ax.inset_axes([0.07, 0.07, 0.36, 0.30])
    th_c = [r["sector_center_deg"] for r in pre_release_budget if r["count"] > 0]
    md_c = [r["mean_d_mm"] for r in pre_release_budget if r["count"] > 0]
    ins.plot(th_c, md_c, "-o", ms=3, color="#d62728")
    ins.axhline(2.0, color="#666666", ls="--", lw=0.8)
    ins.set_title("4mm d(theta) @ 0.78s", fontsize=7)
    ins.set_xlabel("deg", fontsize=6)
    ins.set_ylabel("d (mm)", fontsize=6)
    ins.tick_params(labelsize=6)
    ins.grid(True, alpha=0.3)

    # Panel C (bottom-left): 2D spatial particle slices of tank_h40 (3 states side-by-side in x)
    ax = axes[1, 0]
    tank_cases = [
        ("confirm\n2.85 mm/s", "tank_h40_cure/run1/confirm_no_corner_no_lim/state_0009.bin", 0.0),
        ("A89 beta=0.05\n10.56 mm/s", "tank_h40_cure/run1/tank_order_2/state_0009.bin", 60.0),
        ("no corner push\n22.70 mm/s", "option_switches/still_without_corner_push_3/state_0009.bin", 120.0),
    ]
    sc = None
    for lbl, rel, x_off in tank_cases:
        _, arr = read_bin_state(data_root / rel)
        # mid-z slice (z in [0.022, 0.028]) -> x-y plane (width 50 mm, water height 40 mm)
        sl = (arr[:, 2] >= 0.022) & (arr[:, 2] <= 0.028)
        pts = arr[sl]
        spd_mm = np.linalg.norm(pts[:, 3:6], axis=1) * 1000.0
        sc = ax.scatter(pts[:, 0] * 1000.0 + x_off, pts[:, 1] * 1000.0, c=spd_mm, cmap="viridis", vmin=0.0, vmax=12.0, s=10)
        ax.plot([x_off, x_off + 50, x_off + 50, x_off, x_off], [0, 0, 50, 50, 0], "k-", lw=0.9)
        ax.text(x_off + 25.0, 53.0, lbl, ha="center", va="bottom", fontsize=8)
    if sc is not None:
        cb = fig.colorbar(sc, ax=ax, fraction=0.035, pad=0.02)
        cb.set_label("|v| (mm/s)", fontsize=8)
    ax.set_xlim(-5, 175)
    ax.set_ylim(-2, 68)
    ax.set_aspect("equal")
    ax.set_xlabel("x + offset (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_title(
        "B: tank_h40 mid-z (z=25mm) 2D slices\nt = 1.50 s (Cause-2 bulk motion)",
        fontsize=10.5,
    )
    ax.grid(True, alpha=0.2)

    # Panel D (bottom-right): Pair-wise |v_rel|/c0 separation & low-Mach quartic gate
    ax = axes[1, 1]
    bins = np.logspace(-6, -0.5, 65)
    for lbl, key, col in [
        ("tank_h40 confirm (t=1.50s)", "tank_confirm", "#2ca02c"),
        ("tank_h40 beta=0.05 (t=1.10s)", "tank_beta005", "#ff7f0e"),
        ("splash_4mm near-disk (t=0.15s)", "splash_near", "#d62728"),
        ("ring_2mm Stokes BL (t=14ms)", "ring_2mm", "#1f77b4"),
    ]:
        vals = np.clip(ma_samples[key], 1e-6, 0.3)
        hist, edges = np.histogram(vals, bins=bins, density=False)
        cdf = np.cumsum(hist) / max(1, hist.sum())
        ax.plot(edges[1:], cdf, label=lbl, color=col, lw=1.8)
    ma_grid = np.logspace(-6, -0.5, 300)
    gate = 1.0 / (1.0 + (ma_grid / 2e-4) ** 4)
    ax.plot(ma_grid, gate, "k--", lw=1.8, label="B2 gate: 1/(1+(Ma/2e-4)^4)")
    ax.axhline(0.05, color="#7f7f7f", ls=":", lw=1.4, label="A89 const beta_min=0.05")
    ax.set_xscale("log")
    ax.set_xlim(1e-6, 0.2)
    ax.set_ylim(-0.02, 1.05)
    ax.set_xlabel("Pair relative Mach number |v_rel| / c0")
    ax.set_ylabel("Pair CDF  /  damping beta_low")
    ax.set_title("B: Pair-wise |v_rel|/c0 separation vs low-Mach quartic gate")
    ax.legend(loc="lower left", fontsize=7.5, framealpha=0.92)
    ax.grid(True, which="both", alpha=0.25)

    fig.tight_layout()
    fig.savefig(out_png, dpi=150)
    plt.close(fig)


def run_analysis(data_root: pathlib.Path, render_slices: bool) -> dict[str, Any]:
    # 1. Input SHA-256 inventory across all archived directories
    input_files = {
        "film_cases_first_run_thin": data_root / "film_cases_first_run/film/film_thin/record.json",
        "film_cases_first_run_roll": data_root / "film_cases_first_run/film/film_roll/record.json",
        "film_causes_result": data_root / "film_causes/result.json",
        "film_causes_grow_080_100ms": data_root / "film_causes/grow_080_100ms/record.json",
        "film_causes_grow_080_300ms": data_root / "film_causes/grow_080_300ms/record.json",
        "film_sound_speed_result": data_root / "film_sound_speed/result.json",
        "suction_evening_result": data_root / "suction_evening/result.json",
        "suction_evening_thin_080_without": data_root / "suction_evening/thin_080_without/record.json",
        "suction_evening_thin_080_with": data_root / "suction_evening/thin_080_with/record.json",
        "suction_evening_roll_2mm_080_with": data_root / "suction_evening/roll_2mm_080_with/record.json",
        "suction_evening_roll_1mm_080_with": data_root / "suction_evening/roll_1mm_080_with/record.json",
        "suction_evening_splash_4mm_without_s029": data_root / "suction_evening/splash_4mm_without/watch/state_029.bin",
        "central_set_film_thin_with": data_root / "central_set/run1/film_thin_with/record.json",
        "central_torque_cause_thin_cfl005": data_root / "central_torque_cause/run1/film_thin_morris_cfl005/record.json",
        "tank_h40_cure_confirm_s0009": data_root / "tank_h40_cure/run1/confirm_no_corner_no_lim/state_0009.bin",
        "tank_h40_cure_order0_s0005": data_root / "tank_h40_cure/run1/tank_order_0/state_0005.bin",
        "tank_h40_cure_order0_s0009": data_root / "tank_h40_cure/run1/tank_order_0/state_0009.bin",
        "tank_h40_cure_order2_s0009": data_root / "tank_h40_cure/run1/tank_order_2/state_0009.bin",
        "tank_h40_cure_ring_2mm": data_root / "tank_h40_cure/run1/ring_2mm/record.json",
        "tank_h40_cure_splash_4mm": data_root / "tank_h40_cure/run1/splash_4mm/record.json",
        "option_switches_no_cp3_s0005": data_root / "option_switches/still_without_corner_push_3/state_0005.bin",
        "option_switches_no_cp3_s0009": data_root / "option_switches/still_without_corner_push_3/state_0009.bin",
    }
    input_sha256 = {k: sha256_file(p) for k, p in sorted(input_files.items())}

    # 2. Part A1: Archived 4 mm records + 3D cylindrical CPU exact-formula ablations & force budget
    archived_film = {}
    for key in (
        "suction_evening_thin_080_without",
        "suction_evening_thin_080_with",
        "central_set_film_thin_with",
        "suction_evening_roll_2mm_080_with",
        "suction_evening_roll_1mm_080_with",
    ):
        d = json.loads(input_files[key].read_text())["couette"]
        hist = np.array(d["history"], dtype=np.float64)
        idx_06 = int(np.argmin(np.abs(hist[:, 0] - 0.60)))
        archived_film[key] = {
            "t_end_s": round(float(d["simulated_time_s"]), 4),
            "first_off_s": round(float(d["film"]["thrown_off"]["first_time_s"]), 4)
            if d["film"]["thrown_off"]["first_time_s"] is not None
            else None,
            "thrown_off_ever": int(d["film"]["thrown_off"]["particles_ever"]),
            "w_analytic_n": round(float(d["film"]["analytic"]["weight_moment_on_the_round_wall_n"]), 5),
            "w_at_0p6s_n": round(float(hist[idx_06, 3]), 5),
            "w_end_n": round(float(hist[-1, 3]), 5),
            "t_at_0p6s_n": round(float(hist[idx_06, 2]), 5),
        }

    dp4 = 0.004
    lz4 = 0.04
    dt4 = 1.485e-4
    x0_4, v0_4 = make_film_start(dp4, lz4, 0.80)
    tab4 = cyl_wall_table(1.5 * dp4, FILM_R)
    snap_steps = np.array([0, int(round(0.40 / dt4)), int(round(0.78 / dt4))], dtype=np.int64)
    ablations_4mm: dict[str, Any] = {}
    budgets_4mm: dict[str, Any] = {}
    ablation_specs = [
        ("morris_locked", False, False, True, False, True, 1.0, 1.0),
        ("suction_evening", True, False, True, False, True, 1.0, 1.0),
        ("morris_no_reset", False, False, True, False, False, 1.0, 1.0),
        ("morris_no_gt", False, False, True, True, True, 1.0, 1.0),
        ("morris_2x_L_t", False, False, True, False, True, 1.0, 2.0),
        ("morris_2p5x_L_n", False, False, True, False, True, 2.5, 1.0),
        ("monaghan_central", False, True, True, False, True, 1.0, 1.0),
    ]
    h4 = 1.5 * dp4
    al4 = 21.0 / (16.0 * math.pi * h4 ** 3)
    m4 = FILM_RHO0 * dp4 ** 3
    for name, sev, cen, shf, ngt, rst, sln, slt in ablation_specs:
        fo, th, w6, md6, we, sx, sv, srho = _run_film_cyl_ablation(
            x0_4, v0_4, dp4, lz4, dt4, 8417, tab4, sev, cen, shf, ngt, rst, sln, slt, snap_steps
        )
        ablations_4mm[name] = {
            "first_off_s": round(float(fo), 4) if fo > 0.0 else None,
            "first_off_theta_deg": round(float(th), 1) if fo > 0.0 else None,
            "w_at_0p6s_n": round(float(w6), 5),
            "max_d_at_0p6s_mm": round(float(md6), 3),
            "w_end_n": round(float(we), 5),
        }
        if name in ("morris_locked", "suction_evening", "monaghan_central"):
            b_times = {}
            for s_i, t_lbl in enumerate(("t_0p00s", "t_0p40s", "t_0p78s")):
                prs = _pairs_cyl(sx[s_i], lz4, 2.0 * h4)
                bud = _eval_budget_cyl(sx[s_i], sv[s_i], srho[s_i], prs, lz4, dp4, h4, al4, m4, tab4, sev, cen)
                b_times[t_lbl] = summarize_sector_budget(bud)
            budgets_4mm[name] = b_times

    # 3. Part A2: 1-2 mm second-stage detachment (1D flat-wall host model at 2 mm + exact Stokes RT)
    x0_2, out_mask_2 = make_1d_start_2mm(0.80, 0.002)
    tab_flat_2 = flat_wall_table(1.5 * 0.002)
    dt2 = 0.25 * (1.5 * 0.002) / FILM_C0
    n_steps_2 = int(1.25 / dt2)
    host_1d_2mm = {}
    for lbl, j_on, d_on, r_on, sh_on, sev in [
        ("locked", True, True, True, True, False),
        ("suction_evening", True, True, True, True, True),
        ("all_jump_diff_off", False, False, True, True, False),
        ("all_jump_diff_reset_off", False, False, False, True, False),
        ("all_j_d_r_shift_off", False, False, False, False, False),
    ]:
        fo2, rec2 = _run_1d_flat_2mm(
            x0_2, out_mask_2, 0.002, 20 * 0.002, 10 * 0.002, dt2, n_steps_2, tab_flat_2, j_on, d_on, r_on, sh_on, sev
        )
        # pick key timestamps (~0.10, 0.30, 0.60, 0.75 s)
        snaps_out = {}
        for t_want in (0.10, 0.30, 0.60, 0.75):
            if len(rec2) == 0:
                continue
            idx = int(np.argmin(np.abs(rec2[:, 0] - t_want)))
            if abs(rec2[idx, 0] - t_want) < 0.06:
                snaps_out[f"t_{t_want:.2f}s"] = {
                    "t_s": round(float(rec2[idx, 0]), 4),
                    "z_mean_mm": round(float(rec2[idx, 1]), 3),
                    "z_std_mm": round(float(rec2[idx, 2]), 3),
                    "z_max_mm": round(float(rec2[idx, 3]), 3),
                    "p_mean_pa": round(float(rec2[idx, 4]), 2),
                    "p_min_pa": round(float(rec2[idx, 5]), 2),
                    "frac_pi_plus_pj_ge_0": round(float(rec2[idx, 6]), 4),
                }
        host_1d_2mm[lbl] = {
            "first_off_s": round(float(fo2), 4) if fo2 > 0.0 else None,
            "snapshots": snaps_out,
        }

    # 4. Part A3: Stokes RT & Decision 0033 §7 fast-wheel spec
    rt_theory = stokes_rt_analysis()
    fast_wheel = design_fast_wheel_spec()

    # 5. Part B: tank_h40 Cause-2 zero-dynamic-regression cure ranking
    _, arr_tk_c = read_bin_state(input_files["tank_h40_cure_confirm_s0009"])
    _, arr_tk_b = read_bin_state(input_files["tank_h40_cure_order0_s0005"])
    _, arr_tk_n = read_bin_state(input_files["option_switches_no_cp3_s0005"])
    _, arr_sp = read_bin_state(input_files["suction_evening_splash_4mm_without_s029"])
    pos_r, vel_r = make_ring_2mm_stokes_state()

    part_b_cases = {}
    ma_samples = {}
    part_b_cases["tank_h40_confirm_t1p50s"], ma_samples["tank_confirm"] = compute_pair_distributions(
        arr_tk_c[:, :3], arr_tk_c[:, 3:6], TANK_DP, TANK_C0, TANK_MU, TANK_RHO0
    )
    part_b_cases["tank_h40_beta005_t1p10s"], ma_samples["tank_beta005"] = compute_pair_distributions(
        arr_tk_b[:, :3], arr_tk_b[:, 3:6], TANK_DP, TANK_C0, TANK_MU, TANK_RHO0
    )
    part_b_cases["tank_h40_no_cp3_t1p10s"], ma_samples["tank_no_cp3"] = compute_pair_distributions(
        arr_tk_n[:, :3], arr_tk_n[:, 3:6], TANK_DP, TANK_C0, TANK_MU, TANK_RHO0
    )
    part_b_cases["splash_4mm_near_disk_t0p15s"], ma_samples["splash_near"] = compute_pair_distributions(
        arr_sp[:, :3], arr_sp[:, 3:6], SPLASH_DP, SPLASH_C0, SPLASH_MU, SPLASH_RHO0,
        axis_xy=SPLASH_DISK_XY, r_cut=0.105
    )
    part_b_cases["ring_2mm_stokes_bl_t14ms"], ma_samples["ring_2mm"] = compute_pair_distributions(
        pos_r, vel_r, RING_DP, RING_C0, RING_MU, RING_RHO0
    )

    # Ranking summary for Part B
    a89_sp = part_b_cases["splash_4mm_near_disk_t0p15s"]["candidates"]["a89_const_0p05_all"]["added_p_diss_over_p_visc"]
    a89_rg = part_b_cases["ring_2mm_stokes_bl_t14ms"]["candidates"]["a89_const_0p05_all"]["added_p_diss_over_p_visc"]
    b2_1_sp = part_b_cases["splash_4mm_near_disk_t0p15s"]["candidates"]["b2_rel_rat4_b1p0_ma2e4"]["added_p_diss_over_p_visc"]
    b2_1_rg = part_b_cases["ring_2mm_stokes_bl_t14ms"]["candidates"]["b2_rel_rat4_b1p0_ma2e4"]["added_p_diss_over_p_visc"]
    b2_05_sp = part_b_cases["splash_4mm_near_disk_t0p15s"]["candidates"]["b2_rel_rat4_b0p5_ma2e4"]["added_p_diss_over_p_visc"]
    b2_05_rg = part_b_cases["ring_2mm_stokes_bl_t14ms"]["candidates"]["b2_rel_rat4_b0p5_ma2e4"]["added_p_diss_over_p_visc"]

    part_b_ranking = [
        {
            "rank": 1,
            "id": "b2_rel_rat4_b1p0_ma2e4",
            "formula": "beta = max(min(3*max(du,0)/c0, 1), 1.0 / (1 + (|v_rel|/(c0 * 2e-4))^4))",
            "galilean_invariant": True,
            "tank_h40_confirm_mean_beta": part_b_cases["tank_h40_confirm_t1p50s"]["candidates"]["b2_rel_rat4_b1p0_ma2e4"]["mean_beta"],
            "splash_4mm_reduction_vs_a89": round(a89_sp / max(b2_1_sp, 1e-12), 1),
            "ring_2mm_reduction_vs_a89": round(a89_rg / max(b2_1_rg, 1e-12), 1),
            "projected_splash_torque_shift_pct": round(15.41 * (b2_1_sp / a89_sp), 2),
            "projected_ring_drag_shift_pct": round(7.37 * (b2_1_rg / a89_rg), 4),
            "verdict": "primary Round 8 RTX A2000 card candidate",
        },
        {
            "rank": 2,
            "id": "b2_rel_rat4_b0p5_ma2e4",
            "formula": "beta = max(min(3*max(du,0)/c0, 1), 0.5 / (1 + (|v_rel|/(c0 * 2e-4))^4))",
            "galilean_invariant": True,
            "tank_h40_confirm_mean_beta": part_b_cases["tank_h40_confirm_t1p50s"]["candidates"]["b2_rel_rat4_b0p5_ma2e4"]["mean_beta"],
            "splash_4mm_reduction_vs_a89": round(a89_sp / max(b2_05_sp, 1e-12), 1),
            "ring_2mm_reduction_vs_a89": round(a89_rg / max(b2_05_rg, 1e-12), 1),
            "projected_splash_torque_shift_pct": round(15.41 * (b2_05_sp / a89_sp), 2),
            "projected_ring_drag_shift_pct": round(7.37 * (b2_05_rg / a89_rg), 4),
            "verdict": "conservative fallback if b0=1.0 shows >0.5% splash shift",
        },
    ]

    figure_rel = "slices_film_second_cause.png"
    if render_slices:
        render_slices_figure(HERE / figure_rel, data_root, budgets_4mm["morris_locked"]["t_0p78s"], ma_samples)

    summary = {
        "note": "LLM-built (R26/A93), not expert-reviewed. 100% offline first-principles diagnosis (zero GPU runs, zero solver edits).",
        "figure": figure_rel,
        "input_sha256": input_sha256,
        "part_a_film_second_cause": {
            "archived_film_records": archived_film,
            "a1_4mm_single_layer_ablations": ablations_4mm,
            "a1_4mm_sector_force_budgets": budgets_4mm,
            "a2_1_2mm_host_model_2mm": host_1d_2mm,
            "a2_stokes_rayleigh_taylor": rt_theory,
            "a3_decision_0033_sec7_fast_wheel": fast_wheel,
        },
        "part_b_tank_h40_cause2": {
            "cases": part_b_cases,
            "ranked_candidates": part_b_ranking,
        },
    }
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", type=pathlib.Path, default=DEFAULT_DATA_ROOT)
    ap.add_argument("--out", type=pathlib.Path, default=HERE / "summary.json")
    ap.add_argument("--render-slices", action="store_true")
    args = ap.parse_args()
    summary = run_analysis(args.data_root, render_slices=args.render_slices)
    args.out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(f"Wrote {args.out} (sha256={sha256_file(args.out)})")


if __name__ == "__main__":
    main()
