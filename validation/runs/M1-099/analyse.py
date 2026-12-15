#!/usr/bin/env python3
"""Reproducible analysis of M1-099 by RULES.md. LLM-built (R26/A29 executor).

Usage: python3 analyse.py RAW_DIR
Writes summary.json, raw_sha256.txt, and results.png in validation/runs/M1-099/.
Reuses exact metric functions from M1-055 (jet wall reading), M1-056 (ring drag),
M1-068/M1-064 (splash metrics via git 2d893c0), and M1-098 (window-excluded solid tank depth)."""
import hashlib
import json
import os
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
g68, state68, centre68 = A68["g"], A68["state"], A68["centre"]

# --- Constants ---
DP_JET, LX_JET, LZ_JET, LIQUID_JET, DT_JET = 0.005, 3.31, 0.05, 116000, 0.96 / 28161
PUSH_JET = 997.0 * 2.8**2 * 0.1 * 0.05 * 0.96
M97_4MM_DISK_USES = 274700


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
        "density_rate_from_new_velocity": rec["case"]["wcsph"]["density_rate_from_new_velocity"],
        "max_pressure_rel_error_pct": n4(100.0 * max_p_err),
        "behind_wall_final": int(behind),
        "behind_wall_max": int(behind_any),
        "residual_speed_mm_s": n4(res_mm_s),
        "mass_conserved": bool(acc["mass_conserved"]),
        "pressure_ok": bool(max_p_err <= 0.02),
        "quiet_1mm_s_ok": bool(res_mm_s <= 1.0),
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


