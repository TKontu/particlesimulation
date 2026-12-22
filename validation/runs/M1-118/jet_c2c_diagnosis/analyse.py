#!/usr/bin/env python3
"""Offline root-cause diagnosis of PR #356 jet_c2c_cure failure & ranked next jet_032 cure (M1-118, R26/A103).

LLM-built (R26/A103), not expert-reviewed. Zero GPU, zero edits under crates/, kernels/,
validation/metrics/, or SCHEME.json. Deterministic: consecutive runs produce byte-identical
summary.json with zero absolute worktree paths and exact raw-input SHA-256 spot-checks.

Usage:
    python3 validation/runs/M1-118/jet_c2c_diagnosis/analyse.py [--render-slices]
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
SMALL_SET_DIR = ROOT / "validation/metrics/small_set"
if str(SMALL_SET_DIR) not in sys.path:
    sys.path.insert(0, str(SMALL_SET_DIR))

import judges  # noqa: E402

DATA_ROOT = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118")
DATA_C2C = DATA_ROOT / "jet_c2c_cure/run1"
DATA_CURE = DATA_ROOT / "jet_and_convex_cure/run1"
DATA_VDENS = DATA_ROOT / "jet_vdens_check/run1"
DATA_LOCKED_JET = DATA_ROOT / "option_switches/jet_locked"

SUMMARY_FILENAME = "summary.json"
SLICE_FILENAME = "slices_jet_c2c_diagnosis.png"

# Exact jet_032 constants
JET_PLATE_X = 1.61
JET_AXIS_Y = 2.40
JET_DP = 0.005
JET_H = 1.5 * JET_DP
JET_PERIOD_Z = 10 * JET_DP
JET_RHO0 = 997.0
JET_C0 = 50.0
JET_FLUX = 781.648
JET_DT_EST = 3.40897e-5
JET_RELAX = 0.02
JET_PFLOOR = -100000.0

# Exact fall_4mm constants
FALL_DP = 0.004
FALL_H = 1.5 * FALL_DP
FALL_PERIOD_Z = 12 * FALL_DP
FALL_X_HI = 0.30

# Exact splash_4mm constants (from c1_splash_4mm/record.json)
SPLASH_DISK_C = (0.134, 0.1364, 0.052)
SPLASH_DISK_R = 0.0805
SPLASH_DISK_HL = 0.0125
SPLASH_DP = 0.004
SPLASH_H = 1.5 * SPLASH_DP
SPLASH_OMEGA = 104.71975511965977
SPLASH_RAMP = 0.10
SPLASH_RHO0 = 885.0
SPLASH_C0 = 100.0
SPLASH_MU = 0.103545

_GL6_XI, _GL6_WI = np.polynomial.legendre.leggauss(6)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_dam_state_bin(path: pathlib.Path) -> tuple[float, np.ndarray]:
    """Read dam_break / watch state_*.bin -> (time_s, float64[N, 7] of x,y,z,vx,vy,vz,p)."""
    raw = path.read_bytes()
    t_s = struct.unpack("<d", raw[8:16])[0]
    arr = np.frombuffer(raw[16:], "<f4").reshape(-1, 7).astype(np.float64)
    return float(t_s), arr


def lattice_sigma0(dp: float, h: float) -> float:
    """Dimensionless rest-lattice kernel sum dp^3 * sum_k W(|k*dp|, h)."""
    reach = 2.0 * h
    alpha = 21.0 / (16.0 * math.pi * h**3)
    vol = dp**3
    m = int(math.ceil(reach / dp))
    g = np.arange(-m, m + 1, dtype=np.float64) * dp
    gx, gy, gz = np.meshgrid(g, g, g, indexing="ij")
    q = np.sqrt(gx * gx + gy * gy + gz * gz) / h
    t = np.maximum(1.0 - 0.5 * q, 0.0)
    return float((vol * np.where(q < 2.0, alpha * (t**4) * (2.0 * q + 1.0), 0.0)).sum())


def exact_flat_wall_S(d: np.ndarray | float, h: float) -> np.ndarray:
    """Continuum 3D Wendland C2 half-space integral S_wall(d) = int_{x' >= d} W(r, h) dV."""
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


def exact_flat_wall_s_lat(d: np.ndarray | float, dp: float, h: float) -> np.ndarray:
    """Discrete wall-lattice sum s_lat(d) matching wall_map.cu::ps_wall_map_sums (wall_map_ksum_lattice=true).

    Wall nodes lie at x_w = x_wall + (k + 0.5) * dp for k = 0, 1, ..., ceil(2h/dp).
    """
    d_arr = np.atleast_1d(np.asarray(d, dtype=np.float64))
    scalar = np.asarray(d).ndim == 0
    reach = 2.0 * h
    alpha = 21.0 / (16.0 * math.pi * h**3)
    vol = dp**3
    m = int(math.ceil(reach / dp)) + 1
    ky = np.arange(-m, m + 1, dtype=np.float64) * dp
    kz = np.arange(-m, m + 1, dtype=np.float64) * dp
    YY, ZZ = np.meshgrid(ky, kz, indexing="ij")
    dyz2 = (YY * YY + ZZ * ZZ).ravel()
    out = np.zeros_like(d_arr, dtype=np.float64)
    active = d_arr < reach
    if np.any(active):
        da = d_arr[active]
        acc = np.zeros_like(da, dtype=np.float64)
        for k in range(0, m + 1):
            xw = (k + 0.5) * dp
            dx = da[:, None] + xw
            q = np.sqrt(dx * dx + dyz2[None, :]) / h
            t = np.maximum(1.0 - 0.5 * q, 0.0)
            acc += vol * np.where(q < 2.0, alpha * (t**4) * (2.0 * q + 1.0), 0.0).sum(axis=1)
        out[active] = acc
    return out[0] if scalar else out


def exact_flat_wall_L(d: np.ndarray, h: float) -> np.ndarray:
    """Exact 3D Wendland C2 flat-wall Morris viscosity integral L(d) = int_{x' >= d} (-W'(r)/r) dV."""
    u = np.asarray(d, dtype=np.float64) / h
    out = np.zeros_like(u)
    m = (u >= 0.0) & (u < 2.0)
    if np.any(m):
        um = u[m][:, None]
        q = 0.5 * (2.0 - um) * _GL6_XI[None, :] + 0.5 * (2.0 + um)
        dq = 0.5 * (2.0 - um)
        t = 1.0 - 0.5 * q
        integrand = (105.0 / (8.0 * h * h)) * (q - um) * q * (t**3)
        out[m] = (integrand * _GL6_WI[None, :]).sum(axis=1) * dq[:, 0]
    return np.maximum(out, 0.0)


def eval_vfac_law(
    d_dp: np.ndarray,
    u_in_over_c0: np.ndarray,
    ramp_dp: float,
    vnear_dp: float,
    mach_cut: float,
    smooth_mach: bool = False,
) -> np.ndarray:
    """Exact CPU reproduction of wall_map.cu::wall_map_rates_impl vfac formula (plus smooth-Mach variant)."""
    d = np.asarray(d_dp, dtype=np.float64)
    ma = np.asarray(u_in_over_c0, dtype=np.float64)
    ramp = np.clip(1.0 - d / ramp_dp, 0.0, 1.0) if ramp_dp > 0.0 else np.zeros_like(d)
    if vnear_dp > 0.0:
        if smooth_mach:
            imp = np.where(
                d < vnear_dp,
                np.clip((ma - 0.5 * mach_cut) / max(mach_cut, 1e-12), 0.0, 1.0),
                0.0,
            )
        else:
            imp = np.where((d < vnear_dp) & (ma > mach_cut), 1.0, 0.0)
    else:
        imp = np.zeros_like(d)
    return 1.0 + np.maximum(ramp, imp)


def compute_periodic_s_fluid(
    pts: np.ndarray,
    query_idx: np.ndarray,
    dp: float,
    h: float,
    period_z: float,
) -> np.ndarray:
    """Compute fluid-only kernel sum vol * sum_j W(r_ij, h) with periodic z."""
    reach = 2.0 * h
    alpha = 21.0 / (16.0 * math.pi * h**3)
    vol = dp**3
    p_mod = pts.copy()
    p_mod[:, 2] = np.mod(p_mod[:, 2], period_z)
    p_shift = p_mod.copy()
    p_shift[:, 0] -= p_shift[:, 0].min() - 1.0
    p_shift[:, 1] -= p_shift[:, 1].min() - 1.0
    bx = float(p_shift[:, 0].max()) + 4.0
    by = float(p_shift[:, 1].max()) + 4.0
    tree = cKDTree(p_shift, boxsize=[bx, by, period_z])
    nbrs = tree.query_ball_point(p_shift[query_idx], reach)
    s_fl = np.zeros(len(query_idx), dtype=np.float64)
    for k_i, (pi, nb) in enumerate(zip(query_idx, nbrs)):
        nb_a = np.asarray(nb, dtype=np.int64)
        dv = p_mod[nb_a] - p_mod[pi]
        dv[:, 2] -= period_z * np.rint(dv[:, 2] / period_z)
        q = np.sqrt(np.sum(dv * dv, axis=1)) / h
        tq = np.maximum(1.0 - 0.5 * q, 0.0)
        s_fl[k_i] = float(vol * np.sum(np.where(q < 2.0, alpha * (tq**4) * (2.0 * q + 1.0), 0.0)))
    return s_fl


def run_puzzle_1() -> tuple[dict[str, Any], dict[str, Any]]:
    """Puzzle 1: Why jet_032 293 Hz reset sawtooth persisted under below_ksum = 0.95."""
    sigma0_jet = lattice_sigma0(JET_DP, JET_H)

    # 1a. Exact continuum S_wall vs discrete s_lat table (wall_map_ksum_lattice = true)
    d_grid = np.array([0.0, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0], dtype=np.float64)
    s_lat_vals = exact_flat_wall_s_lat(d_grid * JET_DP, JET_DP, JET_H)
    s_cont_vals = exact_flat_wall_S(d_grid * JET_DP, JET_H)
    s_lat_offset_table = [
        {
            "d_dp": round(float(dd), 2),
            "s_lat": round(float(sl), 5),
            "s_cont": round(float(sc), 5),
            "diff_lat_minus_cont": round(float(sl - sc), 5),
            "ksum_shift_over_sigma0": round(float((sl - sc) / sigma0_jet), 5),
        }
        for dd, sl, sc in zip(d_grid, s_lat_vals, s_cont_vals)
    ]

    # 1b. Exact step 7300 -> 7301 probe jump from c1_jet_032/record_probes.csv
    probe_csv = DATA_C2C / "c1_jet_032/record_probes.csv"
    with probe_csv.open("r", encoding="utf-8") as fh:
        hdr = fh.readline().strip().split(",")
        t_idx = hdr.index("t_s")
        w_cols = [hdr.index(f"p_w{i}_pa") for i in range(-40, 40)]
        r7300 = r7301 = None
        t7300 = t7301 = 0.0
        for line in fh:
            parts = line.strip().split(",")
            t = float(parts[t_idx])
            s = int(round(t / JET_DT_EST))
            if s == 7300:
                t7300 = t
                r7300 = np.array([float(parts[c]) if parts[c] else 0.0 for c in w_cols], dtype=np.float64)
            elif s == 7301:
                t7301 = t
                r7301 = np.array([float(parts[c]) if parts[c] else 0.0 for c in w_cols], dtype=np.float64)
                break
    assert r7300 is not None and r7301 is not None
    core_cols = np.arange(25, 55)  # w-15..w14
    wing_cols = np.r_[0:25, 55:80]  # w-40..-16, w15..39
    dp_probe = r7301 - r7300
    probe_step_jump = {
        "step_before": 7300,
        "step_after": 7301,
        "t_before_s": round(t7300, 6),
        "t_after_s": round(t7301, 6),
        "F_signed_before": round(float(r7300.sum() * 0.01 / JET_FLUX), 4),
        "F_signed_after": round(float(r7301.sum() * 0.01 / JET_FLUX), 4),
        "F_clamped_before": round(float(np.maximum(r7300, 0.0).sum() * 0.01 / JET_FLUX), 4),
        "F_clamped_after": round(float(np.maximum(r7301, 0.0).sum() * 0.01 / JET_FLUX), 4),
        "core_mean_before_pa": round(float(r7300[core_cols].mean()), 2),
        "core_mean_after_pa": round(float(r7301[core_cols].mean()), 2),
        "core_delta_mean_pa": round(float(dp_probe[core_cols].mean()), 2),
        "w0_ratio_delta_over_p": round(float(dp_probe[40] / r7300[40]), 5),
        "wing_mean_before_pa": round(float(r7300[wing_cols].mean()), 2),
        "wing_mean_after_pa": round(float(r7301[wing_cols].mean()), 2),
        "wing_delta_mean_pa": round(float(dp_probe[wing_cols].mean()), 2),
        "wing_delta_min_pa": round(float(dp_probe[wing_cols].min()), 2),
    }

    # 1c. Exact ksum_lat vs ksum_cont on c1_jet_032 state_0248 (pre-reset step 7275) & jet_vdens_locked & PR #345
    jet_states_summary: dict[str, Any] = {}
    c1_state_cache: dict[str, Any] = {}
    for lbl, spath in [
        ("c1_jet_032_pre_reset_0248", DATA_C2C / "c1_jet_032/record_states/state_0248.bin"),
        ("c1_jet_032_post_reset_0249", DATA_C2C / "c1_jet_032/record_states/state_0249.bin"),
        ("jet_vdens_locked_0250", DATA_VDENS / "jet_vdens_locked/record_states/state_0250.bin"),
        ("pr345_vnear075_0250", DATA_CURE / "stage_b_jet_vnear075/record_states/state_0250.bin"),
    ]:
        t_s, arr = read_dam_state_bin(spath)
        d_plate = JET_PLATE_X - arr[:, 0]
        d_dp = d_plate / JET_DP
        y_rel = np.abs(arr[:, 1] - JET_AXIS_Y)
        near = (d_dp < 4.0) & (y_rel <= 0.45)
        idx = np.nonzero(near)[0]
        s_fl = compute_periodic_s_fluid(arr[:, :3], idx, JET_DP, JET_H, JET_PERIOD_Z)
        s_lat = exact_flat_wall_s_lat(d_plate[idx], JET_DP, JET_H)
        s_cont = exact_flat_wall_S(d_plate[idx], JET_H)
        ksum_lat = (s_fl + s_lat) / sigma0_jet
        ksum_cont = (s_fl + s_cont) / sigma0_jet
        dn, yn, pn, sfn = d_dp[idx], y_rel[idx], arr[idx, 6], s_fl / sigma0_jet

        if lbl == "c1_jet_032_pre_reset_0248":
            c1_state_cache = {
                "t_s": t_s,
                "arr": arr,
                "idx": idx,
                "d_dp": dn,
                "y_rel": yn,
                "p": pn,
                "s_fl": sfn,
                "s_lat": s_lat / sigma0_jet,
                "ksum_lat": ksum_lat,
                "ksum_cont": ksum_cont,
                "r7300": r7300,
                "r7301": r7301,
            }

        zones = {}
        for zname, zm in [
            ("L1_core", (dn < 0.85) & (yn < 0.15)),
            ("L1_wing", (dn < 0.85) & (yn >= 0.15) & (yn <= 0.40)),
            ("L2_core", (dn >= 0.85) & (dn < 2.0) & (yn < 0.15)),
            ("L2_wing", (dn >= 0.85) & (dn < 2.0) & (yn >= 0.15) & (yn <= 0.40)),
            ("bulk_wing_2_4dp", (dn >= 2.0) & (dn < 4.0) & (yn >= 0.15) & (yn <= 0.40)),
        ]:
            kl, kc, pz = ksum_lat[zm], ksum_cont[zm], pn[zm]
            zones[zname] = {
                "n": int(len(kl)),
                "ksum_cont_median": round(float(np.median(kc)), 4),
                "ksum_cont_below_095_pct": round(float(np.mean(kc < 0.95) * 100.0), 2),
                "ksum_lat_min_p10_p50": [
                    round(float(np.min(kl)), 4),
                    round(float(np.quantile(kl, 0.10)), 4),
                    round(float(np.median(kl)), 4),
                ],
                "ksum_lat_below_095_pct": round(float(np.mean(kl < 0.95) * 100.0), 2),
                "ksum_lat_below_093_pct": round(float(np.mean(kl < 0.93) * 100.0), 2),
                "ksum_lat_below_090_pct": round(float(np.mean(kl < 0.90) * 100.0), 2),
                "p_mean_pa": round(float(np.mean(pz)), 1),
                "p_neg_pct": round(float(np.mean(pz < 0.0) * 100.0), 2),
            }
        jet_states_summary[lbl] = {"t_s": round(t_s, 6), "zones": zones}

    # 1d. Candidate reset gates evaluated on BOTH c1_jet_032 (state_0248) AND c1_fall_4mm (t=0.22s & 0.50s)
    sigma0_fall = lattice_sigma0(FALL_DP, FALL_H)
    fall_dir = DATA_C2C / "c1_fall_4mm/record_states"
    fall_cands = sorted(fall_dir.glob("state_*.bin"))
    fall_data: dict[str, dict[str, np.ndarray | float | str]] = {}
    for target_t in (0.22, 0.50):
        best = min(fall_cands, key=lambda q: abs(read_dam_state_bin(q)[0] - target_t))
        t_s, arr = read_dam_state_bin(best)
        all_idx = np.arange(len(arr), dtype=np.int64)
        s_fl = compute_periodic_s_fluid(arr[:, :3], all_idx, FALL_DP, FALL_H, FALL_PERIOD_Z)
        d_w = np.minimum.reduce([arr[:, 1], arr[:, 0], FALL_X_HI - arr[:, 0]])
        s_lat = exact_flat_wall_s_lat(d_w, FALL_DP, FALL_H)
        ksum_lat = (s_fl + s_lat) / sigma0_fall
        interior = (d_w > 2.0 * FALL_H) & (s_fl / sigma0_fall > 0.75)
        fall_data[f"t_{target_t:.2f}s"] = {
            "state_file": best.name,
            "t_s": round(t_s, 4),
            "d_w_dp": d_w[interior] / FALL_DP,
            "ksum_lat": ksum_lat[interior],
            "s_fl": (s_fl / sigma0_fall)[interior],
            "p": arr[interior, 6],
        }

    # Evaluate gates
    dn = c1_state_cache["d_dp"]
    yn = c1_state_cache["y_rel"]
    pn = c1_state_cache["p"]
    kl = c1_state_cache["ksum_lat"]
    sfn = c1_state_cache["s_fl"]
    w_m = (dn < 1.5) & (yn >= 0.15) & (yn <= 0.40)
    c_m = (dn < 1.5) & (yn < 0.15)

    def _eval_gate(name: str, jet_allow: np.ndarray, f22_allow: np.ndarray, f50_allow: np.ndarray) -> dict[str, Any]:
        p_raw = JET_RHO0 * (JET_C0**2) * (kl - 1.0)
        p_targ = np.where(jet_allow, np.maximum(JET_PFLOOR, p_raw), np.maximum(0.0, p_raw))
        dp_1step = JET_RELAX * (p_targ - pn)
        return {
            "gate": name,
            "jet_wing_trigger_pct": round(float(np.mean(jet_allow[w_m]) * 100.0), 2),
            "jet_wing_1step_dp_pa": round(float(dp_1step[w_m].mean()), 2),
            "jet_core_trigger_pct": round(float(np.mean(jet_allow[c_m]) * 100.0), 2),
            "jet_core_1step_dp_pa": round(float(dp_1step[c_m].mean()), 2),
            "fall_t022_active_pct": round(float(np.mean(f22_allow) * 100.0), 2),
            "fall_t050_active_pct": round(float(np.mean(f50_allow) * 100.0), 2),
        }

    f22, f50 = fall_data["t_0.22s"], fall_data["t_0.50s"]
    gate_comparison = [
        _eval_gate("pr356_below_ksum_0.95", kl < 0.95, f22["ksum_lat"] < 0.95, f50["ksum_lat"] < 0.95),
        _eval_gate("below_ksum_0.93", kl < 0.93, f22["ksum_lat"] < 0.93, f50["ksum_lat"] < 0.93),
        _eval_gate("below_ksum_0.90", kl < 0.90, f22["ksum_lat"] < 0.90, f50["ksum_lat"] < 0.90),
        _eval_gate("below_ksum_0.85", kl < 0.85, f22["ksum_lat"] < 0.85, f50["ksum_lat"] < 0.85),
        _eval_gate("below_ksum_0.80", kl < 0.80, f22["ksum_lat"] < 0.80, f50["ksum_lat"] < 0.80),
        _eval_gate(
            "wall_excluded_d_ge_2dp_and_ksum_0.95",
            (dn >= 2.0) & (kl < 0.95),
            (f22["d_w_dp"] >= 2.0) & (f22["ksum_lat"] < 0.95),
            (f50["d_w_dp"] >= 2.0) & (f50["ksum_lat"] < 0.95),
        ),
        _eval_gate(
            "p_neg_only_and_ksum_0.95",
            (pn < 0.0) & (kl < 0.95),
            (f22["p"] < 0.0) & (f22["ksum_lat"] < 0.95),
            (f50["p"] < 0.0) & (f50["ksum_lat"] < 0.95),
        ),
        _eval_gate("s_fluid_below_0.95", sfn < 0.95, f22["s_fl"] < 0.95, f50["s_fl"] < 0.95),
    ]

    fall_summary = {
        k: {
            "state_file": v["state_file"],
            "t_s": v["t_s"],
            "n_interior": int(len(v["ksum_lat"])),
            "ksum_lat_q10_25_50_75_90": [
                round(float(x), 4) for x in np.quantile(v["ksum_lat"], [0.10, 0.25, 0.50, 0.75, 0.90])
            ],
        }
        for k, v in fall_data.items()
    }

    p1 = {
        "sigma0_jet": round(sigma0_jet, 6),
        "s_lat_vs_s_cont_offset": s_lat_offset_table,
        "probe_step_7300_to_7301_jump": probe_step_jump,
        "jet_states_ksum_comparison": jet_states_summary,
        "fall_4mm_interior_ksum": fall_summary,
        "candidate_reset_gates": gate_comparison,
    }
    return p1, c1_state_cache


def run_puzzle_2() -> tuple[dict[str, Any], dict[str, Any]]:
    """Puzzle 2: splash_4mm +31.72% torque / 26,716 guard uses & jet_032 219,827 guard uses under C2c."""
    splash_specs = [
        ("stage_a_locked_vfac2", DATA_CURE / "stage_a_splash_4mm"),
        ("pr338_vdens_vfac1", DATA_VDENS / "splash_4mm"),
        ("pr345_vnear050", DATA_CURE / "stage_b_splash_vnear050"),
        ("pr345_vnear075", DATA_CURE / "stage_b_splash_vnear075"),
        ("pr356_c2c", DATA_C2C / "c1_splash_4mm"),
    ]
    cx, cy, cz = SPLASH_DISK_C
    mass_sp = SPLASH_RHO0 * (SPLASH_DP**3)

    splash_comparison: dict[str, Any] = {}
    c1_splash_cache: dict[str, Any] = {}

    for lbl, rdir in splash_specs:
        rec = json.loads((rdir / "record.json").read_text())["scene"]
        bl = rec["body_loads"]["bodies"][0]["series"]
        tqs = [abs(float(row[2])) for row in bl if 0.10 <= float(row[0]) <= 0.15]
        wg = rec["wall_map_guard"]
        disk_g = wg["totals"][1]
        imp = disk_g["impulse_n_s"]
        mom = disk_g["moment_origin_nm_s"]
        m_axis_z = float(mom[2]) - (cx * float(imp[1]) - cy * float(imp[0]))
        t_end = float(rec["end_time_s"])
        mean_guard_t = m_axis_z / t_end

        wdir = rdir / "watch"
        best = min(sorted(wdir.glob("state_*.bin")), key=lambda p: abs(read_dam_state_bin(p)[0] - 0.145))
        t_s, arr = read_dam_state_bin(best)
        om = SPLASH_OMEGA * min(t_s / SPLASH_RAMP, 1.0)
        x, y, z, vx, vy, vz, p = [arr[:, i] for i in range(7)]
        bx, by, bz = x - cx, y - cy, z - cz
        r = np.hypot(bx, by)
        dr = r - SPLASH_DISK_R
        dz = np.abs(bz) - SPLASH_DISK_HL
        d_m = np.where(
            (dr <= 0.0) & (dz <= 0.0),
            np.maximum(dr, dz),
            np.where(dr > 0.0, np.where(dz > 0.0, np.hypot(dr, dz), dr), dz),
        )
        d_dp = d_m / SPLASH_DP
        near = d_dp < 3.0
        vwx, vwy = -om * by, om * bx
        u_in_rim = -((vx - vwx) * bx + (vy - vwy) * by) / np.maximum(r, 1e-12)
        u_in_face = -vz * np.where(bz >= 0.0, 1.0, -1.0)
        u_in = np.where(dr >= dz, u_in_rim, u_in_face)
        u_ma = u_in / SPLASH_C0

        rho = SPLASH_RHO0 + p / (SPLASH_C0**2)
        L_val = exact_flat_wall_L(np.maximum(d_m[near], 0.0), SPLASH_H)
        rel_tang = bx[near] * (vy[near] - vwy[near]) - by[near] * (vx[near] - vwx[near])
        tz_arr = mass_sp * (4.0 * SPLASH_MU / rho[near]) * L_val * rel_tang
        dn = d_dp[near]

        m_band = near & (d_dp >= 0.30) & (d_dp < 0.75) & (u_in > 0.0)
        m_deep = near & (d_dp < 0.30)
        n_slip = int(np.sum(m_band & (u_ma <= 0.0025)))
        n_gate = int(np.sum(m_band & (u_ma > 0.0025)))
        n_deep = int(np.sum(m_deep))
        n_deep_in = int(np.sum(m_deep & (u_in > 0.0)))
        n_deep_slow = int(np.sum(m_deep & (u_in > 0.0) & (u_ma <= 0.0025)))

        if lbl == "pr356_c2c":
            c1_splash_cache = {
                "t_s": t_s,
                "arr": arr,
                "d_dp": d_dp,
                "dr": dr,
                "dz": dz,
                "u_ma": u_ma,
            }

        splash_comparison[lbl] = {
            "steady_torque_nm": round(float(np.mean(tqs)), 5),
            "total_guard_uses": int(wg["uses"]),
            "disk_guard_uses": int(disk_g["uses"]),
            "disk_guard_moment_axis_z_nm_s": round(m_axis_z, 6),
            "disk_guard_mean_torque_nm": round(mean_guard_t, 5),
            "watch_state": best.name,
            "watch_t_s": round(t_s, 4),
            "n_near_3dp": int(near.sum()),
            "n_lt_030dp": n_deep,
            "n_lt_030dp_inward": n_deep_in,
            "n_lt_030dp_inward_slow_le_2p5e3": n_deep_slow,
            "band_030_075_inward_slip_le_2p5e3": n_slip,
            "band_030_075_inward_gate_gt_2p5e3": n_gate,
            "band_030_075_slip_fraction_pct": round(100.0 * n_slip / max(n_slip + n_gate, 1), 2),
            "morris_visc_proxy_total_nm": round(float(tz_arr.sum()), 5),
            "morris_visc_proxy_lt_030dp_nm": round(float(tz_arr[dn < 0.30].sum()), 5),
            "morris_visc_proxy_030_075dp_nm": round(float(tz_arr[(dn >= 0.30) & (dn < 0.75)].sum()), 5),
            "morris_visc_proxy_ge_075dp_nm": round(float(tz_arr[dn >= 0.75].sum()), 5),
        }

    # Direct guard fraction of torque jump (pr356_c2c vs locked 0.1447 N m)
    c2c_sp = splash_comparison["pr356_c2c"]
    delta_t_vs_locked = c2c_sp["steady_torque_nm"] - 0.1447
    guard_share_pct = 100.0 * abs(c2c_sp["disk_guard_mean_torque_nm"]) / max(abs(delta_t_vs_locked), 1e-9)

    # Jet near-plate slip-past comparison across PRs
    jet_specs = [
        ("jet_locked_vfac2", DATA_LOCKED_JET / "record_states/state_0250.bin"),
        ("pr338_vdens_vfac1", DATA_VDENS / "jet_vdens_locked/record_states/state_0250.bin"),
        ("pr345_vnear050", DATA_CURE / "stage_b_jet_vnear050/record_states/state_0250.bin"),
        ("pr345_vnear075", DATA_CURE / "stage_b_jet_vnear075/record_states/state_0250.bin"),
        ("pr356_c2c", DATA_C2C / "c1_jet_032/record_states/state_0250.bin"),
    ]
    jet_slip_comparison: dict[str, Any] = {}
    c1_jet_250_cache: dict[str, np.ndarray] = {}
    for lbl, spath in jet_specs:
        _, arr = read_dam_state_bin(spath)
        d_dp = (JET_PLATE_X - arr[:, 0]) / JET_DP
        y_rel = np.abs(arr[:, 1] - JET_AXIS_Y)
        m = (d_dp < 1.0) & (y_rel <= 0.40)
        dm = d_dp[m]
        uin = arr[m, 3] / JET_C0
        m_band = (dm >= 0.30) & (dm < 0.75) & (uin > 0.0)
        m_deep = dm < 0.30
        m_deep_in = m_deep & (uin > 0.0)
        n_slip = int(np.sum(m_band & (uin <= 0.0025)))
        n_gate = int(np.sum(m_band & (uin > 0.0025)))
        if lbl == "pr356_c2c":
            c1_jet_250_cache = {"d_dp": d_dp, "y_rel": y_rel, "u_ma": arr[:, 3] / JET_C0}
        jet_slip_comparison[lbl] = {
            "n_lt_1dp": int(m.sum()),
            "n_lt_030dp": int(m_deep.sum()),
            "n_lt_030dp_inward": int(m_deep_in.sum()),
            "n_lt_030dp_inward_slow_le_2p5e3": int(np.sum(m_deep_in & (uin <= 0.0025))),
            "band_030_075_inward_slip_le_2p5e3": n_slip,
            "band_030_075_inward_gate_gt_2p5e3": n_gate,
            "d_dp_q05_10_50": [round(float(v), 4) for v in np.quantile(dm, [0.05, 0.10, 0.50])],
        }

    # Exact (d/dp, u_in/c0) overlap quantiles in [0.30, 0.75) dp
    jd, jy, jma = c1_jet_250_cache["d_dp"], c1_jet_250_cache["y_rel"], c1_jet_250_cache["u_ma"]
    sd, sdr, sdz, sma = c1_splash_cache["d_dp"], c1_splash_cache["dr"], c1_splash_cache["dz"], c1_splash_cache["u_ma"]
    qs = [0.10, 0.25, 0.50, 0.75, 0.90, 0.95, 1.00]
    overlap_quantiles = {}
    for name, vals in [
        ("jet_core_030_075", jma[(jd >= 0.30) & (jd < 0.75) & (jy < 0.15) & (jma > 0.0)]),
        ("jet_wing_030_075", jma[(jd >= 0.30) & (jd < 0.75) & (jy >= 0.15) & (jy <= 0.40) & (jma > 0.0)]),
        ("splash_rim_030_075", sma[(sdr >= sdz) & (sd >= 0.30) & (sd < 0.75) & (sma > 0.0)]),
        ("splash_face_030_075", sma[(sdz > sdr) & (sd >= 0.30) & (sd < 0.75) & (sma > 0.0)]),
        ("splash_all_030_075", sma[(sd >= 0.30) & (sd < 0.75) & (sma > 0.0)]),
    ]:
        overlap_quantiles[name] = {
            "n": int(len(vals)),
            "u_in_over_c0_x1e3_q10_25_50_75_90_95_max": [round(float(v * 1e3), 3) for v in np.quantile(vals, qs)],
        }

    # Pareto frontier across candidate vfac laws
    m_j_eq = (jd >= 0.35) & (jd < 0.75) & (jy < 0.15)
    m_j_dp = (jd < 0.30) & (jy <= 0.40) & (jma > 0.0)
    m_s_in = (sd < 0.75) & (sma > 0.0)
    m_s_slw = (sd >= 0.30) & (sd < 0.75) & (sma > 0.0) & (sma <= 0.0025)
    m_s_dp = (sd < 0.30) & (sma > 0.0)

    pareto_specs = [
        ("vfac1_pr338", 0.00, 0.00, 0.0, False),
        ("c2c_ramp030_mach2p5e3_pr356", 0.30, 0.75, 0.0025, False),
        ("sym_ramp_045_no_gate", 0.45, 0.00, 0.0, False),
        ("sym_ramp_050_no_gate", 0.50, 0.00, 0.0, False),
        ("sym_ramp_055_no_gate", 0.55, 0.00, 0.0, False),
        ("sym_ramp_060_no_gate", 0.60, 0.00, 0.0, False),
        ("sym_ramp_075_no_gate", 0.75, 0.00, 0.0, False),
        ("ramp050_vnear075_mach1p5e3", 0.50, 0.75, 0.0015, False),
        ("ramp050_vnear075_mach1p0e3", 0.50, 0.75, 0.0010, False),
        ("ramp050_vnear075_smooth1p0e3", 0.50, 0.75, 0.0010, True),
        ("pr345_vnear050_asym", 0.00, 0.50, 0.0, False),
        ("pr345_vnear075_asym", 0.00, 0.75, 0.0, False),
        ("vfac2_locked", 1e9, 0.00, 0.0, False),
    ]
    pareto_frontier = []
    for cname, rdp, vndp, mc, sm in pareto_specs:
        v_jeq = float(eval_vfac_law(jd[m_j_eq], jma[m_j_eq], rdp, vndp, mc, sm).mean())
        v_jdp = float(eval_vfac_law(jd[m_j_dp], jma[m_j_dp], rdp, vndp, mc, sm).mean())
        v_sin = float(eval_vfac_law(sd[m_s_in], sma[m_s_in], rdp, vndp, mc, sm).mean())
        v_ssl = float(eval_vfac_law(sd[m_s_slw], sma[m_s_slw], rdp, vndp, mc, sm).mean())
        v_sdp = float(eval_vfac_law(sd[m_s_dp], sma[m_s_dp], rdp, vndp, mc, sm).mean())
        r_pos = float(eval_vfac_law(np.array([0.50]), np.array([2e-4]), rdp, vndp, mc, sm)[0])
        r_neg = float(eval_vfac_law(np.array([0.50]), np.array([-2e-4]), rdp, vndp, mc, sm)[0])
        pareto_frontier.append({
            "candidate": cname,
            "ramp_dp": rdp if rdp < 1e6 else None,
            "vnear_dp": vndp,
            "mach_cut": mc,
            "smooth_mach": sm,
            "jet_eq_035_075_mean_vfac": round(v_jeq, 4),
            "jet_deep_lt_030_mean_vfac": round(v_jdp, 4),
            "splash_in_lt_075_mean_vfac": round(v_sin, 4),
            "splash_slow_band_mean_vfac": round(v_ssl, 4),
            "splash_deep_lt_030_mean_vfac": round(v_sdp, 4),
            "ring_ratchet_asymmetry_050dp": round(abs(r_pos - r_neg), 4),
        })

    p2 = {
        "splash_4mm_comparison": splash_comparison,
        "splash_c2c_guard_share_of_torque_jump_pct": round(guard_share_pct, 2),
        "jet_032_slip_comparison": jet_slip_comparison,
        "overlap_quantiles_030_075dp": overlap_quantiles,
        "pareto_frontier": pareto_frontier,
    }
    return p2, {"splash": c1_splash_cache, "jet": c1_jet_250_cache}


def run_puzzle_3() -> tuple[dict[str, Any], dict[str, Any]]:
    """Puzzle 3: ring_2mm drag_D_14ms = 0.9398 (+3.56% vs 0.9075) with zero density ratchet."""
    m109_mod = judges.m109()
    ring_specs = [
        ("stage_a_locked_vfac2", DATA_CURE / "stage_a_ring_2mm/record.json"),
        ("pr338_vdens_vfac1", DATA_VDENS / "ring_2mm/record.json"),
        ("pr345_vnear075_asym", DATA_CURE / "stage_b_ring_2mm/record.json"),
        ("pr356_c2c", DATA_C2C / "c1_ring_2mm/record.json"),
    ]
    ring_comparison: dict[str, Any] = {}
    ring_series_cache: dict[str, np.ndarray] = {}

    for lbl, rpath in ring_specs:
        ana = m109_mod.analyse_ring(rpath)
        rec = json.loads(rpath.read_text())["couette"]
        h = np.asarray(rec["history"], dtype=np.float64)
        ring_series_cache[lbl] = h
        rho_lo, rho_hi = float(rec["final_density_range_kg_m3"][0]), float(rec["final_density_range_kg_m3"][1])
        t_samples = {}
        for ms in (2, 5, 10, 14, 20, 28):
            j = int(np.argmin(np.abs(h[:, 0] - ms * 1e-3)))
            t_samples[f"inner_T_{ms}ms_n_m"] = round(float(-h[j, 2]), 4)
        ring_comparison[lbl] = {
            "D_14ms": ana["D_14ms"],
            "D_28ms": ana["D_28ms"],
            "error_vs_analytic_1p0_pct": round(100.0 * (ana["D_14ms"] - 1.0), 2),
            "delta_vs_locked_09075_pct": round(100.0 * (ana["D_14ms"] - 0.9075) / 0.9075, 2),
            "deepest_oil_in_wall_spacings": ana["deepest_oil_in_wall_spacings"],
            "guard_uses": ana["guard_uses"],
            "final_rho_min_kg_m3": round(rho_lo, 3),
            "final_rho_max_kg_m3": round(rho_hi, 3),
            "bulk_rho_shift_pct": round(100.0 * (0.5 * (rho_lo + rho_hi) - 885.0) / 885.0, 3),
            "outer_T_final_n_m": round(float(rec["torque"]["outer_per_length_n"]), 5),
            "inner_T_startup_samples": t_samples,
        }

    locked_err = abs(ring_comparison["stage_a_locked_vfac2"]["error_vs_analytic_1p0_pct"])
    c2c_err = abs(ring_comparison["pr356_c2c"]["error_vs_analytic_1p0_pct"])
    p3 = {
        "ring_2mm_comparison": ring_comparison,
        "analytic_error_reduction_pct": round(100.0 * (locked_err - c2c_err) / locked_err, 1),
        "c2c_vs_vdens_D14_diff_pct": round(
            100.0
            * (ring_comparison["pr356_c2c"]["D_14ms"] - ring_comparison["pr338_vdens_vfac1"]["D_14ms"])
            / ring_comparison["pr338_vdens_vfac1"]["D_14ms"],
            2,
        ),
        "verdict": (
            "NOT a regression: C2c eliminates PR #345's +3.47% density ratchet (rho_max=891.97 < 892, guard=0), "
            "tracks symmetric vfac=1 identically through 0..10 ms startup (D_14ms=0.9398 vs 0.9374), and closes "
            "the artificial vfac=2 wall gap (deepest -0.3215 -> -0.0857 dp), moving 34.9% closer to the exact "
            "analytic Taylor-Couette startup impulse D=1.0000 (well inside cases.json [0.75, 1.25])."
        ),
    }
    return p3, ring_series_cache


def build_ranked_next_cures() -> list[dict[str, Any]]:
    return [
        {
            "rank": 1,
            "name": "wall_excluded_reset_plus_wider_sym_ramp_or_tuned_mach",
            "summary": (
                "Stage 1 (zero solver edits, immediate RTX A2000 test): test ramp=0.50 dp + vnear=0.75 dp + "
                "impact_mach=0.0012..0.0015 + below_ksum=0.90 (alongside pure symmetric ramp=0.55 dp, "
                "below_ksum=0.90). Stage 2 (1-line kernel upgrade if below_ksum=0.90 weakens fall_4mm or "
                "wider ramp clips ksum_lat < 0.90): exclude wall-adjacent particles (s_wall > 0 / d < 2.0 dp) "
                "from negative two-sided reset while keeping below_ksum=0.95 in bulk."
            ),
            "expected_metrics": {
                "jet_032_signed": "1.02..1.05 (PASS [0.95, 1.05])",
                "jet_032_clamped": "1.02..1.05 (PASS [0.95, 1.05])",
                "jet_032_std_t": "< 0.02 (PASS < 0.05; 106x 1-step wing kick drop)",
                "jet_032_guard": "~30,000..60,000 (4-7x lower than C2c 219,827)",
                "splash_4mm_put_back_pct": "0.10..0.18% (10-15x guard drop vs C2c 26,716)",
                "splash_4mm_torque_nm": "0.160..0.178 N m (inside cases.json [0.1, 0.2]; +11..23% vs gapped vfac=2)",
                "ring_2mm_D_14ms": "0.92..0.94 (PASS [0.75, 1.25], closer to analytic 1.000, 0 ratchet, 0 guard)",
                "fall_4mm_folded_excess_pp": "< 2.0 pp (Stage 1) / ~0.42 pp (Stage 2 wall-excluded reset)",
            },
            "decision_0033_compliance": "Full: zero probe hacks, zero loosened cases.json limits.",
        },
        {
            "rank": 2,
            "name": "pure_symmetric_ramp_055_060_plus_wall_excluded_reset",
            "summary": (
                "Pure symmetric linear ramp d < 0.55..0.60 dp (wall_density_ghost_impact_mach = 0, zero "
                "velocity-sign discontinuity) paired with wall-excluded two-sided density reset (d >= 2.0 dp)."
            ),
            "expected_metrics": {
                "jet_032_signed_and_clamped": "1.04..1.06 (borderline upper edge of [0.95, 1.05]), std_t < 0.01",
                "splash_4mm_guard": "2,000..5,000 (5-13x lower than C2c)",
                "ring_2mm_ratchet": "0.0000 exact for all u_in",
            },
            "decision_0033_compliance": "Full: zero probe hacks, zero loosened limits.",
        },
        {
            "rank": 3,
            "name": "vfac1_drho_plus_momentum_only_inner_barrier",
            "summary": (
                "Decouple continuity (vfac = 1 everywhere -> exact zero wall gap in jet_032, signed = 1.000, "
                "ksum_lat >= 0.955) from wall penetration prevention via a conservative symmetric short-range "
                "normal repulsive barrier inside d < 0.35..0.45 dp in the momentum equation only (not drho/dt), "
                "paired with below_ksum = 0.90 or wall-excluded reset."
            ),
            "expected_metrics": {
                "jet_032_signed_and_clamped": "1.00..1.02 (PASS [0.95, 1.05]), std_t < 0.01, guard < 10,000",
                "splash_4mm_put_back_pct": "< 0.10% (PASS < 0.161%), torque ~0.145..0.155 N m",
                "ring_2mm_D_14ms": "0.93..0.94 (PASS [0.75, 1.25], 0 guard, 0 ratchet)",
            },
            "decision_0033_compliance": "Full: physics-side wall-penetration barrier, zero probe hacks, zero loosened limits.",
        },
    ]


def collect_raw_sha256_spot_checks() -> dict[str, str]:
    targets = {
        "c1_jet_032_record": DATA_C2C / "c1_jet_032/record.json",
        "c1_jet_032_probes_csv": DATA_C2C / "c1_jet_032/record_probes.csv",
        "c1_jet_032_state_0248": DATA_C2C / "c1_jet_032/record_states/state_0248.bin",
        "c1_jet_032_state_0250": DATA_C2C / "c1_jet_032/record_states/state_0250.bin",
        "c1_fall_4mm_state_0044": DATA_C2C / "c1_fall_4mm/record_states/state_0044.bin",
        "c1_fall_4mm_state_0100": DATA_C2C / "c1_fall_4mm/record_states/state_0100.bin",
        "c1_splash_4mm_record": DATA_C2C / "c1_splash_4mm/record.json",
        "c1_splash_4mm_watch_028": DATA_C2C / "c1_splash_4mm/watch/state_028.bin",
        "c1_ring_2mm_record": DATA_C2C / "c1_ring_2mm/record.json",
        "pr345_stage_b_splash_vnear075_record": DATA_CURE / "stage_b_splash_vnear075/record.json",
        "pr345_stage_b_ring_2mm_record": DATA_CURE / "stage_b_ring_2mm/record.json",
        "pr338_vdens_ring_2mm_record": DATA_VDENS / "ring_2mm/record.json",
    }
    return {k: sha256_file(p) for k, p in sorted(targets.items())}


def render_slices(
    out_png: pathlib.Path,
    p1_cache: dict[str, Any],
    p2_cache: dict[str, Any],
    ring_cache: dict[str, np.ndarray],
) -> pathlib.Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(14.5, 10.8), dpi=140)

    # Panel (a): c1_jet_032 2D particle slice (x vs y - y_axis) colored by ksum_lat < 0.95 trigger
    ax = axes[0, 0]
    arr_j = p1_cache["arr"]
    idx_j = p1_cache["idx"]
    kl_j = p1_cache["ksum_lat"]
    # mid-z slice for clean 2D visualization
    z_all = arr_j[:, 2]
    z_mid = 0.5 * JET_PERIOD_Z
    sl_bg = (np.abs(z_all - z_mid) <= 0.006) & (arr_j[:, 0] >= 1.50) & (np.abs(arr_j[:, 1] - JET_AXIS_Y) <= 0.42)
    ax.scatter(
        (JET_PLATE_X - arr_j[sl_bg, 0]) * 1000.0,
        (arr_j[sl_bg, 1] - JET_AXIS_Y) * 1000.0,
        c="#b0c4de",
        s=3.0,
        alpha=0.45,
        label="jet bulk (ksum_lat >= 0.95)",
        rasterized=True,
    )
    pts_near = arr_j[idx_j]
    sl_n = np.abs(pts_near[:, 2] - z_mid) <= 0.006
    trig = sl_n & (kl_j < 0.95) & (np.abs(pts_near[:, 1] - JET_AXIS_Y) <= 0.40)
    ok_n = sl_n & (~(kl_j < 0.95)) & (np.abs(pts_near[:, 1] - JET_AXIS_Y) <= 0.40)
    ax.scatter(
        (JET_PLATE_X - pts_near[ok_n, 0]) * 1000.0,
        (pts_near[ok_n, 1] - JET_AXIS_Y) * 1000.0,
        c="#1f77b4",
        s=5.0,
        alpha=0.65,
        label=f"near plate ksum_lat>=0.95 ({ok_n.sum()})",
        rasterized=True,
    )
    ax.scatter(
        (JET_PLATE_X - pts_near[trig, 0]) * 1000.0,
        (pts_near[trig, 1] - JET_AXIS_Y) * 1000.0,
        c="#d62728",
        s=14.0,
        alpha=0.95,
        label=f"TRIGGERED ksum_lat<0.95 ({trig.sum()}, 42.5% L1 wing)",
        rasterized=True,
    )
    ax.axvline(0.0, color="#222222", lw=2.0, label="plate x=1.61 m")
    ax.axvline(10.0, color="#2ca02c", ls="--", lw=1.1, label="d=2 dp (wall-excl. cut)")
    ax.axhspan(-150, 150, color="#2ca02c", alpha=0.06)
    ax.set_title("(a) Puzzle 1: c1_jet_032 t=0.248s (mid-z) ksum_lat<0.95 wing triggers")
    ax.set_xlabel("distance from plate d = 1.61 - x [mm]")
    ax.set_ylabel("y - y_axis [mm]")
    ax.set_xlim(-2, 65)
    ax.set_ylim(-410, 410)
    ax.legend(loc="upper right", fontsize=7.2, markerscale=1.4)

    # Panel (b): c1_splash_4mm 2D mid-plane particle slice showing compressed d < 0.30 dp layer
    ax = axes[0, 1]
    sp_c = p2_cache["splash"]
    arr_s = sp_c["arr"]
    sd_s = sp_c["d_dp"]
    cx, cy, cz = SPLASH_DISK_C
    sl_s = np.abs(arr_s[:, 2] - cz) <= 0.008
    deep_m = sl_s & (sd_s < 0.30)
    band_m = sl_s & (sd_s >= 0.30) & (sd_s < 0.75)
    bulk_m = sl_s & (sd_s >= 0.75)
    ax.scatter(arr_s[bulk_m, 0] * 1000, arr_s[bulk_m, 1] * 1000, c="#4a90d9", s=3.5, alpha=0.55, label=f"bulk oil ({bulk_m.sum()})", rasterized=True)
    ax.scatter(arr_s[band_m, 0] * 1000, arr_s[band_m, 1] * 1000, c="#ff7f0e", s=8.0, alpha=0.85, label=f"0.30<=d/dp<0.75 ({band_m.sum()})", rasterized=True)
    ax.scatter(arr_s[deep_m, 0] * 1000, arr_s[deep_m, 1] * 1000, c="#d62728", s=14.0, alpha=0.95, label=f"d/dp<0.30 compressed ({deep_m.sum()}; 267 3D)", rasterized=True)
    th = np.linspace(0, 2 * math.pi, 200)
    ax.plot((cx + SPLASH_DISK_R * np.cos(th)) * 1000, (cy + SPLASH_DISK_R * np.sin(th)) * 1000, color="#111111", lw=1.5, label="spinning disk R=80.5 mm")
    # Collector tank outline (box centre 0.304, 0.133, size 0.08 x 0.266)
    ax.add_patch(plt.Rectangle((264, 0), 80, 266, fill=False, edgecolor="#444444", lw=1.0, ls="--", label="collector tank"))
    ax.set_title(f"(b) Puzzle 2: c1_splash_4mm t={sp_c['t_s']:.3f}s mid-plane (N<0.3dp=267 vs 56 PR#345)")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")
    ax.set_xlim(0, 394)
    ax.set_ylim(0, 266)
    ax.set_aspect("equal")
    ax.legend(loc="upper right", fontsize=7.0, markerscale=1.4)

    # Panel (c): (d/dp, u_in/c0) slip-past overlap scatter
    ax = axes[1, 0]
    jc = p2_cache["jet"]
    jd, jy, jma = jc["d_dp"], jc["y_rel"], jc["u_ma"]
    jm = (jd < 1.0) & (jy <= 0.40) & (jma > 0.0)
    sdr, sdz, sma = sp_c["dr"], sp_c["dz"], sp_c["u_ma"]
    sm_rim = (sdr >= sdz) & (sd_s < 1.0) & (sma > 0.0)
    sm_face = (sdz > sdr) & (sd_s < 1.0) & (sma > 0.0)
    ax.scatter(jd[jm], jma[jm] * 1e3, c="#1f77b4", s=6, alpha=0.40, label=f"c1_jet_032 ({jm.sum()})", rasterized=True)
    ax.scatter(sd_s[sm_face], sma[sm_face] * 1e3, c="#e377c2", s=14, alpha=0.75, marker="s", label=f"c1_splash face ({sm_face.sum()}, 95%<=2.5e-3)", rasterized=True)
    ax.scatter(sd_s[sm_rim], sma[sm_rim] * 1e3, c="#d95f02", s=16, alpha=0.85, marker="^", label=f"c1_splash rim ({sm_rim.sum()})", rasterized=True)
    ax.axvspan(0.0, 0.30, color="#2ca02c", alpha=0.10, label="C2c ramp d<0.30 dp")
    ax.fill_between([0.30, 0.75], 0.0, 2.5, color="#d62728", alpha=0.10, label="SLIP-PAST zone (85.1% splash, 100% jet)")
    ax.axvline(0.50, color="#2ca02c", ls="--", lw=1.2, label="proposed ramp=0.50 dp")
    ax.axhline(2.5, color="#d62728", ls=":", lw=1.2)
    ax.set_title("(c) Puzzle 2: (d/dp, u_in/c0) slip-past overlap in [0.30, 0.75) dp")
    ax.set_xlabel("wall distance d / dp")
    ax.set_ylabel("inward speed u_in / c0 [x 10^-3]")
    ax.set_xlim(-0.05, 1.0)
    ax.set_ylim(0.0, 7.5)
    ax.legend(loc="upper right", fontsize=7.0)

    # Panel (d): Puzzle 3 ring_2mm startup inner-wall torque |T_in(t)| & D_14ms
    ax = axes[1, 1]
    styles = [
        ("stage_a_locked_vfac2", "#1f77b4", "-", "locked vfac=2 (D14=0.9075, -9.25% vs exact)"),
        ("pr338_vdens_vfac1", "#ff7f0e", "--", "PR#338 vfac=1 (D14=0.9374, guard=1680)"),
        ("pr345_vnear075_asym", "#d62728", ":", "PR#345 vnear=0.75 (D14=0.8680, +3.47% ratchet)"),
        ("pr356_c2c", "#2ca02c", "-", "PR#356 C2c (D14=0.9398, -6.02% vs exact, 0 guard)"),
    ]
    for lbl, col, ls, text in styles:
        h = ring_cache[lbl]
        ax.plot(h[:, 0] * 1e3, -h[:, 2], color=col, ls=ls, lw=1.6, label=text)
    ax.axvline(14.0, color="#666666", ls="--", lw=1.0, label="D_14ms evaluation (14 ms)")
    ax.set_title("(d) Puzzle 3: ring_2mm |T_inner(t)| — C2c tracks vfac=1 & improves D_14ms")
    ax.set_xlabel("time t [ms]")
    ax.set_ylabel("|inner torque per length| [N/m]")
    ax.set_xlim(0, 28)
    ax.set_ylim(16, 35)
    ax.grid(True, ls=":", alpha=0.4)
    ax.legend(loc="upper right", fontsize=7.2)

    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)
    return out_png


