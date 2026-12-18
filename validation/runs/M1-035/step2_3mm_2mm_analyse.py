#!/usr/bin/env python3
"""Reproducible analysis for M1-035 Step 2 (base_3mm and base_2mm resumed from 0.30 s to 3.0 s).
LLM-built (R26/A42), not expert-reviewed.

Usage:
  python3 validation/runs/M1-035/step2_3mm_2mm_analyse.py [RAW_DIR] [--no-slices]

RAW_DIR defaults to /work/particlesimulation/.agent-runs/R26/M1-035-out. Only the files named in STEP2_RAW_FILES and the two
Step 1 records in STEP1_LOOK_RECORDS are read: no directory is walked, so later outputs in the same folder (for example the
3.0 -> 5.0 s extension in ext5/, R26/A50) do not change what this script writes. A missing file stops the script.

Flow, U_stat and steadiness come from the functions of verdict.py itself (imported, not copied), and the two drifts are checked
against verdict_3mm_2mm.json. Neither run is steady over 1-3 s by validation/runs/M1-050/RULES.md, so every 1-3 s flow figure
written here is a provisional diagnostic, not a result of the rules.

Writes step2_3mm_2mm_summary.json, step2_3mm_2mm_raw_sha256.txt, step2_3mm_2mm_results.png and, unless --no-slices,
step2_3mm_2mm_slices_3s.png next to this file. Two runs give byte-identical files.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import pathlib
import struct
import sys
import tempfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_RAW = pathlib.Path("/work/particlesimulation/.agent-runs/R26/M1-035-out")
RUNS = ("base_3mm", "base_2mm")

# The Step 2 raw outputs, relative to RAW_DIR. An explicit list: never a glob or a directory walk.
STEP2_RAW_FILES = (
    "base_2mm.json",
    "base_2mm.state_0000432706.bin",
    "base_2mm.state_0000439999.bin",
    "base_3mm.json",
    "base_3mm.state_0000288451.bin",
    "base_3mm.state_0000293339.bin",
    "run_step2_base_2mm.log",
    "run_step2_base_3mm.log",
    "step2_base_2mm/frame_1.csv",
    "step2_base_2mm/frame_2.csv",
    "step2_base_2mm/frame_3.csv",
    "step2_base_2mm/frame_4.csv",
    "step2_base_3mm/frame_1.csv",
    "step2_base_3mm/frame_2.csv",
    "step2_base_3mm/frame_3.csv",
    "step2_base_3mm/frame_4.csv",
    "verdict_3mm_2mm.json",
)
CHECKPOINTS_3S = {
    "base_3mm": ("base_3mm.state_0000288451.bin", "base_3mm.state_0000293339.bin"),
    "base_2mm": ("base_2mm.state_0000432706.bin", "base_2mm.state_0000439999.bin"),
}
# Step 1 records (0 -> 0.30 s), read only for the time the first leg took. Their checksums are in step1_raw_sha256.txt.
STEP1_LOOK_RECORDS = {"base_3mm": "look_base_3mm.json", "base_2mm": "look_base_2mm.json"}
PROGRAM = "program"

# Device time the packet of R26/A42 allowed (hours).
GPU_CAP_H = 16.0
GPU_ESTIMATE_H = {"base_3mm": 2.5, "base_2mm": 12.0}

SPEED_VMAX = 8.5   # m/s: upper end of the colour scale of the slices; faster oil is drawn in the darkest colour

INK = "#52514e"
MUTED = "#8b8a84"
BLUE = "#257de0"
RED = "#c0392b"
TEAL = "#1f8a70"
AMBER = "#d97706"
BG = "#fcfcfb"
COLOURS = {"base_3mm": AMBER, "base_2mm": BLUE}

plt.rcParams.update(
    {
        "font.size": 9.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#c3c2b7",
        "text.color": INK,
        "axes.labelcolor": INK,
        "xtick.color": INK,
        "ytick.color": INK,
        "figure.facecolor": BG,
        "axes.facecolor": BG,
    }
)


def load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# The rules as code: one implementation, the one test_verdict.py tests.
V = load_module("verdict", HERE / "verdict.py")
A, B = V.WINDOW
MID = (A + B) / 2
EPS = V.EPS


def need(raw_dir: pathlib.Path, rel: str) -> pathlib.Path:
    p = raw_dir / rel
    if not p.is_file():
        sys.exit(f"missing input: {p}")
    return p


def load_json(p: pathlib.Path) -> dict:
    return json.loads(p.read_text())


def mean_between(t: list[float], y: list[float], lo: float, hi: float) -> float:
    """Plain mean of the rows with lo <= t < hi: the reading of verdict.py ("level" in its assumptions)."""
    rows = [v for s, v in zip(t, y) if lo - EPS <= s < hi - EPS]
    return sum(rows) / len(rows)


def parse_gq_log(log_path: pathlib.Path) -> dict:
    lines = [ln.strip() for ln in log_path.read_text().splitlines() if ln.strip()]
    first = lambda start: next((ln for ln in lines if ln.startswith(start)), "")
    return {"granted_line": first("gq: granted "), "used_line": first("gq: used "), "acceptance_line": first("scene acceptance:")}


def analyse_run(raw_dir: pathlib.Path, name: str, verdict_run: dict) -> dict:
    d = load_json(need(raw_dir, f"{name}.json"))
    look = load_json(need(raw_dir, STEP1_LOOK_RECORDS[name]))
    case, s = d["case"], d["scene"]
    c = s["circulation"]
    l, ex, perf, wg, wm = c["ledger"], c["excluded_oil"], s["performance"], s["wall_map_guard"], s["wall_map"]

    dp_m = float(case["spacing_m"])
    rho = float(case["density_kg_m3"])
    vp_ml = dp_m ** 3 * 1e6
    n0 = int(c["initial_particles"])
    steps_done, steps = int(s["steps_done"]), int(s["steps"])
    drained = int(l["drained"])

    # Device time: the record's elapsed_s runs on across the resume, so the second leg is the difference to the first.
    elapsed_total_s = float(perf["elapsed_s"])
    elapsed_step1_s = float(look["scene"]["performance"]["elapsed_s"])
    steps_step1 = int(look["scene"]["steps_done"])
    elapsed_step2_s = elapsed_total_s - elapsed_step1_s

    # Counted at the window: rows [t_s, counted, returned, active, ...]
    rows = c["series"]
    t = [float(r[0]) for r in rows]
    counted = [float(r[1]) for r in rows]
    ml = [v * vp_ml for v in counted]
    q_1_3, u_stat_1_3 = V.flow(t, ml, A, B)
    edges = [V.at(t, ml, A + (B - A) * i / V.BLOCKS) for i in range(V.BLOCKS + 1)]
    blocks = [(v - u) * V.BLOCKS / (B - A) for u, v in zip(edges, edges[1:])]
    q_1_2 = (V.at(t, ml, MID) - V.at(t, ml, A)) / (MID - A)
    q_2_3 = (V.at(t, ml, B) - V.at(t, ml, MID)) / (B - MID)
    counted_1_3 = V.at(t, counted, B) - V.at(t, counted, A)

    # Level gauges: rows [t_s, [level of each gauge in m]]
    gauge_names = [g["name"] for g in case["circulation"]["gauges"]]
    levels = c["levels"]
    lt = [float(r[0]) for r in levels]
    nw_mm = [float(r[1][gauge_names.index("near_wall")]) * 1e3 for r in levels]
    bt_mm = [float(r[1][gauge_names.index("behind_tank")]) * 1e3 for r in levels]
    nw_1_2, nw_2_3, nw_1_3 = (mean_between(lt, nw_mm, lo, hi) for lo, hi in ((A, MID), (MID, B), (A, B)))
    bt_1_2, bt_2_3 = (mean_between(lt, bt_mm, lo, hi) for lo, hi in ((A, MID), (MID, B)))

    # Steadiness by verdict.py, and the same two numbers as verdict_3mm_2mm.json holds them.
    st = V.steady(t, ml, lt, nw_mm, A, B)
    seen = verdict_run["steadiness"][0]
    for key in ("flow_drift_mL_s", "level_drift_mm"):
        if abs(st[key] - seen[key]) > 1e-9:
            sys.exit(f"{name}: {key} is {st[key]!r} here and {seen[key]!r} in verdict_3mm_2mm.json")
    if st["steady"] != seen["steady"] or seen["window_s"] != [A, B]:
        sys.exit(f"{name}: steadiness differs from verdict_3mm_2mm.json")
    flow_steady = st["flow_drift_mL_s"] <= V.FLOW_DRIFT + EPS
    level_steady = st["level_drift_mm"] <= V.LEVEL_DRIFT + EPS

    # Churning torque of the disk: rows [t_s, force, torque about the disk axis, moment]; the oil brakes the disk, so minus.
    disk = next(b for b in s["body_loads"]["bodies"] if b["label"] == "disk")
    tq_t = np.array([row[0] for row in disk["series"]], dtype=float)
    tq = np.array([-row[2] for row in disk["series"]], dtype=float)
    tq_mean = lambda lo, hi: round(float(tq[(tq_t >= lo - EPS) & (tq_t < hi - EPS)].mean()), 4)

    # Wall-map guard: uses and impulse per wall group, impulse beside the weight of the bath over the run.
    groups = list(wg["wall_groups"])
    impulse = {g: float(np.linalg.norm(tot["impulse_n_s"])) for g, tot in zip(groups, wg["totals"])}
    weight_impulse = n0 * dp_m ** 3 * rho * 9.81 * float(s["end_time_s"])

    # Liquid inside the bodies and the housing walls at the end. A run that gives no flow is held against all it counted
    # (verdict.py, assumption "inside"); the tank and the housing walls have the limit, the disk is reported only.
    limit_particles = V.INSIDE_SHARE * drained
    inside_bodies = {
        b["label"]: {"inside": int(b["inside"]), "deeper_than_spacing": int(b["deeper_than_spacing"]),
                     "pct_of_all_counted": round(100.0 * int(b["inside"]) / drained, 5)}
        for b in s["fluid_inside_bodies_end"]
    }
    ih = s["fluid_inside_housing_walls_end"]

    # Oil taken out above the speed limit: rows [t_s, id, x_m, y_m, z_m, speed_m_s].
    axis = disk["torque_axis"]["origin_m"]
    removed_each = [
        {"t_s": round(r[0], 6), "id": int(r[1]), "x_mm": round(r[2] * 1e3, 3), "y_mm": round(r[3] * 1e3, 3), "z_mm": round(r[4] * 1e3, 3),
         "speed_m_s": round(r[5], 4), "distance_from_disk_axis_mm": round(math.hypot(r[2] - axis[0], r[3] - axis[1]) * 1e3, 2)}
        for r in ex["each"]
    ]

    for ck in CHECKPOINTS_3S[name]:
        need(raw_dir, ck)
    if list(s["saved_states"]["kept"]) != list(CHECKPOINTS_3S[name]):
        sys.exit(f"{name}: the record names other kept states than CHECKPOINTS_3S")

    return {
        "verdict_py_status": verdict_run["status"],
        "verdict_py_reasons": verdict_run["reasons"],
        "spacing_mm": round(dp_m * 1e3, 3),
        "code_revision": d.get("code_revision"),
        "device": d.get("device", {}),
        "resumes": s.get("resumes", []),
        "stopped": c.get("stopped"),
        "acceptance_pass": bool((s.get("acceptance") or {}).get("pass")),
        "steps_done": steps_done,
        "steps_target": steps,
        "end_time_s": float(s["end_time_s"]),
        "device_time": {
            "basis": "scene.performance.elapsed_s of the run record (runs on across the resume) minus the same field of the Step 1 record look_<case>.json",
            "elapsed_0_3s_s": round(elapsed_total_s, 2),
            "elapsed_step1_leg_s": round(elapsed_step1_s, 2),
            "elapsed_step2_leg_s": round(elapsed_step2_s, 2),
            "active_gpu_hours_0_3s": round(elapsed_total_s / 3600.0, 4),
            "active_gpu_hours_step2_leg": round(elapsed_step2_s / 3600.0, 4),
            "estimate_step2_leg_h": GPU_ESTIMATE_H[name],
            "steps_per_s_step1_leg": round(steps_step1 / elapsed_step1_s, 3),
            "steps_per_s_step2_leg": round((steps_done - steps_step1) / elapsed_step2_s, 3),
            "gq_log": parse_gq_log(need(raw_dir, f"run_step2_{name}.log")),
        },
        "peak_device_memory_mib": float(perf["peak_device_memory_mib"]),
        "wall_map_bytes": int(wm["bytes"]),
        "initial_particles": n0,
        "ledger": {
            "closes_every_step": bool(c["ledger_closes_every_step"]),
            "ids_unique": bool(c["ids_unique"]),
            "max_abs_residual": int(l["max_abs_residual"]),
            "steps_not_closing": int(l["steps_not_closing"]),
            "steps_checked": int(l["steps_checked"]),
            "emit_deficit": int(l["emit_deficit"]),
            "max_escaped": int(l["max_escaped"]),
            "active_end": int(l["active"]),
            "counted_0_3s": drained,
            "returned_0_3s": int(l["emitted"]),
            "excluded": int(l["excluded"]),
        },
        "speed_and_removed_oil": {
            "fastest_oil_m_s": round(float(s["max_speed_m_s"]), 4),
            "speed_limit_m_s": float(ex["speed_limit_m_s"]),
            "removed_particles": int(ex["particles"]),
            "removed_pct_of_initial": round(float(ex["share"]) * 100.0, 6),
            "solver_stops_above_pct_of_initial": float(ex["limit_share"]) * 100.0,
            "removed_each": removed_each,
            "removed_over_collected_0_3s": verdict_run["removed_and_collected"]["whole_run"]["removed_over_collected"],
        },
        "flow_1_3s_provisional": {
            "note": "Diagnostic over 1-3 s only. The run is not steady over 1-3 s by RULES.md, so the rules give it no flow here.",
            "Q_mL_s": round(q_1_3, 4),
            "U_stat_mL_s": round(u_stat_1_3, 4),
            "E_mL_s": round(q_1_3 - V.MEASURED, 4),
            "Q_over_measured_pct": round(100.0 * q_1_3 / V.MEASURED, 2),
            "Q_1_2s_mL_s": round(q_1_2, 4),
            "Q_2_3s_mL_s": round(q_2_3, 4),
            "flow_drift_mL_s": round(st["flow_drift_mL_s"], 4),
            "flow_drift_limit_mL_s": V.FLOW_DRIFT,
            "flow_within_limit": bool(flow_steady),
            "blocks_0_25s_mL_s": [round(v, 4) for v in blocks],
            "counted_particles_1_3s": round(counted_1_3, 2),
            "counted_volume_0_3s_mL": round(drained * vp_ml, 4),
            "counted_mass_0_3s_kg": round(drained * dp_m ** 3 * rho, 6),
        },
        "levels": {
            "basis": "gauge levels of the record in mm above the floor; means are plain means of the rows with lo <= t < hi, as in verdict.py",
            "near_wall_t0_mm": round(nw_mm[0], 4),
            "near_wall_mean_1_2s_mm": round(nw_1_2, 4),
            "near_wall_mean_2_3s_mm": round(nw_2_3, 4),
            "near_wall_mean_1_3s_mm": round(nw_1_3, 4),
            "near_wall_drop_1_3s_mm_provisional": round(nw_mm[0] - nw_1_3, 4),
            "level_drift_mm": round(st["level_drift_mm"], 4),
            "level_drift_limit_mm": V.LEVEL_DRIFT,
            "level_within_limit": bool(level_steady),
            "behind_tank_t0_mm": round(bt_mm[0], 4),
            "behind_tank_mean_1_2s_mm": round(bt_1_2, 4),
            "behind_tank_mean_2_3s_mm": round(bt_2_3, 4),
            "behind_tank_drift_mm": round(abs(bt_2_3 - bt_1_2), 4),
        },
        "steady_1_3s": bool(st["steady"]),
        "inside_at_3_0s": {
            "basis": "particles at the end of the run; limit 1 % of all counted at the window since t = 0 (a run without a flow is held against all it counted)",
            "limit_particles": round(limit_particles, 2),
            "bodies": inside_bodies,
            "housing_walls": {"inside": int(ih["inside"]), "deeper_than_spacing": int(ih["deeper_than_spacing"]), "max_depth_m": float(ih["max_depth_m"]),
                              "pct_of_all_counted": round(100.0 * int(ih["inside"]) / drained, 5)},
            "tank_within_limit": bool(inside_bodies[case["circulation"]["window"]["body"]]["inside"] <= limit_particles + EPS),
            "housing_walls_within_limit": bool(int(ih["inside"]) <= limit_particles + EPS),
        },
        "wall_map_guard": {
            "uses_total": int(wg["uses"]),
            "uses_per_step": round(float(wg["uses_per_step"]), 4),
            "uses_per_step_pct_of_liquid": round(float(wg["share_of_liquid_per_step"]) * 100.0, 6),
            "ever_put_back_particles": int(wg["liquid_particles_ever_put_back"]),
            "ever_put_back_pct_of_initial": round(100.0 * int(wg["liquid_particles_ever_put_back"]) / n0, 4),
            "most_uses_of_one_particle": int(wg["most_uses_of_one_particle"]),
            "uses_by_group": {g: int(tot["uses"]) for g, tot in zip(groups, wg["totals"])},
            "impulse_n_s_by_group": {g: round(v, 6) for g, v in impulse.items()},
            "impulse_n_s_sum_of_groups": round(sum(impulse.values()), 6),
            "impulse_pct_of_bath_weight_times_3s": round(100.0 * sum(impulse.values()) / weight_impulse, 5),
        },
        "churning_torque_nm": {
            "basis": "minus the torque of the oil on the disk about its axis (body_loads), mean of the samples with lo <= t < hi",
            "mean_1_3s": tq_mean(A, B),
            "mean_1_2s": tq_mean(A, MID),
            "mean_2_3s": tq_mean(MID, B),
        },
        "checkpoints_3s": list(CHECKPOINTS_3S[name]),
    }


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def step2_sha256(raw_dir: pathlib.Path) -> str:
    lines = [
        "# SHA-256 of the M1-035 Step 2 raw outputs (base_3mm and base_2mm, 0.30 -> 3.0 s), R26/A42",
        "# Folder, outside git: /work/particlesimulation/.agent-runs/R26/M1-035-out",
        "# The list is fixed in step2_3mm_2mm_analyse.py (STEP2_RAW_FILES); ext5/ (R26/A50) is not part of it",
        f"# Program of Step 1 and Step 2, built at 601d43c: {sha256_file(need(raw_dir, PROGRAM))}  {PROGRAM}",
    ]
    lines += [f"{sha256_file(need(raw_dir, rel))}  {rel}" for rel in sorted(STEP2_RAW_FILES)]
    return "\n".join(lines) + "\n"


def render_results_plot(raw_dir: pathlib.Path, summary: dict, out_png: pathlib.Path) -> None:
    recs = {n: load_json(need(raw_dir, f"{n}.json")) for n in RUNS}
    runs = summary["runs"]
    fig, axes = plt.subplots(2, 2, figsize=(11.8, 7.8), constrained_layout=True)
    shade = dict(color="#e8f1fb", alpha=0.55, zorder=0)

    # (a) Flow at the window in 0.25 s blocks
    ax = axes[0, 0]
    ax.axvspan(A, B, label="1–3 s window of the rules (here not steady)", **shade)
    ax.axhspan(V.MEASURED - V.U_EXP, V.MEASURED + V.U_EXP, color="#fdecea", alpha=0.5, zorder=0)
    ax.axhline(V.MEASURED, color=RED, ls="--", lw=1.2, label=f"measured, Leprince F047: {V.MEASURED} ± {V.U_EXP} mL/s")
    for n in RUNS:
        d, f = recs[n], runs[n]["flow_1_3s_provisional"]
        vp_ml = float(d["case"]["spacing_m"]) ** 3 * 1e6
        t = [float(r[0]) for r in d["scene"]["circulation"]["series"]]
        ml = [float(r[1]) * vp_ml for r in d["scene"]["circulation"]["series"]]
        edges_t = [0.25 * i for i in range(13)]
        edges_ml = [V.at(t, ml, te) for te in edges_t]
        qs = [(b - a) / 0.25 for a, b in zip(edges_ml, edges_ml[1:])]
        ax.step(edges_t, qs + [qs[-1]], where="post", color=COLOURS[n], lw=1.8,
                label=f"{n}: {f['Q_mL_s']:.1f} ± {f['U_stat_mL_s']:.1f} mL/s over 1–3 s (provisional)")
        ax.plot([0.5 * (a + b) for a, b in zip(edges_t, edges_t[1:])], qs, "o", color=COLOURS[n], ms=3.5)
    ax.set_title("(a) Flow at the window (0.25 s blocks)")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("flow rate Q [mL/s]")
    ax.set_xlim(0.0, 3.0)
    ax.set_ylim(0.0, 290.0)
    ax.legend(frameon=False, fontsize=7.8, loc="upper left")
    ax.grid(alpha=0.25)

    # (b) Oil counted at the window since t = 0
    ax = axes[0, 1]
    ax.axvspan(A, B, **shade)
    for n in RUNS:
        d = recs[n]
        vp_ml = float(d["case"]["spacing_m"]) ** 3 * 1e6
        ser = d["scene"]["circulation"]["series"]
        ax.plot([float(r[0]) for r in ser], [float(r[1]) * vp_ml for r in ser], color=COLOURS[n], lw=1.8,
                label=f"{n}: {float(ser[-1][1]) * vp_ml:.1f} mL ({runs[n]['ledger']['counted_0_3s']:,} particles)")
    ax.set_title("(b) Oil counted at the window since t = 0")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("counted oil [mL]")
    ax.set_xlim(0.0, 3.0)
    ax.legend(frameon=False, fontsize=8.3, loc="upper left")
    ax.grid(alpha=0.25)

    # (c) Level in the near_wall gauge
    ax = axes[1, 0]
    ax.axvspan(A, B, **shade)
    for n in RUNS:
        d, lv = recs[n], runs[n]["levels"]
        k = [g["name"] for g in d["case"]["circulation"]["gauges"]].index("near_wall")
        rows = d["scene"]["circulation"]["levels"]
        sign = "≤" if lv["level_within_limit"] else ">"
        ax.plot([float(r[0]) for r in rows], [float(r[1][k]) * 1e3 for r in rows], color=COLOURS[n], lw=1.2, alpha=0.85,
                label=f"{n}: halves differ by {lv['level_drift_mm']:.3f} mm ({sign} {lv['level_drift_limit_mm']} mm)")
        ax.hlines(lv["near_wall_mean_1_2s_mm"], A, MID, colors=COLOURS[n], linestyles="--", lw=1.8)
        ax.hlines(lv["near_wall_mean_2_3s_mm"], MID, B, colors=COLOURS[n], linestyles=":", lw=2.0)
    ax.set_title("(c) Level in the near_wall gauge (dashed: mean 1–2 s, dotted: mean 2–3 s)")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("level above the floor [mm]")
    ax.set_xlim(0.0, 3.0)
    ax.set_ylim(56.0, 82.5)
    ax.legend(frameon=False, fontsize=8.2, loc="upper right")
    ax.grid(alpha=0.25)

    # (d) Churning torque of the disk
    ax = axes[1, 1]
    ax.axvspan(A, B, **shade)
    for n in RUNS:
        disk = next(b for b in recs[n]["scene"]["body_loads"]["bodies"] if b["label"] == "disk")
        t = np.array([row[0] for row in disk["series"]], dtype=float)
        tq = np.array([-row[2] for row in disk["series"]], dtype=float)
        win = 25                                     # samples of the running mean, for reading only
        smooth = np.convolve(np.pad(tq, (win // 2, win // 2), mode="edge"), np.ones(win) / win, mode="valid")
        ax.plot(t, tq, color=COLOURS[n], lw=0.45, alpha=0.22)
        ax.plot(t, smooth, color=COLOURS[n], lw=1.6, label=f"{n}: mean over 1–3 s {runs[n]['churning_torque_nm']['mean_1_3s']:.4f} N m")
    ax.axvline(0.10, color=MUTED, ls="--", lw=1.0, label="disk at full speed (0.10 s)")
    ax.set_title("(d) Churning torque of the disk (thin: samples, thick: mean of 25)")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("churning torque [N m]")
    ax.set_xlim(0.0, 3.0)
    ax.legend(frameon=False, fontsize=8.2, loc="lower right")
    ax.grid(alpha=0.25)

    cmp_ = summary["spacing_comparison_1_3s_provisional"]
    sign = ">" if cmp_["exceeds_30_pct"] else "≤"
    fig.suptitle(
        "M1-035 Step 2, 0–3.0 s (@100, beta = 0.02): neither run is steady over 1–3 s (near_wall level), so the rules give no flow yet\n"
        f"Provisional 1–3 s: Q(3 mm) = {cmp_['Q_3mm_mL_s']:.1f} mL/s, Q(2 mm) = {cmp_['Q_2mm_mL_s']:.1f} mL/s, "
        f"|Q(3) − Q(2)| / Q(2) = {cmp_['rel_diff_pct']:.1f} % ({sign} 30 %). verdict.py: {summary['verdict_py']['verdict']}",
        fontsize=10.0,
        fontweight="bold",
    )
    fig.savefig(out_png, dpi=140, metadata={"CreationDate": None})
    plt.close(fig)


def csv_frame_to_state(csv_path: pathlib.Path, out_bin: pathlib.Path) -> tuple[float, int]:
    """A frame CSV (id, x, y, z, speed) as the state file scripts/render_2d_slices.py reads: the speed goes into vx."""
    with csv_path.open("r", encoding="utf-8") as fh:
        t_s = float(fh.readline().strip().split("=", 1)[1])
        if fh.readline().strip() != "id,x,y,z,speed":
            sys.exit(f"{csv_path}: unexpected columns")
    data = np.loadtxt(csv_path, delimiter=",", skiprows=2, dtype=np.float64, ndmin=2)
    arr = np.zeros((data.shape[0], 7), dtype="<f4")
    arr[:, 0:4] = data[:, 1:5]
    with out_bin.open("wb") as fh:
        fh.write(struct.pack("<dd", float(data.shape[0]), t_s))
        fh.write(arr.tobytes())
    return t_s, int(data.shape[0])


def render_slices(raw_dir: pathlib.Path, summary: dict, out_png: pathlib.Path) -> None:
    """Oil in the mid-depth slab of both runs at 3.0 s, drawn by render_slice_panel of scripts/render_2d_slices.py."""
    rs = load_module("render_2d_slices", ROOT / "scripts" / "render_2d_slices.py")
    # render_slice_panel colours speed with "Blues" from -1.5 m/s so that slow oil is not white. A speed is not negative:
    # the same colours are used here on a scale that starts at 0 (Blues from 0.15 on: 0.15 + v / 10 for both).
    blues = LinearSegmentedColormap.from_list("blues_from_0", plt.get_cmap("Blues")(np.linspace(0.15, 1.0, 256)))
    fig, axes = plt.subplots(1, 2, figsize=(12.1, 4.9), constrained_layout=True, squeeze=False, sharex=True, sharey=True)
    sc = None
    with tempfile.TemporaryDirectory() as tmp:
        for ax, n in zip(axes[0], RUNS):
            case = load_json(need(raw_dir, f"{n}.json"))["case"]
            state = pathlib.Path(tmp) / f"{n}.bin"
            t_s, rows = csv_frame_to_state(need(raw_dir, f"step2_{n}/frame_4.csv"), state)
            if rows != summary["runs"][n]["ledger"]["active_end"]:
                sys.exit(f"{n}: frame_4.csv holds {rows} particles, the ledger {summary['runs'][n]['ledger']['active_end']}")
            sc, _, shown = rs.render_slice_panel(ax, state, case, plane="xy", color_by="speed", vmin=0.0, vmax=SPEED_VMAX)
            sc.set_cmap(blues)
            dp_mm = float(case["spacing_m"]) * 1e3
            hz_mm = float(case["housing"]["size_m"][2]) * 1e3
            ax.set_title(f"{n}, t = {t_s:.3f} s: {shown:,} of {rows:,} oil particles, |z − {hz_mm / 2:g} mm| ≤ {dp_mm:g} mm", fontsize=9.6, pad=5)
            ax.set_xlabel("x [mm]")
            fill_mm = float(case["fill_height_m"]) * 1e3
    axes[0, 0].set_ylabel("y [mm]")
    axes[0, 0].text(259, 206, "window", ha="right", va="center", fontsize=8, color=TEAL)
    axes[0, 0].text(8, fill_mm + 3, f"level at rest ({fill_mm:g} mm)", ha="left", va="bottom", fontsize=7.5, color=RED, zorder=6)
    cbar = fig.colorbar(sc, ax=list(axes[0]), label="oil speed [m/s]", shrink=0.82, pad=0.02, extend="max")
    cbar.set_ticks([0, 2, 4, 6, 8])
    fig.suptitle("M1-035 Step 2 at t = 3.0 s: oil within one spacing of the mid-depth plane, coloured by speed (a picture, not a verdict)",
                 fontsize=10.4, fontweight="bold")
    fig.savefig(out_png, dpi=140, metadata={"CreationDate": None})
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("raw_dir", nargs="?", default=DEFAULT_RAW, type=pathlib.Path)
    ap.add_argument("--no-slices", action="store_true")
    args = ap.parse_args()
    raw_dir = args.raw_dir.resolve()

    verdict = load_json(need(raw_dir, "verdict_3mm_2mm.json"))
    by_rec = {r["record"]: r for r in verdict["runs"]}
    runs = {n: analyse_run(raw_dir, n, by_rec[f"{n}.json"]) for n in RUNS}

    q3, q2 = (runs[n]["flow_1_3s_provisional"]["Q_mL_s"] for n in RUNS)
    rel = abs(q3 - q2) / q2 * 100.0
    used = {n: runs[n]["device_time"]["active_gpu_hours_step2_leg"] for n in RUNS}

    summary = {
        "assignment": "R26/A42",
        "item": "M1-035 Step 2: base_3mm and base_2mm from 0.30 s to 3.0 s",
        "basis": (
            "LLM-built, not expert-reviewed. Zero solver changes; scheme of validation/runs/M1-035/SCHEME.json (@100, beta = 0.02); "
            "program built at 601d43c. One run per spacing. Reference: Leprince F047, 177.5 mL/s measured (validation/runs/M1-050/RULES.md)"
        ),
        "always_said": verdict["always_said"],
        "verdict_py": {
            "file": "verdict_3mm_2mm.json",
            "verdict": verdict["verdict"],
            "reasons": verdict["reasons"],
            "measured_mL_s": verdict["measured_mL_s"],
            "U_exp_mL_s": verdict["U_exp_mL_s"],
            "reported_beside_mL_s": verdict["reported_beside_mL_s"],
            "per_run_status": {n: by_rec[f"{n}.json"]["status"] for n in RUNS},
        },
        "extension_to_5s": (
            "RULES.md: not steady over 1-3 s, so continue once to 5 s and use 3-5 s. The planner decided to go on; both runs continue "
            "from the 3.0 s states as R26/A50 (outputs in ext5/, not read here). Until then the 1-3 s figures are diagnostics."
        ),
        "speed_limit": (
            "In a case with circulation the speed limit (speed_guard_fraction x c0 = 10 m/s) does not stop the run: a particle above it "
            "is taken out in that step and counted (ledger 'excluded'). The run stops only when more than 1 % of the initial oil has been "
            "taken out. fastest_oil_m_s contains the last speed of such a particle. verdict.py reports both figures and judges neither."
        ),
        "spacing_comparison_1_3s_provisional": {
            "note": "Diagnostic only: neither run is steady over 1-3 s. The rule of 30 % is applied to the flows the rules accept (here: 3-5 s, if steady).",
            "Q_3mm_mL_s": q3,
            "Q_2mm_mL_s": q2,
            "abs_diff_mL_s": round(abs(q3 - q2), 4),
            "rel_diff_pct": round(rel, 2),
            "rel_diff_definition": "|Q(3) - Q(2)| / Q(2)",
            "threshold_pct": V.SWITCH * 100.0,
            "exceeds_30_pct": bool(rel > V.SWITCH * 100.0),
            "if_it_holds": "the assumption tests of Step 3 run at 2 mm instead of 3 mm",
        },
        "runs": runs,
        "device_time_total": {
            "active_gpu_hours_step2_legs": round(sum(used.values()), 4),
            "cap_of_the_packet_h": GPU_CAP_H,
            "over_the_cap_h": round(sum(used.values()) - GPU_CAP_H, 4),
            "active_gpu_hours_0_3s_both": round(sum(runs[n]["device_time"]["active_gpu_hours_0_3s"] for n in RUNS), 4),
        },
        "open": [
            "base_3mm and base_2mm from 3.0 to 5.0 s, then verdict.py on 3-5 s (R26/A50)",
            "base_1.5mm to 3.0 s (R26/A46)",
            "the assumption tests of Steps 3 and 4 (RULES.md)",
        ],
    }

    (HERE / "step2_3mm_2mm_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    (HERE / "step2_3mm_2mm_raw_sha256.txt").write_text(step2_sha256(raw_dir))
    render_results_plot(raw_dir, summary, HERE / "step2_3mm_2mm_results.png")
    if not args.no_slices:
        render_slices(raw_dir, summary, HERE / "step2_3mm_2mm_slices_3s.png")
    print("wrote step2_3mm_2mm_summary.json, step2_3mm_2mm_raw_sha256.txt, step2_3mm_2mm_results.png" + ("" if args.no_slices else ", step2_3mm_2mm_slices_3s.png"))


if __name__ == "__main__":
    main()
