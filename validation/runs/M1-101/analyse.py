#!/usr/bin/env python3
"""Reproducible analysis of M1-101 by RULES.md. LLM-built (R26/A31 executor).

Usage: python3 analyse.py RAW_DIR
Writes summary.json, raw_sha256.txt, and results.png in validation/runs/M1-101/.
Reuses exact metric functions from M1-068/M1-064 (read-only from git 2d893c0)
and M1-098/M1-100 (window-excluded solid tank depth)."""
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import numpy as np
from scipy.spatial import cKDTree

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

if len(sys.argv) != 2:
    sys.exit("usage: analyse.py RAW_DIR")

raw = pathlib.Path(sys.argv[1]).resolve()
here = pathlib.Path(__file__).resolve().parent
root = here.parents[2]

n4 = lambda v: None if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))) else float(f"{v:.4g}")
load = lambda p: json.loads(pathlib.Path(p).read_text())

# --- Load M1-068 / M1-064 splash metric functions (read-only from git 2d893c0) ---
sys.path.insert(0, str(here.parent / "M1-068"))
code68 = subprocess.run(
    ["git", "show", "2d893c0:validation/runs/M1-068/analyse.py"],
    cwd=here, check=True, capture_output=True, text=True,
).stdout
A68 = {"__file__": str(here.parent / "M1-068/x.py")}
with tempfile.NamedTemporaryFile(suffix=".bin") as dw:
    keep_argv, sys.argv = sys.argv, ["x", str(raw), str(raw), str(raw), str(raw), str(raw), dw.name]
    exec(code68.split("\nKEYS = dict(")[0], A68)
    sys.argv = keep_argv
read68, judge68, centre68, bath68, g68, state68, files68 = (
    A68["read"], A68["judge"], A68["centre"], A68["bath"], A68["g"], A68["state"], A68["files"]
)

RUNAWAY_LIMIT = 0.01
GUARD_LIMITS = dict(
    uses_per_step_share=0.001,        # <= 0.1 %
    ever_put_back_share=0.01,         # <= 1 %
    impulse_share=0.01,               # <= 1 %
    growth_ratio=1.2,                 # <= 1.2x
    late_window_share=0.001,          # <= 0.1 %
    negligible_late=1e-5,             # < 0.001 % -> growth counts as none
)


def solid_tank_depth(pos, rec, dp):
    """Deepest oil inside collector_tank box EXCLUDING the open window mouth (M1-098)."""
    box = rec["case"]["bodies"][1]["shape"]["box"]
    c = np.array(box["centre_m"], float)
    hs = 0.5 * np.array(box["size_m"], float)
    lo, hi = c - hs, c + hs
    win = rec["case"]["circulation"]["window"]
    wc = np.array(win["centre_m"], float)
    wh = np.array(win["half_extents_m"], float)
    d_box = np.minimum(pos - lo, hi - pos)
    inside = np.all(d_box > 0.0, axis=1)
    if not inside.any():
        return 0, 0.0
    p_in = pos[inside]
    in_win = (
        (p_in[:, 1] >= wc[1] - wh[0]) & (p_in[:, 1] <= wc[1] + wh[0])
        & (p_in[:, 2] >= wc[2] - wh[1]) & (p_in[:, 2] <= wc[2] + wh[1])
    )
    solid = p_in[~in_win]
    if len(solid) == 0:
        return 0, 0.0
    depth = np.min(np.minimum(solid - lo, hi - solid), axis=1) / dp
    return int(len(solid)), float(depth.max())


def sample_guard_window(pts, t0, t1, n0, groups):
    def sample_at(target_t):
        best = pts[0]
        for p in pts:
            if p[0] <= target_t + 1e-9:
                best = p
            else:
                break
        return best

    ng = len(groups)
    p0, p1 = sample_at(t0), sample_at(t1)
    ds = max(p1[1] - p0[1], 1)
    du_g = [p1[2][gi] - p0[2][gi] for gi in range(ng)]
    du = sum(du_g)
    return dict(
        window=f"{t0:.2f}-{t1:.2f}",
        steps=ds,
        uses=du,
        uses_by_group={groups[gi]: du_g[gi] for gi in range(ng)},
        uses_per_step=n4(du / ds),
        share_pct=n4(100.0 * du / (ds * n0)),
        share_by_group_pct={groups[gi]: n4(100.0 * du_g[gi] / (ds * n0)) for gi in range(ng)},
    )


