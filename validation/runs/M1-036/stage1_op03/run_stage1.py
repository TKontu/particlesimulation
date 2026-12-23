#!/usr/bin/env python3
"""Run M1-036 Stage 1 (OP-03 oil distribution at 2.0 / 1.5 / 1.0 mm + --no-wall-suction) on RTX A2000.

LLM-built (R26/A117), not expert-reviewed.
Executes each case in 3 bit-exact resumable legs (0.20, 0.50, 1.00 s), converts each leg's
PSSTATE checkpoint to watch format (state_000/001/002.bin), runs frozen `analyse.py` and
renders 6-panel 2D XY/XZ oil-distribution slices, and writes `result.json` with SHA-256
manifests of raw outputs in `/work/particlesimulation-data/validation/runs/M1-036/stage1_op03/`.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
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
DEFAULT_RAW_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-036/stage1_op03")
BUILD_CASE = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
ANALYSE_PY = REPO_ROOT / "validation/runs/M1-036/analyse.py"
BINARY = REPO_ROOT / "target/release/particlesimulation"

LEG_TIMES_S = (0.20, 0.50, 1.00)

CASES: list[dict[str, Any]] = [
    {"name": "op03_2mm", "dp_mm": 2.0, "no_wall_suction": False, "baseline": True},
    {"name": "op03_15mm", "dp_mm": 1.5, "no_wall_suction": False, "baseline": True},
    {"name": "op03_1mm", "dp_mm": 1.0, "no_wall_suction": False, "baseline": True},
    {"name": "op03_15mm_no_suction", "dp_mm": 1.5, "no_wall_suction": True, "baseline": False},
    {"name": "op03_1mm_no_suction", "dp_mm": 1.0, "no_wall_suction": True, "baseline": False},
]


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


def build_case_json(case_spec: dict[str, Any], cases_dir: pathlib.Path) -> pathlib.Path:
    cases_dir.mkdir(parents=True, exist_ok=True)
    out_path = cases_dir / f"{case_spec['name']}.json"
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
    judges_mod: Any,
) -> dict[str, Any]:
    name = case_spec["name"]
    cases_dir = raw_dir / "cases"
    run_dir = raw_dir / name
    run_dir.mkdir(parents=True, exist_ok=True)
    case_json = build_case_json(case_spec, cases_dir)

    gpu_before = query_nvidia_smi()
    leg_records: list[dict[str, Any]] = []
    prev_state: pathlib.Path | None = None
    leg_specs = [
        ("leg1", LEG_TIMES_S[0], "state_000.bin"),
        ("leg2", LEG_TIMES_S[1], "state_001.bin"),
        ("record", LEG_TIMES_S[2], "state_002.bin"),
    ]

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
            "1.0",
            "--out",
            str(out_json),
        ]
        if prev_state is not None:
            cmd.extend(["--resume", str(prev_state)])

        print(f"[{name}] running {stem} (end_time={end_t:.2f} s) ...", flush=True)
        t0 = time.monotonic()
        proc = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
        wall_s = time.monotonic() - t0
        if proc.returncode != 0:
            gpu_after = query_nvidia_smi()
            return {
                "name": name,
                "dp_mm": case_spec["dp_mm"],
                "no_wall_suction": case_spec["no_wall_suction"],
                "baseline": case_spec["baseline"],
                "status": "failed",
                "failed_leg": stem,
                "returncode": proc.returncode,
                "wall_s": wall_s,
                "stdout_tail": proc.stdout[-2000:],
                "stderr_tail": proc.stderr[-2000:],
                "gpu_before": gpu_before,
                "gpu_after": gpu_after,
            }

        saved_state = find_latest_state(run_dir, stem)
        watch_path = run_dir / watch_name
        judges_mod.write_watch_state(saved_state, watch_path)
        prev_state = saved_state

        rec_data = json.loads(out_json.read_text(encoding="utf-8"))
        perf = (rec_data.get("scene") or {}).get("performance") or {}
        leg_records.append(
            {
                "leg": stem,
                "end_time_s": end_t,
                "wall_s": round(wall_s, 3),
                "record_elapsed_s": perf.get("elapsed_s"),
                "peak_vram_mib": perf.get("peak_device_memory_mib"),
                "saved_state": saved_state.name,
                "watch_state": watch_name,
            }
        )
        print(
            f"[{name}] {stem} done in {wall_s:.2f}s "
            f"(record elapsed_s={perf.get('elapsed_s')}, peak_vram_mib={perf.get('peak_device_memory_mib')})",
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

    # Copy compact 6-panel PNG into tracked stage1_op03 directory
    tracked_png = HERE / f"{name}_slices.png"
    shutil.copy2(slices_raw_png, tracked_png)

    # Raw output SHA-256 manifest (record.json + state_000/001/002.bin)
    raw_manifest: dict[str, dict[str, Any]] = {}
    for fname in ("record.json", "state_000.bin", "state_001.bin", "state_002.bin"):
        fpath = run_dir / fname
        raw_manifest[fname] = {
            "raw_path": f"/work/particlesimulation-data/validation/runs/M1-036/stage1_op03/{name}/{fname}",
            "bytes": fpath.stat().st_size,
            "sha256": sha256_file(fpath),
        }

    return {
        "name": name,
        "dp_mm": case_spec["dp_mm"],
        "no_wall_suction": case_spec["no_wall_suction"],
        "baseline": case_spec["baseline"],
        "status": "completed",
        "legs": leg_records,
        "gpu_before": gpu_before,
        "gpu_after": gpu_after,
        "analysis": analysis,
        "slices_png": f"validation/runs/M1-036/stage1_op03/{tracked_png.name}",
        "slices_png_bytes": tracked_png.stat().st_size,
        "raw_manifest": raw_manifest,
    }


def compute_suction_delta(base: dict[str, Any], nosuc: dict[str, Any]) -> dict[str, Any] | None:
    if base.get("status") != "completed" or nosuc.get("status") != "completed":
        return None
    bp = base["analysis"]["power_w"]
    np_ = nosuc["analysis"]["power_w"]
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
        "authorship": "LLM-built (R26/A117), not expert-reviewed",
        "assignment": "R26/A117",
        "item": "M1-036-stage1-op03",
        "code_revision": git_head_sha(),
        "profile": "cuda-floor-030",
        "operating_point": "OP-03",
        "t_sim_s": 1.0,
        "ramp_s": 0.05,
        "steady_window_s": [0.40, 1.00],
        "slice_times_s": list(LEG_TIMES_S),
        "raw_output_root": "/work/particlesimulation-data/validation/runs/M1-036/stage1_op03",
        "gpu_session_start": gpu_start,
        "gpu_session_end": gpu_end,
        "stage1_verdict": stage1_verdict,
        "gates_stage2b_1mm_churning": baseline_healthy,
        "stopped_reason": stopped_reason,
        "runs": runs,
        "no_wall_suction_deltas": deltas,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Execute M1-036 Stage 1 OP-03 runs on RTX A2000.")
    p.add_argument("--raw-dir", type=pathlib.Path, default=DEFAULT_RAW_DIR)
    p.add_argument("--device", type=int, default=0)
    p.add_argument("--cases", nargs="*", default=None, help="Subset of case names to run")
    p.add_argument("--continue-on-shakedown-fail", action="store_true")
    args = p.parse_args()

    if not BINARY.exists():
        raise FileNotFoundError(f"Release binary not found at {BINARY}; build it first on CPU.")

    sys.path.insert(0, str(REPO_ROOT / "validation/metrics/small_set"))
    import judges  # type: ignore

    selected = CASES
    if args.cases:
        want = set(args.cases)
        selected = [c for c in CASES if c["name"] in want]
        if not selected:
            raise ValueError(f"No matching cases in {args.cases}")

    result_path = HERE / "result.json"
    runs: dict[str, dict[str, Any]] = {}
    if result_path.exists():
        try:
            prev = json.loads(result_path.read_text(encoding="utf-8"))
            if isinstance(prev.get("runs"), dict):
                runs.update(prev["runs"])
        except Exception:
            pass

    gpu_start = query_nvidia_smi()
    stopped_reason: str | None = None

    for case_spec in selected:
        name = case_spec["name"]
        res = run_one_case(case_spec, raw_dir=args.raw_dir, device=args.device, judges_mod=judges)
        runs[name] = res

        # Persist incremental result.json after every case
        summary = build_summary_result(runs, gpu_start=gpu_start, gpu_end=query_nvidia_smi())
        result_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        if res["status"] != "completed":
            stopped_reason = f"{name} failed on {res.get('failed_leg')} (rc={res.get('returncode')})"
            print(f"ERROR: {stopped_reason}", file=sys.stderr, flush=True)
            if name == "op03_1mm":
                print("Stopping before op03_1mm_no_suction due to op03_1mm failure.", flush=True)
                break
            if name == "op03_2mm":
                print("Stopping after op03_2mm shakedown failure.", flush=True)
                break
        else:
            hp = res["analysis"]["health"]["health_pass"]
            pt = res["analysis"]["power_w"]["total"]
            ghs = res["analysis"]["performance"]["gpu_h_per_s"]
            print(
                f"[{name}] health_pass={hp}, P_total={pt:.3f} W, gpu_h_per_s={ghs:.5f}",
                flush=True,
            )
            if name == "op03_2mm" and not hp and not args.continue_on_shakedown_fail:
                stopped_reason = "op03_2mm shakedown failed health gate"
                print(f"Stopping after shakedown health failure: {res['analysis']['health']['checks']}", flush=True)
                break

    gpu_end = query_nvidia_smi()
    final_summary = build_summary_result(
        runs, gpu_start=gpu_start, gpu_end=gpu_end, stopped_reason=stopped_reason
    )
    result_path.write_text(json.dumps(final_summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Stage 1 verdict: {final_summary['stage1_verdict']}", flush=True)


if __name__ == "__main__":
    main()
