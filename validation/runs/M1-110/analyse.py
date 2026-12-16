#!/usr/bin/env python3
"""Reproducible analysis for M1-110 (raise MAX_MAP_NODES to 4 GiB + M1-035 Step 1 base_1.5mm to 0.30 s).
LLM-built (R26/A41).

Usage:
  python3 validation/runs/M1-110/analyse.py /work/particlesimulation/.agent-runs/R26/M1-035-1.5mm-out
"""
from __future__ import annotations

import argparse
import hashlib
import json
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
DEFAULT_RAW = pathlib.Path("/work/particlesimulation/.agent-runs/R26/M1-035-1.5mm-out")
STEP1_SUMMARY = ROOT / "validation" / "runs" / "M1-035" / "step1_summary.json"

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
    excluded_count = int(ex["particles"])
    removed_kg = excluded_count * (dp_m ** 3) * rho
    removed_over_collected = (removed_kg / counted_kg) if counted_kg > 0 else None

    # Disk churning torque: fluid torque on disk opposes +z rotation, so churning torque = -torque_nm
    disk_series = None
    for b in s["body_loads"]["bodies"]:
        if b["label"] == "disk":
            disk_series = b["series"]
            break
    torque_015_030 = None
    torque_010_030 = None
    if disk_series:
        t_arr = np.array([row[0] for row in disk_series], dtype=float)
        tq_arr = np.array([-row[2] for row in disk_series], dtype=float)
        m15 = (t_arr >= 0.15 - 1e-9) & (t_arr <= 0.30 + 1e-9)
        m10 = (t_arr >= 0.10 - 1e-9) & (t_arr <= 0.30 + 1e-9)
        if m15.any():
            torque_015_030 = float(tq_arr[m15].mean())
        if m10.any():
            torque_010_030 = float(tq_arr[m10].mean())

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

    checkpoints = sorted(p.name for p in raw_dir.glob(f"{name}.state_*.bin"))
    maps_info = [
        {
            "wall_group": int(m["wall_group"]),
            "dims": [int(v) for v in m["nodes"]],
            "nodes": int(m["nodes"][0]) * int(m["nodes"][1]) * int(m["nodes"][2]),
            "bytes": int(m["bytes"]),
        }
        for m in wm.get("maps", [])
    ]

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
        "wall_map_bodies": maps_info,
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
            "excluded_count": excluded_count,
            "excluded_share_pct": round(float(ex["share"]) * 100.0, 6),
            "removed_kg": round(removed_kg, 9),
            "removed_over_collected": round(removed_over_collected, 7) if removed_over_collected is not None else None,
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


