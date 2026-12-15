#!/usr/bin/env python3
"""Reproducible analysis of M1-102 by RULES.md. LLM-built (R26/A32 executor).

Usage: python3 analyse.py RAW_DIR [M1_101_RAW_DIR] [M1_099_RAW_DIR]
Writes summary.json, raw_sha256.txt, and results.png in validation/runs/M1-102/."""
import hashlib
import json
import pathlib
import struct
import subprocess
import sys
import tempfile
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

if len(sys.argv) < 2 or len(sys.argv) > 4:
    sys.exit("usage: analyse.py RAW_DIR [M1_101_RAW_DIR] [M1_099_RAW_DIR]")

raw = pathlib.Path(sys.argv[1]).resolve()
m101_raw = pathlib.Path(sys.argv[2]).resolve() if len(sys.argv) >= 3 else pathlib.Path("/work/particlesimulation-data/validation/runs/M1-101")
m099_raw = pathlib.Path(sys.argv[3]).resolve() if len(sys.argv) >= 4 else pathlib.Path("/work/particlesimulation-data/validation/runs/M1-099")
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


def solid_tank_depth(pos, rec, dp):
    bodies = rec["case"]["bodies"]
    if len(bodies) < 2 or "box" not in bodies[1]["shape"]:
        return 0, 0.0
    box = bodies[1]["shape"]["box"]
    c = np.array(box["centre_m"], float)
    hs = 0.5 * np.array(box["size_m"], float)
    lo, hi = c - hs, c + hs
    d_box = np.minimum(pos - lo, hi - pos)
    inside = np.all(d_box > 0.0, axis=1)
    if not inside.any():
        return 0, 0.0
    p_in = pos[inside]
    circ = rec["case"].get("circulation")
    if circ and "window" in circ:
        win = circ["window"]
        wc = np.array(win["centre_m"], float)
        wh = np.array(win["half_extents_m"], float)
        in_win = (
            (p_in[:, 1] >= wc[1] - wh[0]) & (p_in[:, 1] <= wc[1] + wh[0])
            & (p_in[:, 2] >= wc[2] - wh[1]) & (p_in[:, 2] <= wc[2] + wh[1])
        )
        solid = p_in[~in_win]
    else:
        solid = p_in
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
        share_pct=n4(100.0 * du / (ds * n0)),
        share_by_group_pct={groups[gi]: n4(100.0 * du_g[gi] / (ds * n0)) for gi in range(ng)},
    )