def guard_analysis_splash(rec, long_1s=False):
    wmg = rec["wall_map_guard"]
    n0 = int(rec["initial_particles"])
    steps_done = max(int(rec["steps_done"]), 1)
    end_s = float(rec["end_time_s"])
    dp = float(rec["case"]["spacing_m"])
    groups = rec.get("wall_groups", ["housing", "disk", "collector_tank"])
    ng = len(groups)

    uses_total = int(wmg["uses"])
    ever = int(wmg["liquid_particles_ever_put_back"])
    most_one = int(wmg.get("most_uses_of_one_particle") or 0)
    uses_per_step = uses_total / steps_done
    uses_per_step_share = uses_total / (steps_done * n0)
    ever_share = ever / n0

    totals = wmg["totals"]
    guard_imp_vecs = [np.array(t["impulse_n_s"], float) for t in totals]
    guard_imp_mags = [float(np.linalg.norm(v)) for v in guard_imp_vecs]
    guard_imp_sum_mag = float(sum(guard_imp_mags))
    guard_moved_total = float(sum(t["moved_m"] for t in totals))
    guard_energy_total = float(sum(t["energy_j"] for t in totals))

    lbg = rec.get("loads_by_group", [])
    t_l = np.array([row[0] for row in lbg], float)
    f_l = np.array([row[1] for row in lbg], float)
    wall_imp_mags = []
    for gi in range(ng):
        vec = np.trapezoid(f_l[:, gi, :], t_l, axis=0) if len(t_l) >= 2 else np.zeros(3)
        wall_imp_mags.append(float(np.linalg.norm(vec)))
    wall_imp_sum_mag = float(sum(wall_imp_mags))
    impulse_share = guard_imp_sum_mag / wall_imp_sum_mag if wall_imp_sum_mag > 0 else float("nan")

    disk_rows = np.array([[q[0], -q[2]] for q in rec["disk"]], float)
    disk_ang_imp = float(np.trapezoid(np.abs(disk_rows[:, 1]), disk_rows[:, 0])) if len(disk_rows) >= 2 else 0.0
    c_disk = np.array(rec["case"]["bodies"][0]["shape"]["cylinder"]["centre_m"], float)
    guard_disk_m0 = np.array(totals[1]["moment_origin_nm_s"], float) if ng > 1 else np.zeros(3)
    guard_disk_j = guard_imp_vecs[1] if ng > 1 else np.zeros(3)
    guard_disk_mc = guard_disk_m0 - np.cross(c_disk, guard_disk_j)
    guard_disk_torque_share = abs(float(guard_disk_mc[2])) / disk_ang_imp if disk_ang_imp > 0 else None

    gs = rec.get("guard_series", [])
    pts = [(0.0, 0, [0] * ng)] + [(float(r[0]), int(r[1]), [int(x) for x in r[2]]) for r in gs]
    if pts[-1][1] < steps_done:
        pts.append((end_s, steps_done, [int(t["uses"]) for t in totals]))

    # 50 ms windows (always useful, especially 0.00-0.05 s and 0.25-0.30 s)
    n50 = max(1, int(round(end_s / 0.05)))
    by_50ms = [sample_guard_window(pts, wi * 0.05, min((wi + 1) * 0.05, end_s), n0, groups) for wi in range(n50)]
    by_100ms = None
    if long_1s:
        n100 = max(1, int(round(end_s / 0.10)))
        by_100ms = [sample_guard_window(pts, wi * 0.10, min((wi + 1) * 0.10, end_s), n0, groups) for wi in range(n100)]

    if long_1s:
        w_late = sample_guard_window(pts, 0.80, 1.00, n0, groups)
        w_mid = sample_guard_window(pts, 0.40, 0.60, n0, groups)
        w_025_030 = sample_guard_window(pts, 0.25, 0.30, n0, groups)
        late_share = w_late["uses"] / (w_late["steps"] * n0)
        mid_share = w_mid["uses"] / (w_mid["steps"] * n0)
        r025_share = w_025_030["uses"] / (w_025_030["steps"] * n0)
        if late_share < GUARD_LIMITS["negligible_late"]:
            g_primary = 0.0
            g_vs_025 = 0.0
            g_vs_whole = 0.0
            g_note = "negligible (< 0.001 % in 0.80-1.00 s)"
            growth_met = True
        else:
            g_primary = late_share / mid_share if mid_share > 0 else float("inf")
            g_vs_025 = late_share / r025_share if r025_share > 0 else float("inf")
            g_vs_whole = late_share / uses_per_step_share if uses_per_step_share > 0 else float("inf")
            g_note = f"{g_primary:.3f}x vs 0.40-0.60 s ({g_vs_025:.3f}x vs 0.25-0.30 s, {g_vs_whole:.3f}x vs whole)"
            growth_met = (g_primary <= GUARD_LIMITS["growth_ratio"]) and (late_share <= GUARD_LIMITS["late_window_share"])
        growth_extra = dict(
            late_080_100_pct=n4(100.0 * late_share),
            ref_040_060_pct=n4(100.0 * mid_share),
            ref_025_030_pct=n4(100.0 * r025_share),
            growth_080_100_vs_040_060=n4(g_primary),
            growth_080_100_vs_025_030=n4(g_vs_025),
            growth_080_100_vs_whole=n4(g_vs_whole),
            growth_note=g_note,
            by_100ms=by_100ms,
        )
    else:
        w_by_name = {w["window"]: w for w in by_50ms}
        w_late = by_50ms[-1]
        late_share = w_late["uses"] / (w_late["steps"] * n0)
        w_ref = w_by_name.get("0.15-0.20") or by_50ms[0]
        ref_share = w_ref["uses"] / (w_ref["steps"] * n0)
        if late_share < GUARD_LIMITS["negligible_late"]:
            g_primary = 0.0
            g_vs_whole = 0.0
            g_note = f"negligible (< 0.001 % in {w_late['window']} s)"
            growth_met = True
        else:
            g_primary = late_share / ref_share if ref_share > 0 else float("inf")
            g_vs_whole = late_share / uses_per_step_share if uses_per_step_share > 0 else float("inf")
            g_note = f"{g_primary:.3f}x vs {w_ref['window']} s ({g_vs_whole:.3f}x vs whole)"
            growth_met = (g_primary <= GUARD_LIMITS["growth_ratio"]) and (late_share <= GUARD_LIMITS["late_window_share"])
        growth_extra = dict(
            last_50ms_pct=n4(100.0 * late_share),
            ref_50ms_pct=n4(100.0 * ref_share),
            growth_vs_ref=n4(g_primary),
            growth_vs_whole=n4(g_vs_whole),
            growth_note=g_note,
        )

    met = dict(
        uses_per_step=bool(uses_per_step_share <= GUARD_LIMITS["uses_per_step_share"]),
        ever_put_back=bool(ever_share <= GUARD_LIMITS["ever_put_back_share"]),
        impulse=bool(impulse_share <= GUARD_LIMITS["impulse_share"]),
        growth=bool(growth_met),
    )

    by_group = {}
    for gi, name in enumerate(groups):
        u_g = int(totals[gi]["uses"])
        by_group[name] = dict(
            uses=u_g,
            uses_per_step=n4(u_g / steps_done),
            share_pct=n4(100.0 * u_g / (steps_done * n0)),
            guard_impulse_n_s=n4(guard_imp_mags[gi]),
            wall_impulse_n_s=n4(wall_imp_mags[gi]),
            mean_moved_spacings=n4((totals[gi]["moved_m"] / u_g) / dp) if u_g > 0 else 0.0,
        )

    w_00_05 = by_50ms[0]
    w_00_30 = sample_guard_window(pts, 0.0, 0.30, n0, groups) if end_s >= 0.299 else None

    out = dict(
        uses=uses_total,
        uses_per_step=n4(uses_per_step),
        uses_per_step_pct=n4(100.0 * uses_per_step_share),
        first_50ms_pct=w_00_05["share_pct"],
        first_50ms_uses=w_00_05["uses"],
        first_50ms_by_group=w_00_05["uses_by_group"],
        ever_put_back=ever,
        ever_put_back_pct=n4(100.0 * ever_share),
        most_uses_of_one_particle=most_one,
        guard_impulse_n_s=n4(guard_imp_sum_mag),
        wall_impulse_n_s=n4(wall_imp_sum_mag),
        impulse_pct=n4(100.0 * impulse_share),
        disk_torque_impulse_pct=n4(100.0 * guard_disk_torque_share) if guard_disk_torque_share is not None else None,
        energy_j=n4(guard_energy_total),
        mean_moved_spacings=n4((guard_moved_total / uses_total) / dp) if uses_total > 0 else 0.0,
        by_50ms=by_50ms,
        by_group=by_group,
        met=met,
        is_backstop=all(met.values()),
    )
    if w_00_30 is not None:
        out["first_030s_pct"] = w_00_30["share_pct"]
        out["first_030s_uses"] = w_00_30["uses"]
    out.update(growth_extra)
    return out