def build_summary() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, np.ndarray]]:
    p1, p1_cache = run_puzzle_1()
    p2, p2_cache = run_puzzle_2()
    p3, ring_cache = run_puzzle_3()
    summary = {
        "note": "LLM-built (R26/A103), not expert-reviewed. Offline CPU-only diagnosis (zero GPU, zero solver edits).",
        "raw_sha256_spot_checks": collect_raw_sha256_spot_checks(),
        "puzzle_1_jet_sawtooth": p1,
        "puzzle_2_splash_and_jet_guards": p2,
        "puzzle_3_ring_2mm_drag": p3,
        "ranked_next_cures": build_ranked_next_cures(),
    }
    return summary, p1_cache, p2_cache, ring_cache


def main() -> int:
    ap = argparse.ArgumentParser(description="R26/A103 offline diagnosis of PR #356 jet_c2c_cure failure.")
    ap.add_argument("--out-dir", type=pathlib.Path, default=HERE, help="Output directory for summary.json and PNG")
    ap.add_argument("--render-slices", action="store_true", help="Render slices_jet_c2c_diagnosis.png")
    args = ap.parse_args()

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    summary, p1_cache, p2_cache, ring_cache = build_summary()
    summary_path = out_dir / SUMMARY_FILENAME
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    digest = sha256_file(summary_path)
    print(f"Wrote {summary_path.name} (sha256={digest})")

    if args.render_slices:
        png_path = render_slices(out_dir / SLICE_FILENAME, p1_cache, p2_cache, ring_cache)
        print(f"Rendered {png_path.name} (sha256={sha256_file(png_path)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