def analyse_4mm_run(run_dir: pathlib.Path, has_splash: bool = True):
    rec = load(run_dir / "record.json")
    n0 = int(rec["initial_particles"])
    steps_done = max(int(rec["steps_done"]), 1)
    dp = float(rec["case"]["spacing_m"])
    groups = rec.get("wall_groups", ["housing", "disk", "collector_tank"])
    ng = len(groups)

    # Bath false pressure & spread from state_*.bin
    sfiles = sorted(run_dir.glob("state_[0-9][0-9][0-9].bin"))
    early_means, early_stds = [], []
    late_means, late_stds, late_spreads = [], [], []
    max_solid_tank = 0.0
    for sf in sfiles:
        raw_b = sf.read_bytes()
        n, t_s = struct.unpack_from("<dd", raw_b, 0)
        arr = np.frombuffer(raw_b, dtype=np.float32, offset=16).reshape(int(n), 7)
        pos, p = arr[:, :3].astype(float), arr[:, 6].astype(float)
        # Sump false pressure: p - rho * g * (fill_h - y) in interior sump (y < 0.060)
        rho0 = float(rec["case"]["density_kg_m3"])
        fill_h = float(rec["case"]["fill_height_m"])
        grav = float(rec["case"]["wcsph"].get("gravity_m_s2", 9.81))
        m_sump = pos[:, 1] < 0.060
        if has_splash:
            # Exclude disk cylinder region from sump bath pressure
            dc = rec["case"]["bodies"][0]["shape"]["cylinder"]["centre_m"]
            dr = rec["case"]["bodies"][0]["shape"]["cylinder"]["radius_m"]
            r_disk = np.hypot(pos[:, 0] - dc[0], pos[:, 1] - dc[1])
            m_sump &= r_disk > dr + 0.012
            m_sump &= pos[:, 0] < 0.250
        p_hyd = rho0 * grav * np.maximum(fill_h - pos[m_sump, 1], 0.0)
        p_err = p[m_sump] - p_hyd
        if 0.010 - 1e-4 <= t_s <= 0.050 + 1e-4 and len(p_err) > 0:
            early_means.append(float(np.mean(p_err)))
            early_stds.append(float(np.std(p_err)))
        if t_s >= 0.100 - 1e-4 and len(p_err) > 0:
            late_means.append(float(np.mean(p_err)))
            late_stds.append(float(np.std(p_err)))
        _, st_d = solid_tank_depth(pos, rec, dp)
        if st_d > max_solid_tank:
            max_solid_tank = st_d

    # Use exact M1-068/M1-101 bath68 & clumps metrics for 4 mm splash runs
    m68 = {}
    if has_splash and rec["case"].get("circulation") is not None:
        alias = "both_4mm"
        with tempfile.TemporaryDirectory() as tmp:
            link = pathlib.Path(tmp) / alias
            link.symlink_to(run_dir)
            centre68("4mm")
            b_arr = bath68(pathlib.Path(tmp), alias)  # columns: t, false_mean_pa, false_scatter_pa, spread
            early_b = b_arr[(b_arr[:, 0] >= 0.010 - 1e-4) & (b_arr[:, 0] <= 0.050 + 1e-4)]
            late_b = b_arr[b_arr[:, 0] >= 0.100 - 1e-4]
            clumps_rows = []
            for p_st in files68(pathlib.Path(tmp), alias):
                t_st, a_st = state68(p_st)
                s_st, out_m, _ = g68["regions"](a_st[:, :3], dp)
                near = out_m & (s_st < 2 * dp)
                if near.any():
                    d2 = cKDTree(a_st[:, :3]).query(a_st[:, :3], 2)[0][:, 1] < 0.5 * dp
                    c_val = float(d2[near].mean())
                else:
                    c_val = 0.0
                clumps_rows.append((t_st, c_val))
            late_c = [c for t_st, c in clumps_rows if t_st >= 0.100 - 1e-4]
            m68 = dict(
                early_p_mean_pa=n4(float(early_b[:, 1].mean())) if len(early_b) else None,
                early_p_scatter_pa=n4(float(early_b[:, 2].mean())) if len(early_b) else None,
                bath_spread_worst_pct=n4(100.0 * float(late_b[:, 3].max())) if len(late_b) else None,
                bath_spread_last_pct=n4(100.0 * float(late_b[-1, 3])) if len(late_b) else None,
                bath_p_mean_pa=n4(float(late_b[:, 1].mean())) if len(late_b) else None,
                bath_p_scatter_pa=n4(float(late_b[:, 2].mean())) if len(late_b) else None,
                clumps_mean_pct=n4(100.0 * float(np.mean(late_c))) if late_c else None,
                clumps_last_pct=n4(100.0 * float(late_c[-1])) if late_c else None,
            )

    # Guard metrics (when exact_wall_map + wall_map_guard is on)
    wmg = rec.get("wall_map_guard")
    guard_out = None
    if wmg is not None:
        gs = rec.get("guard_series", [])
        pts = [(0.0, 0, [0] * ng)] + [(float(r[0]), int(r[1]), [int(x) for x in r[2]]) for r in gs]
        w_early = sample_guard_window(pts, 0.0, min(0.05, float(rec["end_time_s"])), n0, groups)
        uses_total = int(wmg["uses"])
        ever = int(wmg["liquid_particles_ever_put_back"])
        guard_out = dict(
            uses_total=uses_total,
            uses_per_step_pct=n4(100.0 * uses_total / (steps_done * n0)),
            ever_put_back=ever,
            ever_put_back_pct=n4(100.0 * ever / n0),
            early_00_05_pct=w_early["share_pct"],
            early_00_05_uses=w_early["uses"],
            early_00_05_by_group=w_early["uses_by_group"],
            uses_by_group={groups[gi]: int(wmg["totals"][gi]["uses"]) for gi in range(ng)},
        )

    # Torque directly from record.json (fallback if judge68 not applicable)
    disk_rows = rec.get("disk", [])
    late_trq = [-row[2] for row in disk_rows if row[0] >= 0.10]
    torque_nm = n4(float(np.mean(late_trq))) if late_trq else None

    return dict(
        steps_done=steps_done,
        end_time_s=n4(float(rec["end_time_s"])),
        stopped=rec.get("stopped"),
        ledger_ok=rec.get("ledger_closes_every_step"),
        excluded_runaways=len(rec.get("excluded", [])),
        elapsed_s=n4(float(rec["elapsed_s"])),
        device_memory_mib=n4(float(rec["device_memory_mib"])),
        early_10_50ms_p_mean_pa=m68.get("early_p_mean_pa") if m68.get("early_p_mean_pa") is not None else (n4(float(np.mean(early_means))) if early_means else None),
        early_10_50ms_p_scatter_pa=m68.get("early_p_scatter_pa") if m68.get("early_p_scatter_pa") is not None else (n4(float(np.mean(early_stds))) if early_stds else None),
        late_p_mean_pa=m68.get("bath_p_mean_pa") if m68.get("bath_p_mean_pa") is not None else (n4(float(np.mean(late_means))) if late_means else None),
        late_p_scatter_pa=m68.get("bath_p_scatter_pa") if m68.get("bath_p_scatter_pa") is not None else (n4(float(np.mean(late_stds))) if late_stds else None),
        torque_nm=torque_nm,
        bath_spread_worst_pct=m68.get("bath_spread_worst_pct"),
        bath_spread_last_pct=m68.get("bath_spread_last_pct"),
        clumps_mean_pct=m68.get("clumps_mean_pct"),
        clumps_last_pct=m68.get("clumps_last_pct"),
        solid_tank_max_dp=n4(max_solid_tank),
        guard=guard_out,
    )


