#!/usr/bin/env python3
"""Diagnostic analysis for M1-118 central viscosity splash_4mm torque +13.2% and film end-of-run cause.

LLM-built (R26/A83). Reads archived central_set runs and controlled film dt ablation runs,
reproduces summary.json deterministically, and renders inline 2D particle slice comparisons.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
from typing import Any

import numpy as np

DEFAULT_CENTRAL_SET = pathlib.Path(
    "/work/particlesimulation-data/validation/runs/M1-118/central_set/run1"
)
DEFAULT_ABLATION = pathlib.Path(
    "/work/particlesimulation-data/validation/runs/M1-118/central_torque_cause/run1"
)
DEFAULT_OUT_DIR = pathlib.Path(__file__).resolve().parent

# Exact disk & fluid parameters for splash_4mm (from archived case JSONs)
SPLASH_DISK_CENTRE = (0.134, 0.1364, 0.052)
SPLASH_DISK_R = 0.0805
SPLASH_DISK_HL = 0.0125
SPLASH_DP = 0.004
SPLASH_RHO0 = 885.0
SPLASH_MU = 0.103545
SPLASH_C0 = 100.0
SPLASH_OMEGA_MAX = 104.71975511965977
SPLASH_RAMP_S = 0.10
SPLASH_BATH_Y0 = 0.076

# Film geometry
FILM_R = 0.08
FILM_G = 9.81
FILM_SCATTER_FACTOR = 1.12


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_watch_state(path: pathlib.Path) -> tuple[float, np.ndarray]:
    """Load watch/state_*.bin -> (time_s, array[N, 7] of x,y,z,vx,vy,vz,p)."""
    raw = path.read_bytes()
    n, t = np.frombuffer(raw, "<f8", 2)
    arr = np.frombuffer(raw, "<f4", offset=16).reshape(int(n), 7)
    return float(t), arr


def pick_watch_state(watch_dir: pathlib.Path, target_s: float) -> tuple[pathlib.Path, float]:
    best_p: pathlib.Path | None = None
    best_t = 0.0
    best_err = float("inf")
    for p in sorted(watch_dir.glob("state_*.bin")):
        if p.stem == "state_999":
            continue
        with p.open("rb") as fh:
            _, t = np.frombuffer(fh.read(16), "<f8", 2)
        err = abs(float(t) - target_s)
        if err < best_err:
            best_err = err
            best_p = p
            best_t = float(t)
    if best_p is None:
        raise FileNotFoundError(f"No state_*.bin in {watch_dir}")
    return best_p, best_t


def welch_ratio_ci(
    a: np.ndarray, b: np.ndarray, alpha: float = 0.05
) -> dict[str, float]:
    """Compute (mean(b)/mean(a) - 1) and Welch 95% CI using t-distribution (df floored)."""
    ma, mb = float(a.mean()), float(b.mean())
    va = float(a.var(ddof=1)) if len(a) > 1 else 0.0
    vb = float(b.var(ddof=1)) if len(b) > 1 else 0.0
    na, nb = len(a), len(b)
    diff = mb - ma
    se = math.sqrt(va / na + vb / nb)
    if se > 0.0:
        num = (va / na + vb / nb) ** 2
        den = ((va / na) ** 2) / max(na - 1, 1) + ((vb / nb) ** 2) / max(nb - 1, 1)
        df = max(1, int(math.floor(num / den)))
    else:
        df = max(1, na + nb - 2)
    # Exact two-sided t_0.975 quantiles for small integer df (no scipy dependency)
    t_table = {
        1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706,
        6: 2.4469, 7: 2.3646, 8: 2.3060, 9: 2.2622, 10: 2.2281,
        11: 2.2010, 12: 2.1788,
    }
    t_crit = t_table.get(df, 1.96) if abs(alpha - 0.05) < 1e-9 else 1.96
    rel = diff / ma
    half = t_crit * se / ma
    return {
        "without_mean": ma,
        "without_std": math.sqrt(va),
        "without_cv_pct": (math.sqrt(va) / ma * 100.0) if ma else 0.0,
        "with_mean": mb,
        "with_std": math.sqrt(vb),
        "with_cv_pct": (math.sqrt(vb) / mb * 100.0) if mb else 0.0,
        "rel_pct": rel * 100.0,
        "ci95_low_pct": (rel - half) * 100.0,
        "ci95_high_pct": (rel + half) * 100.0,
        "df": df,
    }


def _radial_wendland_c2(q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Exact integrals from 0 to q of -W' q^2 (v1) and -W' q (v2) for Wendland C2 (h=1, alpha=1)."""
    qc = np.clip(q, 0.0, 2.0)
    q2 = qc * qc
    q3 = q2 * qc
    v1 = q2 * q2 * (1.25 + qc * (-1.5 + qc * (0.625 - qc * 5.0 / 56.0)))
    v2 = q3 * (5.0 / 3.0 + qc * (-1.875 + qc * (0.75 - qc * 5.0 / 48.0)))
    return v1, v2


def _make_rays(n_mu: int = 48, n_phi: int = 48) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    mu, w_mu = np.polynomial.legendre.leggauss(n_mu)
    phi = (np.arange(n_phi) + 0.5) * (2.0 * np.pi / n_phi)
    w_phi = 2.0 * np.pi / n_phi
    MU, PHI = np.meshgrid(mu, phi, indexing="ij")
    W = np.broadcast_to(w_mu[:, None] * w_phi, MU.shape).ravel()
    s = np.sqrt(np.maximum(1.0 - MU * MU, 0.0))
    return (s * np.cos(PHI)).ravel(), (s * np.sin(PHI)).ravel(), MU.ravel(), W