def analyse_splash(run_dir, size_label="4mm"):
    dp = float(size_label[:-2]) / 1e3
    centre68(size_label)
    rec = load(run_dir / "record.json")
    wmg = rec["wall_map_guard"]
    n0 = int(rec["initial_particles"])
    steps_done = max(int(rec["steps_done"]), 1)
    groups = rec.get("wall_groups", ["housing", "disk", "collector_tank"])
    uses_by_group = {groups[i]: int(wmg["totals"][i]["uses"]) for i in range(len(groups))}
    total_uses = int(wmg["uses"])
    ever = int(wmg["liquid_particles_ever_put_back"])

    # Impulse share
    guard_imp_sum = sum(float(np.linalg.norm(t["impulse_n_s"])) for t in wmg["totals"])
    lbg = rec.get("loads_by_group", [])
    t_l = np.array([row[0] for row in lbg], float)
    f_l = np.array([row[1] for row in lbg], float)
    wall_imp_sum = sum(
        float(np.linalg.norm(np.trapezoid(f_l[:, gi, :], t_l, axis=0))) if len(t_l) >= 2 else 0.0
        for gi in range(len(groups))
    )
    impulse_share_pct = 100.0 * guard_imp_sum / wall_imp_sum if wall_imp_sum > 0 else float("nan")

    torque_rows = [-float(row[2]) for row in rec["disk"] if float(row[0]) >= 0.10 - 1e-9]
    torque_mean = float(np.mean(torque_rows)) if torque_rows else float("nan")

    clumps_list, rim_list = [], []
    deep_legacy = {"disk": 0.0, "tank": 0.0, "housing": 0.0}
    solid_tank_max_n, solid_tank_max_d = 0, 0.0
    for p in sorted(run_dir.glob("state_*.bin")):
        t, a = state68(p)
        s, out, _ = g68["regions"](a[:, :3], dp)
        near = out & (s < 2 * dp)
        if near.any():
            d2 = cKDTree(a[:, :3]).query(a[:, :3], 2)[0][:, 1] < 0.5 * dp
            c_val = float(d2[near].mean())
        else:
            c_val = 0.0
        if t >= 0.10 - 1e-6:
            clumps_list.append(c_val)
            rim_list.append(float(g68["dipped"](a, dp)["rim_dipped"]))
        dp_map = g68["deepest"](a[:, :3], dp)
        for k in deep_legacy:
            deep_legacy[k] = max(deep_legacy[k], float(dp_map[k][1]))
        sn, sd = solid_tank_depth(a[:, :3], rec, dp)
        solid_tank_max_n = max(solid_tank_max_n, sn)
        solid_tank_max_d = max(solid_tank_max_d, sd)

    disk_uses = uses_by_group.get("disk", 0)
    cut_pct = 100.0 * (1.0 - disk_uses / M97_4MM_DISK_USES) if size_label == "4mm" else None
    solid_max = max(deep_legacy["disk"], deep_legacy["housing"], solid_tank_max_d)
    clumps_mean = 100.0 * float(np.mean(clumps_list)) if clumps_list else float("nan")
    clumps_last = 100.0 * clumps_list[-1] if clumps_list else float("nan")
    rim_mean = 100.0 * float(np.mean(rim_list)) if rim_list else float("nan")
    rim_last = 100.0 * rim_list[-1] if rim_list else float("nan")

    out = {
        "stopped": rec["stopped"],
        "steps_done": steps_done,
        "end_time_s": n4(rec["end_time_s"]),
        "initial_particles": n0,
        "excluded_count": len(rec["excluded"]),
        "excluded_pct": n4(100.0 * len(rec["excluded"]) / n0),
        "total_guard_uses": total_uses,
        "uses_by_group": uses_by_group,
        "disk_uses_cut_pct_vs_m1097": n4(cut_pct) if cut_pct is not None else None,
        "uses_per_step_pct": n4(100.0 * total_uses / (steps_done * n0)),
        "ever_put_back": ever,
        "ever_put_back_pct": n4(100.0 * ever / n0),
        "impulse_share_pct": n4(impulse_share_pct),
        "torque_mean_nm": n4(torque_mean),
        "clumps_mean_pct": n4(clumps_mean),
        "clumps_last_pct": n4(clumps_last),
        "rim_dipped_mean_pct": n4(rim_mean),
        "rim_dipped_last_pct": n4(rim_last),
        "deepest_legacy_dp": {k: n4(v) for k, v in deep_legacy.items()},
        "solid_tank_depth_dp": n4(solid_tank_max_d),
        "solid_tank_max_particles": int(solid_tank_max_n),
        "solid_wall_max_dp": n4(solid_max),
        "elapsed_s": n4(rec["elapsed_s"]),
        "device_memory_mib": n4(rec["device_memory_mib"]),
    }
    if size_label == "4mm":
        out["stage1_checks"] = {
            "completed_cleanly": rec["stopped"] is None and abs(rec["end_time_s"] - 0.15) < 1e-3,
            "disk_uses_cut_ge_90pct": cut_pct >= 90.0,
            "clumps_le_5pct": clumps_mean <= 5.0 and clumps_last <= 5.0,
            "torque_ge_0.10_nm": torque_mean >= 0.10,
            "solid_wall_le_0.5_dp": solid_max <= 0.5,
        }
        out["stage1_pass"] = all(out["stage1_checks"].values())
    return out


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

    # Clumps near plate (>= 0.10 s, within 2 dp)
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

    # Behind-plate count
    b = np.loadtxt(d / "count.csv", delimiter=",", skiprows=1, usecols=(0, 1, 2, 3), ndmin=2)
    most_behind = int(b[:, 1].max())
    at_end = int(b[-1, 1])
    behind_word = "kept" if most_behind <= 4 else ("not kept" if most_behind >= 48 else "cannot be told")

    # Guard (if present)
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
        "clumps_pct": n4(100.0 * clump_share),
        "clumps_last_0.1s_pct": n4(100.0 * clump_late),
        "behind_plate_max": most_behind,
        "behind_plate_end": at_end,
        "deepest_behind_dp": n4(max(float(b[:, 3].max()), 0.0) / DP_JET),
        "wall_time_s": n4(rj.get("wall_time_s")),
        "peak_device_mib": n4(rj["peak_device_bytes"] / 1048576.0) if "peak_device_bytes" in rj else None,
        "guard": guard_out,
    }


