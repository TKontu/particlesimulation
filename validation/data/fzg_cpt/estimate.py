#!/usr/bin/env python3
"""ESTIMATE (not a measurement) of particles, WallMap memory, CFL dt, and RTX A2000 wall time
for the TUM FZG C-PT gearbox (Liu et al. 2018, M1-036 / M1-111). LLM-built, stdlib only.

Compares BOTH:
  - Legacy pre-sprint M1-035..M1-109 throughput (2.75..3.59 M fluid-particle-steps/s, cfl=0.25)
  - A115 cuda-floor-030 throughput (0.22601 GPU-h/s on mixed_2mm, 37.82 M fluid-particle-steps/s, cfl=0.41)

Run: python3 -I validation/data/fzg_cpt/estimate.py
"""
from __future__ import annotations

import json
import math
import pathlib

# --- Geometry (Hildebrand et al. 2022 Sec. 2.1; Liu et al. 2018 Tables 1 & 3) ---
LX, LY, LZ = 0.260, 0.171, 0.056     # housing interior width, height, depth [m]
Y_AXIS = 0.5 * LY                    # assumed vertically centered shaft axis [m]
Z_OIL_REL = 0.0322                   # oil level below middle axis [m] (Table 3: e1 = 9 mm)
H_OIL = Y_AXIS - Z_OIL_REL           # assumed oil depth above floor: 53.3 mm
R_A1, R_A2 = 0.0825 / 2.0, 0.1184 / 2.0  # tip radii [m]
R_W1, R_W2 = 0.0732 / 2.0, 0.1098 / 2.0  # operating pitch radii [m]
FACE_W = 0.014                       # gear face width [m]

# --- Fluid: FVA3 at 40 C (Liu et al. 2018 Table 2) ---
RHO = 864.0                          # kg/m3 (rho at 15 C per Table 2 / Hildebrand 2022)
NU_FVA3 = 95.0e-6                    # m2/s (95 mm2/s at 40 C)

# --- Solver constants (crates/particlesimulation/src/{wcsph.rs,scene.rs,wall_map.rs}) ---
H_RATIO = 1.5
CFL_LEGACY = 0.25
CFL_CUDA_FLOOR = 0.41
VISCOUS_CFL = 0.125
G = 9.81
NODES_PER_SPACING = 2.0
WALL_MAP_FIELDS = 14                 # wall_map.rs: FIELDS = 14
BYTES_PER_NODE_F32 = WALL_MAP_FIELDS * 4   # 56 B/node
BYTES_PER_NODE_F16 = WALL_MAP_FIELDS * 2   # 28 B/node (wall_map_half)
MAX_MAP_NODES_1G = (1 << 30) // BYTES_PER_NODE_F32   # 19,173,961 (pre-M1-110)
MAX_MAP_NODES_4G = (4 << 30) // BYTES_PER_NODE_F32   # 76,695,844 (current main, M1-110)
SIZE_PENALTY_1MM = 1.20              # Decision 0033 Sec. 3 conservative 1.0 mm scaling factor

# --- Measured RTX A2000 throughput from tracked run records in git ---
REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]


def load_measured_rates() -> tuple[float, float, float, float]:
    """Read measured fluid-particle-steps/s on RTX A2000 from M1-109, M1-035 Step 1, and A115 close-out."""
    m109_path = REPO_ROOT / "validation/runs/M1-109/summary.json"
    m035_path = REPO_ROOT / "validation/runs/M1-035/step1_summary.json"
    a115_path = REPO_ROOT / "validation/runs/M1-115/cuda_floor_closeout/result.json"

    m035 = json.loads(m035_path.read_text(encoding="utf-8"))
    b2 = m035["runs"]["base_2mm"]
    n_p = int(b2["initial_particles"])
    rate_m035 = n_p * int(b2["steps_done"]) / float(b2["wall_time_s"])

    m109 = json.loads(m109_path.read_text(encoding="utf-8"))
    s2 = m109["stage2"]["splash_2mm_1s_cand1"]
    rate_m109 = n_p * int(s2["steps_done"]) / float(m109["stage2_gpu_time_s"])

    a115 = json.loads(a115_path.read_text(encoding="utf-8"))
    stage1_b = a115["stage1_primary"]["B"]
    rate_cf030 = float(stage1_b["mean_m_psps"]) * 1e6
    gpu_h_per_s_cf030 = float(stage1_b["mean_gpu_h_per_s"])
    return rate_m109, rate_m035, rate_cf030, gpu_h_per_s_cf030


