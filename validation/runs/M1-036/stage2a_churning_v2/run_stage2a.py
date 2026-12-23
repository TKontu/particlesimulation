#!/usr/bin/env python3
"""M1-036 Stage 2a v2 runner: FZG C-PT OP-10/OP-11 2.0/1.5 mm churning-loss + sensitivities with c0 headroom.

LLM-built (R26/A121), not expert-reviewed.
Builds cases via `validation/data/fzg_cpt/build_case.py` (`--profile cuda-floor-030`,
`--end-time-s 0.5`, `--ramp-s 0.05`) and overrides only `scene["sound_speed_m_s"]` to
`ceil(10.0 * c0_mult * u_scale * 100.0) / 100.0` while preserving `speed_guard_fraction = 0.1`
and all frozen RULES.md limits.

Usage:
  # 1. Calibrate / run 2.0 mm cases (3 resumable legs: 0.10, 0.30, 0.50 s)
  gq run -c gpu.a2000 -e 45m -n "M1-036 Stage 2a v2 2.0mm calib" -- \
    python3 validation/runs/M1-036/stage2a_churning_v2/run_stage2a.py \
      --c0-mult 2.5 --cases op10_2mm op11_2mm

  # 2. Run 1.5 mm Stage 2a suite at calibrated c0_mult
  gq run -c gpu.a2000 -e 90m -n "M1-036 Stage 2a v2 1.5mm suite" -- \
    python3 validation/runs/M1-036/stage2a_churning_v2/run_stage2a.py \
      --c0-mult 2.5 --cases op10_15mm op11_15mm op11_15mm_no_suction op11_15mm_monaghan_central

  # 3. Rebuild result.json and tracked PNGs from raw outputs
  python3 validation/runs/M1-036/stage2a_churning_v2/run_stage2a.py --summarize-only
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
DEFAULT_DATA_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-036/stage2a_churning_v2")
DEFAULT_BIN = REPO_ROOT / "target/release/particlesimulation"
BUILD_CASE = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
ANALYSE = REPO_ROOT / "validation/runs/M1-036/analyse.py"

GRAVITY_M_S2 = 9.81
LEG_TIMES_S: tuple[float, float, float] = (0.10, 0.30, 0.50)
SAVE_EVERY_S = 0.05

CASES: list[dict[str, Any]] = [
    {
        "name": "op10_2mm",
        "op": "OP-10",
        "dp_mm": 2.0,
        "extra_flags": [],
        "three_legs": True,
        "track_png": True,
    },
    {
        "name": "op11_2mm",
        "op": "OP-11",
        "dp_mm": 2.0,
        "extra_flags": [],
        "three_legs": True,
        "track_png": True,
    },
    {
        "name": "op10_15mm",
        "op": "OP-10",
        "dp_mm": 1.5,
        "extra_flags": [],
        "three_legs": True,
        "track_png": True,
    },
    {
        "name": "op11_15mm",
        "op": "OP-11",
        "dp_mm": 1.5,
        "extra_flags": [],
        "three_legs": True,
        "track_png": True,
    },
    {
        "name": "op11_15mm_no_suction",
        "op": "OP-11",
        "dp_mm": 1.5,
        "extra_flags": ["--no-wall-suction"],
        "three_legs": False,
        "track_png": False,
    },
    {
        "name": "op11_15mm_monaghan_central",
        "op": "OP-11",
        "dp_mm": 1.5,
        "extra_flags": ["--monaghan-central"],
        "three_legs": False,
        "track_png": False,
    },
]

CASE_BY_NAME: dict[str, dict[str, Any]] = {c["name"]: c for c in CASES}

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


def compute_u_scale_and_v_tip1(case_obj: dict[str, Any]) -> tuple[float, float]:
    scene = case_obj.get("scene", case_obj)
    bodies = {b["label"]: b for b in scene["bodies"]}
    p = bodies["pinion"]
    w = bodies["wheel"]
    ra1 = 0.5 * float(p["shape"]["involute_gear"]["tip_diameter_m"])
    ra2 = 0.5 * float(w["shape"]["involute_gear"]["tip_diameter_m"])
    v_tip1 = abs(float(p["omega_rad_s"])) * ra1
    v_tip2 = abs(float(w["omega_rad_s"])) * ra2
    h_oil = float(scene["fill_height_m"])
    v_grav = math.sqrt(2.0 * GRAVITY_M_S2 * h_oil)
    return max(v_tip1, v_tip2, v_grav), v_tip1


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


def generate_case(
    spec: dict[str, Any],
    *,
    out_path: pathlib.Path,
    c0_mult: float,
) -> dict[str, Any]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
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
    subprocess.run(cmd, cwd=REPO_ROOT, check=True)
    case_obj = json.loads(out_path.read_text(encoding="utf-8"))
    scene = case_obj["scene"]
    u_scale, v_tip1 = compute_u_scale_and_v_tip1(case_obj)
    c0_new = math.ceil(10.0 * c0_mult * u_scale * 100.0) / 100.0
    scene["sound_speed_m_s"] = c0_new
    out_path.write_text(json.dumps(case_obj, indent=2) + "\n", encoding="utf-8")
    print(
        f"[generate] {spec['name']} (c0_mult={c0_mult:g}): u_scale={u_scale:.4f} m/s, "
        f"v_tip1={v_tip1:.4f} m/s, c0={c0_new:.2f} m/s, 0.1*c0={0.1 * c0_new:.2f} m/s -> {out_path}",
        flush=True,
    )
    return {
        "u_scale_m_s": u_scale,
        "v_tip1_m_s": v_tip1,
        "c0_mult": c0_mult,
        "sound_speed_m_s": c0_new,
        "guard_speed_m_s": 0.1 * c0_new,
    }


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


def run_legs(
    *,
    name: str,
    case_json_path: pathlib.Path,
    run_dir: pathlib.Path,
    binary: pathlib.Path,
    device: int,
    three_legs: bool,
    times_s: tuple[float, float, float] = LEG_TIMES_S,
) -> list[dict[str, Any]]:
    run_dir.mkdir(parents=True, exist_ok=True)
    if three_legs:
        legs: list[tuple[str, float, pathlib.Path, pathlib.Path | None]] = [
            ("leg1", times_s[0], run_dir / "leg1.json", run_dir / "state_000.bin"),
            ("leg2", times_s[1], run_dir / "leg2.json", run_dir / "state_001.bin"),
            ("record", times_s[2], run_dir / "record.json", run_dir / "state_002.bin"),
        ]
    else:
        legs = [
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
            f"{SAVE_EVERY_S:g}",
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
                if watch_out is not None:
                    convert_to_watch_state(st, watch_out)
                leg_info["saved_state"] = st.name
            except FileNotFoundError:
                pass
            break
        saved_state = find_latest_state(run_dir, stem)
        leg_info["saved_state"] = saved_state.name
        if watch_out is not None:
            convert_to_watch_state(saved_state, watch_out)
        prev_state = saved_state
    return leg_statuses


def run_case(
    spec: dict[str, Any],
    *,
    data_dir: pathlib.Path,
    run_subdir: str | None,
    binary: pathlib.Path,
    device: int,
    c0_mult: float,
) -> dict[str, Any]:
    name = spec["name"]
    base_dir = data_dir / run_subdir if run_subdir else data_dir
    case_json = base_dir / "cases" / f"{name}.json"
    c0_info = generate_case(spec, out_path=case_json, c0_mult=c0_mult)
    run_dir = base_dir / name
    # Clean any stale record.json / state files from an earlier attempt in the same dir
    if run_dir.exists():
        for p in run_dir.iterdir():
            if p.is_file():
                p.unlink()

    leg_statuses = run_legs(
        name=name,
        case_json_path=case_json,
        run_dir=run_dir,
        binary=binary,
        device=device,
        three_legs=spec["three_legs"],
        times_s=LEG_TIMES_S,
    )

    rec_path = run_dir / "record.json"
    analysis_path = run_dir / "analysis.json"
    slices_path = run_dir / "slices.png"
    analysis: dict[str, Any] | None = None
    max_speed_m_s: float | None = None
    guard_speed_m_s: float | None = None

    if rec_path.exists():
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        sc = rec.get("scene") or {}
        if sc.get("max_speed_m_s") is not None:
            max_speed_m_s = float(sc["max_speed_m_s"])
        if sc.get("guard_speed_m_s") is not None:
            guard_speed_m_s = float(sc["guard_speed_m_s"])
        # Also check leg1/leg2 just in case
        for leg_file in ("leg1.json", "leg2.json"):
            lp = run_dir / leg_file
            if lp.exists():
                lrec = json.loads(lp.read_text(encoding="utf-8"))
                lms = (lrec.get("scene") or {}).get("max_speed_m_s")
                if lms is not None:
                    max_speed_m_s = max(max_speed_m_s or 0.0, float(lms))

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
        f1 = analysis["power_w"]["pinion_share"]
        band = analysis["fig7"]["band_status"]
        z = analysis["fig7"]["z_score"]
        ratio = (max_speed_m_s / c0_info["v_tip1_m_s"]) if max_speed_m_s is not None else None
        headroom = (
            1.0 - max_speed_m_s / guard_speed_m_s
            if (max_speed_m_s is not None and guard_speed_m_s)
            else None
        )
        print(
            f"[result] {name} (c0_mult={c0_mult:g}): health_pass={hp}, P_total={pt:.2f} W, "
            f"f1={100.0 * f1:.1f}%, z={z:+.2f} ({band}), "
            f"max|u|={max_speed_m_s:.2f} m/s ({ratio:.2f}x v_tip1, headroom={100.0 * headroom:.1f}%)",
            flush=True,
        )
    else:
        print(f"[warn] {name} (c0_mult={c0_mult:g}): record.json missing; skipping analyse.py", flush=True)

    run_meta = {
        "name": name,
        "op": spec["op"],
        "dp_mm": spec["dp_mm"],
        "extra_flags": spec["extra_flags"],
        "three_legs": spec["three_legs"],
        "c0_config": c0_info,
        "max_speed_m_s": max_speed_m_s,
        "guard_speed_m_s": guard_speed_m_s,
        "peak_u_over_v_tip1": (max_speed_m_s / c0_info["v_tip1_m_s"]) if max_speed_m_s is not None else None,
        "speed_guard_headroom_frac": (
            1.0 - max_speed_m_s / guard_speed_m_s
            if (max_speed_m_s is not None and guard_speed_m_s)
            else None
        ),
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
    margin_steps: int = 5,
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
    pre_step = max(100, first_step - margin_steps)
    t3 = round(pre_step * dt_s, 6)
    t1 = round(0.35 * t3, 6)
    t2 = round(0.70 * t3, 6)
    diag_dir = run_dir / "diag_pre_abort"
    if diag_dir.exists():
        for p in diag_dir.iterdir():
            if p.is_file():
                p.unlink()
    case_json_path = data_dir / "cases" / f"{name}.json"

    leg_statuses = run_legs(
        name=f"{name}[diag]",
        case_json_path=case_json_path,
        run_dir=diag_dir,
        binary=binary,
        device=device,
        three_legs=True,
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
        sc = diag_rec.get("scene") or {}
        wmg = sc.get("wall_map_guard") or {}
        totals_by_group = {
            lbl: g for lbl, g in zip(wmg.get("wall_groups") or [], wmg.get("totals") or [])
        }
        out = {
            "capture_times_s": [t1, t2, t3],
            "c0_config": meta.get("c0_config"),
            "legs": leg_statuses,
            "acceptance": sc.get("acceptance"),
            "max_speed_m_s_up_to_t3": sc.get("max_speed_m_s"),
            "guard_speed_m_s": sc.get("guard_speed_m_s"),
            "particle_state_at_t3": particle_diag,
            "peak_vram_mib": diag_analysis["health"]["peak_vram_mib"],
            "elapsed_s": diag_analysis["performance"]["elapsed_s"],
            "gpu_h_per_s": diag_analysis["performance"]["gpu_h_per_s"],
            "guard": diag_analysis["health"]["guard"],
            "guard_by_group": {
                lbl: {
                    "uses": int(g.get("uses", 0)),
                    "moved_m": float(g.get("moved_m", 0.0)),
                    "energy_j": float(g.get("energy_j", 0.0)),
                }
                for lbl, g in totals_by_group.items()
            },
            "housing_inside_end": diag_analysis["health"]["housing_inside_end"],
            "fluid_particles": diag_analysis["health"]["fluid_particles"],
            "device": diag_rec.get("device"),
            "code_revision": diag_rec.get("code_revision"),
        }
        (diag_dir / "diag_summary.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(
            f"[diag] {name}: t3={t3:.6f}s, acc.pass={out['acceptance'].get('pass')}, "
            f"deep_inside={out['acceptance'].get('fluid_deeper_than_spacing_inside_bodies')}, "
            f"max|u|={particle_diag['speed_percentiles_m_s']['max']} m/s, "
            f"guard_uses={out['guard']['total_uses']}, in_mesh={particle_diag['top5_fastest'][0]['in_gear_mesh_zone']}",
            flush=True,
        )
        return out
    return None


def pct_delta(val: float | None, base: float | None) -> float | None:
    if val is None or base is None or base == 0.0:
        return None
    return 100.0 * (val - base) / base


def summarize(data_dir: pathlib.Path, gpu_sessions: list[dict[str, Any]]) -> dict[str, Any]:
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
        diag_slices_src = diag_dir / "slices.png"

        if not meta_path.exists() and not analysis_path.exists():
            continue

        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        analysis = json.loads(analysis_path.read_text(encoding="utf-8")) if analysis_path.exists() else None
        diag = json.loads(diag_summary_path.read_text(encoding="utf-8")) if diag_summary_path.exists() else None

        abort_info = None
        for leg in meta.get("legs", []):
            if leg.get("exit_code", 0) != 0:
                abort_info = leg.get("speed_guard_abort") or parse_speed_guard_abort(leg.get("stderr_tail", ""))
                break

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
            tracked_png_rel = f"validation/runs/M1-036/stage2a_churning_v2/{dst.name}"

        for fname in ("record.json", "leg1.json", "leg2.json", "state_000.bin", "state_001.bin", "state_002.bin"):
            fpath = run_dir / fname
            if fpath.exists():
                raw_manifest.append(
                    {
                        "relative_path": f"validation/runs/M1-036/stage2a_churning_v2/{name}/{fname}",
                        "bytes": fpath.stat().st_size,
                        "sha256": sha256_file(fpath),
                    }
                )
        if diag_dir.exists():
            for fname in ("record.json", "leg1.json", "leg2.json", "state_000.bin", "state_001.bin", "state_002.bin"):
                fpath = diag_dir / fname
                if fpath.exists():
                    raw_manifest.append(
                        {
                            "relative_path": f"validation/runs/M1-036/stage2a_churning_v2/{name}/diag_pre_abort/{fname}",
                            "bytes": fpath.stat().st_size,
                            "sha256": sha256_file(fpath),
                        }
                    )

        case_status = "completed" if analysis is not None else ("aborted_speed_guard" if abort_info else "aborted")
        runs_out[name] = {
            "op": spec["op"],
            "dp_mm": spec["dp_mm"],
            "extra_flags": spec["extra_flags"],
            "c0_config": meta.get("c0_config"),
            "max_speed_m_s": meta.get("max_speed_m_s"),
            "guard_speed_m_s": meta.get("guard_speed_m_s"),
            "peak_u_over_v_tip1": meta.get("peak_u_over_v_tip1"),
            "speed_guard_headroom_frac": meta.get("speed_guard_headroom_frac"),
            "status": case_status,
            "health_pass": bool(analysis["health"]["health_pass"]) if analysis is not None else False,
            "speed_guard_abort": abort_info,
            "tracked_slices_png": tracked_png_rel,
            "slices_basis": "full_0.50s" if slices_src.exists() else ("pre_abort_3leg" if diag_slices_src.exists() else None),
            "legs": meta.get("legs", []),
            "analysis": analysis,
            "pre_abort_diagnostic": diag,
        }

    # Include any calibration attempt records if present
    calibration_attempts: list[dict[str, Any]] = []
    calib_root = data_dir / "calibration"
    if calib_root.exists():
        for meta_file in sorted(calib_root.glob("*/*/run_meta.json")):
            calibration_attempts.append(json.loads(meta_file.read_text(encoding="utf-8")))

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
        base_vram = base["health"]["peak_vram_mib"]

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
                "vram_delta_mib": (
                    ns["health"]["peak_vram_mib"] - base_vram
                    if (ns["health"]["peak_vram_mib"] is not None and base_vram is not None)
                    else None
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
                "vram_baseline_mib": base_vram,
                "vram_variant_mib": mc["health"]["peak_vram_mib"],
                "vram_delta_mib": (
                    mc["health"]["peak_vram_mib"] - base_vram
                    if (mc["health"]["peak_vram_mib"] is not None and base_vram is not None)
                    else None
                ),
                "triggers_1mm_paired_sensitivity": bool(dp_tot is not None and abs(dp_tot) > 10.0),
            }

    completed_count = sum(1 for r in runs_out.values() if r["status"] == "completed")
    all_health_pass = len(runs_out) == len(CASES) and all(r["health_pass"] for r in runs_out.values())
    if runs_out and not all(r["health_pass"] for r in runs_out.values()):
        verdict = "fail_health"
    elif len(runs_out) < len(CASES):
        verdict = "incomplete"
    else:
        p11 = runs_out["op11_15mm"]["analysis"]
        band = p11["fig7"]["band_status"]
        share_ok = p11["power_w"]["pinion_share_ok"]
        if band == "within_1sd" and share_ok:
            verdict = "pass_stage2a_within_1sd"
        elif band in ("within_1sd", "within_2sd"):
            verdict = "pass_stage2a_within_2sd"
        else:
            verdict = "pass_health_outside_band"

    c0_mults_used = sorted(
        {
            r["c0_config"]["c0_mult"]
            for r in runs_out.values()
            if r.get("c0_config") and r["c0_config"].get("c0_mult") is not None
        }
    )

    summary = {
        "authorship": "LLM-built (R26/A121), not expert-reviewed",
        "item": "M1-036",
        "stage": "stage2a_churning_v2",
        "profile": "cuda-floor-030",
        "c0_mults_used": c0_mults_used,
        "code_revision": code_rev or git_head_sha(),
        "device": device_info,
        "gpu_telemetry_sessions": gpu_sessions,
        "raw_data_root": "/work/particlesimulation-data/validation/runs/M1-036/stage2a_churning_v2",
        "cases_attempted": len(runs_out),
        "cases_completed_0_50s": completed_count,
        "all_cases_completed": completed_count == len(CASES),
        "all_health_pass": all_health_pass,
        "verdict": verdict,
        "runs": runs_out,
        "calibration_attempts": calibration_attempts,
        "sensitivities_15mm": sensitivities,
        "raw_outputs_manifest": raw_manifest,
    }
    out_path = HERE / "result.json"
    out_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"[summary] wrote {out_path} ({completed_count}/{len(CASES)} completed, "
        f"all_health_pass={all_health_pass}, verdict={verdict})",
        flush=True,
    )
    return summary


def main() -> None:
    p = argparse.ArgumentParser(description="Run M1-036 Stage 2a v2 churning-loss suite with c0 headroom.")
    p.add_argument("--data-dir", type=pathlib.Path, default=DEFAULT_DATA_DIR)
    p.add_argument("--binary", type=pathlib.Path, default=DEFAULT_BIN)
    p.add_argument("--device", type=int, default=0)
    p.add_argument("--c0-mult", type=float, default=2.5, help="Sound speed multiplier over 10*u_scale (default: 2.5)")
    p.add_argument("--cases", nargs="+", default=None, help="Ordered list of case names to run")
    p.add_argument("--run-subdir", type=str, default=None, help="Optional subdir under data-dir (e.g. calibration/c0_2p5)")
    p.add_argument("--generate-only", action="store_true")
    p.add_argument("--diag-pre-abort", action="store_true")
    p.add_argument("--pre-abort-margin-steps", type=int, default=5, help="Steps before first_exceed_step for diag capture")
    p.add_argument("--summarize-only", action="store_true")
    p.add_argument("--stop-on-fail", action="store_true", help="Stop remaining cases if a case fails health")
    args = p.parse_args()

    telemetry_path = args.data_dir / "gpu_telemetry_sessions.json"
    sessions: list[dict[str, Any]] = (
        json.loads(telemetry_path.read_text(encoding="utf-8")) if telemetry_path.exists() else []
    )

    if args.summarize_only:
        summarize(args.data_dir, sessions)
        return

    case_names = args.cases if args.cases else [c["name"] for c in CASES]
    unknown = [n for n in case_names if n not in CASE_BY_NAME]
    if unknown:
        raise SystemExit(f"Unknown case(s): {unknown}")

    if args.diag_pre_abort:
        if not args.binary.exists():
            raise SystemExit(f"Release binary not found: {args.binary}")
        gpu_before = query_nvidia_smi()
        print(f"[gpu before] {json.dumps(gpu_before)}", flush=True)
        for name in case_names:
            run_pre_abort_diagnostic(
                CASE_BY_NAME[name],
                data_dir=args.data_dir,
                binary=args.binary,
                device=args.device,
                margin_steps=args.pre_abort_margin_steps,
            )
        gpu_after = query_nvidia_smi()
        print(f"[gpu after] {json.dumps(gpu_after)}", flush=True)
        sessions.append(
            {
                "mode": "diag_pre_abort",
                "cases": case_names,
                "before": gpu_before,
                "after": gpu_after,
            }
        )
        telemetry_path.write_text(json.dumps(sessions, indent=2) + "\n", encoding="utf-8")
        summarize(args.data_dir, sessions)
        return

    if args.generate_only:
        base_dir = args.data_dir / args.run_subdir if args.run_subdir else args.data_dir
        for name in case_names:
            spec = CASE_BY_NAME[name]
            generate_case(spec, out_path=base_dir / "cases" / f"{name}.json", c0_mult=args.c0_mult)
        return

    if not args.binary.exists():
        raise SystemExit(f"Release binary not found: {args.binary}")

    gpu_before = query_nvidia_smi()
    print(f"[gpu before] {json.dumps(gpu_before)}", flush=True)

    for name in case_names:
        spec = CASE_BY_NAME[name]
        res = run_case(
            spec,
            data_dir=args.data_dir,
            run_subdir=args.run_subdir,
            binary=args.binary,
            device=args.device,
            c0_mult=args.c0_mult,
        )
        if args.stop_on_fail:
            analysis = res.get("analysis")
            if analysis is None or not analysis["health"]["health_pass"]:
                print(f"[stop] {name} failed health gate; halting remaining cases.", flush=True)
                break

    gpu_after = query_nvidia_smi()
    print(f"[gpu after] {json.dumps(gpu_after)}", flush=True)
    args.data_dir.mkdir(parents=True, exist_ok=True)
    sessions.append(
        {
            "cases": case_names,
            "c0_mult": args.c0_mult,
            "run_subdir": args.run_subdir,
            "before": gpu_before,
            "after": gpu_after,
        }
    )
    telemetry_path.write_text(json.dumps(sessions, indent=2) + "\n", encoding="utf-8")
    if args.run_subdir is None:
        summarize(args.data_dir, sessions)


if __name__ == "__main__":
    main()
