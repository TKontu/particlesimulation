#!/usr/bin/env python3
"""Run M1-036 Stage 3 High-Speed Extension (`OP-12`, 2.0 / 1.5 / 1.0 mm) on RTX A2000.

LLM-built (R26/A130), not expert-reviewed.
Supports:
  - `--preflight`: generate case JSONs and run CPU `--init-only` preflight for
    `op12_2mm`, `op12_15mm`, and `op12_1mm`.
  - `--case <name> --leg {all,leg1,leg2,record}`: run resumable GPU legs with
    RTX A2000 `nvidia-smi` telemetry before/after each leg, watch-state conversion
    (`state_000/001/002.bin`), leg-1 safety gate (`--check-leg1-health`), and
    frozen `validation/runs/M1-036/analyse.py --op OP-12 --render-slices`.
  - `--summarize-only`: analyse all present cases, enforce Stage 3a health gate
    reporting, copy 6-panel PNGs, and write `result.json` with a complete
    verified SHA-256 manifest of all raw files under
    `/work/particlesimulation-data/validation/runs/M1-036/stage3_op12/`.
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
DEFAULT_RAW_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-036/stage3_op12")
BUILD_CASE = REPO_ROOT / "validation/data/fzg_cpt/build_case.py"
ANALYSE_PY = REPO_ROOT / "validation/runs/M1-036/analyse.py"
JUDGES_PY = REPO_ROOT / "validation/metrics/small_set/judges.py"
BINARY = REPO_ROOT / "target/release/particlesimulation"

CASES: dict[str, dict[str, Any]] = {
    "op12_2mm": {
        "op": "OP-12",
        "dp_mm": 2.0,
        "expected_fluid_count": 91440,
        "end_time_s": 0.5,
        "ramp_s": 0.05,
        "profile": "cuda-floor-030",
        "c0_mult": 2.5,
        "pinch_relief": True,
        "sample_every_steps": 200,
        "save_every": 0.05,
        "legs": (
            ("leg1", 0.10, "state_000.bin"),
            ("leg2", 0.30, "state_001.bin"),
            ("record", 0.50, "state_002.bin"),
        ),
        "copy_slices_as": "op12_2mm_slices.png",
    },
    "op12_15mm": {
        "op": "OP-12",
        "dp_mm": 1.5,
        "expected_fluid_count": 216300,
        "end_time_s": 0.5,
        "ramp_s": 0.05,
        "profile": "cuda-floor-030",
        "c0_mult": 2.5,
        "pinch_relief": True,
        "sample_every_steps": 200,
        "save_every": 0.05,
        "legs": (
            ("leg1", 0.10, "state_000.bin"),
            ("leg2", 0.30, "state_001.bin"),
            ("record", 0.50, "state_002.bin"),
        ),
        "copy_slices_as": "op12_15mm_slices.png",
    },
    "op12_1mm": {
        "op": "OP-12",
        "dp_mm": 1.0,
        "expected_fluid_count": 747735,
        "end_time_s": 0.5,
        "ramp_s": 0.05,
        "profile": "cuda-floor-030",
        "c0_mult": 2.5,
        "pinch_relief": True,
        "sample_every_steps": 200,
        "save_every": 0.05,
        "legs": (
            ("leg1", 0.10, "state_000.bin"),
            ("leg2", 0.30, "state_001.bin"),
            ("record", 0.50, "state_002.bin"),
        ),
        "copy_slices_as": "op12_1mm_slices.png",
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


def ensure_case_json(name: str, spec: dict[str, Any], raw_dir: pathlib.Path) -> tuple[pathlib.Path, dict[str, Any]]:
    cases_dir = raw_dir / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    case_json = cases_dir / f"{name}.json"
    if not case_json.is_file():
        cmd = [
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
            spec["profile"],
            "--pinch-relief",
            "--c0-mult",
            f"{spec['c0_mult']:g}",
            "--sample-every-steps",
            str(spec["sample_every_steps"]),
            "--out",
            str(case_json),
        ]
        subprocess.run(cmd, check=True, cwd=REPO_ROOT)
    case_data = json.loads(case_json.read_text(encoding="utf-8"))
    return case_json, case_data


def _all_finite(obj: Any) -> bool:
    if isinstance(obj, (int, float)):
        return math.isfinite(float(obj))
    if isinstance(obj, (list, tuple)):
        return all(_all_finite(x) for x in obj)
    return False


def run_preflight(raw_dir: pathlib.Path) -> dict[str, Any]:
    pf_dir = raw_dir / "preflight"
    pf_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, Any] = {}
    all_ok = True

    for name, spec in CASES.items():
        case_json, case_data = ensure_case_json(name, spec, raw_dir)
        out_json = pf_dir / f"{name}_init.json"
        t0 = time.monotonic()
        subprocess.run(
            [str(BINARY), "run", str(case_json), "--init-only", "--out", str(out_json)],
            check=True,
            cwd=REPO_ROOT,
        )
        wall_s = time.monotonic() - t0
        init_rec = json.loads(out_json.read_text(encoding="utf-8"))
        scene = init_rec.get("scene", init_rec)

        fluid_count = int(scene.get("fluid_particles", scene.get("fluid_count", -1)))
        inside_bodies = int(scene.get("fluid_inside_bodies", -1))
        init_pass = bool(init_rec.get("pass", False))
        c0_m_s = float(case_data["scene"]["sound_speed_m_s"])
        rho = float(case_data["scene"]["density_kg_m3"])
        wcsph = case_data["scene"]["wcsph"]
        mu_pa_s = float(wcsph["viscosity_pa_s"])
        nu_m2_s = mu_pa_s / rho
        h_ratio = float(wcsph.get("h_ratio", 1.5))
        cfl_a = float(wcsph.get("cfl", 0.41))
        cfl_v = float(wcsph.get("viscous_cfl", 0.125))
        dp_m = float(spec["dp_mm"]) * 1e-3
        h_m = h_ratio * dp_m
        dt_acoustic_s = cfl_a * h_m / c0_m_s
        dt_viscous_s = cfl_v * h_m * h_m / nu_m2_s
        dt_s = min(dt_acoustic_s, dt_viscous_s)
        acoustic_limited = dt_acoustic_s < dt_viscous_s
        wall_pressure_non_negative = bool(
            init_rec.get("case", {}).get("wcsph", {}).get("wall_pressure_non_negative", False)
        )
        expected_fluid = int(spec["expected_fluid_count"])

        ok = (
            init_pass
            and fluid_count == expected_fluid
            and inside_bodies == 0
            and acoustic_limited
            and not wall_pressure_non_negative
        )
        all_ok = all_ok and ok
        results[name] = {
            "dp_mm": spec["dp_mm"],
            "c0_m_s": round(c0_m_s, 6),
            "wall_pressure_non_negative": wall_pressure_non_negative,
            "init_pass": init_pass,
            "fluid_count": fluid_count,
            "expected_fluid_count": expected_fluid,
            "fluid_inside_bodies": inside_bodies,
            "excluded_inside_bodies": int(scene.get("excluded_inside_bodies", 0)),
            "excluded_by_clearance": int(scene.get("excluded_by_clearance", 0)),
            "realised_mass_kg": round(float(scene.get("realised_mass_kg", 0.0)), 6),
            "dt_s": dt_s,
            "dt_acoustic_s": dt_acoustic_s,
            "dt_viscous_s": dt_viscous_s,
            "acoustic_limited": acoustic_limited,
            "wall_s": round(wall_s, 3),
            "pass": ok,
        }
        print(
            f"[preflight/{name}] fluid={fluid_count} (exp {expected_fluid}) "
            f"inside_bodies={inside_bodies} c0={c0_m_s:.2f} m/s "
            f"dt_a={dt_acoustic_s:.3e}s dt_v={dt_viscous_s:.3e}s "
            f"acoustic_limited={acoustic_limited} pass={ok}",
            flush=True,
        )

    out = {"all_pass": all_ok, "cases": results}
    (pf_dir / "preflight_summary.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    if not all_ok:
        raise RuntimeError(f"CPU --init-only preflight FAILED: {json.dumps(out, indent=2)}")
    return out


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
    end_t = float(rec.get("end_time_s") or case_data["scene"]["wcsph"]["end_time_s"])
    per_group: list[dict[str, Any]] = []
    sum_abs_lz = 0.0
    t_guard_gear_abs_sum = 0.0
    p_guard_gear_abs_sum = 0.0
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
            t_guard_gear_abs_sum += abs(t_guard_nm)
            p_guard_gear_abs_sum += abs(p_guard_w)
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
    actual_power_ratio: float | None = None
    guard_impulse_ratio_upper: float | None = None
    if analysis:
        torques = analysis.get("torque_nm") or {}
        t1 = (torques.get("pinion") or {}).get("mean")
        t2 = (torques.get("wheel") or {}).get("mean")
        p_tot = (analysis.get("power_w") or {}).get("total")
        if t1 is not None and t2 is not None and end_t > 0.0:
            torque_impulse_ref = (abs(float(t1)) + abs(float(t2))) * end_t
            if torque_impulse_ref > 0.0:
                actual_axial_ratio = sum_abs_lz / torque_impulse_ref
        if p_tot is not None and float(p_tot) > 0.0:
            actual_power_ratio = p_guard_gear_abs_sum / float(p_tot)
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
        "actual_guard_power_ratio": round(actual_power_ratio, 6) if actual_power_ratio is not None else None,
        "guard_impulse_ratio_upper_bound": round(guard_impulse_ratio_upper, 6) if guard_impulse_ratio_upper is not None else None,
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
    name: str,
    spec: dict[str, Any],
    leg_idx: int,
    *,
    raw_dir: pathlib.Path,
    device: int,
    judges_mod: Any,
    gq_lease: str | None = None,
    check_leg1_health: bool = False,
) -> dict[str, Any]:
    case_json, case_data = ensure_case_json(name, spec, raw_dir)
    run_dir = raw_dir / name
    run_dir.mkdir(parents=True, exist_ok=True)

    c0_m_s = float(case_data["scene"]["sound_speed_m_s"])
    omega1 = abs(float(case_data["scene"]["bodies"][0]["omega_rad_s"]))
    ra1 = 0.5 * float(case_data["scene"]["bodies"][0]["shape"]["involute_gear"]["tip_diameter_m"])
    v_tip1 = omega1 * ra1

    stem, end_t, watch_name = spec["legs"][leg_idx]
    out_json = run_dir / f"{stem}.json"

    prev_state: pathlib.Path | None = None
    if leg_idx > 0:
        prev_stem = spec["legs"][leg_idx - 1][0]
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
        f"{spec['save_every']:g}",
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
        "end_t": end_t,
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
        save_leg_meta(run_dir, stem, meta)
        print(f"[{name}/{stem}] FAILED rc={proc.returncode} wall={wall_s:.1f}s: {err}", flush=True)
        return meta

    rec = json.loads(out_json.read_text(encoding="utf-8"))["scene"]
    max_u = float(rec.get("max_speed_m_s", 0.0))
    vram = float(rec.get("performance", {}).get("peak_device_memory_mib", 0.0))
    solver_wall_s = float(rec.get("performance", {}).get("elapsed_s", wall_s))
    state_path = find_latest_state(run_dir, stem)
    watch_path = run_dir / watch_name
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
            "watch_file": watch_name,
        }
    )
    if leg_idx == 0:
        meta["leg1_safety_gate"] = check_leg1_safety_gate(out_json, c0_m_s)

    save_leg_meta(run_dir, stem, meta)
    print(
        f"[{name}/{stem}] t={end_t:.2f}s wall={wall_s:.1f}s "
        f"max_u={max_u:.2f} m/s ({max_u/v_tip1:.2f}x v_tip1, Ma={max_u/c0_m_s:.4f}) "
        f"vram={vram:.0f} MiB state={state_path.name} -> {watch_name}",
        flush=True,
    )
    if check_leg1_health and leg_idx == 0:
        gate = meta["leg1_safety_gate"]
        print(f"[{name}/leg1] safety_gate={gate}", flush=True)
        if not gate["pass"]:
            sys.exit(2)
    return meta


def analyse_and_summarize_case(name: str, spec: dict[str, Any], raw_dir: pathlib.Path) -> dict[str, Any]:
    case_json, case_data = ensure_case_json(name, spec, raw_dir)
    run_dir = raw_dir / name
    c0_m_s = float(case_data["scene"]["sound_speed_m_s"])
    omega1 = abs(float(case_data["scene"]["bodies"][0]["omega_rad_s"]))
    ra1 = 0.5 * float(case_data["scene"]["bodies"][0]["shape"]["involute_gear"]["tip_diameter_m"])
    v_tip1 = omega1 * ra1

    leg_logs: list[dict[str, Any]] = []
    aborted_error: str | None = None
    total_wall_s = 0.0
    peak_speed_m_s = 0.0
    peak_vram_mib = 0.0

    for stem, _end_t, _watch in spec["legs"]:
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

    completed_all = len(leg_logs) == len(spec["legs"]) and aborted_error is None
    total_solver_s = (
        float(leg_logs[-1].get("solver_elapsed_s", total_wall_s))
        if leg_logs and aborted_error is None
        else total_wall_s
    )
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
        guard_breakdown = extract_guard_breakdown(record_json, case_data, analysis)
        if spec.get("copy_slices_as") and slices_raw.is_file():
            dst = HERE / spec["copy_slices_as"]
            shutil.copy2(slices_raw, dst)
            slices_repo = str(dst.relative_to(REPO_ROOT))
    else:
        for stem, _end_t, _watch in reversed(spec["legs"]):
            cand = run_dir / f"{stem}.json"
            if cand.is_file():
                guard_breakdown = extract_guard_breakdown(cand, case_data, None)
                break

    end_time_s = float(spec["end_time_s"])
    summary = {
        "name": name,
        "op": spec["op"],
        "dp_mm": spec["dp_mm"],
        "expected_fluid_count": spec["expected_fluid_count"],
        "end_time_s": end_time_s,
        "ramp_s": spec["ramp_s"],
        "profile": spec["profile"],
        "c0_mult": spec["c0_mult"],
        "pinch_relief": spec["pinch_relief"],
        "sample_every_steps": spec["sample_every_steps"],
        "save_every_s": spec["save_every"],
        "c0_m_s": round(c0_m_s, 6),
        "v_tip1_m_s": round(v_tip1, 6),
        "completed": completed_all,
        "aborted": aborted_error is not None,
        "aborted_error": aborted_error,
        "total_wall_s": round(total_wall_s, 3),
        "total_solver_s": round(total_solver_s, 3),
        "gpu_h_per_sim_s_wall": round((total_wall_s / 3600.0) / end_time_s, 6) if completed_all else None,
        "gpu_h_per_sim_s_solver": round((total_solver_s / 3600.0) / end_time_s, 6) if completed_all else None,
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


def check_stage3a_gate(cases: dict[str, Any]) -> dict[str, Any]:
    details: dict[str, Any] = {}
    both_pass = True
    for req in ("op12_2mm", "op12_15mm"):
        c = cases.get(req)
        if not c or not c.get("completed") or c.get("aborted") or not c.get("analysis"):
            details[req] = {"pass": False, "reason": "missing_or_incomplete"}
            both_pass = False
            continue
        h = c["analysis"].get("health") or {}
        hp = bool(h.get("health_pass", False))
        g = h.get("guard") or {}
        housing_uses = None
        if c.get("guard_breakdown") and c["guard_breakdown"].get("per_group"):
            housing_uses = int(c["guard_breakdown"]["per_group"][0]["uses"])
        ok = hp and housing_uses == 0
        details[req] = {
            "pass": ok,
            "health_pass": hp,
            "housing_uses": housing_uses,
            "ever_put_back_share": g.get("ever_put_back_share"),
            "impulse_ratio_upper": g.get("impulse_ratio_upper"),
        }
        both_pass = both_pass and ok
    return {"pass": both_pass, "unlocks_op12_1mm": both_pass, "details": details}


def write_combined_result(raw_dir: pathlib.Path) -> dict[str, Any]:
    combined_cases: dict[str, Any] = {}
    for name in CASES:
        p_sum = raw_dir / name / "case_summary.json"
        if p_sum.is_file():
            combined_cases[name] = json.loads(p_sum.read_text(encoding="utf-8"))

    pf_path = raw_dir / "preflight" / "preflight_summary.json"
    preflight = json.loads(pf_path.read_text(encoding="utf-8")) if pf_path.is_file() else None
    stage3a_gate = check_stage3a_gate(combined_cases)

    out = {
        "authorship": "LLM-built (R26/A130), not expert-reviewed",
        "item": "M1-036",
        "stage": "stage3_op12",
        "git_head": git_head_sha(),
        "raw_dir": str(raw_dir),
        "preflight": preflight,
        "stage3a_gate": stage3a_gate,
        "cases": combined_cases,
        "raw_manifest": build_raw_manifest(raw_dir),
    }
    (HERE / "result.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(
        f"wrote {HERE / 'result.json'} "
        f"(cases={list(combined_cases.keys())}, stage3a_gate={stage3a_gate['pass']}, "
        f"{len(out['raw_manifest'])} raw files)",
        flush=True,
    )
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Run M1-036 Stage 3 OP-12 on RTX A2000.")
    p.add_argument("--preflight", action="store_true", help="Run CPU --init-only preflight for all 3 OP-12 spacings.")
    p.add_argument("--case", choices=list(CASES.keys()), help="Single case to execute")
    p.add_argument("--leg", choices=["all", "leg1", "leg2", "record"], default="all", help="Which leg(s) to run")
    p.add_argument("--check-leg1-health", action="store_true", help="Exit non-zero if leg1 safety gate fails")
    p.add_argument("--analyse-case", choices=list(CASES.keys()), help="Run analyse.py + case_summary.json for one case")
    p.add_argument("--summarize-only", action="store_true", help="Analyse all present cases and write combined result.json")
    p.add_argument("--raw-dir", type=pathlib.Path, default=DEFAULT_RAW_DIR)
    p.add_argument("--device", type=int, default=0)
    p.add_argument("--gq-lease", type=str, default=None)
    args = p.parse_args()

    if not any((args.preflight, args.case, args.analyse_case, args.summarize_only)):
        p.error("Specify --preflight, --case, --analyse-case, or --summarize-only")

    if args.preflight:
        run_preflight(args.raw_dir)

    if args.case:
        judges_mod = load_judges()
        spec = CASES[args.case]
        leg_names = [l[0] for l in spec["legs"]]
        if args.leg == "all":
            for idx in range(len(spec["legs"])):
                meta = run_leg(
                    args.case,
                    spec,
                    idx,
                    raw_dir=args.raw_dir,
                    device=args.device,
                    judges_mod=judges_mod,
                    gq_lease=args.gq_lease,
                    check_leg1_health=args.check_leg1_health,
                )
                if int(meta.get("returncode", -1)) != 0:
                    break
            analyse_and_summarize_case(args.case, spec, args.raw_dir)
        else:
            idx = leg_names.index(args.leg)
            run_leg(
                args.case,
                spec,
                idx,
                raw_dir=args.raw_dir,
                device=args.device,
                judges_mod=judges_mod,
                gq_lease=args.gq_lease,
                check_leg1_health=args.check_leg1_health,
            )
            if idx == len(spec["legs"]) - 1:
                analyse_and_summarize_case(args.case, spec, args.raw_dir)

    if args.analyse_case:
        analyse_and_summarize_case(args.analyse_case, CASES[args.analyse_case], args.raw_dir)

    if args.summarize_only:
        for name, spec in CASES.items():
            if (args.raw_dir / name).is_dir():
                analyse_and_summarize_case(name, spec, args.raw_dir)
        write_combined_result(args.raw_dir)


if __name__ == "__main__":
    main()
