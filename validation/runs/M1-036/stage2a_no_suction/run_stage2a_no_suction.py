#!/usr/bin/env python3
"""Run M1-036 Stage 2a `--no-wall-suction` ablation & RULES.md §4 sensitivity on OP-10/OP-11.

LLM-built (R26/A125), not expert-reviewed.
Executes `--profile cuda-floor-030 --pinch-relief --c0-mult 2.5 --no-wall-suction` cases in
3 resumable legs (t = 0.10, 0.30, 0.50 s; --save-every 0.05) on RTX A2000, converts checkpoints
to watch format (state_000/001/002.bin) via validation/metrics/small_set/judges.py::write_watch_state,
runs frozen validation/runs/M1-036/analyse.py --render-slices --slice-times 0.10 0.30 0.50,
computes per-body wall_map_guard & Fig. 7 deltas against baseline M1-121 (2.0 mm) and
stage2a_churning_v3 (1.5 mm), copies valid 6-panel slice PNGs into
validation/runs/M1-036/stage2a_no_suction/, and writes result.json with a verified SHA-256
manifest of all raw files under /work/particlesimulation-data/validation/runs/M1-036/stage2a_no_suction/.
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
DEFAULT_RAW_DIR = pathlib.Path(
    "/work/particlesimulation-data/validation/runs/M1-036/stage2a_no_suction"
)
BUILD_CASE = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
ANALYSE_PY = REPO_ROOT / "validation/runs/M1-036/analyse.py"
JUDGES_PY = REPO_ROOT / "validation/metrics/small_set/judges.py"
M1_121_RESULT = REPO_ROOT / "validation/runs/M1-121/result.json"
STAGE2A_V3_RESULT = REPO_ROOT / "validation/runs/M1-036/stage2a_churning_v3/result.json"
BINARY = REPO_ROOT / "target/release/particlesimulation"

WHEEL_TIP_RADIUS_M = 0.1184 / 2.0

CASES: dict[str, dict[str, Any]] = {
    "op11_2mm_no_suction": {
        "op": "OP-11",
        "dp_mm": 2.0,
        "end_time_s": 0.5,
        "ramp_s": 0.05,
        "c0_mult": 2.5,
        "extra_build_args": ["--no-wall-suction"],
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": "op11_2mm_no_suction_slices.png",
        "baseline_source": "m1_121",
        "baseline_key": "op11_2mm",
    },
    "op10_2mm_no_suction": {
        "op": "OP-10",
        "dp_mm": 2.0,
        "end_time_s": 0.5,
        "ramp_s": 0.05,
        "c0_mult": 2.5,
        "extra_build_args": ["--no-wall-suction"],
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": "op10_2mm_no_suction_slices.png",
        "baseline_source": "m1_121",
        "baseline_key": "op10_2mm",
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
        "baseline_source": "stage2a_churning_v3",
        "baseline_key": "op11_15mm",
    },
    "op10_15mm_no_suction": {
        "op": "OP-10",
        "dp_mm": 1.5,
        "end_time_s": 0.5,
        "ramp_s": 0.05,
        "c0_mult": 2.5,
        "extra_build_args": ["--no-wall-suction"],
        "legs": (0.10, 0.30, 0.50),
        "save_every": 0.05,
        "copy_slices_as": "op10_15mm_no_suction_slices.png",
        "baseline_source": None,
        "baseline_key": None,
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


def extract_guard_forensics(
    record_path: pathlib.Path, analysis: dict[str, Any] | None
) -> dict[str, Any] | None:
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
        if (
            t1 is not None
            and t2 is not None
            and w1 is not None
            and w2 is not None
            and end_time_s > 0.0
        ):
            torque_impulse_ref = (abs(t1) + abs(t2)) * end_time_s
            if torque_impulse_ref > 0.0:
                conservative_ratio = (sum_j_mag * WHEEL_TIP_RADIUS_M) / torque_impulse_ref
                actual_axis_ratio = sum_abs_l_axis / torque_impulse_ref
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
        "torque_impulse_ref_nm_s": round(torque_impulse_ref, 8)
        if torque_impulse_ref is not None
        else None,
        "conservative_upper_bound_ratio": round(conservative_ratio, 6)
        if conservative_ratio is not None
        else None,
        "actual_axis_torque_ratio": round(actual_axis_ratio, 6)
        if actual_axis_ratio is not None
        else None,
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
    wall_p_nn = bool((case_data["scene"].get("wcsph") or {}).get("wall_pressure_non_negative", False))
    pinch_relief = bool((case_data["scene"].get("wcsph") or {}).get("wall_map_pinch_relief", False))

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
                "--slice-times",
                f"{spec['legs'][0]:.2f}",
                f"{spec['legs'][1]:.2f}",
                f"{spec['legs'][2]:.2f}",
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
        "wall_pressure_non_negative": wall_p_nn,
        "wall_map_pinch_relief": pinch_relief,
        "extra_build_args": spec.get("extra_build_args", []),
        "c0_m_s": c0_m_s,
        "v_tip1_m_s": round(v_tip1, 6),
        "aborted": aborted_error is not None,
        "aborted_error": aborted_error,
        "total_wall_s": round(total_wall_s, 3),
        "gpu_h_per_sim_s": round((total_wall_s / 3600.0) / spec["end_time_s"], 6)
        if aborted_error is None
        else None,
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
    (run_dir / "case_summary.json").write_text(
        json.dumps(case_summary, indent=2) + "\n", encoding="utf-8"
    )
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


def load_baselines() -> dict[str, Any]:
    """Load baseline reference metrics from M1-121 (2.0 mm) and stage2a_churning_v3 (1.5 mm)."""
    baselines: dict[str, Any] = {}
    if STAGE2A_V3_RESULT.is_file():
        v3 = json.loads(STAGE2A_V3_RESULT.read_text(encoding="utf-8"))
        ref_2mm = v3.get("reference_2mm_m1_121") or {}
        for key in ("op10_2mm", "op11_2mm"):
            if key in ref_2mm:
                baselines[key] = ref_2mm[key]
        op11_15 = (v3.get("cases") or {}).get("op11_15mm")
        if op11_15 and op11_15.get("analysis"):
            a = op11_15["analysis"]
            h = a.get("health") or {}
            g = h.get("guard") or {}
            pw = a.get("power_w") or {}
            f7 = a.get("fig7") or {}
            baselines["op11_15mm"] = {
                "dp_mm": op11_15.get("dp_mm"),
                "c0_mult": op11_15.get("c0_mult"),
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
                "gpu_h_per_sim_s": op11_15.get("gpu_h_per_sim_s"),
                "peak_mach": op11_15.get("peak_mach"),
                "peak_vram_mib": op11_15.get("peak_vram_mib"),
                "guard_forensics": op11_15.get("guard_forensics"),
            }
    return baselines


def pct_delta(new_val: float | None, base_val: float | None) -> float | None:
    if new_val is None or base_val is None or base_val == 0:
        return None
    return round(100.0 * (new_val - base_val) / base_val, 3)


def compute_paired_deltas(
    cases: dict[str, Any], baselines: dict[str, Any]
) -> dict[str, Any]:
    deltas: dict[str, Any] = {}
    for name, spec in CASES.items():
        bkey = spec.get("baseline_key")
        if not bkey or name not in cases or bkey not in baselines:
            continue
        sc = cases[name]
        base = baselines[bkey]
        if sc.get("aborted") or not sc.get("analysis"):
            continue
        sa = sc["analysis"]
        sp = sa["power_w"]
        sg = sa["health"]["guard"]
        sf = sc.get("guard_forensics") or {}
        bf = base.get("guard_forensics") or {}

        per_body_deltas: dict[str, Any] = {}
        for body in ("housing", "pinion", "wheel"):
            sb = (sf.get("per_body") or {}).get(body) or {}
            bb = (bf.get("per_body") or {}).get(body) or {}
            per_body_deltas[body] = {
                "uses_base": bb.get("uses"),
                "uses_no_suction": sb.get("uses"),
                "uses_delta_pct": pct_delta(sb.get("uses"), bb.get("uses")),
                "impulse_mag_base_n_s": bb.get("impulse_mag_n_s"),
                "impulse_mag_no_suction_n_s": sb.get("impulse_mag_n_s"),
                "impulse_mag_delta_pct": pct_delta(
                    sb.get("impulse_mag_n_s"), bb.get("impulse_mag_n_s")
                ),
                "energy_base_j": bb.get("energy_j"),
                "energy_no_suction_j": sb.get("energy_j"),
                "l_axis_z_base_nm_s": bb.get("torque_about_axis_impulse_nm_s"),
                "l_axis_z_no_suction_nm_s": sb.get("torque_about_axis_impulse_nm_s"),
                "t_guard_base_nm": bb.get("guard_mean_torque_nm"),
                "t_guard_no_suction_nm": sb.get("guard_mean_torque_nm"),
            }

        deltas[name] = {
            "baseline_key": bkey,
            "p1_base_w": base.get("p1_w"),
            "p1_no_suction_w": sp.get("pinion"),
            "delta_p1_pct": pct_delta(sp.get("pinion"), base.get("p1_w")),
            "p2_base_w": base.get("p2_w"),
            "p2_no_suction_w": sp.get("wheel"),
            "delta_p2_pct": pct_delta(sp.get("wheel"), base.get("p2_w")),
            "p_total_base_w": base.get("p_total_w"),
            "p_total_no_suction_w": sp.get("total"),
            "delta_p_total_pct": pct_delta(sp.get("total"), base.get("p_total_w")),
            "f1_base": base.get("f1"),
            "f1_no_suction": sp.get("pinion_share"),
            "delta_f1_pp": round(100.0 * (sp["pinion_share"] - base["f1"]), 3)
            if (sp.get("pinion_share") is not None and base.get("f1") is not None)
            else None,
            "guard_impulse_ratio_base": base.get("guard_impulse_ratio"),
            "guard_impulse_ratio_no_suction": sg.get("impulse_ratio_upper"),
            "guard_impulse_ratio_delta_pct": pct_delta(
                sg.get("impulse_ratio_upper"), base.get("guard_impulse_ratio")
            ),
            "actual_axis_torque_ratio_base": bf.get("actual_axis_torque_ratio"),
            "actual_axis_torque_ratio_no_suction": sf.get("actual_axis_torque_ratio"),
            "guard_total_uses_base": bf.get("total_uses"),
            "guard_total_uses_no_suction": sf.get("total_uses"),
            "guard_uses_ratio": round(sf["total_uses"] / bf["total_uses"], 4)
            if (sf.get("total_uses") is not None and bf.get("total_uses"))
            else None,
            "guard_uses_delta_pct": pct_delta(sf.get("total_uses"), bf.get("total_uses")),
            "most_uses_one_particle_base": bf.get("most_uses_of_one_particle"),
            "most_uses_one_particle_no_suction": sf.get("most_uses_of_one_particle"),
            "ever_put_back_base": base.get("ever_put_back"),
            "ever_put_back_no_suction": sg.get("ever_put_back"),
            "per_body": per_body_deltas,
        }
    return deltas


def compute_verdict(cases: dict[str, Any]) -> dict[str, Any]:
    op11 = cases.get("op11_15mm_no_suction")
    if not op11:
        return {
            "verdict": "incomplete",
            "op10_15mm_conditional_triggered": False,
            "reason": "op11_15mm_no_suction not executed yet",
        }
    if op11.get("aborted"):
        return {
            "verdict": "fail_health",
            "op10_15mm_conditional_triggered": False,
            "reason": f"op11_15mm_no_suction aborted: {op11.get('aborted_error')}",
        }
    h = (op11.get("analysis") or {}).get("health") or {}
    g = h.get("guard") or {}
    guard_ratio = g.get("impulse_ratio_upper")
    health_pass = bool(h.get("health_pass"))
    if health_pass and guard_ratio is not None and guard_ratio <= 0.05:
        band = (op11.get("analysis") or {}).get("fig7", {}).get("band_status")
        return {
            "verdict": f"no_suction_9_of_9_pass_{band}",
            "op10_15mm_conditional_triggered": True,
            "reason": (
                f"op11_15mm_no_suction passed 9/9 frozen RULES.md health gates "
                f"(guard_impulse_ratio={guard_ratio:.4%} <= 5.0%, Fig. 7 band={band}); "
                "conditional op10_15mm_no_suction triggered."
            ),
        }
    return {
        "verdict": "fail_health",
        "op10_15mm_conditional_triggered": False,
        "reason": (
            f"op11_15mm_no_suction failed frozen RULES.md health gates "
            f"(guard_impulse_ratio={guard_ratio}, checks={h.get('checks')}); "
            "conditional op10_15mm_no_suction skipped."
        ),
    }


def main() -> None:
    p = argparse.ArgumentParser(
        description="Run M1-036 Stage 2a --no-wall-suction ablation & sensitivity on RTX A2000."
    )
    p.add_argument(
        "--cases",
        nargs="+",
        choices=list(CASES.keys()),
        default=["op11_2mm_no_suction", "op10_2mm_no_suction"],
    )
    p.add_argument("--raw-dir", type=pathlib.Path, default=DEFAULT_RAW_DIR)
    p.add_argument("--device", type=int, default=0)
    p.add_argument("--summarize-only", action="store_true")
    args = p.parse_args()

    judges_mod = load_judges()
    if not args.summarize_only:
        for name in args.cases:
            run_one_case(
                name, CASES[name], raw_dir=args.raw_dir, device=args.device, judges_mod=judges_mod
            )

    combined_cases: dict[str, Any] = {}
    for name in CASES:
        p_sum = args.raw_dir / name / "case_summary.json"
        if p_sum.is_file():
            combined_cases[name] = json.loads(p_sum.read_text(encoding="utf-8"))

    baselines = load_baselines()
    paired_deltas = compute_paired_deltas(combined_cases, baselines)
    verdict = compute_verdict(combined_cases)

    out = {
        "authorship": "LLM-built (R26/A125), not expert-reviewed",
        "item": "M1-036",
        "stage": "stage2a_no_suction",
        "git_head": git_head_sha(),
        "raw_dir": str(args.raw_dir),
        "c0_mult": 2.5,
        "verdict": verdict,
        "baselines": baselines,
        "cases": combined_cases,
        "paired_deltas": paired_deltas,
        "raw_manifest": build_raw_manifest(args.raw_dir),
    }
    (HERE / "result.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {HERE / 'result.json'} ({len(combined_cases)} cases, "
        f"verdict={verdict['verdict']}, {len(out['raw_manifest'])} raw files)"
    )


if __name__ == "__main__":
    main()