def circle_segment_area(radius: float, depth: float) -> float:
    """Area of circular segment of depth `depth` in a circle of `radius`."""
    if depth <= 0.0:
        return 0.0
    if depth >= 2.0 * radius:
        return math.pi * radius * radius
    d = radius - depth
    return radius * radius * math.acos(d / radius) - d * math.sqrt(max(0.0, radius * radius - d * d))


def wall_map_box_nodes(extents: tuple[float, float, float], dp: float) -> tuple[tuple[int, int, int], int, float, float]:
    """Exact wall_map.rs dense node count and f32 (56 B) / f16 (28 B) GB for a body with bounding extents [m]."""
    h = H_RATIO * dp
    step = dp / NODES_PER_SPACING
    pad = math.ceil(2.0 * h / step) + 1
    dims = tuple(int(math.ceil(L / step - 1e-9)) + 2 * pad + 1 for L in extents)
    nodes = dims[0] * dims[1] * dims[2]
    gb_f32 = nodes * BYTES_PER_NODE_F32 / 1e9
    gb_f16 = nodes * BYTES_PER_NODE_F16 / 1e9
    return dims, nodes, gb_f32, gb_f16


def solver_dt(dp: float, v_tip: float, nu: float, *, cfl: float = CFL_LEGACY, viscous_cfl: float = VISCOUS_CFL) -> tuple[float, float, str]:
    """Exact scene.rs time-step derivation."""
    h = H_RATIO * dp
    u_scale = max(v_tip, math.sqrt(2.0 * G * H_OIL))
    c0 = 10.0 * u_scale
    dt_ac = cfl * h / (1.1 * c0)
    dt_vi = viscous_cfl * h * h / nu
    dt_bo = 0.25 * math.sqrt(h / G)
    dt = min(dt_ac, dt_vi, dt_bo)
    limiter = "acoustic" if dt == dt_ac else ("viscous" if dt == dt_vi else "body")
    return c0, dt, limiter


def net_oil_volume_m3() -> tuple[float, float]:
    v_gross = LX * LZ * H_OIL
    e1_pitch = max(0.0, R_W1 - Z_OIL_REL)
    e2_pitch = max(0.0, R_W2 - Z_OIL_REL)
    v_gears_immersed = FACE_W * (circle_segment_area(R_W1, e1_pitch) + circle_segment_area(R_W2, e2_pitch))
    return v_gross, v_gross - v_gears_immersed


def estimate_wall_hours(
    dp: float,
    n1_rpm: float,
    t_sim: float,
    rate_psps: float,
    *,
    cfl: float,
    size_penalty_1mm: float = 1.0,
) -> tuple[float, float, int, str]:
    """Return (c0, dt, steps, limiter, hours) -> (hours, dt, steps, limiter) LLM-built estimate."""
    _, v_net = net_oil_volume_m3()
    nf = v_net / (dp ** 3)
    omega1 = 2.0 * math.pi * n1_rpm / 60.0
    v_tip1 = omega1 * R_A1
    _, dt, lim = solver_dt(dp, v_tip1, NU_FVA3, cfl=cfl)
    steps = math.ceil(t_sim / dt)
    penalty = size_penalty_1mm if dp <= 1.05e-3 else 1.0
    hours = (nf * steps / rate_psps / 3600.0) * penalty
    return hours, dt, steps, lim


