#!/usr/bin/env python3
"""ESTIMATE (not a measurement) of SRB geometry/kinematics, feature resolution,
WallMap memory (dense vs narrow-band sparse), fluid particle count, CFL dt,
and RTX A2000 / RTX 3090 wall time for the post-M1-036 target casing + SRB
system (docs/reference/CASING.png, M1-113). LLM-built, not expert-reviewed.
Stdlib only.

Run: python3 -I validation/data/target_casing_srb/estimate.py
"""
from __future__ import annotations

import csv
import json
import math
import pathlib

# --- Solver constants (crates/particlesimulation/src/{wcsph.rs,scene.rs,wall_map.rs}) ---
H_RATIO = 1.5
CFL = 0.25
VISCOUS_CFL = 0.125
G = 9.81
NODES_PER_SPACING = 2.0
WALL_MAP_FIELDS = 14                                    # wall_map.rs:24
BYTES_PER_NODE = WALL_MAP_FIELDS * 4                    # 56 B/node in f32
MAX_MAP_NODES_1G = (1 << 30) // BYTES_PER_NODE          # 19,173,961 (wall_map.rs:26)
MAX_MAP_NODES_4G = (4 << 30) // BYTES_PER_NODE          # 76,695,844 (M1-110 target)

# Conservative VRAM budgets (leave ~1.5 GB headroom for CUDA context & neighbour pool)
A2000_VRAM_GB = 12.0
A2000_USABLE_GB = 10.5
RTX3090_VRAM_GB = 24.0
RTX3090_USABLE_GB = 22.0

# Per-fluid-particle device memory estimate (positions/vel/rho/forces + neighbour list + pool)
# Calibrated against M1-035 step1_summary.json: 344,068 fluid + 0.956 GB maps -> 1.218 GiB peak.
FLUID_BYTES_PER_PARTICLE = 512.0
CUDA_CONTEXT_OVERHEAD_GB = 0.35

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
PARAMS_CSV = HERE / "baseline_params.csv"


def load_baseline_params(path: pathlib.Path = PARAMS_CSV) -> dict[str, float]:
    """Load numeric baseline parameters from baseline_params.csv keyed by symbol."""
    params: dict[str, float] = {}
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            params[row["symbol"]] = float(row["value"])
    return params


def load_measured_rates() -> tuple[float, float]:
    """Read measured RTX A2000 fluid-particle-steps/s from M1-109 and M1-035 Step 1."""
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


def srb_geometry(p: dict[str, float]) -> dict[str, float]:
    """Derive double-row spherical roller bearing (SRB) internal geometry [mm, mm^2].

    Uses standard ISO 15 / textbook symmetrical double-row barrel-roller equations.
    """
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
    r_p = 0.5 * d_p
    r_i = 0.5 * (d_p - d_w * math.cos(alpha))
    r_o = 0.5 * (d_p + d_w * math.cos(alpha))
    r_s = r_o / math.cos(alpha)
    r_roller = f_osc * r_s
    z_c = (r_s - 0.5 * d_w) * math.sin(alpha)

    # Axial extents of roller row along bearing axis
    half_axial_span = 0.5 * l_w * math.cos(alpha)
    central_axial_gap = 2.0 * (z_c - half_axial_span)
    outboard_axial_margin = 0.5 * B_b - (z_c + half_axial_span)

    # Ring radial thicknesses at mid-plane
    t_inner_min = r_i - 0.5 * d_b
    t_outer_min = 0.5 * D_b - r_s

    # Circumferential pitch & clearances at pitch circle
    pitch_arc = math.pi * d_p / z_r
    pitch_chord = d_p * math.sin(math.pi / z_r)
    gap_rr_chord = pitch_chord - d_w
    gap_cage_side = 0.5 * (gap_rr_chord - t_cage)

    # Free-flow annular cross-section (one row plane)
    area_annulus = math.pi * (r_o * r_o - r_i * r_i)
    area_rollers = z_r * 0.25 * math.pi * d_w * d_w
    area_free_no_cage = max(0.0, area_annulus - area_rollers)
    area_free_with_cage = max(0.0, area_free_no_cage * (1.0 - t_cage / max(gap_rr_chord, 1e-9)) * 0.85)

    # Crown drop at roller end (barrel taper)
    s_end = 0.5 * l_w
    crown_drop = r_roller - math.sqrt(max(0.0, r_roller * r_roller - s_end * s_end))
    d_w_end = d_w - 2.0 * crown_drop

    return {
        "D_p_mm": d_p,
        "r_i_mm": r_i,
        "r_o_mm": r_o,
        "R_s_mm": r_s,
        "R_roller_mm": r_roller,
        "z_c_mm": z_c,
        "central_axial_gap_mm": central_axial_gap,
        "outboard_axial_margin_mm": outboard_axial_margin,
        "t_inner_min_mm": t_inner_min,
        "t_outer_min_mm": t_outer_min,
        "pitch_arc_mm": pitch_arc,
        "pitch_chord_mm": pitch_chord,
        "gap_rr_chord_mm": gap_rr_chord,
        "gap_cage_side_mm": gap_cage_side,
        "crown_drop_mm": crown_drop,
        "D_w_end_mm": d_w_end,
        "area_annulus_mm2": area_annulus,
        "area_free_no_cage_mm2": area_free_no_cage,
        "area_free_with_cage_mm2": area_free_with_cage,
        "total_rollers_both_bearings": 4.0 * z_r,
    }


