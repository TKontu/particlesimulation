#!/usr/bin/env python3
"""Run M1-036 Stage 1 v3 OP-03 oil-distribution matrix (`2.0 / 1.5 / 1.0 mm` + `1.5 mm no_suction`) on RTX A2000.

LLM-built (R26/A123), not expert-reviewed.
Executes each OP-03 case (`T_sim = 1.0 s`, `ramp_s = 0.05 s`, `--profile cuda-floor-030 --pinch-relief --c0-mult 2.5`)
in 3 bit-exact resumable legs (`0.20, 0.50, 1.00 s`, Liu et al. 2018 Fig. 4 times), converts each leg's PSSTATE
checkpoint to watch format (`state_001.bin`, `state_002.bin`, `state_003.bin`) via
`validation/metrics/small_set/judges.py::write_watch_state`, runs frozen `validation/runs/M1-036/analyse.py --op OP-03
--render-slices --slice-times 0.20 0.50 1.00`, copies valid 6-panel slice PNGs into
`validation/runs/M1-036/stage1_op03_v3/`, and writes per-case and combined results with verified SHA-256 manifests of
all raw files under `/work/particlesimulation-data/validation/runs/M1-036/stage1_op03_v3/`.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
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
DEFAULT_RAW_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-036/stage1_op03_v3")
BUILD_CASE = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
ANALYSE_PY = REPO_ROOT / "validation/runs/M1-036/analyse.py"
JUDGES_PY = REPO_ROOT / "validation/metrics/small_set/judges.py"
BINARY = REPO_ROOT / "target/release/particlesimulation"

CASES: dict[str, dict[str, Any]] = {
    "op03_2mm": {
        "op": "OP-03",
        "dp_mm": 2.0,
        "end_time_s": 1.0,
        "c0_mult": 2.5,
        "no_wall_suction": False,
        "legs": (0.20, 0.50, 1.00),
        "save_every": 0.10,
        "copy_slices_as": "op03_2mm_slices.png",
    },
    "op03_15mm": {
        "op": "OP-03",
        "dp_mm": 1.5,
        "end_time_s": 1.0,
        "c0_mult": 2.5,
        "no_wall_suction": False,
        "legs": (0.20, 0.50, 1.00),
        "save_every": 0.10,
        "copy_slices_as": "op03_15mm_slices.png",
    },
    "op03_15mm_no_suction": {
        "op": "OP-03",
        "dp_mm": 1.5,
        "end_time_s": 1.0,
        "c0_mult": 2.5,
        "no_wall_suction": True,
        "legs": (0.20, 0.50, 1.00),
        "save_every": 0.10,
        "copy_slices_as": "op03_15mm_no_suction_slices.png",
    },
    "op03_1mm": {
        "op": "OP-03",
        "dp_mm": 1.0,
        "end_time_s": 1.0,
        "c0_mult": 2.5,
        "no_wall_suction": False,
        "legs": (0.20, 0.50, 1.00),
        "save_every": 0.10,
        "copy_slices_as": "op03_1mm_slices.png",
    },
}


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_judges() -> Any:
    spec = importlib.util.spec_from_file_location("small_set_judges", JUDGES_PY)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["small_set_judges"] = mod
    spec.loader.exec_module(mod)
    return mod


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
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()


def find_latest_state(run_dir: pathlib.Path, stem: str) -> pathlib.Path | None:
    pattern = re.compile(rf"^{re.escape(stem)}\.state_(\d+)\.bin$")
    matches: list[tuple[int, pathlib.Path]] = []
    for p in run_dir.iterdir():
        m = pattern.match(p.name)
        if m:
            matches.append((int(m.group(1)), p))
    if not matches:
        return None
    matches.sort(key=lambda item: item[0])
    return matches[-1][1]


def run_one_case(
    name: str,
    spec: dict[str, Any],
    *,
    raw_dir: pathlib.Path,
    device: int,
    judges_mod: Any,
) -> dict[str, Any]:
    cases_dir = raw_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    run_dir = raw_dir / name
    run_dir.mkdir(parents=True, exist_ok=True)

    case_json = cases_dir / f"{name}.json"
    build_cmd = [
        sys.executable,
        "-I",
        str(BUILD_CASE),
        "--op",
        spec["op"],
        "--dp-mm",
        f"{spec['dp_mm']}",
        "--end-time-s",
        f"{spec['end_time_s']}",
        "--ramp-s",
        "0.05",
        "--profile",
        "cuda-floor-030",
        "--c0-mult",
        f"{spec['c0_mult']:g}",
        "--pinch-relief",
        "--out",
        str(case_json),
    ]
    if spec.get("no_wall_suction"):
        build_cmd.append("--no-wall-suction")
    subprocess.run(build_cmd, check=True, cwd=REPO_ROOT)

    case_data = json.loads(case_json.read_text(encoding="utf-8"))
    c0_m_s = float(case_data["scene"]["sound_speed_m_s"])
    omega1 = abs(float(case_data["scene"]["bodies"][0]["omega_rad_s"]))
    ra1 = 0.5 * float(case_data["scene"]["bodies"][0]["shape"]["involute_gear"]["tip_diameter_m"])
    v_tip1 = omega1 * ra1

    gpu_before = query_nvidia_smi()
    leg_specs = [
        ("leg1", spec["legs"][0], "state_001.bin"),
        ("leg2", spec["legs"][1], "state_002.bin"),
        ("record", spec["legs"][2], "state_003.bin"),
    ]
    prev_state: pathlib.Path | None = None
    leg_logs: list[dict[str, Any]] = []
    total_wall_s = 0.0
    peak_speed_m_s = 0.0
    peak_vram_mib = 0.0
    aborted_error: str | None = None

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
            f"{spec['save_every']:g}",
            "--out",
            str(out_json),
        ]
        if prev_state is not None:
            cmd.extend(["--resume", str(prev_state), "--allow-other-revision"])

        t0 = time.monotonic()
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO_ROOT)
        wall_s = time.monotonic() - t0
        total_wall_s += wall_s

        if proc.returncode != 0:
            aborted_error = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
            diag_state = find_latest_state(run_dir, stem)
            diag_watch: str | None = None
            if diag_state is not None:
                watch_path = run_dir / watch_name
                judges_mod.write_watch_state(diag_state, watch_path)
                diag_watch = watch_name
            leg_logs.append(
                {
                    "stem": stem,
                    "end_t": end_t,
                    "wall_s": round(wall_s, 3),
                    "returncode": proc.returncode,
                    "error": aborted_error,
                    "state_file": diag_state.name if diag_state else None,
                    "watch_file": diag_watch,
                }
            )
            print(f"[{name}/{stem}] FAILED rc={proc.returncode}: {aborted_error}", flush=True)
            break

        rec = json.loads(out_json.read_text(encoding="utf-8"))["scene"]
        max_u = float(rec.get("max_speed_m_s", 0.0))
        vram = float(rec.get("performance", {}).get("peak_device_memory_mib", 0.0))
        peak_speed_m_s = max(peak_speed_m_s, max_u)
        peak_vram_mib = max(peak_vram_mib, vram)
        state_path = find_latest_state(run_dir, stem)
        if state_path is None:
            raise FileNotFoundError(f"No saved state matching {stem}.state_*.bin in {run_dir}")
        watch_path = run_dir / watch_name
        judges_mod.write_watch_state(state_path, watch_path)
        prev_state = state_path
        leg_logs.append(
            {
                "stem": stem,
                "end_t": end_t,
                "wall_s": round(wall_s, 3),
                "returncode": 0,
                "steps_done": rec.get("steps"),
                "max_speed_m_s": max_u,
                "peak_vram_mib": vram,
                "state_file": state_path.name,
                "watch_file": watch_name,
            }
        )
        print(
            f"[{name}/{stem}] t={end_t:.2f}s wall={wall_s:.1f}s "
            f"max_u={max_u:.2f} m/s ({max_u/v_tip1:.2f}x v_tip1, Ma={max_u/c0_m_s:.4f}) vram={vram:.0f} MiB",
            flush=True,
        )

    gpu_after = query_nvidia_smi()
    analysis: dict[str, Any] | None = None
    slices_raw = run_dir / "slices.png"
    slices_repo: str | None = None
    if aborted_error is None:
        analysis_json = run_dir / "analysis.json"
        subprocess.run(
            [
                sys.executable,
                str(ANALYSE_PY),
                "--run-dir",
                str(run_dir),
                "--op",
                spec["op"],
                "--out-json",
                str(analysis_json),
                "--render-slices",
                str(slices_raw),
                "--slice-times",
                f"{spec['legs'][0]:.2f}",
                f"{spec['legs'][1]:.2f}",
                f"{spec['legs'][2]:.2f}",
            ],
            check=True,
            cwd=REPO_ROOT,
        )
        analysis = json.loads(analysis_json.read_text(encoding="utf-8"))
        if spec.get("copy_slices_as") and slices_raw.is_file():
            dst = HERE / spec["copy_slices_as"]
            shutil.copy2(slices_raw, dst)
            slices_repo = str(dst.relative_to(REPO_ROOT))

    case_summary = {
        "name": name,
        "op": spec["op"],
        "dp_mm": spec["dp_mm"],
        "end_time_s": spec["end_time_s"],
        "c0_mult": spec["c0_mult"],
        "no_wall_suction": bool(spec.get("no_wall_suction", False)),
        "c0_m_s": c0_m_s,
        "v_tip1_m_s": round(v_tip1, 6),
        "aborted": aborted_error is not None,
        "aborted_error": aborted_error,
        "total_wall_s": round(total_wall_s, 3),
        "gpu_h_per_sim_s": round((total_wall_s / 3600.0) / spec["end_time_s"], 6) if aborted_error is None else None,
        "peak_speed_m_s": round(peak_speed_m_s, 6),
        "peak_speed_over_v_tip1": round(peak_speed_m_s / v_tip1, 6),
        "peak_mach": round(peak_speed_m_s / c0_m_s, 6),
        "peak_vram_mib": round(peak_vram_mib, 3),
        "gpu_before": gpu_before,
        "gpu_after": gpu_after,
        "legs": leg_logs,
        "analysis": analysis,
        "slices_repo": slices_repo,
    }
    (run_dir / "case_summary.json").write_text(json.dumps(case_summary, indent=2) + "\n", encoding="utf-8")
    return case_summary


def build_raw_manifest(raw_dir: pathlib.Path) -> list[dict[str, Any]]:
    manifest: list[dict[str, Any]] = []
    if not raw_dir.is_dir():
        return manifest
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(raw_dir))
        manifest.append({"rel_path": rel, "bytes": p.stat().st_size, "sha256": sha256_file(p)})
    return manifest


def compute_stage1_verdict(combined_cases: dict[str, Any]) -> str:
    required = ("op03_2mm", "op03_15mm", "op03_15mm_no_suction")
    for name in required:
        c = combined_cases.get(name)
        if not c or c.get("aborted") or not (c.get("analysis") or {}).get("health", {}).get("health_pass"):
            return "STAGE1_FAIL"
    c1 = combined_cases.get("op03_1mm")
    if not c1:
        return "STAGE1_INCOMPLETE"
    if c1.get("aborted") or not (c1.get("analysis") or {}).get("health", {}).get("health_pass"):
        return "STAGE1_FAIL"
    return "STAGE1_PASS"


def main() -> None:
    p = argparse.ArgumentParser(description="Run M1-036 Stage 1 v3 OP-03 matrix on RTX A2000.")
    p.add_argument("--cases", nargs="+", choices=list(CASES.keys()), default=list(CASES.keys()))
    p.add_argument("--raw-dir", type=pathlib.Path, default=DEFAULT_RAW_DIR)
    p.add_argument("--device", type=int, default=0)
    p.add_argument("--summarize-only", action="store_true")
    args = p.parse_args()

    judges_mod = load_judges()
    if not args.summarize_only:
        for name in args.cases:
            run_one_case(name, CASES[name], raw_dir=args.raw_dir, device=args.device, judges_mod=judges_mod)

    combined_cases: dict[str, Any] = {}
    for name in CASES:
        p_sum = args.raw_dir / name / "case_summary.json"
        if p_sum.is_file():
            combined_cases[name] = json.loads(p_sum.read_text(encoding="utf-8"))

    out = {
        "authorship": "LLM-built (R26/A123), not expert-reviewed",
        "item": "M1-036",
        "stage": "stage1_op03_v3",
        "git_head": git_head_sha(),
        "raw_dir": str(args.raw_dir),
        "verdict": compute_stage1_verdict(combined_cases),
        "cases": combined_cases,
        "raw_manifest": build_raw_manifest(args.raw_dir),
    }
    (HERE / "result.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {HERE / 'result.json'} "
        f"(verdict={out['verdict']}, {len(combined_cases)} cases, {len(out['raw_manifest'])} raw files)"
    )


if __name__ == "__main__":
    main()
