#!/usr/bin/env python3
"""M1-115 Time-Step Sprint Lane 3: Revert Regressing 2C-2, Extend run.py --with, and Run Official
<= 0.550 GPU-h/s Equal-Accuracy Gate (R26/A111).

LLM-built (R26/A111), not expert-reviewed. Deterministic outputs (byte-identical result.json,
table.md, SUMMARY.md across consecutive runs; zero absolute worktree paths).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SMALL_SET_DIR = ROOT / "validation/metrics/small_set"
BASE_2MM_STATE = pathlib.Path("/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin")
CANONICAL_RAW_DIR = "/work/particlesimulation-data/validation/runs/M1-115/sprint_full_set/run1"
SLICE_FILENAME = "slices_sprint_full_set.png"
NOTE = "LLM-built (R26/A111), not expert-reviewed"

sys.path[:0] = [str(SMALL_SET_DIR)]
import judges  # type: ignore  # noqa: E402
import run as small_run  # type: ignore  # noqa: E402

FAST_STACK: dict[str, Any] = {
    "listless_float4": True,
    "wall_map_half": True,
    "wall_map_reach_test": True,
    "shift_single_precision": True,
}

MIXED_FAST_STACK: dict[str, Any] = {
    **FAST_STACK,
    "reorder_every": 1000,
}

GRAVITY_GATE_OPTS: dict[str, Any] = {
    "wall_map_corner_convex_only": True,
    "riemann_dissipation_min_beta": 0.50,
    "riemann_dissipation_gravity_cut": 0.018,
    "riemann_dissipation_froude_scale": 40.0,
}

# Stage 1a Part 2 candidates in speed priority order
CANDIDATES: dict[str, dict[str, Any]] = {
    "C_041_M3": {"cfl": 0.41, "shift_interval_steps": 3, "allow_other_cfl": True, "state": "base_2mm_3s_M3.bin"},
    "C_041_M2": {"cfl": 0.41, "shift_interval_steps": 2, "allow_other_cfl": True, "state": "base_2mm_3s_M2.bin"},
    "C_041_M1": {"cfl": 0.41, "shift_interval_steps": 1, "allow_other_cfl": True, "state": "base_2mm_3s_M1.bin"},
    "C_031_M3": {"cfl": 0.31, "shift_interval_steps": 3, "allow_other_cfl": True, "state": "base_2mm_3s_M3.bin"},
}
CANDIDATE_ORDER = ("C_041_M3", "C_041_M2", "C_041_M1", "C_031_M3")
STAGE1A_RUN_NAMES = ("A1", "B1", "A2", "B2")
STAGE1B_CASES = ("jet_032", "tank_h40", "rest_edges_4mm", "splash_4mm", "fall_4mm")

# Pre-committed limits from RULES.md (never loosened)
LIMIT_2C1_MIN_SPEEDUP = 1.03
LIMIT_2C1_TORQUE_DELTA_PCT = 0.1
LIMIT_TARGET_GPU_H_PER_S = 0.550
LIMIT_REPEAT_NOISE_PCT = 2.0
LIMIT_CAND_TORQUE_DELTA_PCT = 2.0
LIMIT_MAX_RUNAWAYS = 1
LIMIT_MAX_VRAM_MIB = 1200.0
BASE_SPLASH_TORQUE = 0.1447
JET_FORCE_MIN = 0.95
JET_FORCE_MAX = 1.59885
TANK_FASTEST_LIMIT_MM_S = 9.9
TANK_PRESSURE_LIMIT_PCT = 2.0
FILM_ROLL_MIN_STOP_S = 0.43
FILM_THIN_MIN_STOP_S = 0.79
FULL_SET_MIN_PASSING_CHECKS = 37

KEY_STAGES = (
    "fluid_rates",
    "second_density_rate",
    "map_rates",
    "map_guard",
    "map_sums",
    "shift_projection",
    "shift",
    "density_reset",
    "integrate",
    "collector",
    "neighbour_hash",
    "kick",
    "rate_inputs",
    "neighbour_sort",
    "cell_order",
    "io",
)


def fnv1a64(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _block(case: dict[str, Any]) -> dict[str, Any]:
    return case.get("scene") or case.get("couette") or case.get("dam_break") or case


def build_base_cases(names: list[str]) -> dict[str, dict[str, Any]]:
    spec = small_run.load_set()
    with tempfile.TemporaryDirectory() as td:
        written = small_run.write_cases(spec, names, pathlib.Path(td) / "cases")
        return {n: json.loads(p.read_text()) for n, p in written.items()}


def patch_state_header(raw: bytes, wcsph_extra: dict[str, Any]) -> bytes:
    """Patch PSSTATE v2 header `wcsph` keys in exact alphabetical order via small_set/run.py."""
    filtered = {
        k: v
        for k, v in wcsph_extra.items()
        if k != "wall_map_reach_test" and not (k == "shift_interval_steps" and v == 1) and v is not False
    }
    return small_run.state_with_options(raw, filtered)


def prepare_stage1a(out: pathlib.Path) -> None:
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    base = build_base_cases(["mixed_2mm"])["mixed_2mm"]

    # Base A/B case (cfl=0.25, M=1, fast stack)
    c_ab = copy.deepcopy(base)
    c_ab["scene"]["wcsph"].update(MIXED_FAST_STACK)
    (cases_dir / "stage1a_AB.json").write_text(json.dumps(c_ab, indent=1) + "\n")

    # Part 2 candidate cases
    for cid, spec in CANDIDATES.items():
        c = copy.deepcopy(base)
        opts = {**MIXED_FAST_STACK, "cfl": spec["cfl"]}
        if spec["shift_interval_steps"] != 1:
            opts["shift_interval_steps"] = spec["shift_interval_steps"]
        c["scene"]["wcsph"].update(opts)
        (cases_dir / f"stage1a_{cid}.json").write_text(json.dumps(c, indent=1) + "\n")

    if not BASE_2MM_STATE.is_file():
        raise FileNotFoundError(f"missing base state {BASE_2MM_STATE}")
    raw = BASE_2MM_STATE.read_bytes()
    base_state_opts = {"wall_map_half": True, "shift_single_precision": True, "listless_float4": True}
    (cases_dir / "base_2mm_3s_M1.bin").write_bytes(patch_state_header(raw, base_state_opts))
    (cases_dir / "base_2mm_3s_M2.bin").write_bytes(patch_state_header(raw, {**base_state_opts, "shift_interval_steps": 2}))
    (cases_dir / "base_2mm_3s_M3.bin").write_bytes(patch_state_header(raw, {**base_state_opts, "shift_interval_steps": 3}))


def prepare_stage1b(out: pathlib.Path, candidate: str) -> None:
    if candidate not in CANDIDATES:
        raise ValueError(f"unknown candidate {candidate}")
    spec = CANDIDATES[candidate]
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    names = list(STAGE1B_CASES)
    base = build_base_cases(names)

    cand_common: dict[str, Any] = {**FAST_STACK, "cfl": spec["cfl"]}
    if spec["shift_interval_steps"] != 1:
        cand_common["shift_interval_steps"] = spec["shift_interval_steps"]

    for name in names:
        c = copy.deepcopy(base[name])
        opts = dict(cand_common)
        if name == "jet_032":
            opts["cfl"] = (1.2 / 1.1) * spec["cfl"]
        elif name in ("tank_h40", "rest_edges_4mm"):
            opts.update(GRAVITY_GATE_OPTS)
        elif name == "splash_4mm":
            opts["reorder_every"] = 1000
        _block(c)["wcsph"].update(opts)
        (cases_dir / f"s1b_{candidate}_{name}.json").write_text(json.dumps(c, indent=1) + "\n")


def run_scene_cmd(prog: pathlib.Path, case_json: pathlib.Path, run_dir: pathlib.Path, save_every: float | None, resume: pathlib.Path | None) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    states_dir = run_dir / "states"
    states_dir.mkdir(exist_ok=True)
    cmd = [str(prog), "run", str(case_json), "--out", str(run_dir / "record.json")]
    if save_every is not None:
        cmd += ["--save-every", str(save_every)]
    if resume is not None:
        cmd += ["--resume", str(resume), "--allow-other-revision"]
    proc = subprocess.Popen(cmd)
    while proc.poll() is None:
        for p in run_dir.glob("record.state_*.bin"):
            dst = states_dir / p.name
            if not dst.exists():
                try:
                    os.link(p, dst)
                except OSError:
                    pass
        time.sleep(0.1)
    for p in run_dir.glob("record.state_*.bin"):
        dst = states_dir / p.name
        if not dst.exists():
            try:
                os.link(p, dst)
            except OSError:
                pass
    if proc.returncode != 0:
        raise subprocess.CalledProcessError(proc.returncode, cmd)


def shuffle_psstate_bytes(raw: bytes, seed: int) -> bytes:
    """Deterministically permute the N fluid slots (7 f64 arrays + 1 u32 removed array) of a PSSTATE v2 file."""
    if raw[:8] != b"PSSTATE\0" or struct.unpack("<I", raw[8:12])[0] != 2:
        raise ValueError("saved state is not PSSTATE format 2")
    if struct.unpack("<Q", raw[-8:])[0] != fnv1a64(raw[:-8]):
        raise ValueError("saved state checksum is damaged")
    head_len = struct.unpack("<Q", raw[12:20])[0]
    header = json.loads(raw[20 : 20 + head_len])
    at = 20 + head_len
    end = len(raw) - 8
    out = bytearray(raw[:at])

    def read_arr() -> tuple[int, int, bytes]:
        nonlocal at
        sz, cnt = struct.unpack("<IQ", raw[at : at + 12])
        payload = raw[at + 12 : at + 12 + sz * cnt]
        at += 12 + sz * cnt
        return sz, cnt, payload

    for _ in range(int(header["host_arrays"])):
        sz, cnt, payload = read_arr()
        out.extend(struct.pack("<IQ", sz, cnt))
        out.extend(payload)

    rng = np.random.default_rng(seed)
    perm: np.ndarray | None = None
    for idx in range(8):
        sz, cnt, payload = read_arr()
        if perm is None:
            perm = rng.permutation(cnt)
        dt = "<f8" if idx < 7 else "<u4"
        arr = np.frombuffer(payload, dtype=dt).copy()[perm]
        out.extend(struct.pack("<IQ", sz, cnt))
        out.extend(arr.tobytes())

    out.extend(raw[at:end])
    out.extend(struct.pack("<Q", fnv1a64(bytes(out))))
    return bytes(out)


def shuffle_rest_edges_state(out: pathlib.Path, candidate: str, seed: int) -> pathlib.Path:
    dst = out / "cases" / f"s1b_{candidate}_rest_edges_order_{seed}.bin"
    if dst.is_file():
        return dst
    states = sorted((out / f"stage1b_{candidate}/rest_edges_order_0/states").glob("*.bin"))
    if not states:
        raise FileNotFoundError(f"no saved states in {out / f'stage1b_{candidate}/rest_edges_order_0/states'}")
    dst.write_bytes(shuffle_psstate_bytes(states[0].read_bytes(), seed))
    return dst


def _load_record(run_dir: pathlib.Path) -> dict[str, Any] | None:
    p = run_dir / "record.json"
    if not p.is_file():
        return None
    return json.loads(p.read_text())


def _state_elapsed(out: pathlib.Path) -> float:
    raw_state = out / "cases/base_2mm_3s_M1.bin"
    if not raw_state.is_file():
        return 0.0
    b = raw_state.read_bytes()
    hlen = struct.unpack("<Q", b[12:20])[0]
    return float(json.loads(b[20 : 20 + hlen]).get("elapsed_s", 0.0))


def _parse_mixed_run(run_dir: pathlib.Path, state_elapsed_s: float) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing"}
    sc = rec["scene"]
    perf = sc["performance"]
    spec = small_run.load_set()["cases"]["mixed_2mm"]
    spd = judges.speed(rec, state_elapsed_s)
    figs = judges.mixed(rec, spec)
    prog_ok = sc.get("acceptance", {}).get("pass") is True

    steps = int(spd["steps"])
    dt_s = float(sc["dt_s"])
    sim_dt_s = steps * dt_s
    loop_s = float(spd["loop_s"])
    wall_s = float(perf["wall_time_s"])
    psps = float(spd["psps"])
    gpu_h_per_s = (loop_s / 3600.0) / sim_dt_s
    gross_gpu_h_per_s = (wall_s / 3600.0) / sim_dt_s
    vram_mib = float(spd["peak_memory_mib"])

    raw_stages = perf.get("stages") or {}
    stages_ms: dict[str, float] = {}
    for k in KEY_STAGES:
        st = raw_stages.get(k) or {}
        if "mean_ms_per_step" in st:
            stages_ms[k] = round(float(st["mean_ms_per_step"]), 6)
        elif "total_s" in st and steps > 0:
            stages_ms[k] = round(1000.0 * float(st["total_s"]) / steps, 6)
        else:
            stages_ms[k] = 0.0

    tel = {}
    tel_path = run_dir / "telemetry.json"
    if tel_path.is_file():
        tel = json.loads(tel_path.read_text())

    return {
        "status": "done",
        "steps": steps,
        "dt_s": dt_s,
        "sim_dt_s": round(sim_dt_s, 9),
        "loop_s": round(loop_s, 6),
        "wall_time_s": round(wall_s, 6),
        "psps": round(psps, 2),
        "m_psps": round(psps / 1e6, 4),
        "gpu_h_per_s": round(gpu_h_per_s, 5),
        "gross_gpu_h_per_s": round(gross_gpu_h_per_s, 5),
        "peak_vram_mib": round(vram_mib, 2),
        "torque_nm": round(float(figs["torque_nm"]), 6),
        "runaways": int(figs["runaways"]),
        "ledger_closes": bool(figs["ledger_closes"]),
        "program_checks": prog_ok,
        "stages_ms_per_step": stages_ms,
        "telemetry": tel,
    }


def evaluate_stage1a_part1(out: pathlib.Path) -> dict[str, Any]:
    el = _state_elapsed(out)
    runs = {name: _parse_mixed_run(out / f"stage1a/{name}", el) for name in STAGE1A_RUN_NAMES}
    if any(r.get("status") != "done" for r in runs.values()):
        return {"status": "incomplete", "passed": False, "runs": runs}

    a_psps = [runs["A1"]["psps"], runs["A2"]["psps"]]
    b_psps = [runs["B1"]["psps"], runs["B2"]["psps"]]
    mean_a_psps = float(np.mean(a_psps))
    mean_b_psps = float(np.mean(b_psps))
    mean_a_ghs = float(np.mean([runs["A1"]["gpu_h_per_s"], runs["A2"]["gpu_h_per_s"]]))
    mean_b_ghs = float(np.mean([runs["B1"]["gpu_h_per_s"], runs["B2"]["gpu_h_per_s"]]))
    noise_a = 100.0 * abs(a_psps[1] - a_psps[0]) / mean_a_psps
    noise_b = 100.0 * abs(b_psps[1] - b_psps[0]) / mean_b_psps
    speedup_psps = mean_b_psps / mean_a_psps
    speedup_ghs = mean_a_ghs / mean_b_ghs

    mean_a_tq = float(np.mean([runs["A1"]["torque_nm"], runs["A2"]["torque_nm"]]))
    mean_b_tq = float(np.mean([runs["B1"]["torque_nm"], runs["B2"]["torque_nm"]]))
    dtq_mean = 100.0 * (mean_b_tq - mean_a_tq) / mean_a_tq
    dtq_each = max(100.0 * abs(runs[k]["torque_nm"] - mean_a_tq) / mean_a_tq for k in ("B1", "B2"))
    max_vram = max(r["peak_vram_mib"] for r in runs.values())
    all_healthy = all(
        r["runaways"] <= LIMIT_MAX_RUNAWAYS and r["ledger_closes"] and r["program_checks"]
        for r in runs.values()
    )

    stage_cmp = {}
    for k in KEY_STAGES:
        a_ms = 0.5 * (runs["A1"]["stages_ms_per_step"][k] + runs["A2"]["stages_ms_per_step"][k])
        b_ms = 0.5 * (runs["B1"]["stages_ms_per_step"][k] + runs["B2"]["stages_ms_per_step"][k])
        stage_cmp[k] = {"A_ms": round(a_ms, 4), "B_ms": round(b_ms, 4), "delta_ms": round(b_ms - a_ms, 4)}

    checks = {
        "speedup_ge_1p03": speedup_psps >= LIMIT_2C1_MIN_SPEEDUP and speedup_ghs >= LIMIT_2C1_MIN_SPEEDUP,
        "noise_A_le_2pct": noise_a <= LIMIT_REPEAT_NOISE_PCT,
        "noise_B_le_2pct": noise_b <= LIMIT_REPEAT_NOISE_PCT,
        "torque_mean_le_0p1pct": abs(dtq_mean) <= LIMIT_2C1_TORQUE_DELTA_PCT,
        "torque_each_le_0p1pct": dtq_each <= LIMIT_2C1_TORQUE_DELTA_PCT,
        "vram_le_1200mib": max_vram <= LIMIT_MAX_VRAM_MIB,
        "all_healthy": all_healthy,
    }
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "runs": runs,
        "mean_A_m_psps": round(mean_a_psps / 1e6, 4),
        "mean_B_m_psps": round(mean_b_psps / 1e6, 4),
        "mean_A_gpu_h_per_s": round(mean_a_ghs, 5),
        "mean_B_gpu_h_per_s": round(mean_b_ghs, 5),
        "speedup_psps": round(speedup_psps, 5),
        "speedup_gpu_h_per_s": round(speedup_ghs, 5),
        "repeat_noise_A_pct": round(noise_a, 3),
        "repeat_noise_B_pct": round(noise_b, 3),
        "mean_A_torque_nm": round(mean_a_tq, 6),
        "mean_B_torque_nm": round(mean_b_tq, 6),
        "delta_torque_pct": round(dtq_mean, 4),
        "max_each_delta_torque_pct": round(dtq_each, 4),
        "max_vram_mib": round(max_vram, 2),
        "stage_comparison": stage_cmp,
    }


def evaluate_stage1a_part2(out: pathlib.Path, mean_a_tq: float | None, mean_a_ghs: float | None) -> dict[str, Any]:
    el = _state_elapsed(out)
    cands: dict[str, Any] = {}
    for cid in CANDIDATE_ORDER:
        r1 = _parse_mixed_run(out / f"stage1a/{cid}_1", el)
        r2 = _parse_mixed_run(out / f"stage1a/{cid}_2", el)
        if r1.get("status") != "done" or r2.get("status") != "done":
            cands[cid] = {"status": "incomplete", "passed": False, "runs": {"r1": r1, "r2": r2}}
            continue
        ghs = [r1["gpu_h_per_s"], r2["gpu_h_per_s"]]
        psps = [r1["psps"], r2["psps"]]
        mean_ghs = float(np.mean(ghs))
        mean_psps = float(np.mean(psps))
        noise = 100.0 * abs(ghs[1] - ghs[0]) / mean_ghs
        mean_tq = float(np.mean([r1["torque_nm"], r2["torque_nm"]]))
        dtq_mean = 100.0 * (mean_tq - mean_a_tq) / mean_a_tq if mean_a_tq else 0.0
        dtq_each = max(100.0 * abs(r["torque_nm"] - mean_a_tq) / mean_a_tq for r in (r1, r2)) if mean_a_tq else 0.0
        max_vram = max(r1["peak_vram_mib"], r2["peak_vram_mib"])
        healthy = all(
            r["runaways"] <= LIMIT_MAX_RUNAWAYS and r["ledger_closes"] and r["program_checks"]
            for r in (r1, r2)
        )
        stages_mean = {
            k: round(0.5 * (r1["stages_ms_per_step"][k] + r2["stages_ms_per_step"][k]), 4)
            for k in KEY_STAGES
        }
        checks = {
            "gpu_h_per_s_le_055": mean_ghs <= LIMIT_TARGET_GPU_H_PER_S,
            "noise_le_2pct": noise <= LIMIT_REPEAT_NOISE_PCT,
            "torque_mean_le_2pct": abs(dtq_mean) <= LIMIT_CAND_TORQUE_DELTA_PCT,
            "torque_each_le_2pct": dtq_each <= LIMIT_CAND_TORQUE_DELTA_PCT,
            "vram_le_1200mib": max_vram <= LIMIT_MAX_VRAM_MIB,
            "all_healthy": healthy,
        }
        cands[cid] = {
            "status": "done",
            "passed": all(checks.values()),
            "checks": checks,
            "cfl": CANDIDATES[cid]["cfl"],
            "shift_interval_steps": CANDIDATES[cid]["shift_interval_steps"],
            "runs": {"r1": r1, "r2": r2},
            "mean_m_psps": round(mean_psps / 1e6, 4),
            "mean_gpu_h_per_s": round(mean_ghs, 5),
            "speedup_vs_A": round(mean_a_ghs / mean_ghs, 4) if mean_a_ghs else None,
            "repeat_noise_pct": round(noise, 3),
            "mean_torque_nm": round(mean_tq, 6),
            "delta_torque_vs_A_pct": round(dtq_mean, 4),
            "max_each_delta_torque_pct": round(dtq_each, 4),
            "max_vram_mib": round(max_vram, 2),
            "stages_ms_per_step": stages_mean,
        }
    return cands


def evaluate_jet(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    try:
        m = judges.jet(run_dir / "record.json", s["cases"]["jet_032"])
    except ValueError as e:
        return {
            "status": "done",
            "passed": False,
            "error": str(e),
            "checks": {"level_jet": False, "force_in_band": False, "clumps_lt_5pct": False, "behind_le_4": False},
        }
    force = m.get("force_over_momentum_flux")
    force_val = float(force) if force is not None else float(m["force_mean"])
    clumps = float(m["clumps_pct"])
    behind = int(m["most_behind_plate_at_a_saved_time"])
    checks = {
        "level_jet": True,
        "force_in_band": JET_FORCE_MIN <= force_val <= JET_FORCE_MAX,
        "clumps_lt_5pct": clumps < 5.0,
        "behind_le_4": behind <= 4,
    }
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "force_over_momentum_flux": round(force_val, 6),
        "clumps_pct": round(clumps, 4),
        "most_behind_plate": behind,
    }


def evaluate_tank_order(run_dir: pathlib.Path) -> dict[str, Any]:
    p = run_dir / "result.json"
    if not p.is_file():
        return {"status": "missing", "passed": False}
    r = json.loads(p.read_text())
    fastest = float(r["fastest_at_end_m_s"]) * 1000.0 if "fastest_at_end_m_s" in r else float(r.get("end_fastest_mm_s", 1e9))
    if "pressure_samples" in r and r["pressure_samples"]:
        p_err = max(abs(float(x["relative_error"])) for x in r["pressure_samples"]) * 100.0
    else:
        p_err = float(r.get("max_pressure_error_pct", 1e9))
    if "wall_map_guard" in r and isinstance(r["wall_map_guard"], dict):
        guard = int(r["wall_map_guard"].get("uses", 999999))
    else:
        guard = int(r.get("guard_uses", 999999))
    if "particles" in r and isinstance(r.get("inside_tank"), int):
        inside = int(r["inside_tank"]) == int(r["particles"])
    else:
        inside = bool(r.get("inside_tank", False))
    passed = fastest <= TANK_FASTEST_LIMIT_MM_S and p_err <= TANK_PRESSURE_LIMIT_PCT and guard == 0 and inside and r.get("stopped") is None
    return {
        "status": "done",
        "passed": passed,
        "order_seed": int(r.get("order_seed", 0)),
        "end_fastest_mm_s": round(fastest, 4),
        "max_pressure_error_pct": round(p_err, 4),
        "inside_tank": inside,
        "guard_uses": guard,
    }


def evaluate_rest_edges_order(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    m = small_run.figures(s, "rest_edges_4mm", run_dir, {"record": rec})
    h_guard = int(m["housing_guard_uses"])
    b_guard = int(m["box_guard_uses"])
    passed = float(m["sump_scatter_pa"]) < 100.0 and h_guard == 0 and b_guard == 0 and bool(m["program_checks"])
    return {
        "status": "done",
        "passed": passed,
        "sump_scatter_pa": round(float(m["sump_scatter_pa"]), 4),
        "housing_guard_uses": h_guard,
        "box_guard_uses": b_guard,
        "program_checks": bool(m["program_checks"]),
    }


def evaluate_splash(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    m = small_run.figures(s, "splash_4mm", run_dir, {"record": rec})
    sc = rec["scene"]
    no_early_stop = int(sc.get("steps_done", sc["steps"])) == int(sc["steps"])
    tq = float(m["torque_nm"])
    tq_delta_pct = 100.0 * (tq - BASE_SPLASH_TORQUE) / BASE_SPLASH_TORQUE
    checks = {
        "sump_scatter_lt_124": float(m["sump_scatter_pa"]) < 124.0,
        "runaways_zero": int(m["runaways"]) == 0,
        "torque_in_01_02": 0.1 <= tq <= 0.2,
        "torque_pm5pct_of_01447": abs(tq_delta_pct) <= 5.0,
        "late_bath_spread_lt_05": float(m["late_bath_spread_pct"]) < 0.5,
        "put_back_le_0161": float(m["put_back_pct"]) <= 0.161,
        "ledger_closes": m["ledger_closes"] is True,
        "program_checks": m["program_checks"] is True,
        "no_early_stop": no_early_stop,
    }
    return {
        "status": "done",
        "passed": all(checks.values()),
        "pass_count": sum(1 for v in checks.values() if v),
        "total_checks": len(checks),
        "checks": checks,
        "torque_delta_pct": round(tq_delta_pct, 3),
        "metrics": m,
    }


def evaluate_fall(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    m = judges.fall(run_dir / "record.json", s["cases"]["fall_4mm"])
    checks = {
        "folded_lt_3pp": float(m["folded_excess_points"]) < 3.0,
        "clumps_lt_5pct": float(m["clumps_pct"]) < 5.0,
        "deepest_le_05dp": float(m["deepest_oil_in_wall_spacings"]) <= 0.5,
    }
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": m,
    }


def evaluate_stage1b_case(s: dict[str, Any], out: pathlib.Path, cid: str, case_name: str) -> dict[str, Any]:
    d = out / f"stage1b_{cid}"
    if case_name == "jet_032":
        return evaluate_jet(s, d / "jet_032")
    if case_name == "tank_h40":
        orders = [evaluate_tank_order(d / f"tank_order_{k}") for k in range(5)]
        status = "done" if all(o.get("status") == "done" for o in orders) else "missing"
        return {"status": status, "passed": status == "done" and all(o["passed"] for o in orders), "orders": orders}
    if case_name == "rest_edges_4mm":
        orders = [evaluate_rest_edges_order(s, d / f"rest_edges_order_{k}") for k in range(4)]
        status = "done" if all(o.get("status") == "done" for o in orders) else "missing"
        return {"status": status, "passed": status == "done" and all(o["passed"] for o in orders), "orders": orders}
    if case_name == "splash_4mm":
        return evaluate_splash(s, d / "splash_4mm")
    if case_name == "fall_4mm":
        return evaluate_fall(s, d / "fall_4mm")
    raise ValueError(f"unknown Stage 1b case {case_name}")


def evaluate_stage1b_candidate(s: dict[str, Any], out: pathlib.Path, cid: str) -> dict[str, Any]:
    cases = {name: evaluate_stage1b_case(s, out, cid, name) for name in STAGE1B_CASES}
    pass_count = sum(1 for v in cases.values() if v.get("passed"))
    return {
        "candidate": cid,
        "passed": pass_count == len(STAGE1B_CASES),
        "pass_count": pass_count,
        "total_cases": len(STAGE1B_CASES),
        "cases": cases,
    }


def _extract_stop_time_s(why: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*s\b", why or "")
    return float(m.group(1)) if m else None


def evaluate_stage2_full_set(out: pathlib.Path, winner: str | None) -> dict[str, Any]:
    full_dir = out / "full_set"
    res_path = full_dir / "result.json"
    if not res_path.is_file():
        return {"status": "missing", "passed": False, "candidate": winner}
    raw = json.loads(res_path.read_text())
    word_counts: dict[str, int] = {w: 0 for w in small_run.WORDS}
    case_statuses: dict[str, str] = {}
    fails_new: list[dict[str, Any]] = []
    fails_known_and_worse: list[dict[str, Any]] = []
    early_stops: list[dict[str, Any]] = []
    film_stop_times: dict[str, float | None] = {"film_roll": None, "film_thin": None}

    for c in raw.get("cases", []):
        cname = c["case"]
        st = c["status"]
        case_statuses[cname] = st
        if st != "done":
            if cname in ("film_roll", "film_thin") and st == "stopped":
                t_stop = _extract_stop_time_s(c.get("why", ""))
                film_stop_times[cname] = t_stop
                min_t = FILM_ROLL_MIN_STOP_S if cname == "film_roll" else FILM_THIN_MIN_STOP_S
                if t_stop is None or t_stop < min_t:
                    early_stops.append({"case": cname, "status": st, "why": c.get("why", ""), "stop_time_s": t_stop, "baseline_s": min_t})
            else:
                early_stops.append({"case": cname, "status": st, "why": c.get("why", "")})
        for chk_name, chk in (c.get("checks") or {}).items():
            w = chk["word"]
            word_counts[w] = word_counts.get(w, 0) + 1
            if w == "fails, new":
                fails_new.append({"case": cname, "check": chk_name, "value": chk.get("value"), "limit": chk.get("limit")})
            elif w == "fails, known and worse":
                fails_known_and_worse.append({"case": cname, "check": chk_name, "value": chk.get("value"), "limit": chk.get("limit")})

    passing_checks = word_counts.get("passes", 0) + word_counts.get("passes, was failing", 0)
    checks = {
        "zero_fails_new": len(fails_new) == 0,
        "zero_new_early_stops": len(early_stops) == 0,
        "passing_checks_ge_37": passing_checks >= FULL_SET_MIN_PASSING_CHECKS,
    }
    return {
        "status": "done",
        "candidate": winner,
        "passed": all(checks.values()),
        "checks": checks,
        "passing_checks": passing_checks,
        "word_counts": {k: v for k, v in word_counts.items() if v > 0},
        "case_statuses": case_statuses,
        "film_stop_times_s": film_stop_times,
        "fails_new": fails_new,
        "fails_known_and_worse": fails_known_and_worse,
        "early_stops": early_stops,
        "options_asked": (raw.get("options") or {}).get("asked"),
    }


def compute_verdict(
    stage1a_p1_passed: bool,
    stage1a_healthy: bool,
    stage1a_p2: dict[str, Any],
    stage1b: dict[str, Any],
    stage2: dict[str, Any],
) -> tuple[str, str | None]:
    if not stage1a_healthy or not stage1a_p1_passed:
        return "failed", None
    selected = next(
        (cid for cid in CANDIDATE_ORDER if stage1a_p2.get(cid, {}).get("passed") and stage1b.get(cid, {}).get("passed")),
        None,
    )
    if selected is not None and stage2.get("status") == "done" and stage2.get("passed"):
        return "pass_sprint_055", selected
    return "pass_2c1_only", selected


def collect_raw_manifest(out: pathlib.Path) -> dict[str, str]:
    manifest: dict[str, str] = {}
    if not out.is_dir():
        return manifest
    for p in sorted(out.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(out).as_posix()
        if rel.endswith((".json", ".csv", ".bin", ".txt", ".log", ".md")):
            manifest[rel] = sha256_file(p)
    return manifest


def render_slices(out: pathlib.Path, result: dict[str, Any], png_path: pathlib.Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 3, figsize=(15.5, 9.2))
    show_cand = result.get("selected_candidate") or next(
        (cid for cid in CANDIDATE_ORDER if result.get("stage1b", {}).get(cid)), "C_041_M3"
    )

    # Panel 1: mixed_2mm 2D x-y slice
    ax = axes[0, 0]
    m_states = sorted((out / f"stage1a/{show_cand}_2").glob("record.state_*.bin"))
    if not m_states:
        m_states = sorted((out / "stage1a/B2").glob("record.state_*.bin"))
    if m_states:
        _, f = judges.read_saved(m_states[-1])
        pos, vel = f[:, :3], f[:, 3:6]
        spd = np.linalg.norm(vel, axis=1)
        z_mid = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - z_mid) <= 0.004
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=1.8, cmap="turbo", vmin=0, vmax=2.0)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"mixed_2mm ({show_cand}) 2D slice", fontsize=9.5)
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "mixed_2mm state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 2: splash_4mm 2D x-y slice (END state!)
    ax = axes[0, 1]
    sp_watch = sorted((out / "full_set/splash_4mm/watch").glob("state_*.bin"))
    if sp_watch:
        t_sp, arr = judges.m109().read_state(sp_watch[-1])
        pos, spd = arr[:, :3], np.linalg.norm(arr[:, 3:6], axis=1)
        z_mid = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - z_mid) <= 0.006
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=3.0, cmap="turbo", vmin=0, vmax=2.0)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"splash_4mm ({show_cand}, t={t_sp:.3f}s)", fontsize=9.5)
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        sp_states = sorted((out / f"stage1b_{show_cand}/splash_4mm/states").glob("*.bin"))
        if sp_states:
            hdr, f = judges.read_saved(sp_states[-1])
            t_sp = float(hdr.get("time_s", 0.0))
            pos, spd = f[:, :3], np.linalg.norm(f[:, 3:6], axis=1)
            z_mid = float(np.median(pos[:, 2]))
            sel = np.abs(pos[:, 2] - z_mid) <= 0.006
            sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=3.0, cmap="turbo", vmin=0, vmax=2.0)
            plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
            ax.set_title(f"splash_4mm ({show_cand}, t={t_sp:.3f}s)", fontsize=9.5)
            ax.set_xlabel("x [mm]")
            ax.set_ylabel("y [mm]")
            ax.set_aspect("equal", adjustable="box")
        else:
            ax.text(0.5, 0.5, "splash_4mm state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 3: jet_032 2D x-y slice (END state)
    ax = axes[0, 2]
    jet_states = sorted((out / f"stage1b_{show_cand}/jet_032/record_states").glob("state_*.bin"))
    if not jet_states:
        jet_states = sorted((out / "full_set/jet_032/record_states").glob("state_*.bin"))
    if jet_states:
        t_j, arr = judges.m109().read_state(jet_states[-1])
        spd = np.linalg.norm(arr[:, 3:6], axis=1)
        z_mid = float(np.median(arr[:, 2]))
        sel = np.abs(arr[:, 2] - z_mid) <= 0.005
        sc = ax.scatter(arr[sel, 0] * 1e3, arr[sel, 1] * 1e3, c=spd[sel], s=2.2, cmap="turbo", vmin=0, vmax=6.0)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"jet_032 ({show_cand}, t={t_j:.3f}s)", fontsize=9.5)
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "jet_032 state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 4: rest_edges_4mm 2D x-y slice (END state)
    ax = axes[1, 0]
    re_states = sorted((out / f"stage1b_{show_cand}/rest_edges_order_0/states").glob("*.bin"))
    if re_states:
        hdr, f = judges.read_saved(re_states[-1])
        pos = f[:, :3]
        c0 = hdr["case"]["sound_speed_m_s"]
        rho0 = hdr["case"]["density_kg_m3"]
        p_pa = (c0 ** 2) * (f[:, 6] - rho0)
        z_mid = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - z_mid) <= 0.006
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=p_pa[sel], s=3.0, cmap="viridis", vmin=-200, vmax=800)
        plt.colorbar(sc, ax=ax, label="p [Pa]", fraction=0.046)
        ax.set_title(f"rest_edges_4mm ({show_cand}) 2D slice", fontsize=9.5)
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "rest_edges_4mm state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 5: Per-stage timing breakdown (Base A vs 2C-1 B vs show_cand)
    ax = axes[1, 1]
    p1 = result.get("stage1a_part1", {})
    p2 = result.get("stage1a_part2", {})
    top_stages = ["fluid_rates", "second_density_rate", "shift", "map_rates", "map_sums", "shift_projection", "map_guard"]
    if p1.get("status") == "done":
        y = np.arange(len(top_stages))
        a_vals = [p1["stage_comparison"][k]["A_ms"] for k in top_stages]
        b_vals = [p1["stage_comparison"][k]["B_ms"] for k in top_stages]
        c_vals = [p2.get(show_cand, {}).get("stages_ms_per_step", {}).get(k, 0.0) for k in top_stages]
        ax.barh(y - 0.25, a_vals, height=0.24, label="Base 809ca27", color="#4c78a8")
        ax.barh(y, b_vals, height=0.24, label="2C-1 (2C-2 reverted)", color="#f58518")
        ax.barh(y + 0.25, c_vals, height=0.24, label=show_cand, color="#54a24b")
        ax.set_yticks(y)
        ax.set_yticklabels(top_stages, fontsize=8)
        ax.invert_yaxis()
        ax.set_xlabel("ms / step")
        ax.set_title(f"mixed_2mm Stages (2C-1={p1['speedup_gpu_h_per_s']:.3f}x)", fontsize=9.5)
        ax.legend(fontsize=7.5)
        ax.grid(axis="x", alpha=0.3)

    # Panel 6: Decision 0033 GPU-h/s summary bar chart
    ax = axes[1, 2]
    if p1.get("status") == "done":
        labels = ["Base A", "2C-1 B", "0.41 M3", "0.41 M2", "0.41 M1", "0.31 M3"]
        vals = [
            p1["mean_A_gpu_h_per_s"],
            p1["mean_B_gpu_h_per_s"],
            p2.get("C_041_M3", {}).get("mean_gpu_h_per_s", 0.0),
            p2.get("C_041_M2", {}).get("mean_gpu_h_per_s", 0.0),
            p2.get("C_041_M1", {}).get("mean_gpu_h_per_s", 0.0),
            p2.get("C_031_M3", {}).get("mean_gpu_h_per_s", 0.0),
        ]
        colors = ["#4c78a8", "#f58518", "#2ca02c", "#54a24b", "#72b7b2", "#eeca3b"]
        bars = ax.bar(labels, vals, color=colors)
        ax.axhline(LIMIT_TARGET_GPU_H_PER_S, color="red", linestyle="--", linewidth=1.3, label="Target <= 0.550")
        for bar, v in zip(bars, vals):
            if v > 0:
                ax.text(bar.get_x() + bar.get_width() / 2, v + 0.015, f"{v:.3f}", ha="center", va="bottom", fontsize=8)
        ax.set_ylim(0, max(1.05, max(vals) * 1.18))
        ax.set_ylabel("GPU-h / simulated s")
        ax.set_title(f"RTX A2000 GPU-h/s ({result['verdict']})", fontsize=9.5)
        ax.tick_params(axis="x", labelsize=8)
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)

    fig.suptitle(f"M1-115 R26/A111: Revert 2C-2 + Official <= 0.550 GPU-h/s Gate — Verdict: {result['verdict']}", fontsize=11, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(png_path, dpi=140)
    plt.close(fig)


def render_table_md(result: dict[str, Any]) -> str:
    lines = [
        f"# M1-115 R26/A111 Tables — Verdict: `{result['verdict']}`",
        "",
        f"*{NOTE}.*",
        "",
        "## Stage 1a Part 1 — Lever `2C-1` Isolated (`2C-2` Reverted, `mixed_2mm`, `cfl = 0.25, M = 1`, `1996` steps)",
        "",
    ]
    p1 = result["stage1a_part1"]
    if p1.get("status") == "done":
        lines += [
            "| Run | Steps | Loop [s] | M ps/s | GPU-h/s | VRAM [MiB] | Torque [N m] | `fluid_rates` | `2nd_drho` | `map_rates` | `map_guard` | `map_sums` | `shift_proj` | `shift` |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for k in STAGE1A_RUN_NAMES:
            r = p1["runs"][k]
            st = r["stages_ms_per_step"]
            lines.append(
                f"| `{k}` | {r['steps']} | {r['loop_s']:.3f} | {r['m_psps']:.4f} | {r['gpu_h_per_s']:.4f} | {r['peak_vram_mib']:.1f} | {r['torque_nm']:.5f} | "
                f"{st['fluid_rates']:.3f} | {st['second_density_rate']:.3f} | {st['map_rates']:.3f} | {st['map_guard']:.3f} | {st['map_sums']:.3f} | {st['shift_projection']:.3f} | {st['shift']:.3f} |"
            )
        lines += [
            "",
            f"- **Mean A (`809ca27`):** `{p1['mean_A_gpu_h_per_s']:.5f} GPU-h/s` (`{p1['mean_A_m_psps']:.4f} M ps/s`, noise `{p1['repeat_noise_A_pct']:.2f}%`)",
            f"- **Mean B (`2C-1`, `2C-2` reverted):** `{p1['mean_B_gpu_h_per_s']:.5f} GPU-h/s` (`{p1['mean_B_m_psps']:.4f} M ps/s`, noise `{p1['repeat_noise_B_pct']:.2f}%`)",
            f"- **Speedup:** `{p1['speedup_gpu_h_per_s']:.4f}x` (`Δtorque = {p1['delta_torque_pct']:+.4f}%`, max VRAM `{p1['max_vram_mib']:.1f} MiB`, passed = `{p1['passed']}`)",
            "",
            "## Stage 1a Part 2 — Sprint Candidates (`mixed_2mm`, 2 Warm Repeats Each)",
            "",
            "| Candidate | `cfl` | `M` | Steps | Mean GPU-h/s | Speedup vs `A` | Noise [%] | `Δtorque` vs `A` [%] | VRAM [MiB] | `<= 0.550` & Gates |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
        for cid in CANDIDATE_ORDER:
            c = result["stage1a_part2"][cid]
            if c.get("status") != "done":
                lines.append(f"| `{cid}` | - | - | - | - | - | - | - | - | {c.get('status')} |")
                continue
            lines.append(
                f"| `{cid}` | {c['cfl']:.2f} | {c['shift_interval_steps']} | {c['runs']['r1']['steps']} | **{c['mean_gpu_h_per_s']:.4f}** | "
                f"{c['speedup_vs_A']:.3f}x | {c['repeat_noise_pct']:.2f}% | {c['delta_torque_vs_A_pct']:+.3f}% | {c['max_vram_mib']:.1f} | {'PASS' if c['passed'] else 'FAIL'} |"
            )

    if result.get("stage1b"):
        lines += [
            "",
            "## Stage 1b — Quick Equal-Accuracy Candidate Selection (5 Gates)",
            "",
            "| Candidate | `jet_032` | `tank_h40` (5 ord) | `rest_edges` (4 ord) | `splash_4mm` | `fall_4mm` | Stage 1b |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for cid, s1b in result["stage1b"].items():
            cs = s1b["cases"]
            def fmt(k: str) -> str:
                st = cs[k].get("status")
                if st != "done":
                    return "SKIP"
                return "PASS" if cs[k]["passed"] else "FAIL"
            lines.append(
                f"| `{cid}` | {fmt('jet_032')} | {fmt('tank_h40')} | {fmt('rest_edges_4mm')} | {fmt('splash_4mm')} | {fmt('fall_4mm')} | "
                f"{'PASS' if s1b['passed'] else 'FAIL'} ({s1b['pass_count']}/5) |"
            )

    s2 = result.get("stage2_full_set") or {}
    if s2.get("status") == "done":
        lines += [
            "",
            f"## Stage 2 — Official `run.py full` Equal-Accuracy Gate (`{s2.get('candidate')}`)",
            "",
            "| Metric | Value |",
            "| --- | --- |",
            f"| Passing checks (`passes` + `passes, was failing`) | `{s2['passing_checks']}` |",
            f"| `fails, new` | `{len(s2['fails_new'])}` |",
            f"| `fails, known and worse` (`scatter = 0` rounding shifts) | `{len(s2['fails_known_and_worse'])}` |",
            f"| New early stops | `{len(s2['early_stops'])}` |",
            f"| `film_roll` / `film_thin` stop times [s] | `{s2['film_stop_times_s'].get('film_roll')}` / `{s2['film_stop_times_s'].get('film_thin')}` |",
            f"| Stage 2 gate passed | `{s2['passed']}` |",
        ]
    return "\n".join(lines) + "\n"


def render_summary_md(result: dict[str, Any]) -> str:
    p1 = result["stage1a_part1"]
    s2 = result.get("stage2_full_set") or {}
    sel = result.get("selected_candidate")
    lines = [
        "# M1-115 Time-Step Sprint Lane 3 (Revert `2C-2` + `run.py --with` + Official `<= 0.550 GPU-h/s` Full-Set Gate) — R26/A111",
        "",
        f"**Authorship & status:** {NOTE}. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `{CANONICAL_RAW_DIR}`.",
        "",
        f"## Overall Pre-Committed Verdict: `{result['verdict']}`",
        "",
        f"![M1-115 R26/A111 2D spatial particle slices and timing summary]({SLICE_FILENAME})",
        "",
    ]
    if p1.get("status") == "done":
        lines.append(
            f"- **Stage 1a Part 1 (`2C-1` isolated, `2C-2` reverted, `cfl = 0.25, M = 1`):** `passed = {p1['passed']}` — "
            f"`{p1['mean_A_gpu_h_per_s']:.4f} -> {p1['mean_B_gpu_h_per_s']:.4f} GPU-h/s` "
            f"(`{p1['speedup_gpu_h_per_s']:.4f}x` speedup, `Δtorque = {p1['delta_torque_pct']:+.4f}%`, "
            f"repeat noise `A={p1['repeat_noise_A_pct']:.2f}% / B={p1['repeat_noise_B_pct']:.2f}%`)."
        )
    if sel:
        c = result["stage1a_part2"][sel]
        lines.append(
            f"- **Selected Stage 1b winner:** `{sel}` (`cfl = {c['cfl']:.2f}, M = {c['shift_interval_steps']}`, "
            f"`{c['mean_gpu_h_per_s']:.4f} GPU-h/s`, `{c['speedup_vs_A']:.3f}x` vs `A`, 5/5 Stage 1b PASS)."
        )
    else:
        lines.append("- **Selected Stage 1b winner:** none.")
    if s2.get("status") == "done":
        lines.append(
            f"- **Stage 2 official `run.py full`:** `passed = {s2['passed']}` — "
            f"`{s2['passing_checks']}` passing checks, `{len(s2['fails_new'])}` `fails, new`, "
            f"`{len(s2['fails_known_and_worse'])}` `fails, known and worse`, `{len(s2['early_stops'])}` new early stops "
            f"(word counts: `{json.dumps(s2['word_counts'], sort_keys=True)}`)."
        )
    lines += [
        "",
        "See [table.md](table.md) for per-stage timings and per-case gates, and [result.json](result.json) for the full `raw_sha256` manifest.",
    ]
    return "\n".join(lines) + "\n"


def judge(out: pathlib.Path, repo_out: pathlib.Path, do_render: bool) -> dict[str, Any]:
    s = small_run.load_set()
    p1 = evaluate_stage1a_part1(out)
    mean_a_tq = p1.get("mean_A_torque_nm") if p1.get("status") == "done" else None
    mean_a_ghs = p1.get("mean_A_gpu_h_per_s") if p1.get("status") == "done" else None
    p2 = evaluate_stage1a_part2(out, mean_a_tq, mean_a_ghs)

    s1b: dict[str, Any] = {}
    for cid in CANDIDATE_ORDER:
        if (out / f"stage1b_{cid}").is_dir():
            s1b[cid] = evaluate_stage1b_candidate(s, out, cid)

    selected_preview = next(
        (cid for cid in CANDIDATE_ORDER if p2.get(cid, {}).get("passed") and s1b.get(cid, {}).get("passed")),
        None,
    )
    s2 = evaluate_stage2_full_set(out, selected_preview)

    healthy = p1.get("status") == "done" and bool(p1.get("checks", {}).get("all_healthy", False))
    verdict, selected = compute_verdict(bool(p1.get("passed", False)), healthy, p2, s1b, s2)

    result = {
        "assignment": "R26/A111",
        "note": NOTE,
        "canonical_raw_dir": CANONICAL_RAW_DIR,
        "verdict": verdict,
        "selected_candidate": selected,
        "stage1a_part1": p1,
        "stage1a_part2": p2,
        "stage1b": s1b,
        "stage2_full_set": s2,
        "raw_sha256": collect_raw_manifest(out),
    }
    repo_out.mkdir(parents=True, exist_ok=True)
    (repo_out / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    (repo_out / "table.md").write_text(render_table_md(result))
    (repo_out / "SUMMARY.md").write_text(render_summary_md(result))
    if do_render:
        render_slices(out, result, repo_out / SLICE_FILENAME)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("prepare-stage1a")
    p.add_argument("out", type=pathlib.Path)

    p = sub.add_parser("qualifying-candidates")
    p.add_argument("out", type=pathlib.Path)

    p = sub.add_parser("prepare-stage1b")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--candidate", choices=list(CANDIDATE_ORDER), required=True)

    p = sub.add_parser("check-stage1b-case")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--candidate", choices=list(CANDIDATE_ORDER), required=True)
    p.add_argument("--case", choices=list(STAGE1B_CASES), required=True)

    p = sub.add_parser("selected-winner")
    p.add_argument("out", type=pathlib.Path)

    p = sub.add_parser("run-scene")
    p.add_argument("prog", type=pathlib.Path)
    p.add_argument("case_json", type=pathlib.Path)
    p.add_argument("run_dir", type=pathlib.Path)
    p.add_argument("--save-every", type=float, default=None)
    p.add_argument("--resume", type=pathlib.Path, default=None)

    p = sub.add_parser("shuffle-rest-edges")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--candidate", choices=list(CANDIDATE_ORDER), required=True)
    p.add_argument("--seed", type=int, required=True)

    p = sub.add_parser("judge")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--repo-out", type=pathlib.Path, default=HERE)
    p.add_argument("--render-slices", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "prepare-stage1a":
        prepare_stage1a(args.out)
    elif args.cmd == "qualifying-candidates":
        p1 = evaluate_stage1a_part1(args.out)
        p2 = evaluate_stage1a_part2(args.out, p1.get("mean_A_torque_nm"), p1.get("mean_A_gpu_h_per_s"))
        for cid in CANDIDATE_ORDER:
            if p2.get(cid, {}).get("passed"):
                print(cid)
    elif args.cmd == "prepare-stage1b":
        prepare_stage1b(args.out, args.candidate)
    elif args.cmd == "check-stage1b-case":
        res = evaluate_stage1b_case(small_run.load_set(), args.out, args.candidate, args.case)
        print("PASS" if res.get("passed") else "FAIL")
        return 0 if res.get("passed") else 1
    elif args.cmd == "selected-winner":
        s = small_run.load_set()
        p1 = evaluate_stage1a_part1(args.out)
        p2 = evaluate_stage1a_part2(args.out, p1.get("mean_A_torque_nm"), p1.get("mean_A_gpu_h_per_s"))
        for cid in CANDIDATE_ORDER:
            if p2.get(cid, {}).get("passed") and (args.out / f"stage1b_{cid}").is_dir():
                if evaluate_stage1b_candidate(s, args.out, cid)["passed"]:
                    spec = CANDIDATES[cid]
                    print(f"{cid} {spec['cfl']} {spec['shift_interval_steps']}")
                    return 0
        print("NONE")
    elif args.cmd == "run-scene":
        run_scene_cmd(args.prog, args.case_json, args.run_dir, args.save_every, args.resume)
    elif args.cmd == "shuffle-rest-edges":
        print(shuffle_rest_edges_state(args.out, args.candidate, args.seed))
    elif args.cmd == "judge":
        res = judge(args.out, args.repo_out, args.render_slices)
        print(f"verdict={res['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