def main():
    summary = {"item": "M1-099", "stage1": {}, "stage2": {}, "stage3_gate": {}}

    # Stage 1
    summary["stage1"]["still_both_initial"] = analyse_still(
        raw / "still_both/cli.json", raw / "still_both_watch/count.csv"
    )
    if (raw / "still_both_neworder/cli.json").exists():
        summary["stage1"]["still_both_neworder"] = analyse_still(
            raw / "still_both_neworder/cli.json", raw / "still_both_neworder/count.csv"
        )
    summary["stage1"]["ring_2mm_both"] = analyse_ring(raw / "ring_2mm_both/r.json")
    for suffix in ("both", "sym", "damp"):
        summary["stage1"][f"splash_4mm_{suffix}"] = analyse_splash(raw / f"splash_4mm_{suffix}", "4mm")

    # Stage 2
    for name in ("jet_map_both", "jet_guard_both"):
        if (raw / name / "r.json").exists():
            summary["stage2"][name] = analyse_jet(raw / name)

    # Stored baselines for comparison
    m94 = load(here.parent / "M1-094/summary.json")
    m87 = load(here.parent / "M1-087/summary.json")
    summary["baselines"] = {
        "m1097_4mm": {
            "disk_uses": M97_4MM_DISK_USES,
            "ever_put_back_pct": 0.89,
            "torque_mean_nm": 0.201,
            "clumps_mean_pct": 0.16,
            "clumps_last_pct": 0.12,
            "rim_dipped_mean_pct": 47.6,
        },
        "m1087_jet_guard": {
            "wall_force": m87["jet"]["map and guard"]["wall"]["wall_force"]["mean"],
            "wall_force_hr": m87["jet"]["map and guard"]["wall"]["wall_force"]["half_range"],
            "behind_map_max": m87["jet"]["map"]["count"]["most_at_once"],
            "guard_by_window": m94["jet"]["map and guard (M1-087)"]["guard"]["by_window"],
            "guard_ever_pct": m94["jet"]["map and guard (M1-087)"]["guard"]["percent_ever_put_back"],
            "guard_growth": m94["jet"]["map and guard (M1-087)"]["guard"]["last_over_whole"],
        },
        "m1094_jet_guard": {
            "wall_force": m94["jet"]["map, guard, tangent shift"]["wall"]["wall_force"]["mean"],
            "wall_force_hr": m94["jet"]["map, guard, tangent shift"]["wall"]["wall_force"]["half_range"],
            "behind_map_max": m94["jet"]["map, tangent shift"]["count"]["most_any_step"],
            "guard_by_window": m94["jet"]["map, guard, tangent shift"]["guard"]["by_window"],
            "guard_ever_pct": m94["jet"]["map, guard, tangent shift"]["guard"]["percent_ever_put_back"],
            "guard_growth": m94["jet"]["map, guard, tangent shift"]["guard"]["last_over_whole"],
        },
    }

    # Stage 3 gate evaluation
    s1_still_ok = summary["stage1"].get("still_both_neworder", summary["stage1"]["still_both_initial"])["pass"]
    s1_ring_ok = summary["stage1"]["ring_2mm_both"]["pass"]
    s1_4mm_ok = summary["stage1"]["splash_4mm_both"]["stage1_pass"]
    s2_force_ok = all(
        summary["stage2"][k]["wall_force_in_1.00_pm_0.05"]
        for k in ("jet_map_both", "jet_guard_both")
        if k in summary["stage2"]
    )
    reasons = []
    if not s1_still_ok:
        reasons.append("Stage 1 still_water failed")
    if not s1_ring_ok:
        reasons.append("Stage 1 ring_2mm_both failed")
    if not s1_4mm_ok:
        c = summary["stage1"]["splash_4mm_both"]["stage1_checks"]
        failed = [k for k, v in c.items() if not v]
        reasons.append(f"Stage 1 splash_4mm_both (primary) failed: {', '.join(failed)} (torque={summary['stage1']['splash_4mm_both']['torque_mean_nm']} N m < 0.10 N m; rim_dipped collapsed to {summary['stage1']['splash_4mm_both']['rim_dipped_mean_pct']}%/{summary['stage1']['splash_4mm_both']['rim_dipped_last_pct']}%)")
    if not s2_force_ok:
        reasons.append("Stage 2 jet wall force outside 1.00 +- 0.05")

    summary["stage3_gate"] = {
        "stage1_still_ok": s1_still_ok,
        "stage1_ring_ok": s1_ring_ok,
        "stage1_splash_4mm_primary_ok": s1_4mm_ok,
        "stage2_jet_force_ok": s2_force_ok,
        "run_stage3": bool(s1_still_ok and s1_ring_ok and s1_4mm_ok and s2_force_ok),
        "reasons": reasons,
    }

    # Write summary.json
    (here / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")

    # Write raw_sha256.txt (deterministic sorted list, excluding tools/ and bin/)
    lines = []
    for p in sorted(raw.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(raw).as_posix()
        if rel.startswith("tools/") or rel.startswith("bin/"):
            continue
        h = hashlib.sha256()
        with p.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {rel}")
    (here / "raw_sha256.txt").write_text("\n".join(lines) + "\n")

    # --- Plot results.png (4 panels, deterministic metadata) ---
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 8.2), dpi=150)

    # Panel (a): 4 mm splash disk guard uses (log scale)
    ax = axes[0, 0]
    labels_4 = ["M1-097\n(baseline)", "damp\nalone", "sym\nalone", "both\n(sym+damp)"]
    uses_4 = [
        M97_4MM_DISK_USES,
        summary["stage1"]["splash_4mm_damp"]["uses_by_group"]["disk"],
        summary["stage1"]["splash_4mm_sym"]["uses_by_group"]["disk"],
        summary["stage1"]["splash_4mm_both"]["uses_by_group"]["disk"],
    ]
    colors_4 = ["#7f7f7f", "#ff7f0e", "#2ca02c", "#1f77b4"]
    bars = ax.bar(labels_4, uses_4, color=colors_4, edgecolor="black", linewidth=0.6)
    ax.set_yscale("log")
    ax.set_ylabel("Disk guard uses (0.15 s, log)")
    ax.set_title("(a) 4 mm splash: disk guard uses")
    ax.axhline(0.1 * M97_4MM_DISK_USES, color="red", linestyle="--", linewidth=1, label="90 % cut target")
    for b_rect, u in zip(bars, uses_4):
        cut = 100.0 * (1.0 - u / M97_4MM_DISK_USES)
        txt = f"{u:,}\n({-cut:+.1f}%)" if u != M97_4MM_DISK_USES else f"{u:,}"
        ax.text(b_rect.get_x() + b_rect.get_width() / 2, u * 1.18, txt, ha="center", va="bottom", fontsize=8)
    ax.set_ylim(20, 1.5e6)
    ax.legend(fontsize=8, loc="upper right")
    ax.grid(axis="y", alpha=0.3)

    # Panel (b): 4 mm splash torque & dipped rim cover
    ax = axes[0, 1]
    torques = [
        0.201,
        summary["stage1"]["splash_4mm_damp"]["torque_mean_nm"],
        summary["stage1"]["splash_4mm_sym"]["torque_mean_nm"],
        summary["stage1"]["splash_4mm_both"]["torque_mean_nm"],
    ]
    rims = [
        47.6,
        summary["stage1"]["splash_4mm_damp"]["rim_dipped_mean_pct"],
        summary["stage1"]["splash_4mm_sym"]["rim_dipped_mean_pct"],
        summary["stage1"]["splash_4mm_both"]["rim_dipped_mean_pct"],
    ]
    x_idx = np.arange(len(labels_4))
    w_bar = 0.36
    b1 = ax.bar(x_idx - w_bar / 2, torques, w_bar, color="#1f77b4", edgecolor="black", linewidth=0.6, label="Torque [N m]")
    ax.axhline(0.10, color="red", linestyle="--", linewidth=1.1, label="Torque limit (0.10 N m)")
    ax.set_ylabel("Mean disk torque >= 0.10 s [N m]", color="#1f77b4")
    ax.set_ylim(0, 0.25)
    ax.set_xticks(x_idx)
    ax.set_xticklabels(labels_4)
    ax.set_title("(b) 4 mm splash: torque vs dipped rim cover")
    ax2 = ax.twinx()
    b2 = ax2.bar(x_idx + w_bar / 2, rims, w_bar, color="#2ca02c", alpha=0.8, edgecolor="black", linewidth=0.6, label="Dipped rim [%]")
    ax2.set_ylabel("Dipped rim cover >= 0.10 s [%]", color="#2ca02c")
    ax2.set_ylim(0, 65)
    for r_rect, v in zip(b1, torques):
        ax.text(r_rect.get_x() + r_rect.get_width() / 2, v + 0.005, f"{v:.3f}", ha="center", va="bottom", fontsize=7.5, color="#1f77b4")
    for r_rect, v in zip(b2, rims):
        ax2.text(r_rect.get_x() + r_rect.get_width() / 2, v + 1.0, f"{v:.1f}%", ha="center", va="bottom", fontsize=7.5, color="#2ca02c")
    ax.legend(loc="upper right", fontsize=7.5)
    ax.grid(axis="y", alpha=0.3)

    # Panel (c): Flat-plate jet wall force vs 1.00 +- 0.05
    ax = axes[1, 0]
    jet_labels = ["M1-087\n(full shift)", "M1-094\n(1-sided tang.)", "M1-099\nno guard", "M1-099\nwith guard"]
    jf_means = [
        summary["baselines"]["m1087_jet_guard"]["wall_force"],
        summary["baselines"]["m1094_jet_guard"]["wall_force"],
        summary["stage2"]["jet_map_both"]["wall_force"]["mean"] if "jet_map_both" in summary["stage2"] else np.nan,
        summary["stage2"]["jet_guard_both"]["wall_force"]["mean"] if "jet_guard_both" in summary["stage2"] else np.nan,
    ]
    jf_hrs = [
        summary["baselines"]["m1087_jet_guard"]["wall_force_hr"],
        summary["baselines"]["m1094_jet_guard"]["wall_force_hr"],
        summary["stage2"]["jet_map_both"]["wall_force"]["half_range"] if "jet_map_both" in summary["stage2"] else 0.0,
        summary["stage2"]["jet_guard_both"]["wall_force"]["half_range"] if "jet_guard_both" in summary["stage2"] else 0.0,
    ]
    ax.axhspan(0.95, 1.05, color="#d4f4dd", alpha=0.7, label="Target band 1.00 +- 0.05")
    ax.axhline(1.00, color="#2ca02c", linestyle=":", linewidth=1)
    ax.errorbar(np.arange(len(jet_labels)), jf_means, yerr=jf_hrs, fmt="o", capsize=5, color="#1f77b4", markersize=7, linewidth=1.6)
    for idx, (m_v, hr_v) in enumerate(zip(jf_means, jf_hrs)):
        if not np.isnan(m_v):
            ax.text(idx, m_v + hr_v + 0.008, f"{m_v:.3f}+-{hr_v:.3f}", ha="center", va="bottom", fontsize=8)
    ax.set_xticks(np.arange(len(jet_labels)))
    ax.set_xticklabels(jet_labels)
    ax.set_xlim(-0.45, 3.45)
    ax.set_ylabel("Wall force / jet momentum flux")
    ax.set_ylim(0.72, 1.12)
    ax.set_title("(c) Flat-plate jet (0.96 s): wall force")
    ax.legend(fontsize=8, loc="lower left")
    ax.grid(axis="y", alpha=0.3)

    # Panel (d): Flat-plate jet guard uses/step by 0.1 s window
    ax = axes[1, 1]
    win_keys = list(summary["baselines"]["m1087_jet_guard"]["guard_by_window"].keys())
    t_mid = [0.5 * (float(k.split("-")[0]) + float(k.split("-")[1])) for k in win_keys]
    ax.plot(t_mid, [summary["baselines"]["m1087_jet_guard"]["guard_by_window"][k] for k in win_keys], "o-", color="#7f7f7f", label="M1-087 (full shift)")
    ax.plot(t_mid, [summary["baselines"]["m1094_jet_guard"]["guard_by_window"][k] for k in win_keys], "s--", color="#ff7f0e", label="M1-094 (1-sided tang.)")
    if "jet_guard_both" in summary["stage2"] and summary["stage2"]["jet_guard_both"]["guard"]:
        w99 = summary["stage2"]["jet_guard_both"]["guard"]["by_window_pct"]
        ax.plot(t_mid, [w99[k] for k in win_keys], "^-", color="#1f77b4", linewidth=2, label="M1-099 (sym + damp)")
    ax.axhline(0.1, color="red", linestyle="--", linewidth=1, label="Limit 0.1 %/step")
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Guard uses per step [% of liquid]")
    ax.set_title("(d) Flat-plate jet: guard uses/step over time")
    ax.legend(fontsize=8, loc="upper left")
    ax.grid(alpha=0.3)

    fig.suptitle("M1-099: Exact-wall map crossing cure (shift_wall_tangent_symmetric + wall_map_inward_damping)", fontsize=12, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(here / "results.png", dpi=150, metadata={"Software": "", "Creation Time": ""})
    plt.close(fig)
    print("Wrote summary.json, raw_sha256.txt, and results.png")


if __name__ == "__main__":
    main()
