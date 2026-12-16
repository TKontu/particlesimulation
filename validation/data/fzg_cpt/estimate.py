#!/usr/bin/env python3
"""ESTIMATE (not a measurement) of particles, WallMap memory, CFL dt, and RTX A2000 wall time
for the TUM FZG C-PT gearbox (Liu et al. 2018, M1-036 / M1-111). LLM-built, stdlib only.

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
CFL = 0.25
VISCOUS_CFL = 0.125
G = 9.81
NODES_PER_SPACING = 2.0
WALL_MAP_FIELDS = 14                 # wall_map.rs:24
MAX_MAP_NODES_1G = (1 << 30) // (WALL_MAP_FIELDS * 4)   # 19,173,961 (current main)
MAX_MAP_NODES_4G = (4 << 30) // (WALL_MAP_FIELDS * 4)   # 76,695,844 (M1-110 target)

# --- Measured RTX A2000 throughput from tracked run records in git ---
REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]


def load_measured_rates() -> tuple[float, float]:
    """Read measured fluid-particle-steps/s on RTX A2000 from M1-109 and M1-035 Step 1."""
    m109_path = REPO_ROOT / "validation/runs/M1-109/summary.json"
    m035_path = REPO_ROOT / "validation/runs/M1-035/step1_summary.json"

    m035 = json.loads(m035_path.read_text(encoding="utf-8"))
    b2 = m035["runs"]["base_2mm"]
    n_p = int(b2["initial_particles"])
    rate_m035 = n_p * int(b2["steps_done"]) / float(b2["wall_time_s"])

    m109 = json.loads(m109_path.read_text(encoding="utf-8"))
    s2 = m109["stage2"]["splash_2mm_1s_cand1"]
    rate_m109 = n_p * int(s2["steps_done"]) / float(m109["stage2_gpu_time_s"])
    return rate_m109, rate_m035


def circle_segment_area(radius: float, depth: float) -> float:
    """Area of circular segment of depth `depth` in a circle of `radius`."""
    if depth <= 0.0:
        return 0.0
    if depth >= 2.0 * radius:
        return math.pi * radius * radius
    d = radius - depth
    return radius * radius * math.acos(d / radius) - d * math.sqrt(max(0.0, radius * radius - d * d))


def wall_map_box_nodes(extents: tuple[float, float, float], dp: float) -> tuple[tuple[int, int, int], int, float]:
    """Exact wall_map.rs:333-353 dense node count for a body with bounding extents [m]."""
    h = H_RATIO * dp
    step = dp / NODES_PER_SPACING
    pad = math.ceil(2.0 * h / step) + 1
    dims = tuple(int(math.ceil(L / step - 1e-9)) + 2 * pad + 1 for L in extents)
    nodes = dims[0] * dims[1] * dims[2]
    gb = nodes * WALL_MAP_FIELDS * 4 / 1e9
    return dims, nodes, gb


def solver_dt(dp: float, v_tip: float, nu: float) -> tuple[float, float, str]:
    """Exact scene.rs:336-358 time-step derivation."""
    h = H_RATIO * dp
    u_scale = max(v_tip, math.sqrt(2.0 * G * H_OIL))
    c0 = 10.0 * u_scale
    dt_ac = CFL * h / (1.1 * c0)
    dt_vi = VISCOUS_CFL * h * h / nu
    dt_bo = 0.25 * math.sqrt(h / G)
    dt = min(dt_ac, dt_vi, dt_bo)
    limiter = "acoustic" if dt == dt_ac else ("viscous" if dt == dt_vi else "body")
    return c0, dt, limiter


def main() -> None:
    rate_lo, rate_hi = load_measured_rates()

    # Sump volume estimate (gross box minus immersed gear pitch-cylinder segments)
    v_gross = LX * LZ * H_OIL
    e1_pitch = max(0.0, R_W1 - Z_OIL_REL)
    e2_pitch = max(0.0, R_W2 - Z_OIL_REL)
    v_gears_immersed = FACE_W * (circle_segment_area(R_W1, e1_pitch) + circle_segment_area(R_W2, e2_pitch))
    v_net = v_gross - v_gears_immersed

    print("FZG C-PT (Liu et al. 2018) offline resource estimate — LLM-built, not a measurement")
    print(f"Housing: {LX*1e3:.0f} x {LY*1e3:.0f} x {LZ*1e3:.0f} mm (Hildebrand 2022); "
          f"assumed axis height {Y_AXIS*1e3:.1f} mm -> oil depth {H_OIL*1e3:.1f} mm")
    print(f"Oil volume: gross {v_gross*1e3:.3f} L, net (minus immersed pitch discs) {v_net*1e3:.3f} L "
          f"(mass {v_net*RHO:.3f} kg at {RHO:.0f} kg/m3)")
    print(f"Measured RTX A2000 throughput (exact_wall_map, 2 mm): "
          f"{rate_lo/1e6:.2f}M (M1-109 1.0s) to {rate_hi/1e6:.2f}M (M1-035 Step 1 0.3s) fluid-particle-steps/s")
    print()

    # WallMap memory & cap check across spacings
    print("WallMap dense grid (exact_wall_map, step = dp/2, 14 f32 fields/node):")
    print(f"  Caps: current 1 GiB = {MAX_MAP_NODES_1G:,} nodes (1.07 GB); "
          f"M1-110 4 GiB = {MAX_MAP_NODES_4G:,} nodes (4.29 GB)")
    print("  dp_mm  fluid_k  housing_dims        hous_M  hous_GB  pin+whl_GB  total_map_GB  cap_1G  cap_4G  px_face")
    spacings = (2.0e-3, 1.5e-3, 1.0e-3)
    for dp in spacings:
        nf = v_net / (dp ** 3)
        h_dims, h_nodes, h_gb = wall_map_box_nodes((LX, LY, LZ), dp)
        _, _, p_gb = wall_map_box_nodes((2 * R_A1, 2 * R_A1, FACE_W), dp)
        _, _, w_gb = wall_map_box_nodes((2 * R_A2, 2 * R_A2, FACE_W), dp)
        cap1 = "OK" if h_nodes <= MAX_MAP_NODES_1G else "EXCEEDS"
        cap4 = "OK" if h_nodes <= MAX_MAP_NODES_4G else "EXCEEDS"
        dims_str = f"{h_dims[0]}x{h_dims[1]}x{h_dims[2]}"
        print(f"  {dp*1e3:5.1f}  {nf/1e3:7.1f}  {dims_str:<18}  {h_nodes/1e6:6.2f}  {h_gb:7.2f}  "
              f"{p_gb+w_gb:10.2f}  {h_gb+p_gb+w_gb:12.2f}  {cap1:<6}  {cap4:<6}  {FACE_W/dp:7.1f}")
    print()

    # Operating-point wall-time tables (T_sim = 1.0 s per point)
    cases = [
        ("OP-03 (dist, FVA3, 2.1 m/s, 540 rpm)", 540.0, 1.0),
        ("OP-10 (loss, FVA3, 10.5 m/s, 2734 rpm)", 2734.0, 1.0),
        ("OP-11 (loss, FVA3, 15.7 m/s, 4101 rpm)", 4101.0, 1.0),
    ]
    for label, n1_rpm, t_sim in cases:
        omega1 = 2.0 * math.pi * n1_rpm / 60.0
        v_tip1 = omega1 * R_A1
        revs1 = n1_rpm / 60.0 * t_sim
        revs2 = revs1 * (16.0 / 24.0)
        print(f"{label} | v_tip1={v_tip1:.2f} m/s | {t_sim:.1f} s ({revs1:.1f} pinion / {revs2:.1f} wheel revs):")
        print("  dp_mm  fluid_k  c0_m_s  dt_us   limiter   steps_k   A2000_h (M1-035..M1-109)")
        for dp in spacings:
            nf = v_net / (dp ** 3)
            c0, dt, lim = solver_dt(dp, v_tip1, NU_FVA3)
            steps = math.ceil(t_sim / dt)
            h_fast = nf * steps / rate_hi / 3600.0
            h_slow = nf * steps / rate_lo / 3600.0
            print(f"  {dp*1e3:5.1f}  {nf/1e3:7.1f}  {c0:6.1f}  {dt*1e6:6.2f}  {lim:<8}  "
                  f"{steps/1e3:7.1f}   {h_fast:6.2f} .. {h_slow:6.2f} h")
        print()


if __name__ == "__main__":
    main()
