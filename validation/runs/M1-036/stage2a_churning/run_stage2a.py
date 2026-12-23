#!/usr/bin/env python3
"""M1-036 Stage 2a runner: FZG C-PT OP-10/OP-11 2.0/1.5 mm churning-loss shakedown & paired sensitivities.

LLM-built (R26/A118), not expert-reviewed.
Runs 6 cases in 3 bit-exact resumable legs (0.10, 0.30, 0.50 s) on one RTX A2000 (--device 0),
converts each leg's PSSTATE checkpoint to watch-format state_{000,001,002}.bin, runs
`validation/runs/M1-036/analyse.py`, copies the 5 tracked 6-panel slice PNGs, and writes
`validation/runs/M1-036/stage2a_churning/result.json` with a SHA-256 raw-output manifest.

If a case aborts on the solver speed guard (`max |u| > 0.1 c0`), `--diag-pre-abort` captures
3 pre-abort snapshots ending just before the first exceeding step so the abort mechanism,
wall_map_guard activity, and 6-panel 2D XY/XZ particle slices can be inspected without
loosening any solver or RULES.md limit.

Usage:
  # 1. Generate case JSONs (CPU-only)
  python3 validation/runs/M1-036/stage2a_churning/run_stage2a.py --generate-only

  # 2. Run on RTX A2000 via gq
  gq run -c gpu.a2000 -c cpu:2 -e 90m -n "M1-036 Stage 2a OP-10/OP-11 2.0/1.5mm (A118)" -- \
    python3 validation/runs/M1-036/stage2a_churning/run_stage2a.py

  # 3. Capture pre-abort diagnostics & 2D slices for any speed-guard aborted cases
  gq run -c gpu.a2000 -c cpu:2 -e 15m -n "M1-036 Stage 2a pre-abort diagnostics (A118)" -- \
    python3 validation/runs/M1-036/stage2a_churning/run_stage2a.py --diag-pre-abort

  # 4. Rebuild result.json and tracked PNGs from existing raw outputs
  python3 validation/runs/M1-036/stage2a_churning/run_stage2a.py --summarize-only
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
from typing import Any

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[3]
DEFAULT_DATA_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-036/stage2a_churning")
DEFAULT_BIN = REPO_ROOT / "target/release/particlesimulation"
BUILD_CASE = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
ANALYSE = REPO_ROOT / "validation/runs/M1-036/analyse.py"

LEG_TIMES_S: tuple[float, float, float] = (0.10, 0.30, 0.50)

CASES: list[dict[str, Any]] = [
    {
        "name": "op10_2mm",
        "op": "OP-10",
        "dp_mm": 2.0,
        "extra_flags": [],
        "track_png": False,
        "shakedown": True,
    },
    {
        "name": "op11_2mm",
        "op": "OP-11",
        "dp_mm": 2.0,
        "extra_flags": [],
        "track_png": True,
        "shakedown": False,
    },
    {
        "name": "op10_15mm",
        "op": "OP-10",
        "dp_mm": 1.5,
        "extra_flags": [],
        "track_png": True,
        "shakedown": False,
    },
    {
        "name": "op11_15mm",
        "op": "OP-11",
        "dp_mm": 1.5,
        "extra_flags": [],
        "track_png": True,
        "shakedown": False,
    },
    {
        "name": "op11_15mm_no_suction",
        "op": "OP-11",
        "dp_mm": 1.5,
        "extra_flags": ["--no-wall-suction"],
        "track_png": True,
        "shakedown": False,
    },
    {
        "name": "op11_15mm_monaghan_central",
        "op": "OP-11",
        "dp_mm": 1.5,
        "extra_flags": ["--monaghan-central"],
        "track_png": True,
        "shakedown": False,
    },
]

SPEED_GUARD_RE = re.compile(
    r"dt = ([0-9.eE+-]+) s.*?"
    r"max \|u\| = ([0-9.eE+-]+) m/s exceeds ([0-9.eE+-]+) c0 = ([0-9.eE+-]+) m/s at step (\d+)"
    r"(?:; first exceeding particle (\d+) at step (\d+))?",
    re.S,
)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_head_sha() -> str:
    out = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True)
    return out.strip()


def query_nvidia_smi() -> dict[str, Any]:
    cmd = [
        "nvidia-smi",
        "--query-gpu=name,pci.bus_id,clocks.current.graphics,temperature.gpu",
        "--format=csv",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        lines = [line.strip() for line in proc.stdout.strip().splitlines() if line.strip()]
        return {
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
            "csv_lines": lines,
        }
    except Exception as exc:  # pragma: no cover
        return {
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
            "error": str(exc),
        }


def parse_speed_guard_abort(stderr_text: str) -> dict[str, Any] | None:
    m = SPEED_GUARD_RE.search(stderr_text)
    if not m:
        return None
    dt_s = float(m.group(1))
    max_u = float(m.group(2))
    frac = float(m.group(3))
    limit_u = float(m.group(4))
    abort_step = int(m.group(5))
    first_pid = int(m.group(6)) if m.group(6) is not None else None
    first_step = int(m.group(7)) if m.group(7) is not None else None
    return {
        "dt_s": dt_s,
        "max_u_m_s": max_u,
        "speed_guard_fraction": frac,
        "speed_limit_m_s": limit_u,
        "abort_step": abort_step,
        "abort_time_s": abort_step * dt_s,
        "first_exceed_particle": first_pid,
        "first_exceed_step": first_step,
        "first_exceed_time_s": first_step * dt_s if first_step is not None else None,
    }


def generate_cases(data_dir: pathlib.Path, selected: set[str] | None = None) -> None:
    cases_dir = data_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    for spec in CASES:
        if selected is not None and spec["name"] not in selected:
            continue
        out_path = cases_dir / f"{spec['name']}.json"
        cmd = [
            sys.executable,
            "-I",
            str(BUILD_CASE),
            "--op",
            spec["op"],
            "--dp-mm",
            str(spec["dp_mm"]),
            "--end-time-s",
            "0.5",
            "--ramp-s",
            "0.05",
            "--profile",
            "cuda-floor-030",
            *spec["extra_flags"],
            "--out",
            str(out_path),
        ]
        print(f"[generate] {spec['name']} -> {out_path}", flush=True)
        subprocess.run(cmd, cwd=REPO_ROOT, check=True)


def find_latest_state(run_dir: pathlib.Path, stem: str) -> pathlib.Path:
    pattern = re.compile(rf"^{re.escape(stem)}\.state_(\d+)\.bin$")
    matches: list[tuple[int, pathlib.Path]] = []
    for p in run_dir.iterdir():
        m = pattern.match(p.name)
        if m:
            matches.append((int(m.group(1)), p))
    if not matches:
        raise FileNotFoundError(f"No saved state matching {stem}.state_<step>.bin in {run_dir}")
    matches.sort(key=lambda item: item[0])
    return matches[-1][1]


def convert_to_watch_state(saved_path: pathlib.Path, out_path: pathlib.Path) -> None:
    small_set = str(REPO_ROOT / "validation/metrics/small_set")
    if small_set not in sys.path:
        sys.path.insert(0, small_set)
    import judges  # type: ignore

    judges.write_watch_state(saved_path, out_path)


def inspect_watch_state(
    state_path: pathlib.Path,
    *,
    case_json: dict[str, Any],
    focus_particle: int | None = None,
) -> dict[str, Any]:
    raw = state_path.read_bytes()
    n_f, t_s = struct.unpack("<dd", raw[:16])
    n = int(round(n_f))
    arr = np.frombuffer(raw[16:], dtype="<f4").reshape(n, 7)
    pos = arr[:, :3].astype(np.float64)
    vel = arr[:, 3:6].astype(np.float64)
    spd = np.linalg.norm(vel, axis=1)

    scene = case_json.get("scene", case_json)
    bodies = {b["label"]: b for b in scene["bodies"]}
    p_sh = bodies["pinion"]["shape"]["involute_gear"]
    w_sh = bodies["wheel"]["shape"]["involute_gear"]
    p_c = np.array(p_sh["centre_m"][:2], dtype=np.float64)
    w_c = np.array(w_sh["centre_m"][:2], dtype=np.float64)
    mesh_xy = 0.5 * (p_c + w_c)
    p_ra = 0.5 * float(p_sh["tip_diameter_m"])
    w_ra = 0.5 * float(w_sh["tip_diameter_m"])

    def describe_idx(idx: int) -> dict[str, Any]:
        xy = pos[idx, :2]
        dp_c = float(np.linalg.norm(xy - p_c))
        dw_c = float(np.linalg.norm(xy - w_c))
        in_overlap = bool(dp_c <= p_ra + 0.004 and dw_c <= w_ra + 0.004)
        return {
            "particle_index": int(idx),
            "pos_mm": [round(float(v) * 1e3, 3) for v in pos[idx]],
            "vel_m_s": [round(float(v), 3) for v in vel[idx]],
            "speed_m_s": round(float(spd[idx]), 4),
            "pressure_pa": round(float(arr[idx, 6]), 1),
            "dist_to_pinion_axis_mm": round(dp_c * 1e3, 3),
            "dist_to_wheel_axis_mm": round(dw_c * 1e3, 3),
            "dist_to_mesh_mid_mm": round(float(np.linalg.norm(xy - mesh_xy)) * 1e3, 3),
            "in_gear_mesh_zone": in_overlap,
        }

    top_idx = np.argsort(spd)[-5:][::-1]
    out: dict[str, Any] = {
        "time_s": float(t_s),
        "n_particles": n,
        "speed_percentiles_m_s": {
            "p50": round(float(np.percentile(spd, 50)), 4),
            "p95": round(float(np.percentile(spd, 95)), 4),
            "p99": round(float(np.percentile(spd, 99)), 4),
            "max": round(float(np.max(spd)), 4),
        },
        "top5_fastest": [describe_idx(int(i)) for i in top_idx],
    }
    if focus_particle is not None and 0 <= focus_particle < n:
        out["first_exceed_particle_pre_abort"] = describe_idx(focus_particle)
    return out


def run_three_legs(
    *,
    name: str,
    case_json_path: pathlib.Path,
    run_dir: pathlib.Path,
    binary: pathlib.Path,
    device: int,
    times_s: tuple[float, float, float],
) -> list[dict[str, Any]]:
    run_dir.mkdir(parents=True, exist_ok=True)
    legs = [
        ("leg1", times_s[0], run_dir / "leg1.json", run_dir / "state_000.bin"),
        ("leg2", times_s[1], run_dir / "leg2.json", run_dir / "state_001.bin"),
        ("record", times_s[2], run_dir / "record.json", run_dir / "state_002.bin"),
    ]
    prev_state: pathlib.Path | None = None
    leg_statuses: list[dict[str, Any]] = []

    for stem, end_t, out_json, watch_out in legs:
        cmd = [
            str(binary),
            "run",
            str(case_json_path),
            "--device",
            str(device),
            "--end-time",
            f"{end_t:.6f}",
            "--save-every",
            "1.0",
            "--out",
            str(out_json),
        ]
        if prev_state is not None:
            cmd.extend(["--resume", str(prev_state)])
        print(f"[run] {name} {stem} (end_time={end_t:.6f}s)...", flush=True)
        t0 = dt.datetime.now(dt.timezone.utc)
        proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
        wall_s = (dt.datetime.now(dt.timezone.utc) - t0).total_seconds()
        abort_info = parse_speed_guard_abort(proc.stderr) if proc.returncode != 0 else None
        leg_info: dict[str, Any] = {
            "leg": stem,
            "end_time_s": end_t,
            "exit_code": proc.returncode,
            "wall_s": round(wall_s, 3),
            "stdout_tail": proc.stdout[-500:] if proc.stdout else "",
            "stderr_tail": proc.stderr[-500:] if proc.stderr else "",
            "speed_guard_abort": abort_info,
        }
        leg_statuses.append(leg_info)
        if proc.returncode != 0:
            print(
                f"[warn] {name} {stem} exited with {proc.returncode}: {proc.stderr[-300:]}",
                flush=True,
            )
            try:
                st = find_latest_state(run_dir, stem)
                convert_to_watch_state(st, watch_out)
                leg_info["saved_state"] = st.name
            except FileNotFoundError:
                pass
            break
        saved_state = find_latest_state(run_dir, stem)
        leg_info["saved_state"] = saved_state.name
        convert_to_watch_state(saved_state, watch_out)
        prev_state = saved_state
    return leg_statuses


def run_case(
    spec: dict[str, Any],
    *,
    data_dir: pathlib.Path,
    binary: pathlib.Path,
    device: int,
) -> dict[str, Any]:
    name = spec["name"]
    case_json = data_dir / "cases" / f"{name}.json"
    run_dir = data_dir / name
    leg_statuses = run_three_legs(
        name=name,
        case_json_path=case_json,
        run_dir=run_dir,
        binary=binary,
        device=device,
        times_s=LEG_TIMES_S,
    )

    rec_path = run_dir / "record.json"
    analysis_path = run_dir / "analysis.json"
    slices_path = run_dir / "slices.png"
    analysis: dict[str, Any] | None = None
    if rec_path.exists():
        cmd = [
            sys.executable,
            str(ANALYSE),
            "--run-dir",
            str(run_dir),
            "--op",
            spec["op"],
            "--slice-times",
            *(f"{t:.6f}" for t in LEG_TIMES_S),
            "--out-json",
            str(analysis_path),
        ]
        if all((run_dir / f"state_00{i}.bin").exists() for i in range(3)):
            cmd.extend(["--render-slices", str(slices_path)])
        print(f"[analyse] {name}...", flush=True)
        subprocess.run(cmd, cwd=REPO_ROOT, check=True)
        analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
        hp = analysis["health"]["health_pass"]
        pt = analysis["power_w"]["total"]
        band = analysis["fig7"]["band_status"]
        z = analysis["fig7"]["z_score"]
        print(
            f"[result] {name}: health_pass={hp}, P_total={pt:.2f} W, z={z:.2f}, band={band}",
            flush=True,
        )
    else:
        print(f"[warn] {name}: record.json missing; skipping analyse.py", flush=True)

    run_meta = {
        "name": name,
        "op": spec["op"],
        "dp_mm": spec["dp_mm"],
        "extra_flags": spec["extra_flags"],
        "legs": leg_statuses,
        "analysis_present": analysis is not None,
    }
    (run_dir / "run_meta.json").write_text(json.dumps(run_meta, indent=2) + "\n", encoding="utf-8")
    return {"meta": run_meta, "analysis": analysis}


def run_pre_abort_diagnostic(
    spec: dict[str, Any],
    *,
    data_dir: pathlib.Path,
    binary: pathlib.Path,
    device: int,
) -> dict[str, Any] | None:
    name = spec["name"]
    run_dir = data_dir / name
    meta_path = run_dir / "run_meta.json"
    if not meta_path.exists():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("analysis_present"):
        return None

    abort_info = None
    for leg in meta.get("legs", []):
        if leg.get("exit_code", 0) != 0:
            abort_info = leg.get("speed_guard_abort") or parse_speed_guard_abort(leg.get("stderr_tail", ""))
            break
    if abort_info is None:
        return None

    dt_s = abort_info["dt_s"]
    first_step = abort_info["first_exceed_step"] or abort_info["abort_step"]
    # End 5 steps before the first speed-guard exceedance so the snapshot captures the onset cleanly.
    pre_step = max(100, first_step - 5)
    t3 = pre_step * dt_s
    t1 = round(0.35 * t3, 6)
    t2 = round(0.70 * t3, 6)
    t3 = round(t3, 6)
    diag_dir = run_dir / "diag_pre_abort"
    case_json_path = data_dir / "cases" / f"{name}.json"

    leg_statuses = run_three_legs(
        name=f"{name}[diag]",
        case_json_path=case_json_path,
        run_dir=diag_dir,
        binary=binary,
        device=device,
        times_s=(t1, t2, t3),
    )

    rec_path = diag_dir / "record.json"
    slices_path = diag_dir / "slices.png"
    diag_analysis_path = diag_dir / "analysis.json"
    if rec_path.exists() and all((diag_dir / f"state_00{i}.bin").exists() for i in range(3)):
        cmd = [
            sys.executable,
            str(ANALYSE),
            "--run-dir",
            str(diag_dir),
            "--op",
            spec["op"],
            "--window",
            f"{t1:.6f}",
            f"{t3:.6f}",
            "--slice-times",
            f"{t1:.6f}",
            f"{t2:.6f}",
            f"{t3:.6f}",
            "--out-json",
            str(diag_analysis_path),
            "--render-slices",
            str(slices_path),
        ]
        subprocess.run(cmd, cwd=REPO_ROOT, check=True)
        case_obj = json.loads(case_json_path.read_text(encoding="utf-8"))
        particle_diag = inspect_watch_state(
            diag_dir / "state_002.bin",
            case_json=case_obj,
            focus_particle=abort_info.get("first_exceed_particle"),
        )
        diag_rec = json.loads(rec_path.read_text(encoding="utf-8"))
        diag_analysis = json.loads(diag_analysis_path.read_text(encoding="utf-8"))
        out = {
            "capture_times_s": [t1, t2, t3],
            "legs": leg_statuses,
            "particle_state_at_t3": particle_diag,
            "peak_vram_mib": diag_analysis["health"]["peak_vram_mib"],
            "elapsed_s": diag_analysis["performance"]["elapsed_s"],
            "gpu_h_per_s": diag_analysis["performance"]["gpu_h_per_s"],
            "guard": diag_analysis["health"]["guard"],
            "housing_inside_end": diag_analysis["health"]["housing_inside_end"],
            "fluid_particles": diag_analysis["health"]["fluid_particles"],
            "device": diag_rec.get("device"),
            "code_revision": diag_rec.get("code_revision"),
        }
        (diag_dir / "diag_summary.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(
            f"[diag] {name}: t3={t3:.5f}s, max|u|={particle_diag['speed_percentiles_m_s']['max']} m/s, "
            f"guard_uses={out['guard']['total_uses']}, in_mesh={particle_diag['top5_fastest'][0]['in_gear_mesh_zone']}",
            flush=True,
        )
        return out
    return None


def render_pre_abort_diagnostic_slices(
    diag_dir: pathlib.Path,
    out_png: pathlib.Path,
    *,
    case_name: str,
    op_id: str,
    abort_info: dict[str, Any] | None,
) -> pathlib.Path | None:
    """Render a 3-panel (XY full, XY wheel-sump zoom, XZ oil-level) diagnostic slice from leg1.json + state_000.bin."""
    leg1_json = diag_dir / "leg1.json"
    state_path = diag_dir / "state_000.bin"
    if not leg1_json.exists() or not state_path.exists():
        return None

    import importlib.util
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    r2d_path = REPO_ROOT / "scripts/render_2d_slices.py"
    spec = importlib.util.spec_from_file_location("render_2d_slices", r2d_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {r2d_path}")
    r2d = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(r2d)

    rec = json.loads(leg1_json.read_text(encoding="utf-8"))
    case = rec["case"]
    if "scene" in case and isinstance(case["scene"], dict):
        case = case["scene"]
    hx, hy, hz = [float(v) * 1e3 for v in case["housing"]["size_m"]]
    z_mid = 0.5 * hz
    y_slice_mm = 53.3
    z_band_mm = 10.0
    y_band_mm = 8.0

    t_actual, arr = r2d.load_state(state_path)
    x_mm = arr[:, 0] * 1e3
    y_mm = arr[:, 1] * 1e3
    z_mm = arr[:, 2] * 1e3
    spd = np.sqrt(arr[:, 3] ** 2 + arr[:, 4] ** 2 + arr[:, 5] ** 2)
    vmax = max(float(np.percentile(spd, 98)) if len(spd) else 1.0, 0.5)

    acc = rec["scene"]["acceptance"]
    wmg = rec["scene"].get("wall_map_guard") or {}
    deep_in = acc.get("fluid_deeper_than_spacing_inside_bodies", 0)
    wheel_uses = 0
    for g, lbl in zip(wmg.get("totals") or [], wmg.get("wall_groups") or []):
        if lbl == "wheel":
            wheel_uses = int(g.get("uses", 0))

    fig, axes = plt.subplots(1, 3, figsize=(15.0, 4.8), constrained_layout=True)

    # Panel 0: Full XY mid-plane
    ax0 = axes[0]
    mask_xy = np.abs(z_mm - z_mid) <= 0.5 * z_band_mm
    if np.any(mask_xy):
        ax0.scatter(
            x_mm[mask_xy],
            y_mm[mask_xy],
            c=spd[mask_xy],
            s=1.2,
            cmap="viridis",
            vmin=0.0,
            vmax=vmax,
            rasterized=True,
            zorder=1,
        )
    r2d.draw_geometry_xy(ax0, case, t_s=t_actual)
    ax0.set_xlim(-5.0, hx + 5.0)
    ax0.set_ylim(-5.0, hy + 5.0)
    ax0.set_aspect("equal")
    ax0.set_title(f"XY mid-plane | t = {t_actual:.4f} s")
    ax0.set_xlabel("x [mm]")
    ax0.set_ylabel("y [mm]")

    # Panel 1: Zoom on wheel sump (shows fluid penetrated inside rotated wheel teeth)
    ax1 = axes[1]
    if np.any(mask_xy):
        ax1.scatter(
            x_mm[mask_xy],
            y_mm[mask_xy],
            c=spd[mask_xy],
            s=3.5,
            cmap="viridis",
            vmin=0.0,
            vmax=vmax,
            rasterized=True,
            zorder=1,
        )
    r2d.draw_geometry_xy(ax1, case, t_s=t_actual)
    ax1.set_xlim(115.0, 238.0)
    ax1.set_ylim(18.0, 78.0)
    ax1.set_aspect("equal")
    ax1.set_title(f"Wheel sump zoom | deep_inside={deep_in}, guard={wheel_uses}")
    ax1.set_xlabel("x [mm]")
    ax1.set_ylabel("y [mm]")

    # Panel 2: XZ slice near rest oil level
    ax2 = axes[2]
    mask_xz = np.abs(y_mm - y_slice_mm) <= 0.5 * y_band_mm
    if np.any(mask_xz):
        ax2.scatter(
            x_mm[mask_xz],
            z_mm[mask_xz],
            c=spd[mask_xz],
            s=1.2,
            cmap="viridis",
            vmin=0.0,
            vmax=vmax,
            rasterized=True,
            zorder=1,
        )
    r2d.draw_geometry_xz(ax2, case, y_slice_mm=y_slice_mm)
    ax2.set_xlim(-5.0, hx + 5.0)
    ax2.set_ylim(-5.0, hz + 5.0)
    ax2.set_aspect("equal")
    ax2.set_title(f"XZ slice (y={y_slice_mm:.1f} mm) | t = {t_actual:.4f} s")
    ax2.set_xlabel("x [mm]")
    ax2.set_ylabel("z [mm]")

    abort_str = ""
    if abort_info:
        abort_str = (
            f" | full-run abort: step {abort_info['abort_step']} "
            f"(t={abort_info['abort_time_s']:.4f} s, max|u|={abort_info['max_u_m_s']:.2f} m/s > {abort_info['speed_limit_m_s']:.2f} m/s)"
        )
    fig.suptitle(f"M1-036 Stage 2a pre-abort diagnostic: {case_name} ({op_id}){abort_str}", fontsize=10.5)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=140)
    plt.close(fig)
    return out_png


def pct_delta(val: float | None, base: float | None) -> float | None:
    if val is None or base is None or base == 0.0:
        return None
    return 100.0 * (val - base) / base


def summarize(data_dir: pathlib.Path, gpu_before: dict[str, Any] | None, gpu_after: dict[str, Any] | None) -> dict[str, Any]:
    runs_out: dict[str, Any] = {}
    raw_manifest: list[dict[str, Any]] = []
    device_info: dict[str, Any] | None = None
    code_rev: str | None = None

    for spec in CASES:
        name = spec["name"]
        run_dir = data_dir / name
        analysis_path = run_dir / "analysis.json"
        rec_path = run_dir / "record.json"
        meta_path = run_dir / "run_meta.json"
        slices_src = run_dir / "slices.png"
        diag_dir = run_dir / "diag_pre_abort"
        diag_summary_path = diag_dir / "diag_summary.json"
        diag_leg1_path = diag_dir / "leg1.json"
        diag_slices_src = diag_dir / "slices.png"

        if not meta_path.exists() and not analysis_path.exists():
            continue

        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        analysis = json.loads(analysis_path.read_text(encoding="utf-8")) if analysis_path.exists() else None
        diag = json.loads(diag_summary_path.read_text(encoding="utf-8")) if diag_summary_path.exists() else None

        # Parse abort details if not already parsed in run_meta.json
        abort_info = None
        for leg in meta.get("legs", []):
            if leg.get("exit_code", 0) != 0:
                abort_info = leg.get("speed_guard_abort") or parse_speed_guard_abort(leg.get("stderr_tail", ""))
                break

        # If diag_pre_abort stopped at leg1 (acceptance.pass=false due to deep penetration),
        # extract its exact leg1.json diagnostics and render its pre-abort slice figure.
        if diag is None and diag_leg1_path.exists():
            leg1_rec = json.loads(diag_leg1_path.read_text(encoding="utf-8"))
            sc = leg1_rec["scene"]
            wmg = sc.get("wall_map_guard") or {}
            perf = sc.get("performance") or {}
            totals_by_group = {
                lbl: g for lbl, g in zip(wmg.get("wall_groups") or [], wmg.get("totals") or [])
            }
            case_obj = json.loads((data_dir / "cases" / f"{name}.json").read_text(encoding="utf-8"))
            p_diag = (
                inspect_watch_state(
                    diag_dir / "state_000.bin",
                    case_json=case_obj,
                    focus_particle=abort_info.get("first_exceed_particle") if abort_info else None,
                )
                if (diag_dir / "state_000.bin").exists()
                else None
            )
            elapsed_s = float(perf.get("elapsed_s") or 0.0)
            end_t = float(sc.get("end_time_s") or 0.0)
            diag = {
                "capture_time_s": end_t,
                "steps": int(perf.get("steps") or 0),
                "fluid_particles": int((sc.get("initial_state") or {}).get("fluid_particles") or 0),
                "acceptance": sc.get("acceptance"),
                "housing_inside_end": sc.get("fluid_inside_housing_walls_end"),
                "peak_vram_mib": perf.get("peak_device_memory_mib"),
                "elapsed_s": elapsed_s,
                "gpu_h_per_s": (elapsed_s / 3600.0 / end_t) if (elapsed_s > 0 and end_t > 0) else None,
                "wall_map_guard": {
                    "total_uses": int(wmg.get("uses") or 0),
                    "uses_per_step": float(wmg.get("uses_per_step") or 0.0),
                    "liquid_particles_ever_put_back": int(wmg.get("liquid_particles_ever_put_back") or 0),
                    "most_uses_of_one_particle": int(wmg.get("most_uses_of_one_particle") or 0),
                    "housing_uses": int((totals_by_group.get("housing") or {}).get("uses", 0)),
                    "pinion_uses": int((totals_by_group.get("pinion") or {}).get("uses", 0)),
                    "wheel_uses": int((totals_by_group.get("wheel") or {}).get("uses", 0)),
                    "wheel_moved_m": float((totals_by_group.get("wheel") or {}).get("moved_m", 0.0)),
                    "wheel_energy_j": float((totals_by_group.get("wheel") or {}).get("energy_j", 0.0)),
                },
                "particle_state_at_capture": p_diag,
                "device": leg1_rec.get("device"),
                "code_revision": leg1_rec.get("code_revision"),
            }
            (diag_dir / "diag_summary.json").write_text(json.dumps(diag, indent=2) + "\n", encoding="utf-8")
            render_pre_abort_diagnostic_slices(
                diag_dir,
                diag_slices_src,
                case_name=name,
                op_id=spec["op"],
                abort_info=abort_info,
            )

        if rec_path.exists():
            rec = json.loads(rec_path.read_text(encoding="utf-8"))
            if device_info is None:
                device_info = rec.get("device")
            if code_rev is None:
                code_rev = rec.get("code_revision")
        elif diag is not None:
            if device_info is None:
                device_info = diag.get("device")
            if code_rev is None:
                code_rev = diag.get("code_revision")

        tracked_png_rel: str | None = None
        png_source = slices_src if slices_src.exists() else (diag_slices_src if diag_slices_src.exists() else None)
        if spec["track_png"] and png_source is not None:
            dst = HERE / f"{name}_slices.png"
            shutil.copy2(png_source, dst)
            tracked_png_rel = f"validation/runs/M1-036/stage2a_churning/{dst.name}"

        # Raw output SHA-256 manifest
        for fname in ("record.json", "state_000.bin", "state_001.bin", "state_002.bin"):
            fpath = run_dir / fname
            if fpath.exists():
                raw_manifest.append(
                    {
                        "relative_path": f"validation/runs/M1-036/stage2a_churning/{name}/{fname}",
                        "bytes": fpath.stat().st_size,
                        "sha256": sha256_file(fpath),
                    }
                )
        if diag_dir.exists():
            for fname in ("leg1.json", "record.json", "state_000.bin", "state_001.bin", "state_002.bin"):
                fpath = diag_dir / fname
                if fpath.exists():
                    raw_manifest.append(
                        {
                            "relative_path": f"validation/runs/M1-036/stage2a_churning/{name}/diag_pre_abort/{fname}",
                            "bytes": fpath.stat().st_size,
                            "sha256": sha256_file(fpath),
                        }
                    )

        case_status = "completed" if analysis is not None else ("aborted_speed_guard" if abort_info else "aborted")
        runs_out[name] = {
            "op": spec["op"],
            "dp_mm": spec["dp_mm"],
            "extra_flags": spec["extra_flags"],
            "status": case_status,
            "health_pass": bool(analysis["health"]["health_pass"]) if analysis is not None else False,
            "speed_guard_abort": abort_info,
            "tracked_slices_png": tracked_png_rel,
            "slices_basis": "full_0.50s" if slices_src.exists() else ("pre_abort_diagnostic_leg1" if diag_slices_src.exists() else None),
            "legs": meta.get("legs", []),
            "analysis": analysis,
            "pre_abort_diagnostic": diag,
        }

    # Paired sensitivity deltas at 1.5 mm (RULES.md §4)
    sensitivities: dict[str, Any] = {}
    if "op11_15mm" in runs_out and runs_out["op11_15mm"]["analysis"] is not None:
        base = runs_out["op11_15mm"]["analysis"]
        base_p_tot = base["power_w"]["total"]
        base_p_pin = base["power_w"]["pinion"]
        base_p_whl = base["power_w"]["wheel"]
        base_f1 = base["power_w"]["pinion_share"]
        base_uses = base["health"]["guard"]["total_uses"]
        base_ghs = base["performance"]["gpu_h_per_s"]

        if "op11_15mm_no_suction" in runs_out and runs_out["op11_15mm_no_suction"]["analysis"] is not None:
            ns = runs_out["op11_15mm_no_suction"]["analysis"]
            dp_tot = pct_delta(ns["power_w"]["total"], base_p_tot)
            sensitivities["no_wall_suction_vs_baseline_15mm"] = {
                "baseline_case": "op11_15mm",
                "variant_case": "op11_15mm_no_suction",
                "delta_p_total_pct": dp_tot,
                "delta_p_pinion_pct": pct_delta(ns["power_w"]["pinion"], base_p_pin),
                "delta_p_wheel_pct": pct_delta(ns["power_w"]["wheel"], base_p_whl),
                "delta_pinion_share": (
                    ns["power_w"]["pinion_share"] - base_f1
                    if (ns["power_w"]["pinion_share"] is not None and base_f1 is not None)
                    else None
                ),
                "guard_uses_baseline": base_uses,
                "guard_uses_variant": ns["health"]["guard"]["total_uses"],
                "guard_uses_ratio": (
                    ns["health"]["guard"]["total_uses"] / base_uses if base_uses > 0 else None
                ),
                "triggers_1mm_paired_sensitivity": bool(dp_tot is not None and abs(dp_tot) > 10.0),
            }

        if "op11_15mm_monaghan_central" in runs_out and runs_out["op11_15mm_monaghan_central"]["analysis"] is not None:
            mc = runs_out["op11_15mm_monaghan_central"]["analysis"]
            dp_tot = pct_delta(mc["power_w"]["total"], base_p_tot)
            sensitivities["monaghan_central_vs_baseline_15mm"] = {
                "baseline_case": "op11_15mm",
                "variant_case": "op11_15mm_monaghan_central",
                "delta_p_total_pct": dp_tot,
                "delta_p_pinion_pct": pct_delta(mc["power_w"]["pinion"], base_p_pin),
                "delta_p_wheel_pct": pct_delta(mc["power_w"]["wheel"], base_p_whl),
                "delta_pinion_share": (
                    mc["power_w"]["pinion_share"] - base_f1
                    if (mc["power_w"]["pinion_share"] is not None and base_f1 is not None)
                    else None
                ),
                "gpu_h_per_s_baseline": base_ghs,
                "gpu_h_per_s_variant": mc["performance"]["gpu_h_per_s"],
                "gpu_h_per_s_overhead_x": (
                    mc["performance"]["gpu_h_per_s"] / base_ghs
                    if (mc["performance"]["gpu_h_per_s"] and base_ghs)
                    else None
                ),
                "triggers_1mm_paired_sensitivity": bool(dp_tot is not None and abs(dp_tot) > 10.0),
            }
    elif "op11_15mm" in runs_out and runs_out["op11_15mm"]["speed_guard_abort"] is not None:
        # Compare abort onset & pre-abort guard activity across the 1.5 mm sensitivity variants.
        base_ab = runs_out["op11_15mm"]["speed_guard_abort"]
        base_dg = runs_out["op11_15mm"].get("pre_abort_diagnostic") or {}
        for key, cname in (
            ("no_wall_suction_vs_baseline_15mm", "op11_15mm_no_suction"),
            ("monaghan_central_vs_baseline_15mm", "op11_15mm_monaghan_central"),
        ):
            if cname in runs_out and runs_out[cname]["speed_guard_abort"] is not None:
                var_ab = runs_out[cname]["speed_guard_abort"]
                var_dg = runs_out[cname].get("pre_abort_diagnostic") or {}
                base_uses = (base_dg.get("wall_map_guard") or base_dg.get("guard") or {}).get("total_uses")
                var_uses = (var_dg.get("wall_map_guard") or var_dg.get("guard") or {}).get("total_uses")
                sensitivities[key] = {
                    "baseline_case": "op11_15mm",
                    "variant_case": cname,
                    "status": "aborted_before_steady_window",
                    "delta_p_total_pct": None,
                    "delta_first_exceed_step": (
                        var_ab["first_exceed_step"] - base_ab["first_exceed_step"]
                        if (var_ab.get("first_exceed_step") and base_ab.get("first_exceed_step"))
                        else None
                    ),
                    "baseline_max_u_at_abort_m_s": base_ab["max_u_m_s"],
                    "variant_max_u_at_abort_m_s": var_ab["max_u_m_s"],
                    "pre_abort_guard_uses_baseline": base_uses,
                    "pre_abort_guard_uses_variant": var_uses,
                    "pre_abort_guard_uses_ratio": (
                        var_uses / base_uses if (base_uses and var_uses is not None) else None
                    ),
                    "pre_abort_gpu_h_per_s_overhead_x": (
                        var_dg["gpu_h_per_s"] / base_dg["gpu_h_per_s"]
                        if (var_dg.get("gpu_h_per_s") and base_dg.get("gpu_h_per_s"))
                        else None
                    ),
                    "triggers_1mm_paired_sensitivity": None,
                }

    completed_count = sum(1 for r in runs_out.values() if r["status"] == "completed")
    all_health_pass = len(runs_out) == len(CASES) and all(r["health_pass"] for r in runs_out.values())
    verdict = "fail_health" if (runs_out and not all_health_pass) else ("incomplete" if len(runs_out) < len(CASES) else "pass_health")
    summary = {
        "authorship": "LLM-built (R26/A118), not expert-reviewed",
        "item": "M1-036",
        "stage": "stage2a_churning",
        "profile": "cuda-floor-030",
        "code_revision": code_rev or git_head_sha(),
        "device": device_info,
        "gpu_telemetry": {
            "before": gpu_before,
            "after": gpu_after,
        },
        "raw_data_root": "/work/particlesimulation-data/validation/runs/M1-036/stage2a_churning",
        "cases_attempted": len(runs_out),
        "cases_completed_0_50s": completed_count,
        "all_cases_completed": completed_count == len(CASES),
        "all_health_pass": all_health_pass,
        "verdict": verdict,
        "runs": runs_out,
        "sensitivities_15mm": sensitivities,
        "raw_outputs_manifest": raw_manifest,
    }
    out_path = HERE / "result.json"
    out_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"[summary] wrote {out_path} ({completed_count}/{len(CASES)} completed, {len(runs_out)}/{len(CASES)} attempted)", flush=True)
    return summary


def main() -> None:
    p = argparse.ArgumentParser(description="Run M1-036 Stage 2a churning-loss shakedown & sensitivities.")
    p.add_argument("--data-dir", type=pathlib.Path, default=DEFAULT_DATA_DIR)
    p.add_argument("--binary", type=pathlib.Path, default=DEFAULT_BIN)
    p.add_argument("--device", type=int, default=0)
    p.add_argument("--cases", nargs="+", default=None, help="Subset of case names to run")
    p.add_argument("--generate-only", action="store_true")
    p.add_argument("--diag-pre-abort", action="store_true")
    p.add_argument("--summarize-only", action="store_true")
    p.add_argument("--continue-on-shakedown-fail", action="store_true")
    args = p.parse_args()

    selected = set(args.cases) if args.cases else None
    valid_names = {c["name"] for c in CASES}
    if selected is not None:
        unknown = selected - valid_names
        if unknown:
            raise SystemExit(f"Unknown case(s): {sorted(unknown)}")

    if args.summarize_only:
        telemetry_path = args.data_dir / "gpu_telemetry.json"
        tel = json.loads(telemetry_path.read_text(encoding="utf-8")) if telemetry_path.exists() else {}
        summarize(args.data_dir, tel.get("before"), tel.get("after"))
        return

    if args.diag_pre_abort:
        if not args.binary.exists():
            raise SystemExit(f"Release binary not found: {args.binary}")
        gpu_before = query_nvidia_smi()
        print(f"[gpu before] {json.dumps(gpu_before)}", flush=True)
        for spec in CASES:
            if selected is not None and spec["name"] not in selected:
                continue
            run_pre_abort_diagnostic(spec, data_dir=args.data_dir, binary=args.binary, device=args.device)
        gpu_after = query_nvidia_smi()
        print(f"[gpu after] {json.dumps(gpu_after)}", flush=True)
        tel_path = args.data_dir / "gpu_telemetry.json"
        tel = json.loads(tel_path.read_text(encoding="utf-8")) if tel_path.exists() else {}
        tel["diag_before"] = gpu_before
        tel["diag_after"] = gpu_after
        tel_path.write_text(json.dumps(tel, indent=2) + "\n", encoding="utf-8")
        summarize(args.data_dir, tel.get("before", gpu_before), tel.get("after", gpu_after))
        return

    generate_cases(args.data_dir, selected=selected)
    if args.generate_only:
        return

    if not args.binary.exists():
        raise SystemExit(f"Release binary not found: {args.binary}")

    gpu_before = query_nvidia_smi()
    print(f"[gpu before] {json.dumps(gpu_before)}", flush=True)

    for spec in CASES:
        if selected is not None and spec["name"] not in selected:
            continue
        res = run_case(spec, data_dir=args.data_dir, binary=args.binary, device=args.device)
        if spec["shakedown"] and not args.continue_on_shakedown_fail:
            analysis = res.get("analysis")
            if analysis is None or not analysis["health"]["health_pass"]:
                print(
                    "[stop] Shakedown op10_2mm failed health gate; halting before remaining cases.",
                    flush=True,
                )
                break

    gpu_after = query_nvidia_smi()
    print(f"[gpu after] {json.dumps(gpu_after)}", flush=True)
    args.data_dir.mkdir(parents=True, exist_ok=True)
    (args.data_dir / "gpu_telemetry.json").write_text(
        json.dumps({"before": gpu_before, "after": gpu_after}, indent=2) + "\n",
        encoding="utf-8",
    )
    summarize(args.data_dir, gpu_before, gpu_after)


if __name__ == "__main__":
    main()