def srb_kinematics(p: dict[str, float], omega_i: float) -> dict[str, float]:
    """Pure-rolling SRB kinematics (outer ring stationary, inner ring at omega_i [rad/s]).

    Returns cage orbital speed omega_c, roller spin relative to cage omega_r_rel,
    lab-frame axial spin component omega_r_lab, and contact-point slip checks.
    """
    g = srb_geometry(p)
    alpha = math.radians(p["alpha_b"])
    d_p_m = g["D_p_mm"] * 1e-3
    d_w_m = p["D_w"] * 1e-3
    r_i_m = g["r_i_mm"] * 1e-3
    r_o_m = g["r_o_mm"] * 1e-3

    gamma = (d_w_m * math.cos(alpha)) / d_p_m
    omega_c = 0.5 * omega_i * (1.0 - gamma)
    omega_r_rel = -0.5 * omega_i * (d_p_m / d_w_m) * (1.0 - gamma * gamma)
    omega_r_lab = omega_r_rel + omega_c * math.cos(alpha)

    # Pure-rolling tangential velocity checks at outer & inner raceway mid-plane contacts
    v_outer_contact = omega_c * r_o_m + omega_r_rel * (0.5 * d_w_m)
    v_inner_contact = omega_c * r_i_m - omega_r_rel * (0.5 * d_w_m)
    v_inner_ring = omega_i * r_i_m

    v_cage_pitch = abs(omega_c) * (0.5 * d_p_m)
    v_roller_surface_max = abs(omega_i) * r_i_m

    return {
        "gamma": gamma,
        "omega_i_rad_s": omega_i,
        "omega_c_rad_s": omega_c,
        "omega_r_rel_rad_s": omega_r_rel,
        "omega_r_lab_rad_s": omega_r_lab,
        "cage_to_shaft_ratio": omega_c / omega_i if omega_i != 0.0 else 0.0,
        "v_outer_contact_m_s": v_outer_contact,
        "v_inner_contact_m_s": v_inner_contact,
        "v_inner_ring_m_s": v_inner_ring,
        "v_cage_pitch_m_s": v_cage_pitch,
        "v_roller_surface_max_m_s": v_roller_surface_max,
    }


def circle_segment_area(radius: float, depth: float) -> float:
    """Area of circular segment of depth `depth` in a circle of `radius`."""
    if depth <= 0.0:
        return 0.0
    if depth >= 2.0 * radius:
        return math.pi * radius * radius
    d = radius - depth
    return radius * radius * math.acos(d / radius) - d * math.sqrt(max(0.0, radius * radius - d * d))


