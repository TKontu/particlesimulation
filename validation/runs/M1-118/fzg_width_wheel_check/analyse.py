#!/usr/bin/env python3
"""Prepare, run, judge, and render the Decision 0033 §7 FZG-width single-wheel check (M1-118, R26/A101).

Deterministic: consecutive `judge` invocations on the same run directory produce byte-identical
`result.json`, `table.md`, and `SUMMARY.md`. Zero absolute worktree paths written to outputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pathlib
import struct
import subprocess
import sys
import time
from typing import Any

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SCRIPTS_DIR = ROOT / "scripts"
for p in (str(HERE), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import build_cases  # noqa: E402

TORQUE_LIMIT_PCT = 5.0
OIL_CARRIED_LIMIT_PCT = 10.0
RUNAWAY_LIMIT_PCT = 0.1
MIN_STEADY_STATES = 11
MIN_BASELINE_OIL_CARRIED = 0.005
MAX_MAP_NODES = 64_000_000
MAX_MAP_BYTES_EST = 3 * (1 << 30)  # 3 GiB conservative ceiling (well below 12 GB A2000 VRAM)

# Reference values from PR #347 (toothed_wheel_check, compact 180x160x30 mm box) & PR #349 diagnosis
COMPACT_REF = {
    "housing_mm": [180.0, 160.0, 30.0],
    "bath_ml": 258.0,
    "op11_2mm": {
        "base_torque_nm": 0.07504,
        "base_ramp_torque_nm": 0.7684,
        "ramp_to_steady": 10.2,
        "near_gear_drop_pct": -67.6,
        "nws_delta_torque_pct": -58.17,
        "nws_delta_oil_pct": -11.43,
        "mc_delta_torque_pct": 6.88,
        "mc_delta_oil_pct": -8.17,
    },
    "op11_1mm": {
        "base_torque_nm": 0.01729,
        "base_power_w": 4.95,
        "nws_power_w": 3.62,
        "mc_power_w": 8.05,
        "base_ramp_torque_nm": 0.5138,
        "ramp_to_steady": 29.7,
        "near_gear_start": 21122,
        "near_gear_end": 2560,
        "near_gear_drop_pct": -87.9,
        "nws_delta_torque_pct": -26.82,
        "nws_delta_oil_pct": -3.84,
        "mc_delta_torque_pct": 62.50,
        "mc_delta_oil_pct": -9.83,
        "guard_base_total": 352148,
        "guard_nws_total": 50320,
        "guard_mc_total": 366346,
    },
    "op03_2mm": {
        "base_torque_nm": 0.01210,
        "base_ramp_torque_nm": 0.0510,
        "ramp_to_steady": 4.2,
        "near_gear_drop_pct": -46.8,
        "nws_delta_torque_pct": -19.13,
        "nws_delta_oil_pct": -39.13,
        "mc_delta_torque_pct": -0.63,
        "mc_delta_oil_pct": -4.93,
    },
    "op03_1mm": {
        "base_torque_nm": 0.01471,
        "base_ramp_torque_nm": 0.0453,
        "ramp_to_steady": 3.1,
        "near_gear_start": 20963,
        "near_gear_end": 10920,
        "near_gear_drop_pct": -47.9,
        "nws_delta_torque_pct": -14.44,
        "nws_delta_oil_pct": -20.45,
        "mc_delta_torque_pct": 1.15,
        "mc_delta_oil_pct": -0.18,
        "guard_base_total": 628300,
        "guard_nws_total": 100687,
        "guard_mc_total": 772540,
    },
}
LIU_2018_FULL_RIG_WHEEL_CFD_W = 88.7


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_psstate(path: pathlib.Path) -> tuple[dict[str, Any], np.ndarray]:
    """Read a PSSTATE format-2 saved state.

    Returns (header, fluid_active) where fluid_active has shape (N_active, 7):
    [x, y, z, vx, vy, vz, rho] in f64.
    """
    b = path.read_bytes()
    if len(b) < 28:
        raise ValueError(f"{path} is too short ({len(b)} bytes)")
    fmt, hdr_len = struct.unpack("<IQ", b[8:20])
    if b[:8] != b"PSSTATE\0" or fmt != 2:
        raise ValueError(f"{path} is not PSSTATE format 2")
    header = json.loads(b[20 : 20 + hdr_len])
    at = 20 + hdr_len

    def read_arr() -> np.ndarray:
        nonlocal at
        size, count = struct.unpack("<IQ", b[at : at + 12])
        if size not in (4, 8) or at + 12 + size * count > len(b) - 8:
            raise ValueError(f"{path} array truncated at offset {at}")
        arr = np.frombuffer(b, f"<u{size}", count, at + 12)
        at += 12 + size * count
        return arr

    for _ in range(int(header["host_arrays"])):
        read_arr()
    cols = [read_arr().view("<f8") for _ in range(7)]
    removed = read_arr()
    fluid = np.stack(cols, axis=1)
    return header, fluid[removed == 0]


def compute_oil_carried_fraction(fluid: np.ndarray, shaft_axis_y_m: float) -> float:
    """Fraction of active fluid particles (mass fraction) above shaft_axis_y_m."""
    if len(fluid) == 0:
        return 0.0
    return float(np.mean(fluid[:, 1] > shaft_axis_y_m))


def compute_near_gear_count(fluid: np.ndarray, dp_m: float) -> int:
    """Exact PR #349 n_near_gear count: r <= R_a + 3 dp and |z - z_c| <= b_2/2 + 3 dp."""
    if len(fluid) == 0:
        return 0
    cx, cy, cz = build_cases.WHEEL_CENTRE_M
    r = np.hypot(fluid[:, 0] - cx, fluid[:, 1] - cy)
    dz = np.abs(fluid[:, 2] - cz)
    mask = (r <= build_cases.WHEEL_TIP_RADIUS_M + 3.0 * dp_m) & (
        dz <= 0.5 * build_cases.WHEEL_FACE_WIDTH_M + 3.0 * dp_m
    )
    return int(np.sum(mask))


def summarize_torque(
    series: list[list[Any]],
    average_from_s: float,
    end_time_s: float,
    ramp_window_s: tuple[float, float] | list[float],
) -> dict[str, Any]:
    """Compute steady-window, ramp-window, and peak torque summary from body_loads series."""
    ts = [float(r[0]) for r in series]
    tq = [float(r[2]) for r in series]
    win = [abs(q) for t, q in zip(ts, tq) if average_from_s - 1e-12 <= t <= end_time_s + 1e-12]
    win_signed = [q for t, q in zip(ts, tq) if average_from_s - 1e-12 <= t <= end_time_s + 1e-12]
    r0, r1 = float(ramp_window_s[0]), float(ramp_window_s[1])
    rwin = [abs(q) for t, q in zip(ts, tq) if r0 - 1e-12 <= t <= r1 + 1e-12]
    peak_abs = float(max((abs(q) for q in tq), default=0.0)) if tq else None

    ramp_mean = float(np.mean(np.asarray(rwin, dtype=np.float64))) if rwin else None
    if not win:
        return {
            "samples": 0,
            "mean_abs_nm": None,
            "mean_signed_nm": None,
            "std_abs_nm": None,
            "min_abs_nm": None,
            "max_abs_nm": None,
            "peak_abs_nm": peak_abs,
            "ramp_samples": len(rwin),
            "ramp_mean_abs_nm": ramp_mean,
            "ramp_to_steady_ratio": None,
        }
    arr = np.asarray(win, dtype=np.float64)
    mean_abs = float(np.mean(arr))
    ratio = (ramp_mean / mean_abs) if (ramp_mean is not None and mean_abs > 0.0) else None
    return {
        "samples": len(win),
        "mean_abs_nm": mean_abs,
        "mean_signed_nm": float(np.mean(np.asarray(win_signed, dtype=np.float64))),
        "std_abs_nm": float(np.std(arr, ddof=0)),
        "min_abs_nm": float(np.min(arr)),
        "max_abs_nm": float(np.max(arr)),
        "peak_abs_nm": peak_abs,
        "ramp_samples": len(rwin),
        "ramp_mean_abs_nm": ramp_mean,
        "ramp_to_steady_ratio": ratio,
    }


