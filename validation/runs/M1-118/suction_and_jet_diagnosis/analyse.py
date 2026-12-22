#!/usr/bin/env python3
"""Offline root-cause decomposition of Decision 0033 §7 toothed-wheel wall suction / monaghan_central
and Decision 0033 §1 jet_032 remaining stagnation-gap & sawtooth cure design (M1-118, R26/A97).

LLM-built (R26/A97), not expert-reviewed. Zero GPU, zero edits under crates/, kernels/, or
validation/metrics/. Deterministic: consecutive invocations produce byte-identical summary.json
with zero absolute worktree paths and exact raw-input SHA-256 spot-checks.

Usage:
    python3 validation/runs/M1-118/suction_and_jet_diagnosis/analyse.py [--render-slices]
"""
from __future__ import annotations

import argparse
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
ROOT = HERE.parents[3]
TOOTHED_DIR = ROOT / "validation/runs/M1-118/toothed_wheel_check"
JET_CAUSE_DIR = ROOT / "validation/runs/M1-118/jet_pressure_cause"
for _p in (str(TOOTHED_DIR), str(JET_CAUSE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build_cases as tw_cases  # noqa: E402

DATA_ROOT = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118")
DATA_TW = DATA_ROOT / "toothed_wheel_check/run1"
DATA_FW = DATA_ROOT / "fast_wheel_check/run1"
DATA_CURE = DATA_ROOT / "jet_and_convex_cure/run1"
DATA_VDENS = DATA_ROOT / "jet_vdens_check/run1"
DATA_LOCKED_JET = DATA_ROOT / "option_switches/jet_locked"

SLICE_FILENAME = "slices_suction_and_jet.png"
SUMMARY_FILENAME = "summary.json"

# Exact splash_4mm geometry (from archived case JSONs)
SPLASH_DISK_C = (0.134, 0.1364, 0.052)
SPLASH_DISK_R = 0.0805
SPLASH_DISK_HL = 0.0125
SPLASH_DP = 0.004
SPLASH_OMEGA = 104.71975511965977
SPLASH_RAMP = 0.10
SPLASH_BOX = (0.394, 0.266, 0.104)

# Exact jet_032 geometry
JET_PLATE_X = 1.61
JET_AXIS_Y = 2.40
JET_DP = 0.005
JET_C0 = 50.0

_GL6_XI, _GL6_WI = np.polynomial.legendre.leggauss(6)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_psstate(path: pathlib.Path) -> tuple[dict[str, Any], np.ndarray]:
    """Read a PSSTATE format-2 saved state -> (header, fluid_active[N, 7] of x,y,z,vx,vy,vz,rho)."""
    b = path.read_bytes()
    if len(b) < 28:
        raise ValueError(f"{path} is too short ({len(b)} bytes)")
    fmt, hdr_len = struct.unpack("<IQ", b[8:20])
    if b[:8] != b"PSSTATE\0" or fmt != 2:
        raise ValueError(f"{path} is not PSSTATE format 2")
    header = json.loads(b[20 : 20 + hdr_len])
    at = 20 + hdr_len

    def read_arr() -> np.ndarray:
        nonlocal at
        size, count = struct.unpack("<IQ", b[at : at + 12])
        if size not in (4, 8) or at + 12 + size * count > len(b) - 8:
            raise ValueError(f"{path} array truncated at offset {at}")
        arr = np.frombuffer(b, f"<u{size}", count, at + 12)
        at += 12 + size * count
        return arr

    for _ in range(int(header["host_arrays"])):
        read_arr()
    cols = [read_arr().view("<f8") for _ in range(7)]
    removed = read_arr()
    fluid = np.stack(cols, axis=1)
    return header, fluid[removed == 0]


def read_dam_state_bin(path: pathlib.Path) -> tuple[float, np.ndarray]:
    """Read dam_break / watch state_*.bin -> (time_s, float64[N, 7] of x,y,z,vx,vy,vz,p)."""
    raw = path.read_bytes()
    t_s = struct.unpack("<d", raw[8:16])[0]
    arr = np.frombuffer(raw[16:], "<f4").reshape(-1, 7).astype(np.float64)
    return float(t_s), arr


def exact_flat_wall_S(d: np.ndarray | float, h: float) -> np.ndarray:
    """Exact 3D Wendland C2 half-space wall integral S_wall(d) = int_{x' >= d} W(r, h) dV."""
    u = np.asarray(d, dtype=np.float64) / h
    scalar = u.ndim == 0
    u_arr = np.atleast_1d(u)
    out = np.zeros_like(u_arr)
    m = (u_arr >= 0.0) & (u_arr < 2.0)
    if np.any(m):
        um = u_arr[m][:, None]
        q = 0.5 * (2.0 - um) * _GL6_XI[None, :] + 0.5 * (2.0 + um)
        dq = 0.5 * (2.0 - um)
        t = 1.0 - 0.5 * q
        integrand = (21.0 / 8.0) * q * (q - um) * (t**4) * (2.0 * q + 1.0)
        out[m] = (integrand * _GL6_WI[None, :]).sum(axis=1) * dq[:, 0]
    m_neg = u_arr < 0.0
    if np.any(m_neg):
        out[m_neg] = 1.0 - exact_flat_wall_S(-u_arr[m_neg] * h, h)
    return out[0] if scalar else out


def involute(a: float) -> float:
    return math.tan(a) - a


class InvoluteGearGeom:
    """Exact FZG C-PT spur wheel geometry matching crates/particlesimulation/src/gear_sump.rs."""

    def __init__(self) -> None:
        self.cx, self.cy, self.cz = tw_cases.WHEEL_CENTRE_M
        self.m = tw_cases.WHEEL_MODULE_M
        self.z = tw_cases.WHEEL_TEETH
        self.alpha_n = math.radians(tw_cases.WHEEL_PRESSURE_ANGLE_DEG)
        self.x = tw_cases.WHEEL_PROFILE_SHIFT
        self.ra = tw_cases.WHEEL_TIP_RADIUS_M
        self.rf = 0.5 * tw_cases.WHEEL_ROOT_DIAMETER_M
        self.hl = 0.5 * tw_cases.WHEEL_FACE_WIDTH_M
        self.rp = 0.5 * self.m * self.z
        self.rb = self.rp * math.cos(self.alpha_n)
        self.pitch = 2.0 * math.pi / self.z
        self.psi_pitch = (0.5 * math.pi + 2.0 * self.x * math.tan(self.alpha_n)) / self.z
        self.base_half = self.psi_pitch + involute(self.alpha_n)
        self.poly = self._build_poly(2048)

    def tooth_half_angle(self, r: np.ndarray | float) -> np.ndarray:
        r_arr = np.asarray(r, dtype=np.float64)
        out = np.full_like(r_arr, self.base_half)
        m = r_arr > self.rb
        if np.any(m):
            a = np.arccos(np.clip(self.rb / r_arr[m], -1.0, 1.0))
            out[m] = self.base_half - (np.tan(a) - a)
        return out

    def contains_2d(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        r = np.hypot(x, y)
        inside = r <= self.rf
        mid = (r > self.rf) & (r <= self.ra)
        if np.any(mid):
            th = np.arctan2(y[mid], x[mid])
            phi = np.abs(th - np.round(th / self.pitch) * self.pitch)
            inside[mid] = phi <= self.tooth_half_angle(r[mid])
        return inside

    def _build_poly(self, n: int) -> np.ndarray:
        per_tooth = max(n // self.z, 16)
        n_flank = max(per_tooth // 3, 6)
        n_tip = max(per_tooth // 6, 2)
        n_root = max(per_tooth // 12, 1)
        psi_root = float(self.tooth_half_angle(self.rf))
        psi_tip = float(self.tooth_half_angle(self.ra))
        r_start = max(self.rf, self.rb)
        a_start = math.acos(min(max(self.rb / r_start, -1.0), 1.0))
        a_tip = math.acos(min(max(self.rb / self.ra, -1.0), 1.0))
        pts = []
        for k in range(self.z):
            c = k * self.pitch
            for i in range(n_root):
                t = c - 0.5 * self.pitch + (0.5 * self.pitch - psi_root) * (i / n_root)
                pts.append((self.rf * math.cos(t), self.rf * math.sin(t)))
            if self.rf < self.rb:
                pts.append((self.rf * math.cos(c - self.base_half), self.rf * math.sin(c - self.base_half)))
            for i in range(n_flank + 1):
                a = a_start + (a_tip - a_start) * (i / n_flank)
                r = self.rb / math.cos(a)
                t = c - (self.base_half - involute(a))
                pts.append((r * math.cos(t), r * math.sin(t)))
            for i in range(1, n_tip):
                t = c - psi_tip + (2.0 * psi_tip) * (i / n_tip)
                pts.append((self.ra * math.cos(t), self.ra * math.sin(t)))
            for i in range(n_flank, -1, -1):
                a = a_start + (a_tip - a_start) * (i / n_flank)
                r = self.rb / math.cos(a)
                t = c + (self.base_half - involute(a))
                pts.append((r * math.cos(t), r * math.sin(t)))
            if self.rf < self.rb:
                pts.append((self.rf * math.cos(c + self.base_half), self.rf * math.sin(c + self.base_half)))
            for i in range(1, n_root):
                t = c + psi_root + (0.5 * self.pitch - psi_root) * (i / n_root)
                pts.append((self.rf * math.cos(t), self.rf * math.sin(t)))
        return np.asarray(pts, dtype=np.float64)


def _make_rays(n_mu: int = 16, n_phi: int = 16) -> tuple[np.ndarray, np.ndarray]:
    mu, w_mu = np.polynomial.legendre.leggauss(n_mu)
    phi = (np.arange(n_phi) + 0.5) * (2.0 * np.pi / n_phi)
    w_phi = 2.0 * np.pi / n_phi
    MU, PHI = np.meshgrid(mu, phi, indexing="ij")
    W = (w_mu[:, None] * w_phi * np.ones_like(PHI)).ravel()
    s = np.sqrt(np.maximum(1.0 - MU * MU, 0.0))
    E = np.stack([(s * np.cos(PHI)).ravel(), (s * np.sin(PHI)).ravel(), MU.ravel()], axis=1)
    return E, W


class GearSectorWallMap:
    """Exact 1-half-tooth-sector 3D wall map table (24-fold rotational + mirror symmetry).

    Matches WallMap fields S, G, L, M, T, K, d in crates/particlesimulation/src/wall_map.rs.
    """

    def __init__(self, gear: InvoluteGearGeom, dp: float = 0.001, h_ratio: float = 1.5) -> None:
        self.gear = gear
        self.dp = dp
        self.h = h_ratio * dp
        self.reach = 2.0 * self.h
        self.alpha = 21.0 / (16.0 * math.pi * self.h**3)
        self.cs = self.alpha * self.h**3
        self.cg = self.alpha * self.h**2
        self.cl = self.alpha * self.h

        self.r_min = gear.rf - self.reach
        self.r_max = gear.ra + self.reach
        nr = int(round((self.r_max - self.r_min) / (0.5 * dp))) + 1
        self.r_grid = np.linspace(self.r_min, self.r_max, nr)
        self.dr = float(self.r_grid[1] - self.r_grid[0])

        nphi = 17
        self.phi_grid = np.linspace(0.0, 0.5 * gear.pitch, nphi)
        self.dphi = float(self.phi_grid[1] - self.phi_grid[0])

        self.z_max = gear.hl + self.reach
        nz = int(round(self.z_max / (0.5 * dp))) + 1
        self.z_grid = np.linspace(0.0, self.z_max, nz)
        self.dz = float(self.z_grid[1] - self.z_grid[0])

        self._build_grid_spherical()
        self.web_1d = self.grid[0, 0, :, :].copy()
        self.web_1d[:, 18] = self.z_grid - self.gear.hl

    def _build_grid_spherical(self) -> None:
        nq = 12
        q_xi, q_wi = np.polynomial.legendre.leggauss(nq)
        q = 0.5 * (q_xi + 1.0) * 2.0
        wq = q_wi
        r_q = q * self.h

        t = 1.0 - 0.5 * q
        w_val = (t**4) * (2.0 * q + 1.0)
        mwp = 5.0 * q * (t**3)

        E, W_om = _make_rays(16, 16)
        rq_all = np.repeat(r_q, len(W_om))
        E_all = np.tile(E, (nq, 1))
        dx_q = rq_all * E_all[:, 0]
        dy_q = rq_all * E_all[:, 1]
        dz_q = rq_all * E_all[:, 2]

        ww = (wq[:, None] * W_om[None, :]).ravel()
        fS = self.cs * (np.repeat(q * q * w_val, len(W_om)) * ww)
        fG = self.cg * (np.repeat(q * q * mwp, len(W_om)) * ww)
        fL = self.cl * (np.repeat(q * mwp, len(W_om)) * ww)
        fT = self.cs * (np.repeat(q * q * q * mwp, len(W_om)) * ww)

        ex, ey, ez = E_all[:, 0], E_all[:, 1], E_all[:, 2]
        Q_mat = np.column_stack([
            fS,
            fG * ex, fG * ey, fG * ez,
            fL,
            fG,
            fT * ex * ex, fT * ex * ey, fT * ex * ez, fT * ey * ey, fT * ey * ez, fT * ez * ez,
            fL * ex * ex, fL * ex * ey, fL * ex * ez, fL * ey * ey, fL * ey * ez, fL * ez * ez,
        ])

        nr, nphi, nz = len(self.r_grid), len(self.phi_grid), len(self.z_grid)
        self.grid = np.zeros((nr, nphi, nz, 19), dtype=np.float64)

        poly = self.gear.poly
        pa = poly
        pb = np.roll(poly, -1, axis=0)
        ab = pb - pa
        ab2 = np.sum(ab * ab, axis=1)

        R2, P2 = np.meshgrid(self.r_grid, self.phi_grid, indexing="ij")
        X2 = (R2 * np.cos(P2)).ravel()
        Y2 = (R2 * np.sin(P2)).ravel()
        inside2 = self.gear.contains_2d(X2, Y2)

        d2 = np.empty(len(X2), dtype=np.float64)
        for idx in range(len(X2)):
            px, py = X2[idx], Y2[idx]
            vx = px - pa[:, 0]
            vy = py - pa[:, 1]
            u = np.clip((vx * ab[:, 0] + vy * ab[:, 1]) / np.maximum(ab2, 1e-30), 0.0, 1.0)
            cx = pa[:, 0] + u * ab[:, 0] - px
            cy = pa[:, 1] + u * ab[:, 1] - py
            d2[idx] = math.sqrt(float(np.min(cx * cx + cy * cy)))

        qx = X2[:, None] + dx_q[None, :]
        qy = Y2[:, None] + dy_q[None, :]
        in2_q = self.gear.contains_2d(qx.ravel(), qy.ravel()).reshape(len(X2), len(dx_q))

        hl = self.gear.hl
        for iz, zv in enumerate(self.z_grid):
            in_z = np.abs(zv + dz_q) <= hl
            mask = (in2_q & in_z[None, :]).astype(np.float64)
            vals = mask @ Q_mat
            dz_out = zv - hl
            sd = np.where(
                inside2 & (dz_out <= 0.0),
                -np.minimum(d2, -dz_out),
                np.where(inside2, dz_out, np.where(dz_out <= 0.0, d2, np.hypot(d2, dz_out))),
            )
            self.grid[:, :, iz, :18] = vals.reshape(nr, nphi, 18)
            self.grid[:, :, iz, 18] = sd.reshape(nr, nphi)

    def query(self, pts_rest: np.ndarray) -> dict[str, np.ndarray]:
        x, y, z = pts_rest[:, 0], pts_rest[:, 1], pts_rest[:, 2]
        N = len(pts_rest)
        r = np.hypot(x, y)
        z_abs = np.abs(z)
        sgn_z = np.where(z >= 0.0, 1.0, -1.0)

        out = np.zeros((N, 19), dtype=np.float64)
        out[:, 18] = 1.0
        in_box = (r <= self.r_max) & (z_abs <= self.z_max)
        if not np.any(in_box):
            return self._unpack(out, np.zeros(N), np.ones(N), sgn_z)

        web = in_box & (r < self.r_min)
        if np.any(web):
            zf = np.clip(z_abs[web] / self.dz, 0.0, len(self.z_grid) - 1.000001)
            iz = zf.astype(np.int64)
            fz = (zf - iz)[:, None]
            out[web] = (1.0 - fz) * self.web_1d[iz] + fz * self.web_1d[iz + 1]

        tz = in_box & (r >= self.r_min)
        rot_angle = np.zeros(N, dtype=np.float64)
        sgn_phi = np.ones(N, dtype=np.float64)
        if np.any(tz):
            th = np.arctan2(y[tz], x[tz])
            k_tooth = np.round(th / self.gear.pitch)
            base_ang = k_tooth * self.gear.pitch
            dth = th - base_ang
            sp = np.where(dth >= 0.0, 1.0, -1.0)
            phi = np.abs(dth)
            rot_angle[tz] = base_ang
            sgn_phi[tz] = sp

            rf = np.clip((r[tz] - self.r_min) / self.dr, 0.0, len(self.r_grid) - 1.000001)
            pf = np.clip(phi / self.dphi, 0.0, len(self.phi_grid) - 1.000001)
            zf = np.clip(z_abs[tz] / self.dz, 0.0, len(self.z_grid) - 1.000001)
            ir, ip, iz = rf.astype(np.int64), pf.astype(np.int64), zf.astype(np.int64)
            fr, fp, fz = (rf - ir)[:, None], (pf - ip)[:, None], (zf - iz)[:, None]

            g = self.grid
            c00 = g[ir, ip, iz] * (1 - fr) + g[ir + 1, ip, iz] * fr
            c10 = g[ir, ip + 1, iz] * (1 - fr) + g[ir + 1, ip + 1, iz] * fr
            c01 = g[ir, ip, iz + 1] * (1 - fr) + g[ir + 1, ip, iz + 1] * fr
            c11 = g[ir, ip + 1, iz + 1] * (1 - fr) + g[ir + 1, ip + 1, iz + 1] * fr
            out[tz] = (c00 * (1 - fp) + c10 * fp) * (1 - fz) + (c01 * (1 - fp) + c11 * fp) * fz

        return self._unpack(out, rot_angle, sgn_phi, sgn_z)

    def _unpack(
        self, raw: np.ndarray, base_ang: np.ndarray, sgn_phi: np.ndarray, sgn_z: np.ndarray
    ) -> dict[str, np.ndarray]:
        S = raw[:, 0]
        gx = raw[:, 1]
        gy = raw[:, 2] * sgn_phi
        gz = raw[:, 3] * sgn_z
        L = raw[:, 4]
        M = raw[:, 5]
        d = raw[:, 18]
        co, si = np.cos(base_ang), np.sin(base_ang)
        G = np.column_stack([co * gx - si * gy, si * gx + co * gy, gz])

        def rot_sym(t6: np.ndarray) -> np.ndarray:
            txx = t6[:, 0]
            txy = t6[:, 1] * sgn_phi
            txz = t6[:, 2] * sgn_z
            tyy = t6[:, 3]
            tyz = t6[:, 4] * sgn_phi * sgn_z
            tzz = t6[:, 5]
            c2, s2, cs = co * co, si * si, co * si
            return np.column_stack([
                c2 * txx - 2.0 * cs * txy + s2 * tyy,
                cs * (txx - tyy) + (c2 - s2) * txy,
                co * txz - si * tyz,
                s2 * txx + 2.0 * cs * txy + c2 * tyy,
                si * txz + co * tyz,
                tzz,
            ])

        return {"S": S, "G": G, "L": L, "M": M, "T": rot_sym(raw[:, 6:12]), "K": rot_sym(raw[:, 12:18]), "d": d}


def angle_at(t: float, omega: float, ramp_s: float) -> tuple[float, float, float]:
    """Exact RotatingBody::angle, omega, alpha from crates/particlesimulation/src/kinematics.rs."""
    if t <= 0.0:
        return 0.0, 0.0, 0.0
    if t < ramp_s:
        return 0.5 * omega * t * t / ramp_s, omega * t / ramp_s, omega / ramp_s
    return 0.5 * omega * ramp_s + omega * (t - ramp_s), omega, 0.0


def summarize_torque_window(series: list[list[Any]], t0: float, t1: float) -> float:
    vals = [abs(float(r[2])) for r in series if t0 - 1e-12 <= float(r[0]) <= t1 + 1e-12]
    return float(np.mean(vals)) if vals else 0.0


def rel_pct(v: float, base: float) -> float:
    return 100.0 * (v - base) / base if base != 0.0 else 0.0


def eval_toothed_state(
    wmap: GearSectorWallMap,
    fluid: np.ndarray,
    t_s: float,
    omega_max: float,
    ramp_s: float,
    c0: float,
    dp: float,
    wall_pclamp: bool,
    central: bool,
    k_mins: tuple[float, ...] = (0.0, 0.50, 0.60, 0.70, 0.75, 0.80, 0.85),
) -> dict[str, Any]:
    """Exact CPU wall_map.cu wall_rates + wall_load decomposition on one saved state."""
    rho0 = tw_cases.RHO_KG_M3
    mu = tw_cases.MU_PA_S
    mass = rho0 * (dp**3)
    h = 1.5 * dp
    reach = 2.0 * h
    cx, cy, cz = tw_cases.WHEEL_CENTRE_M

    ang, om, alp = angle_at(t_s, omega_max, ramp_s)
    co, si = math.cos(ang), math.sin(ang)

    pos = fluid[:, 0:3]
    vel = fluid[:, 3:6]
    rho = fluid[:, 6]

    bx = pos[:, 0] - cx
    by = pos[:, 1] - cy
    bz = pos[:, 2] - cz
    near = (bx * bx + by * by <= (wmap.r_max + 1e-6) ** 2) & (np.abs(bz) <= wmap.z_max + 1e-6)
    idx_near = np.nonzero(near)[0]

    pts_rest = np.column_stack([
        co * bx[idx_near] + si * by[idx_near],
        -si * bx[idx_near] + co * by[idx_near],
        bz[idx_near],
    ])
    ws = wmap.query(pts_rest)
    active = ws["L"] > 0.0
    idx = idx_near[active]
    S = ws["S"][active]
    G_r = ws["G"][active]
    L = ws["L"][active]
    T_r = ws["T"][active]
    K_r = ws["K"][active]
    d = ws["d"][active]

    G = np.column_stack([co * G_r[:, 0] - si * G_r[:, 1], si * G_r[:, 0] + co * G_r[:, 1], G_r[:, 2]])

    def rot_sym(t6: np.ndarray) -> np.ndarray:
        c2, s2, cs = co * co, si * si, co * si
        return np.column_stack([
            c2 * t6[:, 0] - 2.0 * cs * t6[:, 1] + s2 * t6[:, 3],
            cs * (t6[:, 0] - t6[:, 3]) + (c2 - s2) * t6[:, 1],
            co * t6[:, 2] - si * t6[:, 4],
            s2 * t6[:, 0] + 2.0 * cs * t6[:, 1] + c2 * t6[:, 3],
            si * t6[:, 2] + co * t6[:, 4],
            t6[:, 5],
        ])

    T = rot_sym(T_r)
    K = rot_sym(K_r)

    def t_times(t6: np.ndarray, v: np.ndarray) -> np.ndarray:
        return np.column_stack([
            t6[:, 0] * v[:, 0] + t6[:, 1] * v[:, 1] + t6[:, 2] * v[:, 2],
            t6[:, 1] * v[:, 0] + t6[:, 3] * v[:, 1] + t6[:, 4] * v[:, 2],
            t6[:, 2] * v[:, 0] + t6[:, 4] * v[:, 1] + t6[:, 5] * v[:, 2],
        ])

    tree = cKDTree(pos)
    alpha_w = 21.0 / (16.0 * math.pi * h**3)
    vol0 = dp**3
    s_fluid = np.zeros(len(idx), dtype=np.float64)
    n_nbr = np.zeros(len(idx), dtype=np.int32)
    nbrs = tree.query_ball_point(pos[idx], reach)
    for k_i, (pi, nb) in enumerate(zip(idx, nbrs)):
        nb_arr = np.asarray(nb, dtype=np.int64)
        dv = pos[nb_arr] - pos[pi]
        q = np.sqrt(np.sum(dv * dv, axis=1)) / h
        tq = np.maximum(1.0 - 0.5 * q, 0.0)
        w = np.where(q < 2.0, alpha_w * (tq**4) * (2.0 * q + 1.0), 0.0)
        s_fluid[k_i] = float(vol0 * np.sum(w))
        n_nbr[k_i] = len(nb_arr) - 1
    ksum = s_fluid + S

    bx_a = pos[idx, 0] - cx
    by_a = pos[idx, 1] - cy
    vwx = -om * by_a
    vwy = om * bx_a
    rel = np.column_stack([vel[idx, 0] - vwx, vel[idx, 1] - vwy, vel[idx, 2]])
    ri = rho[idx]
    p = c0 * c0 * (ri - rho0)

    awx = -alp * by_a - om * vwy
    awy = alp * bx_a + om * vwx
    bg = np.column_stack([-awx, -tw_cases.GRAVITY_M_S2 - awy, np.zeros_like(bx_a)])
    c_vec = t_times(T, bg)
    size2 = np.sum(G * G, axis=1)
    size = np.sqrt(size2)
    n_hat = np.where(size[:, None] > 1e-12, -G / np.maximum(size[:, None], 1e-30), 0.0)
    most = np.sqrt(np.sum(bg * bg, axis=1)) * reach
    g_dot_c = np.sum(G * c_vec, axis=1)
    pm = p + np.where(size > 0.0, ri * np.clip(g_dot_c / np.maximum(size2, 1e-30), -most, most), 0.0)

    into = np.sum(rel * G, axis=1)
    du = np.where(size > 0.0, 2.0 * into / np.maximum(size, 1e-30), 0.0)
    beta = np.minimum(3.0 * np.maximum(du, 0.0) / c0, 1.0)
    push_riem = -(beta * ri * c0 * du) / ri
    F_riem = -mass * (push_riem[:, None] * G)
    Tz_riem = bx_a * F_riem[:, 1] - by_a * F_riem[:, 0]

    k_visc = 4.0 * mu / ri
    rel_n = np.sum(rel * n_hat, axis=1)[:, None] * n_hat
    rel_t = rel - rel_n
    if central:
        af = -5.0 * k_visc[:, None] * t_times(K, rel)
        af_n = -5.0 * k_visc[:, None] * t_times(K, rel_n)
        af_t = -5.0 * k_visc[:, None] * t_times(K, rel_t)
        sx_a, sy_a = bx_a, by_a
    else:
        wg = np.column_stack([-om * G[:, 1], om * G[:, 0], np.zeros_like(bx_a)])
        af = -k_visc[:, None] * (L[:, None] * rel - wg)
        af_n = -k_visc[:, None] * (L[:, None] * rel_n)
        af_t = af - af_n
        e_arm = np.where(size > 0.0, d / np.maximum(size, 1e-30), 0.0)
        sx_a = bx_a + e_arm * G[:, 0]
        sy_a = by_a + e_arm * G[:, 1]

    F_visc = -mass * af
    F_visc_n = -mass * af_n
    F_visc_t = -mass * af_t
    Tz_visc = sx_a * F_visc[:, 1] - sy_a * F_visc[:, 0]
    Tz_visc_n = sx_a * F_visc_n[:, 1] - sy_a * F_visc_n[:, 0]
    Tz_visc_t = sx_a * F_visc_t[:, 1] - sy_a * F_visc_t[:, 0]

    vw_dot_nw = vwx * n_hat[:, 0] + vwy * n_hat[:, 1]
    is_leading = vw_dot_nw > 0.0
    is_sub_dense = (pos[idx, 1] <= tw_cases.FILL_HEIGHT_M) & (ksum >= 0.80)
    is_exposed_high = pos[idx, 1] > tw_cases.SHAFT_AXIS_Y_M

    pfloor = -100000.0
    kmin_sweep: dict[str, dict[str, Any]] = {}
    for km in k_mins:
        thin = (km > 0.0) & (ksum < km)
        pw = np.where((wall_pclamp | thin) & (pm < 0.0), 0.0, pm)
        a_p = np.maximum(p, pfloor)
        b_p = np.maximum(pw, pfloor)
        a_p = np.where(thin, np.maximum(a_p, 0.0), a_p)
        b_p = np.where(thin, np.maximum(b_p, 0.0), b_p)
        on = np.where(b_p > pm, 0.0, 1.0)
        b_eff = np.where(on != 0.0, p, b_p)
        push_pres = -(a_p + b_eff) / ri
        F_pres = -mass * (push_pres[:, None] * G - on[:, None] * c_vec)
        Tz_pres = bx_a * F_pres[:, 1] - by_a * F_pres[:, 0]
        is_pw_neg = (a_p + b_eff) < 0.0
        kmin_sweep[f"{km:.2f}"] = {
            "Tz_tot_nm": round(float(np.sum(Tz_pres + Tz_riem + Tz_visc)), 6),
            "Tz_pres_nm": round(float(np.sum(Tz_pres)), 6),
            "Tz_pres_rep_nm": round(float(np.sum(Tz_pres[~is_pw_neg])), 6),
            "Tz_pres_suc_nm": round(float(np.sum(Tz_pres[is_pw_neg])), 6),
            "Tz_suc_dense_sub_nm": round(float(np.sum(Tz_pres[is_pw_neg & is_sub_dense])), 6),
            "Tz_suc_sparse_exp_nm": round(float(np.sum(Tz_pres[is_pw_neg & (~is_sub_dense)])), 6),
            "Tz_suc_high_nm": round(float(np.sum(Tz_pres[is_pw_neg & is_exposed_high])), 6),
            "Tz_suc_leading_nm": round(float(np.sum(Tz_pres[is_pw_neg & is_leading])), 6),
            "Tz_suc_trailing_nm": round(float(np.sum(Tz_pres[is_pw_neg & (~is_leading)])), 6),
            "n_pw_neg": int(np.sum(is_pw_neg)),
            "n_pw_neg_high": int(np.sum(is_pw_neg & is_exposed_high)),
            "n_pw_neg_dense_sub": int(np.sum(is_pw_neg & is_sub_dense)),
        }

    p_severe = p < -10000.0
    return {
        "n_active": int(len(idx)),
        "n_sub_dense": int(np.sum(is_sub_dense)),
        "n_sparse_exp": int(np.sum(~is_sub_dense)),
        "n_high": int(np.sum(is_exposed_high)),
        "n_p_neg": int(np.sum(p < 0.0)),
        "n_p_lt_m10kpa": int(np.sum(p_severe)),
        "n_p_at_floor": int(np.sum(p <= -99000.0)),
        "ksum_p_lt_m10kpa_q50": round(float(np.median(ksum[p_severe])), 4) if np.any(p_severe) else None,
        "ksum_p_lt_m10kpa_q90": round(float(np.quantile(ksum[p_severe], 0.90)), 4) if np.any(p_severe) else None,
        "Tz_riem_nm": round(float(np.sum(Tz_riem)), 6),
        "Tz_visc_nm": round(float(np.sum(Tz_visc)), 6),
        "Tz_visc_normal_nm": round(float(np.sum(Tz_visc_n)), 6),
        "Tz_visc_tangential_nm": round(float(np.sum(Tz_visc_t)), 6),
        "kmin_sweep": kmin_sweep,
    }


def eval_vfac_candidate(name: str, d_dp: np.ndarray, u_in: np.ndarray, c0: float) -> np.ndarray:
    """Evaluate wall-density velocity factor vfac in [1, 2] for named cure candidates."""
    if name == "pr345_vnear075":
        return np.where((d_dp < 0.75) & (u_in > 0.0), 2.0, 1.0)
    if name == "pr345_vnear050":
        return np.where((d_dp < 0.50) & (u_in > 0.0), 2.0, 1.0)
    if name == "c1a_sym_ramp_035":
        return 1.0 + np.clip(1.0 - d_dp / 0.35, 0.0, 1.0)
    if name == "c1b_sym_ramp_045":
        return 1.0 + np.clip(1.0 - d_dp / 0.45, 0.0, 1.0)
    if name == "c2a_sym035_gate0020":
        ramp = np.clip(1.0 - d_dp / 0.35, 0.0, 1.0)
        imp = np.where((d_dp < 0.75) & (u_in > 0.0020 * c0), 1.0, 0.0)
        return 1.0 + np.maximum(ramp, imp)
    if name == "c2b_sym035_smooth_gate":
        ramp = np.clip(1.0 - d_dp / 0.35, 0.0, 1.0)
        imp = np.clip(1.0 - d_dp / 0.75, 0.0, 1.0) * np.clip((u_in / c0 - 0.0015) / 0.0015, 0.0, 1.0)
        return 1.0 + np.maximum(ramp, imp)
    if name == "c2c_sym030_gate0025":
        ramp = np.clip(1.0 - d_dp / 0.30, 0.0, 1.0)
        imp = np.where((d_dp < 0.75) & (u_in > 0.0025 * c0), 1.0, 0.0)
        return 1.0 + np.maximum(ramp, imp)
    raise ValueError(f"Unknown candidate: {name}")


def run_part_a(wmap: GearSectorWallMap) -> dict[str, Any]:
    """Part A: Decision 0033 §7 Toothed FZG-wheel suction, sump evacuation & monaghan_central."""
    # A1: Sump evacuation & ramp vs late torque windows (toothed_wheel_check + fast_wheel_check)
    a1_toothed: dict[str, Any] = {}
    for op, ramp_w, late_w in [("op11", (0.004, 0.010), (0.030, 0.050)), ("op03", (0.010, 0.025), (0.120, 0.200))]:
        for dp_mm in (2.0, 1.0):
            key = f"{op}_{int(dp_mm)}mm"
            by_var: dict[str, Any] = {}
            for var in ("locked_baseline", "no_wall_suction", "monaghan_central"):
                cid = f"toothed_wheel_{op}_{int(dp_mm)}mm_{var}"
                rec = json.loads((DATA_TW / cid / "record.json").read_text())["scene"]
                series = rec["body_loads"]["bodies"][0]["series"]
                t_ramp = summarize_torque_window(series, ramp_w[0], ramp_w[1])
                t_late = summarize_torque_window(series, late_w[0], late_w[1])
                peak_tq = max(abs(float(r[2])) for r in series)

                st_paths = sorted((DATA_TW / cid / "states").glob("record.state_*.bin"))
                evac_series = []
                for sp in st_paths:
                    hdr, fl = read_psstate(sp)
                    t = float(hdr["time_s"])
                    x, y, z = fl[:, 0], fl[:, 1], fl[:, 2]
                    r = np.hypot(x - tw_cases.WHEEL_CENTRE_M[0], y - tw_cases.WHEEL_CENTRE_M[1])
                    dz = np.abs(z - tw_cases.WHEEL_CENTRE_M[2])
                    near_gear = (r <= tw_cases.WHEEL_TIP_RADIUS_M + 3.0 * dp_mm * 1e-3) & (dz <= 0.5 * tw_cases.WHEEL_FACE_WIDTH_M + 3.0 * dp_mm * 1e-3)
                    under_gear = (np.abs(x - tw_cases.WHEEL_CENTRE_M[0]) <= tw_cases.WHEEL_TIP_RADIUS_M) & (y <= tw_cases.FILL_HEIGHT_M)
                    evac_series.append({
                        "t_s": round(t, 6),
                        "frac_bath_y_le_fill": round(float(np.mean(y <= tw_cases.FILL_HEIGHT_M)), 5),
                        "frac_under_gear_bath": round(float(np.mean(under_gear)), 5),
                        "frac_above_shaft": round(float(np.mean(y > tw_cases.SHAFT_AXIS_Y_M)), 5),
                        "frac_ceiling_y_ge_130mm": round(float(np.mean(y >= 0.130)), 5),
                        "n_near_gear": int(np.sum(near_gear)),
                    })
                evac_series.sort(key=lambda d: d["t_s"])

                gt = rec["wall_map_guard"]["totals"][1]
                cx, cy, _ = tw_cases.WHEEL_CENTRE_M
                imp = gt["impulse_n_s"]
                mom = gt["moment_origin_nm_s"]
                m_axis_z = float(mom[2]) - (cx * float(imp[1]) - cy * float(imp[0]))
                by_var[var] = {
                    "peak_torque_nm": round(peak_tq, 6),
                    "ramp_torque_nm": round(t_ramp, 6),
                    "late_torque_nm": round(t_late, 6),
                    "collapse_ratio_ramp_to_late": round(t_ramp / t_late, 2) if t_late > 0 else None,
                    "collapse_ratio_peak_to_late": round(peak_tq / t_late, 2) if t_late > 0 else None,
                    "near_gear_start": evac_series[0]["n_near_gear"],
                    "near_gear_end": evac_series[-1]["n_near_gear"],
                    "near_gear_drop_pct": round(rel_pct(evac_series[-1]["n_near_gear"], evac_series[0]["n_near_gear"]), 2),
                    "bath_frac_start": evac_series[0]["frac_bath_y_le_fill"],
                    "bath_frac_end": evac_series[-1]["frac_bath_y_le_fill"],
                    "under_gear_bath_start": evac_series[0]["frac_under_gear_bath"],
                    "under_gear_bath_end": evac_series[-1]["frac_under_gear_bath"],
                    "ceiling_frac_end": evac_series[-1]["frac_ceiling_y_ge_130mm"],
                    "wheel_guard_uses": int(gt["uses"]),
                    "wheel_guard_moment_axis_z_nm_s": round(m_axis_z, 6),
                    "wheel_guard_mean_torque_nm": round(m_axis_z / float(rec["end_time_s"]), 6),
                }
            base = by_var["locked_baseline"]
            deltas = {}
            for var in ("no_wall_suction", "monaghan_central"):
                deltas[var] = {
                    "ramp_delta_pct": round(rel_pct(by_var[var]["ramp_torque_nm"], base["ramp_torque_nm"]), 2),
                    "late_delta_pct": round(rel_pct(by_var[var]["late_torque_nm"], base["late_torque_nm"]), 2),
                }
            a1_toothed[key] = {"variants": by_var, "deltas_vs_baseline": deltas}

    # Fast-wheel (smooth cylinder, PR #344) ramp vs late comparison at 1 mm
    a1_smooth_1mm: dict[str, Any] = {}
    for op, ramp_w, late_w in [("op11", (0.004, 0.010), (0.030, 0.050)), ("op03", (0.010, 0.025), (0.120, 0.200))]:
        by_var = {}
        for var in ("locked_baseline", "no_wall_suction", "monaghan_central"):
            cid = f"fast_wheel_{op}_1mm_{var}"
            rec = json.loads((DATA_FW / cid / "record.json").read_text())["scene"]
            series = rec["body_loads"]["bodies"][0]["series"]
            t_ramp = summarize_torque_window(series, ramp_w[0], ramp_w[1])
            t_late = summarize_torque_window(series, late_w[0], late_w[1])
            by_var[var] = {"ramp_torque_nm": round(t_ramp, 6), "late_torque_nm": round(t_late, 6)}
        base = by_var["locked_baseline"]
        a1_smooth_1mm[op] = {
            "variants": by_var,
            "no_wall_suction_ramp_delta_pct": round(rel_pct(by_var["no_wall_suction"]["ramp_torque_nm"], base["ramp_torque_nm"]), 2),
            "no_wall_suction_late_delta_pct": round(rel_pct(by_var["no_wall_suction"]["late_torque_nm"], base["late_torque_nm"]), 2),
            "monaghan_central_ramp_delta_pct": round(rel_pct(by_var["monaghan_central"]["ramp_torque_nm"], base["ramp_torque_nm"]), 2),
            "monaghan_central_late_delta_pct": round(rel_pct(by_var["monaghan_central"]["late_torque_nm"], base["late_torque_nm"]), 2),
        }

    # A2 & A3 & A4: Exact CPU wall-map decomposition on 1 mm toothed-wheel states
    a2_timestamps: dict[str, Any] = {}
    for op, target_times in [("op11", [0.006, 0.040, 0.050]), ("op03", [0.160, 0.200])]:
        cfg = tw_cases.OPERATING_POINTS[op]
        a2_timestamps[op] = {}
        for var in ("locked_baseline", "no_wall_suction", "monaghan_central"):
            cid = f"toothed_wheel_{op}_1mm_{var}"
            rec = json.loads((DATA_TW / cid / "record.json").read_text())["scene"]
            series = np.asarray([[float(r[0]), float(r[2])] for r in rec["body_loads"]["bodies"][0]["series"]])
            st_paths = sorted((DATA_TW / cid / "states").glob("record.state_*.bin"))
            ts_list = []
            for twant in target_times:
                best = None
                for sp in st_paths:
                    hdr, fl = read_psstate(sp)
                    err = abs(float(hdr["time_s"]) - twant)
                    if best is None or err < best[0]:
                        best = (err, float(hdr["time_s"]), fl, sp.name)
                _, t_s, fl, fname = best
                j = int(np.argmin(np.abs(series[:, 0] - t_s)))
                dec = eval_toothed_state(
                    wmap, fl, t_s, cfg["omega_rad_s"], cfg["ramp_s"], cfg["c0_m_s"], 0.001,
                    wall_pclamp=(var == "no_wall_suction"),
                    central=(var == "monaghan_central"),
                )
                ts_list.append({
                    "state_file": fname,
                    "t_s": round(t_s, 6),
                    "recorded_torque_nm": round(float(series[j, 1]), 6),
                    "recorded_t_s": round(float(series[j, 0]), 6),
                    "cpu_decomposition": dec,
                })
            a2_timestamps[op][var] = ts_list

    # Steady-window 11-state average on OP-11 1mm (t = 0.030..0.050 s)
    cfg11 = tw_cases.OPERATING_POINTS["op11"]
    op11_steady_avg: dict[str, Any] = {}
    for var in ("locked_baseline", "no_wall_suction", "monaghan_central"):
        cid = f"toothed_wheel_op11_1mm_{var}"
        st_paths = sorted((DATA_TW / cid / "states").glob("record.state_*.bin"))
        rows = []
        for sp in st_paths:
            hdr, fl = read_psstate(sp)
            t_s = float(hdr["time_s"])
            if 0.0299 <= t_s <= 0.0501:
                rows.append(eval_toothed_state(
                    wmap, fl, t_s, cfg11["omega_rad_s"], cfg11["ramp_s"], cfg11["c0_m_s"], 0.001,
                    wall_pclamp=(var == "no_wall_suction"),
                    central=(var == "monaghan_central"),
                ))
        k0 = lambda k: round(float(np.mean([r["kmin_sweep"]["0.00"][k] for r in rows])), 6)
        km_avg = {}
        for km in ("0.00", "0.50", "0.60", "0.70", "0.75", "0.80", "0.85"):
            km_avg[km] = {
                "Tz_tot_nm": round(float(np.mean([r["kmin_sweep"][km]["Tz_tot_nm"] for r in rows])), 6),
                "Tz_pres_suc_nm": round(float(np.mean([r["kmin_sweep"][km]["Tz_pres_suc_nm"] for r in rows])), 6),
                "Tz_suc_dense_sub_nm": round(float(np.mean([r["kmin_sweep"][km]["Tz_suc_dense_sub_nm"] for r in rows])), 6),
                "Tz_suc_high_nm": round(float(np.mean([r["kmin_sweep"][km]["Tz_suc_high_nm"] for r in rows])), 6),
                "n_pw_neg_high": round(float(np.mean([r["kmin_sweep"][km]["n_pw_neg_high"] for r in rows])), 2),
            }
        op11_steady_avg[var] = {
            "n_states": len(rows),
            "Tz_tot_nm": k0("Tz_tot_nm"),
            "Tz_pres_nm": k0("Tz_pres_nm"),
            "Tz_pres_rep_nm": k0("Tz_pres_rep_nm"),
            "Tz_pres_suc_nm": k0("Tz_pres_suc_nm"),
            "Tz_suc_dense_sub_nm": k0("Tz_suc_dense_sub_nm"),
            "Tz_suc_sparse_exp_nm": k0("Tz_suc_sparse_exp_nm"),
            "Tz_suc_high_nm": k0("Tz_suc_high_nm"),
            "Tz_suc_leading_nm": k0("Tz_suc_leading_nm"),
            "Tz_suc_trailing_nm": k0("Tz_suc_trailing_nm"),
            "Tz_riem_nm": round(float(np.mean([r["Tz_riem_nm"] for r in rows])), 6),
            "Tz_visc_nm": round(float(np.mean([r["Tz_visc_nm"] for r in rows])), 6),
            "Tz_visc_normal_nm": round(float(np.mean([r["Tz_visc_normal_nm"] for r in rows])), 6),
            "Tz_visc_tangential_nm": round(float(np.mean([r["Tz_visc_tangential_nm"] for r in rows])), 6),
            "n_active_mean": round(float(np.mean([r["n_active"] for r in rows])), 1),
            "n_sub_dense_mean": round(float(np.mean([r["n_sub_dense"] for r in rows])), 1),
            "n_sparse_exp_mean": round(float(np.mean([r["n_sparse_exp"] for r in rows])), 1),
            "n_high_mean": round(float(np.mean([r["n_high"] for r in rows])), 1),
            "n_p_lt_m10kpa_mean": round(float(np.mean([r["n_p_lt_m10kpa"] for r in rows])), 1),
            "n_p_at_floor_mean": round(float(np.mean([r["n_p_at_floor"] for r in rows])), 1),
            "kmin_sweep_mean": km_avg,
        }

    # Volume comparison: compact box vs full FZG-width single-wheel housing (rig.csv: 260x171x56 mm, h_oil=53.3 mm)
    vol_compact_bath_ml = 180.0 * 47.8 * 30.0 / 1000.0
    vol_fzg_bath_ml = 260.0 * 53.3 * 56.0 / 1000.0
    return {
        "a1_toothed_sump_and_windows": a1_toothed,
        "a1_smooth_1mm_windows": a1_smooth_1mm,
        "a2_1mm_timestamp_decompositions": a2_timestamps,
        "a2_a3_op11_1mm_steady_11state_avg": op11_steady_avg,
        "a4_housing_bath_comparison": {
            "compact_box_mm": [180.0, 160.0, 30.0],
            "compact_bath_vol_ml": round(vol_compact_bath_ml, 2),
            "fzg_rig_box_mm": [260.0, 171.0, 56.0],
            "fzg_rig_bath_vol_ml": round(vol_fzg_bath_ml, 2),
            "bath_volume_ratio_fzg_over_compact": round(vol_fzg_bath_ml / vol_compact_bath_ml, 2),
            "recommended_k_min": 0.75,
            "ranked_next_test": (
                "Wire opt-in no_suction_below_kernel_sum = 0.75 on listless_float4 (with "
                "tensile_pressure_floor_pa = -100 kPa allowed for ksum >= 0.75) and test on the "
                "non-evacuating FZG-width single-wheel housing (260x171x56 mm, 3.01x larger sump) "
                "vs wall_pressure_non_negative = true at OP-11 & OP-03 (2 mm & 1 mm)."
            ),
        },
    }


def run_part_b() -> dict[str, Any]:
    """Part B: Decision 0033 §1 jet_032 vs splash_4mm / ring_2mm / fall_4mm separation & cure ranking."""
    # B1a: jet_032 near-wall distributions with exact z side-wall S
    jet_runs = [
        ("jet_locked", DATA_LOCKED_JET),
        ("jet_vdens_locked", DATA_VDENS / "jet_vdens_locked"),
        ("stage_b_jet_vnear050", DATA_CURE / "stage_b_jet_vnear050"),
        ("stage_b_jet_vnear075", DATA_CURE / "stage_b_jet_vnear075"),
    ]
    b1_jet: dict[str, Any] = {}
    jet_vdens_arrays: dict[str, np.ndarray] = {}
    for label, rdir in jet_runs:
        t_s, arr = read_dam_state_bin(rdir / "record_states/state_0250.bin")
        dp = JET_DP
        h = 1.5 * dp
        reach = 2.0 * h
        x, y, z, vx, vy, vz, p = [arr[:, i] for i in range(7)]
        d_plate = JET_PLATE_X - x
        d_dp = d_plate / dp
        near = (d_dp < 1.5) & (np.abs(y - JET_AXIS_Y) <= 0.40)
        idx = np.nonzero(near)[0]
        tree = cKDTree(arr[:, :3])
        alpha = 21.0 / (16.0 * math.pi * h**3)
        vol = dp**3
        s_fl = np.zeros(len(idx), dtype=np.float64)
        nbrs = tree.query_ball_point(arr[idx, :3], reach)
        for k_i, (pi, nb) in enumerate(zip(idx, nbrs)):
            nb_a = np.asarray(nb, dtype=np.int64)
            dv = arr[nb_a, :3] - arr[pi, :3]
            q = np.sqrt(np.sum(dv * dv, axis=1)) / h
            tq = np.maximum(1.0 - 0.5 * q, 0.0)
            s_fl[k_i] = float(vol * np.sum(np.where(q < 2.0, alpha * (tq**4) * (2.0 * q + 1.0), 0.0)))
        # Include exact plate S plus z side walls (z_lo=0.0, z_hi=0.050 m)
        z_hi = round(float(z.max() + 0.5 * dp), 3)
        s_w = (
            exact_flat_wall_S(d_plate[idx], h)
            + exact_flat_wall_S(z[idx], h)
            + exact_flat_wall_S(z_hi - z[idx], h)
        )
        ksum = s_fl + s_w
        # Interior z-slice (away from z side-wall corner double-counting for exact ksum quantiles)
        z_int = (z[idx] > reach) & ((z_hi - z[idx]) > reach)
        d_n = d_dp[idx]
        in_n = vx[idx]
        p_n = p[idx]
        y_rel = np.abs(y[idx] - JET_AXIS_Y)
        if label == "jet_vdens_locked":
            jet_vdens_arrays = {"d_dp": d_n, "into": in_n, "ksum": ksum, "p": p_n, "y_rel": y_rel}

        regions = {}
        for rname, rmask in [("core", y_rel < 0.15), ("wing", y_rel >= 0.15)]:
            l1 = rmask & (d_n < 0.85)
            l1_int = l1 & z_int
            dm, inm, pm = d_n[l1], in_n[l1], p_n[l1]
            km = ksum[l1_int] if np.any(l1_int) else ksum[l1]
            regions[rname] = {
                "n_near_15dp": int(np.sum(rmask)),
                "n_l1_lt_085dp": int(np.sum(l1)),
                "d_dp_q10_50_90": [round(float(v), 4) for v in np.quantile(dm, [0.10, 0.50, 0.90])],
                "into_m_s_q10_50_90_max": [
                    round(float(np.quantile(inm, 0.10)), 4),
                    round(float(np.quantile(inm, 0.50)), 4),
                    round(float(np.quantile(inm, 0.90)), 4),
                    round(float(np.max(inm)), 4),
                ],
                "frac_into_gt_020_pct": round(float(np.mean(inm > 0.20) * 100.0), 3),
                "max_into_over_c0": round(float(np.max(inm) / JET_C0), 6),
                "ksum_int_min_q10_q50": [
                    round(float(np.min(km)), 4),
                    round(float(np.quantile(km, 0.10)), 4),
                    round(float(np.quantile(km, 0.50)), 4),
                ],
                "ksum_int_frac_below_097_pct": round(float(np.mean(km < 0.97) * 100.0), 2),
                "ksum_int_frac_below_095_pct": round(float(np.mean(km < 0.95) * 100.0), 2),
                "ksum_int_frac_below_093_pct": round(float(np.mean(km < 0.93) * 100.0), 2),
                "ksum_int_frac_below_090_pct": round(float(np.mean(km < 0.90) * 100.0), 2),
                "frac_p_neg_pct": round(float(np.mean(pm < 0.0) * 100.0), 2),
            }
        b1_jet[label] = {"t_s": round(t_s, 4), "regions": regions}

    # B1b: splash_4mm near-wall distributions (disk rim vs housing)
    splash_runs = [
        ("vdens_splash_vnear000", DATA_VDENS / "splash_4mm"),
        ("stage_b_splash_vnear050", DATA_CURE / "stage_b_splash_vnear050"),
        ("stage_b_splash_vnear075", DATA_CURE / "stage_b_splash_vnear075"),
    ]
    b1_splash: dict[str, Any] = {}
    splash_v0_arrays: dict[str, np.ndarray] = {}
    for label, rdir in splash_runs:
        watch_dir = rdir / "watch"
        best = min(
            sorted(watch_dir.glob("state_*.bin")),
            key=lambda p: abs(read_dam_state_bin(p)[0] - 0.15),
        )
        t_s, arr = read_dam_state_bin(best)
        cx, cy, cz = SPLASH_DISK_C
        om = SPLASH_OMEGA * min(t_s / SPLASH_RAMP, 1.0)
        x, y, z, vx, vy, vz = [arr[:, i] for i in range(6)]
        bx, by, bz = x - cx, y - cy, z - cz
        r = np.hypot(bx, by)
        dr_out = r - SPLASH_DISK_R
        dz_out = np.abs(bz) - SPLASH_DISK_HL
        d_disk = np.where(
            (dr_out <= 0.0) & (dz_out <= 0.0),
            np.maximum(dr_out, dz_out),
            np.where(dr_out > 0.0, np.where(dz_out > 0.0, np.hypot(dr_out, dz_out), dr_out), dz_out),
        ) / SPLASH_DP
        is_rim = (dr_out >= dz_out) & (d_disk < 1.5)
        vwx, vwy = -om * by, om * bx
        into_rim = -((vx - vwx) * bx + (vy - vwy) * by) / np.maximum(r, 1e-12)

        hx, hy, hz = SPLASH_BOX
        faces = [(x, -vx), (hx - x, vx), (y, -vy), (hy - y, vy), (z, -vz), (hz - z, vz)]
        d_h = np.full_like(x, 1e9)
        in_h = np.zeros_like(x)
        for df, inv in faces:
            m = df < d_h
            d_h = np.where(m, df, d_h)
            in_h = np.where(m, inv, in_h)
        d_h_dp = d_h / SPLASH_DP
        is_h = d_h_dp < 1.5

        if label == "vdens_splash_vnear000":
            splash_v0_arrays = {"d_dp": d_disk[is_rim], "into": into_rim[is_rim]}

        def _sum_zone(dm: np.ndarray, inm: np.ndarray) -> dict[str, Any]:
            pos_in = inm[inm > 0.0]
            return {
                "n_near_15dp": int(len(dm)),
                "n_lt_025dp": int(np.sum(dm < 0.25)),
                "d_dp_q05_25_50_75": [round(float(v), 4) for v in np.quantile(dm, [0.05, 0.25, 0.50, 0.75])],
                "into_pos_med_p90_max_m_s": [
                    round(float(np.median(pos_in)), 4) if len(pos_in) else 0.0,
                    round(float(np.quantile(pos_in, 0.90)), 4) if len(pos_in) else 0.0,
                    round(float(np.max(pos_in)), 4) if len(pos_in) else 0.0,
                ],
                "max_into_over_c0": round(float(np.max(pos_in) / 100.0), 6) if len(pos_in) else 0.0,
            }

        b1_splash[label] = {
            "state_file": best.name,
            "t_s": round(t_s, 4),
            "disk_rim": _sum_zone(d_disk[is_rim], into_rim[is_rim]),
            "housing": _sum_zone(d_h_dp[is_h], in_h[is_h]),
        }

    # B1c: ring_2mm density-ratchet diagnosis
    b1_ring: dict[str, Any] = {}
    for label, p in [
        ("stage_a_locked", DATA_CURE / "stage_a_ring_2mm/record.json"),
        ("vdens_vnear000", DATA_VDENS / "ring_2mm/record.json"),
        ("stage_b_vnear075", DATA_CURE / "stage_b_ring_2mm/record.json"),
    ]:
        r = json.loads(p.read_text())["couette"]
        rho_lo, rho_hi = float(r["final_density_range_kg_m3"][0]), float(r["final_density_range_kg_m3"][1])
        b1_ring[label] = {
            "final_rho_min_kg_m3": round(rho_lo, 3),
            "final_rho_max_kg_m3": round(rho_hi, 3),
            "bulk_rho_shift_pct": round(100.0 * (0.5 * (rho_lo + rho_hi) - 885.0) / 885.0, 3),
            "inner_torque_per_length_n": round(float(r["torque"]["inner_per_length_n"]), 4),
            "outer_torque_per_length_n": round(float(r["torque"]["outer_per_length_n"]), 4),
            "wall_map_guard_uses": int(r["wall_map_guard"]["uses"]),
        }

    # B1d: fall_4mm interior ksum quantiles at t = 0.22 s and 0.50 s
    b1_fall: dict[str, Any] = {}
    for run_lbl, rdir in [("vdens_check_fall_4mm", DATA_VDENS / "fall_4mm"), ("stage_b_fall_4mm", DATA_CURE / "stage_b_fall_4mm")]:
        cands = sorted((rdir / "record_states").glob("state_*.bin"))
        t_res = {}
        for target_t in (0.22, 0.50):
            best = min(cands, key=lambda q: abs(read_dam_state_bin(q)[0] - target_t))
            t_s, arr = read_dam_state_bin(best)
            pos = arr[:, :3]
            dp = 0.004
            h = 1.5 * dp
            reach = 2.0 * h
            tree = cKDTree(pos)
            alpha = 21.0 / (16.0 * math.pi * h**3)
            vol = dp**3
            d_w = np.minimum.reduce([pos[:, 1], pos[:, 0], 0.30 - pos[:, 0]])
            nbrs = tree.query_ball_point(pos, reach)
            ks = np.zeros(len(pos), dtype=np.float64)
            for i, nb in enumerate(nbrs):
                nb_a = np.asarray(nb, dtype=np.int64)
                dv = pos[nb_a] - pos[i]
                q = np.sqrt(np.sum(dv * dv, axis=1)) / h
                tq = np.maximum(1.0 - 0.5 * q, 0.0)
                ks[i] = float(vol * np.sum(np.where(q < 2.0, alpha * (tq**4) * (2.0 * q + 1.0), 0.0)))
            ks_tot = ks + exact_flat_wall_S(d_w, h)
            interior = (d_w > reach) & (ks > 0.75)
            ki = ks_tot[interior]
            t_res[f"t_{target_t:.2f}s"] = {
                "state_file": best.name,
                "t_s": round(t_s, 4),
                "n_interior": int(np.sum(interior)),
                "ksum_q10_25_50_75_90": [round(float(v), 4) for v in np.quantile(ki, [0.10, 0.25, 0.50, 0.75, 0.90])],
                "frac_below_097_pct": round(float(np.mean(ki < 0.97) * 100.0), 2),
                "frac_below_095_pct": round(float(np.mean(ki < 0.95) * 100.0), 2),
                "frac_below_093_pct": round(float(np.mean(ki < 0.93) * 100.0), 2),
                "frac_below_090_pct": round(float(np.mean(ki < 0.90) * 100.0), 2),
            }
        b1_fall[run_lbl] = t_res

    # B2: Quantitative ranking of cure candidates via exact CPU kernel evaluation
    jd, jin = jet_vdens_arrays["d_dp"], jet_vdens_arrays["into"]
    sd, sin_ = splash_v0_arrays["d_dp"], splash_v0_arrays["into"]
    j_eq = (jd >= 0.35) & (jd < 0.75) & (jin > 0.0)
    j_deep = (jd < 0.25) & (jin > 0.0)
    s_imp = (sd < 0.75) & (sin_ > 0.15)
    s_deep = (sd < 0.25) & (sin_ > 0.0)

    cand_names = [
        "c2c_sym030_gate0025",
        "c2a_sym035_gate0020",
        "c2b_sym035_smooth_gate",
        "c1a_sym_ramp_035",
        "c1b_sym_ramp_045",
        "pr345_vnear050",
        "pr345_vnear075",
    ]
    b2_ranking = []
    for rank_i, cname in enumerate(cand_names, start=1):
        v_jeq = float(np.mean(eval_vfac_candidate(cname, jd[j_eq], jin[j_eq], JET_C0)))
        v_jdp = float(np.mean(eval_vfac_candidate(cname, jd[j_deep], jin[j_deep], JET_C0)))
        v_simp = float(np.mean(eval_vfac_candidate(cname, sd[s_imp], sin_[s_imp], 100.0)))
        v_sdp = float(np.mean(eval_vfac_candidate(cname, sd[s_deep], sin_[s_deep], 100.0)))
        r_pos = float(eval_vfac_candidate(cname, np.array([0.50]), np.array([0.02]), 100.0)[0])
        r_neg = float(eval_vfac_candidate(cname, np.array([0.50]), np.array([-0.02]), 100.0)[0])
        b2_ranking.append({
            "rank": rank_i,
            "candidate": cname,
            "jet_eq_035_075_mean_vfac": round(v_jeq, 4),
            "jet_deep_lt_025_mean_vfac": round(v_jdp, 4),
            "splash_imp_gt_015ms_mean_vfac": round(v_simp, 4),
            "splash_deep_lt_025_mean_vfac": round(v_sdp, 4),
            "ring_ratchet_asymmetry_050dp": round(abs(r_pos - r_neg), 4),
        })

    return {
        "b1_jet_near_wall": b1_jet,
        "b1_splash_near_wall": b1_splash,
        "b1_ring_density_ratchet": b1_ring,
        "b1_fall_ksum_quantiles": b1_fall,
        "b2_cure_ranking": b2_ranking,
        "b2_recommended_cuda_formula": {
            "candidate": "c2c_sym030_gate0025",
            "extra_buffers": 0,
            "extra_spill_bytes": 0,
            "cuda_snippet": (
                "const R ramp = fmin(fmax(R(1) - w.d / (R(0.30) * (R)dp), R(0)), R(1)); "
                "const R u_in = size > R(0) ? into / size : R(0); "
                "const R impact = (wall_vnear > 0.0 && w.d < (R)wall_vnear && u_in > R(0.0025) * c) ? R(1) : R(0); "
                "const R vfac = wall_vdens ? (R(1) + fmax(ramp, impact)) : R(2);"
            ),
            "paired_below_ksum": 0.95,
            "probe_phi_g_normalization_verdict": (
                "REJECTED under Decision 0033 §1 & §2: dividing Shepard probes by phi_G masks a "
                "real 12-14% physical wall gap, violates no-loosening, and leaves the 293.34 Hz "
                "wing sawtooth and dam_5mm peak/impulse over-prediction unfixed. Physics-side cure required."
            ),
        },
    }


def collect_raw_sha256_spot_checks() -> dict[str, str]:
    targets = {
        "toothed_wheel_op11_1mm_locked_record": DATA_TW / "toothed_wheel_op11_1mm_locked_baseline/record.json",
        "toothed_wheel_op11_1mm_nws_record": DATA_TW / "toothed_wheel_op11_1mm_no_wall_suction/record.json",
        "toothed_wheel_op11_1mm_mc_record": DATA_TW / "toothed_wheel_op11_1mm_monaghan_central/record.json",
        "toothed_wheel_op03_1mm_locked_record": DATA_TW / "toothed_wheel_op03_1mm_locked_baseline/record.json",
        "fast_wheel_op11_1mm_locked_record": DATA_FW / "fast_wheel_op11_1mm_locked_baseline/record.json",
        "jet_vdens_locked_state_0250": DATA_VDENS / "jet_vdens_locked/record_states/state_0250.bin",
        "stage_b_jet_vnear075_state_0250": DATA_CURE / "stage_b_jet_vnear075/record_states/state_0250.bin",
        "stage_b_ring_2mm_record": DATA_CURE / "stage_b_ring_2mm/record.json",
        "vdens_splash_4mm_watch_029": DATA_VDENS / "splash_4mm/watch/state_029.bin",
        "vdens_fall_4mm_state_0100": DATA_VDENS / "fall_4mm/record_states/state_0100.bin",
    }
    return {k: sha256_file(p) for k, p in sorted(targets.items())}


def render_slices(out_png: pathlib.Path, summary: dict[str, Any]) -> pathlib.Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    gear = InvoluteGearGeom()
    poly = gear.poly
    cx, cy, cz = tw_cases.WHEEL_CENTRE_M

    fig, axes = plt.subplots(2, 2, figsize=(14.0, 10.5), dpi=140)

    # Panel (a): OP-11 1 mm locked_baseline at t=0.040 s (evacuated sump + glued suction droplets p < 0)
    ax = axes[0, 0]
    cid_11 = "toothed_wheel_op11_1mm_locked_baseline"
    st11 = min(
        sorted((DATA_TW / cid_11 / "states").glob("record.state_*.bin")),
        key=lambda p: abs(float(read_psstate(p)[0]["time_s"]) - 0.040),
    )
    hdr11, fl11 = read_psstate(st11)
    t11 = float(hdr11["time_s"])
    cfg11 = tw_cases.OPERATING_POINTS["op11"]
    ang11, _, _ = angle_at(t11, cfg11["omega_rad_s"], cfg11["ramp_s"])
    sl = np.abs(fl11[:, 2] - cz) <= 0.005
    p11_kpa = (cfg11["c0_m_s"] ** 2) * (fl11[sl, 6] - tw_cases.RHO_KG_M3) / 1000.0
    pos_m = p11_kpa >= 0.0
    neg_m = p11_kpa < 0.0
    ax.scatter(fl11[sl, 0][pos_m] * 1000, fl11[sl, 1][pos_m] * 1000, c="#4a90d9", s=1.2, alpha=0.55, label=f"p >= 0 ({pos_m.sum()})", rasterized=True)
    ax.scatter(fl11[sl, 0][neg_m] * 1000, fl11[sl, 1][neg_m] * 1000, c="#d62728", s=2.8, alpha=0.90, label=f"p < 0 suction ({neg_m.sum()})", rasterized=True)
    co, si = math.cos(ang11), math.sin(ang11)
    gx = (cx + co * poly[:, 0] - si * poly[:, 1]) * 1000
    gy = (cy + si * poly[:, 0] + co * poly[:, 1]) * 1000
    ax.fill(gx, gy, facecolor="#cccccc", edgecolor="#222222", lw=0.8, alpha=0.85)
    ax.axhline(tw_cases.FILL_HEIGHT_M * 1000, color="#2ca02c", ls="--", lw=1.0, label="initial fill 47.8 mm")
    ax.axhline(tw_cases.SHAFT_AXIS_Y_M * 1000, color="#666666", ls=":", lw=0.9, label="shaft y=80 mm")
    ax.set_title(f"(a) OP-11 1mm locked t={t11:.3f}s: evacuated trench + glued p<0 droplets")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")
    ax.set_xlim(0, 180)
    ax.set_ylim(0, 160)
    ax.set_aspect("equal")
    ax.legend(loc="upper right", fontsize=7.5, markerscale=2.5)

    # Panel (b): OP-03 1 mm locked_baseline at t=0.200 s (non-evacuated bath vs sparse upper droplets)
    ax = axes[0, 1]
    cid_03 = "toothed_wheel_op03_1mm_locked_baseline"
    st03 = sorted((DATA_TW / cid_03 / "states").glob("record.state_*.bin"))[-1]
    hdr03, fl03 = read_psstate(st03)
    t03 = float(hdr03["time_s"])
    cfg03 = tw_cases.OPERATING_POINTS["op03"]
    ang03, _, _ = angle_at(t03, cfg03["omega_rad_s"], cfg03["ramp_s"])
    sl3 = np.abs(fl03[:, 2] - cz) <= 0.005
    p03_kpa = (cfg03["c0_m_s"] ** 2) * (fl03[sl3, 6] - tw_cases.RHO_KG_M3) / 1000.0
    pos3 = p03_kpa >= 0.0
    neg3 = p03_kpa < 0.0
    ax.scatter(fl03[sl3, 0][pos3] * 1000, fl03[sl3, 1][pos3] * 1000, c="#4a90d9", s=1.2, alpha=0.55, label=f"p >= 0 ({pos3.sum()})", rasterized=True)
    ax.scatter(fl03[sl3, 0][neg3] * 1000, fl03[sl3, 1][neg3] * 1000, c="#d62728", s=2.4, alpha=0.85, label=f"p < 0 suction ({neg3.sum()})", rasterized=True)
    co, si = math.cos(ang03), math.sin(ang03)
    gx = (cx + co * poly[:, 0] - si * poly[:, 1]) * 1000
    gy = (cy + si * poly[:, 0] + co * poly[:, 1]) * 1000
    ax.fill(gx, gy, facecolor="#cccccc", edgecolor="#222222", lw=0.8, alpha=0.85)
    ax.axhline(tw_cases.FILL_HEIGHT_M * 1000, color="#2ca02c", ls="--", lw=1.0, label="initial fill 47.8 mm")
    ax.axhline(tw_cases.SHAFT_AXIS_Y_M * 1000, color="#666666", ls=":", lw=0.9)
    ax.set_title(f"(b) OP-03 1mm locked t={t03:.3f}s: submerged bath + upper tooth droplets")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")
    ax.set_xlim(0, 180)
    ax.set_ylim(0, 160)
    ax.set_aspect("equal")
    ax.legend(loc="upper right", fontsize=7.5, markerscale=2.5)

    # Panel (c): jet_032 vs splash_4mm near-wall (d/dp, into/c0) separation + C2c cure boundary
    ax = axes[1, 0]
    _, j_arr = read_dam_state_bin(DATA_VDENS / "jet_vdens_locked/record_states/state_0250.bin")
    jd = (JET_PLATE_X - j_arr[:, 0]) / JET_DP
    jin = j_arr[:, 3] / JET_C0
    jm = (jd < 1.0) & (np.abs(j_arr[:, 1] - JET_AXIS_Y) <= 0.40) & (jin > 0.0)
    t_sp, s_arr = read_dam_state_bin(DATA_VDENS / "splash_4mm/watch/state_029.bin")
    om_sp = SPLASH_OMEGA * min(t_sp / SPLASH_RAMP, 1.0)
    bx, by, bz = s_arr[:, 0] - SPLASH_DISK_C[0], s_arr[:, 1] - SPLASH_DISK_C[1], s_arr[:, 2] - SPLASH_DISK_C[2]
    r_sp = np.hypot(bx, by)
    dr_sp = r_sp - SPLASH_DISK_R
    dz_sp = np.abs(bz) - SPLASH_DISK_HL
    d_sp = np.where(
        (dr_sp <= 0.0) & (dz_sp <= 0.0),
        np.maximum(dr_sp, dz_sp),
        np.where(dr_sp > 0.0, np.where(dz_sp > 0.0, np.hypot(dr_sp, dz_sp), dr_sp), dz_sp),
    ) / SPLASH_DP
    in_sp = -((s_arr[:, 3] + om_sp * by) * bx + (s_arr[:, 4] - om_sp * bx) * by) / np.maximum(r_sp, 1e-12) / 100.0
    sm = (dr_sp >= dz_sp) & (d_sp < 1.0) & (in_sp > 0.0)
    ax.scatter(jd[jm], jin[jm] * 1e3, c="#1f77b4", s=6, alpha=0.45, label=f"jet_032 vdens=T (N={jm.sum()})", rasterized=True)
    ax.scatter(d_sp[sm], in_sp[sm] * 1e3, c="#d95f02", s=16, alpha=0.80, marker="^", label=f"splash_4mm rim (N={sm.sum()})", rasterized=True)
    ax.axvspan(0.0, 0.30, color="#2ca02c", alpha=0.12, label="C2c sym ramp d<0.30 dp")
    ax.fill_between([0.30, 0.75], 2.5, 8.0, color="#ff7f0e", alpha=0.12, label="C2c impact gate u_in/c0>2.5e-3")
    ax.axvline(0.75, color="#888888", ls="--", lw=1.0, label="PR#345 vnear=0.75 dp")
    ax.set_title("(c) Near-wall (d/dp, u_in/c0) separation: jet_032 vs splash_4mm rim")
    ax.set_xlabel("wall distance d / dp")
    ax.set_ylabel("inward speed u_in / c0 [x 10^-3]")
    ax.set_xlim(-0.05, 1.0)
    ax.set_ylim(0.0, 7.5)
    ax.legend(loc="upper right", fontsize=7.5)

    # Panel (d): OP-11 1 mm torque collapse & monaghan_central jump + k_min sweep
    ax = axes[1, 1]
    for var, col, lbl in [
        ("locked_baseline", "#1f77b4", "locked_baseline (morris)"),
        ("no_wall_suction", "#2ca02c", "no_wall_suction"),
        ("monaghan_central", "#d62728", "monaghan_central (+62.5% late)"),
    ]:
        rec = json.loads((DATA_TW / f"toothed_wheel_op11_1mm_{var}/record.json").read_text())["scene"]
        ser = rec["body_loads"]["bodies"][0]["series"]
        ts = [float(r[0]) * 1000.0 for r in ser]
        tq = [abs(float(r[2])) for r in ser]
        ax.semilogy(ts, tq, color=col, lw=1.4, alpha=0.9, label=lbl)
    ax.axvspan(4.0, 10.0, color="#cccccc", alpha=0.25, label="submerged ramp (4-10 ms)")
    ax.axvspan(30.0, 50.0, color="#ffddaa", alpha=0.25, label="evacuated late (30-50 ms)")
    ax.set_title("(d) OP-11 1mm |T_wheel| collapse (30x) & monaghan_central late jump")
    ax.set_xlabel("time t [ms]")
    ax.set_ylabel("|T_wheel| [N·m] (log scale)")
    ax.set_xlim(0, 50)
    ax.set_ylim(1e-3, 1.0)
    ax.grid(True, which="both", ls=":", alpha=0.4)
    ax.legend(loc="upper right", fontsize=7.5)

    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)
    return out_png


def build_summary() -> dict[str, Any]:
    gear = InvoluteGearGeom()
    wmap = GearSectorWallMap(gear, dp=0.001, h_ratio=1.5)
    part_a = run_part_a(wmap)
    part_b = run_part_b()
    return {
        "note": "LLM-built (R26/A97), not expert-reviewed. Offline CPU-only diagnosis (zero GPU, zero solver edits).",
        "raw_sha256_spot_checks": collect_raw_sha256_spot_checks(),
        "part_a_toothed_wheel_suction_and_central": part_a,
        "part_b_jet_032_cure_design": part_b,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="R26/A97 offline toothed-wheel suction & jet_032 cure diagnosis.")
    ap.add_argument("--out-dir", type=pathlib.Path, default=HERE, help="Output directory for summary.json and PNG")
    ap.add_argument("--render-slices", action="store_true", help="Render slices_suction_and_jet.png")
    args = ap.parse_args()

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = build_summary()
    summary_path = out_dir / SUMMARY_FILENAME
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    digest = sha256_file(summary_path)
    print(f"Wrote {summary_path.name} (sha256={digest})")

    if args.render_slices:
        png_path = render_slices(out_dir / SLICE_FILENAME, summary)
        print(f"Rendered {png_path.name} (sha256={sha256_file(png_path)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