def compute_flat_wall_anisotropy(
    dp: float = SPLASH_DP,
    h_ratio: float = 1.5,
    d_over_dp_list: tuple[float, ...] = (0.10, 0.25, 0.35, 0.50, 0.75, 1.00, 1.50, 2.00, 2.50),
) -> list[dict[str, float]]:
    """Compute exact flat-wall L, K_tt, K_nn, 5*K_tt/L, 5*K_nn/L, and dp/2 linear-interp bias."""
    h = h_ratio * dp
    reach = 2.0 * h
    alpha = 21.0 / (16.0 * np.pi * h**3)
    cl = alpha * h
    ex, _, ez, W = _make_rays(64, 64)

    def eval_at(d: float) -> tuple[float, float, float]:
        neg = ez < -1e-14
        pos = ez > 1e-14
        a = np.where(neg, np.maximum(0.0, -d / np.where(neg, ez, -1.0)), 0.0)
        b = np.where(
            pos,
            np.minimum(reach, np.maximum(0.0, -d / np.where(pos, ez, 1.0))),
            np.where(neg | (d <= 0.0), reach, -1.0),
        )
        ok = b > a
        if not ok.any():
            return 0.0, 0.0, 0.0
        _, u2 = _radial_wendland_c2(a[ok] / h)
        _, v2 = _radial_wendland_c2(b[ok] / h)
        dv = W[ok] * (v2 - u2)
        L = float(cl * dv.sum())
        Ktt = float(cl * (dv * ex[ok] ** 2).sum())
        Knn = float(cl * (dv * ez[ok] ** 2).sum())
        return L, Ktt, Knn

    rows: list[dict[str, float]] = []
    for d_dp in d_over_dp_list:
        d = d_dp * dp
        L, Ktt, Knn = eval_at(d)
        idx = math.floor(d_dp * 2.0)
        frac = d_dp * 2.0 - idx
        L0, Ktt0, Knn0 = eval_at(idx * 0.5 * dp)
        L1, Ktt1, Knn1 = eval_at((idx + 1) * 0.5 * dp)
        L_lin = (1.0 - frac) * L0 + frac * L1
        Ktt_lin = (1.0 - frac) * Ktt0 + frac * Ktt1
        rows.append(
            {
                "d_over_dp": float(d_dp),
                "L": L,
                "five_Ktt_over_L": (5.0 * Ktt / L) if L > 0 else 0.0,
                "five_Knn_over_L": (5.0 * Knn / L) if L > 0 else 0.0,
                "Knn_over_Ktt": (Knn / Ktt) if Ktt > 0 else 0.0,
                "L_grid_lin_over_exact": (L_lin / L) if L > 0 else 1.0,
                "Ktt_grid_lin_over_exact": (Ktt_lin / Ktt) if Ktt > 0 else 1.0,
            }
        )
    return rows