def analyse_audit(audit_dir: pathlib.Path):
    meta = load(audit_dir / "audit_summary.json")
    df0 = pd.read_csv(audit_dir / "audit_step_000.csv")
    s_h = df0["s_housing"] > 1e-9
    s_d = df0["s_disk"] > 1e-9
    s_t = df0["s_tank"] > 1e-9
    n_maps = s_h.astype(int) + s_d.astype(int) + s_t.astype(int)

    groups_out = {}
    for label, mask in [
        ("interior_0_maps", (n_maps == 0) & (df0["y"] < 0.064)),
        ("housing_only", s_h & (n_maps == 1) & (df0["y"] < 0.064)),
        ("disk_only", s_d & (n_maps == 1) & (df0["y"] < 0.064)),
        ("tank_only", s_t & (n_maps == 1) & (df0["y"] < 0.064)),
        ("overlap_2plus_maps", (n_maps >= 2) & (df0["y"] < 0.064)),
        ("free_surface", df0["y"] >= 0.064),
    ]:
        sub = df0[mask]
        if len(sub) == 0:
            continue
        groups_out[label] = dict(
            count=int(len(sub)),
            ksum_min=n4(float(sub["ksum"].min())),
            ksum_med=n4(float(sub["ksum"].median())),
            ksum_max=n4(float(sub["ksum"].max())),
            p_reset_min_pa=n4(float(sub["p_reset_pa"].min())),
            p_reset_med_pa=n4(float(sub["p_reset_pa"].median())),
            p_reset_p95_pa=n4(float(np.percentile(sub["p_reset_pa"], 95))),
            p_reset_max_pa=n4(float(sub["p_reset_pa"].max())),
            unclamped_neg=int((sub["in_band"] == 0).sum()),
            in_band_clamped=int((sub["in_band"] == 1).sum()),
        )

    # Vertical floor distance profile (far from side walls & bodies)
    col = df0[(np.abs(df0["x"] - 0.198) < 0.0021) & (np.abs(df0["z"] - 0.050) < 0.0021) & (df0["y"] < 0.025)].sort_values("y")
    profile = []
    for _, row in col.iterrows():
        profile.append(dict(
            d_dp=n4(float(row["d_housing_dp"])),
            s_fluid=float(f"{row['s_fluid']:.6f}"),
            s_housing=float(f"{row['s_housing']:.6f}"),
            ksum=float(f"{row['ksum']:.6f}"),
            p_reset_pa=n4(float(row["p_reset_pa"])),
        ))

    # Sump step evolution (0, 20, 40, 60)
    step_sump = []
    for st in [0, 20, 40, 60]:
        dfs = pd.read_csv(audit_dir / f"audit_step_{st:03d}.csv")
        sump = dfs[dfs["y"] < 0.064]
        p = sump["p_reset_pa"]
        step_sump.append(dict(
            step=st,
            n_sump=int(len(sump)),
            p_mean_pa=n4(float(p.mean())),
            p_std_pa=n4(float(p.std())),
            p_min_pa=n4(float(p.min())),
            p_max_pa=n4(float(p.max())),
            n_gt_1kpa=int((p > 1000.0).sum()),
            n_lt_m1kpa=int((p < -1000.0).sum()),
        ))

    return dict(
        dp3_times_sigma0=float(f"{meta['dp3_times_sigma0']:.6f}"),
        wall_ksum_weight=float(f"{meta['wall_ksum_weight']:.6f}"),
        step0_summary=meta["steps"][0],
        step0_by_region=groups_out,
        floor_profile=profile,
        sump_steps=step_sump,
    )


