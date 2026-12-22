#!/usr/bin/env python3
"""Host rounding and cell-occupancy study for M1-115 Tier-1 Step 2 (cell-sorted float4 listless traversal).

LLM-built (R26/A84), not expert-reviewed. Host CPU only; zero GPU usage.
Compiles host_study.cpp into a temporary shared library in /tmp and evaluates:
  1. mixed_2mm saved state (all 342,965 active liquid particles),
  2. rest_4mm saved state (all 48,412 liquid particles),
  3. tank_h40 uniform rest lattice (16,000 particles) at origin and shifted by +1.0 m
     (both hydrostatic rest and uniform-density zero-gravity rest).

Outputs validation/runs/M1-115/listless_float4/host_summary.json.
"""
import argparse
import ctypes
import hashlib
import json
import math
import pathlib
import struct
import subprocess
import sys
import tempfile
import time

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / "validation/runs/M1-115/order_test"))
import reorder_state as rs  # noqa: E402

DATA_ROOT = pathlib.Path("/work/particlesimulation-data/validation")
MIXED_2MM_PATH = DATA_ROOT / "metrics/small_set/states/base_2mm_3s.bin"
REST_4MM_PATH = DATA_ROOT / "runs/M1-118/first_run/quick1/rest_4mm/states/record.state_0000000245.bin"

SHIFT_SURFACE_LO = 0.4
SHIFT_SURFACE_HI = 0.9
SHIFT_MAX_FRACTION = 0.05
DYADIC_MANTISSA_BITS = 10  # k in [512, 1024): exact in f32/f64, <=0.2% overhead, cx*cell exact in f32 for |cx|<16384


class StudyParams(ctypes.Structure):
    _fields_ = [
        ("h", ctypes.c_double),
        ("alpha", ctypes.c_double),
        ("dp", ctypes.c_double),
        ("mass", ctypes.c_double),
        ("rho0", ctypes.c_double),
        ("c0", ctypes.c_double),
        ("mu", ctypes.c_double),
        ("gx", ctypes.c_double),
        ("gy", ctypes.c_double),
        ("gz", ctypes.c_double),
        ("delta", ctypes.c_double),
        ("pfloor", ctypes.c_double),
        ("dt", ctypes.c_double),
        ("shift_coef", ctypes.c_double),
        ("w_dp", ctypes.c_double),
        ("surf_lo", ctypes.c_double),
        ("surf_hi", ctypes.c_double),
        ("max_shift", ctypes.c_double),
        ("ox", ctypes.c_double),
        ("oy", ctypes.c_double),
        ("oz", ctypes.c_double),
        ("cell", ctypes.c_double),
        ("nx", ctypes.c_int32),
        ("ny", ctypes.c_int32),
        ("nz", ctypes.c_int32),
        ("limiter", ctypes.c_int32),
        ("visc_form", ctypes.c_int32),
        ("pfloor_on", ctypes.c_int32),
    ]