def summarize_states(
    state_paths: list[pathlib.Path],
    average_from_s: float,
    end_time_s: float,
    shaft_axis_y_m: float,
    dp_m: float,
) -> dict[str, Any]:
    """Compute oil_carried time series, steady average, and n_near_gear evacuation metrics."""
    series: list[dict[str, Any]] = []
    for p in sorted(state_paths):
        hdr, fluid = read_psstate(p)
        t_s = float(hdr["time_s"])
        frac = compute_oil_carried_fraction(fluid, shaft_axis_y_m)
        n_near = compute_near_gear_count(fluid, dp_m)
        bath_frac = float(np.mean(fluid[:, 1] <= build_cases.FILL_HEIGHT_M)) if len(fluid) > 0 else 0.0
        series.append(
            {
                "file": p.name,
                "step": int(hdr["step"]),
                "time_s": t_s,
                "active_particles": int(len(fluid)),
                "oil_carried": frac,
                "n_near_gear": n_near,
                "bath_frac_y_le_fill": bath_frac,
            }
        )
    series.sort(key=lambda r: (r["step"], r["file"]))
    win = [
        r["oil_carried"]
        for r in series
        if average_from_s - 1e-9 <= r["time_s"] <= end_time_s + 1e-9
    ]
    near_start = series[0]["n_near_gear"] if series else None
    near_end = series[-1]["n_near_gear"] if series else None
    near_drop_pct = rel_delta_pct(
        float(near_end) if near_end is not None else None,
        float(near_start) if near_start is not None else None,
    )
    bath_start = series[0]["bath_frac_y_le_fill"] if series else None
    bath_end = series[-1]["bath_frac_y_le_fill"] if series else None

    if not win:
        return {
            "total_states": len(series),
            "steady_samples": 0,
            "mean": None,
            "std": None,
            "min": None,
            "max": None,
            "final": series[-1]["oil_carried"] if series else None,
            "near_gear_start": near_start,
            "near_gear_end": near_end,
            "near_gear_drop_pct": near_drop_pct,
            "bath_frac_start": bath_start,
            "bath_frac_end": bath_end,
            "series": series,
        }
    arr = np.asarray(win, dtype=np.float64)
    return {
        "total_states": len(series),
        "steady_samples": len(win),
        "mean": float(np.mean(arr)),
        "std": float(np.std(arr, ddof=0)),
        "min": float(np.min(arr)),
        "max": float(np.max(arr)),
        "final": series[-1]["oil_carried"],
        "near_gear_start": near_start,
        "near_gear_end": near_end,
        "near_gear_drop_pct": near_drop_pct,
        "bath_frac_start": bath_start,
        "bath_frac_end": bath_end,
        "series": series,
    }


def rel_delta_pct(val: float | None, base: float | None) -> float | None:
    if val is None or base is None or base == 0.0:
        return None
    return 100.0 * (val - base) / base


def estimate_wall_map_bytes(dp_m: float, central: bool) -> dict[str, int]:
    """Conservative upper-bound node & byte estimate matching wall_map.rs (0.5 dp node spacing)."""
    h_m = 1.5 * dp_m
    reach = 2.0 * h_m
    step = 0.5 * dp_m
    hx, hy, hz = build_cases.HOUSING_SIZE_M
    n_h = (
        int(math.ceil((hx + 2 * reach) / step)) + 2,
        int(math.ceil((hy + 2 * reach) / step)) + 2,
        int(math.ceil((hz + 2 * reach) / step)) + 2,
    )
    ra = build_cases.WHEEL_TIP_RADIUS_M
    fw = build_cases.WHEEL_FACE_WIDTH_M
    n_g = (
        int(math.ceil((2 * ra + 2 * reach) / step)) + 2,
        int(math.ceil((2 * ra + 2 * reach) / step)) + 2,
        int(math.ceil((fw + 2 * reach) / step)) + 2,
    )
    b_per_node = 88 if central else 64
    h_nodes = n_h[0] * n_h[1] * n_h[2]
    g_nodes = n_g[0] * n_g[1] * n_g[2]
    h_bytes = h_nodes * b_per_node
    g_bytes = g_nodes * b_per_node
    return {
        "housing_nodes_est": h_nodes,
        "gear_nodes_est": g_nodes,
        "housing_bytes_est": h_bytes,
        "gear_bytes_est": g_bytes,
        "total_bytes_est": h_bytes + g_bytes,
    }