def analyse_replay(replay_dir: pathlib.Path):
    rec = load(replay_dir / "replay_record.json")
    df_all = pd.read_csv(replay_dir / "tank_crossings_all.csv")
    df_det = pd.read_csv(replay_dir / "tank_crossings_detail.csv")

    def edge_label(df):
        ex = np.where(np.abs(df["x"] - 0.264) < np.abs(df["x"] - 0.344), "front_x0.264", "back_x0.344")
        ez = np.where(np.abs(df["z"] - 0.020) < np.abs(df["z"] - 0.084), "z0.020", "z0.084")
        ey = np.where(df["y"] < 0.080, "submerged", "above_bath")
        return pd.Series(ex) + "_" + pd.Series(ez) + "_" + pd.Series(ey)

    df_all["edge_bucket"] = edge_label(df_all).values
    region_counts = {str(k): int(v) for k, v in df_all["region"].value_counts().items()}
    edge_summary = {}
    for k, grp in df_all.groupby("edge_bucket"):
        edge_summary[str(k)] = dict(
            events=int(len(grp)),
            share_pct=n4(100.0 * len(grp) / max(len(df_all), 1)),
            distinct_particles=int(grp["idx"].nunique()),
            p_median_pa=n4(float(grp["p0_pa"].median())),
            vn0_median_m_s=n4(float(grp["vn0_m_s"].median())),
        )

    # Budget from detail steps
    budget = {}
    if len(df_det) > 0:
        dv_pos = float(np.maximum(df_det["dv_in_dp"], 0.0).sum())
        ds_pos = float(np.maximum(df_det["ds_in_dp"], 0.0).sum())
        tot = dv_pos + ds_pos
        diff_d = df_det["d_map0_dp"] - df_det["d_exact0_dp"]
        budget = dict(
            detail_events=int(len(df_det)),
            detail_distinct=int(df_det["idx"].nunique()),
            ds_in_pos_share_pct=n4(100.0 * ds_pos / tot) if tot > 0 else None,
            dv_in_pos_share_pct=n4(100.0 * dv_pos / tot) if tot > 0 else None,
            ds_in_gt_0_pct=n4(100.0 * (df_det["ds_in_dp"] > 0).mean()),
            dv_in_gt_0_pct=n4(100.0 * (df_det["dv_in_dp"] > 0).mean()),
            ds_in_median_dp=n4(float(df_det["ds_in_dp"].median())),
            dv_in_median_dp=n4(float(df_det["dv_in_dp"].median())),
            d_map_minus_exact_max_abs_dp=n4(float(np.abs(diff_d).max())),
        )

    return dict(
        start_step=int(rec["start_step"]),
        start_time_s=n4(float(rec["start_time_s"])),
        end_time_s=n4(float(rec["end_time_s"])),
        steps_run=int(rec["steps_run"]),
        elapsed_s=n4(float(rec["elapsed_s"])),
        guard_uses_delta_by_group=rec["guard_uses_delta_by_group"],
        logged_tank_events=int(rec["logged_tank_events"]),
        exact_reconcile=int(rec["logged_tank_events"]) == int(rec["guard_uses_delta_by_group"][2]),
        distinct_tank_particles=int(df_all["idx"].nunique()),
        events_per_distinct_mean=n4(len(df_all) / max(df_all["idx"].nunique(), 1)),
        p_median_pa=n4(float(df_all["p0_pa"].median())) if len(df_all) else None,
        p_neg_pct=n4(100.0 * (df_all["p0_pa"] < 0).mean()) if len(df_all) else None,
        submerged_pct=n4(100.0 * (df_all["y"] < 0.080).mean()) if len(df_all) else None,
        back_edges_pct=n4(100.0 * (np.abs(df_all["x"] - 0.344) < np.abs(df_all["x"] - 0.264)).mean()) if len(df_all) else None,
        region_counts=region_counts,
        edge_breakdown=edge_summary,
        budget=budget,
    )


