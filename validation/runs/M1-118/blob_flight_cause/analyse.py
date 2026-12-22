#!/usr/bin/env python3
"""Offline root-cause analysis of M1-118 `blob_flight` (1.685 dp locked / 1.512 dp central).

LLM-built (R26/A85), not expert-reviewed.

Reads ONLY archived read-only trajectories under `/work/particlesimulation-data/validation/runs/M1-118/`
and evaluates exact `kernels/wcsph.cu` formulas on the t = 0 rigid translating block and saved states.
Zero GPU usage, zero solver edits, deterministic output with relative paths only in `summary.json`.
"""

import argparse
import hashlib
import json
import math
import pathlib
import struct
import sys

import numpy as np
from scipy.spatial import cKDTree

REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
DEFAULT_DATA_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118")
DEFAULT_OUT_DIR = pathlib.Path(__file__).resolve().parent

SHIFT_SURFACE_LO = 0.4
SHIFT_SURFACE_HI = 0.9
SHIFT_MAX_FRACTION = 0.05


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def sha256_files(paths) -> str:
    h = hashlib.sha256()
    for p in paths:
        h.update(p.read_bytes())
    return h.hexdigest()


def read_state(path: pathlib.Path):
    """Read one dam_break binary state file: header (count, time) f64, then N x 7 f32."""
    b = path.read_bytes()
    n, t = struct.unpack("<dd", b[:16])
    n_int = int(round(n))
    arr = np.frombuffer(b, "<f4", offset=16).reshape(n_int, 7).astype(np.float64)
    return float(t), arr


def wendland_alpha(h: float) -> float:
    return 21.0 / (16.0 * math.pi * h**3)


def wendland_w(r: np.ndarray, h: float, alpha: float) -> np.ndarray:
    q = r / h
    t = np.maximum(0.0, 1.0 - 0.5 * q)
    return np.where(q < 2.0, alpha * (t**4) * (2.0 * q + 1.0), 0.0)


def wendland_dw(r: np.ndarray, h: float, alpha: float) -> np.ndarray:
    q = r / h
    t = np.maximum(0.0, 1.0 - 0.5 * q)
    return np.where(q < 2.0, (alpha / h) * (-5.0 * q) * (t**3), 0.0)


def lattice_number_density(dp: float, h: float) -> float:
    """Exact match to `lattice_number_density` in crates/particlesimulation/src/wcsph.rs."""
    m = int(math.floor(2.0 * h / dp)) + 1
    rng = np.arange(-m, m + 1)
    gi, gj, gk = np.meshgrid(rng, rng, rng, indexing="ij")
    r = np.sqrt(gi**2 + gj**2 + gk**2) * dp
    return float(wendland_w(r, h, wendland_alpha(h)).sum())


def unwrap_trajectory(states, deep: float):
    """Unwrap periodic z across saved states and return (pos, vel, pres) arrays of shape (T, N, ...)."""
    nt = len(states)
    n = len(states[0])
    pos = np.zeros((nt, n, 3), dtype=np.float64)
    vel = np.zeros((nt, n, 3), dtype=np.float64)
    pres = np.zeros((nt, n), dtype=np.float64)
    pos[0] = states[0][:, :3]
    vel[0] = states[0][:, 3:6]
    pres[0] = states[0][:, 6]
    for s in range(1, nt):
        step = states[s][:, :3] - states[s - 1][:, :3]
        step[:, 2] -= deep * np.round(step[:, 2] / deep)
        pos[s] = pos[s - 1] + step
        vel[s] = states[s][:, 3:6]
        pres[s] = states[s][:, 6]
    return pos, vel, pres


def decompose_displacements(times: np.ndarray, pos: np.ndarray, vel: np.ndarray, dp: float):
    """Decompose COM-frame particle displacements into advective (velocity-integrated) and non-advective (shift).

    Returns dict of arrays of shape (T, N, 3) in units of `dp`:
      - total_disp_dp: (x_i(t) - x_i(0) - (x_com(t) - x_com(0))) / dp
      - vel_disp_dp:   trapezoidal integral_0^t (v_i - v_com) dt / dp
      - shift_disp_dp: total_disp_dp - vel_disp_dp
    """
    moved = pos - pos[0:1]
    com = moved.mean(axis=1)
    total_disp_dp = (moved - com[:, None, :]) / dp

    vcom = vel.mean(axis=1)
    vrel = vel - vcom[:, None, :]
    vel_disp_dp = np.zeros_like(total_disp_dp)
    for s in range(1, len(times)):
        dt_seg = times[s] - times[s - 1]
        vel_disp_dp[s] = vel_disp_dp[s - 1] + 0.5 * (vrel[s - 1] + vrel[s]) * dt_seg / dp
    shift_disp_dp = total_disp_dp - vel_disp_dp
    return {
        "moved": moved,
        "com": com,
        "vcom": vcom,
        "vrel": vrel,
        "total_disp_dp": total_disp_dp,
        "vel_disp_dp": vel_disp_dp,
        "shift_disp_dp": shift_disp_dp,
    }