class StudyMetrics(ctypes.Structure):
    _fields_ = [
        ("total_pairs_ref", ctypes.c_uint64),
        ("total_pairs_f4", ctypes.c_uint64),
        ("missed_pairs", ctypes.c_uint64),
        ("extra_pairs", ctypes.c_uint64),
        ("max_dr_over_dp", ctypes.c_double),
        ("drift_total_pairs_ref", ctypes.c_uint64),
        ("drift_missed_pairs", ctypes.c_uint64),
        ("drift_extra_pairs", ctypes.c_uint64),
        ("drift_max_dr_over_dp", ctypes.c_double),
        ("max_drift_over_cell", ctypes.c_double),
        ("a_abs_median", ctypes.c_double),
        ("a_abs_p99", ctypes.c_double),
        ("a_abs_max", ctypes.c_double),
        ("a_rel_median", ctypes.c_double),
        ("a_rel_p99", ctypes.c_double),
        ("a_rel_max", ctypes.c_double),
        ("a_scale_rms", ctypes.c_double),
        ("drho_abs_median", ctypes.c_double),
        ("drho_abs_p99", ctypes.c_double),
        ("drho_abs_max", ctypes.c_double),
        ("drho_rel_median", ctypes.c_double),
        ("drho_rel_p99", ctypes.c_double),
        ("drho_rel_max", ctypes.c_double),
        ("drho_scale_rms", ctypes.c_double),
        ("drho_kick_abs_median", ctypes.c_double),
        ("drho_kick_abs_p99", ctypes.c_double),
        ("drho_kick_abs_max", ctypes.c_double),
        ("drho_kick_rel_median", ctypes.c_double),
        ("drho_kick_rel_p99", ctypes.c_double),
        ("drho_kick_rel_max", ctypes.c_double),
        ("drho_kick_scale_rms", ctypes.c_double),
        ("shift_abs_dp_median", ctypes.c_double),
        ("shift_abs_dp_p99", ctypes.c_double),
        ("shift_abs_dp_max", ctypes.c_double),
        ("shift_abs_dp_max_no_flip", ctypes.c_double),
        ("shift_rel_median", ctypes.c_double),
        ("shift_rel_p99", ctypes.c_double),
        ("shift_rel_max", ctypes.c_double),
        ("shift_max_ref_dp", ctypes.c_double),
        ("shift_active_count", ctypes.c_uint64),
        ("shift_class_flips", ctypes.c_uint64),
        ("shift_gamma_abs_max", ctypes.c_double),
        ("interior_count", ctypes.c_uint64),
        ("interior_a_diff_max", ctypes.c_double),
        ("interior_a_f4_max", ctypes.c_double),
        ("interior_a_ref_max", ctypes.c_double),
        ("interior_drho_diff_max", ctypes.c_double),
        ("interior_p_err_dp_pa", ctypes.c_double),
        ("interior_p_err_col_pa", ctypes.c_double),
    ]


_LIB_CACHE = {}


def load_lib():
    """Compile host_study.cpp into /tmp and load it as a ctypes shared library."""
    src = HERE / "host_study.cpp"
    src_hash = hashlib.sha256(src.read_bytes()).hexdigest()[:16]
    if src_hash in _LIB_CACHE:
        return _LIB_CACHE[src_hash]
    out_so = pathlib.Path(tempfile.gettempdir()) / f"ps_listless_float4_{src_hash}.so"
    if not out_so.exists():
        tmp_so = out_so.with_name(f"{out_so.name}.{time.time_ns()}.tmp")
        subprocess.run(
            ["g++", "-O3", "-fno-fast-math", "-std=c++17", "-shared", "-fPIC",
             str(src), "-o", str(tmp_so)],
            check=True,
        )
        tmp_so.replace(out_so)
    lib = ctypes.CDLL(str(out_so))
    dbl_p = ctypes.POINTER(ctypes.c_double)
    u32_p = ctypes.POINTER(ctypes.c_uint32)
    u8_p = ctypes.POINTER(ctypes.c_uint8)
    lib.ps_cell_occupancy.restype = ctypes.c_uint32
    lib.ps_cell_occupancy.argtypes = [
        dbl_p, dbl_p, dbl_p, ctypes.c_uint32,
        ctypes.c_double, ctypes.c_double, ctypes.c_double, ctypes.c_double,
        ctypes.c_int32, ctypes.c_int32, ctypes.c_int32, u32_p,
    ]
    lib.ps_run_study.restype = ctypes.c_int
    lib.ps_run_study.argtypes = [
        dbl_p, dbl_p, dbl_p, dbl_p, dbl_p, dbl_p, dbl_p, ctypes.c_uint32,
        u8_p, ctypes.c_double, ctypes.POINTER(StudyParams), ctypes.POINTER(StudyMetrics),
    ]
    _LIB_CACHE[src_hash] = lib
    return lib