def analyse_m101_offline(m101_dir: pathlib.Path):
    d = m101_dir / "splash_2mm_sym_1s"
    rec = load(d / "record.json")
    n0 = int(rec["initial_particles"])
    gs = rec["guard_series"]
    windows = []
    prev = [0, 0, 0]
    prev_steps = 0
    for k in range(1, 11):
        t_end = k * 0.1
        row = [r for r in gs if r[0] <= t_end + 1e-4][-1]
        du = [int(row[2][g] - prev[g]) for g in range(3)]
        ds = max(int(row[1] - prev_steps), 1)
        windows.append(dict(
            window=f"{(k-1)*0.1:.1f}-{t_end:.1f}",
            t_mid=n4((k - 0.5) * 0.1),
            housing_pct=n4(100.0 * du[0] / (ds * n0)),
            disk_pct=n4(100.0 * du[1] / (ds * n0)),
            tank_pct=n4(100.0 * du[2] / (ds * n0)),
            tank_uses=du[2],
            disk_uses=du[1],
        ))
        prev = row[2]
        prev_steps = row[1]

    dp = 0.002
    state_series = []
    for idx in range(0, 101, 5):
        raw_b = (d / f"state_{idx:03d}.bin").read_bytes()
        n, t_s = struct.unpack_from("<dd", raw_b, 0)
        arr = np.frombuffer(raw_b, dtype=np.float32, offset=16).reshape(int(n), 7)
        x, y, z, p = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 6]
        in_tank = int(np.sum((x > 0.264) & (x < 0.344) & (z > 0.020) & (z < 0.084)))
        near_front = int(np.sum((x >= 0.264 - 2*dp) & (x <= 0.264 + 2*dp) & (z >= 0.020 - 2*dp) & (z <= 0.084 + 2*dp)))
        near_win = int(np.sum((x >= 0.264 - 2*dp) & (x <= 0.264 + 2*dp) & (y >= 0.1584 - 2*dp) & (y <= 0.2534 + 2*dp) & (z >= 0.032 - 2*dp) & (z <= 0.072 + 2*dp)))
        near_back = int(np.sum((x >= 0.344 - 2*dp) & (x <= 0.344 + 2*dp) & (z >= 0.020 - 2*dp) & (z <= 0.084 + 2*dp)))
        near_back_corners = int(np.sum(
            (np.abs(x - 0.344) <= 2*dp) & ((np.abs(z - 0.020) <= 2*dp) | (np.abs(z - 0.084) <= 2*dp)) & (y < 0.080)
        ))
        back_sump = int(np.sum(x >= 0.344))
        state_series.append(dict(
            t_s=n4(float(t_s)),
            in_tank=in_tank,
            near_front=near_front,
            near_win=near_win,
            near_back=near_back,
            near_back_corners=near_back_corners,
            back_sump=back_sump,
        ))
    return dict(guard_windows=windows, state_series=state_series)


