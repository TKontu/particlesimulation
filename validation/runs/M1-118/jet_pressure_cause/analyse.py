#!/usr/bin/env python3
"""Offline root-cause diagnosis of jet_032 first-layer wall-pressure reading excess (M1-118, R26/A87).

LLM-built (R26/A87), not expert-reviewed. Zero GPU, zero solver edits; reads only archived
read-only trajectories and probe CSVs under /work/particlesimulation-data/validation/runs/M1-118/.

Usage:
    python3 validation/runs/M1-118/jet_pressure_cause/analyse.py [--render-slices]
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

DEFAULT_DATA_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118")
DEFAULT_OUT_DIR = pathlib.Path(__file__).resolve().parent
WINDOW_S = (0.15, 0.30)
CORE_HALF_M = 0.10
CORE_TIGHT_M = 0.05
WING_RANGE_M = (0.15, 0.30)
PROBE_SPACING_M = 0.01
DIST_BINS_DP = [(0.0, 0.5), (0.5, 1.0), (1.0, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 4.0)]
SLICE_FILENAME = "slices_jet_pressure_cause.png"

_GL_XI, _GL_WI = np.polynomial.legendre.leggauss(6)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_state_bin(path: pathlib.Path) -> tuple[float, np.ndarray]:
    """Read dam_break state_*.bin: returns (time_s, float64 array [N, 7] of x,y,z,vx,vy,vz,p)."""
    raw = path.read_bytes()
    t_s = struct.unpack("<d", raw[8:16])[0]
    arr = np.frombuffer(raw[16:], "<f4").reshape(-1, 7).astype(np.float64)
    return float(t_s), arr


def wendland_c2_w(r: np.ndarray, h: float) -> np.ndarray:
    """3D Wendland C2 kernel W(r, h) with support 2h."""
    q = np.asarray(r, dtype=np.float64) / h
    alpha = 21.0 / (16.0 * math.pi * h**3)
    t = np.maximum(1.0 - 0.5 * q, 0.0)
    return np.where(q < 2.0, alpha * (t**4) * (2.0 * q + 1.0), 0.0)


def lattice_sigma0(dp: float, h: float) -> float:
    """Dimensionless rest-lattice kernel sum dp^3 * sum_k W(|k*dp|, h)."""
    m = int(math.ceil(2.0 * h / dp))
    g = np.arange(-m, m + 1, dtype=np.float64) * dp
    gx, gy, gz = np.meshgrid(g, g, g, indexing="ij")
    r = np.sqrt(gx * gx + gy * gy + gz * gz)
    return float((dp**3 * wendland_c2_w(r, h)).sum())


def exact_flat_wall_S(d: np.ndarray | float, h: float) -> np.ndarray:
    """Exact 3D integral S_wall(d) = int_{x' >= d} W(r, h) dV for a flat wall at distance d >= 0."""
    u = np.asarray(d, dtype=np.float64) / h
    scalar = u.ndim == 0
    u_arr = np.atleast_1d(u)
    out = np.zeros_like(u_arr)
    m = (u_arr >= 0.0) & (u_arr < 2.0)
    if np.any(m):
        um = u_arr[m][:, None]
        q = 0.5 * (2.0 - um) * _GL_XI[None, :] + 0.5 * (2.0 + um)
        dq = 0.5 * (2.0 - um)
        t = 1.0 - 0.5 * q
        integrand = (21.0 / 8.0) * q * (q - um) * (t**4) * (2.0 * q + 1.0)
        out[m] = (integrand * _GL_WI[None, :]).sum(axis=1) * dq[:, 0]
    m_neg = u_arr < 0.0
    if np.any(m_neg):
        out[m_neg] = 1.0 - exact_flat_wall_S(-u_arr[m_neg] * h, h)
    return out[0] if scalar else out


def exact_flat_wall_Gx(d: np.ndarray | float, h: float) -> np.ndarray:
    """Exact 3D integral G_x(d) = int_{x' >= d} (-dW/dr)(x'/r) dV = -dS_wall/dd = int_d^{2h} 2*pi*r*W(r) dr."""
    u = np.asarray(d, dtype=np.float64) / h
    scalar = u.ndim == 0
    u_arr = np.atleast_1d(u)
    out = np.zeros_like(u_arr)
    m = (u_arr >= 0.0) & (u_arr < 2.0)
    if np.any(m):
        um = u_arr[m][:, None]
        q = 0.5 * (2.0 - um) * _GL_XI[None, :] + 0.5 * (2.0 + um)
        dq = 0.5 * (2.0 - um)
        t = 1.0 - 0.5 * q
        integrand = (21.0 / (8.0 * h)) * q * (t**4) * (2.0 * q + 1.0)
        out[m] = (integrand * _GL_WI[None, :]).sum(axis=1) * dq[:, 0]
    return out[0] if scalar else out


def eval_shepard_probes(
    x: np.ndarray,
    y: np.ndarray,
    p: np.ndarray,
    px: np.ndarray,
    py: np.ndarray,
    rho0: float,
    c0: float,
    mass: float,
    h: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Exact CPU reproduction of kernels/probes.cu::ps_dam_break_probes (Wendland C2 Shepard).

    Returns (p_probe, numerator, denominator) for each probe.
    """
    x_min, x_max = float(px.min()) - 2.0 * h, float(px.max()) + 2.0 * h
    y_min, y_max = float(py.min()) - 2.0 * h, float(py.max()) + 2.0 * h
    near = (x >= x_min) & (x <= x_max) & (y >= y_min) & (y <= y_max)
    if not np.any(near):
        z = np.zeros(len(px), dtype=np.float64)
        return z, z, z
    xn, yn, pn = x[near], y[near], p[near]
    rho = rho0 + pn / (c0 * c0)
    vol = mass / rho
    dx = xn[:, None] - px[None, :]
    dy = yn[:, None] - py[None, :]
    q = np.sqrt(dx * dx + dy * dy) / h
    mask = q < 2.0
    t = np.where(mask, 1.0 - 0.5 * q, 0.0)
    w = np.where(mask, (t**4) * (2.0 * q + 1.0) * vol[:, None], 0.0)
    num = (pn[:, None] * w).sum(axis=0)
    den = w.sum(axis=0)
    p_probe = np.divide(num, den, out=np.zeros_like(num), where=den > 0.0)
    return p_probe, num, den


def load_probes_csv(csv_path: pathlib.Path, probe_names: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Load time array and [T, n_probes] pressure matrix from record_probes.csv (fast line parser)."""
    with csv_path.open("r", encoding="utf-8") as f:
        header = f.readline().rstrip("\r\n").split(",")
        col_idx = [header.index(f"p_{n}_pa") for n in probe_names]
        t_idx = header.index("t_s")
        times: list[float] = []
        vals: list[list[float]] = []
        for line in f:
            parts = line.rstrip("\r\n").split(",")
            times.append(float(parts[t_idx]))
            vals.append([float(parts[c]) if parts[c] else 0.0 for c in col_idx])
    return np.asarray(times, dtype=np.float64), np.asarray(vals, dtype=np.float64)


def compute_s_fluid_near_wall(
    arr: np.ndarray,
    lx: float,
    y_axis: float,
    dp: float,
    h: float,
    period_z: float,
    sigma0: float,
    max_d_dp: float = 4.0,
    max_y_m: float = 0.35,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Compute fluid-only kernel sum S_fluid / sigma0 and exact S_wall / sigma0 near the plate."""
    near_all = (lx - arr[:, 0]) < (max_d_dp + 3.5) * dp
    sub = arr[near_all]
    pts = sub[:, :3].copy()
    pts[:, 2] = np.mod(pts[:, 2], period_z)
    # Periodic in z; huge non-wrapping box in x, y
    pts_shift = pts.copy()
    pts_shift[:, 0] -= pts_shift[:, 0].min() - 1.0
    pts_shift[:, 1] -= pts_shift[:, 1].min() - 1.0
    box_x = float(pts_shift[:, 0].max()) + 4.0
    box_y = float(pts_shift[:, 1].max()) + 4.0
    tree = cKDTree(pts_shift, boxsize=[box_x, box_y, period_z])

    d_dp = (lx - sub[:, 0]) / dp
    y_off = np.abs(sub[:, 1] - y_axis)
    target_idx = np.where((d_dp >= -0.5) & (d_dp < max_d_dp) & (y_off <= max_y_m))[0]
    k_max = min(192, len(pts_shift))
    dists, _ = tree.query(pts_shift[target_idx], k=k_max, distance_upper_bound=2.0 * h)
    # Periodic KDTree returns exact Euclidean distances with periodic z; inf where no neighbor
    finite = np.isfinite(dists)
    r_safe = np.where(finite, dists, 2.0 * h)
    s_fluid = (dp**3 * wendland_c2_w(r_safe, h) * finite).sum(axis=1) / sigma0

    d_m = lx - sub[target_idx, 0]
    s_wall = exact_flat_wall_S(np.maximum(d_m, 0.0), h) / sigma0
    p_car = sub[target_idx, 6]
    return d_m / dp, y_off[target_idx], p_car, s_fluid, s_wall


def analyse_run(
    run_dir: pathlib.Path,
    run_name: str,
    detailed: bool = False,
) -> dict[str, Any]:
    """Run full offline analysis on one archived jet_032 run directory."""
    rec_path = run_dir / "record.json"
    csv_path = run_dir / "record_probes.csv"
    rec = json.loads(rec_path.read_text())
    case = rec["case"]
    w = case["wcsph"]
    rho0 = float(case["density_kg_m3"])
    c0 = float(case["sound_speed_m_s"])
    dp = float(case["spacing_m"])
    h = float(w["h_ratio"]) * dp
    mass = float(rec["dam_break"]["derived"]["particle_mass_kg"])
    dt_s = float(rec["dam_break"]["derived"]["dt_s"])
    depth = dp * int(case["slab_layers"])
    lx, ly = float(case["tank_size_m"][0]), float(case["tank_size_m"][1])
    y_axis = 0.5 * ly
    u0 = float(case["initial_velocity_m_s"][0])
    h_jet = float(case["column_m"][1])
    flux = rho0 * u0 * u0 * h_jet
    p_stag = 0.5 * rho0 * u0 * u0
    sigma0 = lattice_sigma0(dp, h)

    inward = bool(w.get("wall_map_inward_damping", False))
    pclamp = bool(w.get("wall_pressure_non_negative", False))
    pfloor = w.get("tensile_pressure_floor_pa", None)

    w_probes = [pr for pr in case["probes"] if pr["name"].startswith("w")]
    pnames = [pr["name"] for pr in w_probes]
    px = np.array([float(pr["x_m"]) for pr in w_probes], dtype=np.float64)
    py = np.array([float(pr["y_m"]) for pr in w_probes], dtype=np.float64)
    y_off_p = np.abs(py - y_axis)
    core_p = y_off_p <= CORE_HALF_M
    wing_p = y_off_p > CORE_HALF_M

    # 1. Probe CSV statistics over [0.15, 0.30)
    pt, pmat = load_probes_csv(csv_path, pnames)
    win = (pt >= WINDOW_S[0]) & (pt < WINDOW_S[1])
    pw = pmat[win]
    f_tot_t = pw.sum(axis=1) * PROBE_SPACING_M / flux
    f_clp_t = np.clip(pw, 0.0, None).sum(axis=1) * PROBE_SPACING_M / flux
    f_core_t = pw[:, core_p].sum(axis=1) * PROBE_SPACING_M / flux
    f_core_clp_t = np.clip(pw[:, core_p], 0.0, None).sum(axis=1) * PROBE_SPACING_M / flux
    f_wing_t = pw[:, wing_p].sum(axis=1) * PROBE_SPACING_M / flux
    f_wing_clp_t = np.clip(pw[:, wing_p], 0.0, None).sum(axis=1) * PROBE_SPACING_M / flux

    dt_csv = float(np.median(np.diff(pt[win])))
    freqs = np.fft.rfftfreq(len(f_tot_t), dt_csv)
    amp = np.abs(np.fft.rfft(f_tot_t - f_tot_t.mean()))
    dom_idx = int(np.argmax(amp[1:]) + 1)
    dom_freq_hz = float(freqs[dom_idx])

    # Radial profile along plate
    radial_profile = []
    for lo, hi in [(0.0, 0.02), (0.02, 0.05), (0.05, 0.10), (0.10, 0.15), (0.15, 0.25), (0.25, 0.40)]:
        m = (y_off_p >= lo) & (y_off_p < hi)
        radial_profile.append({
            "y_abs_range_m": [lo, hi],
            "mean_pa": round(float(pw[:, m].mean()), 2),
            "mean_over_p_stag": round(float(pw[:, m].mean() / p_stag), 4),
            "temporal_std_pa": round(float(pw[:, m].std(axis=0).mean()), 2),
            "neg_fraction": round(float((pw[:, m] < 0.0).mean()), 4),
        })

    # 2. Stream all 151 states in [0.15, 0.30] for:
    #    - lost momentum
    #    - exact Shepard probe reproduction vs CSV
    #    - exact wall-map force balance (F_p, F_diss, phi_G)
    #    - occupancy in [0, 1 dp]
    state_files = sorted((run_dir / "record_states").glob("state_*.bin"))
    t_mom, mom_x = [], []
    repro_max_diffs, repro_rms_diffs = [], []
    repro_f_signed, csv_f_signed = [], []
    repro_f_clamped, csv_f_clamped = [], []
    fp_list, fd_list, fp_core_list, cov_core_list, cov_wing_list = [], [], [], [], []
    occ_0_1_list, occ_0_05_list, occ_05_1_list = [], [], []
    p_first_layer_core_mean, p_first_layer_core_med = [], []

    # Detailed probe offset / bin contribution accumulators
    offsets_dp = [0.0, 0.5, 1.0, 1.5]
    offset_signed = {off: [] for off in offsets_dp}
    offset_clamped = {off: [] for off in offsets_dp}
    excl_1dp_signed, excl_1dp_clamped = [], []
    bin_force_contrib = {b: [] for b in DIST_BINS_DP}
    bin_core_wshare = {b: [] for b in DIST_BINS_DP}

    full_core_places = (2.0 * CORE_TIGHT_M / dp) * int(case["slab_layers"])

    for idx_s, sp in enumerate(state_files):
        t_s, arr = read_state_bin(sp)
        if not (WINDOW_S[0] - 1e-6 <= t_s <= WINDOW_S[1] + 1e-6):
            continue
        t_mom.append(t_s)
        mom_x.append(float(rho0 * (dp**3) * arr[:, 3].sum() / depth))

        # Exact Shepard probe reproduction on every 10th state in window (16 states) to keep runtime fast
        if idx_s % 10 == 0:
            p_rep, _, _ = eval_shepard_probes(arr[:, 0], arr[:, 1], arr[:, 6], px, py, rho0, c0, mass, h)
            ci = int(np.argmin(np.abs(pt - t_s)))
            p_csv = pmat[ci]
            diff = p_rep - p_csv
            repro_max_diffs.append(float(np.max(np.abs(diff))))
            repro_rms_diffs.append(float(np.sqrt(np.mean(diff * diff))))
            repro_f_signed.append(float(p_rep.sum() * PROBE_SPACING_M / flux))
            csv_f_signed.append(float(p_csv.sum() * PROBE_SPACING_M / flux))
            repro_f_clamped.append(float(np.clip(p_rep, 0.0, None).sum() * PROBE_SPACING_M / flux))
            csv_f_clamped.append(float(np.clip(p_csv, 0.0, None).sum() * PROBE_SPACING_M / flux))

        # Wall-map force balance & coverage over all 151 states
        dist = lx - arr[:, 0]
        m_wall = (dist > -1e-6) & (dist < 2.0 * h)
        dist_m = np.maximum(dist[m_wall], 0.0)
        gx = exact_flat_wall_Gx(dist_m, h)
        p_w = arr[m_wall, 6]
        rho_w = rho0 + p_w / (c0 * c0)
        vx_w = arr[m_wall, 3]
        vol_w = mass / rho_w
        y_w = np.abs(arr[m_wall, 1] - y_axis)

        pa = p_w.copy()
        pb = np.maximum(p_w, 0.0) if pclamp else p_w.copy()
        if pfloor is not None:
            pa = np.maximum(pa, float(pfloor))
            pb = np.maximum(pb, float(pfloor))
        du = 2.0 * vx_w
        beta = np.where(du > 0.0, 1.0, 0.0) if inward else np.minimum(3.0 * np.maximum(du, 0.0) / c0, 1.0)
        fp_i = mass * ((pa + pb) / rho_w) * gx / depth
        fd_i = mass * (beta * c0 * du) * gx / depth
        fp_list.append(float(fp_i.sum() / flux))
        fd_list.append(float(fd_i.sum() / flux))

        mc = y_w <= CORE_HALF_M
        mw = (y_w > CORE_HALF_M) & (y_w <= 0.40)
        cov_core_list.append(float((2.0 * vol_w[mc] * gx[mc]).sum() / (depth * 2.0 * CORE_HALF_M)))
        cov_wing_list.append(float((2.0 * vol_w[mw] * gx[mw]).sum() / (depth * 2.0 * (0.40 - CORE_HALF_M))))
        fp_core_list.append(float(fp_i[mc].sum() / flux))

        # First-layer occupancy & pressure in |y - y_axis| < 0.05 m
        d_tight = (lx - arr[np.abs(arr[:, 1] - y_axis) < CORE_TIGHT_M, 0]) / dp
        p_tight = arr[np.abs(arr[:, 1] - y_axis) < CORE_TIGHT_M, 6]
        h_counts = np.histogram(d_tight, bins=[0.0, 0.5, 1.0])[0]
        occ_0_05_list.append(float(h_counts[0] / (0.5 * full_core_places)))
        occ_05_1_list.append(float(h_counts[1] / (0.5 * full_core_places)))
        occ_0_1_list.append(float((h_counts[0] + h_counts[1]) / full_core_places))
        m_fl = (d_tight >= 0.0) & (d_tight < 1.0)
        if np.any(m_fl):
            p_first_layer_core_mean.append(float(p_tight[m_fl].mean()))
            p_first_layer_core_med.append(float(np.median(p_tight[m_fl])))

        # Detailed probe offset & bin contribution across all 151 states (avoiding 3.41 ms reset aliasing!)
        if detailed:
            near_p = dist < 4.5 * dp
            xn, yn, pn, dn_dp = arr[near_p, 0], arr[near_p, 1], arr[near_p, 6], dist[near_p] / dp
            vol_n = mass / (rho0 + pn / (c0 * c0))
            for off in offsets_dp:
                p_off, _, _ = eval_shepard_probes(xn, yn, pn, px - off * dp, py, rho0, c0, mass, h)
                offset_signed[off].append(float(p_off.sum() * PROBE_SPACING_M / flux))
                offset_clamped[off].append(float(np.clip(p_off, 0.0, None).sum() * PROBE_SPACING_M / flux))
            # Exclude d < 1.0 dp at x = L_x
            keep = dn_dp >= 1.0
            p_ex, _, _ = eval_shepard_probes(xn[keep], yn[keep], pn[keep], px, py, rho0, c0, mass, h)
            excl_1dp_signed.append(float(p_ex.sum() * PROBE_SPACING_M / flux))
            excl_1dp_clamped.append(float(np.clip(p_ex, 0.0, None).sum() * PROBE_SPACING_M / flux))
            # Exact distance-bin contribution at x = L_x
            m_3 = dn_dp < 3.0
            dx = xn[m_3, None] - px[None, :]
            dy = yn[m_3, None] - py[None, :]
            q = np.sqrt(dx * dx + dy * dy) / h
            mk = q < 2.0
            tt = np.where(mk, 1.0 - 0.5 * q, 0.0)
            ww = np.where(mk, (tt**4) * (2.0 * q + 1.0) * vol_n[m_3, None], 0.0)
            den_tot = ww.sum(axis=0)
            d3 = dn_dp[m_3]
            p3 = pn[m_3]
            for b in DIST_BINS_DP:
                in_b = (d3 >= b[0]) & (d3 < b[1])
                if np.any(in_b):
                    b_num = (p3[in_b, None] * ww[in_b]).sum(axis=0)
                    b_den = ww[in_b].sum(axis=0)
                    contrib = np.divide(b_num, den_tot, out=np.zeros_like(b_num), where=den_tot > 0.0)
                    wsh = np.divide(b_den, den_tot, out=np.zeros_like(b_den), where=den_tot > 0.0)
                    bin_force_contrib[b].append(float(contrib.sum() * PROBE_SPACING_M / flux))
                    bin_core_wshare[b].append(float(wsh[core_p].mean()))
                else:
                    bin_force_contrib[b].append(0.0)
                    bin_core_wshare[b].append(0.0)

    from_lost_momentum = float(-np.polyfit(np.asarray(t_mom), np.asarray(mom_x), 1)[0] / flux)

    # 3. 3D KDTree S_fluid / S_wall / S_tot & carried-vs-geometric drift (6 states for detailed runs, 2 for others)
    layer_states = [160, 185, 210, 235, 260, 285] if detailed else [190, 250]
    layer_accum: dict[str, dict[tuple[float, float], list[np.ndarray]]] = {
        "core": {b: [] for b in DIST_BINS_DP},
        "wing": {b: [] for b in DIST_BINS_DP},
    }
    p_geom_probe_signed_list = []
    for k_st in layer_states:
        _, arr = read_state_bin(run_dir / f"record_states/state_{k_st:04d}.bin")
        d_dp_t, y_off_t, p_car_t, s_fl_t, s_wl_t = compute_s_fluid_near_wall(
            arr, lx, y_axis, dp, h, depth, sigma0, max_d_dp=4.0, max_y_m=0.35
        )
        s_tot_t = s_fl_t + s_wl_t
        rho_car_t = rho0 + p_car_t / (c0 * c0)
        p_geo_t = c0 * c0 * rho0 * (s_tot_t - 1.0)
        drift_rho_frac = (rho_car_t - rho0 * s_tot_t) / rho0
        for reg_name, rmask in [
            ("core", y_off_t <= CORE_TIGHT_M),
            ("wing", (y_off_t >= WING_RANGE_M[0]) & (y_off_t <= WING_RANGE_M[1])),
        ]:
            for b in DIST_BINS_DP:
                m = rmask & (d_dp_t >= b[0]) & (d_dp_t < b[1])
                if np.any(m):
                    layer_accum[reg_name][b].append(
                        np.column_stack([p_car_t[m], rho_car_t[m], s_fl_t[m], s_wl_t[m], s_tot_t[m], p_geo_t[m], drift_rho_frac[m]])
                    )
        if detailed:
            # Substitute geometric pressure p_geo into Shepard probe at x = L_x (using particles with d < 3 dp)
            # Re-fetch x, y for target particles
            near_all = (lx - arr[:, 0]) < 7.5 * dp
            sub = arr[near_all]
            d_sub = (lx - sub[:, 0]) / dp
            y_sub = np.abs(sub[:, 1] - y_axis)
            tidx = np.where((d_sub >= -0.5) & (d_sub < 4.0) & (y_sub <= 0.35))[0]
            p_geo_pr, _, _ = eval_shepard_probes(sub[tidx, 0], sub[tidx, 1], p_geo_t, px, py, rho0, c0, mass, h)
            p_geom_probe_signed_list.append(float(p_geo_pr.sum() * PROBE_SPACING_M / flux))

    layer_anatomy: dict[str, list[dict[str, Any]]] = {"core": [], "wing": []}
    for reg_name in ("core", "wing"):
        for b in DIST_BINS_DP:
            chunks = layer_accum[reg_name][b]
            if not chunks:
                continue
            mat = np.vstack(chunks)
            layer_anatomy[reg_name].append({
                "d_dp_bin": list(b),
                "mean_count_per_state": round(float(len(mat) / len(layer_states)), 1),
                "p_carried_mean_pa": round(float(mat[:, 0].mean()), 2),
                "p_carried_median_pa": round(float(np.median(mat[:, 0])), 2),
                "rho_carried_mean_kg_m3": round(float(mat[:, 1].mean()), 4),
                "S_fluid_mean": round(float(mat[:, 2].mean()), 4),
                "S_wall_mean": round(float(mat[:, 3].mean()), 4),
                "S_tot_mean": round(float(mat[:, 4].mean()), 4),
                "p_geom_mean_pa": round(float(mat[:, 5].mean()), 1),
                "carried_minus_geom_rho_over_rho0": round(float(mat[:, 6].mean()), 5),
                "carried_minus_geom_p_pa": round(float((mat[:, 0] - mat[:, 5]).mean()), 1),
            })

    # First-layer S_tot summary (0..1 dp in core)
    fl_chunks = layer_accum["core"][(0.0, 0.5)] + layer_accum["core"][(0.5, 1.0)]
    fl_mat = np.vstack(fl_chunks) if fl_chunks else np.zeros((1, 7))

    cov_core_mean = float(np.mean(cov_core_list))
    cov_wing_mean = float(np.mean(cov_wing_list))
    fp_mean = float(np.mean(fp_list))
    fd_mean = float(np.mean(fd_list))
    fp_core_mean = float(np.mean(fp_core_list))

    out: dict[str, Any] = {
        "run_name": run_name,
        "sha256": {
            "record.json": sha256_file(rec_path),
            "record_probes.csv": sha256_file(csv_path),
        },
        "options": {
            "wall_density_prescribed_velocity": bool(w.get("wall_density_prescribed_velocity", False)),
            "density_reset_interval_steps": int(w.get("density_reset_interval_steps", 0)),
            "density_reset_relaxation": float(w.get("density_reset_relaxation", 0.0)),
            "density_reset_two_sided": bool(w.get("density_reset_two_sided", False)),
            "wall_map_inward_damping": inward,
            "wall_pressure_non_negative": pclamp,
            "tensile_pressure_floor_pa": pfloor,
            "density_diffusion_delta": float(w.get("density_diffusion_delta", 0.0)),
            "wall_map_corner_exact_normal": bool(w.get("wall_map_corner_exact_normal", False)),
            "shift_wall_tangent_exact_normal": bool(w.get("shift_wall_tangent_exact_normal", False)),
            "wall_dissipation_normal_only": bool(w.get("wall_dissipation_normal_only", False)),
            "density_rate_from_new_velocity": bool(w.get("density_rate_from_new_velocity", False)),
        },
        "guard_uses": int((rec["dam_break"].get("wall_map_guard") or {}).get("uses", 0)),
        "force_over_momentum_flux": {
            "from_lost_momentum": round(from_lost_momentum, 4),
            "probe_signed_all": round(float(f_tot_t.mean()), 4),
            "probe_clamped_all": round(float(f_clp_t.mean()), 4),
            "clamping_bias": round(float(f_clp_t.mean() - f_tot_t.mean()), 4),
            "probe_signed_std_t": round(float(f_tot_t.std()), 4),
            "probe_signed_min_t": round(float(f_tot_t.min()), 4),
            "probe_signed_max_t": round(float(f_tot_t.max()), 4),
            "dominant_freq_hz": round(dom_freq_hz, 2),
            "dominant_period_ms": round(1000.0 / dom_freq_hz, 3) if dom_freq_hz > 0 else None,
            "negative_probe_fraction_all": round(float((pw < 0.0).mean()), 4),
            "core_signed": round(float(f_core_t.mean()), 4),
            "core_clamped": round(float(f_core_clp_t.mean()), 4),
            "core_std_t": round(float(f_core_t.std()), 4),
            "core_neg_fraction": round(float((pw[:, core_p] < 0.0).mean()), 4),
            "wing_signed": round(float(f_wing_t.mean()), 4),
            "wing_clamped": round(float(f_wing_clp_t.mean()), 4),
            "wing_std_t": round(float(f_wing_t.std()), 4),
            "wing_neg_fraction": round(float((pw[:, wing_p] < 0.0).mean()), 4),
        },
        "probe_reproduction_from_states": {
            "states_checked": len(repro_max_diffs),
            "max_abs_diff_pa": round(float(max(repro_max_diffs)), 4),
            "rms_diff_pa": round(float(np.mean(repro_rms_diffs)), 4),
            "mean_signed_repro": round(float(np.mean(repro_f_signed)), 6),
            "mean_signed_csv_matched": round(float(np.mean(csv_f_signed)), 6),
            "mean_clamped_repro": round(float(np.mean(repro_f_clamped)), 6),
            "mean_clamped_csv_matched": round(float(np.mean(csv_f_clamped)), 6),
        },
        "wall_map_force_balance": {
            "F_pressure_over_flux": round(fp_mean, 4),
            "F_dissipation_over_flux": round(fd_mean, 4),
            "F_total_over_flux": round(fp_mean + fd_mean, 4),
            "dissipation_share_pct": round(100.0 * fd_mean / max(fp_mean + fd_mean, 1e-12), 2),
            "phi_G_core": round(cov_core_mean, 4),
            "inv_phi_G_core": round(1.0 / cov_core_mean, 4),
            "phi_G_wing": round(cov_wing_mean, 4),
            "inv_phi_G_wing": round(1.0 / cov_wing_mean, 4),
            "F_pressure_core_over_flux": round(fp_core_mean, 4),
            "predicted_core_probe_F_p_over_phi_G": round(fp_core_mean / cov_core_mean, 4),
        },
        "first_layer_summary_core": {
            "filled_0_to_1": round(float(np.mean(occ_0_1_list)), 4),
            "filled_0_to_0_5": round(float(np.mean(occ_0_05_list)), 4),
            "filled_0_5_to_1": round(float(np.mean(occ_05_1_list)), 4),
            "p_mean_pa": round(float(np.mean(p_first_layer_core_mean)), 1),
            "p_median_pa": round(float(np.mean(p_first_layer_core_med)), 1),
            "p_mean_over_p_stag": round(float(np.mean(p_first_layer_core_mean) / p_stag), 4),
            "S_tot_mean": round(float(fl_mat[:, 4].mean()), 4),
            "carried_minus_geom_rho_over_rho0": round(float(fl_mat[:, 6].mean()), 5),
        },
        "radial_profile": radial_profile,
        "layer_anatomy": layer_anatomy,
    }

    if detailed:
        # Reset-cycle step jump around step 5900 -> 5901
        reset_step_example = None
        if len(pmat) > 6005:
            f5900 = float(pmat[5900].sum() * PROBE_SPACING_M / flux)
            f5901 = float(pmat[5901].sum() * PROBE_SPACING_M / flux)
            fc5900 = float(pmat[5900, core_p].sum() * PROBE_SPACING_M / flux)
            fc5901 = float(pmat[5901, core_p].sum() * PROBE_SPACING_M / flux)
            fw5900 = float(pmat[5900, wing_p].sum() * PROBE_SPACING_M / flux)
            fw5901 = float(pmat[5901, wing_p].sum() * PROBE_SPACING_M / flux)
            reset_step_example = {
                "step_before": 5900,
                "step_after": 5901,
                "t_before_s": round(float(pt[5900]), 6),
                "t_after_s": round(float(pt[5901]), 6),
                "F_tot_before": round(f5900, 4),
                "F_tot_after": round(f5901, 4),
                "F_tot_jump": round(f5901 - f5900, 4),
                "F_core_jump": round(fc5901 - fc5900, 4),
                "F_wing_jump": round(fw5901 - fw5900, 4),
                "analytic_wing_jump_at_pfloor": round(0.02 * (-100000.0) * 0.60 / flux, 4),
            }

        out["probe_sensitivity_151_states"] = {
            "by_probe_plane_offset_dp": [
                {
                    "offset_dp": off,
                    "signed_over_flux": round(float(np.mean(offset_signed[off])), 4),
                    "clamped_over_flux": round(float(np.mean(offset_clamped[off])), 4),
                }
                for off in offsets_dp
            ],
            "exclude_d_lt_1dp_at_plate": {
                "signed_over_flux": round(float(np.mean(excl_1dp_signed)), 4),
                "clamped_over_flux": round(float(np.mean(excl_1dp_clamped)), 4),
            },
            "substitute_geometric_pressure_at_plate": {
                "signed_over_flux": round(float(np.mean(p_geom_probe_signed_list)), 2),
                "note": "Strongly negative because S_tot = 0.88 < 1 in the wall gap gives p_geom ~ -300 kPa.",
            },
            "distance_bin_contributions_at_plate": [
                {
                    "d_dp_bin": list(b),
                    "force_contrib_over_flux": round(float(np.mean(bin_force_contrib[b])), 4),
                    "core_weight_share": round(float(np.mean(bin_core_wshare[b])), 4),
                }
                for b in DIST_BINS_DP
            ],
            "reset_step_jump_5900_to_5901": reset_step_example,
        }

    return out


def render_slices(data_dir: pathlib.Path, out_path: pathlib.Path) -> None:
    """Render 4-panel diagnostic figure (2D particle slices + radial profile + reset-cycle time series)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    opt_dir = data_dir / "option_switches"
    rec = json.loads((opt_dir / "jet_locked/record.json").read_text())
    case = rec["case"]
    rho0 = float(case["density_kg_m3"])
    c0 = float(case["sound_speed_m_s"])
    dp = float(case["spacing_m"])
    h = float(case["wcsph"]["h_ratio"]) * dp
    depth = dp * int(case["slab_layers"])
    lx, ly = float(case["tank_size_m"][0]), float(case["tank_size_m"][1])
    y_axis = 0.5 * ly
    u0 = float(case["initial_velocity_m_s"][0])
    h_jet = float(case["column_m"][1])
    flux = rho0 * u0 * u0 * h_jet
    p_stag = 0.5 * rho0 * u0 * u0
    sigma0 = lattice_sigma0(dp, h)

    fig = plt.figure(figsize=(13.5, 9.2), constrained_layout=True)
    gs = fig.add_gridspec(2, 3, height_ratios=[1.15, 1.0])

    # Top row: 3 x 2D particle spatial slices (x, y) in first z layer (z < dp) at state 220 (t = 0.220 s)
    # 1. jet_locked colored by p(rho)
    # 2. jet_inward_damping colored by p(rho)
    # 3. jet_locked colored by S_tot - 1 (geometric density deficit)
    slice_specs = [
        ("jet_locked", "pressure", "A. jet_locked: carried p [kPa]\n(t = 0.220 s, z < dp; 1st layer 78.5% full)"),
        ("jet_inward_damping", "pressure", "B. jet_inward_damping: carried p [kPa]\n(t = 0.220 s, z < dp; 1st layer 52.3% full)"),
        ("jet_locked", "s_tot", "C. jet_locked: geometric deficit S_tot - 1\n(t = 0.220 s, z < dp; wall gap -12% to -14%)"),
    ]
    sc_p = None
    for col_i, (rname, mode, title) in enumerate(slice_specs):
        ax = fig.add_subplot(gs[0, col_i])
        _, arr = read_state_bin(opt_dir / rname / "record_states/state_0220.bin")
        d_mm = 1e3 * (lx - arr[:, 0])
        y_mm = 1e3 * (arr[:, 1] - y_axis)
        if mode == "pressure":
            sel = (arr[:, 2] < dp) & (d_mm >= -2.0) & (d_mm <= 45.0) & (np.abs(y_mm) <= 105.0)
            sc = ax.scatter(
                d_mm[sel], y_mm[sel], c=1e-3 * arr[sel, 6], s=26,
                cmap="coolwarm", vmin=-1.0, vmax=6.0, edgecolors="none",
            )
            sc_p = sc
        else:
            d_dp_t, y_off_t, _, s_fl_t, s_wl_t = compute_s_fluid_near_wall(
                arr, lx, y_axis, dp, h, depth, sigma0, max_d_dp=4.0, max_y_m=0.11
            )
            near_all = (lx - arr[:, 0]) < 7.5 * dp
            sub = arr[near_all]
            d_sub = (lx - sub[:, 0]) / dp
            y_sub = np.abs(sub[:, 1] - y_axis)
            tidx = np.where((d_sub >= -0.5) & (d_sub < 4.0) & (y_sub <= 0.11))[0]
            sub_t = sub[tidx]
            z_sel = sub_t[:, 2] < dp
            sc = ax.scatter(
                1e3 * (lx - sub_t[z_sel, 0]),
                1e3 * (sub_t[z_sel, 1] - y_axis),
                c=(s_fl_t[z_sel] + s_wl_t[z_sel] - 1.0),
                s=26, cmap="RdBu", vmin=-0.20, vmax=0.05, edgecolors="none",
            )
            fig.colorbar(sc, ax=ax, label="S_tot - 1", shrink=0.88)
        ax.axvline(0.0, color="black", lw=2.5)
        ax.axvline(5.0, color="black", lw=0.8, ls="--", alpha=0.6)
        ax.text(5.4, 96, "1 dp", fontsize=8, color="black", alpha=0.75)
        ax.set(
            xlim=(45.0 if mode == "pressure" else 22.0, -2.0),
            ylim=(-105.0, 105.0),
            xlabel="distance from plate [mm]",
            ylabel="y - y_axis [mm]" if col_i == 0 else "",
            title=title,
        )
        if col_i == 1 and sc_p is not None:
            fig.colorbar(sc_p, ax=ax, label="carried p [kPa]", shrink=0.88)

    # Bottom-left (cols 0-1): Radial profile along plate p(y) / p_stag (0.15-0.30 s)
    ax_rad = fig.add_subplot(gs[1, 0:2])
    w_probes = [pr for pr in case["probes"] if pr["name"].startswith("w")]
    pnames = [pr["name"] for pr in w_probes]
    py = np.array([float(pr["y_m"]) for pr in w_probes], dtype=np.float64) - y_axis
    # Symmetrize by |y|
    y_abs = np.abs(py)
    y_bins = np.unique(np.round(y_abs, 4))

    series_styles = [
        ("jet_locked", "jet_locked (signed 1.323, clamped 1.600)", "#d62728", "-", 2.0),
        ("jet_density_reset", "jet_density_reset (signed 1.350, steady)", "#1f77b4", "--", 1.8),
        ("jet_tension_floor", "jet_tension_floor (signed 1.342, pfloor=0)", "#9467bd", ":", 1.8),
        ("jet_negative_wall_pressure", "jet_negative_wall_pressure (signed 1.273)", "#ff7f0e", "-.", 1.5),
        ("jet_inward_damping", "jet_inward_damping (signed 0.983, F_diss=43%)", "#2ca02c", "-", 2.0),
    ]
    time_series_cache: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for rname, label, color, ls, lw in series_styles:
        pt, pmat = load_probes_csv(opt_dir / rname / "record_probes.csv", pnames)
        win = (pt >= WINDOW_S[0]) & (pt < WINDOW_S[1])
        pw = pmat[win]
        f_t = pw.sum(axis=1) * PROBE_SPACING_M / flux
        time_series_cache[rname] = (pt[win], f_t)
        pmean_y = np.array([pw[:, np.isclose(y_abs, yb, atol=1e-4)].mean() for yb in y_bins]) / p_stag
        pstd_y = np.array([pw[:, np.isclose(y_abs, yb, atol=1e-4)].std(axis=0).mean() for yb in y_bins]) / p_stag
        ax_rad.plot(1e3 * y_bins, pmean_y, label=label, color=color, ls=ls, lw=lw)
        if rname == "jet_locked":
            ax_rad.fill_between(1e3 * y_bins, pmean_y - pstd_y, pmean_y + pstd_y, color=color, alpha=0.16,
                                label="jet_locked +- 1 std (293 Hz reset sawtooth)")

    ax_rad.axhline(1.0, color="black", ls="--", lw=1.0, alpha=0.7)
    ax_rad.axhline(0.0, color="black", ls="-", lw=0.8, alpha=0.5)
    ax_rad.text(310, 1.03, "p_stag = 3.91 kPa", fontsize=8.5, color="black")
    ax_rad.set(
        xlim=(0.0, 400.0),
        ylim=(-0.45, 1.50),
        xlabel="|y - y_axis| along plate [mm]",
        ylabel="probe pressure / p_stag",
        title="D. Plate pressure profile (0.15-0.30 s): +32-35% core excess & wing oscillation",
    )
    ax_rad.legend(fontsize=7.8, loc="upper right", frameon=True, framealpha=0.9)
    ax_rad.grid(True, alpha=0.25)

    # Bottom-right (col 2): Time series of F_tot(t) / flux over 3 reset cycles (0.200-0.212 s)
    ax_ts = fig.add_subplot(gs[1, 2])
    for rname, label, color, ls, lw in series_styles:
        t_w, f_w = time_series_cache[rname]
        m_t = (t_w >= 0.200) & (t_w <= 0.212)
        short = rname.replace("jet_", "")
        ax_ts.plot(1e3 * t_w[m_t], f_w[m_t], label=short, color=color, ls=ls, lw=lw)
    ax_ts.axhline(1.0, color="black", ls="--", lw=1.0, alpha=0.7)
    ax_ts.axhline(0.0, color="black", ls="-", lw=0.7, alpha=0.5)
    ax_ts.set(
        xlim=(200.0, 212.0),
        ylim=(-1.05, 2.50),
        xlabel="time [ms]",
        ylabel="signed probe force / momentum flux",
        title="E. 100-step (3.41 ms) two-sided reset sawtooth\n(jet_locked swings -0.84 to +2.31)",
    )
    ax_ts.legend(fontsize=7.8, loc="lower right", frameon=True, framealpha=0.9)
    ax_ts.grid(True, alpha=0.25)

    fig.suptitle(
        "M1-118 jet_032 Wall-Pressure Excess Root-Cause Diagnosis (R26/A87, LLM-built, not expert-reviewed)",
        fontsize=12.5,
        fontweight="bold",
    )
    fig.savefig(out_path, dpi=150, metadata={"Software": None})
    plt.close(fig)


def run_all(data_dir: pathlib.Path, out_dir: pathlib.Path, do_render: bool) -> dict[str, Any]:
    opt_dir = data_dir / "option_switches"
    first_run_dir = data_dir / "jet_fall_cases_first_run/jet_fall/jet_032"
    opt_runs = sorted(p.name for p in opt_dir.glob("jet_*") if p.is_dir())

    results: dict[str, Any] = {}
    results["jet_fall_first_run"] = analyse_run(first_run_dir, "jet_fall_first_run", detailed=False)
    for rname in opt_runs:
        detailed = rname in ("jet_locked", "jet_density_reset", "jet_inward_damping")
        results[rname] = analyse_run(opt_dir / rname, rname, detailed=detailed)

    if do_render:
        render_slices(data_dir, out_dir / SLICE_FILENAME)

    summary: dict[str, Any] = {
        "note": "LLM-built (R26/A87), not expert-reviewed",
        "assignment": "R26/A87",
        "item": "M1-118-jet-pressure-cause",
        "window_s": list(WINDOW_S),
        "reference_values": {
            "exact_force_over_momentum_flux": 1.0,
            "p_stag_pa": 3908.24,
            "momentum_flux_n_per_m": 781.648,
            "m1_106_jet_guard_corner_force_over_flux": 1.0151,
            "m1_106_jet_guard_corner_half_range": 0.0013,
            "m1_080_jet_on_map_vdens_true_force": 1.028,
            "m1_080_jet_off_map_vdens_false_force": 1.16,
            "m1_099_jet_guard_both_vdens_true_inward_true_force": 0.7837,
        },
        "m1_106_vs_locked_option_diff": {
            "wall_density_prescribed_velocity": {"m1_106": True, "jet_locked": False},
            "density_reset_interval_steps": {"m1_106": 0, "jet_locked": 100},
            "density_reset_two_sided": {"m1_106": False, "jet_locked": True},
            "tensile_pressure_floor_pa": {"m1_106": 0.0, "jet_locked": -100000.0},
            "wall_pressure_non_negative": {"m1_106": True, "jet_locked": False},
            "density_rate_from_new_velocity": {"m1_106": False, "jet_locked": True},
            "precision": {"m1_106": "f64", "jet_locked": "f32"},
        },
        "figure": SLICE_FILENAME,
        "runs": results,
    }

    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", type=pathlib.Path, default=DEFAULT_DATA_DIR)
    ap.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--render-slices", action="store_true", help="Render slices_jet_pressure_cause.png")
    args = ap.parse_args(argv)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary = run_all(args.data_dir, args.out_dir, do_render=args.render_slices)
    print(f"Wrote {args.out_dir / 'summary.json'} ({len(summary['runs'])} runs)")
    if args.render_slices:
        print(f"Wrote {args.out_dir / SLICE_FILENAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