def wendland_alpha(h: float) -> float:
    return 21.0 / (16.0 * math.pi * h ** 3)


def wendland_w(r: float, h: float) -> float:
    q = r / h
    if q >= 2.0:
        return 0.0
    t = 1.0 - 0.5 * q
    return wendland_alpha(h) * (t ** 4) * (2.0 * q + 1.0)


def dyadic_cell_f32(threshold: float, bits: int = DYADIC_MANTISSA_BITS):
    """Return smallest dyadic rational k * 2^e >= threshold with k < 2^bits.

    Guarantees:
      1. cell == float(np.float32(cell)) exactly (0 ULP f64<->f32 conversion error).
      2. dcx * float32(cell) is 0-ULP exact for dcx in {-1, 0, +1} and |cx| < 2^(24 - bits).
      3. cell >= threshold with relative overhead <= 2^(-(bits - 1)).
    """
    if not (math.isfinite(threshold) and threshold > 0.0):
        raise ValueError(f"threshold must be finite and > 0, got {threshold}")
    _, exp = math.frexp(threshold)  # threshold in [0.5, 1.0) * 2^exp
    e = exp - bits
    scale = math.ldexp(1.0, -e)
    k = math.ceil(threshold * scale)
    if k >= (1 << bits):
        k = (k + 1) // 2
        e += 1
    cell = math.ldexp(float(k), e)
    assert cell >= threshold, f"{cell} < {threshold}"
    assert float(np.float32(cell)) == cell, "dyadic cell must be exact in float32"
    return cell, int(k), int(e)