def analyse_splash(run_name, size="2mm", long_1s=False):
    run_dir = raw / run_name
    dp = 0.002 if size == "2mm" else 0.004
    alias = f"both_{size}"

    with tempfile.TemporaryDirectory() as tmp:
        link = pathlib.Path(tmp) / alias
        link.symlink_to(run_dir)
        run, rec = read68(pathlib.Path(tmp), alias)
        centre68(size)
        b_arr = bath68(pathlib.Path(tmp), alias)  # columns: t, false_mean_pa, false_scatter_pa, spread
        clumps_rows = []
        solid_tank_max_n, solid_tank_max_d = 0, 0.0
        for p in files68(pathlib.Path(tmp), alias):
            t, a = state68(p)
            s, out_m, _ = g68["regions"](a[:, :3], dp)
            near = out_m & (s < 2 * dp)
            if near.any():
                d2 = cKDTree(a[:, :3]).query(a[:, :3], 2)[0][:, 1] < 0.5 * dp
                c_val = float(d2[near].mean())
            else:
                c_val = 0.0
            clumps_rows.append((t, c_val))
            sn, sd = solid_tank_depth(a[:, :3], rec, dp)
            solid_tank_max_n = max(solid_tank_max_n, sn)
            solid_tank_max_d = max(solid_tank_max_d, sd)

    late_c = [c for t, c in clumps_rows if t >= 0.10 - 1e-6] or [clumps_rows[-1][1]]
    clumps_mean = float(np.mean(late_c))
    clumps_last = float(clumps_rows[-1][1])

    met_splash = judge68(run)["met"]
    met_splash.pop("clumps", None)
    met_splash["clumps_near_the_disk"] = bool(clumps_mean <= 0.05 and clumps_last <= 0.05)

    n0 = int(rec["initial_particles"])
    l = rec["ledger"]
    rem, col = int(l["excluded"]), int(l["drained"])
    rem_share = rem / n0
    met_splash["oil_excluded"] = bool(rem_share <= RUNAWAY_LIMIT)

    in_walls = run["in_walls"]
    solid_max = max(float(in_walls["disk"]["deepest_spacings"]), float(in_walls["housing"]["deepest_spacings"]), solid_tank_max_d)
    met_splash["solid_wall_le_0.5_dp"] = bool(solid_max <= 0.5)

    m84_rc, m84_out = None, None
    if size == "2mm":
        m84 = subprocess.run(
            [sys.executable, "-I", str(root / "validation/runs/M1-084/check.py"), str(run_dir / "record.json")],
            capture_output=True, text=True,
        )
        m84_rc = m84.returncode
        m84_out = (m84.stdout + m84.stderr).strip()

    grd = guard_analysis_splash(rec, long_1s=long_1s)
    required_keys = (
        "reaches_the_end", "oil_excluded", "solid_wall_le_0.5_dp",
        "clumps_near_the_disk", "torque", "window",
        "spread", "false_pressure_mean", "false_pressure_scatter",
    )
    splash_required_missed = [k for k in required_keys if not met_splash[k]]
    guard_missed = [k for k, ok in grd["met"].items() if not ok]

    # Per-0.1 s trajectories (bath spread, false pressure, excluded runaways, torque, flow/level)
    dt_s = float(rec["dt_s"])
    end_s = float(rec["end_time_s"])
    n100 = max(1, int(round(end_s / 0.10)))
    bath_by_01s = []
    for wi in range(n100):
        t0, t1 = wi * 0.10, min((wi + 1) * 0.10, end_s)
        sel = b_arr[(b_arr[:, 0] >= t0 - 1e-6) & (b_arr[:, 0] <= t1 + 1e-6)]
        if len(sel):
            bath_by_01s.append(dict(
                window=f"{t0:.1f}-{t1:.1f}",
                spread_mean_pct=n4(100.0 * float(sel[:, 3].mean())),
                spread_max_pct=n4(100.0 * float(sel[:, 3].max())),
                spread_end_pct=n4(100.0 * float(sel[-1, 3])),
                false_mean_pa=n4(float(sel[:, 1].mean())),
                false_scatter_pa=n4(float(sel[:, 2].mean())),
            ))

    # Time bath spread first crosses 2.0 % (from t >= 0.10 s)
    b_late = b_arr[b_arr[:, 0] >= 0.10 - 1e-6]
    over2 = b_late[b_late[:, 3] > 0.02]
    first_over_2pct_s = n4(float(over2[0, 0])) if len(over2) else None

    # Excluded per 0.1 s
    excl_steps = [int(row[0]) for row in rec.get("excluded", [])]
    excl_times = [s * dt_s for s in excl_steps]
    excl_by_01s = {}
    for wi in range(n100):
        t0, t1 = wi * 0.10, min((wi + 1) * 0.10, end_s)
        excl_by_01s[f"{t0:.1f}-{t1:.1f}"] = sum(1 for t in excl_times if t0 <= t < t1 + (1e-6 if wi == n100 - 1 else 0.0))

    # Torque per 0.1 s
    disk_arr = np.array([[q[0], -q[2]] for q in rec["disk"]], float)
    torque_by_01s = {}
    for wi in range(n100):
        t0, t1 = wi * 0.10, min((wi + 1) * 0.10, end_s)
        sel = disk_arr[(disk_arr[:, 0] >= t0) & (disk_arr[:, 0] <= t1 + 1e-9)]
        torque_by_01s[f"{t0:.1f}-{t1:.1f}"] = n4(float(sel[:, 1].mean())) if len(sel) else None

    # Flow & level per 0.1 s (from rec["flow"]: [t_s, counted, returned, active, return_flow_m3_s, g0_cnt, g1_cnt, ...])
    flow_rows = rec.get("flow", [])
    rho0 = float(rec["case"]["density_kg_m3"])
    m_part = rho0 * (dp ** 3)
    gauge_defs = rec["case"].get("circulation", {}).get("gauges", [])
    gauge_areas = [
        (float(gd["max_m"][0]) - float(gd["min_m"][0])) * (float(gd["max_m"][2]) - float(gd["min_m"][2]))
        for gd in gauge_defs
    ]
    flow_by_01s = []
    if flow_rows:
        def flow_at(target_t):
            best = flow_rows[0]
            for r in flow_rows:
                if float(r[0]) <= target_t + 1e-9:
                    best = r
                else:
                    break
            return best
        for wi in range(n100):
            t0, t1 = wi * 0.10, min((wi + 1) * 0.10, end_s)
            r0, r1 = flow_at(t0), flow_at(t1)
            d_cnt = int(r1[1]) - int(r0[1])
            d_ret = int(r1[2]) - int(r0[2])
            g_sel = [r[5:] for r in flow_rows if t0 <= float(r[0]) <= t1 + 1e-9 and len(r) > 5]
            gauges_mm = None
            if g_sel and gauge_areas:
                g_arr = np.array([[float(x) for x in g] for g in g_sel], float)
                gauges_mm = {
                    gauge_defs[j]["name"]: n4(1000.0 * float(g_arr[:, j].mean()) * (dp ** 3) / gauge_areas[j])
                    for j in range(min(g_arr.shape[1], len(gauge_areas)))
                }
            flow_by_01s.append(dict(
                window=f"{t0:.1f}-{t1:.1f}",
                counted_particles=d_cnt,
                counted_kg=n4(d_cnt * m_part),
                returned_particles=d_ret,
                returned_kg=n4(d_ret * m_part),
                gauges_mean_mm=gauges_mm,
            ))

    # 0.0-0.30 s cross-check (for 1.0 s run)
    xcheck_030 = None
    if long_1s and end_s >= 0.299:
        b_030 = b_arr[(b_arr[:, 0] >= 0.10 - 1e-6) & (b_arr[:, 0] <= 0.30 + 1e-6)]
        d_030 = disk_arr[(disk_arr[:, 0] >= 0.10) & (disk_arr[:, 0] <= 0.30 + 1e-9)]
        xcheck_030 = dict(
            guard_uses_per_step_pct=grd.get("first_030s_pct"),
            guard_uses=grd.get("first_030s_uses"),
            bath_spread_worst_pct=n4(100.0 * float(b_030[:, 3].max())) if len(b_030) else None,
            bath_spread_at_030_pct=n4(100.0 * float(b_030[-1, 3])) if len(b_030) else None,
            bath_false_scatter_pa=n4(float(b_030[:, 2].mean())) if len(b_030) else None,
            excluded_particles=sum(1 for t in excl_times if t <= 0.30 + 1e-6),
            torque_nm=n4(float(d_030[:, 1].mean())) if len(d_030) else None,
        )

    return dict(
        size=size,
        end_time_s=n4(run["end_time_s"]),
        stopped=run["stopped"],
        steps_done=int(rec["steps_done"]),
        ledger_closes_every_step=bool(rec.get("ledger_closes_every_step", False)),
        elapsed_s=n4(rec["elapsed_s"]),
        elapsed_h=n4(rec["elapsed_s"] / 3600.0),
        ms_per_step=n4(run["ms_per_step"]),
        device_memory_mib=n4(rec.get("device_memory_mib", 0.0)),
        full_state_saved=bool((run_dir / "full.state").exists() or any(run_dir.glob("full.state_*.bin"))),
        torque_nm=n4(run["torque_nm"]),
        torque_by_01s=torque_by_01s,
        at_window_mL=n4(run["at_window_mL"]),
        above_axis_free_mL=n4(run["above_axis_free_mL"]),
        fastest_oil_m_s=n4(run["fastest_oil_m_s"]),
        dipped_rim_mean_pct=n4(100.0 * run["parts"]["mean"]["rim_dipped"]),
        dipped_rim_last_pct=n4(100.0 * run["parts"]["last"]["rim_dipped"]),
        clumps_mean_pct=n4(100.0 * clumps_mean),
        clumps_last_pct=n4(100.0 * clumps_last),
        in_walls_legacy_dp={k: n4(v["deepest_spacings"]) for k, v in in_walls.items()},
        solid_tank_depth_dp=n4(solid_tank_max_d),
        solid_tank_max_particles=int(solid_tank_max_n),
        solid_wall_max_dp=n4(solid_max),
        bath=run["bath"],
        bath_by_01s=bath_by_01s,
        bath_series=[[n4(float(r[0])), n4(100.0 * float(r[3])), n4(float(r[1])), n4(float(r[2]))] for r in b_arr],
        bath_spread_first_over_2pct_s=first_over_2pct_s,
        excluded_particles=rem,
        excluded_pct=n4(100.0 * rem_share),
        excluded_by_01s=excl_by_01s,
        collected_particles=col,
        removed_over_collected=n4(rem / col) if col > 0 else None,
        flow_by_01s=flow_by_01s,
        m1_084_rc=m84_rc,
        m1_084_output=m84_out,
        guard=grd,
        xcheck_030=xcheck_030,
        splash_met=met_splash,
        splash_required_missed=splash_required_missed,
        guard_missed=guard_missed,
        all_required_pass=bool(not splash_required_missed and not guard_missed and bool(rec.get("ledger_closes_every_step", False))),
    )


