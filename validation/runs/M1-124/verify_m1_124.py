#!/usr/bin/env python3
"""M1-124 Offline Budget & Pre-Committed Verification Harness (R26/A135).

Authorship: LLM-built (R26/A135), not expert-reviewed.
100% stdlib Python, zero GPU required.

Modes:
  --dry-run
      Print the complete ordered M1-124 verification plan (Gates 1-8) and exit 0.
  --budget [--out <json>]
      Read live repo baselines (`validation/data/target_casing_srb/baseline_params.csv`,
      `validation/runs/M1-115/cuda_floor_closeout/result.json`, and
      `validation/runs/M1-116/phase1/comparison.json`) and compute updated post-M1-115/M1-116
      RTX A2000 12 GB VRAM & wall-time budgets for Tier A (1.0 mm single SRB) and Tier B
      (2.0 mm and 1.5 mm full target casing). Writes repo-relative JSON with zero worktree
      path leaks.
  --evaluate --input <json> --out-dir <dir> [--raw-dir <dir>]
      Deterministically evaluate all 8 RULES.md gates, compute SHA-256 manifest for raw
      outputs > 100 kB under `--raw-dir`, write `result.json`, and exit 0 on `pass_m1_124`
      or 1 on `fail_m1_124`.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import pathlib
import sys
from typing import Any

# --- Repository-relative canonical input paths (zero worktree path leaks) ---
HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
REL_BASELINE_CSV = "validation/data/target_casing_srb/baseline_params.csv"
REL_M1_115_RESULT = "validation/runs/M1-115/cuda_floor_closeout/result.json"
REL_M1_116_COMP = "validation/runs/M1-116/phase1/comparison.json"

# --- Pre-committed RULES.md thresholds ---
A2000_VRAM_MIB = 12288.0
MAX_RUNAWAYS_PCT = 1.0
MAX_STEADY_FLOW_IMBALANCE_RATIO = 0.10
RAW_MANIFEST_MIN_BYTES = 100 * 1024  # 100 kB policy threshold
VALID_GEOMETRY_BASES = ("standing_defaults_m1_113", "operator_supplied")
PROVENANCE_SOURCES = ("initial_sump", "in_l", "in_r")

# --- Solver / sizing constants ---
H_RATIO = 1.5
CFL_LEGACY = 0.25
CFL_PROMOTED = 0.41
VISCOUS_CFL = 0.125
G = 9.81
NODES_PER_SPACING = 2.0
WALL_MAP_FIELDS = 14
BYTES_PER_NODE_F32 = WALL_MAP_FIELDS * 4
BYTES_PER_NODE_F16 = WALL_MAP_FIELDS * 2
FLUID_BYTES_PER_PARTICLE = 512.0
CUDA_CONTEXT_MIB = 350.0
POOL_HEADROOM_FACTOR = 1.35  # +35% pool capacity headroom for transient hold-up growth
MULTIBODY_DERATING = 0.75    # Conservative throughput derating for 36-78 instanced SRB bodies


def _finite_number(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def _nonneg_int(val: Any) -> int | None:
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        return None
    return val


def _is_clean_relative_path(path_str: Any) -> bool:
    if not isinstance(path_str, str) or not path_str.strip():
        return False
    p = pathlib.PurePosixPath(path_str)
    if p.is_absolute() or ".." in p.parts:
        return False
    lowered = path_str.lower()
    if "/work/" in lowered or "worktree" in lowered or "\\work\\" in lowered:
        return False
    return True


def load_baseline_params(repo_root: pathlib.Path = REPO_ROOT) -> dict[str, float]:
    csv_path = repo_root / REL_BASELINE_CSV
    params: dict[str, float] = {}
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            params[row["symbol"]] = float(row["value"])
    return params


def srb_geometry_and_kinematics(p: dict[str, float]) -> dict[str, float]:
    """Compute ISO 15 22220 SRB derived geometry & pure-rolling kinematics in FP64."""
    d_b = p["d_b"]
    D_b = p["D_b"]
    B_b = p["B_b"]
    alpha = math.radians(p["alpha_b"])
    z_r = p["Z_r"]
    d_w = p["D_w"]
    l_w = p["L_w"]
    f_osc = p["f_osc"]
    t_cage = p["t_cage"]

    d_p = 0.5 * (d_b + D_b)
    r_i = 0.5 * (d_p - d_w * math.cos(alpha))
    r_o = 0.5 * (d_p + d_w * math.cos(alpha))
    r_s = r_o / math.cos(alpha)
    r_roller = f_osc * r_s
    z_c = (r_s - 0.5 * d_w) * math.sin(alpha)
    half_axial_span = 0.5 * l_w * math.cos(alpha)
    central_axial_gap = 2.0 * (z_c - half_axial_span)
    pitch_chord = d_p * math.sin(math.pi / z_r)
    gap_rr_chord = pitch_chord - d_w
    gap_cage_side = 0.5 * (gap_rr_chord - t_cage)
    area_annulus = math.pi * (r_o * r_o - r_i * r_i)
    area_rollers = z_r * 0.25 * math.pi * d_w * d_w
    area_free_no_cage = max(0.0, area_annulus - area_rollers)
    area_free_with_cage = max(
        0.0, area_free_no_cage * (1.0 - t_cage / max(gap_rr_chord, 1e-9)) * 0.85
    )

    omega_i = 2.0 * math.pi * p["n_shaft"] / 60.0
    d_p_m = d_p * 1e-3
    d_w_m = d_w * 1e-3
    r_i_m = r_i * 1e-3
    r_o_m = r_o * 1e-3
    gamma = (d_w_m * math.cos(alpha)) / d_p_m
    omega_c = 0.5 * omega_i * (1.0 - gamma)
    omega_r_rel = -0.5 * omega_i * (d_p_m / d_w_m) * (1.0 - gamma * gamma)
    v_outer_contact = omega_c * r_o_m + omega_r_rel * (0.5 * d_w_m)
    v_inner_contact = omega_c * r_i_m - omega_r_rel * (0.5 * d_w_m)
    v_inner_ring = omega_i * r_i_m

    return {
        "D_p_mm": d_p,
        "r_i_mm": r_i,
        "r_o_mm": r_o,
        "R_s_mm": r_s,
        "R_roller_mm": r_roller,
        "z_c_mm": z_c,
        "central_axial_gap_mm": central_axial_gap,
        "gap_rr_chord_mm": gap_rr_chord,
        "gap_cage_side_mm": gap_cage_side,
        "area_free_with_cage_mm2": area_free_with_cage,
        "rollers_per_bearing": 2.0 * z_r,
        "total_rollers_both_bearings": 4.0 * z_r,
        "total_moving_bodies_full_casing": 4.0 * z_r + 6.0,  # 72 rollers + 2 inner rings + 2 cages + shaft + gear
        "gamma": gamma,
        "omega_i_rad_s": omega_i,
        "omega_c_rad_s": omega_c,
        "omega_r_rel_rad_s": omega_r_rel,
        "v_outer_contact_m_s": v_outer_contact,
        "v_inner_contact_m_s": v_inner_contact,
        "v_inner_ring_m_s": v_inner_ring,
        "v_inner_slip_residual_m_s": abs(v_inner_contact - v_inner_ring),
        "v_outer_slip_residual_m_s": abs(v_outer_contact),
    }


def _circle_segment_area(radius: float, depth: float) -> float:
    if depth <= 0.0:
        return 0.0
    if depth >= 2.0 * radius:
        return math.pi * radius * radius
    d = radius - depth
    return radius * radius * math.acos(d / radius) - d * math.sqrt(max(0.0, radius * radius - d * d))


def casing_fluid_volume_m3(p: dict[str, float], srb: dict[str, float]) -> float:
    lx = p["W_x_int"] * 1e-3
    ly = p["H_y_int"] * 1e-3
    lz = p["L_z_int"] * 1e-3
    h_oil = p["h_oil_init"] * 1e-3
    y_axis = 0.5 * ly
    r_gear = 0.5 * p["d_gear_tip"] * 1e-3
    b_gear = p["b_gear"] * 1e-3

    lz_sump_eff = 0.78 * lz
    v_sump_gross = lx * lz_sump_eff * h_oil
    gear_immersion = max(0.0, r_gear - (y_axis - h_oil))
    v_gear_immersed = b_gear * _circle_segment_area(r_gear, gear_immersion)
    v_sump_net = max(0.0, v_sump_gross - v_gear_immersed)
    v_bearings_active = 2.0 * 0.25 * (srb["area_free_with_cage_mm2"] * 1e-6) * (p["B_b"] * 1e-3)
    return v_sump_net + v_bearings_active


def dense_map_nodes(extents_m: tuple[float, float, float], dp: float) -> int:
    h = H_RATIO * dp
    step = dp / NODES_PER_SPACING
    pad = math.ceil(2.0 * h / step) + 1
    dims = [int(math.ceil(length / step - 1e-9)) + 2 * pad + 1 for length in extents_m]
    return dims[0] * dims[1] * dims[2]


def solver_dt(dp: float, v_max: float, h_oil: float, nu: float, cfl: float) -> tuple[float, float, str]:
    h = H_RATIO * dp
    u_scale = max(v_max, math.sqrt(2.0 * G * h_oil))
    c0 = 10.0 * u_scale
    dt_ac = cfl * h / (1.1 * c0)
    dt_vi = VISCOUS_CFL * h * h / nu
    dt_bo = 0.25 * math.sqrt(h / G)
    dt = min(dt_ac, dt_vi, dt_bo)
    limiter = "acoustic" if dt == dt_ac else ("viscous" if dt == dt_vi else "body")
    return c0, dt, limiter


def compute_budget(repo_root: pathlib.Path = REPO_ROOT) -> dict[str, Any]:
    """Compute updated post-M1-115/M1-116 RTX A2000 12 GB VRAM & wall-time budgets."""
    p = load_baseline_params(repo_root)
    srb = srb_geometry_and_kinematics(p)

    m115 = json.loads((repo_root / REL_M1_115_RESULT).read_text(encoding="utf-8"))
    m116 = json.loads((repo_root / REL_M1_116_COMP).read_text(encoding="utf-8"))

    # Extract measured M1-115 cuda-floor-030 winning config (stage1_primary.B)
    m115_b = m115["stage1_primary"]["B"]
    m115_gpu_h_per_s = float(m115_b["mean_gpu_h_per_s"])
    m115_m_psps = float(m115_b["mean_m_psps"])
    m115_vram_mib = float(m115_b["max_vram_mib"])
    m115_cfl = float(m115["stage2a_full_set"]["options_asked"]["cfl"])

    # Extract measured M1-116 Phase 1 sparse f16 target-casing & 1.0 mm baselines
    c20 = m116["scale"]["scale_casing20mm_sparse_f16"]["metrics"]
    c15 = m116["scale"]["scale_casing15mm_sparse_f16_1000steps"]["metrics"]
    b10 = m116["scale"]["scale_base10mm_sparse_f16"]["metrics"]

    c20_psps = float(c20["fluid_particle_steps_per_s"])
    c20_vram_mib = float(c20["peak_device_memory_mib"])
    c20_map_mib = float(c20["wall_map_bytes"]) / (1024.0 * 1024.0)
    c20_comp = float(c20["wall_map_sparse"]["compression_ratio"])

    c15_psps = float(c15["fluid_particle_steps_per_s"])
    c15_vram_mib = float(c15["peak_device_memory_mib"])
    c15_map_mib = float(c15["wall_map_bytes"]) / (1024.0 * 1024.0)
    c15_comp = float(c15["wall_map_sparse"]["compression_ratio"])
    c15_steps = int(c15["steps_done"])

    b10_psps = float(b10["fluid_particle_steps_per_s"])
    b10_vram_mib = float(b10["peak_device_memory_mib"])
    b10_comp = float(b10["wall_map_sparse"]["compression_ratio"])

    # Physical & fluid parameters
    nu_m2_s = p["nu_oil"] * 1e-6
    h_oil_m = p["h_oil_init"] * 1e-3
    omega_i = srb["omega_i_rad_s"]
    v_tip_gear = omega_i * (0.5 * p["d_gear_tip"] * 1e-3)
    v_max_full = max(v_tip_gear, abs(srb["v_inner_ring_m_s"]))
    v_max_srb = max(abs(srb["v_inner_ring_m_s"]), abs(omega_i) * (0.5 * p["D_b"] * 1e-3))

    v_fluid_full_m3 = casing_fluid_volume_m3(p, srb)
    # Tier A isolated single-SRB rig: 200 x 200 x 80 mm domain, ~0.45 L oil (annulus + W33 feed + lower collector)
    tier_a_extents_m = (0.200, 0.200, 0.080)
    v_fluid_tier_a_m3 = 0.45e-3
    roller_extents_m = (p["D_w"] * 1e-3, p["D_w"] * 1e-3, p["L_w"] * 1e-3)
    gear_extents_m = (p["d_gear_tip"] * 1e-3, p["d_gear_tip"] * 1e-3, p["b_gear"] * 1e-3)
    casing_extents_m = (p["W_x_int"] * 1e-3, p["H_y_int"] * 1e-3, p["L_z_int"] * 1e-3)

    rate_legacy_mid = 0.5 * (p["rate_a2000_lo"] + p["rate_a2000_hi"])

    def build_tier_a(dp_m: float) -> dict[str, Any]:
        n_fluid = int(round(v_fluid_tier_a_m3 / (dp_m ** 3)))
        n_pool = int(round(n_fluid * POOL_HEADROOM_FACTOR))
        fluid_mib = n_pool * FLUID_BYTES_PER_PARTICLE / (1024.0 * 1024.0)
        rig_dense_f16_mib = dense_map_nodes(tier_a_extents_m, dp_m) * BYTES_PER_NODE_F16 / (1024.0 * 1024.0)
        roller_dense_f16_mib = dense_map_nodes(roller_extents_m, dp_m) * BYTES_PER_NODE_F16 / (1024.0 * 1024.0)
        # Sparse f16 compression using measured b10_comp (~3.57x) for rig + 1.5x for solid inner/roller
        sparse_maps_mib = rig_dense_f16_mib / b10_comp + 2.0 * (roller_dense_f16_mib / 1.5)
        uninstanced_36_rollers_f32_mib = 36.0 * dense_map_nodes(roller_extents_m, dp_m) * BYTES_PER_NODE_F32 / (1024.0 * 1024.0)
        instanced_1_roller_f16_mib = roller_dense_f16_mib / 1.5
        est_vram_mib = CUDA_CONTEXT_MIB + fluid_mib + sparse_maps_mib

        c0, dt_prom, lim_prom = solver_dt(dp_m, v_max_srb, 0.080, nu_m2_s, m115_cfl)
        _, dt_leg, _ = solver_dt(dp_m, v_max_srb, 0.080, nu_m2_s, CFL_LEGACY)
        steps_1s_prom = math.ceil(1.0 / dt_prom)
        steps_1s_leg = math.ceil(1.0 / dt_leg)

        eff_psps = b10_psps * MULTIBODY_DERATING
        gpu_h_1s_prom = (n_fluid * steps_1s_prom) / eff_psps / 3600.0
        gpu_h_1s_leg = (n_fluid * steps_1s_leg) / eff_psps / 3600.0
        gpu_h_1s_pre_m115 = (n_fluid * steps_1s_leg) / rate_legacy_mid / 3600.0

        return {
            "tier": "Tier A (Isolated Single ISO 22220 SRB Rig)",
            "dp_mm": round(dp_m * 1e3, 2),
            "domain_mm": [200.0, 200.0, 80.0],
            "fluid_volume_L": round(v_fluid_tier_a_m3 * 1e3, 3),
            "n_fluid_initial": n_fluid,
            "pool_capacity": n_pool,
            "moving_bodies": int(srb["rollers_per_bearing"]) + 2,  # 36 rollers + inner ring + cage/shaft
            "instanced_roller_prototype_f16_mib": round(instanced_1_roller_f16_mib, 2),
            "uninstanced_36_rollers_dense_f32_mib": round(uninstanced_36_rollers_f32_mib, 2),
            "sparse_wall_maps_mib": round(sparse_maps_mib, 1),
            "estimated_peak_vram_mib": round(est_vram_mib, 1),
            "fits_a2000_12gb": est_vram_mib <= A2000_VRAM_MIB,
            "a2000_vram_headroom_mib": round(A2000_VRAM_MIB - est_vram_mib, 1),
            "c0_m_s": round(c0, 2),
            "dt_promoted_us": round(dt_prom * 1e6, 3),
            "dt_limiter": lim_prom,
            "steps_per_1s_promoted": steps_1s_prom,
            "effective_m_psps": round(eff_psps / 1e6, 2),
            "gpu_h_per_1s_promoted": round(gpu_h_1s_prom, 2),
            "gpu_h_per_1s_legacy_cfl": round(gpu_h_1s_leg, 2),
            "gpu_h_per_1s_pre_m115_m113_basis": round(gpu_h_1s_pre_m115, 2),
            "speedup_vs_m113_basis": round(gpu_h_1s_pre_m115 / gpu_h_1s_prom, 1),
        }

    def build_tier_b(
        dp_m: float,
        measured_vram_mib: float | None,
        measured_map_mib: float | None,
        measured_psps: float,
        measured_comp: float,
        basis_label: str,
    ) -> dict[str, Any]:
        n_fluid = int(round(v_fluid_full_m3 / (dp_m ** 3)))
        n_pool = int(round(n_fluid * POOL_HEADROOM_FACTOR))
        extra_pool_mib = (n_pool - n_fluid) * FLUID_BYTES_PER_PARTICLE / (1024.0 * 1024.0)
        gear_sparse_f16_mib = (
            dense_map_nodes(gear_extents_m, dp_m) * BYTES_PER_NODE_F16 / (1024.0 * 1024.0) / 1.8
        )
        roller_proto_f16_mib = (
            dense_map_nodes(roller_extents_m, dp_m) * BYTES_PER_NODE_F16 / (1024.0 * 1024.0) / 1.5
        )
        uninstanced_72_rollers_f32_mib = (
            72.0 * dense_map_nodes(roller_extents_m, dp_m) * BYTES_PER_NODE_F32 / (1024.0 * 1024.0)
        )

        if measured_vram_mib is not None and measured_map_mib is not None:
            sparse_maps_mib = measured_map_mib + gear_sparse_f16_mib + roller_proto_f16_mib
            est_vram_mib = measured_vram_mib + gear_sparse_f16_mib + roller_proto_f16_mib + extra_pool_mib
        else:
            casing_sparse_f16_mib = (
                dense_map_nodes(casing_extents_m, dp_m) * BYTES_PER_NODE_F16 / (1024.0 * 1024.0) / measured_comp
            )
            sparse_maps_mib = casing_sparse_f16_mib + gear_sparse_f16_mib + roller_proto_f16_mib
            fluid_mib = n_pool * FLUID_BYTES_PER_PARTICLE / (1024.0 * 1024.0)
            est_vram_mib = CUDA_CONTEXT_MIB + fluid_mib + sparse_maps_mib

        c0, dt_prom, lim_prom = solver_dt(dp_m, v_max_full, h_oil_m, nu_m2_s, m115_cfl)
        _, dt_leg, _ = solver_dt(dp_m, v_max_full, h_oil_m, nu_m2_s, CFL_LEGACY)
        steps_1s_prom = math.ceil(1.0 / dt_prom)
        steps_1s_leg = math.ceil(1.0 / dt_leg)

        eff_psps = measured_psps * MULTIBODY_DERATING
        gpu_h_1s_prom = (n_fluid * steps_1s_prom) / eff_psps / 3600.0
        gpu_h_5s_prom = 5.0 * gpu_h_1s_prom
        gpu_h_1s_leg = (n_fluid * steps_1s_leg) / eff_psps / 3600.0
        gpu_h_1s_pre_m115 = (n_fluid * steps_1s_leg) / rate_legacy_mid / 3600.0

        return {
            "tier": f"Tier B (Full Target 3D Casing CASING.png, dp={dp_m*1e3:.1f} mm)",
            "dp_mm": round(dp_m * 1e3, 2),
            "domain_mm": [p["W_x_int"], p["H_y_int"], p["L_z_int"]],
            "fluid_volume_L": round(v_fluid_full_m3 * 1e3, 3),
            "n_fluid_initial": n_fluid,
            "pool_capacity": n_pool,
            "moving_bodies": int(srb["total_moving_bodies_full_casing"]),
            "instanced_roller_prototype_f16_mib": round(roller_proto_f16_mib, 2),
            "uninstanced_72_rollers_dense_f32_mib": round(uninstanced_72_rollers_f32_mib, 2),
            "sparse_wall_maps_mib": round(sparse_maps_mib, 1),
            "estimated_peak_vram_mib": round(est_vram_mib, 1),
            "fits_a2000_12gb": est_vram_mib <= A2000_VRAM_MIB,
            "a2000_vram_headroom_mib": round(A2000_VRAM_MIB - est_vram_mib, 1),
            "c0_m_s": round(c0, 2),
            "dt_promoted_us": round(dt_prom * 1e6, 3),
            "dt_limiter": lim_prom,
            "steps_per_1s_promoted": steps_1s_prom,
            "effective_m_psps": round(eff_psps / 1e6, 2),
            "gpu_h_per_1s_promoted": round(gpu_h_1s_prom, 2),
            "gpu_h_per_5s_promoted": round(gpu_h_5s_prom, 2),
            "gpu_h_per_1s_legacy_cfl": round(gpu_h_1s_leg, 2),
            "gpu_h_per_1s_pre_m115_m113_basis": round(gpu_h_1s_pre_m115, 2),
            "speedup_vs_m113_basis": round(gpu_h_1s_pre_m115 / gpu_h_1s_prom, 1),
            "measurement_anchor": basis_label,
        }

    scenarios = {
        "tier_a_single_srb_1p0mm": build_tier_a(1.0e-3),
        "tier_b_full_casing_2p0mm": build_tier_b(
            2.0e-3, c20_vram_mib, c20_map_mib, c20_psps, c20_comp,
            "M1-116 scale_casing20mm_sparse_f16 (676 MiB, 30.64 M ps/s)"
        ),
        "tier_b_full_casing_1p5mm": build_tier_b(
            1.5e-3, c15_vram_mib, c15_map_mib, c15_psps, c15_comp,
            f"M1-116 scale_casing15mm_sparse_f16_1000steps ({c15_steps} steps, 1412 MiB, 25.93 M ps/s)"
        ),
        "tier_b_full_casing_1p0mm_reference": build_tier_b(
            1.0e-3, None, None, b10_psps, c15_comp,
            "Extrapolated from M1-116 scale_base10mm_sparse_f16 (26.36 M ps/s) & 1.5 mm sparse ratio"
        ),
    }

    return {
        "schema_version": "1.0",
        "authorship": "LLM-built (R26/A135), not expert-reviewed",
        "estimate_notice": "Updated post-M1-115/M1-116 LLM-built sizing & compute budget estimate anchored to repo measurements; not a direct M1-124 GPU measurement.",
        "geometry_basis": "standing_defaults_m1_113",
        "inputs": {
            "baseline_params_csv": REL_BASELINE_CSV,
            "m1_115_result_json": REL_M1_115_RESULT,
            "m1_116_comparison_json": REL_M1_116_COMP,
        },
        "measured_anchors": {
            "m1_115_cuda_floor_030": {
                "mean_gpu_h_per_s": m115_gpu_h_per_s,
                "mean_m_psps": m115_m_psps,
                "max_vram_mib": m115_vram_mib,
                "promoted_cfl": m115_cfl,
            },
            "m1_116_casing_2p0mm_sparse_f16": {
                "peak_device_memory_mib": c20_vram_mib,
                "wall_map_mib": round(c20_map_mib, 2),
                "compression_ratio_vs_dense_f16": round(c20_comp, 3),
                "m_psps": round(c20_psps / 1e6, 2),
            },
            "m1_116_casing_1p5mm_sparse_f16": {
                "steps_done": c15_steps,
                "peak_device_memory_mib": c15_vram_mib,
                "wall_map_mib": round(c15_map_mib, 2),
                "compression_ratio_vs_dense_f16": round(c15_comp, 3),
                "m_psps": round(c15_psps / 1e6, 2),
            },
            "m1_116_base_1p0mm_sparse_f16": {
                "peak_device_memory_mib": b10_vram_mib,
                "compression_ratio_vs_dense_f16": round(b10_comp, 3),
                "m_psps": round(b10_psps / 1e6, 2),
            },
            "m1_113_pre_speedup_a2000_m_psps_range": [
                round(p["rate_a2000_lo"] / 1e6, 2),
                round(p["rate_a2000_hi"] / 1e6, 2),
            ],
        },
        "assumptions": {
            "a2000_vram_mib": A2000_VRAM_MIB,
            "pool_headroom_factor": POOL_HEADROOM_FACTOR,
            "multibody_throughput_derating": MULTIBODY_DERATING,
            "promoted_cfl": m115_cfl,
            "legacy_cfl": CFL_LEGACY,
            "max_bodies_required": int(srb["total_moving_bodies_full_casing"]),
            "current_max_bodies_cap": 64,
        },
        "srb_kinematics_check": {
            "iso_default": "ISO 15 22220",
            "total_rollers_both_bearings": int(srb["total_rollers_both_bearings"]),
            "omega_i_rad_s": round(srb["omega_i_rad_s"], 6),
            "omega_c_rad_s": round(srb["omega_c_rad_s"], 6),
            "omega_r_rel_rad_s": round(srb["omega_r_rel_rad_s"], 6),
            "v_outer_slip_residual_m_s": srb["v_outer_slip_residual_m_s"],
            "v_inner_slip_residual_m_s": srb["v_inner_slip_residual_m_s"],
        },
        "scenarios": scenarios,
    }


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def build_raw_sha256_manifest(
    raw_dir: pathlib.Path, min_bytes: int = RAW_MANIFEST_MIN_BYTES
) -> list[dict[str, Any]]:
    """Build deterministic SHA-256 manifest for all files > min_bytes under raw_dir."""
    if not raw_dir.is_dir():
        return []
    entries: list[dict[str, Any]] = []
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file():
            continue
        size = p.stat().st_size
        if size > min_bytes:
            entries.append(
                {
                    "relative_path": p.relative_to(raw_dir).as_posix(),
                    "size_bytes": size,
                    "sha256": sha256_file(p),
                }
            )
    return entries


def evaluate_gates(
    payload: dict[str, Any],
    raw_manifest: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Deterministically evaluate all 8 M1-124 RULES.md gates with zero silent fallbacks."""
    gates: dict[str, dict[str, Any]] = {}

    # Gate 1: Host, Licence & Lint Hygiene
    g1 = payload.get("gate1_host_lint")
    g1 = g1 if isinstance(g1, dict) else {}
    g1_reasons: list[str] = []
    if g1.get("cargo_test_workspace_passed") is not True:
        g1_reasons.append("cargo_test_workspace_passed != true")
    if g1.get("cargo_deny_licenses_passed") is not True:
        g1_reasons.append("cargo_deny_licenses_passed != true")
    warnings = _nonneg_int(g1.get("warnings"))
    if warnings != 0:
        g1_reasons.append(f"warnings={g1.get('warnings')!r} (required 0)")
    gates["gate1_host_lint"] = {"passed": not g1_reasons, "reasons": g1_reasons, "observed": g1}

    # Gate 2: CUDA sm_86 Register & Spill
    g2 = payload.get("gate2_ptx_spill")
    g2 = g2 if isinstance(g2, dict) else {}
    g2_reasons: list[str] = []
    total_k = _nonneg_int(g2.get("total_kernels"))
    offenders = _nonneg_int(g2.get("spill_offending_count"))
    if total_k is None or total_k <= 0:
        g2_reasons.append(f"total_kernels={g2.get('total_kernels')!r} (required > 0)")
    if offenders != 0:
        g2_reasons.append(f"spill_offending_count={g2.get('spill_offending_count')!r} (required 0 B spill)")
    gates["gate2_ptx_spill"] = {"passed": not g2_reasons, "reasons": g2_reasons, "observed": g2}

    # Gate 3: Targeted GPU Unit/Integration Tests
    g3 = payload.get("gate3_gpu_tests")
    g3 = g3 if isinstance(g3, dict) else {}
    g3_reasons: list[str] = []
    required_g3_bools = (
        "cargo_test_gpu_passed",
        "instanced_bodies_gt_64_passed",
        "compound_kinematics_pure_rolling_passed",
        "multi_inlet_outlet_ledger_passed",
        "checkpoint_resume_bit_identity_passed",
        "sparse_casing_containment_passed",
    )
    for key in required_g3_bools:
        if g3.get(key) is not True:
            g3_reasons.append(f"{key} != true")
    skipped = _nonneg_int(g3.get("skipped_regressions"))
    if skipped != 0:
        g3_reasons.append(f"skipped_regressions={g3.get('skipped_regressions')!r} (required 0)")
    gates["gate3_gpu_tests"] = {"passed": not g3_reasons, "reasons": g3_reasons, "observed": g3}

    # Gate 4: Tier A — Isolated Single ISO 22220 SRB 1.0 mm on RTX A2000 12 GB
    g4 = payload.get("gate4_tier_a_single_srb")
    g4 = g4 if isinstance(g4, dict) else {}
    g4_reasons: list[str] = []
    if g4.get("acceptance_pass") is not True:
        g4_reasons.append("acceptance_pass != true")
    if g4.get("ledger_closes_every_step") is not True:
        g4_reasons.append("ledger_closes_every_step != true")
    if _nonneg_int(g4.get("housing_inside")) != 0:
        g4_reasons.append(f"housing_inside={g4.get('housing_inside')!r} (required 0)")
    runaways_a = _finite_number(g4.get("runaways_pct"))
    if runaways_a is None or runaways_a < 0.0 or runaways_a > MAX_RUNAWAYS_PCT:
        g4_reasons.append(f"runaways_pct={g4.get('runaways_pct')!r} not in [0, {MAX_RUNAWAYS_PCT}]")
    vram_a = _finite_number(g4.get("peak_vram_mib"))
    if vram_a is None or vram_a <= 0.0 or vram_a > A2000_VRAM_MIB:
        g4_reasons.append(f"peak_vram_mib={g4.get('peak_vram_mib')!r} > {A2000_VRAM_MIB}")
    w33_in = _finite_number(g4.get("w33_inflow_l_min"))
    inboard_out = _finite_number(g4.get("inboard_return_l_min"))
    drain_out = _finite_number(g4.get("drain_return_l_min"))
    if w33_in is None or w33_in <= 0.0:
        g4_reasons.append(f"w33_inflow_l_min={g4.get('w33_inflow_l_min')!r} (required > 0)")
    if inboard_out is None or inboard_out < 0.0:
        g4_reasons.append(f"inboard_return_l_min={g4.get('inboard_return_l_min')!r} (required >= 0)")
    if drain_out is None or drain_out < 0.0:
        g4_reasons.append(f"drain_return_l_min={g4.get('drain_return_l_min')!r} (required >= 0)")
    if inboard_out is not None and drain_out is not None and (inboard_out + drain_out) <= 0.0:
        g4_reasons.append("inboard_return_l_min + drain_return_l_min <= 0 (no measured return split)")
    gates["gate4_tier_a_single_srb"] = {"passed": not g4_reasons, "reasons": g4_reasons, "observed": g4}

    # Gate 5: Tier B — Full Target 3D Casing (1.5-2.0 mm) on RTX A2000 12 GB
    g5 = payload.get("gate5_tier_b_full_casing")
    g5 = g5 if isinstance(g5, dict) else {}
    g5_reasons: list[str] = []
    if g5.get("acceptance_pass") is not True:
        g5_reasons.append("acceptance_pass != true")
    if g5.get("ledger_closes_every_step") is not True:
        g5_reasons.append("ledger_closes_every_step != true")
    if _nonneg_int(g5.get("housing_inside")) != 0:
        g5_reasons.append(f"housing_inside={g5.get('housing_inside')!r} (required 0)")
    runaways_b = _finite_number(g5.get("runaways_pct"))
    if runaways_b is None or runaways_b < 0.0 or runaways_b > MAX_RUNAWAYS_PCT:
        g5_reasons.append(f"runaways_pct={g5.get('runaways_pct')!r} not in [0, {MAX_RUNAWAYS_PCT}]")
    vram_b = _finite_number(g5.get("peak_vram_mib"))
    if vram_b is None or vram_b <= 0.0 or vram_b > A2000_VRAM_MIB:
        g5_reasons.append(f"peak_vram_mib={g5.get('peak_vram_mib')!r} > {A2000_VRAM_MIB}")
    if g5.get("holdup_curve_recorded") is not True:
        g5_reasons.append("holdup_curve_recorded != true")
    if g5.get("inflow_outflow_curve_recorded") is not True:
        g5_reasons.append("inflow_outflow_curve_recorded != true")
    gates["gate5_tier_b_full_casing"] = {"passed": not g5_reasons, "reasons": g5_reasons, "observed": g5}

    # Gate 6: Steady-State Hold-Up & Non-Flooding Check (Decision 0006)
    g6 = payload.get("gate6_steady_state_non_flooding")
    g6 = g6 if isinstance(g6, dict) else {}
    g6_reasons: list[str] = []
    q_in = _finite_number(g6.get("q_in_total_l_min"))
    q_out = _finite_number(g6.get("q_out_steady_l_min"))
    h_obs = _finite_number(g6.get("h_oil_max_observed_m"))
    h_lim = _finite_number(g6.get("h_oil_max_m"))
    if q_in is None or q_in <= 0.0:
        g6_reasons.append(f"q_in_total_l_min={g6.get('q_in_total_l_min')!r} (required > 0)")
    if q_out is None or q_out < 0.0:
        g6_reasons.append(f"q_out_steady_l_min={g6.get('q_out_steady_l_min')!r} (required >= 0)")
    if q_in is not None and q_in > 0.0 and q_out is not None and q_out >= 0.0:
        imbalance = abs(q_out - q_in) / q_in
        if imbalance > MAX_STEADY_FLOW_IMBALANCE_RATIO:
            g6_reasons.append(
                f"|Q_out - Q_in| / Q_in = {imbalance:.4f} > {MAX_STEADY_FLOW_IMBALANCE_RATIO:.2f}"
            )
    if h_lim is None or h_lim <= 0.0:
        g6_reasons.append(f"h_oil_max_m={g6.get('h_oil_max_m')!r} (required > 0)")
    if h_obs is None or h_obs < 0.0:
        g6_reasons.append(f"h_oil_max_observed_m={g6.get('h_oil_max_observed_m')!r} (required >= 0)")
    if h_obs is not None and h_lim is not None and h_obs > h_lim:
        g6_reasons.append(f"flooding: h_oil_max_observed_m={h_obs:.4f} > h_oil_max_m={h_lim:.4f}")
    if g6.get("flooding_flagged") is not False:
        g6_reasons.append(f"flooding_flagged={g6.get('flooding_flagged')!r} (required false)")
    if g6.get("holdup_drift_bounded") is not True:
        g6_reasons.append("holdup_drift_bounded != true")
    gates["gate6_steady_state_non_flooding"] = {
        "passed": not g6_reasons,
        "reasons": g6_reasons,
        "observed": g6,
    }

    # Gate 7: Provenance Conservation (exact 0-particle closure across source_id)
    g7 = payload.get("gate7_provenance_conservation")
    g7 = g7 if isinstance(g7, dict) else {}
    g7_reasons: list[str] = []
    init_sump = _nonneg_int(g7.get("initial_sump"))
    emit_l = _nonneg_int(g7.get("emitted_in_l"))
    emit_r = _nonneg_int(g7.get("emitted_in_r"))
    excl = _nonneg_int(g7.get("excluded"))
    active_map = g7.get("active_by_source")
    drained_map = g7.get("drained_by_source")

    if init_sump is None:
        g7_reasons.append(f"initial_sump={g7.get('initial_sump')!r} invalid")
    if emit_l is None:
        g7_reasons.append(f"emitted_in_l={g7.get('emitted_in_l')!r} invalid")
    if emit_r is None:
        g7_reasons.append(f"emitted_in_r={g7.get('emitted_in_r')!r} invalid")
    if excl is None:
        g7_reasons.append(f"excluded={g7.get('excluded')!r} invalid")

    if not isinstance(active_map, dict) or not isinstance(drained_map, dict):
        g7_reasons.append("active_by_source and drained_by_source must be dicts")
    else:
        active_vals: dict[str, int] = {}
        drained_vals: dict[str, int] = {}
        for src in PROVENANCE_SOURCES:
            av = _nonneg_int(active_map.get(src))
            dv = _nonneg_int(drained_map.get(src))
            if av is None:
                g7_reasons.append(f"active_by_source.{src}={active_map.get(src)!r} invalid")
            else:
                active_vals[src] = av
            if dv is None:
                g7_reasons.append(f"drained_by_source.{src}={drained_map.get(src)!r} invalid")
            else:
                drained_vals[src] = dv

        if not g7_reasons and init_sump is not None and emit_l is not None and emit_r is not None and excl is not None:
            expected_total = init_sump + emit_l + emit_r - excl
            observed_total = sum(active_vals.values()) + sum(drained_vals.values())
            if observed_total != expected_total:
                g7_reasons.append(
                    f"provenance mismatch: active+drained={observed_total} != "
                    f"initial_sump+emitted_in_l+emitted_in_r-excluded={expected_total}"
                )
            source_caps = {"initial_sump": init_sump, "in_l": emit_l, "in_r": emit_r}
            for src, cap in source_caps.items():
                if active_vals[src] + drained_vals[src] > cap:
                    g7_reasons.append(
                        f"source '{src}' overflow: active+drained={active_vals[src] + drained_vals[src]} > supplied={cap}"
                    )
    gates["gate7_provenance_conservation"] = {
        "passed": not g7_reasons,
        "reasons": g7_reasons,
        "observed": g7,
    }

    # Gate 8: Auditability, Standing-Default Disclosure & Visuals
    g8 = payload.get("gate8_audit_visuals")
    g8 = g8 if isinstance(g8, dict) else {}
    manifest = raw_manifest if raw_manifest is not None else g8.get("raw_sha256_manifest")
    g8_reasons: list[str] = []

    geom_basis = g8.get("geometry_basis")
    if geom_basis not in VALID_GEOMETRY_BASES:
        g8_reasons.append(
            f"geometry_basis={geom_basis!r} not in {VALID_GEOMETRY_BASES}"
        )
    if g8.get("summary_md_present") is not True:
        g8_reasons.append("summary_md_present != true")

    axial_slices = g8.get("axial_rz_slices")
    if not isinstance(axial_slices, list) or len(axial_slices) == 0 or not all(
        _is_clean_relative_path(s) for s in axial_slices
    ):
        g8_reasons.append("axial_rz_slices missing, empty, or contains non-relative/worktree path")

    radial_slices = g8.get("radial_xy_slices")
    if not isinstance(radial_slices, list) or len(radial_slices) == 0 or not all(
        _is_clean_relative_path(s) for s in radial_slices
    ):
        g8_reasons.append("radial_xy_slices missing, empty, or contains non-relative/worktree path")

    if not isinstance(manifest, list) or len(manifest) == 0:
        g8_reasons.append("raw_sha256_manifest missing or empty (required for raw outputs > 100 kB)")
    else:
        for idx, item in enumerate(manifest):
            if not isinstance(item, dict):
                g8_reasons.append(f"raw_sha256_manifest[{idx}] not an object")
                continue
            sha = item.get("sha256")
            rel_p = item.get("relative_path")
            sz = _nonneg_int(item.get("size_bytes"))
            if not (isinstance(sha, str) and len(sha) == 64 and all(c in "0123456789abcdef" for c in sha)):
                g8_reasons.append(f"raw_sha256_manifest[{idx}] invalid sha256")
            if not _is_clean_relative_path(rel_p):
                g8_reasons.append(f"raw_sha256_manifest[{idx}] invalid relative_path={rel_p!r}")
            if sz is None or sz <= RAW_MANIFEST_MIN_BYTES:
                g8_reasons.append(f"raw_sha256_manifest[{idx}] size_bytes={sz!r} <= {RAW_MANIFEST_MIN_BYTES}")

    gates["gate8_audit_visuals"] = {
        "passed": not g8_reasons,
        "reasons": g8_reasons,
        "geometry_basis": geom_basis,
        "manifest_count": len(manifest) if isinstance(manifest, list) else 0,
    }

    failing_gates = [gid for gid, g in gates.items() if not g["passed"]]
    verdict = "pass_m1_124" if not failing_gates else "fail_m1_124"

    return {
        "schema_version": "1.0",
        "authorship": "LLM-built (R26/A135), not expert-reviewed",
        "code_revision": payload.get("code_revision", "unknown"),
        "geometry_basis": geom_basis if geom_basis in VALID_GEOMETRY_BASES else "unknown",
        "verdict": verdict,
        "failing_gates": failing_gates,
        "gates": gates,
        "raw_sha256_manifest": manifest if isinstance(manifest, list) else [],
    }