def compute_occupancy(lib, x, y, z, ox, oy, oz, cell, nx, ny, nz):
    n = len(x)
    counts = np.empty(n, dtype=np.uint32)
    dbl_p = ctypes.POINTER(ctypes.c_double)
    u32_p = ctypes.POINTER(ctypes.c_uint32)
    nonempty = lib.ps_cell_occupancy(
        x.ctypes.data_as(dbl_p), y.ctypes.data_as(dbl_p), z.ctypes.data_as(dbl_p),
        ctypes.c_uint32(n),
        ox, oy, oz, cell, nx, ny, nz,
        counts.ctypes.data_as(u32_p),
    )
    occ = counts[:nonempty].astype(np.int64)
    occ_sorted = np.sort(occ)
    warps_needed = int(np.sum((occ + 31) // 32))
    warp_eff = float(n) / float(32 * warps_needed) if warps_needed > 0 else 0.0
    # Tile-capped 1-warp-per-cell (if a cell > 32, warp loops over ceil(occ/32) tiles of 32)
    le32 = int(np.sum(occ <= 32))
    le64 = int(np.sum(occ <= 64))
    return {
        "grid_dims": [int(nx), int(ny), int(nz)],
        "total_cells": int(nx * ny * nz),
        "nonempty_cells": int(nonempty),
        "particles": int(n),
        "mean": float(occ.mean()),
        "median": float(np.percentile(occ_sorted, 50)),
        "p95": float(np.percentile(occ_sorted, 95)),
        "p99": float(np.percentile(occ_sorted, 99)),
        "max": int(occ_sorted[-1]),
        "frac_le_32": float(le32) / float(nonempty),
        "frac_le_64": float(le64) / float(nonempty),
        "cells_gt_32": int(nonempty - le32),
        "warps_needed_1warp_per_32": warps_needed,
        "warp_efficiency_pct": 100.0 * warp_eff,
    }


def metrics_to_dict(m: StudyMetrics):
    return {
        "neighbours_step_start": {
            "total_pairs_ref": int(m.total_pairs_ref),
            "total_pairs_f4": int(m.total_pairs_f4),
            "missed_pairs": int(m.missed_pairs),
            "extra_pairs": int(m.extra_pairs),
            "max_dr_over_dp": float(m.max_dr_over_dp),
        },
        "neighbours_post_drift_step_start_cells": {
            "total_pairs_ref": int(m.drift_total_pairs_ref),
            "missed_pairs": int(m.drift_missed_pairs),
            "extra_pairs": int(m.drift_extra_pairs),
            "max_dr_over_dp": float(m.drift_max_dr_over_dp),
            "max_drift_over_cell": float(m.max_drift_over_cell),
        },
        "acceleration": {
            "abs_median_m_s2": float(m.a_abs_median),
            "abs_p99_m_s2": float(m.a_abs_p99),
            "abs_max_m_s2": float(m.a_abs_max),
            "rel_median": float(m.a_rel_median),
            "rel_p99": float(m.a_rel_p99),
            "rel_max": float(m.a_rel_max),
            "rms_scale_m_s2": float(m.a_scale_rms),
        },
        "density_rate_step_start": {
            "abs_median_kg_m3_s": float(m.drho_abs_median),
            "abs_p99_kg_m3_s": float(m.drho_abs_p99),
            "abs_max_kg_m3_s": float(m.drho_abs_max),
            "rel_median": float(m.drho_rel_median),
            "rel_p99": float(m.drho_rel_p99),
            "rel_max": float(m.drho_rel_max),
            "rms_scale_kg_m3_s": float(m.drho_scale_rms),
        },
        "density_rate_post_kick": {
            "abs_median_kg_m3_s": float(m.drho_kick_abs_median),
            "abs_p99_kg_m3_s": float(m.drho_kick_abs_p99),
            "abs_max_kg_m3_s": float(m.drho_kick_abs_max),
            "rel_median": float(m.drho_kick_rel_median),
            "rel_p99": float(m.drho_kick_rel_p99),
            "rel_max": float(m.drho_kick_rel_max),
            "rms_scale_kg_m3_s": float(m.drho_kick_scale_rms),
        },
        "shift_post_drift": {
            "abs_median_dp": float(m.shift_abs_dp_median),
            "abs_p99_dp": float(m.shift_abs_dp_p99),
            "abs_max_dp": float(m.shift_abs_dp_max),
            "abs_max_no_flip_dp": float(m.shift_abs_dp_max_no_flip),
            "rel_median_active": float(m.shift_rel_median),
            "rel_p99_active": float(m.shift_rel_p99),
            "rel_max_active": float(m.shift_rel_max),
            "max_ref_shift_dp": float(m.shift_max_ref_dp),
            "active_count_gt_1e_6_dp": int(m.shift_active_count),
            "surface_class_flips": int(m.shift_class_flips),
            "gamma_abs_max": float(m.shift_gamma_abs_max),
        },
    }


def run_case(lib, x, y, z, vx, vy, vz, rho, params: StudyParams,
             interior_mask=None, col_height_m: float = 0.10):
    x = np.ascontiguousarray(x, dtype=np.float64)
    y = np.ascontiguousarray(y, dtype=np.float64)
    z = np.ascontiguousarray(z, dtype=np.float64)
    vx = np.ascontiguousarray(vx, dtype=np.float64)
    vy = np.ascontiguousarray(vy, dtype=np.float64)
    vz = np.ascontiguousarray(vz, dtype=np.float64)
    rho = np.ascontiguousarray(rho, dtype=np.float64)
    n = len(x)
    dbl_p = ctypes.POINTER(ctypes.c_double)
    u8_p = ctypes.POINTER(ctypes.c_uint8)
    mask_ptr = None
    if interior_mask is not None:
        interior_mask = np.ascontiguousarray(interior_mask, dtype=np.uint8)
        mask_ptr = interior_mask.ctypes.data_as(u8_p)
    m = StudyMetrics()
    t0 = time.perf_counter()
    rc = lib.ps_run_study(
        x.ctypes.data_as(dbl_p), y.ctypes.data_as(dbl_p), z.ctypes.data_as(dbl_p),
        vx.ctypes.data_as(dbl_p), vy.ctypes.data_as(dbl_p), vz.ctypes.data_as(dbl_p),
        rho.ctypes.data_as(dbl_p), ctypes.c_uint32(n),
        mask_ptr, ctypes.c_double(col_height_m),
        ctypes.byref(params), ctypes.byref(m),
    )
    elapsed_s = time.perf_counter() - t0
    if rc != 0:
        raise RuntimeError(f"ps_run_study failed with {rc}")
    occ = compute_occupancy(lib, x, y, z, params.ox, params.oy, params.oz,
                            params.cell, params.nx, params.ny, params.nz)
    res = metrics_to_dict(m)
    res["cell_occupancy"] = occ
    res["elapsed_s"] = round(elapsed_s, 3)
    if interior_mask is not None:
        res["interior_lattice"] = {
            "interior_count": int(m.interior_count),
            "max_a_diff_m_s2": float(m.interior_a_diff_max),
            "max_a_f4_m_s2": float(m.interior_a_f4_max),
            "max_a_ref_m_s2": float(m.interior_a_ref_max),
            "max_drho_diff_kg_m3_s": float(m.interior_drho_diff_max),
            "equiv_p_err_dp_pa": float(m.interior_p_err_dp_pa),
            "equiv_p_err_col_pa": float(m.interior_p_err_col_pa),
        }
    return res


def run_saved_state(lib, path: pathlib.Path, label: str):
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    st = rs.State(raw)
    del raw
    live = st.a["removed"] == 0
    x = st.a["x"].view("<f8")[live]
    y = st.a["y"].view("<f8")[live]
    z = st.a["z"].view("<f8")[live]
    vx = st.a["vx"].view("<f8")[live]
    vy = st.a["vy"].view("<f8")[live]
    vz = st.a["vz"].view("<f8")[live]
    rho = st.a["rho"].view("<f8")[live]

    case = st.header["case"]
    w = case["wcsph"]
    dp = float(case["spacing_m"])
    h = float(w["h_ratio"]) * dp
    rho0 = float(case["density_kg_m3"])
    c0 = float(case["sound_speed_m_s"])
    dt = struct.unpack("<d", struct.pack("<Q", st.header["dt_bits"]))[0]

    threshold = 2.0 * h + 2.0 * 0.1 * c0 * dt
    cell, k_dy, e_dy = dyadic_cell_f32(threshold)

    pad = float(w["wall_layers"]) * dp
    ox, oy, oz = -pad, -pad, -pad
    hi = [float(s) + pad for s in case["housing"]["size_m"]]
    nx = math.floor((hi[0] - ox) / cell) + 1
    ny = math.floor((hi[1] - oy) / cell) + 1
    nz = math.floor((hi[2] - oz) / cell) + 1

    params = StudyParams(
        h=h, alpha=wendland_alpha(h), dp=dp, mass=rho0 * dp ** 3,
        rho0=rho0, c0=c0, mu=float(w["viscosity_pa_s"]),
        gx=0.0, gy=-float(w["gravity_m_s2"]), gz=0.0,
        delta=float(w["density_diffusion_delta"]),
        pfloor=float(w.get("tensile_pressure_floor_pa") or 0.0),
        dt=dt, shift_coef=float(w["particle_shifting"]),
        w_dp=wendland_w(dp, h),
        surf_lo=SHIFT_SURFACE_LO, surf_hi=SHIFT_SURFACE_HI,
        max_shift=SHIFT_MAX_FRACTION * dp,
        ox=ox, oy=oy, oz=oz, cell=cell,
        nx=nx, ny=ny, nz=nz,
        limiter=1 if w.get("riemann_dissipation_limiter", True) else 0,
        visc_form=1 if w.get("viscosity_form") == "monaghan_central" else 0,
        pfloor_on=1 if w.get("tensile_pressure_floor_pa") is not None else 0,
    )
    res = run_case(lib, x, y, z, vx, vy, vz, rho, params)
    res["meta"] = {
        "label": label,
        "state_path": str(path),
        "state_sha256": sha,
        "step": int(st.header["step"]),
        "time_s": float(st.header["time_s"]),
        "total_slots": int(st.n),
        "active_particles": int(len(x)),
        "dp_m": dp,
        "h_m": h,
        "support_2h_m": 2.0 * h,
        "c0_m_s": c0,
        "dt_s": dt,
        "cell_threshold_m": threshold,
        "cell_dyadic_m": cell,
        "cell_dyadic_k": k_dy,
        "cell_dyadic_exp": e_dy,
        "cell_overhead_over_threshold_pct": 100.0 * (cell / threshold - 1.0),
        "cell_overhead_over_2h_pct": 100.0 * (cell / (2.0 * h) - 1.0),
    }
    return res


def build_tank_h40(shift_m: float = 0.0, hydrostatic: bool = True, shift_origin: bool = False,
                   uniform_pressure_pa: float = 0.0):
    """Build the exact 16,000-particle tank_h40 uniform lattice (20 x 20 x 40)."""
    dp = 0.0025
    h = 1.5 * dp
    rho0 = 1000.0
    g = 9.81 if hydrostatic else 0.0
    depth = 0.10
    c0 = 10.0 * math.sqrt(2.0 * 9.81 * depth)
    dt_acoustic = 0.25 * h / (1.1 * c0)
    steps = math.ceil(1.5 / dt_acoustic)
    dt = 1.5 / steps

    nx_p, ny_p, nz_p = 20, 20, 40
    ix, iy, iz = np.meshgrid(np.arange(nx_p), np.arange(ny_p), np.arange(nz_p), indexing="ij")
    x = (ix.ravel() + 0.5) * dp + shift_m
    y = (iy.ravel() + 0.5) * dp + shift_m
    z = (iz.ravel() + 0.5) * dp + shift_m
    n = len(x)
    vx = np.zeros(n, dtype=np.float64)
    vy = np.zeros(n, dtype=np.float64)
    vz = np.zeros(n, dtype=np.float64)
    if hydrostatic:
        # z relative to tank bottom (shift_m)
        rho = rho0 + rho0 * g * (depth - (z - shift_m)) / (c0 * c0)
    else:
        rho = np.full(n, rho0 + uniform_pressure_pa / (c0 * c0), dtype=np.float64)

    # Interior particles: at least 2h = 3*dp away from all 6 tank faces (symmetric fluid stencil)
    interior = (
        (ix.ravel() >= 3) & (ix.ravel() <= nx_p - 4) &
        (iy.ravel() >= 3) & (iy.ravel() <= ny_p - 4) &
        (iz.ravel() >= 3) & (iz.ravel() <= nz_p - 4)
    ).astype(np.uint8)

    threshold = 2.0 * h + 2.0 * 0.1 * c0 * dt
    cell, k_dy, e_dy = dyadic_cell_f32(threshold)
    pad = 3.0 * dp
    ox = (shift_m - pad) if shift_origin else -pad
    oy = (shift_m - pad) if shift_origin else -pad
    oz = (shift_m - pad) if shift_origin else -pad
    hi_x = shift_m + 0.05 + pad
    hi_y = shift_m + 0.05 + pad
    hi_z = shift_m + 0.12 + pad
    nx = math.floor((hi_x - ox) / cell) + 1
    ny = math.floor((hi_y - oy) / cell) + 1
    nz = math.floor((hi_z - oz) / cell) + 1

    params = StudyParams(
        h=h, alpha=wendland_alpha(h), dp=dp, mass=rho0 * dp ** 3,
        rho0=rho0, c0=c0, mu=0.001,
        gx=0.0, gy=0.0, gz=-g,
        delta=0.1, pfloor=-100000.0,
        dt=dt, shift_coef=2.0, w_dp=wendland_w(dp, h),
        surf_lo=SHIFT_SURFACE_LO, surf_hi=SHIFT_SURFACE_HI,
        max_shift=SHIFT_MAX_FRACTION * dp,
        ox=ox, oy=oy, oz=oz, cell=cell,
        nx=nx, ny=ny, nz=nz,
        limiter=1, visc_form=0, pfloor_on=1,
    )
    meta = {
        "shift_m": shift_m,
        "hydrostatic": hydrostatic,
        "shift_origin": shift_origin,
        "active_particles": n,
        "dp_m": dp,
        "h_m": h,
        "support_2h_m": 2.0 * h,
        "c0_m_s": c0,
        "dt_s": dt,
        "cell_threshold_m": threshold,
        "cell_dyadic_m": cell,
        "cell_dyadic_k": k_dy,
        "cell_dyadic_exp": e_dy,
        "cell_overhead_over_threshold_pct": 100.0 * (cell / threshold - 1.0),
        "cell_overhead_over_2h_pct": 100.0 * (cell / (2.0 * h) - 1.0),
    }
    return x, y, z, vx, vy, vz, rho, interior, params, meta


def run_all():
    lib = load_lib()
    summary = {
        "note": "M1-115 Tier-1 Step 2 host-only rounding and cell-occupancy study (LLM-built, R26/A84, not expert-reviewed). Zero GPU usage.",
        "dyadic_mantissa_bits": DYADIC_MANTISSA_BITS,
        "cases": {},
    }

    summary["cases"]["mixed_2mm"] = run_saved_state(lib, MIXED_2MM_PATH, "mixed_2mm (base_2mm at 3.0 s)")
    summary["cases"]["rest_4mm"] = run_saved_state(lib, REST_4MM_PATH, "rest_4mm (still_4mm at 3.34 ms)")

    for key, shift_m, hydro, shift_orig, up_pa in [
        ("tank_h40_hydro_origin", 0.0, True, False, 0.0),
        ("tank_h40_hydro_plus1m_fixed_origin", 1.0, True, False, 0.0),
        ("tank_h40_hydro_plus1m_shifted_origin", 1.0, True, True, 0.0),
        ("tank_h40_uniform_p981_origin", 0.0, False, False, 981.0),
        ("tank_h40_uniform_p981_plus1m_fixed_origin", 1.0, False, False, 981.0),
    ]:
        x, y, z, vx, vy, vz, rho, interior, params, meta = build_tank_h40(
            shift_m=shift_m, hydrostatic=hydro, shift_origin=shift_orig, uniform_pressure_pa=up_pa
        )
        meta["uniform_pressure_pa"] = up_pa
        res = run_case(lib, x, y, z, vx, vy, vz, rho, params, interior_mask=interior, col_height_m=0.10)
        res["meta"] = meta
        summary["cases"][key] = res

    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=pathlib.Path, default=HERE / "host_summary.json")
    args = ap.parse_args(argv)
    summary = run_all()
    args.out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Wrote {args.out}")
    for name, c in summary["cases"].items():
        nb = c["neighbours_step_start"]
        occ = c["cell_occupancy"]
        acc = c["acceleration"]
        sh = c["shift_post_drift"]
        print(
            f"  {name}: n={c['meta']['active_particles']} "
            f"missed={nb['missed_pairs']} extra={nb['extra_pairs']} "
            f"max_dr/dp={nb['max_dr_over_dp']:.3e} "
            f"a_rel_p99={acc['rel_p99']:.3e} "
            f"shift_flips={sh['surface_class_flips']} "
            f"occ_mean={occ['mean']:.2f} occ_max={occ['max']} "
            f"le32={100*occ['frac_le_32']:.1f}% warp_eff={occ['warp_efficiency_pct']:.1f}% "
            f"({c['elapsed_s']}s)"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