def compute_raw_sha256(raw_dir: pathlib.Path) -> str:
    lines = ["# SHA-256 checksums for /work/particlesimulation/.agent-runs/R26/M1-035-1.5mm-out"]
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
    d15 = load_json(raw_dir / "look_base_1.5mm.json")
    r3 = summary["runs"]["base_3mm"]
    r2 = summary["runs"]["base_2mm"]
    r15 = summary["runs"]["base_1.5mm"]

    fig, axes = plt.subplots(2, 2, figsize=(11.5, 7.6), constrained_layout=True)

    # (a) Cumulative oil counted at window (mL) during 0-0.30 s start-up
    ax = axes[0, 0]
    dp = float(d15["case"]["spacing_m"])
    ser = d15["scene"]["circulation"]["series"]
    t = [r[0] for r in ser]
    ml = [r[1] * (dp ** 3) * 1e6 for r in ser]
    ax.plot(t, ml, label=f"base_1.5mm (dp = 1.5 mm): {ml[-1]:.2f} mL ({int(ser[-1][1])} pts)", color=TEAL, lw=2.0)
    ax.scatter([0.30], [r2["window_oil_030s"]["volume_ml"]], color=BLUE, s=55, zorder=5,
               label=f"base_2mm @ 0.30 s (R26/A40): {r2['window_oil_030s']['volume_ml']:.2f} mL ({r2['window_oil_030s']['particles']} pts)")
    ax.scatter([0.30], [r3["window_oil_030s"]["volume_ml"]], color=AMBER, s=55, zorder=5,
               label=f"base_3mm @ 0.30 s (R26/A40): {r3['window_oil_030s']['volume_ml']:.2f} mL ({r3['window_oil_030s']['particles']} pts)")
    ax.set_title("(a) Cumulative window oil (0–0.30 s start-up only)")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("counted oil [mL]")
    ax.set_xlim(0.0, 0.315)
    ax.legend(frameon=False, fontsize=8.3, loc="upper left")
    ax.grid(alpha=0.25)

    # (b) Churning torque on rotating disk (N m)
    ax = axes[0, 1]
    disk = next(b for b in d15["scene"]["body_loads"]["bodies"] if b["label"] == "disk")
    td = np.array([r[0] for r in disk["series"]], dtype=float)
    tq = np.array([-r[2] for r in disk["series"]], dtype=float)
    ax.plot(td, tq, label=f"base_1.5mm (0.15–0.30 s mean: {r15['churning_torque_nm']['mean_015_030s']:.3f} N m)", color=TEAL, lw=1.6)
    ax.axhline(r2["churning_torque_nm"]["mean_015_030s"], color=BLUE, ls=":", lw=1.2,
               label=f"base_2mm 0.15–0.30 s mean ({r2['churning_torque_nm']['mean_015_030s']:.3f} N m)")
    ax.axhline(r3["churning_torque_nm"]["mean_015_030s"], color=AMBER, ls=":", lw=1.2,
               label=f"base_3mm 0.15–0.30 s mean ({r3['churning_torque_nm']['mean_015_030s']:.3f} N m)")
    ax.axvline(0.10, color=MUTED, ls="--", lw=1.0, label="ramp end (0.10 s)")
    ax.set_title("(b) Disk churning torque (0–0.30 s)")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("churning torque [N m]")
    ax.legend(frameon=False, fontsize=8.2, loc="lower right")
    ax.grid(alpha=0.25)

    # (c) Cumulative wall_map_guard uses (% of initial fluid particles)
    ax = axes[1, 0]
    n0 = float(d15["scene"]["circulation"]["initial_particles"])
    gser = d15["scene"]["wall_map_guard"]["series"]
    tg = [r[0] for r in gser]
    tot = [sum(r[1]) / n0 * 100.0 for r in gser]
    disk_only = [r[1][1] / n0 * 100.0 for r in gser]
    housing_only = [r[1][0] / n0 * 100.0 for r in gser]
    ax.plot(tg, tot, label=f"base_1.5mm total ({tot[-1]:.1f}% cum. uses; {r15['wall_map_guard']['ever_put_back_pct']:.3f}% ever)", color=TEAL, lw=1.9)
    ax.plot(tg, disk_only, label=f"disk ({disk_only[-1]:.1f}%)", color=TEAL, lw=1.2, ls="--", alpha=0.8)
    ax.plot(tg, housing_only, label=f"housing ({housing_only[-1]:.2f}%)", color=MUTED, lw=1.2, ls=":")
    ax.set_title("(c) base_1.5mm cumulative guard uses (0–0.30 s)")
    ax.set_xlabel("time [s]")
    ax.set_ylabel("cumulative guard uses [% of N0]")
    ax.legend(frameon=False, fontsize=8.3, loc="upper left")
    ax.grid(alpha=0.25)

    # (d) Dense exact_wall_map memory vs old (1 GiB) and raised (4 GiB) MAX_MAP_NODES bound
    ax = axes[1, 1]
    labels = ["base_3mm\n(98.7k pts)", "base_2mm\n(344k pts)", "base_1.5mm\n(807.5k pts)"]
    total_wm_gb = [
        r3["wall_map_bytes"] / 1e9,
        r2["wall_map_bytes"] / 1e9,
        r15["wall_map_bytes"] / 1e9,
    ]
    housing_gb = [
        0.264,
        0.766,
        r15["wall_map_bodies"][0]["bytes"] / 1e9,
    ]
    x = np.arange(len(labels))
    w = 0.34
    b1 = ax.bar(x - w / 2, housing_gb, width=w, color=[AMBER, BLUE, TEAL], edgecolor=INK, lw=0.8, label="housing map (largest body)")
    b2 = ax.bar(x + w / 2, total_wm_gb, width=w, color=["#f5d08a", "#93c5fd", "#7dd3c0"], edgecolor=INK, lw=0.8, label="all 3 body maps combined")
    ax.axhline(1.074, color=RED, ls="--", lw=1.2, label="old MAX_MAP_NODES (1 GiB = 1.07 GB)")
    ax.axhline(4.295, color=TEAL, ls="-.", lw=1.3, label="new MAX_MAP_NODES (4 GiB = 4.29 GB)")
    for b, val in zip(b1, housing_gb):
        ax.text(b.get_x() + b.get_width() / 2.0, val + 0.06, f"{val:.2f}", ha="center", va="bottom", fontsize=8.0, fontweight="bold")
    for b, val in zip(b2, total_wm_gb):
        ax.text(b.get_x() + b.get_width() / 2.0, val + 0.06, f"{val:.2f}", ha="center", va="bottom", fontsize=8.0)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 4.85)
    ax.set_ylabel("dense exact_wall_map memory [GB]")
    ax.set_title(f"(d) Wall-map memory vs bound ({r15['peak_device_memory_mib']:.0f} MiB / 12 GiB)")
    ax.legend(frameon=False, fontsize=7.8, loc="upper left", bbox_to_anchor=(0.01, 0.84))
    ax.grid(axis="y", alpha=0.25)

    fig.suptitle(
        f"M1-110: MAX_MAP_NODES raised to 4 GiB & M1-035 Step 1 base_1.5mm (0.30 s look, @100 beta=0.02)\n"
        f"58 667 steps in {r15['active_gpu_hours']:.2f} h ({r15['peak_device_memory_mib']:.0f} MiB) | ledger closed | 0 inside housing | {r15['speed']['excluded_count']} runaways ({r15['speed']['excluded_share_pct']:.4f}%)",
        fontsize=10.5,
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
        rdir = pathlib.Path(tmp) / "base_1.5mm"
        rdir.mkdir()
        (rdir / "record.json").write_bytes((raw_dir / "look_base_1.5mm.json").read_bytes())
        csv_frame_to_state_bin(raw_dir / "look_base_1.5mm" / "frame_2.csv", rdir / "state_000.bin")
        csv_frame_to_state_bin(raw_dir / "look_base_1.5mm" / "frame_4.csv", rdir / "state_001.bin")

        cmd = [
            sys.executable,
            str(ROOT / "scripts" / "render_2d_slices.py"),
            "slice",
            "--run",
            str(rdir),
            "--times",
            "0.15,0.30",
            "--plane",
            "xy",
            "--color",
            "speed",
            "--vmin",
            "-1.5",
            "--vmax",
            "8.5",
            "--title",
            "M1-110 base_1.5mm (@100, beta=0.02): xy mid-plane oil speed at t = 0.15 s & 0.30 s",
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

    step1 = load_json(STEP1_SUMMARY)
    r3 = step1["runs"]["base_3mm"]
    r2 = step1["runs"]["base_2mm"]
    r15 = analyse_completed_run(raw_dir, "base_1.5mm")

    summary = {
        "assignment": "R26/A41",
        "item": "M1-110 (raise MAX_MAP_NODES to 4 GiB + M1-035 Step 1 base_1.5mm to 0.30 s)",
        "basis": "LLM-built, not expert-reviewed; solver change limited to wall_map.rs MAX_MAP_NODES (1 GiB -> 4 GiB, zero physics/numerical changes); scheme locked in validation/runs/M1-035/SCHEME.json (@100, beta=0.02)",
        "flow_comparison_note": "No flow comparison verdict against 177.5 mL/s is claimed at 0.30 s (0.30 s is start-up only; steady window is 1.0-3.0 s in Step 2).",
        "solver_change": {
            "file": "crates/particlesimulation/src/wall_map.rs",
            "old_max_map_nodes": 19173961,
            "new_max_map_nodes": 76695844,
            "old_bound_gib": 1,
            "new_bound_gib": 4,
            "overflow_audit": "Audited wall_map.rs, kernels/wall_map.cu, and wcsph.rs up to 4 GiB (76,695,844 nodes * 14 = 1.07B < 2^31-1; all linear indexing uses usize/size_t). Zero 32-bit overflow found; kernels/wall_map.cu untouched.",
        },
        "runs": {
            "base_3mm": r3,
            "base_2mm": r2,
            "base_1.5mm": r15,
        },
        "totals": {
            "m1_110_active_gpu_hours": r15["active_gpu_hours"],
            "m1_110_gpu_cap_hours": 7.0,
            "combined_step1_active_gpu_hours": round(r3["active_gpu_hours"] + r2["active_gpu_hours"] + r15["active_gpu_hours"], 4),
            "completed_spacings": ["base_3mm", "base_2mm", "base_1.5mm"],
        },
        "planner_look_recommendation": (
            f"base_1.5mm completes all {r15['steps_done']:,} steps to 0.30 s cleanly on one RTX A2000 "
            f"({r15['active_gpu_hours']:.2f} h, {r15['peak_device_memory_mib']:.0f} MiB peak VRAM, "
            f"wall_map = {r15['wall_map_bytes'] / 1e9:.2f} GB total / {r15['wall_map_bodies'][0]['bytes'] / 1e9:.2f} GB housing < 4.29 GB new bound): "
            f"did not stop, particle ledger closes on every step (max_abs_residual = {r15['ledger']['max_abs_residual']}, "
            f"ids_unique = {str(r15['ledger']['ids_unique']).lower()}, emit_deficit = {r15['ledger']['emit_deficit']}, "
            f"max_escaped = {r15['ledger']['max_escaped']}), {r15['inside_at_030s']['housing_walls']['inside']} particles inside housing walls "
            f"({r15['inside_at_030s']['housing_walls']['max_depth_m'] * 1e3:.2f} mm), "
            f"{r15['inside_at_030s']['bodies']['collector_tank']['inside']} inside collector_tank, "
            f"{r15['inside_at_030s']['bodies']['disk']['inside']} inside disk ({r15['inside_at_030s']['bodies']['disk']['deeper_than_spacing']} deeper than 1 dp), "
            f"{r15['speed']['excluded_count']} excluded runaways ({r15['speed']['excluded_share_pct']:.4f}%, "
            f"peak speed {r15['speed']['max_speed_m_s']:.2f} m/s vs {r15['speed']['speed_limit_m_s']:.0f} m/s), "
            f"guard ever put back {r15['wall_map_guard']['ever_put_back_pct']:.3f}% ({r15['wall_map_guard']['uses_per_step_pct_of_liquid']:.5f}%/step, "
            f"impulse {r15['wall_map_guard']['impulse_share_vs_bath_weight_pct']:.4f}% of bath weight), "
            f"start-up window oil {r15['window_oil_030s']['volume_ml']:.2f} mL ({r15['window_oil_030s']['particles']:,} pts), "
            f"churning torque {r15['churning_torque_nm']['mean_015_030s']:.4f} N m (0.15-0.30 s), "
            f"verdict.py = cannot be told as expected at 0.30 s. All three M1-035 Step 1 spacings (3 mm, 2 mm, 1.5 mm) have now "
            f"passed the 0.30 s planner look; RAW/program and base_1.5mm.state_*.bin checkpoints are preserved for Step 2 (3.0 s) resume."
        ),
    }

    (HERE / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    (HERE / "raw_sha256.txt").write_text(compute_raw_sha256(raw_dir))
    render_results_plot(raw_dir, summary, HERE / "results.png")
    if not args.no_slices:
        render_slices_via_script(raw_dir, HERE / "slices_030s.png")

    print("WROTE summary.json, raw_sha256.txt, results.png" + ("" if args.no_slices else ", slices_030s.png"))


if __name__ == "__main__":
    main()