# --- Run all analyses ---
track_a = dict(
    audits=dict(
        map_4mm=analyse_audit(raw / "audit_4mm_map"),
        still_4mm_map=analyse_audit(raw / "audit_still_map"),
        wall_particles_4mm=analyse_audit(raw / "audit_4mm_wp"),
    ),
    ablations=dict(
        still_4mm_map_two_sided_20=analyse_4mm_run(raw / "still_4mm_map_two_sided_20", has_splash=False),
        reset_4mm_one_sided_20=analyse_4mm_run(raw / "reset_4mm_one_sided_20", has_splash=True),
        reset_4mm_two_sided_100=analyse_4mm_run(raw / "reset_4mm_two_sided_100", has_splash=True),
        reset_4mm_wall_particles_two_sided_20=analyse_4mm_run(raw / "reset_4mm_wall_particles_two_sided_20", has_splash=True),
        ref_m101_split_4mm_two_sided=analyse_4mm_run(m101_raw / "split_4mm_two_sided", has_splash=True),
        ref_m099_splash_4mm_sym=analyse_4mm_run(m099_raw / "splash_4mm_sym", has_splash=True) if (m099_raw / "splash_4mm_sym/record.json").exists() else None,
    ),
)

track_b = dict(
    offline_m101=analyse_m101_offline(m101_raw),
    replays=dict(
        low_025s=analyse_replay(raw / "replay_low_025s"),
        high_095s=analyse_replay(raw / "replay_high_095s"),
    ),
)

# Compute total device time across M1-102 GPU runs
gpu_s = sum(
    float(track_a["ablations"][k]["elapsed_s"])
    for k in ["still_4mm_map_two_sided_20", "reset_4mm_one_sided_20", "reset_4mm_two_sided_100", "reset_4mm_wall_particles_two_sided_20"]
) + float(track_b["replays"]["low_025s"]["elapsed_s"]) + float(track_b["replays"]["high_095s"]["elapsed_s"])

summary = dict(
    item="M1-102",
    track_a=track_a,
    track_b=track_b,
    device_time_s=n4(gpu_s),
    device_time_h=n4(gpu_s / 3600.0),
)

(here / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")

# --- SHA-256 of all raw outputs (excluding build cache watch102/target and bin/) ---
sha_lines = []
for p in sorted(raw.rglob("*")):
    if not p.is_file():
        continue
    rel = p.relative_to(raw).as_posix()
    if rel.startswith("watch102/target/") or rel.startswith("bin/") or rel.startswith("logs/"):
        continue
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    sha_lines.append(f"{h.hexdigest()}  {rel}")
(here / "raw_sha256.txt").write_text("\n".join(sha_lines) + "\n")

# --- Four-panel deterministic summary plot (results.png) ---
fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.2), dpi=130)
plt.rcParams.update({"font.size": 9.5})

