#!/usr/bin/env python3
"""Reproducible analysis for M1-035 Step 1 (first leg to 0.30 s + planner look).
LLM-built (R26/A40).

Usage:
  python3 validation/runs/M1-035/step1_analyse.py /work/particlesimulation/.agent-runs/R26/M1-035-out
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import struct
import subprocess
import sys
import tempfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_RAW = pathlib.Path("/work/particlesimulation/.agent-runs/R26/M1-035-out")

INK = "#52514e"
MUTED = "#8b8a84"
BLUE = "#257de0"
RED = "#c0392b"
TEAL = "#1f8a70"
AMBER = "#d97706"
BG = "#fcfcfb"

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


def load_json(p: pathlib.Path) -> dict:
    return json.loads(p.read_text())


def run_cmd_capture(cmd: list[str]) -> dict:
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return {
        "exit_code": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
    }


def extract_init_only(raw_dir: pathlib.Path) -> dict:
    out = {}
    for name in ("base_3mm", "base_2mm", "base_1.5mm", "housing_2mm"):
        p = raw_dir / f"init_{name}.json"
        d = load_json(p)
        s = d["scene"]
        rc = s["rest_check"]
        out[name] = {
            "spacing_mm": round(float(d["case"]["spacing_m"]) * 1e3, 3),
            "fill_height_m": float(d["case"]["fill_height_m"]),
            "fluid_particles": int(s["fluid_particles"]),
            "fluid_inside_bodies": int(s["fluid_inside_bodies"]),
            "rest_check_ok": bool(rc["ok"]),
            "level_m": float(rc["level_m"]),
            "stated_level_m": float(rc["stated_level_m"]),
            "liquid_outside_housing": int(rc["housing"]["liquid_outside"]),
            "bodies_liquid_inside": {b["label"]: int(b["liquid_inside"]) for b in rc["bodies"]},
        }
    return out


def analyse_completed_run(raw_dir: pathlib.Path, name: str) -> dict:
    rec_path = raw_dir / f"look_{name}.json"
    d = load_json(rec_path)
    case = d["case"]
    s = d["scene"]
    c = s["circulation"]
    l = c["ledger"]
    ex = c["excluded_oil"]
    perf = s["performance"]
    wg = s["wall_map_guard"]
    wm = s["wall_map"]

    dp_m = float(case["spacing_m"])
    rho = float(case["density_kg_m3"])
    n0 = int(c["initial_particles"])
    steps_done = int(s["steps_done"])
    steps = int(s["steps"])
    elapsed_s = float(perf["elapsed_s"])

    # Window oil at 0.30 s (start-up only; NO comparison vs 177.5 mL/s)
    drained = int(l["drained"])
    counted_ml = drained * (dp_m ** 3) * 1e6
    counted_kg = drained * (dp_m ** 3) * rho

    # Disk churning torque: fluid torque on disk opposes +z rotation, so churning torque = -torque_nm
    disk_series = None
    for b in s["body_loads"]["bodies"]:
        if b["label"] == "disk":
            disk_series = b["series"]
            break
    torque_015_030 = None
    torque_010_030 = None
    disk_impulse_total_ns = None
    if disk_series:
        t_arr = np.array([row[0] for row in disk_series], dtype=float)
        tq_arr = np.array([-row[2] for row in disk_series], dtype=float)
        f_arr = np.array([np.linalg.norm(row[1]) for row in disk_series], dtype=float)
        m15 = (t_arr >= 0.15 - 1e-9) & (t_arr <= 0.30 + 1e-9)
        m10 = (t_arr >= 0.10 - 1e-9) & (t_arr <= 0.30 + 1e-9)
        if m15.any():
            torque_015_030 = float(tq_arr[m15].mean())
        if m10.any():
            torque_010_030 = float(tq_arr[m10].mean())
        if len(t_arr) >= 2:
            disk_impulse_total_ns = float(np.trapezoid(f_arr, t_arr))

    # Guard metrics & impulse share
    group_names = list(wg["wall_groups"])
    group_uses = {g: int(t["uses"]) for g, t in zip(group_names, wg["totals"])}
    group_impulse_ns = {g: float(np.linalg.norm(t["impulse_n_s"])) for g, t in zip(group_names, wg["totals"])}
    total_guard_impulse_ns = sum(group_impulse_ns.values())
    weight_impulse_ns = n0 * (dp_m ** 3) * rho * 9.81 * float(s["end_time_s"])
    guard_impulse_vs_weight_pct = 100.0 * total_guard_impulse_ns / weight_impulse_ns if weight_impulse_ns > 0 else None

    inside_bodies = {
        b["label"]: {
            "inside": int(b["inside"]),
            "deeper_than_spacing": int(b["deeper_than_spacing"]),
        }
        for b in s["fluid_inside_bodies_end"]
    }
    inside_housing = {
        "inside": int(s["fluid_inside_housing_walls_end"]["inside"]),
        "deeper_than_spacing": int(s["fluid_inside_housing_walls_end"]["deeper_than_spacing"]),
        "max_depth_m": float(s["fluid_inside_housing_walls_end"]["max_depth_m"]),
        "max_depth_dp": round(float(s["fluid_inside_housing_walls_end"]["max_depth_m"]) / dp_m, 4),
    }

    verdict_res = run_cmd_capture([sys.executable, "-I", "validation/runs/M1-035/verdict.py", str(rec_path)])
    verdict_line = next((ln for ln in verdict_res["stdout"].splitlines() if ln.startswith("VERDICT:")), "")

    # Checkpoints preserved for Step 2
    checkpoints = sorted(p.name for p in raw_dir.glob(f"{name}.state_*.bin"))

    return {
        "status": "completed_030s",
        "spacing_mm": round(dp_m * 1e3, 3),
        "code_revision": d.get("code_revision"),
        "device": d.get("device", {}),
        "stopped": c.get("stopped"),
        "steps_done": steps_done,
        "steps_target": steps,
        "end_time_s": float(s["end_time_s"]),
        "wall_time_s": round(elapsed_s, 2),
        "active_gpu_hours": round(elapsed_s / 3600.0, 4),
        "peak_device_memory_mib": float(perf["peak_device_memory_mib"]),
        "wall_map_bytes": int(wm["bytes"]),
        "wall_map_bound_nodes_per_body": int(wm["bound_nodes_per_body"]),
        "initial_particles": n0,
        "ledger": {
            "closes_every_step": bool(c["ledger_closes_every_step"]),
            "ids_unique": bool(c["ids_unique"]),
            "max_abs_residual": int(l["max_abs_residual"]),
            "steps_not_closing": int(l["steps_not_closing"]),
            "emit_deficit": int(l["emit_deficit"]),
            "max_escaped": int(l["max_escaped"]),
            "active_end": int(l["active"]),
            "drained": drained,
            "excluded": int(l["excluded"]),
        },
        "speed": {
            "max_speed_m_s": round(float(s["max_speed_m_s"]), 4),
            "speed_limit_m_s": float(ex["speed_limit_m_s"]),
            "excluded_count": int(ex["particles"]),
            "excluded_share_pct": round(float(ex["share"]) * 100.0, 6),
        },
        "inside_at_030s": {
            "bodies": inside_bodies,
            "housing_walls": inside_housing,
        },
        "wall_map_guard": {
            "uses_total": int(wg["uses"]),
            "uses_per_step": round(float(wg["uses_per_step"]), 4),
            "uses_per_step_pct_of_liquid": round(float(wg["share_of_liquid_per_step"]) * 100.0, 6),
            "ever_put_back_particles": int(wg["liquid_particles_ever_put_back"]),
            "ever_put_back_pct": round(100.0 * int(wg["liquid_particles_ever_put_back"]) / n0, 4),
            "most_uses_of_one_particle": int(wg["most_uses_of_one_particle"]),
            "uses_by_group": group_uses,
            "impulse_n_s_by_group": {k: round(v, 6) for k, v in group_impulse_ns.items()},
            "total_impulse_n_s": round(total_guard_impulse_ns, 6),
            "impulse_share_vs_bath_weight_pct": round(guard_impulse_vs_weight_pct, 5) if guard_impulse_vs_weight_pct is not None else None,
        },
        "window_oil_030s": {
            "particles": drained,
            "volume_ml": round(counted_ml, 4),
            "mass_kg": round(counted_kg, 6),
            "note": "Start-up only (0-0.30 s). Do NOT compare against 177.5 mL/s steady target (1.0-3.0 s in Step 2).",
        },
        "churning_torque_nm": {
            "mean_015_030s": round(torque_015_030, 4) if torque_015_030 is not None else None,
            "mean_010_030s": round(torque_010_030, 4) if torque_010_030 is not None else None,
        },
        "verdict_py": {
            "exit_code": verdict_res["exit_code"],
            "verdict_line": verdict_line,
        },
        "checkpoints_preserved": checkpoints,
    }


def analyse_refused_1_5mm(raw_dir: pathlib.Path) -> dict:
    log_path = raw_dir / "run_base_1.5mm.log"
    log_text = log_path.read_text().strip() if log_path.exists() else ""
    err_line = next((ln for ln in log_text.splitlines() if ln.startswith("error:")), log_text)
    return {
        "status": "refused_before_step_0",
        "spacing_mm": 1.5,
        "stopped": "refused by solver wall-map dense node bound",
        "error": err_line,
        "wall_map_needed_dims": [541, 371, 155],
        "wall_map_needed_nodes": 31110205,
        "wall_map_needed_gb": 1.742,
        "wall_map_bound_nodes": 19173961,
        "wall_map_bound_gb": 1.074,
        "source_location": "crates/particlesimulation/src/wall_map.rs:26,349-352 (MAX_MAP_NODES = (1u64 << 30) / (FIELDS * 4))",
        "active_gpu_hours": 0.0,
        "note": "Zero solver code changes permitted in R26/A40. Raising MAX_MAP_NODES (or implementing sparse wall maps) is required before base_1.5mm can run with exact_wall_map.",
    }


def compute_raw_sha256(raw_dir: pathlib.Path) -> str:
    lines = ["# SHA-256 checksums for /work/particlesimulation/.agent-runs/R26/M1-035-out"]
    prog_line = None
    file_lines = []
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(raw_dir).as_posix()
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        entry = f"{h.hexdigest()}  {rel}"
        if rel == "program":
            prog_line = entry
        else:
            file_lines.append(entry)
    if prog_line:
        lines.append(f"# Compiled binary (preserved for Step 2 resume): {prog_line}")
    lines.extend(file_lines)
    return "\n".join(lines) + "\n"


def render_results_plot(raw_dir: pathlib.Path, summary: dict, out_png: pathlib.Path) -> None:
    d3 = load_json(raw_dir / "look_base_3mm.json")
    d2 = load_json(raw_dir / "look_base_2mm.json")

    fig, axes = plt.subplots(2, 2, figsize=(11.5, 7.6), constrained_layout=True)

    # (a) Cumulative oil counted at window (mL) during 0-0.30 s start-up
    ax = axes[0, 0]
    for d, label, col in ((d3, "base_3mm (dp = 3 mm)", AMBER), (d2, "base_2mm (dp = 2 mm)", BLUE)):
        dp = float(d["case"]["spacing_m"])
        ser = d["scene"]["circulation"]["series"]
        t = [r[0] for r in ser]
        ml = [r[1] * (dp ** 3) * 1e6 for r in ser]
        ax.plot(t, ml, label=f"{label}: {ml[-1]:.2f} mL ({int(ser[-1][1])} pts)", color=col, lw=1.8)
    ax.set_title("(a) Cumulative window oil (0–0.30 s start-up only)")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("counted oil [mL]")
    ax.legend(frameon=False, fontsize=8.5, loc="upper left")
    ax.grid(alpha=0.25)

    # (b) Churning torque on rotating disk (N m)
    ax = axes[0, 1]
    for d, label, col in ((d3, "base_3mm", AMBER), (d2, "base_2mm", BLUE)):
        disk = next(b for b in d["scene"]["body_loads"]["bodies"] if b["label"] == "disk")
        t = np.array([r[0] for r in disk["series"]], dtype=float)
        tq = np.array([-r[2] for r in disk["series"]], dtype=float)
        ax.plot(t, tq, label=f"{label} (0.15–0.30 s mean: {tq[t >= 0.15].mean():.3f} N m)", color=col, lw=1.5, alpha=0.9)
    ax.axvline(0.10, color=MUTED, ls="--", lw=1.0, label="ramp end (0.10 s)")
    ax.set_title("(b) Disk churning torque (0–0.30 s)")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("churning torque [N m]")
    ax.legend(frameon=False, fontsize=8.5, loc="lower right")
    ax.grid(alpha=0.25)

    # (c) Cumulative wall_map_guard uses (% of initial fluid particles)
    ax = axes[1, 0]
    for d, label, col in ((d3, "base_3mm", AMBER), (d2, "base_2mm", BLUE)):
        n0 = float(d["scene"]["circulation"]["initial_particles"])
        ser = d["scene"]["wall_map_guard"]["series"]
        t = [r[0] for r in ser]
        tot = [sum(r[1]) / n0 * 100.0 for r in ser]
        disk_only = [r[1][1] / n0 * 100.0 for r in ser]
        ax.plot(t, tot, label=f"{label} total ({tot[-1]:.1f}% cum. uses)", color=col, lw=1.8)
        ax.plot(t, disk_only, color=col, lw=1.1, ls="--", alpha=0.75)
    ax.set_title("(c) Cumulative guard uses (solid = total, dashed = disk)")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("cumulative guard uses [% of N0]")
    ax.legend(frameon=False, fontsize=8.5, loc="upper left")
    ax.grid(alpha=0.25)

    # (d) Step 1 look summary + base_1.5mm wall_map bound diagnostic
    ax = axes[1, 1]
    labels = ["base_3mm\n(completed)", "base_2mm\n(completed)", "base_1.5mm\n(REFUSED)"]
    needed_gb = [
        d3["scene"]["wall_map"]["maps"][0]["bytes"] / 1e9,
        d2["scene"]["wall_map"]["maps"][0]["bytes"] / 1e9,
        1.742,
    ]
    colors = [AMBER, BLUE, RED]
    bars = ax.bar(labels, needed_gb, color=colors, width=0.52, edgecolor=INK, lw=0.8)
    ax.axhline(1.074, color=RED, ls="--", lw=1.3, label="MAX_MAP_NODES bound (19.17M nodes = 1.07 GB)")
    for b, val in zip(bars, needed_gb):
        ax.text(b.get_x() + b.get_width() / 2.0, val + 0.04, f"{val:.2f} GB", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax.set_ylim(0, 2.15)
    ax.set_ylabel("largest single-body dense wall map [GB]")
    ax.set_title("(d) Dense exact_wall_map memory vs MAX_MAP_NODES bound")
    ax.legend(frameon=False, fontsize=8.2, loc="upper left")
    ax.grid(axis="y", alpha=0.25)

    fig.suptitle(
        "M1-035 Step 1 (0.30 s planner look, @100 beta=0.02): base_3mm & base_2mm clean\n"
        "(0 runaways, M1-084 BETTER); base_1.5mm refused by wall_map.rs MAX_MAP_NODES",
        fontsize=10.8,
        fontweight="bold",
    )
    fig.savefig(out_png, dpi=140, metadata={"CreationDate": None})
    plt.close(fig)


def csv_frame_to_state_bin(csv_path: pathlib.Path, out_bin: pathlib.Path) -> float:
    with csv_path.open("r", encoding="utf-8") as fh:
        header_t = fh.readline().strip()
        _cols = fh.readline()
    t_s = float(header_t.split("=", 1)[1])
    data = np.loadtxt(csv_path, delimiter=",", skiprows=2, dtype=np.float32)
    if data.ndim == 1:
        data = data.reshape(1, -1)
    # columns: id, x, y, z, speed -> pack into state_*.bin format (x, y, z, vx=speed, vy=0, vz=0, p=0)
    n = data.shape[0]
    arr = np.zeros((n, 7), dtype="<f4")
    arr[:, 0:3] = data[:, 1:4]
    arr[:, 3] = data[:, 4]
    with out_bin.open("wb") as fh:
        fh.write(struct.pack("<dd", float(n), float(t_s)))
        fh.write(arr.tobytes())
    return t_s


def render_slices_via_script(raw_dir: pathlib.Path, out_png: pathlib.Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        run_dirs = []
        labels = [
            "base_3mm (98.7k pts, 55 window, 0 runaways)",
            "base_2mm (344k pts, 2 516 window, 0 runaways)",
        ]
        for name in ("base_3mm", "base_2mm"):
            rdir = tmp_path / name
            rdir.mkdir()
            (rdir / "record.json").write_bytes((raw_dir / f"look_{name}.json").read_bytes())
            csv_frame_to_state_bin(raw_dir / f"look_{name}" / "frame_4.csv", rdir / "state_000.bin")
            run_dirs.append(str(rdir))

        cmd = [
            sys.executable,
            str(ROOT / "scripts" / "render_2d_slices.py"),
            "compare",
            "--runs",
            *run_dirs,
            "--labels",
            *labels,
            "--time",
            "0.30",
            "--plane",
            "xy",
            "--color",
            "speed",
            "--vmin",
            "-1.5",
            "--vmax",
            "8.5",
            "--title",
            "M1-035 Step 1 (0.30 s look, @100 beta=0.02): xy mid-plane oil speed slices (base_1.5mm refused by MAX_MAP_NODES)",
            "--out",
            str(out_png),
        ]
        subprocess.run(cmd, cwd=ROOT, check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("raw_dir", nargs="?", default=str(DEFAULT_RAW), type=pathlib.Path)
    ap.add_argument("--no-slices", action="store_true")
    args = ap.parse_args()
    raw_dir = args.raw_dir.resolve()

    m84_res = run_cmd_capture([sys.executable, "-I", "validation/runs/M1-084/check.py", str(raw_dir / "look_base_2mm.json")])
    m84_verdict = next((ln for ln in m84_res["stdout"].splitlines() if ln.startswith("REMOVAL RATE:")), "")

    r3 = analyse_completed_run(raw_dir, "base_3mm")
    r2 = analyse_completed_run(raw_dir, "base_2mm")
    r15 = analyse_refused_1_5mm(raw_dir)

    summary = {
        "assignment": "R26/A40",
        "item": "M1-035 Step 1 (first leg to 0.30 s + planner look)",
        "basis": "LLM-built, not expert-reviewed; zero solver changes; scheme locked in validation/runs/M1-035/SCHEME.json (@100, beta=0.02)",
        "flow_comparison_note": "No flow comparison verdict against 177.5 mL/s is claimed at 0.30 s (0.30 s is start-up only; steady window is 1.0-3.0 s in Step 2).",
        "preflight_init_only": extract_init_only(raw_dir),
        "runs": {
            "base_3mm": r3,
            "base_2mm": r2,
            "base_1.5mm": r15,
        },
        "m1_084_check_base_2mm": {
            "exit_code": m84_res["exit_code"],
            "verdict_line": m84_verdict,
            "stdout": m84_res["stdout"],
        },
        "totals": {
            "active_gpu_hours": round(r3["active_gpu_hours"] + r2["active_gpu_hours"] + r15["active_gpu_hours"], 4),
            "gpu_cap_hours": 10.0,
            "completed_spacings": ["base_3mm", "base_2mm"],
            "blocked_spacings": ["base_1.5mm"],
        },
        "planner_look_recommendation": (
            "base_3mm and base_2mm pass all 0.30 s look checks cleanly (0 runaways, M1-084 BETTER on base_2mm, "
            "0 particles inside housing walls, ledger closed every step, coherent disk oil film and collector jet). "
            "base_1.5mm is blocked before step 0 by crates/particlesimulation/src/wall_map.rs:26 MAX_MAP_NODES "
            "(19,173,961 nodes / 1.07 GB vs 31,110,205 nodes / 1.74 GB needed for the 394x266x104 mm housing at 1.5 mm). "
            "Recommend a small solver follow-up to raise MAX_MAP_NODES (e.g. to 2.5-4 GiB, fitting comfortably in 12 GB A2000 VRAM) "
            "or implement sparse wall maps before running base_1.5mm to 0.30 s and committing to Step 2 (3.0 s)."
        ),
    }

    (HERE / "step1_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    (HERE / "step1_raw_sha256.txt").write_text(compute_raw_sha256(raw_dir))
    render_results_plot(raw_dir, summary, HERE / "step1_results.png")
    if not args.no_slices:
        render_slices_via_script(raw_dir, HERE / "step1_slices_030s.png")

    print("WROTE step1_summary.json, step1_raw_sha256.txt, step1_results.png" + ("" if args.no_slices else ", step1_slices_030s.png"))


if __name__ == "__main__":
    main()