def main():
    m99 = load(here.parent / "M1-099/summary.json")
    m100 = load(here.parent / "M1-100/summary.json")

    summary = {
        "item": "M1-101",
        "baselines": {
            "m1085_2mm_1s": {
                "end_time_s": 1.0,
                "bath_spread_worst_pct": 4.2,
                "bath_spread_crossed_2pct_s": 0.535,
                "excluded_particles": 104,
                "excluded_pct": 0.030,
                "torque_nm": 0.120,
                "solid_wall_disk_dp": 0.93,
                "solid_wall_tank_dp": 1.0,
            },
            "m1099_4mm_sym": m99["stage1"]["splash_4mm_sym"],
            "m1100_2mm_sym": {
                "guard_uses_per_step_pct": m100["stage3"]["splash_2mm_sym"]["guard"]["uses_per_step_pct"],
                "guard_ever_put_back": m100["stage3"]["splash_2mm_sym"]["guard"]["ever_put_back"],
                "guard_ever_put_back_pct": m100["stage3"]["splash_2mm_sym"]["guard"]["ever_put_back_pct"],
                "guard_impulse_pct": m100["stage3"]["splash_2mm_sym"]["guard"]["impulse_pct"],
                "guard_growth_vs_015_020": m100["stage3"]["splash_2mm_sym"]["guard"]["growth_vs_015_020"],
                "bath": m100["stage3"]["splash_2mm_sym"]["bath"],
                "excluded_particles": m100["stage3"]["splash_2mm_sym"]["excluded_particles"],
                "torque_nm": m100["stage3"]["splash_2mm_sym"]["torque_nm"],
                "at_window_mL": m100["stage3"]["splash_2mm_sym"]["at_window_mL"],
                "solid_wall_max_dp": m100["stage3"]["splash_2mm_sym"]["solid_wall_max_dp"],
                "clumps_mean_pct": m100["stage3"]["splash_2mm_sym"]["clumps_mean_pct"],
                "clumps_last_pct": m100["stage3"]["splash_2mm_sym"]["clumps_last_pct"],
            },
            "m1100_2mm_combined": {
                "guard_uses_per_step_pct": m100["stage3"]["splash_2mm_combined"]["guard"]["uses_per_step_pct"],
                "guard_ever_put_back": m100["stage3"]["splash_2mm_combined"]["guard"]["ever_put_back"],
                "guard_ever_put_back_pct": m100["stage3"]["splash_2mm_combined"]["guard"]["ever_put_back_pct"],
                "guard_first_50ms_pct": m100["stage3"]["splash_2mm_combined"]["guard"]["by_50ms"][0]["share_pct"],
                "bath": m100["stage3"]["splash_2mm_combined"]["bath"],
                "excluded_particles": m100["stage3"]["splash_2mm_combined"]["excluded_particles"],
                "torque_nm": m100["stage3"]["splash_2mm_combined"]["torque_nm"],
                "at_window_mL": m100["stage3"]["splash_2mm_combined"]["at_window_mL"],
            },
        },
        "track_a": {},
        "track_b": {},
        "track_b_gate": {},
        "m1035_preflight": {},
    }

    # Track A: splash_2mm_sym_1s
    if (raw / "splash_2mm_sym_1s/record.json").exists():
        summary["track_a"]["splash_2mm_sym_1s"] = analyse_splash("splash_2mm_sym_1s", size="2mm", long_1s=True)

    # Track B.1: 4 mm sump-shock split
    for name in ("split_4mm_first_term", "split_4mm_two_sided"):
        if (raw / name / "record.json").exists():
            summary["track_b"][name] = analyse_splash(name, size="4mm", long_1s=False)

    # Track B.2 gate check
    ft = summary["track_b"].get("split_4mm_first_term")
    if ft is not None:
        scat_10_50 = float(ft["bath"]["first_10_to_50_ms"]["false_scatter_pa"])
        g_00_05 = float(ft["guard"]["first_50ms_pct"])
        scat_ok = scat_10_50 < 150.0
        guard_ok = g_00_05 < 0.005
        summary["track_b_gate"] = {
            "split_4mm_first_term_10_50ms_scatter_pa": n4(scat_10_50),
            "scatter_lt_150_pa": bool(scat_ok),
            "split_4mm_first_term_00_05s_guard_pct": n4(g_00_05),
            "guard_lt_0.005_pct": bool(guard_ok),
            "run_splash_2mm_first_term": bool(scat_ok and guard_ok),
        }

    # Track B.2: splash_2mm_first_term (0.30 s, gated)
    if (raw / "splash_2mm_first_term/record.json").exists():
        summary["track_b"]["splash_2mm_first_term"] = analyse_splash("splash_2mm_first_term", size="2mm", long_1s=False)

    # Host M1-035 preflight
    pf_path = raw / "m1035_preflight/results.json"
    if pf_path.exists():
        summary["m1035_preflight"] = load(pf_path)

    # Total device time
    tot_s = 0.0
    for d in (summary["track_a"], summary["track_b"]):
        for v in d.values():
            tot_s += float(v.get("elapsed_s") or 0.0)
    summary["device_time_h"] = n4(tot_s / 3600.0)

    # Write summary.json
    (here / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    # Write raw_sha256.txt (deterministic sorted list, excluding build dirs bin/, watch101/)
    lines = []
    for p in sorted(raw.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(raw).as_posix()
        if rel.startswith(("bin/", "watch101/")):
            continue
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {rel}")
    (here / "raw_sha256.txt").write_text("\n".join(lines) + "\n")

    # --- Plot results.png (deterministic metadata) ---
    has_a = "splash_2mm_sym_1s" in summary["track_a"]
    has_b4 = "split_4mm_first_term" in summary["track_b"] and "split_4mm_two_sided" in summary["track_b"]
    if has_a or has_b4:
        fig, axes = plt.subplots(2, 2, figsize=(12.2, 8.8), dpi=150)

        # Panel (a): Track A bath spread trajectory (0.1 -> 1.0 s)
        ax = axes[0, 0]
        if has_a:
            ta = summary["track_a"]["splash_2mm_sym_1s"]
            bs = np.array(ta["bath_series"], float)
            bs_late = bs[bs[:, 0] >= 0.10 - 1e-6]
            ax.plot(bs_late[:, 0], bs_late[:, 1], "-", color="#1f77b4", linewidth=2.0, label="M1-101 splash_2mm_sym_1s")
            ax.axhline(2.0, color="#d62728", linestyle="--", linewidth=1.2, label="Limit (2.0 %)")
            ax.scatter([0.535, 1.0], [2.0, 4.2], color="#7f7f7f", marker="x", s=55, zorder=5, label="M1-085 wall-part. (2% @ 0.535s, 4.2% @ 1s)")
            ax.set_xlim(0.08, 1.02)
            ax.set_ylim(min(-0.2, float(bs_late[:, 1].min()) - 0.2), max(4.6, float(bs_late[:, 1].max()) + 0.4))
        ax.set_xlabel("Time [s]")
        ax.set_ylabel("Bath spread [%]")
        ax.set_title("(a) Track A (1.0 s): bath spread trajectory")
        ax.legend(fontsize=8, loc="upper left")
        ax.grid(alpha=0.3)

        # Panel (b): Track A per-0.1 s guard uses/step by group
        ax = axes[0, 1]
        if has_a:
            ta = summary["track_a"]["splash_2mm_sym_1s"]
            w100 = ta["guard"]["by_100ms"]
            t_mid = [0.05 + 0.10 * i for i in range(len(w100))]
            ax.plot(t_mid, [w["share_pct"] for w in w100], "o-", color="#1f77b4", linewidth=2.0, label="Total")
            ax.plot(t_mid, [w["share_by_group_pct"]["disk"] for w in w100], "s--", color="#ff7f0e", linewidth=1.4, label="Disk")
            ax.plot(t_mid, [w["share_by_group_pct"]["collector_tank"] for w in w100], "^:", color="#2ca02c", linewidth=1.4, label="Collector tank")
            ax.plot(t_mid, [w["share_by_group_pct"]["housing"] for w in w100], "d:", color="#9467bd", linewidth=1.4, label="Housing")
            ax.axhline(0.10, color="#d62728", linestyle="--", linewidth=1.1, label="Limit (0.10 %/step)")
        ax.set_xlabel("Time [s]")
        ax.set_ylabel("Guard uses per step [% of liquid]")
        ax.set_title("(b) Track A (1.0 s): guard uses/step by 0.1 s window")
        ax.legend(fontsize=8, loc="upper right")
        ax.grid(alpha=0.3)

        # Panel (c): Track B 4 mm sump-shock split (10-50 ms scatter & 0-50 ms guard)
        ax = axes[1, 0]
        if has_b4:
            ft = summary["track_b"]["split_4mm_first_term"]
            ts = summary["track_b"]["split_4mm_two_sided"]
            labels = ["M1-099\nsym alone", "M1-101\nfirst_term", "M1-101\ntwo_sided@20"]
            scat = [0.0, ft["bath"]["first_10_to_50_ms"]["false_scatter_pa"], ts["bath"]["first_10_to_50_ms"]["false_scatter_pa"]]
            g05 = [0.0, ft["guard"]["first_50ms_pct"], ts["guard"]["first_50ms_pct"]]
            x = np.arange(len(labels))
            wb = 0.36
            b1 = ax.bar(x - wb / 2, scat, wb, color="#2ca02c", alpha=0.85, edgecolor="black", linewidth=0.6, label="10-50 ms scatter [Pa]")
            ax.axhline(150.0, color="#2ca02c", linestyle="--", linewidth=1.0, label="Gate (150 Pa)")
            ax.set_ylabel("10-50 ms bath pressure scatter [Pa]", color="#2ca02c")
            ax.set_ylim(0, max(200.0, max(scat) * 1.25))
            ax.set_xticks(x)
            ax.set_xticklabels(labels, fontsize=8.5)
            ax2 = ax.twinx()
            b2 = ax2.bar(x + wb / 2, g05, wb, color="#d62728", alpha=0.85, edgecolor="black", linewidth=0.6, label="0-50 ms guard [%/step]")
            ax2.axhline(0.005, color="#d62728", linestyle=":", linewidth=1.1, label="Gate (0.005 %)")
            ax2.set_ylabel("0.00-0.05 s guard uses/step [%]", color="#d62728")
            ax2.set_ylim(0, max(0.01, max(g05) * 1.3))
            for i, (r, v) in enumerate(zip(b1, scat)):
                txt = "n/a" if i == 0 else f"{v:.1f}"
                ax.text(r.get_x() + r.get_width() / 2, v + max(scat) * 0.02 + 2.0, txt, ha="center", va="bottom", fontsize=7.5, color="#2ca02c")
            for i, (r, v) in enumerate(zip(b2, g05)):
                txt = "n/a" if i == 0 else f"{v:.4f}%"
                ax2.text(r.get_x() + r.get_width() / 2, v + max(g05) * 0.02 + 0.0002, txt, ha="center", va="bottom", fontsize=7.5, color="#d62728")
            ax.legend(loc="upper left", fontsize=7.5)
        ax.set_title("(c) Track B 4 mm split: early sump shock isolation")
        ax.grid(axis="y", alpha=0.3)

        # Panel (d): 2 mm 0.30 s comparison (sym vs combined vs first_term)
        ax = axes[1, 1]
        s2_ft = summary["track_b"].get("splash_2mm_first_term")
        m_sym = summary["baselines"]["m1100_2mm_sym"]
        m_comb = summary["baselines"]["m1100_2mm_combined"]
        if s2_ft is not None:
            labels = ["M1-100\nsym alone", "M1-100\ncombined", "M1-101\nfirst_term"]
            spread = [100.0 * m_sym["bath"]["spread_worst"], 100.0 * m_comb["bath"]["spread_worst"], 100.0 * s2_ft["bath"]["spread_worst"]]
            ever = [m_sym["guard_ever_put_back_pct"], m_comb["guard_ever_put_back_pct"], s2_ft["guard"]["ever_put_back_pct"]]
        else:
            labels = ["M1-100\nsym alone", "M1-100\ncombined"]
            spread = [100.0 * m_sym["bath"]["spread_worst"], 100.0 * m_comb["bath"]["spread_worst"]]
            ever = [m_sym["guard_ever_put_back_pct"], m_comb["guard_ever_put_back_pct"]]
        x = np.arange(len(labels))
        wb = 0.36
        b1 = ax.bar(x - wb / 2, spread, wb, color="#ff7f0e", alpha=0.85, edgecolor="black", linewidth=0.6, label="Worst bath spread [%]")
        ax.axhline(2.0, color="#ff7f0e", linestyle="--", linewidth=1.0, label="Spread limit (2.0 %)")
        ax.set_ylabel("Worst bath spread >= 0.10 s [%]", color="#ff7f0e")
        ax.set_ylim(0, max(2.5, max(spread) * 1.25))
        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=8.5)
        ax2 = ax.twinx()
        b2 = ax2.bar(x + wb / 2, ever, wb, color="#d62728", alpha=0.85, edgecolor="black", linewidth=0.6, label="Ever put back [%]")
        ax2.axhline(1.0, color="#d62728", linestyle=":", linewidth=1.1, label="Ever limit (1.0 %)")
        ax2.set_ylabel("Distinct particles ever put back [%]", color="#d62728")
        ax2.set_ylim(0, max(1.5, max(ever) * 1.25))
        for r, v in zip(b1, spread):
            ax.text(r.get_x() + r.get_width() / 2, v + 0.05, f"{v:.2f}%", ha="center", va="bottom", fontsize=7.5, color="#cc5500")
        for r, v in zip(b2, ever):
            ax2.text(r.get_x() + r.get_width() / 2, v + 0.04, f"{v:.3f}%", ha="center", va="bottom", fontsize=7.5, color="#d62728")
        ax.legend(loc="upper left", fontsize=7.5)
        ax.set_title("(d) 2 mm splash (0.30 s): sym vs combined vs first_term")
        ax.grid(axis="y", alpha=0.3)

        fig.suptitle("M1-101: Long-window (1.0 s) splash_2mm_sym & sump-shock isolation (first_term vs two_sided)", fontsize=11.5, fontweight="bold")
        fig.tight_layout(rect=[0, 0, 1, 0.96])
        fig.savefig(here / "results.png", dpi=150, metadata={"Software": "", "Creation Time": ""})
        plt.close(fig)

    print("Wrote summary.json and raw_sha256.txt" + (" and results.png" if (has_a or has_b4) else ""))
    if summary["track_b_gate"]:
        print("Track B gate:", json.dumps(summary["track_b_gate"], indent=2))


if __name__ == "__main__":
    main()
