#!/usr/bin/env python3
"""M1-127 Step 2 metric extractor and automated RULES.md §1-§4 judge.

LLM-built (R26/A143), not expert-reviewed. Pure offline CPU analysis
(stdlib + numpy/scipy). Deterministic JSON output with zero absolute paths.

Reuses PSSTATE parsing and involute gear geometry helpers from
`validation/runs/M1-127/forensics/analyse.py` without modifying Step 1 files.

CLI modes:
  --mode diag_shear_bl         Extract Layer-0 fill_0, u_theta/v_disk, delta_1 from PSSTATE + case JSON
  --mode diag_disk_film_short  Extract collector rate Q [mL/s] + optional PSSTATE rising face_film flux
  --mode diag_wheel_only       Extract steady P_2, 9/9 health gates, optional PSSTATE dense-submerged torque & trough fill
  --mode diag_fzg_2mm_pair     Extract steady P_1, P_2, P_total, f_1, 9/9 health gates, optional PSSTATE trough fill
  --mode verdict               Evaluate RULES.md §1-§4 verdicts from a structured JSON metrics bundle
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import pathlib
import statistics
import sys
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

HERE = pathlib.Path(__file__).resolve().parent
FORENSICS_ANALYSE_PATH = HERE / "forensics/analyse.py"

# Liu et al. (2018) Fig. 7 reference targets (from validation/data/fzg_cpt/operating_points.csv)
LIU_REF: dict[str, dict[str, float]] = {
    "OP-10": {
        "exp_total_w": 23.9,
        "exp_sd_w": 14.0,
        "cfd_total_w": 27.9,
        "cfd_pinion_w": 6.5,
        "cfd_wheel_w": 21.4,
    },
    "OP-11": {
        "exp_total_w": 98.9,
        "exp_sd_w": 21.5,
        "cfd_total_w": 102.2,
        "cfd_pinion_w": 13.6,
        "cfd_wheel_w": 88.7,
    },
    "OP-12": {
        "exp_total_w": 201.1,
        "exp_sd_w": 31.4,
        "cfd_total_w": 194.2,
        "cfd_pinion_w": 29.1,
        "cfd_wheel_w": 165.1,
    },
}

# M1-036/RULES.md mandatory 9/9 health gate limits
LIMIT_MAX_RUNAWAY_SHARE = 0.01
LIMIT_MAX_VRAM_MIB = 12288.0
LIMIT_MAX_GUARD_EVER_PUT_BACK_SHARE = 0.15
LIMIT_MAX_GUARD_IMPULSE_RATIO = 0.05
LIMIT_MIN_STEADY_SAMPLES = 10
WHEEL_TIP_RADIUS_M = 0.1184 / 2.0

# M1-127/RULES.md pre-committed thresholds
LIMIT_MIXED_2MM_INDIVIDUAL = 0.240
LIMIT_MIXED_2MM_COMBINED = 0.250
LIMIT_SMALL_SET_MIN_PASSED = 39
LIMIT_HEALTH_GATES_TOTAL = 9

EPS = 1e-12

_FORENSICS_MOD: Any = None


def _forensics() -> Any:
    global _FORENSICS_MOD
    if _FORENSICS_MOD is None:
        spec = importlib.util.spec_from_file_location("m1_127_forensics_analyse", FORENSICS_ANALYSE_PATH)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Cannot load {FORENSICS_ANALYSE_PATH}")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _FORENSICS_MOD = mod
    return _FORENSICS_MOD


def read_psstate(path: pathlib.Path) -> tuple[dict[str, Any], np.ndarray]:
    """Read PSSTATE format-2 binary -> (header, fluid_active[N, 7] of x,y,z,vx,vy,vz,rho)."""
    return _forensics().read_psstate(path)


def _scene_from_record_or_case(obj: dict[str, Any]) -> dict[str, Any]:
    if "case" in obj and isinstance(obj["case"], dict):
        case = obj["case"]
        return case["scene"] if "scene" in case and isinstance(case["scene"], dict) else case
    if "scene" in obj and isinstance(obj["scene"], dict) and "bodies" in obj["scene"]:
        return obj["scene"]
    return obj


def _submerged_annulus_area(r_lo: float, r_hi: float, cy: float, h_oil: float, n_r: int = 512) -> float:
    """Exact 1-face area of annulus [r_lo, r_hi] lying below y = h_oil."""
    rs = np.linspace(r_lo, r_hi, n_r, endpoint=False) + 0.5 * (r_hi - r_lo) / n_r
    dr = (r_hi - r_lo) / n_r
    cos_a = np.clip((cy - h_oil) / np.maximum(rs, 1e-12), -1.0, 1.0)
    alpha = np.arccos(cos_a)
    return float(np.sum(2.0 * alpha * rs) * dr)


# ============================================================================
# 1. Metric Extractors (PSSTATE & run_record / CSV)
# ============================================================================

def extract_diag_shear_bl_metrics(fluid: np.ndarray, case: dict[str, Any]) -> dict[str, Any]:
    """Extract submerged Layer-0 fill_0, u_theta(d)/v_disk profiles, and delta_1 from PSSTATE."""
    scene = _scene_from_record_or_case(case)
    disk = next(b for b in scene["bodies"] if "cylinder" in b["shape"])
    cyl = disk["shape"]["cylinder"]
    cx, cy, cz = [float(v) for v in cyl["centre_m"]]
    R = float(cyl["radius_m"])
    hl = 0.5 * float(cyl["length_m"])
    om = float(disk["omega_rad_s"])
    dp = float(scene["spacing_m"])
    h_oil = float(scene["fill_height_m"])

    x, y, z = fluid[:, 0], fluid[:, 1], fluid[:, 2]
    vx, vy = fluid[:, 3], fluid[:, 4]
    dx = x - cx
    dy = y - cy
    dz = z - cz
    r = np.hypot(dx, dy)

    sgn_om = 1.0 if om >= 0.0 else -1.0
    tx = -sgn_om * dy / np.maximum(r, 1e-12)
    ty = sgn_om * dx / np.maximum(r, 1e-12)
    u_th = vx * tx + vy * ty
    v_disk = abs(om) * r

    d_face = np.abs(dz) - hl
    r_lo, r_hi = 0.5 * R, 0.95 * R
    sub_face = (r >= r_lo) & (r <= r_hi) & (y < h_oil) & (d_face >= 0.0)

    # Exact submerged 2-face area for fill_k = n_k / (2 * A_sub * dp / dp^3)
    a_sub = _submerged_annulus_area(r_lo, r_hi, cy, h_oil)
    n_expected_layer = (2.0 * a_sub * dp) / (dp**3) if dp > 0.0 else 0.0

    def layer_fill(k: int) -> tuple[int, float]:
        m = sub_face & (d_face >= k * dp) & (d_face < (k + 1) * dp)
        cnt = int(np.sum(m))
        return cnt, (cnt / n_expected_layer if n_expected_layer > 0.0 else 0.0)

    n0, fill_0 = layer_fill(0)
    n1, fill_1 = layer_fill(1)
    n2, fill_2 = layer_fill(2)

    u_ratio = u_th / np.maximum(v_disk, 1e-9)

    def profile_bins(d_arr: np.ndarray, edges: np.ndarray) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = sub_face & (d_arr >= lo) & (d_arr < hi)
            cnt = int(np.sum(m))
            rows.append(
                {
                    "lo": round(float(lo), 4),
                    "hi": round(float(hi), 4),
                    "n": cnt,
                    "u_over_vdisk": round(float(np.mean(u_ratio[m])), 5) if cnt > 0 else None,
                }
            )
        return rows

    mm_edges = np.arange(0.0, 8.01, 1.0)
    dp_edges = np.arange(0.0, 6.01, 0.5)
    prof_mm = profile_bins(d_face * 1000.0, mm_edges)
    prof_dp = profile_bins(d_face / dp, dp_edges)

    delta1_mm = 0.0
    delta2_mm = 0.0
    for row in prof_mm:
        u = row["u_over_vdisk"]
        if u is not None and u > 0.0:
            uc = min(max(float(u), 0.0), 1.0)
            w = float(row["hi"] - row["lo"])
            delta1_mm += uc * w
            delta2_mm += uc * (1.0 - uc) * w

    return {
        "dp_mm": round(dp * 1e3, 6),
        "n_fluid": int(len(fluid)),
        "submerged_area_one_face_m2": round(a_sub, 8),
        "n_expected_per_dp_layer": round(n_expected_layer, 2),
        "n_layer0": n0,
        "fill_0": round(fill_0, 5),
        "fill_1": round(fill_1, 5),
        "fill_2": round(fill_2, 5),
        "delta_1_mm": round(delta1_mm, 4),
        "delta_2_mm": round(delta2_mm, 4),
        "profile_by_mm": prof_mm,
        "profile_by_dp": prof_dp,
    }


def compute_delta1_convergence(delta1_by_dp_mm: dict[float, float]) -> dict[str, Any]:
    """Check whether physical displacement thickness delta_1 converges within +-20% across spacings."""
    vals = [float(v) for v in delta1_by_dp_mm.values()]
    if len(vals) < 2:
        raise ValueError("Need at least 2 spacings to compute delta_1 convergence")
    mean_v = statistics.fmean(vals)
    if mean_v <= 0.0:
        return {
            "spacings_mm": sorted(float(k) for k in delta1_by_dp_mm),
            "mean_mm": round(mean_v, 4),
            "max_dev_from_mean_pct": None,
            "spread_over_mean_pct": None,
            "converged_within_20pct": False,
        }
    max_dev_pct = max(abs(v - mean_v) / mean_v * 100.0 for v in vals)
    spread_pct = (max(vals) - min(vals)) / mean_v * 100.0
    return {
        "spacings_mm": sorted(float(k) for k in delta1_by_dp_mm),
        "mean_mm": round(mean_v, 4),
        "max_dev_from_mean_pct": round(max_dev_pct, 3),
        "spread_over_mean_pct": round(spread_pct, 3),
        "converged_within_20pct": max_dev_pct <= 20.0 + EPS,
    }


def load_collector_csv(csv_path: pathlib.Path) -> list[tuple[float, float]]:
    """Load (t_s, collected_ml) or (t_s, drained_particles) from CSV."""
    rows: list[tuple[float, float]] = []
    with csv_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError(f"Empty collector CSV: {csv_path}")
        if "t_s" not in reader.fieldnames:
            raise ValueError(f"Collector CSV missing 't_s' column: {csv_path}")
        val_col = "collected_ml" if "collected_ml" in reader.fieldnames else "drained_particles"
        if val_col not in reader.fieldnames:
            raise ValueError(f"Collector CSV missing 'collected_ml' or 'drained_particles': {csv_path}")
        for r in reader:
            rows.append((float(r["t_s"]), float(r[val_col])))
    return rows


def extract_diag_disk_film_short_metrics(
    record: dict[str, Any],
    *,
    fluid: np.ndarray | None = None,
    collector_csv: pathlib.Path | None = None,
    window_s: tuple[float, float] = (0.40, 0.80),
    baseline_collector_ml_s: float | None = None,
    baseline_face_film_ml_s: float | None = None,
) -> dict[str, Any]:
    """Extract 0.40-0.80 s collector rate Q [mL/s], rising face_film flux, and % improvement vs baseline."""
    scene_cfg = _scene_from_record_or_case(record)
    dp_m = float(scene_cfg["spacing_m"])
    vol_p_ml = (dp_m**3) * 1e6

    t0, t1 = float(window_s[0]), float(window_s[1])
    if collector_csv is not None:
        raw_rows = load_collector_csv(collector_csv)
        with collector_csv.open(newline="", encoding="utf-8") as fh:
            hdr = csv.DictReader(fh).fieldnames or []
        is_ml = "collected_ml" in hdr
        ts = np.asarray([r[0] for r in raw_rows], dtype=np.float64)
        mls = np.asarray([r[1] if is_ml else r[1] * vol_p_ml for r in raw_rows], dtype=np.float64)
    else:
        circ = (record.get("scene") or {}).get("circulation") or {}
        ser = circ.get("series") or []
        if len(ser) < 2:
            raise ValueError("diag_disk_film_short record missing circulation.series (>= 2 rows)")
        vp_m3 = float(circ.get("particle_volume_m3", dp_m**3))
        arr = np.asarray(ser, dtype=np.float64)
        ts = arr[:, 0]
        mls = arr[:, 1] * vp_m3 * 1e6

    m = (ts >= t0 - 1e-12) & (ts <= t1 + 1e-12)
    if int(np.sum(m)) < 2:
        raise ValueError(f"Fewer than 2 collector samples inside window [{t0}, {t1}] s")
    q_ml_s = float(np.polyfit(ts[m], mls[m], 1)[0])

    face_film_ml_s: float | None = None
    rising_flux_total_ml_s: float | None = None
    delta1_mm: float | None = None
    if fluid is not None:
        st = _forensics().analyse_m1035_state(fluid, scene_cfg)
        face_film_ml_s = float(st["rising_flux_y_axis_ml_s"]["face_film"])
        rising_flux_total_ml_s = float(st["rising_flux_y_axis_ml_s"]["total"])
        delta1_mm = float(st["face_sub_delta1_mm"])

    collector_imp_pct: float | None = None
    if baseline_collector_ml_s is not None and baseline_collector_ml_s > 0.0:
        collector_imp_pct = round(100.0 * (q_ml_s - baseline_collector_ml_s) / baseline_collector_ml_s, 3)

    face_imp_pct: float | None = None
    if face_film_ml_s is not None and baseline_face_film_ml_s is not None and baseline_face_film_ml_s > 0.0:
        face_imp_pct = round(100.0 * (face_film_ml_s - baseline_face_film_ml_s) / baseline_face_film_ml_s, 3)

    return {
        "dp_mm": round(dp_m * 1e3, 6),
        "window_s": [t0, t1],
        "window_samples": int(np.sum(m)),
        "collector_q_ml_s": round(q_ml_s, 4),
        "collector_improvement_pct": collector_imp_pct,
        "face_film_flux_ml_s": round(face_film_ml_s, 4) if face_film_ml_s is not None else None,
        "rising_flux_total_ml_s": round(rising_flux_total_ml_s, 4) if rising_flux_total_ml_s is not None else None,
        "face_film_improvement_pct": face_imp_pct,
        "face_sub_delta1_mm": round(delta1_mm, 4) if delta1_mm is not None else None,
    }


def load_body_loads_csv(csv_path: pathlib.Path, body_label: str | None = None) -> list[tuple[float, float]]:
    """Read (t_s, torque_nm) from a body_loads CSV."""
    rows: list[tuple[float, float]] = []
    with csv_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError(f"Empty CSV: {csv_path}")
        t_col = "torque_about_axis_nm" if "torque_about_axis_nm" in reader.fieldnames else "torque_nm"
        if "t_s" not in reader.fieldnames or t_col not in reader.fieldnames:
            raise ValueError(f"CSV {csv_path} missing required columns (t_s, {t_col})")
        has_body = "body" in reader.fieldnames or "label" in reader.fieldnames
        b_col = "body" if "body" in reader.fieldnames else "label"
        for r in reader:
            if has_body and body_label is not None and r[b_col].strip() != body_label:
                continue
            rows.append((float(r["t_s"]), float(r[t_col])))
    return rows


def evaluate_m1036_health_gates(
    record: dict[str, Any],
    *,
    t1_abs_nm: float = 0.0,
    t2_abs_nm: float = 0.0,
    steady_samples: int = 0,
) -> dict[str, Any]:
    """Evaluate all 9/9 M1-036/RULES.md mandatory health gates on a run record."""
    scene = record.get("scene") or {}
    acc = scene.get("acceptance") or {}
    init = scene.get("initial_state") or {}
    n_fluid = int(init.get("fluid_particles") or 0)
    end_time_s = float(scene.get("end_time_s") or 0.0)

    acceptance_ok = bool(acc.get("pass") is True)
    finite_ok = bool(acc.get("finite", acceptance_ok) is True)
    deep_inside = int(acc.get("fluid_deeper_than_spacing_inside_bodies", 0))
    deep_inside_ok = deep_inside == 0

    housing_end = scene.get("fluid_inside_housing_walls_end") or {}
    housing_inside = int(housing_end.get("inside", 0))
    housing_ok = housing_inside == 0

    circ = scene.get("circulation")
    if isinstance(circ, dict):
        ledger_ok = bool(circ.get("ledger_closes_every_step") is True and circ.get("stopped") is None)
        excl = circ.get("excluded_oil") or {}
        runaway_count = int(excl.get("particles", 0))
        runaway_share = float(excl.get("share", runaway_count / n_fluid if n_fluid > 0 else 0.0))
    else:
        ledger_ok = acceptance_ok
        runaway_share = 0.0
    runaways_ok = runaway_share <= LIMIT_MAX_RUNAWAY_SHARE + EPS

    perf = scene.get("performance") or {}
    peak_vram = perf.get("peak_device_memory_mib")
    vram_ok = (
        peak_vram is not None
        and isinstance(peak_vram, (int, float))
        and math.isfinite(float(peak_vram))
        and float(peak_vram) <= LIMIT_MAX_VRAM_MIB + EPS
    )

    case_cfg = _scene_from_record_or_case(record)
    wcsph = case_cfg.get("wcsph") or {}
    # Decision 0038 default is wall_map_guard=true when omitted
    guard_expected = bool(wcsph.get("wall_map_guard", True))
    guard = scene.get("wall_map_guard")
    guard_schema_ok = True
    guard_finite = True
    guard_ever_put_back = 0
    guard_impulse_ns = 0.0
    if isinstance(guard, dict):
        totals = guard.get("totals")
        epb = guard.get("liquid_particles_ever_put_back")
        if not isinstance(totals, list) or len(totals) == 0 or epb is None or int(epb) < 0:
            guard_schema_ok = False
        else:
            guard_ever_put_back = int(epb)
            for g in totals:
                if not isinstance(g, dict) or "uses" not in g or "impulse_n_s" not in g:
                    guard_schema_ok = False
                    continue
                imp = g["impulse_n_s"]
                if not isinstance(imp, (list, tuple)) or len(imp) != 3:
                    guard_schema_ok = False
                    continue
                if not all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in imp):
                    guard_finite = False
                    continue
                guard_impulse_ns += math.sqrt(sum(float(v) * float(v) for v in imp))
    elif guard_expected:
        guard_schema_ok = False

    epb_share = (guard_ever_put_back / n_fluid) if n_fluid > 0 else 0.0
    torque_imp_ref = (abs(t1_abs_nm) + abs(t2_abs_nm)) * end_time_s
    guard_imp_ratio = (guard_impulse_ns * WHEEL_TIP_RADIUS_M / torque_imp_ref) if torque_imp_ref > 0.0 else 0.0
    guard_ok = (
        guard_schema_ok
        and guard_finite
        and epb_share <= LIMIT_MAX_GUARD_EVER_PUT_BACK_SHARE + EPS
        and (guard_imp_ratio <= LIMIT_MAX_GUARD_IMPULSE_RATIO + EPS if torque_imp_ref > 0.0 else True)
    )

    samples_ok = steady_samples >= LIMIT_MIN_STEADY_SAMPLES

    checks = {
        "acceptance_pass": acceptance_ok,
        "finite": finite_ok,
        "deep_inside_zero": deep_inside_ok,
        "ledger_or_mass_ok": ledger_ok,
        "housing_inside_zero": housing_ok,
        "runaways_le_1pct": runaways_ok,
        "guard_healthy": guard_ok,
        "vram_le_12gib": vram_ok,
        "steady_samples_ge_10": samples_ok,
    }
    passed = sum(1 for v in checks.values() if v)
    return {
        "health_pass": passed == LIMIT_HEALTH_GATES_TOTAL,
        "passed": passed,
        "total": LIMIT_HEALTH_GATES_TOTAL,
        "checks": checks,
        "peak_vram_mib": round(float(peak_vram), 2) if peak_vram is not None else None,
        "guard_ever_put_back_share": round(epb_share, 5),
        "guard_impulse_ratio": round(guard_imp_ratio, 5),
    }


def compute_wheel_trough_and_dense_ksum(
    fluid: np.ndarray,
    case: dict[str, Any],
    *,
    ksum_dense_threshold: float = 0.85,
) -> dict[str, Any]:
    """Compute wheel submerged tooth-trough fill and dense-submerged (ksum >= 0.85) fluid stats from PSSTATE."""
    scene = _scene_from_record_or_case(case)
    wheel_body = next(b for b in scene["bodies"] if b["label"] == "wheel")
    geom = _forensics().InvoluteGearGeom(wheel_body["shape"]["involute_gear"])
    dp = float(scene["spacing_m"])
    h = float((scene.get("wcsph") or {}).get("h_ratio", 1.5)) * dp
    reach = 2.0 * h
    h_oil = float(scene["fill_height_m"])
    vol_p = dp**3

    x, y, z = fluid[:, 0], fluid[:, 1], fluid[:, 2]
    r2 = np.hypot(x - geom.cx, y - geom.cy)
    dz = np.abs(z - geom.cz)
    sub = y < h_oil

    # Submerged tooth-trough fill fraction
    in_trough_sub = (r2 >= geom.rf) & (r2 <= geom.ra) & (dz <= geom.hl) & sub
    r_mid = 0.5 * (geom.rf + geom.ra)
    cos_a = max(-1.0, min(1.0, (geom.cy - h_oil) / r_mid))
    f_sub = math.acos(cos_a) / math.pi
    v_trough_sub = geom.trough_free_volume_m3() * f_sub
    trough_fill = (int(np.sum(in_trough_sub)) * vol_p / v_trough_sub) if v_trough_sub > 0.0 else 0.0

    # Near-wheel fluid Wendland C2 fluid ksum for dense-submerged identification (ksum >= 0.85)
    near_wheel = (r2 <= geom.ra + reach) & (dz <= geom.hl + reach) & sub
    n_near = int(np.sum(near_wheel))
    if n_near == 0:
        return {
            "wheel_submerged_trough_fill": round(trough_fill, 5),
            "n_wheel_near_sub": 0,
            "n_wheel_dense_sub": 0,
            "dense_sub_fraction": 0.0,
        }

    # Include particles within 2*reach of wheel to get accurate neighbor sums for near_wheel particles
    cand_mask = (r2 <= geom.ra + 2.0 * reach) & (dz <= geom.hl + 2.0 * reach)
    cand_pts = fluid[cand_mask, :3]
    near_pts = fluid[near_wheel, :3]
    tree = cKDTree(cand_pts)
    nbrs = tree.query_ball_point(near_pts, reach)
    alpha_w = 21.0 / (16.0 * math.pi * (h**3))
    ksums = np.zeros(n_near, dtype=np.float64)
    for i, idxs in enumerate(nbrs):
        diffs = cand_pts[idxs] - near_pts[i]
        dists = np.linalg.norm(diffs, axis=1)
        q = dists / h
        t = np.maximum(1.0 - 0.5 * q, 0.0)
        w = alpha_w * (t**4) * (2.0 * q + 1.0)
        ksums[i] = float(np.sum(w) * vol_p)

    n_dense = int(np.sum(ksums >= ksum_dense_threshold))
    return {
        "wheel_submerged_trough_fill": round(trough_fill, 5),
        "n_wheel_near_sub": n_near,
        "n_wheel_dense_sub": n_dense,
        "dense_sub_fraction": round(n_dense / n_near, 5),
    }


def extract_fzg_metrics(
    record: dict[str, Any],
    *,
    op_id: str | None = None,
    window_s: tuple[float, float] = (0.15, 0.35),
    fluid: np.ndarray | None = None,
    torque_csvs: dict[str, pathlib.Path] | None = None,
) -> dict[str, Any]:
    """Extract steady P_1, P_2, P_total, f_1, 9/9 health gates, and optional PSSTATE metrics."""
    scene_cfg = _scene_from_record_or_case(record)
    omegas = {str(b["label"]): float(b.get("omega_rad_s") or 0.0) for b in scene_cfg.get("bodies") or []}

    series_map: dict[str, list[tuple[float, float]]] = {}
    body_loads = (record.get("scene") or {}).get("body_loads") or {}
    for b in body_loads.get("bodies") or []:
        series_map[str(b["label"])] = [(float(r[0]), float(r[2])) for r in b.get("series") or []]
    if torque_csvs:
        for lbl, p in torque_csvs.items():
            series_map[lbl] = load_body_loads_csv(p, body_label=lbl)

    t0, t1 = float(window_s[0]), float(window_s[1])

    def mean_abs_torque(label: str) -> tuple[float, int]:
        ser = series_map.get(label) or []
        vals = [abs(v) for t, v in ser if t0 - 1e-12 <= t <= t1 + 1e-12 and math.isfinite(v)]
        if not vals:
            return 0.0, 0
        return statistics.fmean(vals), len(vals)

    has_pinion = "pinion" in omegas
    t1_nm, n1 = mean_abs_torque("pinion") if has_pinion else (0.0, 0)
    t2_nm, n2 = mean_abs_torque("wheel")
    p1_w = t1_nm * abs(omegas.get("pinion", 0.0))
    p2_w = t2_nm * abs(omegas.get("wheel", 0.0))
    p_total_w = p1_w + p2_w
    f1 = (p1_w / p_total_w) if p_total_w > 0.0 else 0.0
    steady_samples = min(n1, n2) if has_pinion else n2

    health = evaluate_m1036_health_gates(
        record,
        t1_abs_nm=t1_nm,
        t2_abs_nm=t2_nm,
        steady_samples=steady_samples,
    )

    out: dict[str, Any] = {
        "op_id": op_id,
        "dp_mm": round(float(scene_cfg["spacing_m"]) * 1e3, 6),
        "window_s": [t0, t1],
        "steady_samples": steady_samples,
        "T_1_nm": round(t1_nm, 6),
        "T_2_nm": round(t2_nm, 6),
        "P_1_w": round(p1_w, 4),
        "P_2_w": round(p2_w, 4),
        "P_total_w": round(p_total_w, 4),
        "f_1": round(f1, 5),
        "health": health,
    }
    if fluid is not None and "wheel" in omegas:
        out["psstate_wheel"] = compute_wheel_trough_and_dense_ksum(fluid, scene_cfg)
    return out


def compute_wheel_speed_ratio(p2_op11_w: float, p2_op12_w: float) -> float:
    if p2_op11_w <= 0.0:
        raise ValueError(f"p2_op11_w must be > 0 (got {p2_op11_w})")
    return float(p2_op12_w) / float(p2_op11_w)


# ============================================================================
# 2. Pre-Committed RULES.md §1-§4 Verdict Evaluators (Pure Functions)
# ============================================================================

def check_hard_veto(
    *,
    sm86_spill_bytes: int,
    mixed_2mm_gpu_h_per_s: float,
    small_set_passed: int,
    small_set_new_fails: int = 0,
    small_set_new_stops: int = 0,
    health_gates_passed: int = 9,
    health_gates_total: int = 9,
    is_combined: bool = False,
) -> dict[str, Any]:
    """RULES.md §1 Hard Performance & Stability Veto."""
    speed_limit = LIMIT_MIXED_2MM_COMBINED if is_combined else LIMIT_MIXED_2MM_INDIVIDUAL
    checks = {
        "zero_sm86_spill": int(sm86_spill_bytes) == 0,
        "mixed_2mm_within_budget": float(mixed_2mm_gpu_h_per_s) <= speed_limit + EPS,
        "small_set_non_regressing": (
            int(small_set_passed) >= LIMIT_SMALL_SET_MIN_PASSED
            and int(small_set_new_fails) == 0
            and int(small_set_new_stops) == 0
        ),
        "health_gates_9_of_9": (
            int(health_gates_total) == LIMIT_HEALTH_GATES_TOTAL
            and int(health_gates_passed) == LIMIT_HEALTH_GATES_TOTAL
        ),
    }
    reasons: list[str] = []
    if not checks["zero_sm86_spill"]:
        reasons.append(f"sm_86 register spill {sm86_spill_bytes} B > 0 B")
    if not checks["mixed_2mm_within_budget"]:
        reasons.append(f"mixed_2mm {mixed_2mm_gpu_h_per_s:.4f} > {speed_limit:.3f} GPU-h/s")
    if not checks["small_set_non_regressing"]:
        reasons.append(
            f"small_set regression (passed={small_set_passed}, new_fails={small_set_new_fails}, new_stops={small_set_new_stops})"
        )
    if not checks["health_gates_9_of_9"]:
        reasons.append(f"health gates {health_gates_passed}/{health_gates_total} != 9/9")

    vetoed = len(reasons) > 0
    return {
        "vetoed": vetoed,
        "pass": not vetoed,
        "mixed_2mm_limit": speed_limit,
        "checks": checks,
        "reasons": reasons,
    }


def judge_c1(
    *,
    fill_0_1mm: float,
    delta1_max_dev_pct: float,
    disk_film_improvement_pct: float,
    hard_veto: dict[str, Any],
    candidate_name: str = "C1",
    mixed_2mm_gpu_h_per_s: float | None = None,
) -> dict[str, Any]:
    """RULES.md §2 keep/reject judge for C1_shear_clean_riemann (C1a or C1b)."""
    checks = {
        "hard_veto_pass": bool(hard_veto["pass"]),
        "fill_0_ge_070": float(fill_0_1mm) >= 0.70 - EPS,
        "delta1_within_20pct": float(delta1_max_dev_pct) <= 20.0 + EPS,
        "disk_film_ge_40pct": float(disk_film_improvement_pct) >= 40.0 - EPS,
    }
    reasons: list[str] = []
    if not checks["hard_veto_pass"]:
        reasons.extend(hard_veto["reasons"])
    if float(fill_0_1mm) < 0.50 - EPS:
        reasons.append(f"reject trigger: fill_0={fill_0_1mm:.3f} < 0.50")
    elif not checks["fill_0_ge_070"]:
        reasons.append(f"fill_0={fill_0_1mm:.3f} < 0.70 keep threshold")
    if not checks["delta1_within_20pct"]:
        reasons.append(f"delta_1 spread {delta1_max_dev_pct:.2f}% > 20.0%")
    if not checks["disk_film_ge_40pct"]:
        reasons.append(f"disk_film improvement {disk_film_improvement_pct:.2f}% < +40.0%")

    keep = all(checks.values())
    return {
        "candidate": candidate_name,
        "verdict": "keep" if keep else "reject",
        "keep": keep,
        "metrics": {
            "fill_0_1mm": round(float(fill_0_1mm), 5),
            "delta1_max_dev_pct": round(float(delta1_max_dev_pct), 3),
            "disk_film_improvement_pct": round(float(disk_film_improvement_pct), 3),
            "mixed_2mm_gpu_h_per_s": round(float(mixed_2mm_gpu_h_per_s), 5)
            if mixed_2mm_gpu_h_per_s is not None
            else None,
        },
        "checks": checks,
        "reasons": reasons,
    }


def select_c1_winner(c1a: dict[str, Any], c1b: dict[str, Any]) -> dict[str, Any]:
    """RULES.md §2 head-to-head winner between C1a (Balsara) and C1b (MUSCL).

    Among passing candidates, prefers higher fill_0, then tighter delta_1 convergence,
    then lower mixed_2mm GPU-h/s.
    """
    a_ok = bool(c1a["keep"])
    b_ok = bool(c1b["keep"])
    if a_ok and not b_ok:
        return {"winner": c1a["candidate"], "reason": "only C1a passed all keep thresholds", "c1a": c1a, "c1b": c1b}
    if b_ok and not a_ok:
        return {"winner": c1b["candidate"], "reason": "only C1b passed all keep thresholds", "c1a": c1a, "c1b": c1b}
    if not a_ok and not b_ok:
        return {"winner": None, "reason": "both C1a and C1b rejected", "c1a": c1a, "c1b": c1b}

    def rank_key(res: dict[str, Any]) -> tuple[float, float, float]:
        m = res["metrics"]
        spd = m["mixed_2mm_gpu_h_per_s"]
        return (
            float(m["fill_0_1mm"]),
            -float(m["delta1_max_dev_pct"]),
            -(float(spd) if spd is not None else 0.0),
        )

    ka, kb = rank_key(c1a), rank_key(c1b)
    if ka >= kb:
        winner = c1a["candidate"]
        reason = "C1a won tie-break on (fill_0, delta_1 convergence, GPU-h/s)"
    else:
        winner = c1b["candidate"]
        reason = "C1b won tie-break on (fill_0, delta_1 convergence, GPU-h/s)"
    return {"winner": winner, "reason": reason, "c1a": c1a, "c1b": c1b}


def judge_c2(
    *,
    p1_baseline_w: float,
    p1_candidate_w: float,
    f1_baseline: float,
    f1_candidate: float,
    dense_wheel_torque_baseline_nm: float,
    dense_wheel_torque_candidate_nm: float,
    hard_veto: dict[str, Any],
) -> dict[str, Any]:
    """RULES.md §2 keep/reject judge for C2_ksum_splash_gate."""
    if p1_baseline_w <= 0.0 or abs(dense_wheel_torque_baseline_nm) <= 0.0:
        raise ValueError("Baseline P_1 and dense wheel torque must be > 0")
    p1_drop_pct = 100.0 * (p1_baseline_w - p1_candidate_w) / p1_baseline_w
    f1_drop_pp = 100.0 * (f1_baseline - f1_candidate)
    dense_change_pct = (
        100.0
        * abs(dense_wheel_torque_candidate_nm - dense_wheel_torque_baseline_nm)
        / abs(dense_wheel_torque_baseline_nm)
    )
    dense_collapse_pct = (
        100.0
        * (abs(dense_wheel_torque_baseline_nm) - abs(dense_wheel_torque_candidate_nm))
        / abs(dense_wheel_torque_baseline_nm)
    )

    checks = {
        "hard_veto_pass": bool(hard_veto["pass"]),
        "p1_drop_ge_25pct": p1_drop_pct >= 25.0 - EPS,
        "f1_drop_ge_8pp": f1_drop_pp >= 8.0 - EPS,
        "dense_wheel_change_lt_15pct": dense_change_pct < 15.0 - EPS,
    }
    reasons: list[str] = []
    if not checks["hard_veto_pass"]:
        reasons.extend(hard_veto["reasons"])
    if not checks["p1_drop_ge_25pct"]:
        reasons.append(f"P_1 drop {p1_drop_pct:.2f}% < 25.0%")
    if f1_drop_pp < 5.0 - EPS:
        reasons.append(f"reject trigger: f_1 improved {f1_drop_pp:.2f} pp < 5.0 pp")
    elif not checks["f1_drop_ge_8pp"]:
        reasons.append(f"f_1 drop {f1_drop_pp:.2f} pp < 8.0 pp")
    if dense_collapse_pct > 20.0 + EPS:
        reasons.append(f"reject trigger: dense submerged wheel drag collapsed {dense_collapse_pct:.2f}% > 20.0%")
    elif not checks["dense_wheel_change_lt_15pct"]:
        reasons.append(f"dense submerged wheel torque changed {dense_change_pct:.2f}% >= 15.0%")

    keep = all(checks.values())
    return {
        "candidate": "C2_ksum_splash_gate",
        "verdict": "keep" if keep else "reject",
        "keep": keep,
        "metrics": {
            "p1_drop_pct": round(p1_drop_pct, 3),
            "f1_drop_pp": round(f1_drop_pp, 3),
            "dense_wheel_change_pct": round(dense_change_pct, 3),
            "dense_wheel_collapse_pct": round(dense_collapse_pct, 3),
        },
        "checks": checks,
        "reasons": reasons,
    }


def judge_c3(
    *,
    p2_op11_baseline_w: float,
    p2_op12_baseline_w: float,
    p2_op11_candidate_w: float,
    p2_op12_candidate_w: float,
    laminar_small_set_zero_ulp: bool,
    hard_veto: dict[str, Any],
) -> dict[str, Any]:
    """RULES.md §2 keep/reject judge for C3_sps_les_wallfn."""
    if p2_op11_candidate_w <= 0.0 or p2_op12_baseline_w <= 0.0:
        raise ValueError("p2_op11_candidate_w and p2_op12_baseline_w must be > 0")
    speed_ratio = p2_op12_candidate_w / p2_op11_candidate_w
    op12_raise_pct = 100.0 * (p2_op12_candidate_w - p2_op12_baseline_w) / p2_op12_baseline_w

    def gap_closure_pct(base_w: float, cand_w: float, cfd_w: float) -> float:
        gap0 = abs(cfd_w - base_w)
        if gap0 <= EPS:
            return 100.0 if abs(cfd_w - cand_w) <= EPS else 0.0
        return 100.0 * (gap0 - abs(cfd_w - cand_w)) / gap0

    close_op11 = gap_closure_pct(p2_op11_baseline_w, p2_op11_candidate_w, LIU_REF["OP-11"]["cfd_wheel_w"])
    close_op12 = gap_closure_pct(p2_op12_baseline_w, p2_op12_candidate_w, LIU_REF["OP-12"]["cfd_wheel_w"])

    checks = {
        "hard_veto_pass": bool(hard_veto["pass"]),
        "speed_ratio_ge_2_0": speed_ratio >= 2.0 - EPS,
        "op11_closer_ge_30pct": close_op11 >= 30.0 - EPS,
        "op12_closer_ge_30pct": close_op12 >= 30.0 - EPS,
        "op12_raise_ge_20pct": op12_raise_pct >= 20.0 - EPS,
        "laminar_zero_ulp": bool(laminar_small_set_zero_ulp),
    }
    reasons: list[str] = []
    if not checks["hard_veto_pass"]:
        reasons.extend(hard_veto["reasons"])
    if not checks["speed_ratio_ge_2_0"]:
        reasons.append(f"P_2(OP-12)/P_2(OP-11) = {speed_ratio:.3f} < 2.0")
    if not checks["op11_closer_ge_30pct"]:
        reasons.append(f"OP-11 gap closure {close_op11:.2f}% < 30.0%")
    if not checks["op12_closer_ge_30pct"]:
        reasons.append(f"OP-12 gap closure {close_op12:.2f}% < 30.0%")
    if not checks["op12_raise_ge_20pct"]:
        reasons.append(f"reject trigger: OP-12 P_2 rise {op12_raise_pct:.2f}% < 20.0%")
    if not checks["laminar_zero_ulp"]:
        reasons.append("reject trigger: laminar Re_d <= 130 small_set not 0 ULP unchanged")

    keep = all(checks.values())
    return {
        "candidate": "C3_sps_les_wallfn",
        "verdict": "keep" if keep else "reject",
        "keep": keep,
        "metrics": {
            "p2_op12_over_op11": round(speed_ratio, 4),
            "op11_cfd_gap_closure_pct": round(close_op11, 3),
            "op12_cfd_gap_closure_pct": round(close_op12, 3),
            "op12_p2_raise_pct": round(op12_raise_pct, 3),
        },
        "checks": checks,
        "reasons": reasons,
    }


def judge_c5(
    *,
    c1_collector_ml_s: float,
    c5_collector_ml_s: float | None,
    f1_reference: float | None,
    f1_with_c5: float | None,
    hard_veto: dict[str, Any] | None,
) -> dict[str, Any]:
    """RULES.md §2 conditional keep/reject judge for C5_capillary_film_cohesion."""
    if float(c1_collector_ml_s) >= 130.0 - EPS:
        return {
            "candidate": "C5_capillary_film_cohesion",
            "verdict": "skipped_not_needed",
            "keep": False,
            "metrics": {"c1_collector_ml_s": round(float(c1_collector_ml_s), 3)},
            "checks": {"c5_triggered": False},
            "reasons": ["C1 alone reached >= 130 mL/s; C5 not needed"],
        }
    if c5_collector_ml_s is None or f1_reference is None or f1_with_c5 is None or hard_veto is None:
        raise ValueError("C5 was triggered (C1 < 130 mL/s) so c5_collector_ml_s, f1_reference, f1_with_c5, hard_veto are required")
    if c1_collector_ml_s <= 0.0:
        raise ValueError("c1_collector_ml_s must be > 0")

    add_pct = 100.0 * (c5_collector_ml_s - c1_collector_ml_s) / c1_collector_ml_s
    f1_delta_pp = 100.0 * abs(f1_with_c5 - f1_reference)
    checks = {
        "c5_triggered": True,
        "hard_veto_pass": bool(hard_veto["pass"]),
        "collector_gain_ge_20pct": add_pct >= 20.0 - EPS,
        "f1_change_lt_5pp": f1_delta_pp < 5.0 - EPS,
    }
    reasons: list[str] = []
    if not checks["hard_veto_pass"]:
        reasons.extend(hard_veto["reasons"])
    if add_pct < 15.0 - EPS:
        reasons.append(f"reject trigger: C5 collector gain {add_pct:.2f}% < +15.0%")
    elif not checks["collector_gain_ge_20pct"]:
        reasons.append(f"C5 collector gain {add_pct:.2f}% < +20.0%")
    if not checks["f1_change_lt_5pp"]:
        reasons.append(f"reject trigger: FZG f_1 changed by {f1_delta_pp:.2f} pp >= 5.0 pp")

    keep = all(checks.values())
    return {
        "candidate": "C5_capillary_film_cohesion",
        "verdict": "keep" if keep else "reject",
        "keep": keep,
        "metrics": {
            "c1_collector_ml_s": round(float(c1_collector_ml_s), 3),
            "c5_collector_ml_s": round(float(c5_collector_ml_s), 3),
            "collector_gain_pct": round(add_pct, 3),
            "f1_delta_pp": round(f1_delta_pp, 3),
        },
        "checks": checks,
        "reasons": reasons,
    }


def judge_step3_advance(
    *,
    op10: dict[str, float],
    op11: dict[str, float],
    op12: dict[str, float],
    hard_veto: dict[str, Any],
) -> dict[str, Any]:
    """RULES.md §3 Step 3 Advance Gate at 1.5 mm (OP-10 / OP-11 / OP-12).

    Each op dict supplies `P_total_w`, `P_2_w`, `f_1`.
    `P_total` passes +-35% if within +-35% of Liu Exp OR Liu CFD for each OP.
    """
    op_checks: dict[str, Any] = {}
    all_within_35 = True
    for op_id, data in (("OP-10", op10), ("OP-11", op11), ("OP-12", op12)):
        ref = LIU_REF[op_id]
        pt = float(data["P_total_w"])
        err_exp_pct = 100.0 * (pt - ref["exp_total_w"]) / ref["exp_total_w"]
        err_cfd_pct = 100.0 * (pt - ref["cfd_total_w"]) / ref["cfd_total_w"]
        ok = (abs(err_exp_pct) <= 35.0 + EPS) or (abs(err_cfd_pct) <= 35.0 + EPS)
        all_within_35 = all_within_35 and ok
        op_checks[op_id] = {
            "P_total_w": round(pt, 3),
            "err_vs_exp_pct": round(err_exp_pct, 2),
            "err_vs_cfd_pct": round(err_cfd_pct, 2),
            "within_35pct": ok,
        }

    f1_op11 = float(op11["f_1"])
    f1_op12 = float(op12["f_1"])
    p2_10, p2_11, p2_12 = float(op10["P_2_w"]), float(op11["P_2_w"]), float(op12["P_2_w"])
    p2_ratio = (p2_12 / p2_11) if p2_11 > 0.0 else 0.0
    monotonic_p2 = p2_10 < p2_11 < p2_12

    checks = {
        "hard_veto_pass": bool(hard_veto["pass"]),
        "p_total_within_35pct_all_ops": all_within_35,
        "f1_op11_le_028": f1_op11 <= 0.28 + EPS,
        "f1_op12_le_028": f1_op12 <= 0.28 + EPS,
        "p2_monotonic": monotonic_p2,
        "p2_ratio_op12_over_op11_ge_2_2": p2_ratio >= 2.2 - EPS,
    }
    reasons: list[str] = []
    if not checks["hard_veto_pass"]:
        reasons.extend(hard_veto["reasons"])
    if not all_within_35:
        bad = [k for k, v in op_checks.items() if not v["within_35pct"]]
        reasons.append(f"P_total outside +-35% of Liu Exp/CFD on {', '.join(bad)}")
    if not checks["f1_op11_le_028"]:
        reasons.append(f"OP-11 f_1={f1_op11:.3f} > 0.28")
    if not checks["f1_op12_le_028"]:
        reasons.append(f"OP-12 f_1={f1_op12:.3f} > 0.28")
    if not monotonic_p2:
        reasons.append(f"P_2 not strictly monotonic ({p2_10:.2f}, {p2_11:.2f}, {p2_12:.2f} W)")
    if not checks["p2_ratio_op12_over_op11_ge_2_2"]:
        reasons.append(f"P_2(OP-12)/P_2(OP-11) = {p2_ratio:.3f} < 2.2")

    advance = all(checks.values())
    return {
        "advance_to_step3": advance,
        "verdict": "advance" if advance else "hold",
        "op_accuracy": op_checks,
        "p2_op12_over_op11": round(p2_ratio, 4),
        "checks": checks,
        "reasons": reasons,
    }


def check_dead_end_rule(
    *,
    gap_closure_pct: float,
    f1_op11: float,
    f1_op12: float,
    submerged_wheel_trough_fill: float,
) -> dict[str, Any]:
    """RULES.md §4 Pre-Committed Dead-End & Residual Rule (Stopping Criterion)."""
    closure_in_band = 65.0 - EPS <= float(gap_closure_pct) <= 80.0 + EPS
    f1_ok = float(f1_op11) <= 0.28 + EPS and float(f1_op12) <= 0.28 + EPS
    trough_evacuated = float(submerged_wheel_trough_fill) < 0.10 - EPS
    triggered = closure_in_band and f1_ok and trough_evacuated
    return {
        "triggered": triggered,
        "action": (
            "stop_single_phase_tuning_promote_stack_and_defer_aeration_to_m2"
            if triggered
            else "continue_normal_gate"
        ),
        "checks": {
            "gap_closure_65_to_80_pct": closure_in_band,
            "f1_le_028": f1_ok,
            "submerged_trough_fill_lt_10pct": trough_evacuated,
        },
        "metrics": {
            "gap_closure_pct": round(float(gap_closure_pct), 3),
            "f1_op11": round(float(f1_op11), 5),
            "f1_op12": round(float(f1_op12), 5),
            "submerged_wheel_trough_fill": round(float(submerged_wheel_trough_fill), 5),
        },
    }


def evaluate_verdict_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    """Evaluate any combination of RULES.md §1-§4 checks from a structured JSON bundle."""
    out: dict[str, Any] = {"schema_version": "m1-127-step2-verdict-v1"}
    if "hard_veto" in bundle:
        out["hard_veto"] = check_hard_veto(**bundle["hard_veto"])
    if "c1a" in bundle and "c1b" in bundle:
        r_a = judge_c1(**bundle["c1a"])
        r_b = judge_c1(**bundle["c1b"])
        out["c1_selection"] = select_c1_winner(r_a, r_b)
    elif "c1" in bundle:
        out["c1"] = judge_c1(**bundle["c1"])
    if "c2" in bundle:
        out["c2"] = judge_c2(**bundle["c2"])
    if "c3" in bundle:
        out["c3"] = judge_c3(**bundle["c3"])
    if "c5" in bundle:
        out["c5"] = judge_c5(**bundle["c5"])
    if "step3_advance" in bundle:
        out["step3_advance"] = judge_step3_advance(**bundle["step3_advance"])
    if "dead_end" in bundle:
        out["dead_end"] = check_dead_end_rule(**bundle["dead_end"])
    return out


# ============================================================================
# 3. CLI
# ============================================================================

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="M1-127 Step 2 metric extractor and RULES.md §1-§4 judge.")
    ap.add_argument(
        "--mode",
        required=True,
        choices=("diag_shear_bl", "diag_disk_film_short", "diag_wheel_only", "diag_fzg_2mm_pair", "verdict"),
        help="Analysis or verdict mode",
    )
    ap.add_argument("--in", dest="in_path", type=pathlib.Path, required=True, help="Primary input JSON (record.json, case.json, or verdict bundle)")
    ap.add_argument("--psstate", type=pathlib.Path, default=None, help="Optional PSSTATE format-2 binary checkpoint")
    ap.add_argument("--collector-csv", type=pathlib.Path, default=None, help="Optional collector CSV for diag_disk_film_short")
    ap.add_argument("--op", default=None, help="Operating point ID (OP-10/OP-11/OP-12)")
    ap.add_argument("--window", default=None, help="Steady window 't0,t1' in seconds")
    ap.add_argument("--out", type=pathlib.Path, default=None, help="Output JSON path (stdout if omitted)")
    args = ap.parse_args(argv)

    window_tuple: tuple[float, float] | None = None
    if args.window is not None:
        parts = [float(p.strip()) for p in args.window.split(",")]
        if len(parts) != 2 or parts[0] >= parts[1]:
            ap.error("--window must be 't0,t1' with t0 < t1")
        window_tuple = (parts[0], parts[1])

    in_obj = json.loads(args.in_path.read_text(encoding="utf-8"))
    fluid = read_psstate(args.psstate)[1] if args.psstate is not None else None

    if args.mode == "diag_shear_bl":
        if fluid is None:
            ap.error("--mode diag_shear_bl requires --psstate")
        result = extract_diag_shear_bl_metrics(fluid, in_obj)
    elif args.mode == "diag_disk_film_short":
        result = extract_diag_disk_film_short_metrics(
            in_obj,
            fluid=fluid,
            collector_csv=args.collector_csv,
            window_s=window_tuple or (0.40, 0.80),
        )
    elif args.mode in ("diag_wheel_only", "diag_fzg_2mm_pair"):
        default_win = (0.10, 0.25) if args.mode == "diag_wheel_only" else (0.15, 0.35)
        result = extract_fzg_metrics(
            in_obj,
            op_id=args.op,
            window_s=window_tuple or default_win,
            fluid=fluid,
        )
    else:
        result = evaluate_verdict_bundle(in_obj)

    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