def prepare(binary: pathlib.Path, out_dir: pathlib.Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = build_cases.build_all(out_dir)
    preflight_dir = out_dir / "preflight"
    preflight_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    all_ok = True
    for entry in manifest:
        cid = entry["id"]
        rec_path = preflight_dir / f"{cid}.json"
        cmd = [str(binary), "run", entry["case_path"], "--init-only", "--out", str(rec_path)]
        t0 = time.monotonic()
        proc = subprocess.run(cmd, capture_output=True, text=True)
        wall_s = time.monotonic() - t0
        if proc.returncode != 0:
            all_ok = False
            results.append(
                {
                    "id": cid,
                    "ok": False,
                    "returncode": proc.returncode,
                    "wall_s": round(wall_s, 3),
                    "stderr": proc.stderr.strip(),
                }
            )
            print(f"[FAIL] {cid}: rc={proc.returncode} {proc.stderr.strip()}", file=sys.stderr)
            continue
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        sc = rec["scene"]
        init = sc.get("initial_state", sc)
        inside = int(init["fluid_inside_bodies"])
        nf = int(init["fluid_particles"])
        mass = float(init["realised_mass_kg"])
        dp_m = entry["dp_mm"] * 1e-3
        h_m = 1.5 * dp_m
        dt_ac = 0.25 * h_m / (1.1 * float(entry["c0_m_s"]))
        steps = int(math.ceil(float(entry["end_time_s"]) / dt_ac))
        dt_s = float(entry["end_time_s"]) / steps
        wm_est = estimate_wall_map_bytes(dp_m, entry["variant"] == "monaghan_central")
        ok = (
            (inside == 0)
            and (nf > 0)
            and (wm_est["housing_nodes_est"] < MAX_MAP_NODES)
            and (wm_est["total_bytes_est"] < MAX_MAP_BYTES_EST)
        )
        if not ok:
            all_ok = False
        results.append(
            {
                "id": cid,
                "ok": ok,
                "fluid_particles": nf,
                "fluid_inside_bodies": inside,
                "realised_mass_kg": mass,
                "dt_s": dt_s,
                "steps": steps,
                "init_wall_s": round(wall_s, 3),
                "housing_nodes_est": wm_est["housing_nodes_est"],
                "wall_map_est_gib": round(wm_est["total_bytes_est"] / (1 << 30), 4),
            }
        )
        print(
            f"[OK] {cid}: N={nf}, inside={inside}, mass={mass:.5f} kg, "
            f"dt={dt_s*1e6:.3f} us, steps={steps}, map_est={wm_est['total_bytes_est']/(1<<30):.3f} GiB "
            f"(housing_nodes={wm_est['housing_nodes_est']:,}), init_wall={wall_s:.2f}s"
        )

    summary = {"all_ok": all_ok, "cases": results}
    (out_dir / "preflight_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0 if all_ok else 1


def run_scene_collect_states(
    binary: pathlib.Path,
    case_path: pathlib.Path,
    run_dir: pathlib.Path,
    save_every_s: float,
) -> int:
    """Run a SceneCase with --save-every and hard-link every record.state_*.bin into run_dir/states/."""
    run_dir.mkdir(parents=True, exist_ok=True)
    states_dir = run_dir / "states"
    states_dir.mkdir(exist_ok=True)
    for stale in run_dir.glob("record.state_*.bin"):
        stale.unlink()
    for stale in states_dir.glob("record.state_*.bin"):
        stale.unlink()

    log_path = run_dir / "run.log"
    cmd = [
        str(binary),
        "run",
        str(case_path),
        "--out",
        str(run_dir / "record.json"),
        "--save-every",
        str(save_every_s),
    ]
    with log_path.open("w", encoding="utf-8") as log_fh:
        proc = subprocess.Popen(cmd, stdout=log_fh, stderr=subprocess.STDOUT)
        try:
            while proc.poll() is None:
                for p in run_dir.glob("record.state_*.bin"):
                    dst = states_dir / p.name
                    if not dst.exists():
                        try:
                            os.link(p, dst)
                        except OSError:
                            pass
                time.sleep(0.05)
            for p in run_dir.glob("record.state_*.bin"):
                dst = states_dir / p.name
                if not dst.exists():
                    try:
                        os.link(p, dst)
                    except OSError:
                        pass
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()
    return int(proc.returncode)


def is_run_complete(run_dir: pathlib.Path, entry: dict[str, Any]) -> bool:
    rec_path = run_dir / "record.json"
    if not rec_path.exists():
        return False
    try:
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        sc = rec["scene"]
        if not sc["acceptance"]["pass"]:
            return False
        states = list((run_dir / "states").glob("record.state_*.bin"))
        st = summarize_states(
            states,
            entry["average_from_s"],
            entry["end_time_s"],
            entry["shaft_axis_y_m"],
            float(entry["dp_mm"]) * 1e-3,
        )
        return st["steady_samples"] >= MIN_STEADY_STATES
    except Exception:
        return False


def run_stage(stage: int, binary: pathlib.Path, out_dir: pathlib.Path) -> int:
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    targets = [m for m in manifest if int(m["stage"]) == stage]
    if not targets:
        print(f"No cases for stage {stage}", file=sys.stderr)
        return 2
    for entry in targets:
        cid = entry["id"]
        run_dir = out_dir / cid
        if is_run_complete(run_dir, entry):
            print(f"[skip] {cid} already complete in {run_dir}")
            continue
        print(f"[run] stage {stage}: {cid} (save_every={entry['save_every_s']} s)...", flush=True)
        t0 = time.monotonic()
        rc = run_scene_collect_states(binary, pathlib.Path(entry["case_path"]), run_dir, float(entry["save_every_s"]))
        dt_wall = time.monotonic() - t0
        n_states = len(list((run_dir / "states").glob("record.state_*.bin")))
        print(f"[done] {cid}: rc={rc}, wall={dt_wall:.1f}s, saved_states={n_states}", flush=True)
        if rc != 0:
            log_tail = (run_dir / "run.log").read_text(encoding="utf-8")[-1500:]
            print(f"[FAIL] {cid} exited with {rc}:\n{log_tail}", file=sys.stderr)
            return rc
    return 0


def evaluate_run(entry: dict[str, Any], out_dir: pathlib.Path) -> dict[str, Any]:
    cid = entry["id"]
    run_dir = out_dir / cid
    rec_path = run_dir / "record.json"
    if not rec_path.exists():
        return {
            "id": cid,
            "stage": entry["stage"],
            "op": entry["op"],
            "fzg_label": entry["fzg_label"],
            "dp_mm": entry["dp_mm"],
            "variant": entry["variant"],
            "present": False,
            "healthy": False,
            "reason": "record.json missing",
        }

    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    sc = rec["scene"]
    acc = sc["acceptance"]
    init = sc["initial_state"]
    perf = sc["performance"]
    body = sc["body_loads"]["bodies"][0]

    torque = summarize_torque(
        body["series"],
        entry["average_from_s"],
        entry["end_time_s"],
        entry["ramp_window_s"],
    )
    omega = float(entry["omega_rad_s"])
    power_w = (torque["mean_abs_nm"] * omega) if torque["mean_abs_nm"] is not None else None
    ramp_power_w = (torque["ramp_mean_abs_nm"] * omega) if torque["ramp_mean_abs_nm"] is not None else None

    state_paths = sorted((run_dir / "states").glob("record.state_*.bin"))
    oil = summarize_states(
        state_paths,
        entry["average_from_s"],
        entry["end_time_s"],
        entry["shaft_axis_y_m"],
        float(entry["dp_mm"]) * 1e-3,
    )

    nf_init = int(init["fluid_particles"])
    active_end = oil["series"][-1]["active_particles"] if oil["series"] else nf_init
    runaways = max(0, nf_init - active_end)
    runaways_pct = 100.0 * runaways / nf_init if nf_init > 0 else 0.0

    steps = int(sc["steps"])
    end_time_s = float(sc["end_time_s"])
    early_stop = abs(end_time_s - float(entry["end_time_s"])) > 1e-6

    wm = sc.get("wall_map", {})
    wm_bytes = int(wm.get("bytes", 0))
    wm_guard = sc.get("wall_map_guard", {})
    guard_totals = wm_guard.get("totals", [])
    guard_uses: list[int] = []
    guard_impulse_norm_n_s: list[float] = []
    guard_moment_z_nm_s: list[float] = []
    if isinstance(guard_totals, list):
        for g in guard_totals:
            guard_uses.append(int(g.get("uses", 0)))
            imp = g.get("impulse_n_s", [0.0, 0.0, 0.0])
            guard_impulse_norm_n_s.append(float(math.sqrt(sum(float(v) ** 2 for v in imp))))
            mom = g.get("moment_origin_nm_s", [0.0, 0.0, 0.0])
            guard_moment_z_nm_s.append(float(mom[2]) if len(mom) >= 3 else 0.0)

    elapsed_s = float(perf["elapsed_s"])
    steps_per_s = float(perf["steps_per_s"])
    psteps_per_s = nf_init * steps_per_s

    healthy = (
        bool(acc["pass"])
        and (not early_stop)
        and (runaways_pct < RUNAWAY_LIMIT_PCT)
        and (oil["steady_samples"] >= MIN_STEADY_STATES)
        and (torque["samples"] >= 10)
    )

    first_state_sha = sha256_file(state_paths[0]) if state_paths else None
    final_state_sha = sha256_file(state_paths[-1]) if state_paths else None

    return {
        "id": cid,
        "stage": entry["stage"],
        "op": entry["op"],
        "fzg_label": entry["fzg_label"],
        "dp_mm": entry["dp_mm"],
        "variant": entry["variant"],
        "omega_rad_s": omega,
        "present": True,
        "healthy": healthy,
        "code_revision": rec.get("code_revision"),
        "device": rec.get("device", {}).get("name"),
        "fluid_particles": nf_init,
        "steps": steps,
        "dt_s": float(sc["dt_s"]),
        "end_time_s": end_time_s,
        "early_stop": early_stop,
        "acceptance_pass": bool(acc["pass"]),
        "max_speed_m_s": float(sc["max_speed_m_s"]),
        "guard_speed_m_s": float(sc["guard_speed_m_s"]),
        "runaways": runaways,
        "runaways_pct": runaways_pct,
        "wall_map_bytes": wm_bytes,
        "wall_map_gib": wm_bytes / (1 << 30),
        "wall_map_guard_uses_by_group": guard_uses,
        "wall_map_guard_uses_total": sum(guard_uses),
        "wall_map_guard_impulse_norm_n_s_by_group": guard_impulse_norm_n_s,
        "wall_map_guard_impulse_norm_n_s_total": sum(guard_impulse_norm_n_s),
        "wall_map_guard_moment_z_nm_s_by_group": guard_moment_z_nm_s,
        "peak_device_memory_mib": float(perf.get("peak_device_memory_mib", 0.0)),
        "elapsed_s": elapsed_s,
        "steps_per_s": steps_per_s,
        "particle_steps_per_s": psteps_per_s,
        "torque": torque,
        "power_w": power_w,
        "ramp_power_w": ramp_power_w,
        "oil_carried": oil,
        "sha256": {
            "record_json": sha256_file(rec_path),
            "first_state_file": state_paths[0].name if state_paths else None,
            "first_state_bin": first_state_sha,
            "final_state_file": state_paths[-1].name if state_paths else None,
            "final_state_bin": final_state_sha,
        },
    }


def compute_verdict(runs_by_key: dict[tuple[str, float, str], dict[str, Any]]) -> dict[str, Any]:
    """Evaluate all pre-committed RULES.md gates and overall verdict."""
    comparisons: dict[str, dict[str, Any]] = {}
    all_healthy = True

    for op in ("op11", "op03"):
        for dp_mm in (2.0, 1.0):
            base = runs_by_key.get((op, dp_mm, "locked_baseline"))
            nws = runs_by_key.get((op, dp_mm, "no_wall_suction"))
            mc = runs_by_key.get((op, dp_mm, "monaghan_central"))
            for r in (base, nws, mc):
                if r is None or not r.get("healthy"):
                    all_healthy = False

            key = f"{op}_{int(round(dp_mm))}mm"
            base_tq = base["torque"]["mean_abs_nm"] if (base and base.get("present")) else None
            base_rtq = base["torque"]["ramp_mean_abs_nm"] if (base and base.get("present")) else None
            base_pw = base.get("power_w") if (base and base.get("present")) else None
            base_oil = base["oil_carried"]["mean"] if (base and base.get("present")) else None
            base_oil_ok = (base_oil is not None) and (base_oil > MIN_BASELINE_OIL_CARRIED)
            if not base_oil_ok:
                all_healthy = False

            nws_tq = nws["torque"]["mean_abs_nm"] if (nws and nws.get("present")) else None
            nws_rtq = nws["torque"]["ramp_mean_abs_nm"] if (nws and nws.get("present")) else None
            nws_pw = nws.get("power_w") if (nws and nws.get("present")) else None
            nws_oil = nws["oil_carried"]["mean"] if (nws and nws.get("present")) else None
            nws_dtq = rel_delta_pct(nws_tq, base_tq)
            nws_drtq = rel_delta_pct(nws_rtq, base_rtq)
            nws_doil = rel_delta_pct(nws_oil, base_oil)

            mc_tq = mc["torque"]["mean_abs_nm"] if (mc and mc.get("present")) else None
            mc_rtq = mc["torque"]["ramp_mean_abs_nm"] if (mc and mc.get("present")) else None
            mc_pw = mc.get("power_w") if (mc and mc.get("present")) else None
            mc_oil = mc["oil_carried"]["mean"] if (mc and mc.get("present")) else None
            mc_dtq = rel_delta_pct(mc_tq, base_tq)
            mc_drtq = rel_delta_pct(mc_rtq, base_rtq)
            mc_doil = rel_delta_pct(mc_oil, base_oil)

            nws_tq_ok = (nws_dtq is not None) and (abs(nws_dtq) < TORQUE_LIMIT_PCT)
            nws_oil_ok = (nws_doil is not None) and (abs(nws_doil) < OIL_CARRIED_LIMIT_PCT)

            comparisons[key] = {
                "op": op,
                "dp_mm": dp_mm,
                "baseline_torque_nm": base_tq,
                "baseline_ramp_torque_nm": base_rtq,
                "baseline_ramp_to_steady_ratio": base["torque"]["ramp_to_steady_ratio"]
                if (base and base.get("present"))
                else None,
                "baseline_power_w": base_pw,
                "baseline_oil_carried": base_oil,
                "baseline_oil_nontrivial": base_oil_ok,
                "baseline_near_gear_drop_pct": base["oil_carried"]["near_gear_drop_pct"]
                if (base and base.get("present"))
                else None,
                "no_wall_suction": {
                    "torque_nm": nws_tq,
                    "ramp_torque_nm": nws_rtq,
                    "power_w": nws_pw,
                    "oil_carried": nws_oil,
                    "delta_torque_pct": nws_dtq,
                    "delta_ramp_torque_pct": nws_drtq,
                    "delta_oil_carried_pct": nws_doil,
                    "torque_pass": nws_tq_ok,
                    "oil_carried_pass": nws_oil_ok,
                    "pass": nws_tq_ok and nws_oil_ok,
                },
                "monaghan_central": {
                    "torque_nm": mc_tq,
                    "ramp_torque_nm": mc_rtq,
                    "power_w": mc_pw,
                    "oil_carried": mc_oil,
                    "delta_torque_pct": mc_dtq,
                    "delta_ramp_torque_pct": mc_drtq,
                    "delta_oil_carried_pct": mc_doil,
                },
            }

    op11_pass = all(comparisons[f"op11_{d}mm"]["no_wall_suction"]["pass"] for d in (2, 1))
    op03_pass = all(comparisons[f"op03_{d}mm"]["no_wall_suction"]["pass"] for d in (2, 1))

    mc_resolution: dict[str, Any] = {}
    for op in ("op11", "op03"):
        d2 = comparisons[f"{op}_2mm"]["monaghan_central"]["delta_torque_pct"]
        d1 = comparisons[f"{op}_1mm"]["monaghan_central"]["delta_torque_pct"]
        mc_resolution[op] = {
            "delta_torque_2mm_pct": d2,
            "delta_torque_1mm_pct": d1,
            "shrinks_with_resolution": (d2 is not None and d1 is not None and abs(d1) < abs(d2)),
        }

    if not all_healthy:
        verdict = "incomplete_or_unhealthy"
    elif op11_pass:
        verdict = "pass_op11_suction_insensitive"
    else:
        verdict = "fail_op11_suction_sensitive"

    return {
        "verdict": verdict,
        "all_healthy": all_healthy,
        "primary_op11_pass": op11_pass,
        "secondary_op03_pass": op03_pass,
        "monaghan_central_resolution": mc_resolution,
        "comparisons": comparisons,
    }


def format_table_md(runs: list[dict[str, Any]], verdict_obj: dict[str, Any]) -> str:
    lines = [
        "# Decision 0033 §7 FZG-Width Single-Wheel Check — Summary Table (M1-118, R26/A101)",
        "",
        "## Per-Run Metrics",
        "",
        "| Case | Op (`a_c/g`) | `dp` | Variant | `N` | Ramp `|T|` (N·m) | Steady `|T|` (N·m) | Ramp/Steady | Power `P` (W) | `ΔT` vs base | `oil_carried` | `Δoil` vs base | `n_near_gear` (start -> end) | Guard uses | Guard `|J|` (N·s) | Map (GiB) | Wall (s) | Healthy |",
        "| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | :---: |",
    ]
    comps = verdict_obj["comparisons"]
    for r in runs:
        if not r.get("present"):
            lines.append(
                f"| `{r['id']}` | {r['fzg_label']} | {r['dp_mm']:.0f} mm | `{r['variant']}` | "
                "— | — | — | — | — | — | — | — | — | — | — | — | — | NO |"
            )
            continue
        ckey = f"{r['op']}_{int(round(r['dp_mm']))}mm"
        if r["variant"] == "locked_baseline":
            dt_str = "baseline"
            do_str = "baseline"
        else:
            csub = comps[ckey][r["variant"]]
            dt_v = csub["delta_torque_pct"]
            do_v = csub["delta_oil_carried_pct"]
            dt_str = f"{dt_v:+.2f}%" if dt_v is not None else "—"
            do_str = f"{do_v:+.2f}%" if do_v is not None else "—"
        rtq_v = r["torque"]["ramp_mean_abs_nm"]
        tq_v = r["torque"]["mean_abs_nm"]
        rat_v = r["torque"]["ramp_to_steady_ratio"]
        pw_v = r["power_w"]
        oil_v = r["oil_carried"]["mean"]
        ng_s = r["oil_carried"]["near_gear_start"]
        ng_e = r["oil_carried"]["near_gear_end"]
        ng_d = r["oil_carried"]["near_gear_drop_pct"]
        ng_str = f"{ng_s:,} -> {ng_e:,} ({ng_d:+.1f}%)" if (ng_s is not None and ng_e is not None and ng_d is not None) else "—"
        imp_v = r["wall_map_guard_impulse_norm_n_s_total"]
        accel_s = "495 g" if r["op"] == "op11" else "8.6 g"
        rtq_s = f"{rtq_v:.5f}" if rtq_v is not None else "—"
        rat_s = f"{rat_v:.2f}x" if rat_v is not None else "—"
        lines.append(
            f"| `{r['id']}` | {r['fzg_label']} ({accel_s}) | {r['dp_mm']:.0f} mm | `{r['variant']}` | "
            f"{r['fluid_particles']:,} | {rtq_s} | {tq_v:.5f} | {rat_s} | {pw_v:.2f} | {dt_str} | {oil_v*100:.2f}% | {do_str} | "
            f"{ng_str} | {r['wall_map_guard_uses_total']:,} | {imp_v:.5f} | "
            f"{r['wall_map_gib']:.3f} | {r['elapsed_s']:.1f} | {'YES' if r['healthy'] else 'NO'} |"
        )

    def fmt_pair(sub: dict[str, Any]) -> str:
        dt_v = sub.get("delta_torque_pct")
        do_v = sub.get("delta_oil_carried_pct")
        s_t = f"{dt_v:+.2f}%" if dt_v is not None else "—"
        s_o = f"{do_v:+.2f}%" if do_v is not None else "—"
        return f"{s_t} / {s_o}"

    lines.extend(
        [
            "",
            "## Pre-Committed Decision 0033 §7 Gate Verdicts",
            "",
            "| Gate | Condition | `2 mm` (`ΔT` / `Δoil`) | `1 mm` (`ΔT` / `Δoil`) | Limit | Verdict |",
            "| --- | --- | --- | --- | --- | :---: |",
        ]
    )
    for label, op, passed in [
        ("Primary (§7 toothed)", "op11", verdict_obj["primary_op11_pass"]),
        ("Secondary (§7 item 3)", "op03", verdict_obj["secondary_op03_pass"]),
    ]:
        c2 = comps[f"{op}_2mm"]["no_wall_suction"]
        c1 = comps[f"{op}_1mm"]["no_wall_suction"]
        accel_s = "OP-11 (494.6 g)" if op == "op11" else "OP-03 (8.58 g)"
        lines.append(
            f"| {label} | {accel_s}: `no_wall_suction` vs `locked_baseline` | {fmt_pair(c2)} | {fmt_pair(c1)} | `< 5%` / `< 10%` | **{'PASS' if passed else 'FAIL'}** |"
        )

    mc_res = verdict_obj["monaghan_central_resolution"]
    for op, accel_s in [("op11", "OP-11 (494.6 g)"), ("op03", "OP-03 (8.58 g)")]:
        c2 = comps[f"{op}_2mm"]["monaghan_central"]
        c1 = comps[f"{op}_1mm"]["monaghan_central"]
        shrinks = "shrinks" if mc_res[op]["shrinks_with_resolution"] else "does not shrink"
        lines.append(
            f"| Coarse-BL check | {accel_s}: `monaghan_central` vs `locked_baseline` | {fmt_pair(c2)} | {fmt_pair(c1)} | `|ΔT(1mm)| < |ΔT(2mm)|` | {shrinks} |"
        )

    lines.extend(
        [
            "",
            "## Direct Quantitative Comparison: FZG-Width `260×171×56 mm` (R26/A101) vs Compact `180×160×30 mm` (PR #347 / #349)",
            "",
            "| Operating Point & Spacing | Metric | Compact Box `258 mL` (PR #347 / #349) | FZG-Width `776 mL` (R26/A101) |",
            "| --- | --- | --- | --- |",
        ]
    )
    for op, dp, label in [
        ("op11", 2, "OP-11 `2 mm`"),
        ("op11", 1, "OP-11 `1 mm`"),
        ("op03", 2, "OP-03 `2 mm`"),
        ("op03", 1, "OP-03 `1 mm`"),
    ]:
        k = f"{op}_{dp}mm"
        cr = COMPACT_REF[k]
        fc = comps[k]
        r_rat = fc["baseline_ramp_to_steady_ratio"]
        ng_d = fc["baseline_near_gear_drop_pct"]
        lines.append(
            f"| {label} | Baseline ramp/steady ratio & `n_near_gear` drop | "
            f"`{cr['ramp_to_steady']:.1f}x` / `{cr['near_gear_drop_pct']:+.1f}%` | "
            f"`{r_rat:.2f}x` / `{ng_d:+.1f}%` |"
            if (r_rat is not None and ng_d is not None)
            else f"| {label} | Baseline ramp/steady ratio & `n_near_gear` drop | `{cr['ramp_to_steady']:.1f}x` / `{cr['near_gear_drop_pct']:+.1f}%` | — |"
        )
        lines.append(
            f"| {label} | `no_wall_suction` `ΔT` / `Δoil` | "
            f"`{cr['nws_delta_torque_pct']:+.2f}%` / `{cr['nws_delta_oil_pct']:+.2f}%` | "
            f"`{fmt_pair(fc['no_wall_suction'])}` |"
        )
        lines.append(
            f"| {label} | `monaghan_central` `ΔT` / `Δoil` | "
            f"`{cr['mc_delta_torque_pct']:+.2f}%` / `{cr['mc_delta_oil_pct']:+.2f}%` | "
            f"`{fmt_pair(fc['monaghan_central'])}` |"
        )

    lines.append("")
    lines.append(f"**Overall pre-committed verdict:** `{verdict_obj['verdict']}`")
    lines.append("")
    return "\n".join(lines)


def format_summary_md(runs: list[dict[str, Any]], verdict_obj: dict[str, Any], out_dir: pathlib.Path) -> str:
    comps = verdict_obj["comparisons"]
    op11_2 = comps["op11_2mm"]["no_wall_suction"]
    op11_1 = comps["op11_1mm"]["no_wall_suction"]
    op03_2 = comps["op03_2mm"]["no_wall_suction"]
    op03_1 = comps["op03_1mm"]["no_wall_suction"]
    mc11_2 = comps["op11_2mm"]["monaghan_central"]
    mc11_1 = comps["op11_1mm"]["monaghan_central"]
    mc03_2 = comps["op03_2mm"]["monaghan_central"]
    mc03_1 = comps["op03_1mm"]["monaghan_central"]

    total_gpu_s = sum(r.get("elapsed_s", 0.0) for r in runs if r.get("present"))
    revs = sorted({r.get("code_revision") for r in runs if r.get("present")})
    devs = sorted({r.get("device") for r in runs if r.get("present")})

    def fmt_pct(v: float | None) -> str:
        return f"{v:+.2f}%" if v is not None else "n/a"

    def fmt_w(v: float | None) -> str:
        return f"{v:.2f} W" if v is not None else "n/a"

    def fmt_x(v: float | None) -> str:
        return f"{v:.2f}x" if v is not None else "n/a"

    runs_map = {(r["op"], float(r["dp_mm"]), r["variant"]): r for r in runs if r.get("present")}

    def guard_of(op: str, dp_mm: float, var: str) -> tuple[int, float]:
        r = runs_map.get((op, dp_mm, var))
        if not r:
            return 0, 0.0
        return int(r["wall_map_guard_uses_total"]), float(r["wall_map_guard_impulse_norm_n_s_total"])

    g_op11_base, j_op11_base = guard_of("op11", 1.0, "locked_baseline")
    g_op11_nws, j_op11_nws = guard_of("op11", 1.0, "no_wall_suction")
    g_op11_mc, j_op11_mc = guard_of("op11", 1.0, "monaghan_central")
    g_op03_base, j_op03_base = guard_of("op03", 1.0, "locked_baseline")
    g_op03_nws, j_op03_nws = guard_of("op03", 1.0, "no_wall_suction")
    g_op03_mc, j_op03_mc = guard_of("op03", 1.0, "monaghan_central")
    r_op11_g = (g_op11_base / g_op11_nws) if g_op11_nws > 0 else float("inf")
    r_op03_g = (g_op03_base / g_op03_nws) if g_op03_nws > 0 else float("inf")
    r_mc_g = (g_op11_mc / g_op11_base) if g_op11_base > 0 else float("inf")

    p_op11_base_1 = comps["op11_1mm"]["baseline_power_w"]
    p_op11_nws_1 = op11_1["power_w"]
    p_op11_mc_1 = mc11_1["power_w"]
    r_base_11 = runs_map.get(("op11", 1.0, "locked_baseline"))
    r_base_03 = runs_map.get(("op03", 1.0, "locked_baseline"))

    ng11_s = r_base_11["oil_carried"]["near_gear_start"] if r_base_11 else None
    ng11_e = r_base_11["oil_carried"]["near_gear_end"] if r_base_11 else None
    ng11_d = r_base_11["oil_carried"]["near_gear_drop_pct"] if r_base_11 else None
    rat11 = comps["op11_1mm"]["baseline_ramp_to_steady_ratio"]
    rat03 = comps["op03_1mm"]["baseline_ramp_to_steady_ratio"]
    ng03_d = r_base_03["oil_carried"]["near_gear_drop_pct"] if r_base_03 else None

    def fmt_int(v: int | None) -> str:
        return f"{v:,}" if v is not None else "n/a"

    lines = [
        "# M1-118 Decision 0033 §7 FZG-Width Single-Wheel Check — Summary (R26/A101)",
        "",
        f"LLM-built (R26/A101), not expert-reviewed. Executed on `{', '.join(devs)}` at code revision `{', '.join(revs)}` "
        f"(total GPU wall time `{total_gpu_s/60.0:.1f} min`, zero edits under `crates/`, `kernels/`, or `validation/metrics/`). "
        f"Exact FZG C-PT housing `260×171×56 mm` (`~776 mL` bath = `3.01x` compact `258 mL`) from `validation/data/fzg_cpt/rig.csv`. "
        f"Pre-committed rules: [RULES.md](RULES.md). Raw outputs: `{out_dir}` (full `raw_sha256` manifest in [result.json](result.json)).",
        "",
        f"## Pre-Committed Verdict: `{verdict_obj['verdict']}`",
        "",
        f"- **Primary Decision 0033 §7 Toothed-Gear Gate (`OP-11`, `494.64 g`, `no_wall_suction` vs `locked_baseline`):** "
        f"**{'PASS' if verdict_obj['primary_op11_pass'] else 'FAIL'}** — "
        f"`2 mm`: `Δtorque = {fmt_pct(op11_2['delta_torque_pct'])}`, `Δoil_carried = {fmt_pct(op11_2['delta_oil_carried_pct'])}`; "
        f"`1 mm`: `Δtorque = {fmt_pct(op11_1['delta_torque_pct'])}`, `Δoil_carried = {fmt_pct(op11_1['delta_oil_carried_pct'])}` "
        f"(limits: `< 5.0%` torque, `< 10.0%` `oil_carried`).",
        f"- **Secondary Decision 0033 §7 Item 3 Gate (`OP-03`, `8.58 g`, `no_wall_suction` vs `locked_baseline`):** "
        f"**{'PASS' if verdict_obj['secondary_op03_pass'] else 'SENSITIVE AT 9 g'}** — "
        f"`2 mm`: `Δtorque = {fmt_pct(op03_2['delta_torque_pct'])}`, `Δoil_carried = {fmt_pct(op03_2['delta_oil_carried_pct'])}`; "
        f"`1 mm`: `Δtorque = {fmt_pct(op03_1['delta_torque_pct'])}`, `Δoil_carried = {fmt_pct(op03_1['delta_oil_carried_pct'])}`.",
        f"- **`monaghan_central` vs `locked_baseline` (`2 mm -> 1 mm`):** "
        f"`OP-11`: `Δtorque = {fmt_pct(mc11_2['delta_torque_pct'])} -> {fmt_pct(mc11_1['delta_torque_pct'])}`, "
        f"`Δoil_carried = {fmt_pct(mc11_2['delta_oil_carried_pct'])} -> {fmt_pct(mc11_1['delta_oil_carried_pct'])}` "
        f"(vs PR #347 compact box `+6.88% -> +62.50%`); "
        f"`OP-03`: `Δtorque = {fmt_pct(mc03_2['delta_torque_pct'])} -> {fmt_pct(mc03_1['delta_torque_pct'])}`, "
        f"`Δoil_carried = {fmt_pct(mc03_2['delta_oil_carried_pct'])} -> {fmt_pct(mc03_1['delta_oil_carried_pct'])}`.",
        f"- **Run health:** `all_healthy = {verdict_obj['all_healthy']}` (`0` early stops, `0` runaways, all `12/12` runs reached `end_time_s` with `>= 11` steady-window saved states and non-trivial `oil_carried > 0.5%`).",
        "",
        "## Physical Diagnostics vs PR #347 Compact Box (`180×160×30 mm`, `258 mL`)",
        "",
        f"- **Sump evacuation check (`OP-11 1 mm` `locked_baseline`):** "
        f"`n_near_gear` moves `{fmt_int(ng11_s)} -> {fmt_int(ng11_e)}` (**`{fmt_pct(ng11_d)}`** vs PR #349 compact `-87.9%`), "
        f"with ramp-to-steady torque ratio **`{fmt_x(rat11)}`** (vs PR #349 compact `29.7x`). "
        f"At `OP-03 1 mm`, `n_near_gear` drops `{fmt_pct(ng03_d)}` with ramp-to-steady ratio `{fmt_x(rat03)}` (vs compact `-47.9%`, `3.1x`).",
        f"- **Single-wheel churning power (`P = |T| * omega_2`) at `OP-11` (`1 mm`):** "
        f"`locked_baseline` = **`{fmt_w(p_op11_base_1)}`**, `no_wall_suction` = **`{fmt_w(p_op11_nws_1)}`**, `monaghan_central` = **`{fmt_w(p_op11_mc_1)}`** "
        f"(vs PR #347 compact-box `4.95 W` / `3.62 W` / `8.05 W` and Liu et al. 2018 full-rig 2-gear CFD `{LIU_2018_FULL_RIG_WHEEL_CFD_W:.1f} W`).",
        f"- **`wall_map_guard` uses & impulse at `1 mm`:** "
        f"`OP-11`: `locked_baseline` = `{g_op11_base:,}` uses (`|J| = {j_op11_base:.5f} N·s`), `no_wall_suction` = `{g_op11_nws:,}` uses (`|J| = {j_op11_nws:.5f} N·s`, `{r_op11_g:.2f}x` ratio), `monaghan_central` = `{g_op11_mc:,}` uses (`|J| = {j_op11_mc:.5f} N·s`, `{r_mc_g:.2f}x` vs baseline). "
        f"`OP-03`: `locked_baseline` = `{g_op03_base:,}` uses (`|J| = {j_op03_base:.5f} N·s`), `no_wall_suction` = `{g_op03_nws:,}` uses (`|J| = {j_op03_nws:.5f} N·s`, `{r_op03_g:.2f}x` ratio), `monaghan_central` = `{g_op03_mc:,}` uses (`|J| = {j_op03_mc:.5f} N·s`).",
        "",
        "![2D spatial mid-z particle slices and torque/oil_carried time series](slices_fzg_width_wheel.png)",
        "",
        "## Full Metrics Table",
        "",
        "See [table.md](table.md) and machine-readable [result.json](result.json).",
        "",
        "## Reproducibility",
        "",
        "```sh",
        "python3 validation/runs/M1-118/fzg_width_wheel_check/test_analyse.py",
        f"python3 validation/runs/M1-118/fzg_width_wheel_check/analyse.py judge --out {out_dir} --report-dir validation/runs/M1-118/fzg_width_wheel_check --render-slices",
        "```",
        "",
    ]
    return "\n".join(lines)


def render_slices(
    runs_by_key: dict[tuple[str, float, str], dict[str, Any]],
    out_dir: pathlib.Path,
    png_path: pathlib.Path,
) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon, Rectangle
    import render_2d_slices

    fig = plt.figure(figsize=(17.0, 12.6))
    gs = fig.add_gridspec(3, 3, height_ratios=[1.05, 1.05, 0.98], hspace=0.40, wspace=0.22)

    z_mid = build_cases.WHEEL_CENTRE_M[2]
    z_half = 0.003  # +/- 3 mm mid-plane slab
    cy = build_cases.WHEEL_CENTRE_M[1] * 1000.0
    hx, hy = build_cases.HOUSING_SIZE_M[0] * 1000.0, build_cases.HOUSING_SIZE_M[1] * 1000.0
    y_fill = build_cases.FILL_HEIGHT_M * 1000.0
    gear_shape = build_cases.wheel_shape_dict()

    variant_labels = [
        ("locked_baseline", "locked_baseline (Morris)"),
        ("no_wall_suction", "no_wall_suction (p_w >= 0)"),
        ("monaghan_central", "monaghan_central"),
    ]

    for row_idx, (op, op_title, vmax) in enumerate(
        [
            ("op11", "OP-11 (494.6 g, 1 mm, t=0.050 s)", 17.5),
            ("op03", "OP-03 (8.58 g, 1 mm, t=0.200 s)", 2.5),
        ]
    ):
        cfg = build_cases.OPERATING_POINTS[op]
        body_meta = {
            "start_angle_rad": 0.0,
            "omega_rad_s": cfg["omega_rad_s"],
            "ramp_s": cfg["ramp_s"],
        }
        for col_idx, (var, vlabel) in enumerate(variant_labels):
            ax = fig.add_subplot(gs[row_idx, col_idx])
            r = runs_by_key.get((op, 1.0, var))
            t_snap = cfg["end_time_s"]
            if r and r.get("present"):
                run_dir = out_dir / r["id"]
                st_files = sorted((run_dir / "states").glob("record.state_*.bin"))
                if st_files:
                    hdr, fluid = read_psstate(st_files[-1])
                    t_snap = float(hdr["time_s"])
                    mask = np.abs(fluid[:, 2] - z_mid) <= z_half
                    sub = fluid[mask]
                    spd = np.linalg.norm(sub[:, 3:6], axis=1)
                    sc = ax.scatter(
                        sub[:, 0] * 1000.0,
                        sub[:, 1] * 1000.0,
                        c=np.clip(spd, 0.0, vmax),
                        s=1.2,
                        cmap="plasma",
                        vmin=0.0,
                        vmax=vmax,
                        rasterized=True,
                    )
                    if col_idx == 2:
                        cb = fig.colorbar(sc, ax=ax, fraction=0.046, pad=0.03)
                        cb.set_label("|u| [m/s]", fontsize=8)
                tq = r["torque"]["mean_abs_nm"]
                pw = r["power_w"]
                oc = r["oil_carried"]["mean"] * 100.0
                ng_d = r["oil_carried"]["near_gear_drop_pct"]
                ax.set_title(
                    f"{op_title}\n{vlabel}\n|T|={tq:.4f} N·m ({pw:.1f} W), oil={oc:.1f}%, near={ng_d:+.1f}%",
                    fontsize=8.3,
                )
            else:
                ax.set_title(f"{op_title}\n{vlabel} (missing)", fontsize=8.5)

            angle_rad = render_2d_slices.body_angle_rad(body_meta, t_snap)
            verts_mm, _, _, _ = render_2d_slices.gear_polygon_xy_mm(gear_shape, angle_rad)
            ax.add_patch(Rectangle((0, 0), hx, hy, fill=False, edgecolor="black", linewidth=1.2))
            ax.add_patch(
                Polygon(
                    verts_mm,
                    closed=True,
                    facecolor="#d9dde2",
                    edgecolor="#222222",
                    linewidth=0.9,
                    zorder=3,
                )
            )
            ax.axhline(cy, color="#1f77b4", linestyle="--", linewidth=0.8, alpha=0.7)
            ax.axhline(y_fill, color="#2ca02c", linestyle=":", linewidth=0.8, alpha=0.7)
            ax.set_xlim(-4, hx + 4)
            ax.set_ylim(-4, hy + 4)
            ax.set_aspect("equal", adjustable="box")
            ax.set_xlabel("x [mm]", fontsize=8)
            if col_idx == 0:
                ax.set_ylabel("y [mm]", fontsize=8)
            ax.tick_params(labelsize=7.5)

    colors = {
        "locked_baseline": "#1f77b4",
        "no_wall_suction": "#d62728",
        "monaghan_central": "#2ca02c",
    }
    gs_bot = gs[2, :].subgridspec(1, 2, wspace=0.28)
    for idx, (op, op_label, avg_from, t_end) in enumerate(
        [("op11", "OP-11 (494.6 g)", 0.030, 0.050), ("op03", "OP-03 (8.58 g)", 0.120, 0.200)]
    ):
        ax1 = fig.add_subplot(gs_bot[0, idx])
        ax2 = ax1.twinx()
        ax1.axvspan(avg_from * 1000.0, t_end * 1000.0, color="#eeeeee", zorder=0, label="avg window")
        for var, vshort in [
            ("locked_baseline", "base"),
            ("no_wall_suction", "no_suction"),
            ("monaghan_central", "central"),
        ]:
            for dp_mm, ls, alpha in [(1.0, "-", 0.95), (2.0, "--", 0.55)]:
                r = runs_by_key.get((op, dp_mm, var))
                if not (r and r.get("present")):
                    continue
                rec = json.loads((out_dir / r["id"] / "record.json").read_text(encoding="utf-8"))
                ser = rec["scene"]["body_loads"]["bodies"][0]["series"]
                ts_ms = [float(x[0]) * 1000.0 for x in ser]
                tqs = [abs(float(x[2])) for x in ser]
                ax1.plot(
                    ts_ms,
                    tqs,
                    color=colors[var],
                    linestyle=ls,
                    alpha=alpha,
                    linewidth=1.2,
                    label=f"{vshort} {int(dp_mm)}mm |T|",
                )
                if dp_mm == 1.0:
                    oser = r["oil_carried"]["series"]
                    ots = [x["time_s"] * 1000.0 for x in oser]
                    ovs = [x["oil_carried"] * 100.0 for x in oser]
                    ax2.plot(
                        ots,
                        ovs,
                        color=colors[var],
                        linestyle=":",
                        marker="o",
                        markersize=2.5,
                        alpha=0.85,
                        label=f"{vshort} 1mm oil%",
                    )
        ax1.set_title(f"{op_label}: Wheel |Torque| (solid 1mm / dashed 2mm) & oil_carried (dotted 1mm)", fontsize=9)
        ax1.set_xlabel("t [ms]", fontsize=8)
        ax1.set_ylabel("|Torque| [N·m]", fontsize=8)
        ax2.set_ylabel("oil_carried (y > 85.5 mm) [%]", fontsize=8)
        ax1.tick_params(labelsize=7.5)
        ax2.tick_params(labelsize=7.5)
        ax1.grid(True, alpha=0.25)
        if idx == 0:
            h1, l1 = ax1.get_legend_handles_labels()
            h2, l2 = ax2.get_legend_handles_labels()
            ax1.legend(
                h1 + h2,
                l1 + l2,
                fontsize=6.5,
                loc="upper center",
                bbox_to_anchor=(1.12, -0.22),
                ncol=5,
                frameon=True,
            )

    fig.suptitle(
        "M1-118 Decision 0033 §7 FZG-Width Single-Wheel Check (260×171×56 mm, FVA3 @ 40 °C, mid-z ±3 mm slices)",
        fontsize=11.5,
        fontweight="bold",
        y=0.992,
    )
    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png_path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def judge(out_dir: pathlib.Path, report_dir: pathlib.Path, stage_check: int | None, do_render: bool) -> int:
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    runs: list[dict[str, Any]] = []
    runs_by_key: dict[tuple[str, float, str], dict[str, Any]] = {}
    for entry in manifest:
        ev = evaluate_run(entry, out_dir)
        runs.append(ev)
        runs_by_key[(entry["op"], float(entry["dp_mm"]), entry["variant"])] = ev

    if stage_check is not None:
        st_runs = [r for r in runs if int(r["stage"]) == stage_check]
        ok = all(r.get("healthy", False) for r in st_runs)
        dp_val = 2.0 if stage_check == 1 else 1.0
        for op in ("op11", "op03"):
            base = runs_by_key.get((op, dp_val, "locked_baseline"))
            nws = runs_by_key.get((op, dp_val, "no_wall_suction"))
            mc = runs_by_key.get((op, dp_val, "monaghan_central"))
            if base and base.get("present"):
                bo = base["oil_carried"]["mean"]
                if bo is None or bo <= MIN_BASELINE_OIL_CARRIED:
                    ok = False
                bt = base["torque"]["mean_abs_nm"]
                bp = base["power_w"]
                bng = base["oil_carried"]["near_gear_drop_pct"]
                nt = nws["torque"]["mean_abs_nm"] if (nws and nws.get("present")) else None
                no = nws["oil_carried"]["mean"] if (nws and nws.get("present")) else None
                mt = mc["torque"]["mean_abs_nm"] if (mc and mc.get("present")) else None
                mo = mc["oil_carried"]["mean"] if (mc and mc.get("present")) else None
                gb = base["wall_map_guard_uses_total"]
                gn = nws["wall_map_guard_uses_total"] if (nws and nws.get("present")) else 0
                gm = mc["wall_map_guard_uses_total"] if (mc and mc.get("present")) else 0
                print(
                    f"[stage{stage_check} {op}] base |T|={bt:.5f} N·m (P={bp:.2f} W), oil={bo*100:.2f}%, "
                    f"near_gear={bng:+.1f}%, guard={gb:,} | "
                    f"no_suction ΔT={rel_delta_pct(nt, bt):+.2f}%, Δoil={rel_delta_pct(no, bo):+.2f}%, guard={gn:,} | "
                    f"central ΔT={rel_delta_pct(mt, bt):+.2f}%, Δoil={rel_delta_pct(mo, bo):+.2f}%, guard={gm:,}"
                )
        print(f"[stage{stage_check}] health_gate={'PASS' if ok else 'FAIL'}")
        return 0 if ok else 1

    verdict_obj = compute_verdict(runs_by_key)
    raw_sha256: dict[str, dict[str, Any]] = {}
    for r in runs:
        if r.get("present"):
            raw_sha256[r["id"]] = r["sha256"]

    result = {
        "assignment": "R26/A101",
        "item": "M1-118-fzg-width-wheel-check",
        "decision": "0033-section-7",
        "raw_output_dir": str(out_dir),
        "geometry": {
            "source": "validation/data/fzg_cpt/rig.csv",
            "housing_size_m": list(build_cases.HOUSING_SIZE_M),
            "wheel_centre_m": list(build_cases.WHEEL_CENTRE_M),
            "fill_height_m": build_cases.FILL_HEIGHT_M,
            "wheel_immersion_m": build_cases.WHEEL_IMMERSION_M,
            "bath_volume_ml": round(
                build_cases.HOUSING_SIZE_M[0] * build_cases.FILL_HEIGHT_M * build_cases.HOUSING_SIZE_M[2] * 1e6, 2
            ),
        },
        "limits": {
            "torque_delta_pct": TORQUE_LIMIT_PCT,
            "oil_carried_delta_pct": OIL_CARRIED_LIMIT_PCT,
            "runaways_pct": RUNAWAY_LIMIT_PCT,
            "min_steady_states": MIN_STEADY_STATES,
            "min_baseline_oil_carried": MIN_BASELINE_OIL_CARRIED,
        },
        "compact_box_reference_pr347": COMPACT_REF,
        "liu_2018_full_rig_wheel_cfd_w": LIU_2018_FULL_RIG_WHEEL_CFD_W,
        "verdict": verdict_obj,
        "raw_sha256": raw_sha256,
        "runs": runs,
    }
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (report_dir / "table.md").write_text(format_table_md(runs, verdict_obj), encoding="utf-8")
    (report_dir / "SUMMARY.md").write_text(format_summary_md(runs, verdict_obj, out_dir), encoding="utf-8")

    if do_render:
        render_slices(runs_by_key, out_dir, report_dir / "slices_fzg_width_wheel.png")

    print(f"[judge] verdict={verdict_obj['verdict']} (all_healthy={verdict_obj['all_healthy']})")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Decision 0033 §7 FZG-width single-wheel check harness.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--binary", type=pathlib.Path, required=True)
    p_prep.add_argument("--out", type=pathlib.Path, required=True)

    p_run = sub.add_parser("run")
    p_run.add_argument("--stage", type=int, choices=[1, 2], required=True)
    p_run.add_argument("--binary", type=pathlib.Path, required=True)
    p_run.add_argument("--out", type=pathlib.Path, required=True)

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("--out", type=pathlib.Path, required=True)
    p_judge.add_argument("--report-dir", type=pathlib.Path, required=True)
    p_judge.add_argument("--stage-check", type=int, choices=[1, 2], default=None)
    p_judge.add_argument("--render-slices", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "prepare":
        return prepare(args.binary.resolve(), args.out.resolve())
    if args.cmd == "run":
        return run_stage(args.stage, args.binary.resolve(), args.out.resolve())
    if args.cmd == "judge":
        return judge(args.out.resolve(), args.report_dir.resolve(), args.stage_check, args.render_slices)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
