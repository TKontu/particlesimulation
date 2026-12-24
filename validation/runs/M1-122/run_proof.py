#!/usr/bin/env python3
"""Run M1-122 live FZG C-PT proof (`--profile cuda-floor-030 --pinch-relief --c0-mult 2.5`) on RTX A2000.

LLM-built (R26/A126), not expert-reviewed.
Executes each case in 3 bit-exact resumable legs, converts each leg's PSSTATE checkpoint to
watch format (state_000/001/002.bin) via validation/metrics/small_set/judges.py::write_watch_state,
runs frozen validation/runs/M1-036/analyse.py --render-slices, copies valid 6-panel slice PNGs into
validation/runs/M1-122/, and writes per-case and combined results with verified SHA-256 manifests of
all raw files under /work/particlesimulation-data/validation/runs/M1-122/.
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
REPO_ROOT = HERE.parents[2]
DEFAULT_RAW_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-122")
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
        "legs": (0.20, 0.50, 1.00),
        "save_every": 0.10,
        "copy_slices_as": "op03_2mm_slices.png",
    },
    "op10_2mm": {
        "op": "OP-10",
        "dp_mm": 2.0,
        "end_time_s": 0.5,
        "c0_mult": 2.5,
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": "op10_2mm_slices.png",
    },
    "op11_2mm": {
        "op": "OP-11",
        "dp_mm": 2.0,
        "end_time_s": 0.5,
        "c0_mult": 2.5,
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": "op11_2mm_slices.png",
    },
    "op11_2mm_c0_30": {
        "op": "OP-11",
        "dp_mm": 2.0,
        "end_time_s": 0.5,
        "c0_mult": 3.0,
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": None,
    },
    "op11_15mm": {
        "op": "OP-11",
        "dp_mm": 1.5,
        "end_time_s": 0.5,
        "c0_mult": 2.5,
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": "op11_15mm_slices.png",
    },
}

DEFAULT_2MM_CASES = ["op03_2mm", "op10_2mm", "op11_2mm", "op11_2mm_c0_30"]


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


def extract_guard_breakdown(record_json_path: pathlib.Path, case_data: dict[str, Any]) -> dict[str, Any] | None:
    if not record_json_path.is_file():
        return None
    rec = json.loads(record_json_path.read_text(encoding="utf-8")).get("scene", {})
    guard = rec.get("wall_map_guard")
    if not guard:
        return None
    totals = guard.get("totals", [])
    bodies = case_data.get("scene", {}).get("bodies", [])
    end_t = float(case_data["scene"]["wcsph"]["end_time_s"])
    per_group: list[dict[str, Any]] = []
    for idx, g in enumerate(totals):
        label = "housing" if idx == 0 else (bodies[idx - 1]["label"] if idx - 1 < len(bodies) else f"group_{idx}")
        jx, jy = float(g["impulse_n_s"][0]), float(g["impulse_n_s"][1])
        mz0 = float(g["moment_origin_nm_s"][2])
        if idx == 0 or idx - 1 >= len(bodies):
            lz_centre = mz0
            t_guard_nm = None
            p_guard_w = None
        else:
            b = bodies[idx - 1]
            shape = b["shape"]["involute_gear"]
            cx, cy = float(shape["centre_m"][0]), float(shape["centre_m"][1])
            omega = float(b["omega_rad_s"])
            lz_centre = mz0 - (cx * jy - cy * jx)
            t_guard_nm = lz_centre / end_t if end_t > 0.0 else 0.0
            p_guard_w = -t_guard_nm * omega
        per_group.append(
            {
                "group": idx,
                "label": label,
                "uses": int(g["uses"]),
                "energy_j": round(float(g["energy_j"]), 6),
                "moved_m": round(float(g["moved_m"]), 6),
                "mean_way_um": round(1e6 * float(g["moved_m"]) / max(int(g["uses"]), 1), 3),
                "lz_centre_nm_s": round(lz_centre, 6),
                "t_guard_mean_nm": round(t_guard_nm, 6) if t_guard_nm is not None else None,
                "p_guard_mean_w": round(p_guard_w, 4) if p_guard_w is not None else None,
            }
        )
    return {
        "uses": int(guard.get("uses", 0)),
        "uses_per_step": round(float(guard.get("uses_per_step", 0.0)), 4),
        "liquid_particles_ever_put_back": int(guard.get("liquid_particles_ever_put_back", 0)),
        "most_uses_of_one_particle": int(guard.get("most_uses_of_one_particle") or 0),
        "per_group": per_group,
    }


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
    subprocess.run(
        [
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
        ],
        check=True,
        cwd=REPO_ROOT,
    )
    case_data = json.loads(case_json.read_text(encoding="utf-8"))
    c0_m_s = float(case_data["scene"]["sound_speed_m_s"])
    omega1 = abs(float(case_data["scene"]["bodies"][0]["omega_rad_s"]))
    ra1 = 0.5 * float(case_data["scene"]["bodies"][0]["shape"]["involute_gear"]["tip_diameter_m"])
    v_tip1 = omega1 * ra1

    gpu_before = query_nvidia_smi()
    leg_specs = [
        ("leg1", spec["legs"][0], "state_000.bin"),
        ("leg2", spec["legs"][1], "state_001.bin"),
        ("record", spec["legs"][2], "state_002.bin"),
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
            aborted_error = (proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}")
            leg_logs.append({"stem": stem, "end_t": end_t, "wall_s": round(wall_s, 3), "returncode": proc.returncode, "error": aborted_error})
            print(f"[{name}/{stem}] FAILED rc={proc.returncode}: {aborted_error}", flush=True)
            break

        rec = json.loads(out_json.read_text(encoding="utf-8"))["scene"]
        max_u = float(rec.get("max_speed_m_s", 0.0))
        vram = float(rec.get("performance", {}).get("peak_device_memory_mib", 0.0))
        peak_speed_m_s = max(peak_speed_m_s, max_u)
        peak_vram_mib = max(peak_vram_mib, vram)
        state_path = find_latest_state(run_dir, stem)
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
            f"[{name}/{stem}] t={end_t:.2f}s wall={wall_s:.1f}s max_u={max_u:.2f} m/s ({max_u/v_tip1:.2f}x v_tip1, Ma={max_u/c0_m_s:.4f}) vram={vram:.0f} MiB",
            flush=True,
        )

    gpu_after = query_nvidia_smi()
    analysis: dict[str, Any] | None = None
    guard_breakdown: dict[str, Any] | None = None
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
            ],
            check=True,
            cwd=REPO_ROOT,
        )
        analysis = json.loads(analysis_json.read_text(encoding="utf-8"))
        guard_breakdown = extract_guard_breakdown(run_dir / "record.json", case_data)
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
        "guard_breakdown": guard_breakdown,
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


def main() -> None:
    p = argparse.ArgumentParser(description="Run M1-122 live FZG C-PT proof on RTX A2000.")
    p.add_argument("--cases", nargs="+", choices=list(CASES.keys()), default=DEFAULT_2MM_CASES)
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
        "authorship": "LLM-built (R26/A126), not expert-reviewed",
        "item": "M1-122",
        "git_head": git_head_sha(),
        "raw_dir": str(args.raw_dir),
        "cases": combined_cases,
        "raw_manifest": build_raw_manifest(args.raw_dir),
    }
    (HERE / "result.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {HERE / 'result.json'} ({len(combined_cases)} cases, {len(out['raw_manifest'])} raw files)")


if __name__ == "__main__":
    main()
