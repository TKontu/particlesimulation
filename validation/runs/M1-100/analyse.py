#!/usr/bin/env python3
"""Reproducible analysis of M1-100 by RULES.md. LLM-built (R26/A30 executor).

Usage: python3 analyse.py RAW_DIR
Writes summary.json, raw_sha256.txt, and results.png in validation/runs/M1-100/.
Reuses exact metric functions from M1-055 (jet wall reading), M1-056 (ring drag),
M1-068/M1-064 (splash metrics including bath spread & false pressure via git 2d893c0),
and M1-098 (window-excluded solid tank depth)."""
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

n4 = lambda v: None if v is None or (isinstance(v, float) and np.isnan(v)) else float(f"{v:.4g}")
load = lambda p: json.loads(pathlib.Path(p).read_text())

# --- Load M1-055 jet reading ---
sys.path.insert(0, str(here.parent / "M1-055"))
import reading as W

# --- Load M1-056 ring reader ---
src56 = (here.parent / "M1-056/analyse.py").read_text()
R56, keep_argv = {"__file__": str(here.parent / "M1-056/analyse.py"), "__name__": "m56"}, sys.argv
sys.argv = ["", ".", "."]
exec(compile(src56[:src56.index("VOLATILE")], "M1-056/analyse.py", "exec"), R56)
sys.argv = keep_argv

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
read68, judge68, centre68, g68, state68, files68 = (
    A68["read"], A68["judge"], A68["centre"], A68["g"], A68["state"], A68["files"]
)
LIMITS = A68["A"]["LIMITS"]

