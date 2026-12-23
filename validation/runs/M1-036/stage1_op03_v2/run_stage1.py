#!/usr/bin/env python3
"""Run M1-036 Stage 1 v2 (OP-03 --c0-mult calibration + 2.0/1.5/1.0 mm oil distribution) on RTX A2000.

LLM-built (R26/A120), not expert-reviewed.
Executes each case in 3 bit-exact resumable legs (0.20, 0.50, 1.00 s, --save-every 0.1), converts
each leg's PSSTATE checkpoint to watch format (state_000/001/002.bin), runs frozen `analyse.py`
and renders 6-panel 2D XY/XZ oil-distribution slices, and records `result.json` with verified
SHA-256 manifests of raw outputs in `/work/particlesimulation-data/validation/runs/M1-036/stage1_op03_v2/`.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[3]
DEFAULT_RAW_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-036/stage1_op03_v2")
BUILD_CASE = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
ANALYSE_PY = REPO_ROOT / "validation/runs/M1-036/analyse.py"
BINARY = REPO_ROOT / "target/release/particlesimulation"

LEG_TIMES_S = (0.20, 0.50, 1.00)
OP03_VTIP1_M_S = math.pi * 0.0825 * 540.0 / 60.0  # 2.332632545... m/s

DEFAULT_CASES: dict[str, dict[str, Any]] = {
    "op03_2mm": {"name": "op03_2mm", "dp_mm": 2.0, "no_wall_suction": False, "baseline": True},
    "op03_2mm_c0_20": {"name": "op03_2mm_c0_20", "dp_mm": 2.0, "no_wall_suction": False, "baseline": False},
    "op03_15mm": {"name": "op03_15mm", "dp_mm": 1.5, "no_wall_suction": False, "baseline": True},
    "op03_15mm_no_suction": {"name": "op03_15mm_no_suction", "dp_mm": 1.5, "no_wall_suction": True, "baseline": False},
    "op03_1mm": {"name": "op03_1mm", "dp_mm": 1.0, "no_wall_suction": False, "baseline": True},
    "op03_1mm_no_suction": {"name": "op03_1mm_no_suction", "dp_mm": 1.0, "no_wall_suction": True, "baseline": False},
}


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def query_nvidia_smi() -> dict[str, Any]:
    cmd = [
        "nvidia-smi",
        "--query-gpu=index,name,pci.bus_id,clocks.current.graphics,temperature.gpu",
        "--format=csv,noheader",
    ]
    cvd = os.environ.get("CUDA_VISIBLE_DEVICES", "").strip()
    if cvd and cvd != "-1":
        cmd.extend(["-i", cvd])
    try:
        out = subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT).strip()
        return {
            "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "cuda_visible_devices": cvd or None,
            "csv_rows": [line.strip() for line in out.splitlines() if line.strip()],
        }
    except Exception as exc:
        return {
            "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "cuda_visible_devices": cvd or None,
            "error": str(exc),
        }


def git_head_sha() -> str:
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True
    ).strip()


def find_latest_state(run_dir: pathlib.Path, stem: str) -> pathlib.Path:
    pattern = re.compile(rf"^{re.escape(stem)}\.state_(\d+)\.bin$")
    matches: list[tuple[int, pathlib.Path]] = []
    for p in run_dir.iterdir():
        m = pattern.match(p.name)
        if m:
            matches.append((int(m.group(1)), p))
    if not matches:
        raise FileNotFoundError(f"No saved state matching {stem}.state_*.bin in {run_dir}")
    matches.sort(key=lambda item: item[0])
    return matches[-1][1]


def build_case_json(
    case_spec: dict[str, Any],
    cases_dir: pathlib.Path,
    *,
    c0_mult: float,
    tag: str | None = None,
) -> pathlib.Path:
    cases_dir.mkdir(parents=True, exist_ok=True)
    fname = f"{tag or case_spec['name']}.json"
    out_path = cases_dir / fname
    cmd = [
        sys.executable,
        "-I",
        str(BUILD_CASE),
        "--op",
        "OP-03",
        "--dp-mm",
        f"{case_spec['dp_mm']}",
        "--end-time-s",
        "1.0",
        "--ramp-s",
        "0.05",
        "--profile",
        "cuda-floor-030",
        "--c0-mult",
        f"{c0_mult:g}",
        "--out",
        str(out_path),
    ]
    if case_spec["no_wall_suction"]:
        cmd.append("--no-wall-suction")
    subprocess.run(cmd, check=True, cwd=REPO_ROOT)
    return out_path


def run_one_case(
    case_spec: dict[str, Any],
    *,
    raw_dir: pathlib.Path,
    device: int,
    c0_mult: float,
    judges_mod: Any,
    copy_slices: bool = True,
    subdir_name: str | None = None,
) -> dict[str, Any]:
    name = subdir_name or case_spec["name"]
    cases_dir = raw_dir / "cases"
    run_dir = raw_dir / name
    run_dir.mkdir(parents=True, exist_ok=True)
    case_json = build_case_json(case_spec, cases_dir, c0_mult=c0_mult, tag=name)
    case_data = json.loads(case_json.read_text(encoding="utf-8"))
    c0_m_s = float(case_data["scene"]["sound_speed_m_s"])

    gpu_before = query_nvidia_smi()
    leg_records: list[dict[str, Any]] = []
    prev_state: pathlib.Path | None = None
    leg_specs = [
        ("leg1", LEG_TIMES_S[0], "state_000.bin"),
        ("leg2", LEG_TIMES_S[1], "state_001.bin"),
        ("record", LEG_TIMES_S[2], "state_002.bin"),
    ]

    peak_speed_m_s = 0.0
    total_wall_s = 0.0
    peak_vram_mib = 0.0

    for stem, end_t, watch_name in leg_specs:
        out_json = run_dir / f"{stem}.json"
        cmd = [
            str(BINARY),
            "run",
            str(case_json),
            "--device",
            str(device),
            "--end-time",
            f"{end_t:.2f}",
            "--save-every",
            "0.1",
            "--out",
            str(out_json),
        ]
        if prev_state is not None:
            cmd.extend(["--resume", str(prev_state), "--allow-other-revision"])

        print(f"[{name}] running {stem} (end_time={end_t:.2f} s, c0_mult={c0_mult:g}, c0={c0_m_s:.2f} m/s) ...", flush=True)
        t0 = time.monotonic()
        proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
        wall_s = time.monotonic() - t0
        total_wall_s += wall_s
        if proc.returncode != 0:
            gpu_after = query_nvidia_smi()
            return {
                "name": name,
                "dp_mm": case_spec["dp_mm"],
                "c0_mult": c0_mult,
                "sound_speed_m_s": c0_m_s,
                "speed_guard_limit_m_s": round(0.1 * c0_m_s, 4),
                "no_wall_suction": case_spec["no_wall_suction"],
                "baseline": case_spec["baseline"],
                "status": "failed",
                "failed_leg": stem,
                "returncode": proc.returncode,
                "wall_s": round(wall_s, 3),
                "total_wall_s": round(total_wall_s, 3),
                "legs_completed": leg_records,
                "stdout_tail": proc.stdout[-2500:],
                "stderr_tail": proc.stderr[-2500:],
                "gpu_before": gpu_before,
                "gpu_after": gpu_after,
            }

        saved_state = find_latest_state(run_dir, stem)
        watch_path = run_dir / watch_name
        judges_mod.write_watch_state(saved_state, watch_path)
        prev_state = saved_state

        rec_data = json.loads(out_json.read_text(encoding="utf-8"))
        scene = rec_data.get("scene") or {}
        perf = scene.get("performance") or {}
        leg_max_spd = float(scene.get("max_speed_m_s") or 0.0)
        peak_speed_m_s = max(peak_speed_m_s, leg_max_spd)
        leg_vram = float(perf.get("peak_device_memory_mib") or 0.0)
        peak_vram_mib = max(peak_vram_mib, leg_vram)
        leg_records.append(
            {
                "leg": stem,
                "end_time_s": end_t,
                "steps": scene.get("steps"),
                "wall_s": round(wall_s, 3),
                "record_elapsed_s": perf.get("elapsed_s"),
                "peak_vram_mib": perf.get("peak_device_memory_mib"),
                "max_speed_m_s": leg_max_spd,
                "max_speed_over_vtip1": round(leg_max_spd / OP03_VTIP1_M_S, 4),
                "saved_state": saved_state.name,
                "watch_state": watch_name,
            }
        )
        print(
            f"[{name}] {stem} done in {wall_s:.2f}s "
            f"(elapsed_s={perf.get('elapsed_s')}, peak_vram={perf.get('peak_device_memory_mib')} MiB, "
            f"max|u|={leg_max_spd:.3f} m/s = {leg_max_spd / OP03_VTIP1_M_S:.3f}x v_tip1)",
            flush=True,
        )

    gpu_after = query_nvidia_smi()

    # Run frozen analyse.py and render 6-panel 2D slices
    analysis_json = run_dir / "analysis.json"
    slices_raw_png = run_dir / "slices.png"
    analyse_cmd = [
        sys.executable,
        str(ANALYSE_PY),
        "--run-dir",
        str(run_dir),
        "--op",
        "OP-03",
        "--slice-times",
        f"{LEG_TIMES_S[0]:.2f}",
        f"{LEG_TIMES_S[1]:.2f}",
        f"{LEG_TIMES_S[2]:.2f}",
        "--out-json",
        str(analysis_json),
        "--render-slices",
        str(slices_raw_png),
    ]
    subprocess.run(analyse_cmd, check=True, cwd=REPO_ROOT)
    analysis = json.loads(analysis_json.read_text(encoding="utf-8"))

    slices_tracked_rel: str | None = None
    slices_png_bytes: int | None = None
    if copy_slices:
        tracked_png = HERE / f"{name}_slices.png"
        shutil.copy2(slices_raw_png, tracked_png)
        slices_tracked_rel = f"validation/runs/M1-036/stage1_op03_v2/{tracked_png.name}"
        slices_png_bytes = tracked_png.stat().st_size

    # Raw output SHA-256 manifest
    raw_manifest: dict[str, dict[str, Any]] = {}
    for fname in ("record.json", "leg1.json", "leg2.json", "analysis.json", "state_000.bin", "state_001.bin", "state_002.bin"):
        fpath = run_dir / fname
        if fpath.exists():
            raw_manifest[fname] = {
                "raw_path": f"/work/particlesimulation-data/validation/runs/M1-036/stage1_op03_v2/{name}/{fname}",
                "bytes": fpath.stat().st_size,
                "sha256": sha256_file(fpath),
            }

    guard_limit = 0.1 * c0_m_s
    headroom_pct = 100.0 * (guard_limit - peak_speed_m_s) / guard_limit if guard_limit > 0 else 0.0

    # Total simulated time is 1.0 s across the 3 legs; sum record_elapsed_s across legs for true GPU-h/s
    sum_leg_elapsed_s = sum(float(lg.get("record_elapsed_s") or 0.0) for lg in leg_records)
    true_gpu_h_per_s = sum_leg_elapsed_s / 3600.0 if sum_leg_elapsed_s > 0.0 else None

    return {
        "name": name,
        "dp_mm": case_spec["dp_mm"],
        "c0_mult": c0_mult,
        "sound_speed_m_s": c0_m_s,
        "speed_guard_limit_m_s": round(guard_limit, 4),
        "peak_max_speed_m_s": round(peak_speed_m_s, 6),
        "peak_max_speed_over_vtip1": round(peak_speed_m_s / OP03_VTIP1_M_S, 4),
        "speed_guard_headroom_pct": round(headroom_pct, 2),
        "no_wall_suction": case_spec["no_wall_suction"],
        "baseline": case_spec["baseline"],
        "status": "completed",
        "legs": leg_records,
        "total_wall_s": round(total_wall_s, 3),
        "total_solver_elapsed_s": round(sum_leg_elapsed_s, 3),
        "total_gpu_h_per_s": round(true_gpu_h_per_s, 6) if true_gpu_h_per_s is not None else None,
        "peak_vram_mib": peak_vram_mib,
        "gpu_before": gpu_before,
        "gpu_after": gpu_after,
        "analysis": analysis,
        "slices_png": slices_tracked_rel,
        "slices_png_bytes": slices_png_bytes,
        "raw_manifest": raw_manifest,
    }


def compute_suction_delta(base: dict[str, Any], nosuc: dict[str, Any]) -> dict[str, Any] | None:
    if base.get("status") != "completed" or nosuc.get("status") != "completed":
        return None
    bp = base["analysis"]["power_w"]
    np_ = nosuc["analysis"]["power_w"]
    bt = base["analysis"]["torque_nm"]
    nt = nosuc["analysis"]["torque_nm"]
    bg = base["analysis"]["health"]["guard"]
    ng = nosuc["analysis"]["health"]["guard"]

    def pct(new: float | None, old: float | None) -> float | None:
        if new is None or old is None or old == 0.0:
            return None
        return 100.0 * (new - old) / old

    uses_ratio = (
        (ng["total_uses"] / bg["total_uses"]) if bg["total_uses"] > 0 else None
    )
    return {
        "baseline_case": base["name"],
        "no_suction_case": nosuc["name"],
        "dp_mm": base["dp_mm"],
        "delta_p_total_pct": pct(np_["total"], bp["total"]),
        "delta_p_pinion_pct": pct(np_["pinion"], bp["pinion"]),
        "delta_p_wheel_pct": pct(np_["wheel"], bp["wheel"]),
        "delta_t1_nm": (nt["pinion"]["mean"] - bt["pinion"]["mean"])
        if (nt["pinion"]["mean"] is not None and bt["pinion"]["mean"] is not None)
        else None,
        "delta_t2_nm": (nt["wheel"]["mean"] - bt["wheel"]["mean"])
        if (nt["wheel"]["mean"] is not None and bt["wheel"]["mean"] is not None)
        else None,
        "baseline_p_total_w": bp["total"],
        "no_suction_p_total_w": np_["total"],
        "baseline_guard_uses": bg["total_uses"],
        "no_suction_guard_uses": ng["total_uses"],
        "guard_total_uses_ratio": uses_ratio,
        "reference_m1_118_pr360_single_wheel_1mm_delta_pct": -14.44,
    }


def build_summary_result(
    runs: dict[str, dict[str, Any]],
    *,
    calibrated_c0_mult: float | None,
    calibration_trials: list[dict[str, Any]],
    gpu_start: dict[str, Any],
    gpu_end: dict[str, Any],
    stopped_reason: str | None = None,
) -> dict[str, Any]:
    baseline_names = ["op03_2mm", "op03_15mm", "op03_1mm"]
    baseline_healthy = all(
        name in runs
        and runs[name].get("status") == "completed"
        and bool(runs[name]["analysis"]["health"]["health_pass"])
        for name in baseline_names
    )
    stage1_verdict = "STAGE1_PASS" if baseline_healthy else "STAGE1_FAIL"

    deltas: dict[str, Any] = {}
    if "op03_15mm" in runs and "op03_15mm_no_suction" in runs:
        d = compute_suction_delta(runs["op03_15mm"], runs["op03_15mm_no_suction"])
        if d is not None:
            deltas["1.5mm"] = d
    if "op03_1mm" in runs and "op03_1mm_no_suction" in runs:
        d = compute_suction_delta(runs["op03_1mm"], runs["op03_1mm_no_suction"])
        if d is not None:
            deltas["1.0mm"] = d

    return {
        "authorship": "LLM-built (R26/A120), not expert-reviewed",
        "assignment": "R26/A120",
        "item": "M1-036-stage1-op03-c0",
        "code_revision": git_head_sha(),
        "profile": "cuda-floor-030",
        "operating_point": "OP-03",
        "v_tip1_m_s": round(OP03_VTIP1_M_S, 6),
        "calibrated_c0_mult": calibrated_c0_mult,
        "calibration_trials": calibration_trials,
        "t_sim_s": 1.0,
        "ramp_s": 0.05,
        "steady_window_s": [0.40, 1.00],
        "slice_times_s": list(LEG_TIMES_S),
        "raw_output_root": "/work/particlesimulation-data/validation/runs/M1-036/stage1_op03_v2",
        "gpu_session_start": gpu_start,
        "gpu_session_end": gpu_end,
        "stage1_verdict": stage1_verdict,
        "gates_stage2b_1mm_churning": baseline_healthy,
        "stopped_reason": stopped_reason,
        "runs": runs,
        "no_wall_suction_deltas": deltas,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Execute M1-036 Stage 1 v2 OP-03 runs on RTX A2000.")
    p.add_argument("--raw-dir", type=pathlib.Path, default=DEFAULT_RAW_DIR)
    p.add_argument("--device", type=int, default=0)
    p.add_argument("--c0-mult", type=float, default=None, help="Explicit c0_mult to use for --cases")
    p.add_argument("--cases", nargs="*", default=None, help="Subset of case names to run")
    p.add_argument("--no-copy-slices", action="store_true", help="Do not copy slice PNG into tracked dir")
    p.add_argument("--subdir", default=None, help="Override raw subdir name (single case only)")
    args = p.parse_args()

    if not BINARY.exists():
        raise FileNotFoundError(f"Release binary not found at {BINARY}; build it first on CPU.")

    sys.path.insert(0, str(REPO_ROOT / "validation/metrics/small_set"))
    import judges  # type: ignore

    result_path = HERE / "result.json"
    runs: dict[str, dict[str, Any]] = {}
    calibration_trials: list[dict[str, Any]] = []
    calibrated_c0_mult: float | None = None
    if result_path.exists():
        try:
            prev = json.loads(result_path.read_text(encoding="utf-8"))
            if isinstance(prev.get("runs"), dict):
                runs.update(prev["runs"])
            if isinstance(prev.get("calibration_trials"), list):
                calibration_trials = prev["calibration_trials"]
            calibrated_c0_mult = prev.get("calibrated_c0_mult")
        except Exception:
            pass

    gpu_start = query_nvidia_smi()
    stopped_reason: str | None = None

    if args.cases:
        if args.c0_mult is None:
            if calibrated_c0_mult is None:
                raise ValueError("--c0-mult is required when running --cases without prior calibration")
            c0_mult = float(calibrated_c0_mult)
        else:
            c0_mult = float(args.c0_mult)
        for cname in args.cases:
            if cname not in DEFAULT_CASES:
                raise ValueError(f"Unknown case {cname!r}; expected one of {sorted(DEFAULT_CASES)}")
            spec = DEFAULT_CASES[cname]
            res = run_one_case(
                spec,
                raw_dir=args.raw_dir,
                device=args.device,
                c0_mult=c0_mult,
                judges_mod=judges,
                copy_slices=not args.no_copy_slices,
                subdir_name=args.subdir if len(args.cases) == 1 else None,
            )
            key = args.subdir if (args.subdir and len(args.cases) == 1) else cname
            runs[key] = res
            if cname == "op03_2mm" and res.get("status") == "completed" and res["analysis"]["health"]["health_pass"]:
                calibrated_c0_mult = c0_mult
            summary = build_summary_result(
                runs,
                calibrated_c0_mult=calibrated_c0_mult,
                calibration_trials=calibration_trials,
                gpu_start=gpu_start,
                gpu_end=query_nvidia_smi(),
                stopped_reason=stopped_reason,
            )
            result_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"Done running {args.cases}. Stage 1 verdict: {summary['stage1_verdict']}", flush=True)
        return

    # Full automated Stage 1 v2 flow: calibrate c0_mult on op03_2mm -> 1.5mm + no_suction -> gate -> 1.0mm
    for try_c0 in (2.5, 3.5, 4.5):
        res = run_one_case(
            DEFAULT_CASES["op03_2mm"],
            raw_dir=args.raw_dir,
            device=args.device,
            c0_mult=try_c0,
            judges_mod=judges,
            copy_slices=True,
            subdir_name="op03_2mm" if try_c0 == 2.5 else f"op03_2mm_c0_{int(round(try_c0 * 10))}",
        )
        calibration_trials.append(
            {
                "c0_mult": try_c0,
                "status": res["status"],
                "health_pass": res["analysis"]["health"]["health_pass"] if res["status"] == "completed" else False,
                "peak_max_speed_m_s": res.get("peak_max_speed_m_s"),
                "peak_max_speed_over_vtip1": res.get("peak_max_speed_over_vtip1"),
                "speed_guard_headroom_pct": res.get("speed_guard_headroom_pct"),
                "failed_leg": res.get("failed_leg"),
                "stderr_tail": res.get("stderr_tail"),
            }
        )
        if res["status"] == "completed" and res["analysis"]["health"]["health_pass"]:
            calibrated_c0_mult = try_c0
            runs["op03_2mm"] = res
            # Ensure op03_2mm_slices.png exists if we escalated beyond 2.5
            if try_c0 != 2.5 and res.get("slices_png"):
                src = REPO_ROOT / res["slices_png"]
                dst = HERE / "op03_2mm_slices.png"
                if src != dst and src.exists():
                    shutil.copy2(src, dst)
                    runs["op03_2mm"]["slices_png"] = "validation/runs/M1-036/stage1_op03_v2/op03_2mm_slices.png"
            break
        runs[res["name"]] = res

    if calibrated_c0_mult is None:
        stopped_reason = "op03_2mm failed health/speed-guard up to c0_mult=4.5"
        summary = build_summary_result(
            runs,
            calibrated_c0_mult=None,
            calibration_trials=calibration_trials,
            gpu_start=gpu_start,
            gpu_end=query_nvidia_smi(),
            stopped_reason=stopped_reason,
        )
        result_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"STOP: {stopped_reason}", file=sys.stderr, flush=True)
        return

    # Optional quick c0_mult=2.0 check if c0_mult=2.5 passed with peak < 1.75 * v_tip1
    if calibrated_c0_mult == 2.5 and (runs["op03_2mm"].get("peak_max_speed_m_s") or 999.0) < 1.75 * OP03_VTIP1_M_S:
        res20 = run_one_case(
            DEFAULT_CASES["op03_2mm_c0_20"],
            raw_dir=args.raw_dir,
            device=args.device,
            c0_mult=2.0,
            judges_mod=judges,
            copy_slices=False,
        )
        runs["op03_2mm_c0_20"] = res20
        calibration_trials.append(
            {
                "c0_mult": 2.0,
                "status": res20["status"],
                "health_pass": res20["analysis"]["health"]["health_pass"] if res20["status"] == "completed" else False,
                "peak_max_speed_m_s": res20.get("peak_max_speed_m_s"),
                "peak_max_speed_over_vtip1": res20.get("peak_max_speed_over_vtip1"),
                "speed_guard_headroom_pct": res20.get("speed_guard_headroom_pct"),
                "failed_leg": res20.get("failed_leg"),
            }
        )
        # Keep the safer c0_mult with >= 15% speed headroom for 1.5/1.0 mm
        if (
            res20["status"] == "completed"
            and res20["analysis"]["health"]["health_pass"]
            and (res20.get("speed_guard_headroom_pct") or 0.0) >= 15.0
        ):
            print(
                f"Note: c0_mult=2.0 also passed with {res20['speed_guard_headroom_pct']:.1f}% headroom; "
                f"keeping safer c0_mult={calibrated_c0_mult:g} for 1.5/1.0 mm.",
                flush=True,
            )

    summary = build_summary_result(
        runs,
        calibrated_c0_mult=calibrated_c0_mult,
        calibration_trials=calibration_trials,
        gpu_start=gpu_start,
        gpu_end=query_nvidia_smi(),
    )
    result_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 1.5 mm baseline + no_suction
    for cname in ("op03_15mm", "op03_15mm_no_suction"):
        res = run_one_case(
            DEFAULT_CASES[cname],
            raw_dir=args.raw_dir,
            device=args.device,
            c0_mult=calibrated_c0_mult,
            judges_mod=judges,
            copy_slices=True,
        )
        runs[cname] = res
        summary = build_summary_result(
            runs,
            calibrated_c0_mult=calibrated_c0_mult,
            calibration_trials=calibration_trials,
            gpu_start=gpu_start,
            gpu_end=query_nvidia_smi(),
        )
        result_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Gate to 1.0 mm: proceed ONLY if BOTH op03_2mm and op03_15mm pass all RULES.md mandatory health gates
    ok_2mm = runs["op03_2mm"]["status"] == "completed" and runs["op03_2mm"]["analysis"]["health"]["health_pass"]
    ok_15mm = runs["op03_15mm"]["status"] == "completed" and runs["op03_15mm"]["analysis"]["health"]["health_pass"]
    if not (ok_2mm and ok_15mm):
        stopped_reason = f"Gate to 1.0 mm failed (op03_2mm={ok_2mm}, op03_15mm={ok_15mm})"
        summary = build_summary_result(
            runs,
            calibrated_c0_mult=calibrated_c0_mult,
            calibration_trials=calibration_trials,
            gpu_start=gpu_start,
            gpu_end=query_nvidia_smi(),
            stopped_reason=stopped_reason,
        )
        result_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"STOP: {stopped_reason}", file=sys.stderr, flush=True)
        return

    # Run op03_1mm
    res_1mm = run_one_case(
        DEFAULT_CASES["op03_1mm"],
        raw_dir=args.raw_dir,
        device=args.device,
        c0_mult=calibrated_c0_mult,
        judges_mod=judges,
        copy_slices=True,
    )
    runs["op03_1mm"] = res_1mm
    summary = build_summary_result(
        runs,
        calibrated_c0_mult=calibrated_c0_mult,
        calibration_trials=calibration_trials,
        gpu_start=gpu_start,
        gpu_end=query_nvidia_smi(),
    )
    result_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Optional op03_1mm_no_suction if op03_1mm passes health AND |delta_p_total_pct| > 10% at 1.5 mm
    ok_1mm = res_1mm["status"] == "completed" and res_1mm["analysis"]["health"]["health_pass"]
    d15 = (summary.get("no_wall_suction_deltas") or {}).get("1.5mm") or {}
    d15_pct = d15.get("delta_p_total_pct")
    if ok_1mm and d15_pct is not None and abs(float(d15_pct)) > 10.0:
        est_1mm_s = float(res_1mm.get("total_wall_s") or 0.0)
        if est_1mm_s <= 4000.0:
            print(
                f"1.5 mm |delta_P_total| = {abs(float(d15_pct)):.2f}% > 10% and op03_1mm took {est_1mm_s:.0f}s; "
                f"running op03_1mm_no_suction per RULES.md §4.",
                flush=True,
            )
            res_1mm_ns = run_one_case(
                DEFAULT_CASES["op03_1mm_no_suction"],
                raw_dir=args.raw_dir,
                device=args.device,
                c0_mult=calibrated_c0_mult,
                judges_mod=judges,
                copy_slices=False,
            )
            runs["op03_1mm_no_suction"] = res_1mm_ns
        else:
            print(
                f"Skipping op03_1mm_no_suction: op03_1mm took {est_1mm_s:.0f}s (> 4000s budget).",
                flush=True,
            )

    final_summary = build_summary_result(
        runs,
        calibrated_c0_mult=calibrated_c0_mult,
        calibration_trials=calibration_trials,
        gpu_start=gpu_start,
        gpu_end=query_nvidia_smi(),
        stopped_reason=stopped_reason,
    )
    result_path.write_text(json.dumps(final_summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Stage 1 v2 verdict: {final_summary['stage1_verdict']}", flush=True)


if __name__ == "__main__":
    main()