def casing_fluid_and_drain(p: dict[str, float]) -> dict[str, float]:
    """Estimate initial sump fluid volume, steady hold-up, and Torricelli OUT drain capacity."""
    lx = p["W_x_int"] * 1e-3
    ly = p["H_y_int"] * 1e-3
    lz = p["L_z_int"] * 1e-3
    h_oil = p["h_oil_init"] * 1e-3
    y_axis = 0.5 * ly
    r_gear = 0.5 * p["d_gear_tip"] * 1e-3
    b_gear = p["b_gear"] * 1e-3

    # Main sump spans the central cavity (~150 mm) plus two bearing-drain sumps (~200 mm effective)
    lz_sump_eff = 0.78 * lz
    v_sump_gross = lx * lz_sump_eff * h_oil
    gear_immersion = max(0.0, r_gear - (y_axis - h_oil))
    v_gear_immersed = b_gear * circle_segment_area(r_gear, gear_immersion)
    v_sump_net = max(0.0, v_sump_gross - v_gear_immersed)

    # Active oil inside both bearings + feed galleries (approx 25% of bearing annular free volume)
    g = srb_geometry(p)
    v_bearings_active = 2.0 * 0.25 * (g["area_free_with_cage_mm2"] * 1e-6) * (p["B_b"] * 1e-3)
    v_total = v_sump_net + v_bearings_active

    # Torricelli gravity drain check at OUT pipe (Cd = 0.62 sharp-edged / short pipe)
    q_in_total = (p["Q_in_L"] + p["Q_in_R"]) / 60_000.0  # L/min -> m^3/s
    d_out = p["d_out"] * 1e-3
    a_out = 0.25 * math.pi * d_out * d_out
    cd = 0.62
    h_head_init = max(0.0, h_oil - (p["y_out_inv"] * 1e-3 + 0.5 * d_out))
    q_out_init = cd * a_out * math.sqrt(2.0 * G * h_head_init)
    h_head_eq = (q_in_total / (cd * a_out)) ** 2 / (2.0 * G)

    return {
        "v_sump_gross_L": v_sump_gross * 1e3,
        "v_gear_immersed_L": v_gear_immersed * 1e3,
        "v_sump_net_L": v_sump_net * 1e3,
        "v_bearings_active_L": v_bearings_active * 1e3,
        "v_total_L": v_total * 1e3,
        "mass_total_kg": v_total * p["rho_oil"],
        "gear_immersion_mm": gear_immersion * 1e3,
        "q_in_total_L_min": p["Q_in_L"] + p["Q_in_R"],
        "q_out_init_L_min": q_out_init * 60_000.0,
        "h_head_eq_mm": h_head_eq * 1e3,
    }


def wall_map_dense_nodes(extents_m: tuple[float, float, float], dp: float) -> tuple[tuple[int, int, int], int, float]:
    """Exact wall_map.rs:333-353 dense node count and size [GB] for bounding extents [m]."""
    h = H_RATIO * dp
    step = dp / NODES_PER_SPACING
    pad = math.ceil(2.0 * h / step) + 1
    dims = tuple(int(math.ceil(L / step - 1e-9)) + 2 * pad + 1 for L in extents_m)
    nodes = dims[0] * dims[1] * dims[2]
    gb = nodes * BYTES_PER_NODE / 1e9
    return dims, nodes, gb


def wall_map_sparse_gb(surface_area_m2: float, dp: float, brick_overhead: float = 1.25) -> float:
    """Narrow-band sparse WallMap estimate [GB]: +-2h band around surface, step = dp/2."""
    h = H_RATIO * dp
    step = dp / NODES_PER_SPACING
    band_thickness = 4.0 * h + 2.0 * step
    band_vol = surface_area_m2 * band_thickness
    nodes = band_vol / (step ** 3) * brick_overhead
    return nodes * BYTES_PER_NODE / 1e9


def solver_dt(dp: float, v_max: float, h_oil: float, nu: float) -> tuple[float, float, str]:
    """Exact scene.rs:336-358 time-step derivation."""
    h = H_RATIO * dp
    u_scale = max(v_max, math.sqrt(2.0 * G * h_oil))
    c0 = 10.0 * u_scale
    dt_ac = CFL * h / (1.1 * c0)
    dt_vi = VISCOUS_CFL * h * h / nu
    dt_bo = 0.25 * math.sqrt(h / G)
    dt = min(dt_ac, dt_vi, dt_bo)
    limiter = "acoustic" if dt == dt_ac else ("viscous" if dt == dt_vi else "body")
    return c0, dt, limiter


def gpu_fit_label(total_vram_gb: float) -> str:
    if total_vram_gb <= A2000_USABLE_GB:
        return "A2000 12GB OK"
    if total_vram_gb <= RTX3090_USABLE_GB:
        return "3090 24GB ONLY"
    return "EXCEEDS 24GB"


