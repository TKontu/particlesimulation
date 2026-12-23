#!/usr/bin/env python3
"""Run M1-036 Stage 2a v3 (1.5 mm churning shakedown, guard-impulse resolution check & sensitivities).

LLM-built (R26/A124), not expert-reviewed.
Executes each 1.5 mm case (`--profile cuda-floor-030 --pinch-relief --c0-mult 2.5`) in 3 resumable
legs (t = 0.10, 0.30, 0.50 s; --save-every 0.05) on RTX A2000, converts checkpoints to watch format
(state_000/001/002.bin) via validation/metrics/small_set/judges.py::write_watch_state, runs frozen
validation/runs/M1-036/analyse.py --render-slices, computes per-body wall_map_guard & f_1 forensics,
copies valid 6-panel slice PNGs into validation/runs/M1-036/stage2a_churning_v3/, and writes
result.json with a verified SHA-256 manifest of all raw files under
/work/particlesimulation-data/validation/runs/M1-036/stage2a_churning_v3/.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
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
DEFAULT_RAW_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-036/stage2a_churning_v3")
BUILD_CASE = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
ANALYSE_PY = REPO_ROOT / "validation/runs/M1-036/analyse.py"
JUDGES_PY = REPO_ROOT / "validation/metrics/small_set/judges.py"
M1_121_RESULT = REPO_ROOT / "validation/runs/M1-121/result.json"
BINARY = REPO_ROOT / "target/release/particlesimulation"

WHEEL_TIP_RADIUS_M = 0.1184 / 2.0

CASES: dict[str, dict[str, Any]] = {
    "op11_15mm": {
        "op": "OP-11",
        "dp_mm": 1.5,
        "end_time_s": 0.5,
        "ramp_s": 0.05,
        "c0_mult": 2.5,
        "extra_build_args": [],
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": "op11_15mm_slices.png",
    },
    "op10_15mm": {
        "op": "OP-10",
        "dp_mm": 1.5,
        "end_time_s": 0.5,
        "ramp_s": 0.05,
        "c0_mult": 2.5,
        "extra_build_args": [],
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": "op10_15mm_slices.png",
    },
    "op11_15mm_no_suction": {
        "op": "OP-11",
        "dp_mm": 1.5,
        "end_time_s": 0.5,
        "ramp_s": 0.05,
        "c0_mult": 2.5,
        "extra_build_args": ["--no-wall-suction"],
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": "op11_15mm_no_suction_slices.png",
    },
    "op11_15mm_monaghan_central": {
        "op": "OP-11",
        "dp_mm": 1.5,
        "end_time_s": 0.5,
        "ramp_s": 0.05,
        "c0_mult": 2.5,
        "extra_build_args": ["--monaghan-central"],
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": "op11_15mm_monaghan_central_slices.png",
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


def extract_guard_forensics(record_path: pathlib.Path, analysis: dict[str, Any] | None) -> dict[str, Any] | None:
    """Compute per-body wall_map_guard forensics and f_1 SPH-vs-guard decomposition from record.json."""
    if not record_path.is_file():
        return None
    data = json.loads(record_path.read_text(encoding="utf-8"))
    scene = data.get("scene") or {}
    case = data.get("case") or {}
    if "scene" in case and isinstance(case["scene"], dict):
        case = case["scene"]
    guard = scene.get("wall_map_guard")
    if not isinstance(guard, dict):
        return None

    end_time_s = float(scene.get("end_time_s") or 0.0)
    n_fluid = int((scene.get("initial_state") or {}).get("fluid_particles") or 0)
    bodies = {str(b["label"]): b for b in (case.get("bodies") or [])}
    wall_groups = [str(g) for g in (guard.get("wall_groups") or [])]
    totals = guard.get("totals") or []

    per_body: dict[str, Any] = {}
    sum_j_mag = 0.0
    sum_abs_l_axis = 0.0

    for lbl, tot in zip(wall_groups, totals):
        j_vec = [float(x) for x in tot.get("impulse_n_s", [0.0, 0.0, 0.0])]
        m0_vec = [float(x) for x in tot.get("moment_origin_nm_s", [0.0, 0.0, 0.0])]
        j_mag = math.sqrt(sum(x * x for x in j_vec))
        sum_j_mag += j_mag
        entry: dict[str, Any] = {
            "uses": int(tot.get("uses", 0)),
            "impulse_n_s": j_vec,
            "impulse_mag_n_s": round(j_mag, 8),
            "moment_origin_nm_s": m0_vec,
            "energy_j": float(tot.get("energy_j", 0.0)),
            "moved_m": float(tot.get("moved_m", 0.0)),
            "conservative_upper_bound_nm_s": round(j_mag * WHEEL_TIP_RADIUS_M, 8),
        }
        if lbl in bodies:
            ig = (bodies[lbl].get("shape") or {}).get("involute_gear") or {}
            c = [float(x) for x in ig.get("centre_m", [0.0, 0.0, 0.0])]
            omega = float(bodies[lbl].get("omega_rad_s", 0.0))
            # M_center = M_origin - c x J; gear axis is +z
            l_axis_z = m0_vec[2] - (c[0] * j_vec[1] - c[1] * j_vec[0])
            sum_abs_l_axis += abs(l_axis_z)
            t_guard_mean = (l_axis_z / end_time_s) if end_time_s > 0.0 else 0.0
            p_guard_signed = t_guard_mean * omega
            entry.update(
                {
                    "centre_m": c,
                    "omega_rad_s": omega,
                    "torque_about_axis_impulse_nm_s": round(l_axis_z, 8),
                    "guard_mean_torque_nm": round(t_guard_mean, 8),
                    "guard_signed_power_w": round(p_guard_signed, 6),
                    "guard_abs_power_w": round(abs(p_guard_signed), 6),
                }
            )
        per_body[lbl] = entry

    ever_put_back = int(guard.get("liquid_particles_ever_put_back", 0))
    most_uses = int(guard.get("most_uses_of_one_particle", 0))

    f1_decomp: dict[str, Any] | None = None
    torque_impulse_ref = None
    actual_axis_ratio = None
    conservative_ratio = None
    if analysis is not None:
        t1 = (analysis.get("torque_nm") or {}).get("pinion", {}).get("mean")
        t2 = (analysis.get("torque_nm") or {}).get("wheel", {}).get("mean")
        w1 = (analysis.get("omega_rad_s") or {}).get("pinion")
        w2 = (analysis.get("omega_rad_s") or {}).get("wheel")
        if t1 is not None and t2 is not None and w1 is not None and w2 is not None and end_time_s > 0.0:
            torque_impulse_ref = (abs(t1) + abs(t2)) * end_time_s
            if torque_impulse_ref > 0.0:
                conservative_ratio = (sum_j_mag * WHEEL_TIP_RADIUS_M) / torque_impulse_ref
                actual_axis_ratio = sum_abs_l_axis / torque_impulse_ref
            # body_loads includes guard loads; decompose mean torque into guard (0..T_sim mean) + SPH residual
            t1_guard = per_body.get("pinion", {}).get("guard_mean_torque_nm", 0.0)
            t2_guard = per_body.get("wheel", {}).get("guard_mean_torque_nm", 0.0)
            t1_sph_est = t1 - t1_guard
            t2_sph_est = t2 - t2_guard
            p1_tot = abs(t1 * w1)
            p2_tot = abs(t2 * w2)
            p1_sph = abs(t1_sph_est * w1)
            p2_sph = abs(t2_sph_est * w2)
            p_tot = p1_tot + p2_tot
            p_sph = p1_sph + p2_sph
            f1_decomp = {
                "note": "wall_map_guard totals span [0, T_sim] while steady body_loads span [0.20, 0.50] s; SPH residual = steady total minus full-run mean guard torque.",
                "t1_total_steady_nm": round(t1, 6),
                "t1_guard_full_mean_nm": round(t1_guard, 6),
                "t1_sph_est_nm": round(t1_sph_est, 6),
                "t2_total_steady_nm": round(t2, 6),
                "t2_guard_full_mean_nm": round(t2_guard, 6),
                "t2_sph_est_nm": round(t2_sph_est, 6),
                "p1_total_w": round(p1_tot, 4),
                "p2_total_w": round(p2_tot, 4),
                "p1_sph_est_w": round(p1_sph, 4),
                "p2_sph_est_w": round(p2_sph, 4),
                "p_total_w": round(p_tot, 4),
                "p_sph_est_w": round(p_sph, 4),
                "f1_total": round(p1_tot / p_tot, 6) if p_tot > 0 else None,
                "f1_sph_est": round(p1_sph / p_sph, 6) if p_sph > 0 else None,
            }

    return {
        "total_uses": int(guard.get("uses", 0)),
        "uses_per_step": float(guard.get("uses_per_step", 0.0)),
        "liquid_particles_ever_put_back": ever_put_back,
        "ever_put_back_share": round(ever_put_back / n_fluid, 6) if n_fluid > 0 else 0.0,
        "most_uses_of_one_particle": most_uses,
        "sum_impulse_mag_n_s": round(sum_j_mag, 8),
        "sum_abs_torque_about_axis_nm_s": round(sum_abs_l_axis, 8),
        "torque_impulse_ref_nm_s": round(torque_impulse_ref, 8) if torque_impulse_ref is not None else None,
        "conservative_upper_bound_ratio": round(conservative_ratio, 6) if conservative_ratio is not None else None,
        "actual_axis_torque_ratio": round(actual_axis_ratio, 6) if actual_axis_ratio is not None else None,
        "per_body": per_body,
        "f1_decomposition": f1_decomp,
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
        f"{spec['ramp_s']}",
        "--profile",
        "cuda-floor-030",
        "--c0-mult",
        f"{spec['c0_mult']:g}",
        "--pinch-relief",
        *spec.get("extra_build_args", []),
        "--out",
        str(case_json),
    ]
    subprocess.run(build_cmd, check=True, cwd=REPO_ROOT)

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
            aborted_error = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
            # Salvage any pre-abort checkpoint for 2D slice diagnostics
            salvaged = find_latest_state(run_dir, stem)
            salvaged_watch = None
            if salvaged is not None:
                watch_path = run_dir / watch_name
                judges_mod.write_watch_state(salvaged, watch_path)
                salvaged_watch = watch_name
            leg_logs.append(
                {
                    "stem": stem,
                    "end_t": end_t,
                    "wall_s": round(wall_s, 3),
                    "returncode": proc.returncode,
                    "error": aborted_error,
                    "salvaged_state": salvaged.name if salvaged else None,
                    "salvaged_watch": salvaged_watch,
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
            f"[{name}/{stem}] t={end_t:.2f}s wall={wall_s:.1f}s max_u={max_u:.2f} m/s "
            f"({max_u/v_tip1:.2f}x v_tip1, Ma={max_u/c0_m_s:.4f}) vram={vram:.0f} MiB",
            flush=True,
        )

    gpu_after = query_nvidia_smi()
    analysis: dict[str, Any] | None = None
    guard_forensics: dict[str, Any] | None = None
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
        guard_forensics = extract_guard_forensics(run_dir / "record.json", analysis)
        if spec.get("copy_slices_as") and slices_raw.is_file():
            dst = HERE / spec["copy_slices_as"]
            shutil.copy2(slices_raw, dst)
            slices_repo = str(dst.relative_to(REPO_ROOT))
    else:
        # Attempt to extract guard forensics from last completed leg if any
        for stem in ("leg2", "leg1"):
            p_rec = run_dir / f"{stem}.json"
            if p_rec.is_file():
                guard_forensics = extract_guard_forensics(p_rec, None)
                break

    case_summary = {
        "name": name,
        "op": spec["op"],
        "dp_mm": spec["dp_mm"],
        "end_time_s": spec["end_time_s"],
        "ramp_s": spec["ramp_s"],
        "c0_mult": spec["c0_mult"],
        "extra_build_args": spec.get("extra_build_args", []),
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
        "guard_forensics": guard_forensics,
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


def load_m1_121_reference() -> dict[str, Any]:
    """Load 2.0 mm M1-121 baseline reference numbers for 2.0 -> 1.5 mm convergence comparison."""
    if not M1_121_RESULT.is_file():
        return {}
    ref = json.loads(M1_121_RESULT.read_text(encoding="utf-8"))
    out: dict[str, Any] = {}
    for key in ("op10_2mm", "op11_2mm"):
        c = (ref.get("cases") or {}).get(key)
        if not c:
            continue
        a = c.get("analysis") or {}
        h = a.get("health") or {}
        g = h.get("guard") or {}
        pw = a.get("power_w") or {}
        f7 = a.get("fig7") or {}
        rec_path = pathlib.Path(ref["raw_dir"]) / key / "record.json"
        forensics = extract_guard_forensics(rec_path, a) if rec_path.is_file() else None
        out[key] = {
            "dp_mm": c.get("dp_mm"),
            "c0_mult": c.get("c0_mult"),
            "p1_w": pw.get("pinion"),
            "p2_w": pw.get("wheel"),
            "p_total_w": pw.get("total"),
            "f1": pw.get("pinion_share"),
            "z_score": f7.get("z_score"),
            "band_status": f7.get("band_status"),
            "ever_put_back": g.get("ever_put_back"),
            "ever_put_back_share": g.get("ever_put_back_share"),
            "guard_impulse_ratio": g.get("impulse_ratio_upper"),
            "health_pass": h.get("health_pass"),
            "gpu_h_per_sim_s": c.get("gpu_h_per_sim_s"),
            "guard_forensics": forensics,
        }
    return out


def compute_verdict(cases: dict[str, Any]) -> dict[str, Any]:
    op11 = cases.get("op11_15mm")
    if not op11:
        return {"branch": "incomplete", "verdict": "incomplete", "reason": "op11_15mm not executed"}
    if op11.get("aborted"):
        return {
            "branch": "C",
            "verdict": "fail_health",
            "reason": f"op11_15mm aborted: {op11.get('aborted_error')}",
        }
    h = (op11.get("analysis") or {}).get("health") or {}
    checks = h.get("checks") or {}
    guard_ratio = (h.get("guard") or {}).get("impulse_ratio_upper")
    other_checks_ok = all(v for k, v in checks.items() if k != "guard_healthy")
    if h.get("health_pass") is True:
        return {
            "branch": "A",
            "verdict": "STAGE2A_PASS_GO_1MM",
            "reason": f"op11_15mm passed all frozen RULES.md health gates (guard_impulse_ratio={guard_ratio:.4%}).",
        }
    if other_checks_ok and guard_ratio is not None and 0.05 < guard_ratio <= 0.10:
        return {
            "branch": "B",
            "verdict": "STAGE2A_GUARD_RESIDUAL",
            "reason": (
                f"op11_15mm passed all non-guard health gates but guard_impulse_ratio={guard_ratio:.4%} "
                "lies in (5%, 10%]; ran op10_15mm for scaling and skipped sensitivities."
            ),
        }
    return {
        "branch": "C",
        "verdict": "fail_health",
        "reason": f"op11_15mm failed health gates (guard_impulse_ratio={guard_ratio}, checks={checks}).",
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Run M1-036 Stage 2a v3 (1.5 mm) on RTX A2000.")
    p.add_argument("--cases", nargs="+", choices=list(CASES.keys()), default=["op11_15mm"])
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

    verdict = compute_verdict(combined_cases)
    ref_2mm = load_m1_121_reference()

    # Sensitivity deltas if Branch A cases ran
    sensitivities: dict[str, Any] = {}
    base = combined_cases.get("op11_15mm")
    if base and not base.get("aborted") and base.get("analysis"):
        bp = base["analysis"]["power_w"]
        bg = base["analysis"]["health"]["guard"]
        for sname in ("op11_15mm_no_suction", "op11_15mm_monaghan_central"):
            sc = combined_cases.get(sname)
            if sc and not sc.get("aborted") and sc.get("analysis"):
                sp = sc["analysis"]["power_w"]
                sg = sc["analysis"]["health"]["guard"]
                sensitivities[sname] = {
                    "delta_p_total_pct": round(100.0 * (sp["total"] - bp["total"]) / bp["total"], 3) if bp["total"] else None,
                    "delta_p1_pct": round(100.0 * (sp["pinion"] - bp["pinion"]) / bp["pinion"], 3) if bp["pinion"] else None,
                    "delta_p2_pct": round(100.0 * (sp["wheel"] - bp["wheel"]) / bp["wheel"], 3) if bp["wheel"] else None,
                    "delta_f1_pp": round(100.0 * (sp["pinion_share"] - bp["pinion_share"]), 3),
                    "guard_uses_ratio": round(sg["total_uses"] / bg["total_uses"], 4) if bg["total_uses"] else None,
                    "gpu_h_per_sim_s_ratio": round(sc["gpu_h_per_sim_s"] / base["gpu_h_per_sim_s"], 4)
                    if (sc.get("gpu_h_per_sim_s") and base.get("gpu_h_per_sim_s"))
                    else None,
                }

    out = {
        "authorship": "LLM-built (R26/A124), not expert-reviewed",
        "item": "M1-036",
        "stage": "stage2a_churning_v3",
        "git_head": git_head_sha(),
        "raw_dir": str(args.raw_dir),
        "c0_mult": 2.5,
        "verdict": verdict,
        "reference_2mm_m1_121": ref_2mm,
        "cases": combined_cases,
        "sensitivities": sensitivities,
        "raw_manifest": build_raw_manifest(args.raw_dir),
    }
    (HERE / "result.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {HERE / 'result.json'} ({len(combined_cases)} cases, "
        f"verdict={verdict['verdict']}, {len(out['raw_manifest'])} raw files)"
    )


if __name__ == "__main__":
    main()