def eval_shift_on_state(state: np.ndarray, case: dict, dt: float):
    """Evaluate exact `particle_shift_impl` (kernels/wcsph.cu) on a saved state (free flight, no walls)."""
    dp = case["spacing_m"]
    h = case["wcsph"]["h_ratio"] * dp
    rho0 = case["density_kg_m3"]
    c0 = case["sound_speed_m_s"]
    deep = case["slab_layers"] * dp
    coef = case["wcsph"]["particle_shifting"]
    mass = rho0 * (dp**3)
    alpha = wendland_alpha(h)
    w_dp = float(wendland_w(np.array([dp]), h, alpha)[0])

    pos = state[:, :3].copy()
    pos[:, 2] = np.mod(pos[:, 2], deep)
    xmin = pos[:, :2].min(axis=0) - 1.0
    pbox = np.column_stack([pos[:, :2] - xmin, pos[:, 2]])
    # Domain margin 10 m >> block extent 0.2 m, so x/y never wrap while z wraps at `deep`.
    tree = cKDTree(pbox, boxsize=[10.0, 10.0, deep])
    pairs = tree.query_pairs(2.0 * h, output_type="ndarray")
    i_idx = np.concatenate([pairs[:, 0], pairs[:, 1]])
    j_idx = np.concatenate([pairs[:, 1], pairs[:, 0]])

    d = pos[j_idx] - pos[i_idx]
    d[:, 2] -= deep * np.rint(d[:, 2] / deep)
    r = np.linalg.norm(d, axis=1)
    m = (r > 1e-12 * h) & (r < 2.0 * h)
    i_idx, j_idx, d, r = i_idx[m], j_idx[m], d[m], r[m]

    rho = rho0 + state[:, 6] / (c0**2)
    vol = mass / rho
    w_val = wendland_w(r, h, alpha)
    dw_val = wendland_dw(r, h, alpha)
    vj = vol[j_idx]
    n = len(state)

    gam = vol * alpha + np.bincount(i_idx, weights=vj * w_val, minlength=n)
    gfac = -vj * dw_val / r
    tfac = 1.0 + 0.2 * (w_val / w_dp) ** 4
    gg = np.column_stack([np.bincount(i_idx, weights=gfac * d[:, ax], minlength=n) for ax in range(3)])
    gc = np.column_stack([np.bincount(i_idx, weights=gfac * tfac * d[:, ax], minlength=n) for ax in range(3)])

    speed = np.linalg.norm(state[:, 3:6], axis=1)
    diff_coef = coef * h * speed * dt
    shift = -diff_coef[:, None] * gc
    shift[gam < SHIFT_SURFACE_LO] = 0.0

    surf = (gam >= SHIFT_SURFACE_LO) & (gam < SHIFT_SURFACE_HI)
    gn = np.linalg.norm(gg, axis=1)
    ok = surf & (gn > 0.0)
    nvec = np.zeros_like(gg)
    nvec[ok] = -gg[ok] / gn[ok, None]
    dot = np.sum(shift[ok] * nvec[ok], axis=1)
    shift[ok] -= dot[:, None] * nvec[ok]
    shift[surf & (gn == 0.0)] = 0.0

    mag = np.linalg.norm(shift, axis=1)
    cap = SHIFT_MAX_FRACTION * dp
    over = mag > cap
    shift[over] *= (cap / mag[over])[:, None]
    return shift, gam, gg, gc