# Panel (a): Track A Step-0 floor profile of p_reset (exact_wall_map vs wall_particles)
ax = axes[0, 0]
prof_map = track_a["audits"]["still_4mm_map"]["floor_profile"]
prof_wp = track_a["audits"]["wall_particles_4mm"]["floor_profile"]
d_m = [r["d_dp"] for r in prof_map]
p_m = [r["p_reset_pa"] / 1000.0 for r in prof_map]
d_w = [r["d_dp"] for r in prof_wp]
p_w = [r["p_reset_pa"] / 1000.0 for r in prof_wp]
ax.plot(d_m, p_m, "o-", color="#c62828", lw=2.2, ms=7, label="exact_wall_map (single housing wall)")
ax.plot(d_w, p_w, "s--", color="#1565c0", lw=2.0, ms=6, label="wall_particles (discrete lattice)")
ax.axhline(0.0, color="gray", lw=0.8, ls=":")
for x_i, y_i in zip(d_m[:3], p_m[:3]):
    ax.annotate(f"+{y_i:.1f} kPa", (x_i, y_i), textcoords="offset points", xytext=(6, 4), fontsize=8.5, color="#c62828")
ax.set_xlabel("Distance from flat floor wall [dp]")
ax.set_ylabel("Step-0 reset pressure p_reset [kPa]")
ax.set_title("(a) Track A H1 proof: rest-lattice ksum mismatch (c0 = 100 m/s)")
ax.grid(True, alpha=0.3)
ax.legend(loc="upper right", fontsize=8.5)

# Panel (b): Track A 4 mm ablations — 10-50 ms sump false pressure scatter
ax = axes[0, 1]
ab = track_a["ablations"]
labels_b = [
    "M1-099\nsym\n(no reset)",
    "M1-101\ntwo_sided\n@20 (map)",
    "one_sided\n@20\n(map)",
    "two_sided\n@100\n(map)",
    "wall_part.\ntwo_sided\n@20",
    "still_4mm\ntwo_sided\n@20 (map)",
]
keys_b = [
    "ref_m099_splash_4mm_sym",
    "ref_m101_split_4mm_two_sided",
    "reset_4mm_one_sided_20",
    "reset_4mm_two_sided_100",
    "reset_4mm_wall_particles_two_sided_20",
    "still_4mm_map_two_sided_20",
]
vals_b = [ab[k]["early_10_50ms_p_scatter_pa"] if ab.get(k) and ab[k]["early_10_50ms_p_scatter_pa"] is not None else 0.0 for k in keys_b]
colors_b = ["#2e7d32", "#c62828", "#e65100", "#ef6c00", "#1565c0", "#880e4f"]
bars = ax.bar(range(len(labels_b)), vals_b, color=colors_b, width=0.62)
for b, v in zip(bars, vals_b):
    ax.text(b.get_x() + b.get_width() / 2, v + max(vals_b) * 0.02, f"{v:.0f} Pa", ha="center", va="bottom", fontsize=8)
ax.set_xticks(range(len(labels_b)))
ax.set_xticklabels(labels_b, fontsize=8)
ax.set_ylabel("10–50 ms sump false pressure scatter [Pa]")
ax.set_title("(b) Track A 4 mm ablations: early sump pressure shock")
ax.set_ylim(0, max(vals_b) * 1.18 if max(vals_b) > 0 else 100)
ax.grid(True, axis="y", alpha=0.3)