# --- Constants ---
DP_JET, LX_JET, LZ_JET, LIQUID_JET, DT_JET = 0.005, 3.31, 0.05, 116000, 0.96 / 28161
PUSH_JET = 997.0 * 2.8**2 * 0.1 * 0.05 * 0.96
RUNAWAY_LIMIT = 0.01
GUARD_LIMITS = dict(
    uses_per_step_share=0.001,        # <= 0.1 %
    ever_put_back_share=0.01,         # <= 1 %
    impulse_share=0.01,               # <= 1 %
    growth_ratio=1.2,                 # <= 1.2x
    last_50ms_share=0.001,            # <= 0.1 %
    negligible_last_50ms=1e-5,        # < 0.001 % -> growth counts as none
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


def analyse_still(cli_path, count_path=None):
    rec = load(cli_path)
    acc = rec["wcsph"]["acceptance"]
    samples = rec["wcsph"]["pressure_samples"]
    max_p_err = max(abs(s["relative_error"]) for s in samples)
    behind = acc["initial_count"] - acc["final_count_inside_tank"]
    behind_any = behind
    if count_path is not None and pathlib.Path(count_path).exists():
        b = np.loadtxt(count_path, delimiter=",", skiprows=1, ndmin=2)
        if b.size > 0:
            behind_any = int(max(behind, int(b[:, 1].max())))
    res_mm_s = 1000.0 * acc["residual_velocity_m_s"]
    return {
        "end_time_s": rec["case"]["wcsph"]["end_time_s"],
        "damping_end_s": rec["case"]["wcsph"]["damping_end_s"],
        "riemann_dissipation_limiter": rec["case"]["wcsph"]["riemann_dissipation_limiter"],
        "particle_shifting": rec["case"]["wcsph"]["particle_shifting"],
        "max_pressure_rel_error_pct": n4(100.0 * max_p_err),
        "behind_wall_final": int(behind),
        "behind_wall_max": int(behind_any),
        "residual_speed_mm_s": n4(res_mm_s),
        "mass_conserved": bool(acc["mass_conserved"]),
        "pressure_ok": bool(max_p_err <= 0.02),
        "quiet_1mm_s_ok": bool(res_mm_s <= 1.0),
        "wall_time_s": n4(rec.get("wall_time_s")),
        "pass": bool(max_p_err <= 0.02 and behind_any == 0 and res_mm_s <= 1.0),
    }


def analyse_ring(r_path):
    rec = load(r_path)
    v = R56["ring"](pathlib.Path(r_path))
    deep = float(rec["couette"]["wall_map"]["deepest_oil_in_a_wall_spacings"])
    d_val = float(v["D"])
    return {
        "D_14ms": n4(d_val),
        "D_28ms": n4(v["D_28ms"]),
        "deepest_oil_in_wall_spacings": n4(deep),
        "oil_inside_gap": bool(v["oil_inside_gap"]),
        "stopped": v["stopped"],
        "wall_time_s": n4(v["wall_time_s"]),
        "D_in_0.85_0.90": bool(0.85 <= d_val <= 0.90),
        "wall_depth_ok": bool(deep <= 0.5),
        "pass": bool(v["stopped"] is None and 0.85 <= d_val <= 0.90 and deep <= 0.5),
    }


def jet_states(d):
    return [
        (round(float(f.stem[7:]), 3), np.fromfile(f, "<f4")[2:].reshape(-1, 7).astype(float))
        for f in sorted(d.glob("state_t*.bin"))
    ]


def analyse_jet(d):
    w = W.read(d)
    word = lambda v, u, lim: "kept" if abs(v) + u <= lim else "not kept" if abs(v) - u > lim else "cannot be told"
    words = {"wall_gap": "cannot be told", "pressure_layer": "cannot be told", "wall_force": "cannot be told"}
    if "wall_gap" in w:
        words["wall_gap"] = word(w["wall_gap"]["mean"], w["wall_gap"]["half_range"], 0.0265)
        if w["level"]:
            words["pressure_layer"] = word(w["pressure_layer"]["mean"], w["pressure_layer"]["half_range"], 0.065)
            words["wall_force"] = word(w["wall_force_over_momentum_flux"]["mean"] - 1.0, w["wall_force_over_momentum_flux"]["half_range"], 0.05)

    short = lambda q: None if q is None else {"mean": n4(q["mean"]), "half_range": n4(q["half_range"]), "blocks": [n4(v) for v in q["blocks"]]}

    rows = []
    for t, a in jet_states(d):
        if t < 0.10 - 1e-6:
            continue
        x = a[:, :3].copy()
        x[:, 2] %= LZ_JET
        n = (LX_JET - x[:, 0] > 0) & (LX_JET - x[:, 0] < 2 * DP_JET)
        q = cKDTree(x, boxsize=[0, 0, LZ_JET]).query(x[n], 2)[0][:, 1] / DP_JET
        rows.append((t, int(n.sum()), int((q < 0.5).sum())))
    tot_n = sum(r[1] for r in rows)
    tot_c = sum(r[2] for r in rows)
    clump_share = tot_c / tot_n if tot_n else 0.0
    late_rows = [r for r in rows if r[0] > 0.86 - 1e-6]
    clump_late = sum(r[2] for r in late_rows) / sum(r[1] for r in late_rows) if late_rows else 0.0

    b = np.loadtxt(d / "count.csv", delimiter=",", skiprows=1, usecols=(0, 1, 2, 3), ndmin=2)
    most_behind = int(b[:, 1].max())
    at_end = int(b[-1, 1])
    behind_word = "kept" if most_behind <= 4 else ("not kept" if most_behind >= 48 else "cannot be told")

    guard_out = None
    if (d / "guard.json").exists():
        g = load(d / "guard.json")
        gc = np.loadtxt(d / "guard.csv", delimiter=",", skiprows=1, ndmin=2)
        edges = [0.0] + [round(0.06 + 0.1 * k, 2) for k in range(10)]
        uses_in = lambda a0, b0: np.interp(b0, gc[:, 0], gc[:, 1]) - (np.interp(a0, gc[:, 0], gc[:, 1]) if a0 else 0.0)
        by_win = {f"{a0:.2f}-{b0:.2f}": n4(100.0 * uses_in(a0, b0) * DT_JET / (b0 - a0) / LIQUID_JET) for a0, b0 in zip(edges, edges[1:])}
        whole = 100.0 * g["share_of_liquid_per_step"]
        last = by_win["0.86-0.96"]
        ever = 100.0 * g["liquid_particles_ever_put_back"] / LIQUID_JET
        push = 100.0 * abs(sum(t["impulse_n_s"][0] for t in g["totals"])) / PUSH_JET
        ok = {
            "uses_per_step_le_0.1pct": bool(whole <= 0.1),
            "ever_put_back_le_1pct": bool(ever <= 1.0),
            "impulse_le_1pct": bool(push <= 1.0),
            "growth_le_1.2x": bool(last < 0.001 or (whole > 0 and last <= 1.2 * whole and last <= 0.1)),
        }
        guard_out = {
            "uses": int(g["uses"]),
            "uses_per_step_pct": n4(whole),
            "last_0.1s_pct": n4(last),
            "last_over_whole": n4(last / whole) if whole > 0 else 0.0,
            "ever_put_back": int(g["liquid_particles_ever_put_back"]),
            "ever_put_back_pct": n4(ever),
            "impulse_pct": n4(push),
            "by_window_pct": by_win,
            "limits_met": ok,
            "all_4_met": all(ok.values()),
        }

    wf = short(w.get("wall_force_over_momentum_flux"))
    force_in_band = bool(wf is not None and abs(wf["mean"] - 1.0) + wf["half_range"] <= 0.05)
    rj = load(d / "r.json") if (d / "r.json").exists() else {}

    return {
        "level": bool(w["level"]),
        "wall_force": wf,
        "wall_gap": short(w.get("wall_gap")),
        "pressure_layer": short(w.get("pressure_layer")),
        "words": {**words, "behind_plate": behind_word, "clumps_le_5pct": "kept" if clump_share <= 0.05 else "not kept"},
        "wall_force_in_1.00_pm_0.05": force_in_band,
        "clumps_le_5pct": bool(clump_share <= 0.05),
        "clumps_pct": n4(100.0 * clump_share),
        "clumps_last_0.1s_pct": n4(100.0 * clump_late),
        "behind_plate_max": most_behind,
        "behind_plate_end": at_end,
        "deepest_behind_dp": n4(max(float(b[:, 3].max()), 0.0) / DP_JET),
        "wall_time_s": n4(rj.get("wall_time_s")),
        "peak_device_mib": n4(rj["peak_device_bytes"] / 1048576.0) if "peak_device_bytes" in rj else None,
        "guard": guard_out,
    }


def guard_analysis_splash(rec, window_s=0.05):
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

    # Disk torque impulse ratio
    disk_rows = np.array([[q[0], -q[2]] for q in rec["disk"]], float)
    disk_ang_imp = float(np.trapezoid(np.abs(disk_rows[:, 1]), disk_rows[:, 0])) if len(disk_rows) >= 2 else 0.0
    c_disk = np.array(rec["case"]["bodies"][0]["shape"]["cylinder"]["centre_m"], float)
    guard_disk_m0 = np.array(totals[1]["moment_origin_nm_s"], float) if ng > 1 else np.zeros(3)
    guard_disk_j = guard_imp_vecs[1] if ng > 1 else np.zeros(3)
    guard_disk_mc = guard_disk_m0 - np.cross(c_disk, guard_disk_j)
    guard_disk_torque_share = abs(float(guard_disk_mc[2])) / disk_ang_imp if disk_ang_imp > 0 else None

    # Per-window (50 ms) guard uses
    gs = rec.get("guard_series", [])
    pts = [(0.0, 0, [0] * ng)] + [(float(r[0]), int(r[1]), [int(x) for x in r[2]]) for r in gs]
    if pts[-1][1] < steps_done:
        pts.append((end_s, steps_done, [int(t["uses"]) for t in totals]))

    def sample_at(target_t):
        best = pts[0]
        for p in pts:
            if p[0] <= target_t + 1e-9:
                best = p
            else:
                break
        return best

    n_win = max(1, int(round(end_s / window_s)))
    windows = []
    for wi in range(n_win):
        t0, t1 = wi * window_s, min((wi + 1) * window_s, end_s)
        p0, p1 = sample_at(t0), sample_at(t1)
        ds = max(p1[1] - p0[1], 1)
        du_g = [p1[2][gi] - p0[2][gi] for gi in range(ng)]
        du = sum(du_g)
        windows.append(dict(
            window=f"{t0:.2f}-{t1:.2f}",
            steps=ds,
            uses=du,
            uses_by_group={groups[gi]: du_g[gi] for gi in range(ng)},
            uses_per_step=n4(du / ds),
            share_pct=n4(100.0 * du / (ds * n0)),
            share_by_group_pct={groups[gi]: n4(100.0 * du_g[gi] / (ds * n0)) for gi in range(ng)},
        ))

    win_by_name = {w["window"]: w for w in windows}
    last_w = windows[-1]
    last_share = float(last_w["uses"]) / (last_w["steps"] * n0)
    ref_w = win_by_name.get("0.15-0.20")
    ref_share = float(ref_w["uses"]) / (ref_w["steps"] * n0) if ref_w else 0.0

    if last_share < GUARD_LIMITS["negligible_last_50ms"]:
        growth_vs_015_020 = 0.0
        growth_vs_whole = 0.0
        growth_note = "negligible (< 0.001 % in 0.25-0.30 s)"
        growth_met = True
    else:
        growth_vs_015_020 = last_share / ref_share if ref_share > 0 else float("inf")
        growth_vs_whole = last_share / uses_per_step_share if uses_per_step_share > 0 else float("inf")
        growth_note = f"{growth_vs_015_020:.3f}x vs 0.15-0.20 s ({growth_vs_whole:.3f}x vs whole)"
        growth_met = (growth_vs_015_020 <= GUARD_LIMITS["growth_ratio"]) and (last_share <= GUARD_LIMITS["last_50ms_share"])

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

    return dict(
        uses=uses_total,
        uses_per_step=n4(uses_per_step),
        uses_per_step_pct=n4(100.0 * uses_per_step_share),
        ever_put_back=ever,
        ever_put_back_pct=n4(100.0 * ever_share),
        most_uses_of_one_particle=most_one,
        guard_impulse_n_s=n4(guard_imp_sum_mag),
        wall_impulse_n_s=n4(wall_imp_sum_mag),
        impulse_pct=n4(100.0 * impulse_share),
        disk_torque_impulse_pct=n4(100.0 * guard_disk_torque_share) if guard_disk_torque_share is not None else None,
        energy_j=n4(guard_energy_total),
        mean_moved_spacings=n4((guard_moved_total / uses_total) / dp) if uses_total > 0 else 0.0,
        last_50ms_pct=n4(100.0 * last_share),
        ref_015_020_pct=n4(100.0 * ref_share),
        growth_vs_015_020=n4(growth_vs_015_020),
        growth_vs_whole=n4(growth_vs_whole),
        growth_note=growth_note,
        by_50ms=windows,
        by_group=by_group,
        met=met,
        is_backstop=all(met.values()),
    )


def analyse_splash_2mm(run_name):
    run_dir = raw / run_name
    # read68 expects a key ending in "2mm" to set centre("2mm") and dp=0.002;
    # create a temporary symlink raw_tmp/both_2mm -> run_dir so read68 works verbatim!
    with tempfile.TemporaryDirectory() as tmp:
        link = pathlib.Path(tmp) / "both_2mm"
        link.symlink_to(run_dir)
        run, rec = read68(pathlib.Path(tmp), "both_2mm")
        dp = 0.002
        centre68("2mm")
        clumps_rows = []
        solid_tank_max_n, solid_tank_max_d = 0, 0.0
        for p in files68(pathlib.Path(tmp), "both_2mm"):
            t, a = state68(p)
            s, out, _ = g68["regions"](a[:, :3], dp)
            near = out & (s < 2 * dp)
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

    m84 = subprocess.run(
        [sys.executable, "-I", str(root / "validation/runs/M1-084/check.py"), str(run_dir / "record.json")],
        capture_output=True, text=True,
    )

    grd = guard_analysis_splash(rec)
    required_keys = (
        "reaches_the_end", "oil_excluded", "solid_wall_le_0.5_dp",
        "clumps_near_the_disk", "torque", "window",
    )
    splash_required_missed = [k for k in required_keys if not met_splash[k]]
    guard_missed = [k for k, ok in grd["met"].items() if not ok]

    return dict(
        end_time_s=n4(run["end_time_s"]),
        stopped=run["stopped"],
        steps_done=int(rec["steps_done"]),
        elapsed_s=n4(rec["elapsed_s"]),
        elapsed_h=n4(rec["elapsed_s"] / 3600.0),
        ms_per_step=n4(run["ms_per_step"]),
        device_memory_mib=n4(rec.get("device_memory_mib", 0.0)),
        full_025_saved=bool((run_dir / "full_025.state").exists() or (run_dir / "full.state_0000036670.bin").exists()),
        full_030_saved=bool((run_dir / "full.state").exists() or (run_dir / "full.state_0000043999.bin").exists()),
        torque_nm=n4(run["torque_nm"]),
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
        excluded_particles=rem,
        excluded_pct=n4(100.0 * rem_share),
        collected_particles=col,
        removed_over_collected=n4(rem / col) if col > 0 else None,
        m1_084_rc=m84.returncode,
        m1_084_output=(m84.stdout + m84.stderr).strip(),
        guard=grd,
        splash_met=met_splash,
        splash_required_missed=splash_required_missed,
        guard_missed=guard_missed,
        all_required_pass=bool(not splash_required_missed and not guard_missed),
    )


def main():
    summary = {"item": "M1-100", "stage1": {}, "stage2": {}, "stage3_gate": {}, "stage3": {}}

    # Stage 1
    if (raw / "still_sym/cli.json").exists():
        summary["stage1"]["still_sym"] = analyse_still(raw / "still_sym/cli.json", raw / "still_sym/count.csv")
    if (raw / "ring_2mm_sym/r.json").exists():
        summary["stage1"]["ring_2mm_sym"] = analyse_ring(raw / "ring_2mm_sym/r.json")

    # Stage 2
    for name in ("jet_map_sym", "jet_guard_sym"):
        if (raw / name / "r.json").exists():
            summary["stage2"][name] = analyse_jet(raw / name)

    # Stored baselines
    m87 = load(here.parent / "M1-087/summary.json")
    m94 = load(here.parent / "M1-094/summary.json")
    m97 = load(here.parent / "M1-097/summary.json")
    m99 = load(here.parent / "M1-099/summary.json")
    summary["baselines"] = {
        "m1087_jet_guard": {
            "wall_force": m87["jet"]["map and guard"]["wall"]["wall_force"]["mean"],
            "wall_force_hr": m87["jet"]["map and guard"]["wall"]["wall_force"]["half_range"],
            "behind_map_max": m87["jet"]["map"]["count"]["most_at_once"],
            "guard_by_window": m94["jet"]["map and guard (M1-087)"]["guard"]["by_window"],
        },
        "m1094_jet_guard": {
            "wall_force": m94["jet"]["map, guard, tangent shift"]["wall"]["wall_force"]["mean"],
            "wall_force_hr": m94["jet"]["map, guard, tangent shift"]["wall"]["wall_force"]["half_range"],
            "behind_map_max": m94["jet"]["map, tangent shift"]["count"]["most_any_step"],
            "guard_by_window": m94["jet"]["map, guard, tangent shift"]["guard"]["by_window"],
        },
        "m1099_jet_guard": {
            "wall_force": m99["stage2"]["jet_guard_both"]["wall_force"]["mean"],
            "wall_force_hr": m99["stage2"]["jet_guard_both"]["wall_force"]["half_range"],
        },
        "m1081_2mm": {
            "torque_nm": m97["baseline_m1_081_2mm"]["torque_nm"],
            "at_window_mL": m97["baseline_m1_081_2mm"]["at_window_mL"],
            "clumps_mean_pct": n4(100.0 * m97["baseline_m1_081_2mm"]["clumps_near_the_disk"]["mean"]),
            "clumps_last_pct": n4(100.0 * m97["baseline_m1_081_2mm"]["clumps_near_the_disk"]["last"]),
            "dipped_rim_mean_pct": n4(100.0 * m97["baseline_m1_081_2mm"]["parts"]["mean"]["rim_dipped"]),
            "dipped_rim_last_pct": n4(100.0 * m97["baseline_m1_081_2mm"]["parts"]["last"]["rim_dipped"]),
            "bath": m97["baseline_m1_081_2mm"]["bath"],
            "in_walls_legacy_dp": {k: n4(v["deepest_spacings"]) for k, v in m97["baseline_m1_081_2mm"]["in_walls"].items()},
            "excluded_pct": m97["baseline_m1_081_2mm"]["removed_and_collected"]["removed_percent"],
        },
        "m1097_2mm": {
            "torque_nm": m97["run_2mm"]["torque_nm"],
            "at_window_mL": m97["run_2mm"]["at_window_mL"],
            "clumps_mean_pct": n4(100.0 * m97["run_2mm"]["clumps_near_the_disk"]["mean"]),
            "clumps_last_pct": n4(100.0 * m97["run_2mm"]["clumps_near_the_disk"]["last"]),
            "dipped_rim_mean_pct": n4(100.0 * m97["run_2mm"]["parts"]["mean"]["rim_dipped"]),
            "dipped_rim_last_pct": n4(100.0 * m97["run_2mm"]["parts"]["last"]["rim_dipped"]),
            "bath": m97["run_2mm"]["bath"],
            "in_walls_legacy_dp": {k: n4(v["deepest_spacings"]) for k, v in m97["run_2mm"]["in_walls"].items()},
            "solid_wall_max_dp": 0.298,
            "excluded_pct": m97["run_2mm"]["removed_and_collected"]["removed_percent"],
            "guard_uses_per_step_pct": m97["run_2mm"]["guard"]["uses_per_step_percent"],
            "guard_ever_put_back_pct": m97["run_2mm"]["guard"]["ever_put_back_percent"],
            "guard_impulse_pct": m97["run_2mm"]["guard"]["impulse_percent"],
            "guard_growth_vs_whole": m97["run_2mm"]["guard"]["growth_ratio"],
            "guard_by_50ms_pct": [n4(100.0 * w["share_of_liquid_per_step"]) for w in m97["run_2mm"]["guard"]["by_50ms"]],
        },
    }

    # Stage 3 gate evaluation
    s1_still_ok = bool(summary["stage1"].get("still_sym", {}).get("pass", False))
    s1_ring_ok = bool(summary["stage1"].get("ring_2mm_sym", {}).get("pass", False))
    s2_keys = [k for k in ("jet_map_sym", "jet_guard_sym") if k in summary["stage2"]]
    s2_force_ok = len(s2_keys) == 2 and all(summary["stage2"][k]["wall_force_in_1.00_pm_0.05"] for k in s2_keys)
    s2_clumps_ok = len(s2_keys) == 2 and all(summary["stage2"][k]["clumps_le_5pct"] for k in s2_keys)
    reasons = []
    if not s1_still_ok:
        reasons.append("Stage 1 still_sym failed or missing")
    if not s1_ring_ok:
        reasons.append("Stage 1 ring_2mm_sym failed or missing")
    if not s2_force_ok:
        reasons.append("Stage 2 jet wall force outside 1.00 +- 0.05 or missing")
    if not s2_clumps_ok:
        reasons.append("Stage 2 jet clumps > 5 % or missing")
    summary["stage3_gate"] = {
        "stage1_still_ok": s1_still_ok,
        "stage1_ring_ok": s1_ring_ok,
        "stage2_jet_force_ok": s2_force_ok,
        "stage2_jet_clumps_ok": s2_clumps_ok,
        "run_stage3": bool(s1_still_ok and s1_ring_ok and s2_force_ok and s2_clumps_ok),
        "reasons": reasons,
    }

    # Stage 3
    for name in ("splash_2mm_sym", "splash_2mm_combined"):
        if (raw / name / "record.json").exists():
            summary["stage3"][name] = analyse_splash_2mm(name)

    # Total device time
    tot_s = 0.0
    for k in ("still_sym", "ring_2mm_sym"):
        tot_s += float(summary["stage1"].get(k, {}).get("wall_time_s") or 0.0)
    for k in ("jet_map_sym", "jet_guard_sym"):
        tot_s += float(summary["stage2"].get(k, {}).get("wall_time_s") or 0.0)
    for k in ("splash_2mm_sym", "splash_2mm_combined"):
        tot_s += float(summary["stage3"].get(k, {}).get("elapsed_s") or 0.0)
    summary["device_time_h"] = n4(tot_s / 3600.0)

    # Write summary.json
    (here / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    # Write raw_sha256.txt (deterministic sorted list, excluding build dirs bin/, tools87/, watch100/)
    lines = []
    for p in sorted(raw.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(raw).as_posix()
        if rel.startswith(("bin/", "tools87/", "watch100/")):
            continue
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {rel}")
    (here / "raw_sha256.txt").write_text("\n".join(lines) + "\n")

    # --- Plot results.png (deterministic metadata) ---
    has_s3 = "splash_2mm_sym" in summary["stage3"] and "splash_2mm_combined" in summary["stage3"]
    if has_s3:
        fig, axes = plt.subplots(2, 2, figsize=(12.0, 8.6), dpi=150)

        # Panel (a): Stage 2 Flat-plate jet wall force vs 1.00 +- 0.05
        ax = axes[0, 0]
        jlabels = ["M1-087\n(full)", "M1-094\n(1-sided)", "M1-099\n(sym+damp)", "M1-100\nno guard", "M1-100\nwith guard"]
        jmeans = [
            summary["baselines"]["m1087_jet_guard"]["wall_force"],
            summary["baselines"]["m1094_jet_guard"]["wall_force"],
            summary["baselines"]["m1099_jet_guard"]["wall_force"],
            summary["stage2"]["jet_map_sym"]["wall_force"]["mean"],
            summary["stage2"]["jet_guard_sym"]["wall_force"]["mean"],
        ]
        jhrs = [
            summary["baselines"]["m1087_jet_guard"]["wall_force_hr"],
            summary["baselines"]["m1094_jet_guard"]["wall_force_hr"],
            summary["baselines"]["m1099_jet_guard"]["wall_force_hr"],
            summary["stage2"]["jet_map_sym"]["wall_force"]["half_range"],
            summary["stage2"]["jet_guard_sym"]["wall_force"]["half_range"],
        ]
        ax.axhspan(0.95, 1.05, color="#d4f4dd", alpha=0.7, label="Target 1.00 +- 0.05")
        ax.axhline(1.00, color="#2ca02c", linestyle=":", linewidth=1)
        ax.errorbar(np.arange(len(jlabels)), jmeans, yerr=jhrs, fmt="o", capsize=5, color="#1f77b4", markersize=7, linewidth=1.6)
        for i, (m, hr) in enumerate(zip(jmeans, jhrs)):
            ax.text(i, m + hr + 0.008, f"{m:.3f}", ha="center", va="bottom", fontsize=8)
        ax.set_xticks(np.arange(len(jlabels)))
        ax.set_xticklabels(jlabels, fontsize=8.5)
        ax.set_ylim(0.73, 1.12)
        ax.set_ylabel("Wall force / jet momentum flux")
        ax.set_title("(a) Stage 2 flat-plate jet (0.96 s): wall force")
        ax.legend(fontsize=8, loc="lower left")
        ax.grid(axis="y", alpha=0.3)

        # Panel (b): Stage 3 2 mm splash guard uses/step by 50 ms window
        ax = axes[0, 1]
        t_win = [0.025, 0.075, 0.125, 0.175, 0.225, 0.275]
        s_sym = summary["stage3"]["splash_2mm_sym"]
        s_comb = summary["stage3"]["splash_2mm_combined"]
        ax.plot(t_win, summary["baselines"]["m1097_2mm"]["guard_by_50ms_pct"], "o--", color="#7f7f7f", label="M1-097 (full shift)")
        ax.plot(t_win, [w["share_pct"] for w in s_sym["guard"]["by_50ms"]], "s-", color="#1f77b4", linewidth=2, label="M1-100 sym alone")
        ax.plot(t_win, [w["share_pct"] for w in s_comb["guard"]["by_50ms"]], "^-", color="#2ca02c", linewidth=2, label="M1-100 combined")
        ax.axhline(0.10, color="red", linestyle="--", linewidth=1, label="Limit 0.10 %/step")
        ax.set_xlabel("Time [s]")
        ax.set_ylabel("Guard uses per step [% of liquid]")
        ax.set_title("(b) Stage 3 2 mm splash: guard uses/step by 50 ms")
        ax.legend(fontsize=8, loc="upper left")
        ax.grid(alpha=0.3)

        # Panel (c): Stage 3 2 mm splash guard ever-put-back & torque
        ax = axes[1, 0]
        slabels = ["M1-081\n(wall part.)", "M1-097\n(full shift)", "M1-100\nsym alone", "M1-100\ncombined"]
        ever_vals = [
            0.0,
            summary["baselines"]["m1097_2mm"]["guard_ever_put_back_pct"],
            s_sym["guard"]["ever_put_back_pct"],
            s_comb["guard"]["ever_put_back_pct"],
        ]
        torq_vals = [
            summary["baselines"]["m1081_2mm"]["torque_nm"],
            summary["baselines"]["m1097_2mm"]["torque_nm"],
            s_sym["torque_nm"],
            s_comb["torque_nm"],
        ]
        x = np.arange(len(slabels))
        wb = 0.36
        b1 = ax.bar(x - wb / 2, ever_vals, wb, color="#d62728", alpha=0.85, edgecolor="black", linewidth=0.6, label="Ever put back [%]")
        ax.axhline(1.0, color="#d62728", linestyle="--", linewidth=1, label="Ever limit (1.0 %)")
        ax.set_ylabel("Distinct particles ever put back [%]", color="#d62728")
        ax.set_ylim(0, max(2.2, max(ever_vals) * 1.25))
        ax.set_xticks(x)
        ax.set_xticklabels(slabels, fontsize=8.5)
        ax.set_title("(c) Stage 3 2 mm splash: guard ever put back & torque")
        ax2 = ax.twinx()
        b2 = ax2.bar(x + wb / 2, torq_vals, wb, color="#1f77b4", alpha=0.85, edgecolor="black", linewidth=0.6, label="Torque [N m]")
        ax2.axhline(0.10, color="#1f77b4", linestyle=":", linewidth=1.1, label="Torque limit (0.10)")
        ax2.set_ylabel("Mean disk torque >= 0.10 s [N m]", color="#1f77b4")
        ax2.set_ylim(0, 0.25)
        for i, (r, v) in enumerate(zip(b1, ever_vals)):
            txt = "n/a" if i == 0 else f"{v:.3f}%"
            ax.text(r.get_x() + r.get_width() / 2, v + 0.04, txt, ha="center", va="bottom", fontsize=7.5, color="#d62728")
        for r, v in zip(b2, torq_vals):
            ax2.text(r.get_x() + r.get_width() / 2, v + 0.005, f"{v:.3f}", ha="center", va="bottom", fontsize=7.5, color="#1f77b4")
        ax.legend(loc="upper left", fontsize=7.5)
        ax.grid(axis="y", alpha=0.3)

        # Panel (d): Stage 3 2 mm splash bath spread & bath false pressure scatter
        ax = axes[1, 1]
        spread_vals = [
            100.0 * summary["baselines"]["m1081_2mm"]["bath"]["spread_worst"],
            100.0 * summary["baselines"]["m1097_2mm"]["bath"]["spread_worst"],
            100.0 * s_sym["bath"]["spread_worst"],
            100.0 * s_comb["bath"]["spread_worst"],
        ]
        pscat_vals = [
            summary["baselines"]["m1081_2mm"]["bath"]["false_scatter_pa"],
            summary["baselines"]["m1097_2mm"]["bath"]["false_scatter_pa"],
            s_sym["bath"]["false_scatter_pa"],
            s_comb["bath"]["false_scatter_pa"],
        ]
        b1 = ax.bar(x - wb / 2, spread_vals, wb, color="#ff7f0e", alpha=0.85, edgecolor="black", linewidth=0.6, label="Bath spread [%]")
        ax.axhline(2.0, color="#ff7f0e", linestyle="--", linewidth=1, label="Spread limit (2.0 %)")
        ax.set_ylabel("Worst bath spread >= 0.10 s [%]", color="#ff7f0e")
        ax.set_ylim(0, max(2.4, max(spread_vals) * 1.25))
        ax.set_xticks(x)
        ax.set_xticklabels(slabels, fontsize=8.5)
        ax.set_title("(d) Stage 3 2 mm splash: bath spread & false pressure scatter")
        ax2 = ax.twinx()
        b2 = ax2.bar(x + wb / 2, pscat_vals, wb, color="#2ca02c", alpha=0.8, edgecolor="black", linewidth=0.6, label="Pressure scatter [Pa]")
        ax2.set_ylabel("Bath false pressure scatter [Pa]", color="#2ca02c")
        ax2.set_ylim(0, max(200.0, max(pscat_vals) * 1.25))
        for r, v in zip(b1, spread_vals):
            ax.text(r.get_x() + r.get_width() / 2, v + 0.04, f"{v:.2f}%", ha="center", va="bottom", fontsize=7.5, color="#cc5500")
        for r, v in zip(b2, pscat_vals):
            ax2.text(r.get_x() + r.get_width() / 2, v + 3.0, f"{v:.1f}", ha="center", va="bottom", fontsize=7.5, color="#2ca02c")
        ax.legend(loc="upper right", fontsize=7.5)
        ax.grid(axis="y", alpha=0.3)

        fig.suptitle("M1-100: Symmetric wall-tangent shifting alone (jet + 2 mm splash, isolated & combined with bath-spread cures)", fontsize=11.5, fontweight="bold")
        fig.tight_layout(rect=[0, 0, 1, 0.96])
    else:
        fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.4), dpi=150)
        ax = axes[0]
        jlabels = ["M1-087", "M1-094", "M1-099", "M1-100\nno guard", "M1-100\nwith guard"]
        jmeans = [
            summary["baselines"]["m1087_jet_guard"]["wall_force"],
            summary["baselines"]["m1094_jet_guard"]["wall_force"],
            summary["baselines"]["m1099_jet_guard"]["wall_force"],
            summary["stage2"].get("jet_map_sym", {}).get("wall_force", {}).get("mean", np.nan),
            summary["stage2"].get("jet_guard_sym", {}).get("wall_force", {}).get("mean", np.nan),
        ]
        jhrs = [
            summary["baselines"]["m1087_jet_guard"]["wall_force_hr"],
            summary["baselines"]["m1094_jet_guard"]["wall_force_hr"],
            summary["baselines"]["m1099_jet_guard"]["wall_force_hr"],
            summary["stage2"].get("jet_map_sym", {}).get("wall_force", {}).get("half_range", 0.0),
            summary["stage2"].get("jet_guard_sym", {}).get("wall_force", {}).get("half_range", 0.0),
        ]
        ax.axhspan(0.95, 1.05, color="#d4f4dd", alpha=0.7, label="Target 1.00 +- 0.05")
        ax.errorbar(np.arange(len(jlabels)), jmeans, yerr=jhrs, fmt="o", capsize=5, color="#1f77b4")
        ax.set_xticks(np.arange(len(jlabels)))
        ax.set_xticklabels(jlabels)
        ax.set_ylabel("Wall force / jet momentum flux")
        ax.set_title("(a) Flat-plate jet (0.96 s): wall force")
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)

        ax = axes[1]
        win_keys = list(summary["baselines"]["m1087_jet_guard"]["guard_by_window"].keys())
        t_mid = [0.5 * (float(k.split("-")[0]) + float(k.split("-")[1])) for k in win_keys]
        ax.plot(t_mid, [summary["baselines"]["m1087_jet_guard"]["guard_by_window"][k] for k in win_keys], "o-", color="#7f7f7f", label="M1-087")
        ax.plot(t_mid, [summary["baselines"]["m1094_jet_guard"]["guard_by_window"][k] for k in win_keys], "s--", color="#ff7f0e", label="M1-094")
        if "jet_guard_sym" in summary["stage2"] and summary["stage2"]["jet_guard_sym"]["guard"]:
            w100 = summary["stage2"]["jet_guard_sym"]["guard"]["by_window_pct"]
            ax.plot(t_mid, [w100[k] for k in win_keys], "^-", color="#1f77b4", linewidth=2, label="M1-100 sym")
        ax.axhline(0.1, color="red", linestyle="--", linewidth=1, label="Limit 0.1 %/step")
        ax.set_xlabel("Time [s]")
        ax.set_ylabel("Guard uses per step [%]")
        ax.set_title("(b) Flat-plate jet: guard uses/step")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.3)
        fig.suptitle("M1-100: Stage 1 & Stage 2 validation (shift_wall_tangent_symmetric alone)", fontsize=11.5, fontweight="bold")
        fig.tight_layout(rect=[0, 0, 1, 0.94])

    fig.savefig(here / "results.png", dpi=150, metadata={"Software": "", "Creation Time": ""})
    plt.close(fig)
    print("Wrote summary.json, raw_sha256.txt, and results.png")
    print("Stage 3 gate:", json.dumps(summary["stage3_gate"], indent=2))


if __name__ == "__main__":
    main()