def main() -> None:
    rate_lo, rate_hi, rate_cf030, gpu_h_cf030 = load_measured_rates()
    v_gross, v_net = net_oil_volume_m3()

    print("FZG C-PT (Liu et al. 2018) offline resource estimate — LLM-built, NOT a measurement")
    print(f"Housing: {LX*1e3:.0f} x {LY*1e3:.0f} x {LZ*1e3:.0f} mm (Hildebrand 2022); "
          f"assumed axis height {Y_AXIS*1e3:.1f} mm -> oil depth {H_OIL*1e3:.1f} mm")
    print(f"Oil volume: gross {v_gross*1e3:.3f} L, net (minus immersed pitch discs) {v_net*1e3:.3f} L "
          f"(mass {v_net*RHO:.3f} kg at {RHO:.0f} kg/m3)")
    print("Measured RTX A2000 throughput bases (tracked in git):")
    print(f"  Pre-sprint legacy (M1-109..M1-035, cfl=0.25): {rate_lo/1e6:.2f}M .. {rate_hi/1e6:.2f}M fluid-particle-steps/s")
    print(f"  cuda-floor-030 (A115 mixed_2mm, cfl=0.41):    {rate_cf030/1e6:.2f}M fluid-particle-steps/s ({gpu_h_cf030:.5f} GPU-h/s)")
    print()

    # WallMap memory & cap check across spacings
    print("WallMap dense grid (exact_wall_map, step = dp/2, 14 fields/node; f32=56 B, wall_map_half=28 B):")
    print(f"  Caps: pre-M1-110 1 GiB = {MAX_MAP_NODES_1G:,} nodes (1.07 GB f32); "
          f"current 4 GiB = {MAX_MAP_NODES_4G:,} nodes (4.29 GB f32 / 2.15 GB f16)")
    print("  dp_mm  fluid_k  housing_dims        hous_M  tot_f32_GB  tot_f16_GB  cap_1G  cap_4G  px_face")
    spacings = (2.0e-3, 1.5e-3, 1.0e-3)
    for dp in spacings:
        nf = v_net / (dp ** 3)
        h_dims, h_nodes, h_f32, h_f16 = wall_map_box_nodes((LX, LY, LZ), dp)
        _, _, p_f32, p_f16 = wall_map_box_nodes((2 * R_A1, 2 * R_A1, FACE_W), dp)
        _, _, w_f32, w_f16 = wall_map_box_nodes((2 * R_A2, 2 * R_A2, FACE_W), dp)
        cap1 = "OK" if h_nodes <= MAX_MAP_NODES_1G else "EXCEEDS"
        cap4 = "OK" if h_nodes <= MAX_MAP_NODES_4G else "EXCEEDS"
        dims_str = f"{h_dims[0]}x{h_dims[1]}x{h_dims[2]}"
        print(
            f"  {dp*1e3:5.1f}  {nf/1e3:7.1f}  {dims_str:<18}  {h_nodes/1e6:6.2f}  "
            f"{h_f32+p_f32+w_f32:10.2f}  {h_f16+p_f16+w_f16:10.2f}  {cap1:<6}  {cap4:<6}  {FACE_W/dp:7.1f}"
        )
    print()

    # Operating-point wall-time tables (T_sim = 1.0 s per point; Decision 0033 study uses 0.5 s for churning points)
    cases = [
        ("OP-03 (dist, FVA3, 2.1 m/s, 540 rpm)", 540.0, 1.0),
        ("OP-10 (loss, FVA3, 10.5 m/s, 2734 rpm)", 2734.0, 1.0),
        ("OP-11 (loss, FVA3, 15.7 m/s, 4101 rpm)", 4101.0, 1.0),
        ("OP-12 (loss, FVA3, 20.0 m/s, 5225 rpm)", 5225.0, 1.0),
    ]
    for label, n1_rpm, t_sim in cases:
        omega1 = 2.0 * math.pi * n1_rpm / 60.0
        v_tip1 = omega1 * R_A1
        revs1 = n1_rpm / 60.0 * t_sim
        revs2 = revs1 * (16.0 / 24.0)
        print(f"{label} | v_tip1={v_tip1:.2f} m/s | {t_sim:.1f} s ({revs1:.1f} pinion / {revs2:.1f} wheel revs):")
        print("  dp_mm  fluid_k  c0_m_s  dt25_us  dt41_us  lim       A2000_h_legacy (cfl=0.25)   A2000_h_cf030 (cfl=0.41, 1x..1.2x@1mm)")
        for dp in spacings:
            nf = v_net / (dp ** 3)
            c0, dt25, lim25 = solver_dt(dp, v_tip1, NU_FVA3, cfl=CFL_LEGACY)
            _, dt41, lim41 = solver_dt(dp, v_tip1, NU_FVA3, cfl=CFL_CUDA_FLOOR)
            h_fast, _, _, _ = estimate_wall_hours(dp, n1_rpm, t_sim, rate_hi, cfl=CFL_LEGACY)
            h_slow, _, _, _ = estimate_wall_hours(dp, n1_rpm, t_sim, rate_lo, cfl=CFL_LEGACY)
            h_cf_nom, _, _, _ = estimate_wall_hours(dp, n1_rpm, t_sim, rate_cf030, cfl=CFL_CUDA_FLOOR, size_penalty_1mm=1.0)
            h_cf_pen, _, _, _ = estimate_wall_hours(dp, n1_rpm, t_sim, rate_cf030, cfl=CFL_CUDA_FLOOR, size_penalty_1mm=SIZE_PENALTY_1MM)
            lim_str = lim41 if lim41 == lim25 else f"{lim25}/{lim41}"
            cf_str = f"{h_cf_nom:6.2f} h" if dp > 1.05e-3 else f"{h_cf_nom:6.2f} .. {h_cf_pen:5.2f} h"
            print(
                f"  {dp*1e3:5.1f}  {nf/1e3:7.1f}  {c0:6.1f}  {dt25*1e6:7.2f}  {dt41*1e6:7.2f}  {lim_str:<8}  "
                f"{h_fast:6.2f} .. {h_slow:6.2f} h           {cf_str}"
            )
        print()

    # Decision 0033 Sec. 3 full weekend study budget (LLM-built estimate):
    # 3 churning points (OP-10, OP-11, OP-12) x 3 spacings x 3 repeats x 0.5 s + OP-03 x 3 spacings x 1.0 s
    churn_rpms = (2734.0, 4101.0, 5225.0)
    leg_1x_lo = leg_1x_hi = 0.0
    cf_1x_nom = cf_1x_pen = 0.0
    cf_3x_nom = cf_3x_pen = 0.0
    for dp in spacings:
        h_f, _, _, _ = estimate_wall_hours(dp, 540.0, 1.0, rate_hi, cfl=CFL_LEGACY)
        h_s, _, _, _ = estimate_wall_hours(dp, 540.0, 1.0, rate_lo, cfl=CFL_LEGACY)
        h_cn, _, _, _ = estimate_wall_hours(dp, 540.0, 1.0, rate_cf030, cfl=CFL_CUDA_FLOOR, size_penalty_1mm=1.0)
        h_cp, _, _, _ = estimate_wall_hours(dp, 540.0, 1.0, rate_cf030, cfl=CFL_CUDA_FLOOR, size_penalty_1mm=SIZE_PENALTY_1MM)
        leg_1x_lo += h_f
        leg_1x_hi += h_s
        cf_1x_nom += h_cn
        cf_1x_pen += h_cp
        cf_3x_nom += h_cn
        cf_3x_pen += h_cp
        for rpm in churn_rpms:
            hf, _, _, _ = estimate_wall_hours(dp, rpm, 0.5, rate_hi, cfl=CFL_LEGACY)
            hs, _, _, _ = estimate_wall_hours(dp, rpm, 0.5, rate_lo, cfl=CFL_LEGACY)
            hcn, _, _, _ = estimate_wall_hours(dp, rpm, 0.5, rate_cf030, cfl=CFL_CUDA_FLOOR, size_penalty_1mm=1.0)
            hcp, _, _, _ = estimate_wall_hours(dp, rpm, 0.5, rate_cf030, cfl=CFL_CUDA_FLOOR, size_penalty_1mm=SIZE_PENALTY_1MM)
            leg_1x_lo += hf
            leg_1x_hi += hs
            cf_1x_nom += hcn
            cf_1x_pen += hcp
            cf_3x_nom += 3.0 * hcn
            cf_3x_pen += 3.0 * hcp

    print("Decision 0033 Sec. 3 weekend study total (LLM-built estimate, 1x RTX A2000):")
    print("  Scope: OP-03 (1.0 s x 3 spacings) + OP-10/OP-11/OP-12 (0.5 s x 3 spacings x 3 repeats)")
    print(f"  Legacy pre-sprint (1 repeat):     {leg_1x_lo:6.2f} .. {leg_1x_hi:6.2f} GPU-h")
    print(f"  cuda-floor-030 (1 repeat):        {cf_1x_nom:6.2f} .. {cf_1x_pen:6.2f} GPU-h  (nominal .. 1.20x @ 1.0 mm)")
    print(f"  cuda-floor-030 (3 repeats full):  {cf_3x_nom:6.2f} .. {cf_3x_pen:6.2f} GPU-h  (budget: 60.0 GPU-h)")


if __name__ == "__main__":
    main()