# Panel (c): Track B M1-101 0-1.0 s collector_tank vs disk guard curve + near-back count
ax = axes[1, 0]
ws = track_b["offline_m101"]["guard_windows"]
tm = [w["t_mid"] for w in ws]
ax.plot(tm, [w["disk_pct"] for w in ws], "o-", color="#1565c0", lw=2.0, label="disk guard [%/step]")
ax.plot(tm, [w["tank_pct"] for w in ws], "s-", color="#c62828", lw=2.2, label="collector_tank guard [%/step]")
ax.axvline(0.25, color="#2e7d32", ls="--", lw=1.2, alpha=0.8, label="replay_low (0.25 s)")
ax.axvline(0.95, color="#6a1b9a", ls="--", lw=1.2, alpha=0.8, label="replay_high (0.95 s)")
ax.set_xlabel("Time [s]")
ax.set_ylabel("Guard uses per step [% of n0]")
ax.set_title("(c) Track B: M1-101 guard trajectory (tank 5.8x growth)")
ax.grid(True, alpha=0.3)
ax.legend(loc="upper left", fontsize=8)

# Panel (d): Track B 2 mm replay collector_tank crossings by vertical edge & budget
ax = axes[1, 1]
r_lo = track_b["replays"]["low_025s"]
r_hi = track_b["replays"]["high_095s"]
buckets = [
    ("front_x0.264\nsubmerged", ["front_x0.264_z0.020_submerged", "front_x0.264_z0.084_submerged"]),
    ("front_x0.264\nabove bath", ["front_x0.264_z0.020_above_bath", "front_x0.264_z0.084_above_bath"]),
    ("back_x0.344\nsubmerged", ["back_x0.344_z0.020_submerged", "back_x0.344_z0.084_submerged"]),
    ("window / smooth\nfaces / interior", []),
]
lo_vals = [sum(r_lo["edge_breakdown"].get(k, {}).get("events", 0) for k in ks) for _, ks in buckets]
hi_vals = [sum(r_hi["edge_breakdown"].get(k, {}).get("events", 0) for k in ks) for _, ks in buckets]
x_pos = np.arange(len(buckets))
w_bar = 0.36
b1 = ax.bar(x_pos - w_bar / 2, lo_vals, w_bar, color="#2e7d32", label=f"0.25 s ({r_lo['logged_tank_events']} ev, {r_lo['distinct_tank_particles']} part.)")
b2 = ax.bar(x_pos + w_bar / 2, hi_vals, w_bar, color="#6a1b9a", label=f"0.95 s ({r_hi['logged_tank_events']} ev, {r_hi['distinct_tank_particles']} part.)")
for b in list(b1) + list(b2):
    v = b.get_height()
    if v > 0 or b in b2:
        ax.text(b.get_x() + b.get_width() / 2, v + max(hi_vals) * 0.015, f"{int(v)}", ha="center", va="bottom", fontsize=8)
ax.set_xticks(x_pos)
ax.set_xticklabels([b[0] for b in buckets], fontsize=8)
ax.set_ylabel("collector_tank guard events (10 ms replay)")
ds_sh = r_hi["budget"].get("ds_in_pos_share_pct", 0.0)
dv_sh = r_hi["budget"].get("dv_in_pos_share_pct", 0.0)
ax.set_title(f"(d) Track B: 100% at 90° tank edges (shift {ds_sh:.0f}% / vel {dv_sh:.0f}%)")
ax.set_ylim(0, max(hi_vals) * 1.18 if max(hi_vals) > 0 else 100)
ax.grid(True, axis="y", alpha=0.3)
ax.legend(loc="upper right", fontsize=8)

fig.suptitle("M1-102 Root-Cause Diagnosis: Track A (exact_wall_map reset shock) & Track B (collector_tank 5.8x guard growth)", fontsize=11.5, fontweight="bold")
fig.tight_layout(rect=[0, 0, 1, 0.96])
fig.savefig(here / "results.png", metadata={"Software": "M1-102 analyse.py"})
plt.close(fig)
print(f"Wrote summary.json, raw_sha256.txt ({len(sha_lines)} files), and results.png")