def evaluate_step0_block(case: dict, dt: float) -> dict:
    """Evaluate exact `kernels/wcsph.cu` step-0 formulas on the uniform translating t = 0 block."""
    dp = case["spacing_m"]
    h = case["wcsph"]["h_ratio"] * dp
    rho0 = case["density_kg_m3"]
    c0 = case["sound_speed_m_s"]
    g = case["wcsph"]["gravity_m_s2"]
    deep = case["slab_layers"] * dp
    coef = case["wcsph"]["particle_shifting"]
    delta = case["wcsph"]["density_diffusion_delta"]
    mass = rho0 * (dp**3)
    vol = mass / rho0
    alpha = wendland_alpha(h)
    sigma0 = lattice_number_density(dp, h)
    w_dp = float(wendland_w(np.array([dp]), h, alpha)[0])
    v0 = np.array([case["initial_velocity_m_s"][0], case["initial_velocity_m_s"][1], 0.0], dtype=np.float64)
    u0 = float(np.linalg.norm(v0))

    nx = round(case["column_m"][0] / dp)
    ny = round(case["column_m"][1] / dp)
    nz = case["slab_layers"]
    kk, jj, ii = np.meshgrid(np.arange(nz), np.arange(ny), np.arange(nx), indexing="ij")
    ii, jj, kk = ii.ravel(), jj.ravel(), kk.ravel()
    x0 = np.column_stack(
        [
            case["column_origin_m"][0] + (ii + 0.5) * dp,
            case["column_origin_m"][1] + (jj + 0.5) * dp,
            (kk + 0.5) * dp,
        ]
    )

    # All 10 z-layers are identical by z-periodicity; evaluate on k = 0 (800 columns) using full 3D tree.
    tree = cKDTree(x0, boxsize=[10.0, 10.0, deep])
    n_layer = nx * ny
    gam = np.zeros(n_layer)
    ksum = np.zeros(n_layer)
    shift = np.zeros((n_layer, 3))
    drho_riem = np.zeros(n_layer)
    drho_delta = np.zeros(n_layer)

    for idx in range(n_layer):
        nbs = tree.query_ball_point(x0[idx], 2.0 * h)
        d = x0[nbs] - x0[idx]
        d[:, 2] -= deep * np.rint(d[:, 2] / deep)
        r = np.linalg.norm(d, axis=1)
        mask = (r > 1e-12 * h) & (r < 2.0 * h)
        d, r = d[mask], r[mask]
        w_val = wendland_w(r, h, alpha)
        dw_val = wendland_dw(r, h, alpha)

        gam[idx] = vol * alpha + float((vol * w_val).sum())
        ksum[idx] = (alpha + float(w_val.sum())) / sigma0

        gfac = -vol * dw_val / r
        tfac = 1.0 + 0.2 * (w_val / w_dp) ** 4
        gg = (gfac[:, None] * d).sum(axis=0)
        gc = ((gfac * tfac)[:, None] * d).sum(axis=0)

        if gam[idx] >= SHIFT_SURFACE_LO:
            e = -(coef * h * u0 * dt) * gc
            if gam[idx] < SHIFT_SURFACE_HI:
                gn = float(np.linalg.norm(gg))
                if gn > 0.0:
                    nvec = -gg / gn
                    e = e - float(np.dot(e, nvec)) * nvec
                else:
                    e = np.zeros(3)
            em = float(np.linalg.norm(e))
            if em > SHIFT_MAX_FRACTION * dp:
                e *= (SHIFT_MAX_FRACTION * dp) / em
            shift[idx] = e

        # Hydrostatic-bias density rate at t = 0: p_i = p_j = 0, u_i = u_j, g = (0, -g, 0)
        gdx = -g * d[:, 1]
        drho_riem[idx] = float((2.0 * rho0 * vol * (-0.5 * gdx / c0) * (-dw_val)).sum())
        psi = -rho0 * gdx / (c0**2)
        drho_delta[idx] = float((delta * h * c0 * 2.0 * psi * vol * (-dw_val) / r).sum())

    dp_riem = (c0**2) * drho_riem * dt
    dp_delta = (c0**2) * drho_delta * dt
    dp_tot = dp_riem + dp_delta

    ii0 = ii[:n_layer]
    jj0 = jj[:n_layer]
    di0 = np.minimum(ii0, nx - 1 - ii0)
    dj0 = np.minimum(jj0, ny - 1 - jj0)
    d_edge0 = np.minimum(di0, dj0)

    def sample_point(i_pt: int, j_pt: int) -> dict:
        idx = j_pt * nx + i_pt
        return {
            "i": i_pt,
            "j": j_pt,
            "gamma": float(gam[idx]),
            "ksum": float(ksum[idx]),
            "shift_dp": [float(shift[idx, ax] / dp) for ax in range(3)],
            "shift_mag_dp": float(np.linalg.norm(shift[idx]) / dp),
            "dp_riem_pa_per_step": float(dp_riem[idx]),
            "dp_delta_pa_per_step": float(dp_delta[idx]),
            "dp_total_pa_per_step": float(dp_tot[idx]),
        }

    shift_mag_dp = np.linalg.norm(shift, axis=1) / dp
    worst_shift_idx = int(np.argmax(shift_mag_dp))

    return {
        "sigma0_dp3": float(sigma0 * (dp**3)),
        "self_weight_v_w0": float(vol * alpha),
        "identically_zero_at_step0": {
            "pressure_momentum_force": "p_i = p_j = 0 and u_L - u_R = 0 => p* = 0, fp = 0 everywhere",
            "viscous_force_morris_and_central": "u_i - u_j = 0 everywhere => fv = 0 for both viscosity forms",
            "advective_continuity": "u_L = u_R => u_L - 0.5*(u_L + u_R) = 0 everywhere",
            "density_reset_two_sided": (
                "steps_done=0 triggers reset, but interior has ksum=1.000000 (target=rho0) and "
                "Marrone 2h surface band has ksum<=1.0 with one-sided max(rho0, rho0*ksum)=rho0 => drho=0 everywhere"
            ),
            "interior_shift_d_edge_ge_2_max_dp": float(shift_mag_dp[d_edge0 >= 2].max()),
            "interior_dp_d_edge_ge_2_max_pa": float(np.abs(dp_tot[d_edge0 >= 2]).max()),
            "interior_ksum_d_edge_ge_2_max_err": float(np.abs(ksum[d_edge0 >= 2] - 1.0).max()),
        },
        "gamma_counts_per_layer": {
            "lt_surf_lo_0_4": int((gam < SHIFT_SURFACE_LO).sum()),
            "between_0_4_and_0_9": int(((gam >= SHIFT_SURFACE_LO) & (gam < SHIFT_SURFACE_HI)).sum()),
            "ge_surf_hi_0_9": int((gam >= SHIFT_SURFACE_HI).sum()),
        },
        "shift_summary_step0": {
            "nonzero_columns_per_layer": int((shift_mag_dp > 1e-12).sum()),
            "layer0_face_shift_dp": float(shift_mag_dp[0 * nx + 20]),
            "layer0_corner_adj_shift_dp": float(shift_mag_dp[0 * nx + 1]),
            "layer1_face_shift_dp": float(shift_mag_dp[1 * nx + 20]),
            "layer1_corner_shift_dp": float(shift_mag_dp[1 * nx + 1]),
            "max_shift_dp": float(shift_mag_dp[worst_shift_idx]),
            "max_shift_at_ij": [int(ii0[worst_shift_idx]), int(jj0[worst_shift_idx])],
            "sum_shift_all_columns_dp": [float(shift[:, ax].sum() / dp) for ax in range(3)],
            "layer1_gamma_face": float(gam[1 * nx + 20]),
            "layer1_gamma_corner": float(gam[1 * nx + 1]),
            "layer0_gamma_face": float(gam[0 * nx + 20]),
            "layer0_gamma_corner": float(gam[0 * nx + 0]),
            "steps_for_1dp_at_step0_corner_rate": float(1.0 / shift_mag_dp[worst_shift_idx]),
        },
        "hydrostatic_bias_summary_step0": {
            "bottom_face_dp_riem_pa_per_step": float(dp_riem[0 * nx + 20]),
            "bottom_face_dp_delta_pa_per_step": float(dp_delta[0 * nx + 20]),
            "bottom_face_dp_total_pa_per_step": float(dp_tot[0 * nx + 20]),
            "top_face_dp_total_pa_per_step": float(dp_tot[(ny - 1) * nx + 20]),
            "layer1_bottom_dp_total_pa_per_step": float(dp_tot[1 * nx + 20]),
            "layer1_top_dp_total_pa_per_step": float(dp_tot[(ny - 2) * nx + 20]),
        },
        "representative_points": [
            sample_point(0, 0),
            sample_point(1, 0),
            sample_point(20, 0),
            sample_point(1, 1),
            sample_point(20, 1),
            sample_point(2, 2),
            sample_point(20, 10),
            sample_point(20, 18),
            sample_point(20, 19),
            sample_point(1, 18),
        ],
    }