def main() -> None:
    p = load_baseline_params()
    g = srb_geometry(p)
    omega_i = 2.0 * math.pi * p["n_shaft"] / 60.0
    k = srb_kinematics(p, omega_i)
    fl = casing_fluid_and_drain(p)
    rate_lo, rate_hi = load_measured_rates()
    scale_3090 = p["rtx3090_scale"]

    v_tip_gear = omega_i * (0.5 * p["d_gear_tip"] * 1e-3)
    v_max = max(v_tip_gear, k["v_roller_surface_max_m_s"])

    print("Target Casing + Real SRB (docs/reference/CASING.png, M1-113) — LLM-built ESTIMATE, not a measurement")
    print("=" * 98)
    print(f"Reference SRB (ISO 15 22220 default): d={p['d_b']:.0f}, D={p['D_b']:.0f}, B={p['B_b']:.0f} mm, "
          f"alpha={p['alpha_b']:.1f} deg, Z_r={int(p['Z_r'])}/row ({int(g['total_rollers_both_bearings'])} total)")
    print(f"  D_p={g['D_p_mm']:.2f} mm, r_i={g['r_i_mm']:.2f} mm, r_o={g['r_o_mm']:.2f} mm, "
          f"R_s={g['R_s_mm']:.2f} mm, z_c=+-{g['z_c_mm']:.2f} mm")
    print(f"  Inter-roller chord gap={g['gap_rr_chord_mm']:.2f} mm, cage-side gap={g['gap_cage_side_mm']:.2f} mm, "
          f"central axial gap={g['central_axial_gap_mm']:.2f} mm")
    print(f"Kinematics at n={p['n_shaft']:.0f} rpm (omega_i={omega_i:.2f} rad/s):")
    print(f"  omega_c={k['omega_c_rad_s']:.2f} rad/s ({k['cage_to_shaft_ratio']:.4f}*omega_i), "
          f"omega_r_rel={k['omega_r_rel_rad_s']:.2f} rad/s, v_tip_gear={v_tip_gear:.2f} m/s")
    print(f"  Pure-rolling residual: |v_outer|={abs(k['v_outer_contact_m_s']):.2e} m/s, "
          f"|v_inner - w_i*r_i|={abs(k['v_inner_contact_m_s'] - k['v_inner_ring_m_s']):.2e} m/s")
    print(f"Casing & sump: {p['W_x_int']:.0f} x {p['H_y_int']:.0f} x {p['L_z_int']:.0f} mm interior, "
          f"oil={fl['v_total_L']:.2f} L ({fl['mass_total_kg']:.2f} kg), gear immersion={fl['gear_immersion_mm']:.1f} mm")
    print(f"  Supply IN_L+IN_R={fl['q_in_total_L_min']:.1f} L/min; DN25 OUT Torricelli capacity at h_init="
          f"{fl['q_out_init_L_min']:.1f} L/min (eq. head={fl['h_head_eq_mm']:.2f} mm -> non-flooding)")
    print(f"Measured RTX A2000 throughput (exact_wall_map, 2 mm): {rate_lo/1e6:.2f}M (M1-109) to "
          f"{rate_hi/1e6:.2f}M (M1-035) fluid-particle-steps/s; 3090 est. x{scale_3090:.1f}")
    print()

    # 1. Feature clearance vs particle spacing
    spacings = (2.0e-3, 1.5e-3, 1.0e-3, 0.5e-3)
    features = [
        ("Main OUT drain bore (d_out)", p["d_out"]),
        ("Bearing drain channel width", p["w_bdrain"]),
        ("IN_L / IN_R feed passage bore", p["d_in"]),
        ("SRB central W33 axial gap", g["central_axial_gap_mm"]),
        ("SRB inter-roller chord gap (no cage)", g["gap_rr_chord_mm"]),
        ("SRB roller-to-cage pocket gap", g["gap_cage_side_mm"]),
        ("Outboard labyrinth/lip seal gap", p["h_seal_gap"]),
        ("SRB radial internal clearance (CN)", p["c_r_cn"]),
        ("SRB EHL contact film thickness", p["h_ehl"]),
    ]
    print("Feature clearance resolution (particles across gap = gap / dp; >=4 resolved, 2-4 marginal, <2 sub-particle):")
    print(f"  {'Feature':<38} {'gap_mm':>7}   {'2.0mm':>7} {'1.5mm':>7} {'1.0mm':>7} {'0.5mm':>7}   Verdict @ 1.0 mm")
    for name, gap_mm in features:
        ratios = [gap_mm / (dp * 1e3) for dp in spacings]
        r1 = ratios[2]
        verdict = "RESOLVED" if r1 >= 4.0 else ("MARGINAL" if r1 >= 2.0 else "SUB-PARTICLE")
        print(f"  {name:<38} {gap_mm:7.3f}   {ratios[0]:7.2f} {ratios[1]:7.2f} {ratios[2]:7.2f} {ratios[3]:7.2f}   {verdict}")
    print()

    # 2. WallMap memory (dense vs sparse) and VRAM fit
    casing_ext = (p["W_x_int"] * 1e-3, p["H_y_int"] * 1e-3, p["L_z_int"] * 1e-3)
    gear_ext = (p["d_gear_tip"] * 1e-3, p["d_gear_tip"] * 1e-3, p["b_gear"] * 1e-3)
    shaft_ext = (p["d_b"] * 1e-3, p["d_b"] * 1e-3, p["L_z_int"] * 1e-3)
    roller_ext = (p["D_w"] * 1e-3, p["D_w"] * 1e-3, p["L_w"] * 1e-3)
    n_rollers = int(g["total_rollers_both_bearings"])

    # Approximate total wetted/internal surface area for narrow-band sparse WallMap:
    # casing interior walls + baffles (~1.2 m2) + gear (~0.25 m2) + shaft (~0.08 m2) + 2 SRBs (~0.25 m2)
    casing_surface_m2 = 2.0 * (casing_ext[0] * casing_ext[1] + casing_ext[1] * casing_ext[2] + casing_ext[0] * casing_ext[2]) * 1.35
    bodies_surface_m2 = 0.58

    print("WallMap memory & GPU VRAM fit (14 f32 fields/node, step = dp/2; 1 GiB cap = 19.17M, M1-110 4 GiB = 76.70M):")
    print("  dp_mm  fluid_M  casing_dense_GB  72x_rol_GB  1x_rol_GB  dense_VRAM_GB  dense_fit       sparse_map_GB  sparse_VRAM_GB  sparse_fit")
    v_fluid_m3 = fl["v_total_L"] * 1e-3
    for dp in spacings:
        nf = v_fluid_m3 / (dp ** 3)
        fluid_gb = nf * FLUID_BYTES_PER_PARTICLE / 1e9 + CUDA_CONTEXT_OVERHEAD_GB
        _, _, c_gb = wall_map_dense_nodes(casing_ext, dp)
        _, _, g_gb = wall_map_dense_nodes(gear_ext, dp)
        _, _, s_gb = wall_map_dense_nodes(shaft_ext, dp)
        _, _, r1_gb = wall_map_dense_nodes(roller_ext, dp)
        r72_gb = n_rollers * r1_gb
        dense_total_vram = fluid_gb + c_gb + g_gb + s_gb + r1_gb  # even WITH roller instancing!
        sparse_map_gb = wall_map_sparse_gb(casing_surface_m2, dp) + wall_map_sparse_gb(bodies_surface_m2, dp)
        sparse_total_vram = fluid_gb + sparse_map_gb
        print(f"  {dp*1e3:5.1f}  {nf/1e6:7.2f}  {c_gb:15.2f}  {r72_gb:10.2f}  {r1_gb:9.3f}  "
              f"{dense_total_vram:13.2f}  {gpu_fit_label(dense_total_vram):<14}  "
              f"{sparse_map_gb:13.2f}  {sparse_total_vram:14.2f}  {gpu_fit_label(sparse_total_vram)}")
    print()

    # 3. Wall-time estimate for T_sim = 1.0 s (16.7 shaft revs) and 5.0 s (drainage transient)
    nu_m2_s = p["nu_oil"] * 1e-6
    h_oil_m = p["h_oil_init"] * 1e-3
    print(f"Wall-time estimate at n={p['n_shaft']:.0f} rpm (v_max={v_max:.2f} m/s, FVA3-class nu={p['nu_oil']:.0f} mm2/s):")
    print("  dp_mm  fluid_M  c0_m_s  dt_us   lim       steps_1s_k  A2000_1s_h (M035..M109)  3090_1s_h_est  A2000_5s_h_mid")
    for dp in spacings:
        nf = v_fluid_m3 / (dp ** 3)
        c0, dt, lim = solver_dt(dp, v_max, h_oil_m, nu_m2_s)
        steps_1s = math.ceil(1.0 / dt)
        a_fast = nf * steps_1s / rate_hi / 3600.0
        a_slow = nf * steps_1s / rate_lo / 3600.0
        r3090_fast = a_fast / scale_3090
        r3090_slow = a_slow / scale_3090
        a_5s_mid = 5.0 * 0.5 * (a_fast + a_slow)
        print(f"  {dp*1e3:5.1f}  {nf/1e6:7.2f}  {c0:6.1f}  {dt*1e6:6.2f}  {lim:<8}  {steps_1s/1e3:10.1f}  "
              f"{a_fast:7.1f} .. {a_slow:7.1f} h     {r3090_fast:5.1f}..{r3090_slow:5.1f} h   {a_5s_mid:8.1f} h")


if __name__ == "__main__":
    main()
