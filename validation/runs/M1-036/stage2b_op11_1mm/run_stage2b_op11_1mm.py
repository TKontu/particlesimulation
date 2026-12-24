#!/usr/bin/env python3
"""Run M1-036 Stage 2b primary quantitative gate (`OP-11 1.0 mm`) on RTX A2000.

LLM-built (R26/A127), not expert-reviewed.
Executes `op11_1mm` (`--profile cuda-floor-030 --pinch-relief --c0-mult 2.5 --sample-every-steps 200`,
baseline `wall_pressure_non_negative = false`, `T_sim = 0.50 s`, `747,735` fluid particles) across
3 separate resumable legs (`leg1` -> `0.10 s`, `leg2` -> `0.30 s`, `record` -> `0.50 s`), each run
inside its own `gq run -c gpu.a2000` lease with `--save-every 0.05`.

Converts each leg's PSSTATE checkpoint to watch format (`state_000/001/002.bin`) via
`validation/metrics/small_set/judges.py::write_watch_state`, records RTX A2000 `nvidia-smi`
telemetry before and after every leg, enforces the leg-1 safety gate, runs frozen
`validation/runs/M1-036/analyse.py --render-slices`, copies the 6-panel PNG into
`validation/runs/M1-036/stage2b_op11_1mm/op11_1mm_slices.png`, and writes `result.json` with a
complete verified SHA-256 manifest of all raw files under
`/work/particlesimulation-data/validation/runs/M1-036/stage2b_op11_1mm/`.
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
DEFAULT_RAW_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-036/stage2b_op11_1mm")
BUILD_CASE = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
ANALYSE_PY = REPO_ROOT / "validation/runs/M1-036/analyse.py"
JUDGES_PY = REPO_ROOT / "validation/metrics/small_set/judges.py"
BINARY = REPO_ROOT / "target/release/particlesimulation"

CASE_NAME = "op11_1mm"
CASE_SPEC: dict[str, Any] = {
    "op": "OP-11",
    "dp_mm": 1.0,
    "end_time_s": 0.5,
    "ramp_s": 0.05,
    "profile": "cuda-floor-030",
    "c0_mult": 2.5,
    "pinch_relief": True,
    "sample_every_steps": 200,
    "save_every_s": 0.05,
}

LEGS: dict[str, dict[str, Any]] = {
    "leg1": {"end_t": 0.10, "prev_stem": None, "watch_name": "state_000.bin"},
    "leg2": {"end_t": 0.30, "prev_stem": "leg1", "watch_name": "state_001.bin"},
    "record": {"end_t": 0.50, "prev_stem": "leg2", "watch_name": "state_002.bin"},
}
LEG_ORDER = ("leg1", "leg2", "record")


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


def ensure_case_json(raw_dir: pathlib.Path) -> pathlib.Path:
    cases_dir = raw_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    case_json = cases_dir / f"{CASE_NAME}.json"
    if not case_json.is_file():
        subprocess.run(
            [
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
                CASE_SPEC["profile"],
                "--pinch-relief",
                "--c0-mult",
                f"{CASE_SPEC['c0_mult']:g}",
                "--sample-every-steps",
                str(CASE_SPEC["sample_every_steps"]),
                "--out",
                str(case_json),
            ],
            check=True,
            cwd=REPO_ROOT,
        )
    return case_json


def _all_finite(obj: Any) -> bool:
    if isinstance(obj, (int, float)):
        return math.isfinite(float(obj))
    if isinstance(obj, (list, tuple)):
        return all(_all_finite(x) for x in obj)
    return False


def check_leg1_safety_gate(leg1_json_path: pathlib.Path, c0_m_s: float) -> dict[str, Any]:
    rec = json.loads(leg1_json_path.read_text(encoding="utf-8")).get("scene", {})
    acc = rec.get("acceptance") or {}
    acc_pass = bool(acc.get("pass", False))
    deep = int(acc.get("fluid_deeper_than_spacing_inside_bodies", -1))
    housing_inside = int((rec.get("fluid_inside_housing_walls_end") or {}).get("inside", -1))
    guard = rec.get("wall_map_guard") or {}
    totals = guard.get("totals") or []
    housing_uses = int(totals[0].get("uses", -1)) if totals else -1
    max_u = float(rec.get("max_speed_m_s", float("nan")))
    speed_limit = 0.1 * c0_m_s
    speed_ok = math.isfinite(max_u) and max_u < speed_limit

    loads = rec.get("body_loads") or {}
    bodies = loads.get("bodies") or []
    loads_finite = len(bodies) >= 2
    sample_counts: dict[str, int] = {}
    for b in bodies:
        series = b.get("series") or []
        sample_counts[str(b.get("label", "unknown"))] = len(series)
        if not series:
            loads_finite = False
        for row in series:
            if not _all_finite(row):
                loads_finite = False
                break

    gate_pass = (
        acc_pass
        and deep == 0
        and housing_inside == 0
        and housing_uses == 0
        and speed_ok
        and loads_finite
    )
    return {
        "pass": gate_pass,
        "acceptance_pass": acc_pass,
        "deep": deep,
        "housing_inside_end": housing_inside,
        "housing_uses": housing_uses,
        "max_speed_m_s": round(max_u, 6) if math.isfinite(max_u) else None,
        "speed_limit_m_s": round(speed_limit, 6),
        "speed_ok": speed_ok,
        "loads_finite": loads_finite,
        "body_load_samples": sample_counts,
        "guard_uses_total": int(guard.get("uses", 0)),
        "guard_ever_put_back": int(guard.get("liquid_particles_ever_put_back", 0)),
        "guard_most_uses_of_one_particle": int(guard.get("most_uses_of_one_particle") or 0),
    }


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
    end_t = float(case_data["scene"]["wcsph"]["end_time_s"])
    per_group: list[dict[str, Any]] = []
    sum_abs_lz = 0.0
    for idx, g in enumerate(totals):
        label = "housing" if idx == 0 else (bodies[idx - 1]["label"] if idx - 1 < len(bodies) else f"group_{idx}")
        jx, jy, jz = (float(g["impulse_n_s"][0]), float(g["impulse_n_s"][1]), float(g["impulse_n_s"][2]))
        j_mag = math.sqrt(jx * jx + jy * jy + jz * jz)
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
            sum_abs_lz += abs(lz_centre)
            t_guard_nm = lz_centre / end_t if end_t > 0.0 else 0.0
            p_guard_w = -t_guard_nm * omega
        uses = int(g["uses"])
        moved_m = float(g["moved_m"])
        per_group.append(
            {
                "group": idx,
                "label": label,
                "uses": uses,
                "energy_j": round(float(g["energy_j"]), 6),
                "moved_m": round(moved_m, 6),
                "mean_way_um": round(1e6 * moved_m / max(uses, 1), 3),
                "impulse_n_s": [round(jx, 6), round(jy, 6), round(jz, 6)],
                "impulse_mag_n_s": round(j_mag, 6),
                "moment_origin_z_nm_s": round(mz0, 6),
                "lz_centre_nm_s": round(lz_centre, 6),
                "t_guard_mean_nm": round(t_guard_nm, 6) if t_guard_nm is not None else None,
                "p_guard_mean_w": round(p_guard_w, 4) if p_guard_w is not None else None,
            }
        )

    torque_impulse_ref: float | None = None
    actual_axial_ratio: float | None = None
    guard_impulse_ratio_upper: float | None = None
    if analysis:
        torques = analysis.get("torque_nm") or {}
        t1 = (torques.get("pinion") or {}).get("mean")
        t2 = (torques.get("wheel") or {}).get("mean")
        if t1 is not None and t2 is not None and end_t > 0.0:
            torque_impulse_ref = (abs(float(t1)) + abs(float(t2))) * end_t
            if torque_impulse_ref > 0.0:
                actual_axial_ratio = sum_abs_lz / torque_impulse_ref
        gh = (analysis.get("health") or {}).get("guard") or {}
        if gh.get("impulse_ratio_upper") is not None:
            guard_impulse_ratio_upper = float(gh["impulse_ratio_upper"])

    return {
        "uses": int(guard.get("uses", 0)),
        "uses_per_step": round(float(guard.get("uses_per_step", 0.0)), 4),
        "liquid_particles_ever_put_back": int(guard.get("liquid_particles_ever_put_back", 0)),
        "most_uses_of_one_particle": int(guard.get("most_uses_of_one_particle") or 0),
        "sum_abs_lz_centre_nm_s": round(sum_abs_lz, 6),
        "torque_impulse_ref_nm_s": round(torque_impulse_ref, 6) if torque_impulse_ref is not None else None,
        "actual_axial_guard_torque_ratio": round(actual_axial_ratio, 6) if actual_axial_ratio is not None else None,
        "guard_impulse_ratio_upper_bound": round(guard_impulse_ratio_upper, 6) if guard_impulse_ratio_upper is not None else None,
        "per_group": per_group,
    }


def run_leg(
    stem: str,
    *,
    raw_dir: pathlib.Path,
    device: int,
    gq_lease: str | None,
) -> dict[str, Any]:
    spec = LEGS[stem]
    case_json = ensure_case_json(raw_dir)
    case_data = json.loads(case_json.read_text(encoding="utf-8"))
    c0_m_s = float(case_data["scene"]["sound_speed_m_s"])
    omega1 = abs(float(case_data["scene"]["bodies"][0]["omega_rad_s"]))
    ra1 = 0.5 * float(case_data["scene"]["bodies"][0]["shape"]["involute_gear"]["tip_diameter_m"])
    v_tip1 = omega1 * ra1

    run_dir = raw_dir / CASE_NAME
    run_dir.mkdir(parents=True, exist_ok=True)
    out_json = run_dir / f"{stem}.json"

    prev_state: pathlib.Path | None = None
    if spec["prev_stem"] is not None:
        prev_state = find_latest_state(run_dir, spec["prev_stem"])

    gpu_before = query_nvidia_smi()
    cmd = [
        str(BINARY),
        "run",
        str(case_json),
        "--device",
        str(device),
        "--end-time",
        f"{spec['end_t']:.2f}",
        "--save-every",
        f"{CASE_SPEC['save_every_s']:g}",
        "--out",
        str(out_json),
    ]
    if prev_state is not None:
        cmd.extend(["--resume", str(prev_state), "--allow-other-revision"])

    t0 = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=REPO_ROOT)
    wall_s = time.monotonic() - t0
    gpu_after = query_nvidia_smi()

    meta: dict[str, Any] = {
        "stem": stem,
        "end_t": spec["end_t"],
        "resumed_from": prev_state.name if prev_state is not None else None,
        "gq_lease": gq_lease or os.environ.get("GQ_LEASE_ID") or None,
        "wall_s": round(wall_s, 3),
        "returncode": proc.returncode,
        "gpu_before": gpu_before,
        "gpu_after": gpu_after,
    }

    if proc.returncode != 0:
        err = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
        meta["error"] = err
        (run_dir / f"{stem}_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        print(f"[{CASE_NAME}/{stem}] FAILED rc={proc.returncode} wall={wall_s:.1f}s: {err}", flush=True)
        return meta

    rec = json.loads(out_json.read_text(encoding="utf-8"))["scene"]
    max_u = float(rec.get("max_speed_m_s", 0.0))
    vram = float(rec.get("performance", {}).get("peak_device_memory_mib", 0.0))
    solver_wall_s = float(rec.get("performance", {}).get("elapsed_s", wall_s))
    state_path = find_latest_state(run_dir, stem)
    watch_path = run_dir / spec["watch_name"]
    judges_mod = load_judges()
    judges_mod.write_watch_state(state_path, watch_path)

    meta.update(
        {
            "steps_done": rec.get("steps"),
            "solver_elapsed_s": round(solver_wall_s, 3),
            "max_speed_m_s": round(max_u, 6),
            "max_speed_over_v_tip1": round(max_u / v_tip1, 6),
            "peak_mach": round(max_u / c0_m_s, 6),
            "peak_vram_mib": round(vram, 3),
            "state_file": state_path.name,
            "watch_file": spec["watch_name"],
        }
    )
    if stem == "leg1":
        meta["leg1_safety_gate"] = check_leg1_safety_gate(out_json, c0_m_s)

    (run_dir / f"{stem}_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(
        f"[{CASE_NAME}/{stem}] t={spec['end_t']:.2f}s wall={wall_s:.1f}s "
        f"max_u={max_u:.2f} m/s ({max_u/v_tip1:.2f}x v_tip1, Ma={max_u/c0_m_s:.4f}) "
        f"vram={vram:.0f} MiB state={state_path.name} -> {spec['watch_name']}",
        flush=True,
    )
    if stem == "leg1":
        gate = meta["leg1_safety_gate"]
        print(f"[{CASE_NAME}/leg1] safety_gate={gate}", flush=True)
        if not gate["pass"]:
            sys.exit(2)
    return meta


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


def determine_rules_verdict(analysis: dict[str, Any] | None) -> str:
    if analysis is None:
        return "incomplete"
    if isinstance(analysis.get("verdict"), str):
        return str(analysis["verdict"])
    health_pass = bool((analysis.get("health") or {}).get("health_pass", False))
    if not health_pass:
        return "fail_health"
    fig7 = analysis.get("fig7") or {}
    band = fig7.get("band_status")
    pinion_ok = bool((analysis.get("power_w") or {}).get("pinion_share_ok", False))
    if band == "within_1sd" and pinion_ok:
        return "pass_primary_within_1sd"
    if band in ("within_1sd", "within_2sd"):
        return "pass_primary_within_2sd"
    if band == "outside_2sd":
        return "pass_health_outside_band"
    return "incomplete"


def analyse_and_write_result(raw_dir: pathlib.Path) -> dict[str, Any]:
    case_json = raw_dir / "cases" / f"{CASE_NAME}.json"
    case_data = json.loads(case_json.read_text(encoding="utf-8"))
    c0_m_s = float(case_data["scene"]["sound_speed_m_s"])
    omega1 = abs(float(case_data["scene"]["bodies"][0]["omega_rad_s"]))
    ra1 = 0.5 * float(case_data["scene"]["bodies"][0]["shape"]["involute_gear"]["tip_diameter_m"])
    v_tip1 = omega1 * ra1

    run_dir = raw_dir / CASE_NAME
    leg_metas: list[dict[str, Any]] = []
    for stem in LEG_ORDER:
        mp = run_dir / f"{stem}_meta.json"
        if mp.is_file():
            leg_metas.append(json.loads(mp.read_text(encoding="utf-8")))

    aborted_leg = next((m for m in leg_metas if m.get("returncode", 0) != 0), None)
    all_legs_ok = len(leg_metas) == len(LEG_ORDER) and aborted_leg is None

    total_wall_s = sum(float(m.get("wall_s", 0.0)) for m in leg_metas)
    # Note: particlesimulation's scene.performance.elapsed_s is cumulative across resumed legs.
    total_solver_s = float(leg_metas[-1].get("solver_elapsed_s", total_wall_s)) if leg_metas else 0.0
    peak_speed_m_s = max((float(m.get("max_speed_m_s", 0.0)) for m in leg_metas), default=0.0)
    peak_vram_mib = max((float(m.get("peak_vram_mib", 0.0)) for m in leg_metas), default=0.0)

    analysis: dict[str, Any] | None = None
    guard_breakdown: dict[str, Any] | None = None
    slices_repo: str | None = None
    record_json = run_dir / "record.json"
    slices_raw = run_dir / "slices.png"
    analysis_json = run_dir / "analysis.json"

    if all_legs_ok and record_json.is_file():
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
        if slices_raw.is_file():
            dst = HERE / f"{CASE_NAME}_slices.png"
            shutil.copy2(slices_raw, dst)
            slices_repo = str(dst.relative_to(REPO_ROOT))

    verdict = determine_rules_verdict(analysis)
    end_time_s = float(CASE_SPEC["end_time_s"])
    out: dict[str, Any] = {
        "authorship": "LLM-built (R26/A127), not expert-reviewed",
        "item": "M1-036",
        "stage": "stage2b_op11_1mm",
        "git_head": git_head_sha(),
        "raw_dir": str(raw_dir),
        "case": {
            "name": CASE_NAME,
            **CASE_SPEC,
            "c0_m_s": round(c0_m_s, 6),
            "v_tip1_m_s": round(v_tip1, 6),
            "aborted": aborted_leg is not None,
            "aborted_error": aborted_leg.get("error") if aborted_leg else None,
            "total_wall_s": round(total_wall_s, 3),
            "total_solver_s": round(total_solver_s, 3),
            "gpu_h_per_sim_s_wall": round((total_wall_s / 3600.0) / end_time_s, 6) if all_legs_ok else None,
            "gpu_h_per_sim_s_solver": round((total_solver_s / 3600.0) / end_time_s, 6) if all_legs_ok else None,
            "peak_speed_m_s": round(peak_speed_m_s, 6),
            "peak_speed_over_v_tip1": round(peak_speed_m_s / v_tip1, 6),
            "peak_mach": round(peak_speed_m_s / c0_m_s, 6),
            "peak_vram_mib": round(peak_vram_mib, 3),
            "legs": leg_metas,
            "guard_breakdown": guard_breakdown,
            "analysis": analysis,
            "rules_s5_verdict": verdict,
            "slices_repo": slices_repo,
        },
        "raw_manifest": build_raw_manifest(raw_dir),
    }
    (HERE / "result.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {HERE / 'result.json'} (verdict={verdict}, {len(out['raw_manifest'])} raw files)",
        flush=True,
    )
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Run M1-036 Stage 2b op11_1mm on RTX A2000.")
    p.add_argument("--leg", choices=list(LEG_ORDER), help="Run a single resumable leg.")
    p.add_argument("--analyse-only", action="store_true", help="Run frozen analyse.py and write result.json.")
    p.add_argument("--raw-dir", type=pathlib.Path, default=DEFAULT_RAW_DIR)
    p.add_argument("--device", type=int, default=0)
    p.add_argument("--gq-lease", type=str, default=None)
    args = p.parse_args()

    if not args.leg and not args.analyse_only:
        p.error("Specify --leg {leg1,leg2,record} or --analyse-only")

    if args.leg:
        run_leg(args.leg, raw_dir=args.raw_dir, device=args.device, gq_lease=args.gq_lease)
    if args.analyse_only:
        analyse_and_write_result(args.raw_dir)


if __name__ == "__main__":
    main()