def analyse_run(record_path: pathlib.Path, compute_shift_series: bool = True) -> dict:
    """Full trajectory analysis of one archived `blob_flight` run."""
    rec = json.loads(record_path.read_text())
    case = rec["case"]
    derived = rec["dam_break"]["derived"]
    dp = case["spacing_m"]
    deep = case["slab_layers"] * dp
    g = case["wcsph"]["gravity_m_s2"]
    dt = derived["dt_s"]
    mass = derived["particle_mass_kg"]
    v0 = np.array([case["initial_velocity_m_s"][0], case["initial_velocity_m_s"][1], 0.0], dtype=np.float64)

    nx = round(case["column_m"][0] / dp)
    ny = round(case["column_m"][1] / dp)
    nz = case["slab_layers"]
    kk, jj, ii = np.meshgrid(np.arange(nz), np.arange(ny), np.arange(nx), indexing="ij")
    ii, jj, kk = ii.ravel(), jj.ravel(), kk.ravel()
    di = np.minimum(ii, nx - 1 - ii)
    dj = np.minimum(jj, ny - 1 - jj)
    d_edge = np.minimum(di, dj)

    files = [record_path.with_name("record_states") / f"state_{k:04d}.bin" for k in range(len(case["state_times_s"]))]
    times_list, states_list = [], []
    for f in files:
        t, a = read_state(f)
        times_list.append(t)
        states_list.append(a)
    times = np.array(times_list, dtype=np.float64)
    pos, vel, pres = unwrap_trajectory(states_list, deep)
    dec = decompose_displacements(times, pos, vel, dp)

    com = dec["com"]
    vcom = dec["vcom"]
    vrel = dec["vrel"]
    total_disp_dp = dec["total_disp_dp"]
    vel_disp_dp = dec["vel_disp_dp"]
    shift_disp_dp = dec["shift_disp_dp"]

    parab = np.column_stack([v0[0] * times, v0[1] * times - 0.5 * g * (times**2), np.zeros_like(times)])
    v_exact = np.column_stack([np.full_like(times, v0[0]), v0[1] - g * times, np.zeros_like(times)])
    com_err_dp = (com - parab) / dp
    vcom_err_mm_s = (vcom - v_exact) * 1e3

    time_series = []
    mean_sy_per_step_dp = np.zeros(len(times), dtype=np.float64)
    for s in range(len(times)):
        off = np.linalg.norm(total_disp_dp[s], axis=1)
        vel_off = np.linalg.norm(vel_disp_dp[s], axis=1)
        sh_off = np.linalg.norm(shift_disp_dp[s], axis=1)
        vrel2 = np.sum(vrel[s] ** 2, axis=1)
        ke_mj = 0.5 * mass * float(vrel2.sum()) * 1e3
        rms_vrel = math.sqrt(float(vrel2.mean())) * 1e3
        max_vrel = math.sqrt(float(vrel2.max())) * 1e3
        lx = float(np.ptp(states_list[s][:, 0])) / dp
        ly = float(np.ptp(states_list[s][:, 1])) / dp
        if compute_shift_series:
            sh_inst, _gam, _gg, _gc = eval_shift_on_state(states_list[s], case, dt)
            mean_sy_per_step_dp[s] = float(sh_inst[:, 1].mean() / dp)
        time_series.append(
            {
                "t_s": float(times[s]),
                "worst_place_off_spacings": float(off.max()),
                "rms_place_off_spacings": float(math.sqrt(float((off**2).mean()))),
                "particles_gt_1dp": int((off > 1.0).sum()),
                "fraction_gt_1dp": float((off > 1.0).mean()),
                "rms_vel_disp_dp": float(math.sqrt(float((vel_off**2).mean()))),
                "rms_shift_disp_dp": float(math.sqrt(float((sh_off**2).mean()))),
                "max_vel_disp_dp": float(vel_off.max()),
                "max_shift_disp_dp": float(sh_off.max()),
                "z_rms_disp_dp": float(math.sqrt(float((total_disp_dp[s, :, 2] ** 2).mean()))),
                "block_length_dp": lx,
                "block_height_dp": ly,
                "p_min_pa": float(pres[s].min()),
                "p_mean_pa": float(pres[s].mean()),
                "p_max_pa": float(pres[s].max()),
                "p_bottom_minus_top_pa": float(pres[s, jj < ny // 2].mean() - pres[s, jj >= ny // 2].mean()),
                "ke_com_mj": ke_mj,
                "rms_vrel_mm_s": rms_vrel,
                "max_vrel_mm_s": max_vrel,
                "centre_off_parabola_spacings": float(np.linalg.norm(com_err_dp[s])),
                "com_err_dp": [float(com_err_dp[s, ax]) for ax in range(3)],
                "vcom_err_mm_s": [float(vcom_err_mm_s[s, ax]) for ax in range(3)],
                "mean_instantaneous_sy_dp_per_step": float(mean_sy_per_step_dp[s]),
            }
        )

    # Final-state (t = 0.3 s) anatomy
    disp_end = total_disp_dp[-1]
    vel_end = vel_disp_dp[-1]
    sh_end = shift_disp_dp[-1]
    off_end = np.linalg.norm(disp_end, axis=1)
    gt1 = off_end > 1.0

    r0 = pos[0, :, :2] - pos[0, :, :2].mean(axis=0)
    r0_norm = np.linalg.norm(r0, axis=1)
    rhat = r0 / np.maximum(r0_norm[:, None], 1e-12)
    rad_disp = np.sum(disp_end[:, :2] * rhat, axis=1)
    tan_disp = np.abs(disp_end[:, 0] * (-rhat[:, 1]) + disp_end[:, 1] * rhat[:, 0])

    by_depth = []
    for d_val in range(ny // 2):
        m = d_edge == d_val
        if not m.any():
            continue
        by_depth.append(
            {
                "d_edge": int(d_val),
                "n_total": int(m.sum()),
                "n_gt_1dp": int((gt1 & m).sum()),
                "max_off_dp": float(off_end[m].max()),
                "rms_off_dp": float(math.sqrt(float((off_end[m] ** 2).mean()))),
                "mean_rad_disp_dp": float(rad_disp[m].mean()),
            }
        )

    near_corner = (di <= 3) & (dj <= 3)
    order = np.argsort(off_end)[::-1]
    top_particles = []
    for idx in order[:10]:
        idx = int(idx)
        top_particles.append(
            {
                "id": idx,
                "ijk": [int(ii[idx]), int(jj[idx]), int(kk[idx])],
                "d_edge": int(d_edge[idx]),
                "off_dp": float(off_end[idx]),
                "total_disp_dp": [float(disp_end[idx, ax]) for ax in range(3)],
                "vel_disp_dp": [float(vel_end[idx, ax]) for ax in range(3)],
                "vel_disp_norm_dp": float(np.linalg.norm(vel_end[idx])),
                "shift_disp_dp": [float(sh_end[idx, ax]) for ax in range(3)],
                "shift_disp_norm_dp": float(np.linalg.norm(sh_end[idx])),
                "rad_disp_dp": float(rad_disp[idx]),
                "p_end_pa": float(pres[-1, idx]),
            }
        )

    # COM offset budget at t = 0.3 s
    symp_y_dp = -0.5 * g * dt * times[-1] / dp
    shift_integral_y_dp = float(np.trapezoid(mean_sy_per_step_dp / dt, times)) if compute_shift_series else None
    reconstructed_y_dp = (symp_y_dp + shift_integral_y_dp) if shift_integral_y_dp is not None else None
    com_y_dp = float(com_err_dp[-1, 1])

    worst_row = max(time_series, key=lambda r: r["worst_place_off_spacings"])
    centre_row = max(time_series, key=lambda r: r["centre_off_parabola_spacings"])

    return {
        "record_sha256": sha256_file(record_path),
        "states_sha256": sha256_files(files),
        "probes_sha256": sha256_file(record_path.with_name("record_probes.csv")),
        "code_revision": rec["code_revision"],
        "viscosity_form": case["wcsph"]["viscosity_form"],
        "viscous_cfl": case["wcsph"]["viscous_cfl"],
        "headline": {
            "worst_place_off_spacings": worst_row["worst_place_off_spacings"],
            "worst_place_off_at_s": round(worst_row["t_s"], 4),
            "centre_off_parabola_spacings": centre_row["centre_off_parabola_spacings"],
            "centre_worst_at_s": round(centre_row["t_s"], 4),
            "particles_beyond_one_spacing_at_the_end": time_series[-1]["particles_gt_1dp"],
            "rms_place_off_at_the_end_spacings": time_series[-1]["rms_place_off_spacings"],
            "pressure_lowest_pa": min(r["p_min_pa"] for r in time_series),
            "pressure_highest_pa": max(r["p_max_pa"] for r in time_series),
        },
        "time_series": time_series,
        "region_breakdown_end": {
            "by_depth": by_depth,
            "layer0_and_1_gt_1dp": int((gt1 & (d_edge <= 1)).sum()),
            "layer1_gt_1dp": int((gt1 & (d_edge == 1)).sum()),
            "layer1_share_of_gt_1dp": float((gt1 & (d_edge == 1)).sum() / max(int(gt1.sum()), 1)),
            "near_corner_di_dj_le_3": {
                "n_total": int(near_corner.sum()),
                "n_gt_1dp": int((gt1 & near_corner).sum()),
                "share_of_gt_1dp": float((gt1 & near_corner).sum() / max(int(gt1.sum()), 1)),
                "max_off_dp": float(off_end[near_corner].max()),
            },
            "away_from_corner": {
                "n_total": int((~near_corner).sum()),
                "n_gt_1dp": int((gt1 & (~near_corner)).sum()),
                "max_off_dp": float(off_end[~near_corner].max()),
            },
            "by_half_gt_1dp": {
                "bottom_j_lt_10": int((gt1 & (jj < ny // 2)).sum()),
                "top_j_ge_10": int((gt1 & (jj >= ny // 2)).sum()),
                "left_i_lt_20": int((gt1 & (ii < nx // 2)).sum()),
                "right_i_ge_20": int((gt1 & (ii >= nx // 2)).sum()),
            },
            "gt_1dp_per_z_layer": [int((gt1 & (kk == k)).sum()) for k in range(nz)],
            "directional_gt_1dp": {
                "mean_rad_disp_dp": float(rad_disp[gt1].mean()),
                "outward_count": int((rad_disp[gt1] > 0).sum()),
                "inward_count": int((rad_disp[gt1] < 0).sum()),
                "mean_abs_tan_xy_dp": float(tan_disp[gt1].mean()),
                "mean_abs_dz_dp": float(np.abs(disp_end[gt1, 2]).mean()),
            },
        },
        "displacement_budget_end": {
            "global_rms_total_dp": time_series[-1]["rms_place_off_spacings"],
            "global_rms_vel_dp": time_series[-1]["rms_vel_disp_dp"],
            "global_rms_shift_dp": time_series[-1]["rms_shift_disp_dp"],
            "worst_particle": top_particles[0],
            "top_10_particles": top_particles,
        },
        "com_offset_budget_end": {
            "com_err_dp": [float(com_err_dp[-1, ax]) for ax in range(3)],
            "com_err_norm_dp": float(np.linalg.norm(com_err_dp[-1])),
            "max_abs_vcom_err_mm_s": float(np.abs(vcom_err_mm_s).max()),
            "symplectic_kick_drift_y_dp": float(symp_y_dp),
            "symplectic_share_of_y_err": float(symp_y_dp / com_y_dp),
            "shift_integral_y_dp": shift_integral_y_dp,
            "shift_integral_share_of_y_err": float(shift_integral_y_dp / com_y_dp) if shift_integral_y_dp is not None else None,
            "reconstructed_y_dp": reconstructed_y_dp,
            "residual_y_dp": float(com_y_dp - reconstructed_y_dp) if reconstructed_y_dp is not None else None,
        },
        "_plot_cache": {
            "times": times,
            "pos": pos,
            "pres": pres,
            "total_disp_dp": total_disp_dp,
            "vel_disp_dp": vel_disp_dp,
            "shift_disp_dp": shift_disp_dp,
            "com": com,
            "dp": dp,
            "kk": kk,
        },
    }


def render_slices_figure(morris_res: dict, central_res: dict, out_path: pathlib.Path):
    """Render deterministic inline 2D particle spatial slices + advective-vs-shift budget."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    fig, axes = plt.subplots(3, 3, figsize=(13.5, 10.5), dpi=150)
    fig.suptitle(
        "M1-118 blob_flight: 2D particle slices (COM frame) and displacement mechanism\n"
        "LLM-built (R26/A85), not expert-reviewed",
        fontsize=12,
        fontweight="bold",
        y=0.98,
    )

    sample_indices = [0, 10, 20]  # t = 0.000, 0.150, 0.300 s
    rows = [("Locked morris", morris_res), ("monaghan_central", central_res)]
    sc_disp = None

    for r_idx, (label, res) in enumerate(rows):
        cache = res["_plot_cache"]
        dp = cache["dp"]
        times = cache["times"]
        pos = cache["pos"]
        com = cache["com"]
        total_disp = cache["total_disp_dp"]
        x0_mid = pos[0, :, :2].mean(axis=0)

        for c_idx, s in enumerate(sample_indices):
            ax = axes[r_idx, c_idx]
            xy = (pos[s, :, :2] - (x0_mid + com[s, :2])) / dp
            off = np.linalg.norm(total_disp[s], axis=1)
            # Sort so largest displacements plot on top
            ord_s = np.argsort(off)
            sc_disp = ax.scatter(
                xy[ord_s, 0],
                xy[ord_s, 1],
                c=off[ord_s],
                cmap="viridis",
                vmin=0.0,
                vmax=1.7,
                s=5.5,
                linewidths=0.0,
                rasterized=True,
            )
            gt1 = off > 1.0
            if gt1.any():
                ax.scatter(
                    xy[gt1, 0],
                    xy[gt1, 1],
                    facecolors="none",
                    edgecolors="#ff3333",
                    s=18.0,
                    linewidths=0.6,
                    label=f"> 1.0 dp ({int(gt1.sum())})",
                )
            w_idx = int(np.argmax(off))
            if off[w_idx] > 0.0:
                ax.scatter(
                    [xy[w_idx, 0]],
                    [xy[w_idx, 1]],
                    facecolors="none",
                    edgecolors="#ffffff",
                    s=65.0,
                    linewidths=1.4,
                    zorder=5,
                )
            ax.add_patch(
                Rectangle(
                    (-20.0, -10.0),
                    40.0,
                    20.0,
                    fill=False,
                    edgecolor="#222222",
                    linestyle="--",
                    linewidth=0.8,
                )
            )
            ax.set_aspect("equal")
            ax.set_xlim(-22.5, 22.5)
            ax.set_ylim(-12.5, 12.5)
            ax.set_title(
                f"{label} | t = {times[s]:.3f} s\n"
                f"worst = {off[w_idx]:.3f} dp, >1 dp: {int(gt1.sum())}",
                fontsize=9.5,
            )
            if c_idx == 0:
                ax.set_ylabel("y - y_com [dp]", fontsize=9)
            ax.set_xlabel("x - x_com [dp]", fontsize=9)
            ax.tick_params(labelsize=8)

    # Row 3, Col 0 & 1: 2D pressure slices (morris, mid-layer k=4) at t=0.015 s and t=0.300 s
    cache_m = morris_res["_plot_cache"]
    dp_m = cache_m["dp"]
    x0_mid_m = cache_m["pos"][0, :, :2].mean(axis=0)
    k_mask = cache_m["kk"] == 4
    sc_pres = None
    for c_idx, s in enumerate([1, 20]):
        ax = axes[2, c_idx]
        xy = (cache_m["pos"][s, k_mask, :2] - (x0_mid_m + cache_m["com"][s, :2])) / dp_m
        p_val = cache_m["pres"][s, k_mask]
        sc_pres = ax.scatter(
            xy[:, 0],
            xy[:, 1],
            c=p_val,
            cmap="coolwarm",
            vmin=-500.0,
            vmax=500.0,
            s=10.0,
            linewidths=0.0,
            rasterized=True,
        )
        ax.add_patch(
            Rectangle(
                (-20.0, -10.0),
                40.0,
                20.0,
                fill=False,
                edgecolor="#222222",
                linestyle="--",
                linewidth=0.8,
            )
        )
        ax.set_aspect("equal")
        ax.set_xlim(-22.5, 22.5)
        ax.set_ylim(-12.5, 12.5)
        ax.set_title(
            f"morris pressure (layer k=4) | t = {cache_m['times'][s]:.3f} s\n"
            f"range [{p_val.min():+.0f}, {p_val.max():+.0f}] Pa",
            fontsize=9.5,
        )
        ax.set_xlabel("x - x_com [dp]", fontsize=9)
        if c_idx == 0:
            ax.set_ylabel("y - y_com [dp]", fontsize=9)
        ax.tick_params(labelsize=8)

    # Row 3, Col 2: Advective vs Shifting displacement time series
    ax_ts = axes[2, 2]
    t_m = [r["t_s"] for r in morris_res["time_series"]]
    ax_ts.plot(t_m, [r["worst_place_off_spacings"] for r in morris_res["time_series"]], "k-", lw=1.8, label="morris worst total")
    ax_ts.plot(t_m, [r["max_shift_disp_dp"] for r in morris_res["time_series"]], "r--", lw=1.4, label="morris max shift")
    ax_ts.plot(t_m, [r["worst_place_off_spacings"] for r in central_res["time_series"]], "b-", lw=1.5, label="central worst total")
    ax_ts.plot(t_m, [r["rms_shift_disp_dp"] for r in morris_res["time_series"]], "m:", lw=1.4, label="morris RMS shift")
    ax_ts.plot(t_m, [r["rms_vel_disp_dp"] for r in morris_res["time_series"]], "g-.", lw=1.4, label="morris RMS advective")
    ax_ts.axhline(1.0, color="#666666", ls=":", lw=1.0, label="limit = 1.0 dp")
    ax_ts.set_title("Displacement budget: shifting vs advection", fontsize=9.5)
    ax_ts.set_xlabel("time [s]", fontsize=9)
    ax_ts.set_ylabel("displacement [dp]", fontsize=9)
    ax_ts.set_xlim(0.0, 0.305)
    ax_ts.set_ylim(0.0, 1.85)
    ax_ts.grid(True, alpha=0.3)
    ax_ts.legend(fontsize=7.5, loc="upper left", frameon=True)
    ax_ts.tick_params(labelsize=8)

    fig.subplots_adjust(left=0.06, right=0.90, top=0.90, bottom=0.06, wspace=0.22, hspace=0.36)
    cax1 = fig.add_axes([0.92, 0.38, 0.015, 0.50])
    cb1 = fig.colorbar(sc_disp, cax=cax1)
    cb1.set_label("displacement from rigid place [dp]", fontsize=9)
    cax2 = fig.add_axes([0.92, 0.06, 0.015, 0.23])
    cb2 = fig.colorbar(sc_pres, cax=cax2)
    cb2.set_label("pressure [Pa]", fontsize=9)

    fig.savefig(out_path, dpi=150, metadata={"Software": "M1-118 blob_flight_cause/analyse.py"})
    plt.close(fig)


def run_analysis(data_dir: pathlib.Path, out_dir: pathlib.Path, render_slices: bool = False) -> dict:
    sys.path.insert(0, str(REPO_ROOT / "validation/metrics/small_set"))
    import judges

    rp_control = data_dir / "full_set_options/control/blob_flight/record.json"
    rp_full = data_dir / "full_set_options/full/blob_flight/record.json"
    rp_central_without = data_dir / "central_set/run1/blob_flight_without/record.json"
    rp_central_with = data_dir / "central_set/run1/blob_flight_with/record.json"

    rec_ctrl = json.loads(rp_control.read_text())
    case_ctrl = rec_ctrl["case"]
    dt_ctrl = rec_ctrl["dam_break"]["derived"]["dt_s"]

    morris_res = analyse_run(rp_control, compute_shift_series=True)
    central_res = analyse_run(rp_central_with, compute_shift_series=True)

    # Bit-identity verification across control, full, and central_without
    def states_and_probes_sha(rp: pathlib.Path):
        c = json.loads(rp.read_text())["case"]
        fs = [rp.with_name("record_states") / f"state_{k:04d}.bin" for k in range(len(c["state_times_s"]))]
        return sha256_files(fs), sha256_file(rp.with_name("record_probes.csv"))

    sh_ctrl, pr_ctrl = morris_res["states_sha256"], morris_res["probes_sha256"]
    sh_full, pr_full = states_and_probes_sha(rp_full)
    sh_cwo, pr_cwo = states_and_probes_sha(rp_central_without)

    # Exact reproduction of judges.flight()
    j_morris = judges.flight(rp_control, {})
    j_central = judges.flight(rp_central_with, {})

    def judge_diff(ours: dict, j: dict) -> dict:
        keys = [
            "worst_place_off_spacings",
            "centre_off_parabola_spacings",
            "rms_place_off_at_the_end_spacings",
            "particles_beyond_one_spacing_at_the_end",
        ]
        diffs = {k: abs(float(ours["headline"][k]) - float(j[k])) for k in keys}
        return {
            "judges_flight": {k: j[k] for k in keys},
            "analyse_py": {k: ours["headline"][k] for k in keys},
            "abs_diff": diffs,
            "max_abs_diff": max(diffs.values()),
        }

    step0 = evaluate_step0_block(case_ctrl, dt_ctrl)

    # Morris vs monaghan_central comparison
    m_h, c_h = morris_res["headline"], central_res["headline"]
    m_end, c_end = morris_res["time_series"][-1], central_res["time_series"][-1]
    comparison = {
        "worst_place_off_delta_dp": c_h["worst_place_off_spacings"] - m_h["worst_place_off_spacings"],
        "worst_place_off_rel_change_pct": 100.0
        * (c_h["worst_place_off_spacings"] - m_h["worst_place_off_spacings"])
        / m_h["worst_place_off_spacings"],
        "rms_place_off_rel_change_pct": 100.0
        * (c_h["rms_place_off_at_the_end_spacings"] - m_h["rms_place_off_at_the_end_spacings"])
        / m_h["rms_place_off_at_the_end_spacings"],
        "particles_gt_1dp_rel_change_pct": 100.0
        * (c_h["particles_beyond_one_spacing_at_the_end"] - m_h["particles_beyond_one_spacing_at_the_end"])
        / m_h["particles_beyond_one_spacing_at_the_end"],
        "block_length_expansion_dp": {
            "morris": m_end["block_length_dp"] - 39.0,
            "monaghan_central": c_end["block_length_dp"] - 39.0,
        },
        "block_height_expansion_dp": {
            "morris": m_end["block_height_dp"] - 19.0,
            "monaghan_central": c_end["block_height_dp"] - 19.0,
        },
        "central_exceeds_morris_at_t_0_180s": {
            "morris_worst_dp": morris_res["time_series"][12]["worst_place_off_spacings"],
            "central_worst_dp": central_res["time_series"][12]["worst_place_off_spacings"],
        },
        "continuum_longitudinal_viscosity_ratio_central_over_morris": 3.0,
        "continuum_bulk_viscosity_over_mu": {"morris": 0.0, "monaghan_central": 5.0 / 3.0},
    }

    slices_rel_path = "slices_blob_flight.png"
    if render_slices:
        out_dir.mkdir(parents=True, exist_ok=True)
        render_slices_figure(morris_res, central_res, out_dir / slices_rel_path)

    # Strip internal plot cache before serialising
    morris_clean = {k: v for k, v in morris_res.items() if not k.startswith("_")}
    central_clean = {k: v for k, v in central_res.items() if not k.startswith("_")}

    summary = {
        "meta": {
            "attribution": "LLM-built (R26/A85), not expert-reviewed",
            "case": "blob_flight",
            "item": "M1-118",
            "spacing_m": case_ctrl["spacing_m"],
            "h_m": case_ctrl["wcsph"]["h_ratio"] * case_ctrl["spacing_m"],
            "density_kg_m3": case_ctrl["density_kg_m3"],
            "sound_speed_m_s": case_ctrl["sound_speed_m_s"],
            "gravity_m_s2": case_ctrl["wcsph"]["gravity_m_s2"],
            "dt_s": dt_ctrl,
            "steps": rec_ctrl["dam_break"]["derived"]["steps"],
            "initial_velocity_m_s": case_ctrl["initial_velocity_m_s"],
            "particle_shifting": case_ctrl["wcsph"]["particle_shifting"],
            "shift_surface_lo": SHIFT_SURFACE_LO,
            "shift_surface_hi": SHIFT_SURFACE_HI,
            "shift_max_fraction_dp": SHIFT_MAX_FRACTION,
            "density_diffusion_delta": case_ctrl["wcsph"]["density_diffusion_delta"],
            "density_reset_interval_steps": case_ctrl["wcsph"]["density_reset_interval_steps"],
            "density_reset_relaxation": case_ctrl["wcsph"]["density_reset_relaxation"],
            "density_reset_two_sided": case_ctrl["wcsph"]["density_reset_two_sided"],
            "slices_figure": slices_rel_path,
        },
        "archived_bit_identity": {
            "control_vs_full_states_identical": sh_ctrl == sh_full,
            "control_vs_full_probes_identical": pr_ctrl == pr_full,
            "control_vs_central_without_states_identical": sh_ctrl == sh_cwo,
            "control_vs_central_without_probes_identical": pr_ctrl == pr_cwo,
            "morris_states_sha256": sh_ctrl,
            "morris_probes_sha256": pr_ctrl,
            "monaghan_central_states_sha256": central_clean["states_sha256"],
            "monaghan_central_probes_sha256": central_clean["probes_sha256"],
        },
        "judge_reproduction": {
            "morris": judge_diff(morris_clean, j_morris),
            "monaghan_central": judge_diff(central_clean, j_central),
        },
        "step0_exact_kernel": step0,
        "runs": {
            "morris": morris_clean,
            "monaghan_central": central_clean,
        },
        "morris_vs_central_comparison": comparison,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description="Offline root-cause analysis for M1-118 blob_flight.")
    parser.add_argument("--data-dir", type=pathlib.Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--render-slices", action="store_true", help="Render slices_blob_flight.png.")
    args = parser.parse_args()
    summary = run_analysis(args.data_dir, args.out_dir, render_slices=args.render_slices)
    m_h = summary["runs"]["morris"]["headline"]
    c_h = summary["runs"]["monaghan_central"]["headline"]
    print(
        f"blob_flight_cause: morris worst={m_h['worst_place_off_spacings']:.6f} dp "
        f"(centre={m_h['centre_off_parabola_spacings']:.6f} dp, >1dp={m_h['particles_beyond_one_spacing_at_the_end']}); "
        f"central worst={c_h['worst_place_off_spacings']:.6f} dp "
        f"(centre={c_h['centre_off_parabola_spacings']:.6f} dp, >1dp={c_h['particles_beyond_one_spacing_at_the_end']})"
    )


if __name__ == "__main__":
    main()