def format_dry_run_plan() -> str:
    return "\n".join(
        [
            "=== M1-124 Ordered Verification Plan (DRY-RUN, zero GPU executed) ===",
            "1. [Gate 1 - CPU] Host, Licence & Lint Hygiene (gq run -c cpu:4):",
            "   - cargo test --workspace (PASS, 0 failures)",
            "   - cargo deny --locked check licenses (PASS)",
            "   - 0 compiler/clippy warnings",
            "2. [Gate 2 - CPU] CUDA sm_86 Register & Spill Gate (gq run -c cpu:4):",
            "   - ptxas -v --gpu-name=sm_86 on all active/modified .ptx kernels (0 B spill stores/loads)",
            "3. [Gate 3 - GPU] Targeted GPU Unit & Integration Tests (gq run -c gpu.a2000):",
            "   - cargo test --workspace --features gpu: >64 instanced bodies, compound pure-rolling kinematics,",
            "     multi-inlet/outlet MassLedger conservation, checkpoint/resume bit-identity, sparse casing containment",
            "4. [Gate 4 - GPU] Tier A — Isolated Single ISO 22220 SRB 1.0 mm on RTX A2000 12 GB:",
            "   - acceptance.pass == true, ledger_closes_every_step == true, housing_inside == 0,",
            "     runaways <= 1.0%, VRAM <= 12,288 MiB, positive W33 inflow splitting into inboard + drain returns",
            "5. [Gate 5 - GPU] Tier B — Full Target 3D Casing (CASING.png) 1.5-2.0 mm on RTX A2000 12 GB:",
            "   - acceptance.pass == true, ledger_closes_every_step == true, housing_inside == 0,",
            "     runaways <= 1.0%, VRAM <= 12,288 MiB, hold-up vs time and inflow/outflow balance curve",
            "6. [Gate 6 - CPU] Steady-State Hold-Up & Non-Flooding Check (Decision 0006):",
            "   - |Q_out - Q_in_total| / Q_in_total <= 0.10 (10%), h_oil_max_observed <= h_oil_max,",
            "     flooding_flagged == false, bounded hold-up drift",
            "7. [Gate 7 - CPU] Provenance Conservation (source_id accounting):",
            "   - sum(drained_by_source) + sum(active_by_source) == initial_sump + emitted_IN_L + emitted_IN_R - excluded (0-particle closure)",
            "8. [Gate 8 - CPU] Auditability, Standing-Default Disclosure & Visuals:",
            "   - deterministic validation/runs/M1-124/result.json + SUMMARY.md, explicit geometry_basis flag,",
            "     SHA-256 manifest of raw outputs > 100 kB, inline axial r-z + radial x-y 2D particle slices",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="M1-124 offline budget & pre-committed verification harness.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Print ordered M1-124 verification plan (Gates 1-8) and exit 0")
    mode.add_argument("--budget", action="store_true", help="Compute updated post-M1-115/M1-116 RTX A2000 budget from live repo baselines")
    mode.add_argument("--evaluate", action="store_true", help="Evaluate all 8 RULES.md gates from --input JSON")

    ap.add_argument("--out", type=pathlib.Path, help="Optional JSON output path for --budget")
    ap.add_argument("--input", type=pathlib.Path, help="Input JSON metrics file for --evaluate")
    ap.add_argument("--out-dir", type=pathlib.Path, help="Output directory for --evaluate result.json")
    ap.add_argument("--raw-dir", type=pathlib.Path, help="Optional raw outputs directory to hash (> 100 kB)")
    args = ap.parse_args(argv)

    if args.dry_run:
        print(format_dry_run_plan())
        return 0

    if args.budget:
        budget = compute_budget(REPO_ROOT)
        serialized = json.dumps(budget, indent=2, sort_keys=True) + "\n"
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(serialized, encoding="utf-8")
            print(f"Wrote updated M1-124 budget to {args.out}")
        else:
            print(serialized, end="")
        return 0

    # --evaluate
    if args.input is None or args.out_dir is None:
        ap.error("--evaluate requires --input <json> and --out-dir <dir>")
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    manifest = build_raw_sha256_manifest(args.raw_dir) if args.raw_dir is not None else None
    result = evaluate_gates(payload, raw_manifest=manifest)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.out_dir / "result.json"
    out_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Verdict: {result['verdict']} (wrote {out_path})")
    if result["failing_gates"]:
        for gid in result["failing_gates"]:
            print(f"  FAIL {gid}: {'; '.join(result['gates'][gid]['reasons'])}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
