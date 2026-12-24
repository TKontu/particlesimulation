#!/usr/bin/env python3
"""Run M1-036 Stage 2b RULES.md §4 triggered 1.0 mm monaghan_central sensitivity on RTX A2000.

LLM-built (R26/A129), not expert-reviewed.
Runs FZG C-PT OP-11 1.0 mm (747,735 fluid particles, T_sim = 0.50 s, c0_mult = 2.5,
--monaghan-central) across 3 resumable legs (leg1 0.00->0.10 s, leg2 0.10->0.30 s,
record 0.30->0.50 s; --save-every 0.05), with RTX A2000 nvidia-smi telemetry before/after
each leg, leg-1 safety gate, watch-state conversion (state_000/001/002.bin), frozen
analyse.py --render-slices, per-body wall_map_guard breakdown (actual axial guard torque
ratio vs guard_impulse_ratio upper bound), 1.5 -> 1.0 mm monaghan_central convergence vs
R26/A128 and Liu et al. 2018 Fig. 7, and verified raw SHA-256 manifest under
/work/particlesimulation-data/validation/runs/M1-036/stage2b_op11_1mm_monaghan/.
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
    "/work/particlesimulation-data/validation/runs/M1-036/stage2b_op11_1mm_monaghan"
)
BUILD_CASE = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
ANALYSE_PY = REPO_ROOT / "validation/runs/M1-036/analyse.py"
JUDGES_PY = REPO_ROOT / "validation/metrics/small_set/judges.py"
BINARY = REPO_ROOT / "target/release/particlesimulation"

CASE_NAME = "op11_1mm_monaghan_central"
CASE_SPEC: dict[str, Any] = {
    "op": "OP-11",
    "dp_mm": 1.0,
    "end_time_s": 0.5,
    "ramp_s": 0.05,
    "c0_mult": 2.5,
    "monaghan_central": True,
    "sample_every_steps": 200,
    "legs": (
        ("leg1", 0.10, "state_000.bin"),
        ("leg2", 0.30, "state_001.bin"),
        ("record", 0.50, "state_002.bin"),
    ),
    "save_every": 0.05,
    "copy_slices_as": "op11_1mm_monaghan_central_slices.png",
}

# Merged main baselines (no sibling worktree reads):
REF_R26_A128_OP11_15MM_MC = {
    "source": "R26/A128 PR #413 (f46f619ff757eea4d6f68937c3c5577eb3947aee)",
    "dp_mm": 1.5,
    "fluid_particles": 216300,
    "p_total_w": 57.037609,
    "p_pinion_w": 23.602216,
    "p_wheel_w": 33.435393,
    "t1_mean_nm": -0.054958,
    "t2_mean_nm": 0.116783,
    "f1": 0.413801,
    "z_score": -1.947088,
    "band_status": "within_2sd",
    "guard_impulse_ratio_upper": 0.024881,
    "actual_axial_guard_torque_ratio": 0.002297,
    "peak_vram_mib": 580.0,
    "gpu_h_per_sim_s": 1.075138,
}

REF_M1_122_OP11_15MM_MORRIS = {
    "source": "M1-122 PR #411 (44d976c5958063bd76dd03d2177a0148016a148d)",
    "dp_mm": 1.5,
    "fluid_particles": 216300,
    "p_total_w": 68.892790,
    "p_pinion_w": 25.604657,
    "p_wheel_w": 43.288133,
    "f1": 0.371659,
    "z_score": -1.395684,
    "band_status": "within_2sd",
    "guard_impulse_ratio_upper": 0.021431,
    "peak_vram_mib": 356.0,
    "gpu_h_per_sim_s": 1.066851,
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


def ensure_case_json(raw_dir: pathlib.Path) -> tuple[pathlib.Path, dict[str, Any]]:
    cases_dir = raw_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    case_json = cases_dir / f"{CASE_NAME}.json"
    if not case_json.is_file():
        cmd = [
            sys.executable,
            "-I",
            str(BUILD_CASE),
            "--op",
            CASE_SPEC["op"],
            "--dp-mm",
            f"{CASE_SPEC['dp_mm']}",
            "--end-time-s",
            f"{CASE_SPEC['end_time_s']}",
            "--ramp-s",
            f"{CASE_SPEC['ramp_s']}",
            "--profile",
            "cuda-floor-030",
            "--pinch-relief",
            "--c0-mult",
            f"{CASE_SPEC['c0_mult']:g}",
            "--sample-every-steps",
            str(CASE_SPEC["sample_every_steps"]),
            "--out",
            str(case_json),
        ]
        if CASE_SPEC.get("monaghan_central"):
            cmd.append("--monaghan-central")
        subprocess.run(cmd, check=True, cwd=REPO_ROOT)
    case_data = json.loads(case_json.read_text(encoding="utf-8"))
    return case_json, case_data


def check_finite_loads(rec: dict[str, Any]) -> bool:
    loads = rec.get("body_loads")
    if not isinstance(loads, dict):
        return False
    bodies = loads.get("bodies")
    if not isinstance(bodies, list) or not bodies:
        return False
    for b in bodies:
        series = b.get("series")
        if not isinstance(series, list) or not series:
            return False
        for row in series:
            if not isinstance(row, list) or len(row) < 3:
                return False
            t_s, force_n, torque = row[0], row[1], row[2]
            if not math.isfinite(float(t_s)) or not math.isfinite(float(torque)):
                return False
            if isinstance(force_n, list):
                if not all(math.isfinite(float(v)) for v in force_n):
                    return False
    return True


def extract_guard_breakdown(
    record_json_path: pathlib.Path,
    case_data: dict[str, Any],
    analysis: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if not record_json_path.is_file():
        return None
    rec = json.loads(record_json_path.read_text(encoding="utf-8")).get("scene", {})
    guard = rec.get("wall_map_guard")
    if not guard:
        return None
    totals = guard.get("totals", [])
    bodies = case_data.get("scene", {}).get("bodies", [])
    end_t = float(rec.get("end_time_s") or case_data["scene"]["wcsph"]["end_time_s"])
    per_group: list[dict[str, Any]] = []
    t_guard_gear_abs_sum = 0.0
    p_guard_gear_abs_sum = 0.0
    for idx, g in enumerate(totals):
        label = (
            "housing"
            if idx == 0
            else (bodies[idx - 1]["label"] if idx - 1 < len(bodies) else f"group_{idx}")
        )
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
            t_guard_gear_abs_sum += abs(t_guard_nm)
            p_guard_gear_abs_sum += abs(p_guard_w)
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

    actual_axial_guard_torque_ratio: float | None = None
    actual_guard_power_ratio: float | None = None
    upper_bound_ratio: float | None = None
    if analysis:
        t1 = abs(float((analysis.get("torque_nm") or {}).get("pinion", {}).get("mean") or 0.0))
        t2 = abs(float((analysis.get("torque_nm") or {}).get("wheel", {}).get("mean") or 0.0))
        p_tot = float((analysis.get("power_w") or {}).get("total") or 0.0)
        if t1 + t2 > 0.0:
            actual_axial_guard_torque_ratio = round(t_guard_gear_abs_sum / (t1 + t2), 6)
        if p_tot > 0.0:
            actual_guard_power_ratio = round(p_guard_gear_abs_sum / p_tot, 6)
        upper_bound_ratio = (analysis.get("health") or {}).get("guard", {}).get("impulse_ratio_upper")

    return {
        "uses": int(guard.get("uses", 0)),
        "uses_per_step": round(float(guard.get("uses_per_step", 0.0)), 4),
        "liquid_particles_ever_put_back": int(guard.get("liquid_particles_ever_put_back", 0)),
        "most_uses_of_one_particle": int(guard.get("most_uses_of_one_particle") or 0),
        "actual_axial_guard_torque_ratio": actual_axial_guard_torque_ratio,
        "actual_guard_power_ratio": actual_guard_power_ratio,
        "guard_impulse_ratio_upper": round(float(upper_bound_ratio), 6)
        if upper_bound_ratio is not None
        else None,
        "per_group": per_group,
    }


def load_leg_meta(run_dir: pathlib.Path, stem: str) -> dict[str, Any] | None:
    p = run_dir / f"{stem}_meta.json"
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def save_leg_meta(run_dir: pathlib.Path, stem: str, meta: dict[str, Any]) -> None:
    (run_dir / f"{stem}_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


def run_leg(
    leg_idx: int,
    *,
    raw_dir: pathlib.Path,
    device: int,
    judges_mod: Any,
    check_leg1_health: bool = False,
) -> dict[str, Any]:
    case_json, case_data = ensure_case_json(raw_dir)
    run_dir = raw_dir / CASE_NAME
    run_dir.mkdir(parents=True, exist_ok=True)

    c0_m_s = float(case_data["scene"]["sound_speed_m_s"])
    omega1 = abs(float(case_data["scene"]["bodies"][0]["omega_rad_s"]))
    ra1 = 0.5 * float(case_data["scene"]["bodies"][0]["shape"]["involute_gear"]["tip_diameter_m"])
    v_tip1 = omega1 * ra1

    stem, end_t, watch_name = CASE_SPEC["legs"][leg_idx]
    out_json = run_dir / f"{stem}.json"

    prev_state: pathlib.Path | None = None
    if leg_idx > 0:
        prev_stem = CASE_SPEC["legs"][leg_idx - 1][0]
        prev_state = find_latest_state(run_dir, prev_stem)

    gpu_before = query_nvidia_smi()
    cmd = [
        str(BINARY),
        "run",
        str(case_json),
        "--device",
        str(device),
        "--end-time",
        f"{end_t:.2f}",
        "--save-every",
        f"{CASE_SPEC['save_every']:g}",
        "--out",
        str(out_json),
    ]
    if prev_state is not None:
        cmd.extend(["--resume", str(prev_state), "--allow-other-revision"])

    t0 = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO_ROOT)
    wall_s = time.monotonic() - t0
    gpu_after = query_nvidia_smi()

    if proc.returncode != 0:
        err = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
        meta = {
            "stem": stem,
            "end_t": end_t,
            "wall_s": round(wall_s, 3),
            "returncode": proc.returncode,
            "error": err,
            "gpu_before": gpu_before,
            "gpu_after": gpu_after,
        }
        save_leg_meta(run_dir, stem, meta)
        print(f"[{CASE_NAME}/{stem}] FAILED rc={proc.returncode}: {err}", flush=True)
        return meta

    rec = json.loads(out_json.read_text(encoding="utf-8"))["scene"]
    max_u = float(rec.get("max_speed_m_s", 0.0))
    vram = float(rec.get("performance", {}).get("peak_device_memory_mib", 0.0))
    acc = rec.get("acceptance") or {}
    guard = rec.get("wall_map_guard") or {}
    housing_uses = (
        int((guard.get("totals") or [{}])[0].get("uses", 0)) if guard.get("totals") else 0
    )
    deep = int(acc.get("fluid_deeper_than_spacing_inside_bodies", 0))
    acc_pass = bool(acc.get("pass") is True)
    finite_loads = check_finite_loads(rec)

    state_path = find_latest_state(run_dir, stem)
    watch_path = run_dir / watch_name
    judges_mod.write_watch_state(state_path, watch_path)

    leg1_health_ok = (
        acc_pass and deep == 0 and housing_uses == 0 and max_u < 0.1 * c0_m_s and finite_loads
    )
    meta = {
        "stem": stem,
        "end_t": end_t,
        "wall_s": round(wall_s, 3),
        "returncode": 0,
        "steps_done": rec.get("steps"),
        "max_speed_m_s": max_u,
        "max_speed_over_v_tip1": round(max_u / v_tip1, 6),
        "mach": round(max_u / c0_m_s, 6),
        "peak_vram_mib": vram,
        "acceptance_pass": acc_pass,
        "deep_inside": deep,
        "housing_uses": housing_uses,
        "finite_loads": finite_loads,
        "leg1_health_ok": leg1_health_ok if leg_idx == 0 else None,
        "state_file": state_path.name,
        "watch_file": watch_name,
        "gpu_before": gpu_before,
        "gpu_after": gpu_after,
    }
    save_leg_meta(run_dir, stem, meta)
    print(
        f"[{CASE_NAME}/{stem}] t={end_t:.2f}s wall={wall_s:.1f}s max_u={max_u:.2f} m/s "
        f"({max_u / v_tip1:.2f}x v_tip1, Ma={max_u / c0_m_s:.4f}) vram={vram:.0f} MiB "
        f"acc={acc_pass} deep={deep} housing_uses={housing_uses} finite_loads={finite_loads}",
        flush=True,
    )
    if check_leg1_health and leg_idx == 0 and not leg1_health_ok:
        raise RuntimeError(
            f"[{CASE_NAME}/leg1] leg-1 safety gate FAILED: acc={acc_pass}, deep={deep}, "
            f"housing_uses={housing_uses}, max_u={max_u:.3f} vs 0.1*c0={0.1 * c0_m_s:.3f}, "
            f"finite_loads={finite_loads}"
        )
    return meta


def analyse_and_summarize(raw_dir: pathlib.Path) -> dict[str, Any]:
    _case_json, case_data = ensure_case_json(raw_dir)
    run_dir = raw_dir / CASE_NAME
    c0_m_s = float(case_data["scene"]["sound_speed_m_s"])
    omega1 = abs(float(case_data["scene"]["bodies"][0]["omega_rad_s"]))
    ra1 = 0.5 * float(case_data["scene"]["bodies"][0]["shape"]["involute_gear"]["tip_diameter_m"])
    v_tip1 = omega1 * ra1

    leg_logs: list[dict[str, Any]] = []
    aborted_error: str | None = None
    total_wall_s = 0.0
    peak_speed_m_s = 0.0
    peak_vram_mib = 0.0

    for stem, _end_t, _watch in CASE_SPEC["legs"]:
        meta = load_leg_meta(run_dir, stem)
        if meta is None:
            continue
        leg_logs.append(meta)
        total_wall_s += float(meta.get("wall_s") or 0.0)
        if int(meta.get("returncode", -1)) != 0:
            aborted_error = str(meta.get("error") or f"leg {stem} rc={meta.get('returncode')}")
            break
        peak_speed_m_s = max(peak_speed_m_s, float(meta.get("max_speed_m_s") or 0.0))
        peak_vram_mib = max(peak_vram_mib, float(meta.get("peak_vram_mib") or 0.0))

    completed_all = len(leg_logs) == len(CASE_SPEC["legs"]) and aborted_error is None
    record_json = run_dir / "record.json"
    slices_raw = run_dir / "slices.png"
    slices_repo: str | None = None
    analysis: dict[str, Any] | None = None
    guard_breakdown: dict[str, Any] | None = None

    if completed_all and record_json.is_file():
        analysis_json = run_dir / "analysis.json"
        subprocess.run(
            [
                sys.executable,
                str(ANALYSE_PY),
                "--run-dir",
                str(run_dir),
                "--op",
                CASE_SPEC["op"],
                "--out-json",
                str(analysis_json),
                "--render-slices",
                str(slices_raw),
            ],
            check=True,
            cwd=REPO_ROOT,
        )
        analysis = json.loads(analysis_json.read_text(encoding="utf-8"))
        guard_breakdown = extract_guard_breakdown(record_json, case_data, analysis)
        if CASE_SPEC.get("copy_slices_as") and slices_raw.is_file():
            dst = HERE / CASE_SPEC["copy_slices_as"]
            shutil.copy2(slices_raw, dst)
            slices_repo = str(dst.relative_to(REPO_ROOT))
    else:
        for stem, _end_t, _watch in reversed(CASE_SPEC["legs"]):
            cand = run_dir / f"{stem}.json"
            if cand.is_file():
                guard_breakdown = extract_guard_breakdown(cand, case_data, None)
                break

    summary = {
        "name": CASE_NAME,
        "op": CASE_SPEC["op"],
        "dp_mm": CASE_SPEC["dp_mm"],
        "end_time_s": CASE_SPEC["end_time_s"],
        "ramp_s": CASE_SPEC["ramp_s"],
        "c0_mult": CASE_SPEC["c0_mult"],
        "monaghan_central": bool(CASE_SPEC.get("monaghan_central")),
        "c0_m_s": c0_m_s,
        "v_tip1_m_s": round(v_tip1, 6),
        "completed": completed_all,
        "aborted": aborted_error is not None,
        "aborted_error": aborted_error,
        "total_wall_s": round(total_wall_s, 3),
        "gpu_h_per_sim_s": round((total_wall_s / 3600.0) / CASE_SPEC["end_time_s"], 6)
        if completed_all
        else None,
        "peak_speed_m_s": round(peak_speed_m_s, 6),
        "peak_speed_over_v_tip1": round(peak_speed_m_s / v_tip1, 6) if peak_speed_m_s > 0.0 else 0.0,
        "peak_mach": round(peak_speed_m_s / c0_m_s, 6) if peak_speed_m_s > 0.0 else 0.0,
        "peak_vram_mib": round(peak_vram_mib, 3),
        "legs": leg_logs,
        "guard_breakdown": guard_breakdown,
        "analysis": analysis,
        "slices_repo": slices_repo,
    }
    (run_dir / "case_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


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


def write_result(raw_dir: pathlib.Path) -> None:
    p_sum = raw_dir / CASE_NAME / "case_summary.json"
    case_summary = json.loads(p_sum.read_text(encoding="utf-8")) if p_sum.is_file() else None

    spacing_convergence: dict[str, Any] | None = None
    if case_summary and case_summary.get("analysis") and case_summary["analysis"].get("power_w"):
        pw = case_summary["analysis"]["power_w"]
        p_tot = float(pw["total"])
        p_pin = float(pw["pinion"])
        p_whl = float(pw["wheel"])
        f1 = float(pw["pinion_share"])
        dp_tot_pct = (
            100.0
            * (p_tot - REF_R26_A128_OP11_15MM_MC["p_total_w"])
            / REF_R26_A128_OP11_15MM_MC["p_total_w"]
        )
        dp_pin_pct = (
            100.0
            * (p_pin - REF_R26_A128_OP11_15MM_MC["p_pinion_w"])
            / REF_R26_A128_OP11_15MM_MC["p_pinion_w"]
        )
        dp_whl_pct = (
            100.0
            * (p_whl - REF_R26_A128_OP11_15MM_MC["p_wheel_w"])
            / REF_R26_A128_OP11_15MM_MC["p_wheel_w"]
        )
        df1_pp = 100.0 * (f1 - REF_R26_A128_OP11_15MM_MC["f1"])
        gpu_h = case_summary.get("gpu_h_per_sim_s")
        cost_ratio = (
            round(float(gpu_h) / REF_R26_A128_OP11_15MM_MC["gpu_h_per_sim_s"], 3)
            if gpu_h is not None
            else None
        )
        spacing_convergence = {
            "coarse_baseline": "R26/A128 op11_15mm_monaghan_central (f46f619ff757eea4d6f68937c3c5577eb3947aee)",
            "delta_p_total_pct_15_to_10mm": round(dp_tot_pct, 2),
            "delta_p_pinion_pct_15_to_10mm": round(dp_pin_pct, 2),
            "delta_p_wheel_pct_15_to_10mm": round(dp_whl_pct, 2),
            "delta_f1_pp_15_to_10mm": round(df1_pp, 2),
            "gpu_h_per_sim_s_ratio_10_over_15mm": cost_ratio,
        }

    out = {
        "authorship": "LLM-built (R26/A129), not expert-reviewed",
        "item": "M1-036-stage2b-op11-1mm-monaghan",
        "git_head": git_head_sha(),
        "code_base_sha": "f46f619ff757eea4d6f68937c3c5577eb3947aee",
        "raw_dir": str(raw_dir),
        "references": {
            "r26_a128_op11_15mm_monaghan_central": REF_R26_A128_OP11_15MM_MC,
            "m1_122_op11_15mm_morris": REF_M1_122_OP11_15MM_MORRIS,
            "paired_1mm_morris_note": (
                "Paired 1.0 mm monaghan_central vs Morris delta P_total table will be finalized "
                "at reconciliation once R26/A127 (op11_1mm Morris baseline) merges to main."
            ),
        },
        "monaghan_central_spacing_convergence": spacing_convergence,
        "case": case_summary,
        "raw_manifest": build_raw_manifest(raw_dir),
    }
    (HERE / "result.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {HERE / 'result.json'} ({len(out['raw_manifest'])} raw files)")


def main() -> None:
    p = argparse.ArgumentParser(
        description="Run M1-036 Stage 2b OP-11 1.0 mm monaghan_central on RTX A2000."
    )
    p.add_argument(
        "--leg",
        choices=["all", "leg1", "leg2", "record"],
        default=None,
        help="Which leg(s) to run",
    )
    p.add_argument(
        "--check-leg1-health",
        action="store_true",
        help="Fail non-zero if leg1 safety gate fails",
    )
    p.add_argument(
        "--analyse-only",
        action="store_true",
        help="Run analyse.py + case_summary.json without running GPU legs",
    )
    p.add_argument(
        "--summarize-only",
        action="store_true",
        help="Analyse and write tracked result.json with raw SHA-256 manifest",
    )
    p.add_argument("--raw-dir", type=pathlib.Path, default=DEFAULT_RAW_DIR)
    p.add_argument("--device", type=int, default=0)
    args = p.parse_args()

    judges_mod = load_judges()

    if args.leg:
        leg_names = [l[0] for l in CASE_SPEC["legs"]]
        if args.leg == "all":
            for idx in range(len(CASE_SPEC["legs"])):
                meta = run_leg(
                    idx,
                    raw_dir=args.raw_dir,
                    device=args.device,
                    judges_mod=judges_mod,
                    check_leg1_health=args.check_leg1_health,
                )
                if int(meta.get("returncode", -1)) != 0:
                    break
            analyse_and_summarize(args.raw_dir)
        else:
            idx = leg_names.index(args.leg)
            run_leg(
                idx,
                raw_dir=args.raw_dir,
                device=args.device,
                judges_mod=judges_mod,
                check_leg1_health=args.check_leg1_health,
            )
            if idx == len(CASE_SPEC["legs"]) - 1:
                analyse_and_summarize(args.raw_dir)

    if args.analyse_only:
        analyse_and_summarize(args.raw_dir)

    if args.summarize_only:
        analyse_and_summarize(args.raw_dir)
        write_result(args.raw_dir)


if __name__ == "__main__":
    main()