class CylinderWallMap:
    """Axisymmetric cylinder exact ray integrator and dp/2 bilinear grid (matches wall_map.rs)."""

    def __init__(
        self,
        radius: float = SPLASH_DISK_R,
        half_length: float = SPLASH_DISK_HL,
        dp: float = SPLASH_DP,
        h_ratio: float = 1.5,
    ) -> None:
        self.R = radius
        self.HL = half_length
        self.dp = dp
        self.step = dp / 2.0
        self.h = h_ratio * dp
        self.reach = 2.0 * self.h
        self.alpha = 21.0 / (16.0 * np.pi * self.h**3)
        self.cg = self.alpha * self.h * self.h
        self.cl = self.alpha * self.h
        self.ex, self.ey, self.ez, self.W = _make_rays(48, 48)
        self.aa = self.ex * self.ex + self.ey * self.ey
        self.r_grid = np.arange(0.0, self.R + self.reach + 2.0 * self.step, self.step)
        self.z_grid = np.arange(0.0, self.HL + self.reach + 2.0 * self.step, self.step)
        self.grid = np.zeros((len(self.r_grid), len(self.z_grid), 4), dtype=np.float64)
        for ir, rv in enumerate(self.r_grid):
            for iz, zv in enumerate(self.z_grid):
                if (
                    max(rv - self.R, 0.0) ** 2 + max(zv - self.HL, 0.0) ** 2
                    <= (self.reach + 2.0 * self.step) ** 2
                ):
                    self.grid[ir, iz] = self.eval_point(float(rv), float(zv))

    def eval_point(self, px: float, pz: float) -> tuple[float, float, float, float]:
        ex, ey, ez, W, aa = self.ex, self.ey, self.ez, self.W, self.aa
        a = np.zeros_like(ex)
        b = np.full_like(ex, self.reach)
        nz = np.abs(ez) >= 1e-14
        ez_safe = np.where(nz, ez, 1.0)
        s1 = np.where(nz, (-self.HL - pz) / ez_safe, 0.0)
        s2 = np.where(nz, (self.HL - pz) / ez_safe, 0.0)
        a = np.where(nz, np.maximum(a, np.minimum(s1, s2)), a)
        b = np.where(
            nz,
            np.minimum(b, np.maximum(s1, s2)),
            np.where((pz < -self.HL) | (pz > self.HL), -1.0, b),
        )
        bb = ex * px
        cc = px * px - self.R * self.R
        disc = bb * bb - aa * cc
        has_r = aa >= 1e-28
        aa_safe = np.where(has_r, aa, 1.0)
        sq = np.sqrt(np.maximum(disc, 0.0))
        a = np.where(has_r & (disc > 0.0), np.maximum(a, (-bb - sq) / aa_safe), a)
        b = np.where(
            has_r & (disc > 0.0),
            np.minimum(b, (-bb + sq) / aa_safe),
            np.where(has_r, -1.0, np.where(cc > 0.0, -1.0, b)),
        )
        ok = b > a
        if not ok.any():
            return 0.0, 0.0, 0.0, 0.0
        u1, u2 = _radial_wendland_c2(a[ok] / self.h)
        v1, v2 = _radial_wendland_c2(b[ok] / self.h)
        w1 = W[ok] * (v1 - u1)
        w2 = W[ok] * (v2 - u2)
        return (
            float(self.cl * w2.sum()),
            float(self.cg * (w1 * ex[ok]).sum()),
            float(self.cg * (w1 * ez[ok]).sum()),
            float(self.cl * (w2 * ey[ok] * ey[ok]).sum()),
        )

    def eval_exact_arrays(
        self, r_arr: np.ndarray, az_arr: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        n = len(r_arr)
        out = np.zeros((n, 4), dtype=np.float64)
        for i in range(n):
            out[i] = self.eval_point(float(r_arr[i]), float(az_arr[i]))
        return out[:, 0], out[:, 1], out[:, 2], out[:, 3]

    def eval_grid_arrays(
        self, r_arr: np.ndarray, az_arr: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        fr = np.clip(r_arr / self.step, 0.0, len(self.r_grid) - 1.0001)
        fz = np.clip(az_arr / self.step, 0.0, len(self.z_grid) - 1.0001)
        ir = fr.astype(int)
        iz = fz.astype(int)
        dr = (fr - ir)[:, None]
        dz = (fz - iz)[:, None]
        val = (
            (1.0 - dr) * (1.0 - dz) * self.grid[ir, iz]
            + dr * (1.0 - dz) * self.grid[ir + 1, iz]
            + (1.0 - dr) * dz * self.grid[ir, iz + 1]
            + dr * dz * self.grid[ir + 1, iz + 1]
        )
        return val[:, 0], val[:, 1], val[:, 2], val[:, 3]


def evaluate_viscous_torque_on_state(
    wall_map: CylinderWallMap,
    t: float,
    arr: np.ndarray,
    use_grid: bool = True,
) -> dict[str, float]:
    """Evaluate Morris and Monaghan-Central disk viscous torque on a single particle state."""
    cx, cy, cz = SPLASH_DISK_CENTRE
    R, HL = wall_map.R, wall_map.HL
    mass = SPLASH_RHO0 * wall_map.dp**3
    omega = SPLASH_OMEGA_MAX * min(t / SPLASH_RAMP_S, 1.0)

    x, y, z, vx, vy, vz, p = arr.T.astype(np.float64)
    dx, dy, dz = x - cx, y - cy, z - cz
    r = np.hypot(dx, dy)
    az = np.abs(dz)
    dr_out = np.maximum(r - R, 0.0)
    dz_out = np.maximum(az - HL, 0.0)
    dist = np.hypot(dr_out, dz_out)
    near = dist < (wall_map.reach + (wall_map.step if use_grid else 0.0))

    r_n, az_n = r[near], az[near]
    inv_r = 1.0 / np.maximum(r_n, 1e-12)
    vt = (-dy[near] * vx[near] + dx[near] * vy[near]) * inv_r - omega * r_n
    rho_n = SPLASH_RHO0 + p[near] / (SPLASH_C0**2)
    k = 4.0 * SPLASH_MU / rho_n

    if use_grid:
        L, Gr, Gz, Ktt = wall_map.eval_grid_arrays(r_n, az_n)
    else:
        L, Gr, Gz, Ktt = wall_map.eval_exact_arrays(r_n, az_n)

    Gmag = np.hypot(Gr, Gz)
    d_in = np.minimum(np.maximum(r_n - R, az_n - HL), 0.0)
    d_signed = dist[near] + d_in
    r_surf = r_n + np.where(Gmag > 1e-12, d_signed * Gr / np.maximum(Gmag, 1e-12), 0.0)

    # Opposing torques on the disk (positive opposes +omega)
    T_m_slip = mass * r_surf * (-k * L * vt)
    T_m_rot = mass * r_surf * (k * omega * Gr)
    T_m = T_m_slip + T_m_rot
    # Intermediate step: Morris slip with particle arm r_n (isolates moment-arm shift)
    T_m_slip_arm_p = mass * r_n * (-k * L * vt)
    # Central: -5 * k * K_tt * vt with particle arm r_n
    T_c = mass * r_n * (-5.0 * k * Ktt * vt)

    is_rim = (az_n <= HL) & (r_n >= R - wall_map.dp)
    is_end = (az_n > HL) & (r_n <= R)
    is_edge = (~is_rim) & (~is_end)

    return {
        "T_morris": float(T_m.sum()),
        "T_morris_slip": float(T_m_slip.sum()),
        "T_morris_rot": float(T_m_rot.sum()),
        "T_morris_slip_arm_particle": float(T_m_slip_arm_p.sum()),
        "T_central": float(T_c.sum()),
        "rim_morris": float(T_m[is_rim].sum()),
        "rim_central": float(T_c[is_rim].sum()),
        "end_morris": float(T_m[is_end].sum()),
        "end_central": float(T_c[is_end].sum()),
        "edge_morris": float(T_m[is_edge].sum()),
        "edge_central": float(T_c[is_edge].sum()),
    }


def flow_metrics_on_state(t: float, arr: np.ndarray) -> dict[str, float]:
    """Compute wetted-rim, film-thickness, bath-level, clump, and velocity-gradient metrics."""
    cx, cy, cz = SPLASH_DISK_CENTRE
    R, HL, dp = SPLASH_DISK_R, SPLASH_DISK_HL, SPLASH_DP
    reach = 3.0 * dp  # 2h = 12 mm
    omega = SPLASH_OMEGA_MAX * min(t / SPLASH_RAMP_S, 1.0)

    x, y, z, vx, vy, vz, p = arr.T.astype(np.float64)
    dx, dy, dz = x - cx, y - cy, z - cz
    r = np.hypot(dx, dy)
    az = np.abs(dz)
    dist = np.hypot(np.maximum(r - R, 0.0), np.maximum(az - HL, 0.0))

    near = dist < reach
    near_rim = (az <= HL) & (r >= R - dp) & (r < R + reach)
    near_rim_1dp = (az <= HL) & (r >= R - dp) & (r < R + dp)
    near_end = (az > HL) & (az < HL + reach) & (r <= R)
    near_edge = near & (~near_rim) & (~near_end)

    theta_rim = np.arctan2(dy[near_rim], dx[near_rim])
    ang_cover = float((np.histogram(theta_rim, bins=36, range=(-np.pi, np.pi))[0] > 0).mean())

    above_rim = (az <= HL) & (r >= R - dp) & (r < R + 0.03) & (y > SPLASH_BATH_Y0)
    above_near_rim = near_rim & (y > SPLASH_BATH_Y0)
    if above_rim.any():
        th_ab = np.arctan2(dy[above_rim], dx[above_rim])
        r_ab = r[above_rim] - R
        bidx = np.clip(np.floor((th_ab + np.pi) / (2.0 * np.pi) * 36).astype(int), 0, 35)
        max_th = [float(r_ab[bidx == b].max()) for b in range(36) if (bidx == b).any()]
        rim_film_thick_mm = float(np.mean(max_th) * 1e3)
    else:
        rim_film_thick_mm = 0.0

    inv_r = 1.0 / np.maximum(r[near_rim], 1e-12)
    tx, ty = -dy[near_rim] * inv_r, dx[near_rim] * inv_r
    vt_rim = vx[near_rim] * tx + vy[near_rim] * ty
    vn_rim = vx[near_rim] * (dx[near_rim] * inv_r) + vy[near_rim] * (dy[near_rim] * inv_r)
    v_wall = omega * R
    mean_slip_rim = float((v_wall - vt_rim).mean()) if len(vt_rim) else 0.0

    # Tangential velocity gradient dv_t/dr across first 2 dp on rim (inner [0, 0.75dp] vs outer [0.75, 1.5dp])
    d_rim = r[near_rim] - R
    inner_m = (d_rim >= 0.0) & (d_rim < 0.75 * dp)
    outer_m = (d_rim >= 0.75 * dp) & (d_rim < 1.5 * dp)
    vt_inner = float(vt_rim[inner_m].mean()) if inner_m.any() else 0.0
    vt_outer = float(vt_rim[outer_m].mean()) if outer_m.any() else 0.0
    grad_wall_s_inv = (v_wall - vt_inner) / (0.5 * dp) if inner_m.any() else 0.0

    # Bath surface level & spread (left bath x < 0.05 m, y < 0.12 m)
    left_bath = (x < 0.05) & (y < 0.12)
    bath_y_p95_mm = float(np.percentile(y[left_bath], 95) * 1e3) if left_bath.any() else 0.0
    bath_y_std_mm = float(np.std(y[left_bath]) * 1e3) if left_bath.any() else 0.0

    # Clumps near disk: particles very close to surface (d < 0.25 dp) or high speed/pressure
    close_clump_count = int((dist[near] < 0.25 * dp).sum())
    airborne_high_count = int((y > 0.14).sum())

    return {
        "t_s": float(t),
        "near_total": int(near.sum()),
        "near_rim": int(near_rim.sum()),
        "near_rim_1dp": int(near_rim_1dp.sum()),
        "near_end": int(near_end.sum()),
        "near_edge": int(near_edge.sum()),
        "above_near_rim": int(above_near_rim.sum()),
        "rim_angular_cover": ang_cover,
        "rim_film_thick_mm": rim_film_thick_mm,
        "v_wall_m_s": float(v_wall),
        "mean_vt_rim_m_s": float(vt_rim.mean()) if len(vt_rim) else 0.0,
        "mean_slip_rim_m_s": mean_slip_rim,
        "mean_abs_vn_rim_m_s": float(np.abs(vn_rim).mean()) if len(vn_rim) else 0.0,
        "vt_inner_0p75dp_m_s": vt_inner,
        "vt_outer_1p5dp_m_s": vt_outer,
        "wall_shear_rate_s_inv": float(grad_wall_s_inv),
        "bath_y_p95_mm": bath_y_p95_mm,
        "bath_y_std_mm": bath_y_std_mm,
        "close_to_wall_lt_0p25dp": close_clump_count,
        "airborne_y_gt_140mm": airborne_high_count,
    }


def analyse_splash(central_set_dir: pathlib.Path) -> dict[str, Any]:
    """Part 1: full splash_4mm torque history, spike audit, flow field, and formula/feedback split."""
    windows = [
        ("ramp_005_100", 0.005, 0.100),
        ("steady_100_150", 0.100, 0.151),
        ("bin_005_020", 0.005, 0.020),
        ("bin_020_050", 0.020, 0.050),
        ("bin_050_080", 0.050, 0.080),
        ("bin_080_100", 0.080, 0.100),
        ("bin_100_110", 0.100, 0.110),
        ("bin_110_120", 0.110, 0.120),
        ("bin_120_130", 0.120, 0.130),
        ("bin_130_140", 0.130, 0.140),
        ("bin_140_150", 0.140, 0.151),
    ]
    series_data: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {"without": [], "with": []}
    per_run: dict[str, list[dict[str, Any]]] = {"without": [], "with": []}
    spike_audit: list[dict[str, Any]] = []

    for kind in ("without", "with"):
        for i in range(1, 7):
            run_dir = central_set_dir / f"splash_4mm_{kind}_{i}"
            rec = json.loads((run_dir / "record.json").read_text())["scene"]
            disk = [b for b in rec["body_loads"]["bodies"] if b["label"] == "disk"][0]
            t = np.array([r[0] for r in disk["series"]], dtype=np.float64)
            mz = np.array([-r[2] for r in disk["series"]], dtype=np.float64)
            series_data[kind].append((t, mz))

            m_steady = t >= 0.10
            m_no_spike = m_steady & (np.abs(t - 0.12748636363636365) > 1e-4)
            wmg_disk = rec["wall_map_guard"]["totals"][1]
            circ = rec["circulation"]

            per_run[kind].append(
                {
                    "run": f"splash_4mm_{kind}_{i}",
                    "ramp_mean_nm": float(mz[(t >= 0.005) & (t < 0.10)].mean()),
                    "steady_mean_nm": float(mz[m_steady].mean()),
                    "steady_excl_spike_nm": float(mz[m_no_spike].mean()),
                    "max_speed_m_s": float(rec["max_speed_m_s"]),
                    "guard_uses_disk": int(wmg_disk["uses"]),
                    "guard_mz_impulse_nm_s": float(wmg_disk["moment_origin_nm_s"][2]),
                    "guard_energy_j": float(wmg_disk["energy_j"]),
                    "window_collected_ml": float(circ["counted_m3"] * 1e6),
                    "outside_bath_end_ml": float(circ["outside_the_bath_at_end_m3"] * 1e6),
                }
            )
            if kind == "without":
                row = min(disk["series"], key=lambda r: abs(r[0] - 0.12748636363636365))
                spike_audit.append(
                    {
                        "run": f"splash_4mm_without_{i}",
                        "t_s": float(row[0]),
                        "force_n": [float(v) for v in row[1]],
                        "force_mag_n": float(np.linalg.norm(row[1])),
                        "torque_nm": float(-row[2]),
                        "steady_all_nm": float(mz[m_steady].mean()),
                        "steady_excl_spike_nm": float(mz[m_no_spike].mean()),
                    }
                )

    window_stats: dict[str, Any] = {}
    for label, a, b in windows:
        wa = np.array([mz[(t >= a) & (t < b)].mean() for t, mz in series_data["without"]])
        wb = np.array([mz[(t >= a) & (t < b)].mean() for t, mz in series_data["with"]])
        window_stats[label] = welch_ratio_ci(wa, wb)

    steady_no_spike_w = np.array([r["steady_excl_spike_nm"] for r in per_run["without"]])
    steady_no_spike_c = np.array([r["steady_excl_spike_nm"] for r in per_run["with"]])
    window_stats["steady_excl_012749_spike"] = welch_ratio_ci(
        steady_no_spike_w, steady_no_spike_c
    )

    # Flow-field averages across all 6 memory orders at 0.05, 0.10, 0.15 s
    flow_by_time: dict[str, Any] = {}
    for target_t in (0.05, 0.10, 0.15):
        key = f"t_{target_t:.2f}s"
        flow_by_time[key] = {}
        for kind in ("without", "with"):
            rows = []
            for i in range(1, 7):
                wdir = central_set_dir / f"splash_4mm_{kind}_{i}/watch"
                p, _ = pick_watch_state(wdir, target_t)
                t_s, arr = load_watch_state(p)
                rows.append(flow_metrics_on_state(t_s, arr))
            avg: dict[str, float] = {}
            for k in rows[0]:
                vals = np.array([r[k] for r in rows], dtype=np.float64)
                avg[k] = float(vals.mean())
            flow_by_time[key][kind] = avg

    # Direct formula vs flow-feedback decomposition on archived 0.15 s states (without_1 & with_1)
    wall_map = CylinderWallMap()
    p_wo, _ = pick_watch_state(central_set_dir / "splash_4mm_without_1/watch", 0.15)
    t_wo, arr_wo = load_watch_state(p_wo)
    p_wi, _ = pick_watch_state(central_set_dir / "splash_4mm_with_1/watch", 0.15)
    t_wi, arr_wi = load_watch_state(p_wi)

    rec_wo = json.loads((central_set_dir / "splash_4mm_without_1/record.json").read_text())["scene"]
    rec_wi = json.loads((central_set_dir / "splash_4mm_with_1/record.json").read_text())["scene"]
    rec_T_wo = -min(
        [b for b in rec_wo["body_loads"]["bodies"] if b["label"] == "disk"][0]["series"],
        key=lambda r: abs(r[0] - t_wo),
    )[2]
    rec_T_wi = -min(
        [b for b in rec_wi["body_loads"]["bodies"] if b["label"] == "disk"][0]["series"],
        key=lambda r: abs(r[0] - t_wi),
    )[2]

    grid_wo = evaluate_viscous_torque_on_state(wall_map, t_wo, arr_wo, use_grid=True)
    grid_wi = evaluate_viscous_torque_on_state(wall_map, t_wi, arr_wi, use_grid=True)
    exact_wo = evaluate_viscous_torque_on_state(wall_map, t_wo, arr_wo, use_grid=False)
    exact_wi = evaluate_viscous_torque_on_state(wall_map, t_wi, arr_wi, use_grid=False)

    base = grid_wo["T_morris"]
    # Four-term exact breakdown of direct formula shift on state_without:
    # 1. Missing angular momentum (-T_morris_rot)
    # 2. Moment arm shift (particle arm vs wall surface arm)
    # 3. Exact-ray 5*K_tt vs L excess on under-resolved first layer
    # 4. dp/2 grid trilinear interpolation convexity bias (K_tt vs L)
    d_rot = -grid_wo["T_morris_rot"]
    d_arm = grid_wo["T_morris_slip_arm_particle"] - grid_wo["T_morris_slip"]
    d_ktt_exact = exact_wo["T_central"] - exact_wo["T_morris_slip_arm_particle"]
    d_grid_bias = (grid_wo["T_central"] - exact_wo["T_central"]) - (
        grid_wo["T_morris_slip_arm_particle"] - exact_wo["T_morris_slip_arm_particle"]
    )
    d_direct_total = grid_wo["T_central"] - grid_wo["T_morris"]
    d_feedback_total = grid_wi["T_central"] - grid_wo["T_central"]
    d_net_viscous = grid_wi["T_central"] - grid_wo["T_morris"]

    decomposition = {
        "state_without_time_s": t_wo,
        "state_with_time_s": t_wi,
        "recorded_T_without_nm": float(rec_T_wo),
        "recorded_T_with_nm": float(rec_T_wi),
        "grid_eval_on_without": grid_wo,
        "grid_eval_on_with": grid_wi,
        "exact_ray_eval_on_without": exact_wo,
        "exact_ray_eval_on_with": exact_wi,
        "grid_match_error_pct": {
            "without": (grid_wo["T_morris"] / rec_T_wo - 1.0) * 100.0,
            "with": (grid_wi["T_central"] / rec_T_wi - 1.0) * 100.0,
        },
        "breakdown_relative_to_T_morris_without_pct": {
            "missing_angular_momentum_pct": d_rot / base * 100.0,
            "moment_arm_particle_vs_surface_pct": d_arm / base * 100.0,
            "first_layer_5Ktt_over_L_exact_pct": d_ktt_exact / base * 100.0,
            "grid_dp2_interp_convexity_bias_pct": d_grid_bias / base * 100.0,
            "direct_formula_total_pct": d_direct_total / base * 100.0,
            "flow_feedback_total_pct": d_feedback_total / base * 100.0,
            "net_viscous_shift_pct": d_net_viscous / base * 100.0,
        },
        "direct_formula_on_state_with_pct": (
            (grid_wi["T_central"] / grid_wi["T_morris"] - 1.0) * 100.0
        ),
        "flow_feedback_under_morris_pct": (
            (grid_wi["T_morris"] / grid_wo["T_morris"] - 1.0) * 100.0
        ),
    }

    return {
        "per_run": per_run,
        "windows": window_stats,
        "spike_audit_012749s": spike_audit,
        "flow_by_time": flow_by_time,
        "decomposition_015s": decomposition,
    }


def _summarize_film_record(path: pathlib.Path) -> dict[str, Any]:
    rec = json.loads(path.read_text())["couette"]
    h = np.array(rec["history"], dtype=np.float64)
    f = rec["film"]
    t_off = f["thrown_off"]["first_time_s"]
    dv_dt_freefall = None
    dv_dt_ratio_g = None
    if t_off is not None:
        m = h[:, 0] >= (float(t_off) + 0.05)
        if m.sum() >= 3:
            slope, _ = np.polyfit(h[m, 0], h[m, 1], 1)
            dv_dt_freefall = float(slope)
            dv_dt_ratio_g = float(slope / FILM_G)

    ll = np.array(f["last_layer"], dtype=np.float64)
    dp = float(rec["derived"]["h_m"] / rec["params"]["h_ratio"])
    r = np.hypot(ll[:, 0], ll[:, 1])
    d_dp = (r - FILM_R) / dp
    rising_frac = float((ll[:, 0] > 0.0).mean()) if len(ll) else 0.0

    return {
        "record_path": str(path),
        "viscosity_form": rec["params"].get("viscosity_form", "morris"),
        "viscous_cfl": float(rec["params"]["viscous_cfl"]),
        "dt_s": float(rec["derived"]["dt_s"]),
        "dt_acoustic_s": float(rec["derived"]["dt_acoustic_s"]),
        "dt_viscous_s": float(rec["derived"]["dt_viscous_s"]),
        "steps": int(rec["steps"]),
        "simulated_time_s": float(rec["simulated_time_s"]),
        "stopped": f["stopped"],
        "first_off_s": float(t_off) if t_off is not None else None,
        "first_lost_s": (
            float(f["lost"]["first_time_s"]) if f["lost"]["first_time_s"] is not None else None
        ),
        "thrown_off_end": int(f["thrown_off"]["at_the_end"]),
        "lost_end": int(f["lost"]["at_the_end"]),
        "max_speed_end_m_s": float(rec["final_max_speed_m_s"]),
        "max_speed_peak_m_s": float(h[:, 1].max()) if len(h) else 0.0,
        "dv_dt_after_off_m_s2": dv_dt_freefall,
        "dv_dt_over_g": dv_dt_ratio_g,
        "torque_analytic_n": float(rec["torque"]["analytic_n"]),
        "torque_mean_n": rec["torque"]["mean_per_length_n"],
        "torque_relative_error": rec["torque"]["relative_error"],
        "weight_moment_mean_n": rec["torque"]["weight_moment_mean_per_length_n"],
        "torque_t0_n": float(h[0, 2]) if len(h) else None,
        "weight_moment_end_n": float(h[-1, 3]) if len(h) else None,
        "last_layer_d_over_dp_median": float(np.median(d_dp)) if len(d_dp) else 0.0,
        "last_layer_d_over_dp_max": float(d_dp.max()) if len(d_dp) else 0.0,
        "last_layer_rising_fraction": rising_frac,
    }


def classify_film_roll_ablation(
    t_without: float,
    t_cfl: float,
    t_with: float,
    cfl_stopped: bool,
    scatter: float = FILM_SCATTER_FACTOR,
) -> dict[str, Any]:
    """Apply pre-committed RULES.md Part 2 classification to film_roll ablation."""
    lo_without = t_without / scatter
    hi_without = t_without * scatter
    lo_with = t_with / scatter
    hi_with = t_with * scatter
    if t_cfl <= hi_without and cfl_stopped:
        verdict = "viscosity_form_alone"
    elif t_cfl >= lo_with and not cfl_stopped:
        verdict = "dt_alone"
    else:
        verdict = "mixed_dt_and_viscosity_form"
    log_frac = (
        math.log(t_cfl / t_without) / math.log(t_with / t_without)
        if (t_cfl > 0 and t_without > 0 and t_with > t_without)
        else 0.0
    )
    return {
        "verdict": verdict,
        "without_band_s": [lo_without, hi_without],
        "with_band_s": [lo_with, hi_with],
        "delay_factor_cfl_over_without": t_cfl / t_without,
        "delay_factor_with_over_without": t_with / t_without,
        "dt_log_delay_fraction": log_frac,
    }


def analyse_films(
    central_set_dir: pathlib.Path, ablation_dir: pathlib.Path
) -> dict[str, Any]:
    """Part 2: archived film_thin & film_roll + controlled morris @ viscous_cfl=0.05 ablation."""
    runs = {
        "film_thin_without": _summarize_film_record(
            central_set_dir / "film_thin_without/record.json"
        ),
        "film_thin_morris_cfl005": _summarize_film_record(
            ablation_dir / "film_thin_morris_cfl005/record.json"
        ),
        "film_thin_with": _summarize_film_record(
            central_set_dir / "film_thin_with/record.json"
        ),
        "film_roll_without": _summarize_film_record(
            central_set_dir / "film_roll_without/record.json"
        ),
        "film_roll_morris_cfl005": _summarize_film_record(
            ablation_dir / "film_roll_morris_cfl005/record.json"
        ),
        "film_roll_with": _summarize_film_record(
            central_set_dir / "film_roll_with/record.json"
        ),
    }

    ft_wo = runs["film_thin_without"]
    ft_cfl = runs["film_thin_morris_cfl005"]
    film_thin_control_ok = (
        abs(ft_cfl["dt_s"] - ft_wo["dt_s"]) < 1e-12
        and ft_cfl["stopped"] is not None
        and ft_cfl["first_off_s"] is not None
        and ft_wo["first_off_s"] is not None
        and (ft_wo["first_off_s"] / FILM_SCATTER_FACTOR)
        <= ft_cfl["first_off_s"]
        <= (ft_wo["first_off_s"] * FILM_SCATTER_FACTOR)
    )

    fr_wo = runs["film_roll_without"]
    fr_cfl = runs["film_roll_morris_cfl005"]
    fr_wi = runs["film_roll_with"]
    fr_class = classify_film_roll_ablation(
        t_without=float(fr_wo["first_off_s"]),
        t_cfl=float(fr_cfl["first_off_s"]),
        t_with=float(fr_wi["first_off_s"]),
        cfl_stopped=fr_cfl["stopped"] is not None,
    )
    dt_fall_wo = float(fr_wo["simulated_time_s"] - fr_wo["first_off_s"])
    projected_stop_with = float(fr_wi["first_off_s"]) + dt_fall_wo

    manifest_path = ablation_dir / "manifest.json"
    raw_manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}

    return {
        "runs": runs,
        "film_thin_control": {
            "pass": film_thin_control_ok,
            "dt_identical": abs(ft_cfl["dt_s"] - ft_wo["dt_s"]) < 1e-12,
            "first_off_diff_s": (
                abs(ft_cfl["first_off_s"] - ft_wo["first_off_s"])
                if (ft_cfl["first_off_s"] and ft_wo["first_off_s"])
                else None
            ),
        },
        "film_roll_ablation": {
            **fr_class,
            "fall_time_to_guard_without_s": dt_fall_wo,
            "projected_guard_stop_with_s": projected_stop_with,
            "reaches_end_because_clock_runs_out": (
                projected_stop_with > 1.25
                and (fr_wi["dv_dt_over_g"] or 0.0) >= 0.85
            ),
        },
        "ablation_raw_manifest": raw_manifest,
    }


def render_slices(
    central_set_dir: pathlib.Path,
    ablation_dir: pathlib.Path,
    out_dir: pathlib.Path,
) -> dict[str, str]:
    """Render inline 2D particle slice PNGs for splash_4mm and film cases."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Rectangle

    plt.rcParams.update(
        {
            "font.size": 9.0,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "#fcfcfb",
            "axes.facecolor": "#fcfcfb",
        }
    )

    # 1. slices_splash_compare.png: xy mid-plane of splash_4mm_without_1 vs with_1 at t=0.15 s
    p_wo, t_wo = pick_watch_state(central_set_dir / "splash_4mm_without_1/watch", 0.15)
    _, arr_wo = load_watch_state(p_wo)
    p_wi, t_wi = pick_watch_state(central_set_dir / "splash_4mm_with_1/watch", 0.15)
    _, arr_wi = load_watch_state(p_wi)

    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.4), sharex=True, sharey=True, dpi=150)
    sc = None
    for ax, arr, title in (
        (axes[0], arr_wo, f"locked morris (without_1, t={t_wo:.3f} s)\nsteady T = 0.1414 N m (spike-free)"),
        (axes[1], arr_wi, f"monaghan_central (with_1, t={t_wi:.3f} s)\nsteady T = 0.1618 N m (+14.49%)"),
    ):
        x, y, z, vx, vy, vz, _ = arr.T
        # Mid-plane slab |z - cz| <= 1.5 dp (12 mm band around disk mid-plane)
        m = np.abs(z - SPLASH_DISK_CENTRE[2]) <= 1.5 * SPLASH_DP
        spd = np.sqrt(vx[m] ** 2 + vy[m] ** 2 + vz[m] ** 2)
        ax.add_patch(Rectangle((0, 0), 394, 266, fill=False, ec="#52514e", lw=1.2))
        ax.add_patch(
            Rectangle((264, 0), 80, 266, fc="#e2e1da", ec="#52514e", lw=1.0, zorder=1)
        )
        ax.add_patch(
            Circle(
                (SPLASH_DISK_CENTRE[0] * 1e3, SPLASH_DISK_CENTRE[1] * 1e3),
                SPLASH_DISK_R * 1e3,
                fc="#e2e1da",
                ec="#52514e",
                lw=1.2,
                zorder=3,
            )
        )
        sc = ax.scatter(
            x[m] * 1e3,
            y[m] * 1e3,
            c=spd,
            s=4.0,
            cmap="viridis",
            vmin=0.0,
            vmax=8.5,
            edgecolors="none",
            zorder=2,
        )
        ax.set_title(title, fontsize=9.5)
        ax.set_xlabel("x (mm)")
        ax.set_xlim(-5, 400)
        ax.set_ylim(-5, 272)
        ax.set_aspect("equal")
    axes[0].set_ylabel("y (mm)")
    cbar = fig.colorbar(sc, ax=axes, fraction=0.025, pad=0.02)
    cbar.set_label("speed (m/s)")
    fig.suptitle("splash_4mm mid-plane oil particles (z = 52 ± 6 mm) at t = 0.15 s", fontsize=10.5)
    splash_png = out_dir / "slices_splash_compare.png"
    fig.savefig(splash_png, bbox_inches="tight")
    plt.close(fig)

    # 2. slices_film_compare.png: 2x3 grid for film_thin & film_roll (without, morris_cfl005, with)
    panels = [
        ("film_thin: morris (default dt)", central_set_dir / "film_thin_without/record.json"),
        ("film_thin: morris (viscous_cfl=0.05)", ablation_dir / "film_thin_morris_cfl005/record.json"),
        ("film_thin: monaghan_central", central_set_dir / "film_thin_with/record.json"),
        ("film_roll: morris (default dt)", central_set_dir / "film_roll_without/record.json"),
        ("film_roll: morris (viscous_cfl=0.05)", ablation_dir / "film_roll_morris_cfl005/record.json"),
        ("film_roll: monaghan_central", central_set_dir / "film_roll_with/record.json"),
    ]
    fig, axes = plt.subplots(
        2, 3, figsize=(12.2, 8.2), dpi=150, gridspec_kw={"hspace": 0.30, "wspace": 0.18}
    )
    sc2 = None
    for idx, (ax, (title, rec_path)) in enumerate(zip(axes.ravel(), panels)):
        c = json.loads(rec_path.read_text())["couette"]
        ll = np.array(c["film"]["last_layer"], dtype=np.float64)
        x_mm, y_mm, spd = ll[:, 0] * 1e3, ll[:, 1] * 1e3, ll[:, 2]
        t_end = c["simulated_time_s"]
        off = c["film"]["thrown_off"]["at_the_end"]
        ax.add_patch(Circle((0, 0), FILM_R * 1e3, fc="#e2e1da", ec="#52514e", lw=1.1, zorder=2))
        sc2 = ax.scatter(
            x_mm,
            y_mm,
            c=spd,
            s=3.5 if len(ll) < 500 else 1.2,
            cmap="viridis",
            vmin=0.0,
            vmax=3.0,
            edgecolors="none",
            zorder=3,
        )
        ax.set_title(f"{title}\nt={t_end:.3f} s, off={off}", fontsize=8.8)
        ax.set_xlim(-125, 125)
        ax.set_ylim(-140, 115)
        ax.set_aspect("equal")
        if idx >= 3:
            ax.set_xlabel("x (mm)")
    axes[0, 0].set_ylabel("y (mm)")
    axes[1, 0].set_ylabel("y (mm)")
    cbar2 = fig.colorbar(sc2, ax=axes, fraction=0.02, pad=0.02)
    cbar2.set_label("speed (m/s)")
    fig.suptitle("film_thin (top) and film_roll (bottom) last-layer oil particles at run end", fontsize=10.5)
    film_png = out_dir / "slices_film_compare.png"
    fig.savefig(film_png, bbox_inches="tight")
    plt.close(fig)

    return {
        "slices_splash_compare": splash_png.name,
        "slices_film_compare": film_png.name,
    }


def run_analysis(
    central_set_dir: pathlib.Path = DEFAULT_CENTRAL_SET,
    ablation_dir: pathlib.Path = DEFAULT_ABLATION,
    out_dir: pathlib.Path = DEFAULT_OUT_DIR,
    do_render_slices: bool = False,
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "schema": "central_torque_cause/v1",
        "central_set_dir": str(central_set_dir),
        "ablation_dir": str(ablation_dir),
        "flat_wall_anisotropy": compute_flat_wall_anisotropy(),
        "part1_splash_4mm": analyse_splash(central_set_dir),
        "part2_films": analyse_films(central_set_dir, ablation_dir),
    }
    if do_render_slices:
        summary["slices"] = render_slices(central_set_dir, ablation_dir, out_dir)
    out_path = out_dir / "summary.json"
    out_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--central-set-dir", type=pathlib.Path, default=DEFAULT_CENTRAL_SET)
    ap.add_argument("--ablation-dir", type=pathlib.Path, default=DEFAULT_ABLATION)
    ap.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--render-slices", action="store_true")
    args = ap.parse_args()
    run_analysis(
        central_set_dir=args.central_set_dir,
        ablation_dir=args.ablation_dir,
        out_dir=args.out_dir,
        do_render_slices=args.render_slices,
    )
    print(f"wrote {args.out_dir / 'summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
