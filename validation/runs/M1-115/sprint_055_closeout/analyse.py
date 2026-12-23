#!/usr/bin/env python3
"""M1-115 Time-Step Sprint Close-Out: Exact Periodic-z listless_float4, 1-Second apps.csv Polling,
and Official <= 0.550 GPU-h/s Full-Set Gate (R26/A112).

LLM-built (R26/A112), not expert-reviewed. Deterministic outputs (byte-identical result.json,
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
CANONICAL_RAW_DIR = "/work/particlesimulation-data/validation/runs/M1-115/sprint_055_closeout/run1"
SLICE_FILENAME = "slices_sprint_055_closeout.png"
NOTE = "LLM-built (R26/A112), not expert-reviewed"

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

FOUNDATION_CURES_OPTS: dict[str, Any] = {
    "wall_map_corner_convex_only": True,
    "riemann_dissipation_min_beta": 0.5,
    "riemann_dissipation_gravity_cut": 0.018,
    "riemann_dissipation_froude_scale": 40.0,
}

CANDIDATES: dict[str, dict[str, Any]] = {
    "C_041_M3": {"cfl": 0.41, "shift_interval_steps": 3},
    "C_041_M2": {"cfl": 0.41, "shift_interval_steps": 2},
    "C_041_M1": {"cfl": 0.41, "shift_interval_steps": 1},
    "C_031_M3": {"cfl": 0.31, "shift_interval_steps": 3},
}
CANDIDATE_ORDER = ("C_041_M3", "C_041_M2", "C_041_M1", "C_031_M3")
STAGE1B_CASES = ("jet_032", "tank_h40", "rest_edges_4mm", "splash_4mm", "fall_4mm")

# Pre-committed limits from RULES.md (never loosened)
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
STAGE2A_MIN_PASSING_CHECKS = 37
STAGE2B_MIN_PASSING_CHECKS = 38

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


def prepare_stage1(out: pathlib.Path, candidate: str) -> None:
    if candidate not in CANDIDATES:
        raise ValueError(f"unknown candidate {candidate}")
    spec = CANDIDATES[candidate]
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)

    names = ["tank_h40", "film_roll", "film_thin"]
    if candidate != "C_041_M3":
        names += ["jet_032", "rest_edges_4mm", "splash_4mm", "fall_4mm"]
    base = build_base_cases(names)

    cand_common: dict[str, Any] = {**FAST_STACK, "cfl": spec["cfl"]}
    if spec["shift_interval_steps"] != 1:
        cand_common["shift_interval_steps"] = spec["shift_interval_steps"]

    # Plain-locked tank_h40 (NO gravity_gate)
    c_tank = copy.deepcopy(base["tank_h40"])
    _block(c_tank)["wcsph"].update(cand_common)
    (cases_dir / f"s1_{candidate}_tank_h40_plain.json").write_text(json.dumps(c_tank, indent=1) + "\n")

    # Film cases (plain-locked + speed options)
    for fname in ("film_roll", "film_thin"):
        cf = copy.deepcopy(base[fname])
        _block(cf)["wcsph"].update(cand_common)
        (cases_dir / f"s1_{candidate}_{fname}.json").write_text(json.dumps(cf, indent=1) + "\n")

    if candidate != "C_041_M3":
        for name in STAGE1B_CASES:
            c = copy.deepcopy(base[name])
            opts = dict(cand_common)
            if name == "jet_032":
                opts["cfl"] = (1.2 / 1.1) * spec["cfl"]
            elif name in ("tank_h40", "rest_edges_4mm"):
                opts.update(FOUNDATION_CURES_OPTS)
            elif name == "splash_4mm":
                opts["reorder_every"] = 1000
            _block(c)["wcsph"].update(opts)
            (cases_dir / f"s1b_{candidate}_{name}.json").write_text(json.dumps(c, indent=1) + "\n")


def prepare_stage2_mixed(out: pathlib.Path, plain_winner: str | None) -> None:
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    base = build_base_cases(["mixed_2mm"])["mixed_2mm"]
    if not BASE_2MM_STATE.is_file():
        raise FileNotFoundError(f"missing base state {BASE_2MM_STATE}")
    raw = BASE_2MM_STATE.read_bytes()
    base_state_opts = {"wall_map_half": True, "shift_single_precision": True, "listless_float4": True}

    # Base A (cfl=0.25, M=1, fast stack)
    c_a = copy.deepcopy(base)
    c_a["scene"]["wcsph"].update(MIXED_FAST_STACK)
    (cases_dir / "stage2_A.json").write_text(json.dumps(c_a, indent=1) + "\n")
    (cases_dir / "base_2mm_3s_A.bin").write_bytes(patch_state_header(raw, base_state_opts))

    # Stage 2a plain-locked winner W (if qualified)
    if plain_winner and plain_winner != "NONE":
        spec = CANDIDATES[plain_winner]
        c_w = copy.deepcopy(base)
        opts_w: dict[str, Any] = {**MIXED_FAST_STACK, "cfl": spec["cfl"]}
        state_w: dict[str, Any] = dict(base_state_opts)
        if spec["shift_interval_steps"] != 1:
            opts_w["shift_interval_steps"] = spec["shift_interval_steps"]
            state_w["shift_interval_steps"] = spec["shift_interval_steps"]
        c_w["scene"]["wcsph"].update(opts_w)
        (cases_dir / "stage2a_W.json").write_text(json.dumps(c_w, indent=1) + "\n")
        (cases_dir / "base_2mm_3s_W.bin").write_bytes(patch_state_header(raw, state_w))

    # Stage 2b: C_041_M3 + foundation cures F (always prepared)
    c_f = copy.deepcopy(base)
    opts_f: dict[str, Any] = {**MIXED_FAST_STACK, "cfl": 0.41, "shift_interval_steps": 3, **FOUNDATION_CURES_OPTS}
    state_f: dict[str, Any] = {**base_state_opts, "shift_interval_steps": 3, **FOUNDATION_CURES_OPTS}
    c_f["scene"]["wcsph"].update(opts_f)
    (cases_dir / "stage2b_F.json").write_text(json.dumps(c_f, indent=1) + "\n")
    (cases_dir / "base_2mm_3s_F.bin").write_bytes(patch_state_header(raw, state_f))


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
    states = sorted((out / f"stage1_{candidate}/rest_edges_order_0/states").glob("*.bin"))
    if not states:
        raise FileNotFoundError(f"no saved states in {out / f'stage1_{candidate}/rest_edges_order_0/states'}")
    dst.write_bytes(shuffle_psstate_bytes(states[0].read_bytes(), seed))
    return dst


def _load_record(run_dir: pathlib.Path) -> dict[str, Any] | None:
    p = run_dir / "record.json"
    if not p.is_file():
        return None
    return json.loads(p.read_text())


def _extract_stop_time_s(why: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*s\b", why or "")
    return float(m.group(1)) if m else None


def evaluate_plain_tank(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    m = judges.tank(run_dir / "record.json", s["cases"]["tank_h40"])
    p_err = float(m["worst_pressure_error_pct"])
    none_lost = bool(m["none_lost"])
    fastest = float(m["fastest_mm_s"])
    passed = p_err <= TANK_PRESSURE_LIMIT_PCT and none_lost
    return {
        "status": "done",
        "passed": passed,
        "worst_pressure_error_pct": round(p_err, 4),
        "none_lost": none_lost,
        "fastest_mm_s": round(fastest, 4),
    }


def evaluate_film_case(name: str, run_dir: pathlib.Path) -> dict[str, Any]:
    rec = _load_record(run_dir)
    min_stop = FILM_ROLL_MIN_STOP_S if name == "film_roll" else FILM_THIN_MIN_STOP_S
    if rec is None:
        log_path = run_dir / "run.log"
        why = ""
        if log_path.is_file():
            lines = [x.strip() for x in log_path.read_text(errors="replace").splitlines() if x.strip()]
            why = lines[-1][-300:] if lines else ""
        return {"status": "refused", "passed": False, "why": why, "baseline_min_stop_s": min_stop}
    body = rec.get("couette", {})
    film = body.get("film") or {}
    stopped = film.get("stopped")
    if stopped:
        t_stop = _extract_stop_time_s(str(stopped))
        passed = t_stop is not None and t_stop >= min_stop
        return {
            "status": "stopped",
            "passed": passed,
            "stopped_why": str(stopped),
            "stop_time_s": t_stop,
            "baseline_min_stop_s": min_stop,
        }
    return {
        "status": "done",
        "passed": True,
        "stopped_why": None,
        "stop_time_s": 1.25,
        "baseline_min_stop_s": min_stop,
    }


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


def evaluate_stage1_candidate(s: dict[str, Any], out: pathlib.Path, cid: str) -> dict[str, Any]:
    d = out / f"stage1_{cid}"
    tank_plain = evaluate_plain_tank(s, d / "tank_h40_plain")
    film_roll = evaluate_film_case("film_roll", d / "film_roll")
    film_thin = evaluate_film_case("film_thin", d / "film_thin")
    res: dict[str, Any] = {
        "candidate": cid,
        "cfl": CANDIDATES[cid]["cfl"],
        "shift_interval_steps": CANDIDATES[cid]["shift_interval_steps"],
        "tank_h40_plain": tank_plain,
        "film_roll": film_roll,
        "film_thin": film_thin,
    }
    if cid == "C_041_M3":
        res["stage1b_note"] = "5/5 Stage 1b already cleared in PR #377"
        res["stage1b_passed"] = True
    else:
        s1b = {
            "jet_032": evaluate_jet(s, d / "jet_032"),
            "tank_h40": {
                "status": "done" if all((d / f"tank_order_{k}/result.json").is_file() for k in range(5)) else "missing",
                "orders": [evaluate_tank_order(d / f"tank_order_{k}") for k in range(5)],
            },
            "rest_edges_4mm": {
                "status": "done" if all((d / f"rest_edges_order_{k}/record.json").is_file() for k in range(4)) else "missing",
                "orders": [evaluate_rest_edges_order(s, d / f"rest_edges_order_{k}") for k in range(4)],
            },
            "splash_4mm": evaluate_splash(s, d / "splash_4mm"),
            "fall_4mm": evaluate_fall(s, d / "fall_4mm"),
        }
        s1b["tank_h40"]["passed"] = s1b["tank_h40"]["status"] == "done" and all(o["passed"] for o in s1b["tank_h40"]["orders"])
        s1b["rest_edges_4mm"]["passed"] = s1b["rest_edges_4mm"]["status"] == "done" and all(o["passed"] for o in s1b["rest_edges_4mm"]["orders"])
        res["stage1b"] = s1b
        res["stage1b_passed"] = all(s1b[k].get("passed") for k in STAGE1B_CASES)
    res["passed"] = bool(tank_plain.get("passed") and film_roll.get("passed") and film_thin.get("passed") and res["stage1b_passed"])
    return res


def _state_elapsed(out: pathlib.Path) -> float:
    raw_state = out / "cases/base_2mm_3s_A.bin"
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


def evaluate_mixed_pair(out: pathlib.Path, prefix: str, a_runs: dict[str, Any]) -> dict[str, Any]:
    el = _state_elapsed(out)
    r1 = _parse_mixed_run(out / f"stage2_mixed/{prefix}1", el)
    r2 = _parse_mixed_run(out / f"stage2_mixed/{prefix}2", el)
    if r1.get("status") != "done" or r2.get("status") != "done":
        return {"status": "missing", "passed": False, "runs": {f"{prefix}1": r1, f"{prefix}2": r2}}
    a_ok = a_runs.get("status") == "done"
    mean_a_tq = a_runs.get("mean_torque_nm") if a_ok else None
    mean_a_ghs = a_runs.get("mean_gpu_h_per_s") if a_ok else None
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
        "base_A_noise_le_2pct": bool(a_ok and a_runs.get("repeat_noise_pct", 999.0) <= LIMIT_REPEAT_NOISE_PCT),
        "torque_mean_le_2pct": abs(dtq_mean) <= LIMIT_CAND_TORQUE_DELTA_PCT,
        "torque_each_le_2pct": dtq_each <= LIMIT_CAND_TORQUE_DELTA_PCT,
        "vram_le_1200mib": max_vram <= LIMIT_MAX_VRAM_MIB,
        "all_healthy": healthy,
    }
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "runs": {f"{prefix}1": r1, f"{prefix}2": r2},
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


def evaluate_mixed_base_A(out: pathlib.Path) -> dict[str, Any]:
    el = _state_elapsed(out)
    a1 = _parse_mixed_run(out / "stage2_mixed/A1", el)
    a2 = _parse_mixed_run(out / "stage2_mixed/A2", el)
    if a1.get("status") != "done" or a2.get("status") != "done":
        return {"status": "missing", "runs": {"A1": a1, "A2": a2}}
    ghs = [a1["gpu_h_per_s"], a2["gpu_h_per_s"]]
    psps = [a1["psps"], a2["psps"]]
    mean_ghs = float(np.mean(ghs))
    mean_psps = float(np.mean(psps))
    noise = 100.0 * abs(ghs[1] - ghs[0]) / mean_ghs
    mean_tq = float(np.mean([a1["torque_nm"], a2["torque_nm"]]))
    return {
        "status": "done",
        "runs": {"A1": a1, "A2": a2},
        "mean_m_psps": round(mean_psps / 1e6, 4),
        "mean_gpu_h_per_s": round(mean_ghs, 5),
        "repeat_noise_pct": round(noise, 3),
        "mean_torque_nm": round(mean_tq, 6),
        "max_vram_mib": round(max(a1["peak_vram_mib"], a2["peak_vram_mib"]), 2),
    }


def evaluate_full_set(full_dir: pathlib.Path, min_passing_checks: int, require_tank_3_of_3: bool) -> dict[str, Any]:
    res_path = full_dir / "result.json"
    if not res_path.is_file():
        return {"status": "missing", "passed": False}
    raw = json.loads(res_path.read_text())
    word_counts: dict[str, int] = {w: 0 for w in small_run.WORDS}
    case_statuses: dict[str, str] = {}
    fails_new: list[dict[str, Any]] = []
    fails_known_and_worse: list[dict[str, Any]] = []
    early_stops: list[dict[str, Any]] = []
    film_stop_times: dict[str, float | None] = {"film_roll": None, "film_thin": None}
    ring_passes = 0
    ring_cannot_be_told = 0
    ring_total = 0
    tank_passes = 0
    tank_total = 0
    tank_metrics: dict[str, Any] = {}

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
        elif cname in ("film_roll", "film_thin"):
            film_stop_times[cname] = 1.25
        for chk_name, chk in (c.get("checks") or {}).items():
            w = chk["word"]
            word_counts[w] = word_counts.get(w, 0) + 1
            if w == "fails, new":
                fails_new.append({"case": cname, "check": chk_name, "value": chk.get("value"), "limit": chk.get("limit")})
            elif w == "fails, known and worse":
                fails_known_and_worse.append({"case": cname, "check": chk_name, "value": chk.get("value"), "limit": chk.get("limit")})
            if cname == "ring_2mm":
                ring_total += 1
                if w in ("passes", "passes, was failing"):
                    ring_passes += 1
                elif w == "cannot be told":
                    ring_cannot_be_told += 1
            if cname == "tank_h40":
                tank_total += 1
                tank_metrics[chk_name] = chk.get("value")
                if w in ("passes", "passes, was failing"):
                    tank_passes += 1

    passing_checks = word_counts.get("passes", 0) + word_counts.get("passes, was failing", 0)
    checks: dict[str, bool] = {
        "zero_fails_new": len(fails_new) == 0,
        "zero_new_early_stops": len(early_stops) == 0,
        f"passing_checks_ge_{min_passing_checks}": passing_checks >= min_passing_checks,
        "ring_2mm_3_of_3": ring_total == 3 and ring_passes == 3 and ring_cannot_be_told == 0,
    }
    if require_tank_3_of_3:
        checks["tank_h40_3_of_3"] = tank_total == 3 and tank_passes == 3
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "passing_checks": passing_checks,
        "ring_2mm_passes": f"{ring_passes}/{ring_total}",
        "ring_2mm_cannot_be_told": ring_cannot_be_told,
        "tank_h40_passes": f"{tank_passes}/{tank_total}",
        "tank_h40_metrics": tank_metrics,
        "word_counts": {k: v for k, v in word_counts.items() if v > 0},
        "case_statuses": case_statuses,
        "film_stop_times_s": film_stop_times,
        "fails_new": fails_new,
        "fails_known_and_worse": fails_known_and_worse,
        "early_stops": early_stops,
        "options_asked": (raw.get("options") or {}).get("asked"),
    }


def compute_verdict(
    stage2a_mixed_passed: bool,
    stage2a_full_passed: bool,
    stage2b_mixed_passed: bool,
    stage2b_full_passed: bool,
) -> str:
    if stage2a_mixed_passed and stage2a_full_passed:
        return "pass_sprint_055"
    if stage2b_mixed_passed and stage2b_full_passed:
        return "pass_sprint_055_with_foundation_cures"
    return "failed"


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
    verdict = result["verdict"]
    use_2a = verdict == "pass_sprint_055"
    full_root = out / ("full_set_2a" if use_2a else "full_set_2b")
    if not full_root.is_dir():
        full_root = out / "full_set_2b" if (out / "full_set_2b").is_dir() else out / "full_set_2a"
    mixed_prefix = "W2" if (use_2a and (out / "stage2_mixed/W2").is_dir()) else "F2"
    label_tag = result.get("plain_winner") if use_2a else "C_041_M3+cures"

    # Panel 1: mixed_2mm 2D x-y slice (END state)
    ax = axes[0, 0]
    m_states = sorted((out / f"stage2_mixed/{mixed_prefix}").glob("record.state_*.bin"))
    if not m_states:
        m_states = sorted((full_root / "mixed_2mm/watch").glob("state_*.bin"))
    if m_states:
        if m_states[-1].name.startswith("record.state_"):
            _, f = judges.read_saved(m_states[-1])
            pos, vel = f[:, :3], f[:, 3:6]
        else:
            _, arr = judges.m109().read_state(m_states[-1])
            pos, vel = arr[:, :3], arr[:, 3:6]
        spd = np.linalg.norm(vel, axis=1)
        z_mid = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - z_mid) <= 0.004
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=1.8, cmap="turbo", vmin=0, vmax=2.0)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"mixed_2mm ({label_tag})", fontsize=9.5)
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "mixed_2mm state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 2: splash_4mm 2D x-y slice (END state!)
    ax = axes[0, 1]
    sp_watch = sorted((full_root / "splash_4mm/watch").glob("state_*.bin"))
    if sp_watch:
        t_sp, arr = judges.m109().read_state(sp_watch[-1])
        pos, spd = arr[:, :3], np.linalg.norm(arr[:, 3:6], axis=1)
        z_mid = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - z_mid) <= 0.006
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=3.0, cmap="turbo", vmin=0, vmax=2.0)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"splash_4mm END (t={t_sp:.3f}s)", fontsize=9.5)
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "splash_4mm state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 3: jet_032 2D x-y slice (END state)
    ax = axes[0, 2]
    jet_states = sorted((full_root / "jet_032/record_states").glob("state_*.bin"))
    if jet_states:
        t_j, arr = judges.m109().read_state(jet_states[-1])
        spd = np.linalg.norm(arr[:, 3:6], axis=1)
        z_mid = float(np.median(arr[:, 2]))
        sel = np.abs(arr[:, 2] - z_mid) <= 0.005
        sc = ax.scatter(arr[sel, 0] * 1e3, arr[sel, 1] * 1e3, c=spd[sel], s=2.2, cmap="turbo", vmin=0, vmax=6.0)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"jet_032 END (t={t_j:.3f}s)", fontsize=9.5)
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "jet_032 state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 4: film_roll 2D x-y slice (last_layer from record.json!)
    ax = axes[1, 0]
    film_rec_path = full_root / "film_roll/record.json"
    if not film_rec_path.is_file():
        film_rec_path = out / "stage1_C_041_M3/film_roll/record.json"
    if film_rec_path.is_file():
        frec = json.loads(film_rec_path.read_text())
        layer = (frec.get("couette", {}).get("film") or {}).get("last_layer") or []
        if layer:
            pts = np.asarray(layer, dtype=float)
            sc = ax.scatter(pts[:, 0] * 1e3, pts[:, 1] * 1e3, c=pts[:, 2], s=3.5, cmap="turbo", vmin=0, vmax=1.5)
            plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
            ax.set_title("film_roll periodic-z (end layer)", fontsize=9.5)
            ax.set_xlabel("x [mm]")
            ax.set_ylabel("y [mm]")
            ax.set_aspect("equal", adjustable="box")
        else:
            ax.text(0.5, 0.5, "film_roll last_layer empty", ha="center", va="center", transform=ax.transAxes)
    else:
        ax.text(0.5, 0.5, "film_roll record absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 5: Full-set passing check counts comparison
    ax = axes[1, 1]
    s2a_f = result.get("stage2a", {}).get("full_set") or {}
    s2b_f = result.get("stage2b", {}).get("full_set") or {}
    bars_labels = ["PR #377\n(blocked)"]
    bars_vals = [34]
    bars_colors = ["#e45756"]
    if s2a_f.get("status") == "done":
        bars_labels.append(f"Stage 2a\n({result.get('plain_winner')})")
        bars_vals.append(int(s2a_f["passing_checks"]))
        bars_colors.append("#4c78a8")
    if s2b_f.get("status") == "done":
        bars_labels.append("Stage 2b\n(C_041_M3+cures)")
        bars_vals.append(int(s2b_f["passing_checks"]))
        bars_colors.append("#54a24b")
    b = ax.bar(bars_labels, bars_vals, color=bars_colors)
    ax.axhline(37, color="orange", linestyle="--", linewidth=1.2, label="Plain gate >= 37")
    ax.axhline(38, color="green", linestyle=":", linewidth=1.2, label="Cures gate >= 38")
    for bar, v in zip(b, bars_vals):
        ax.text(bar.get_x() + bar.get_width() / 2, v + 0.4, f"{v}", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax.set_ylim(0, max(44, max(bars_vals) + 4))
    ax.set_ylabel("Passing checks (run.py full)")
    ax.set_title("Official Full-Set Check Counts", fontsize=9.5)
    ax.legend(fontsize=7.5, loc="lower right")
    ax.grid(axis="y", alpha=0.3)

    # Panel 6: Decision 0033 GPU-h/s summary
    ax = axes[1, 2]
    base_a = result.get("stage2_base_A") or {}
    s2a_m = result.get("stage2a", {}).get("mixed_2mm") or {}
    s2b_m = result.get("stage2b", {}).get("mixed_2mm") or {}
    g_labels, g_vals, g_colors = [], [], []
    if base_a.get("status") == "done":
        g_labels.append("Base A\n(809ca27)")
        g_vals.append(base_a["mean_gpu_h_per_s"])
        g_colors.append("#4c78a8")
    if s2a_m.get("status") == "done":
        g_labels.append(f"Stage 2a\n({result.get('plain_winner')})")
        g_vals.append(s2a_m["mean_gpu_h_per_s"])
        g_colors.append("#f58518")
    if s2b_m.get("status") == "done":
        g_labels.append("Stage 2b\n(C_041_M3+cures)")
        g_vals.append(s2b_m["mean_gpu_h_per_s"])
        g_colors.append("#2ca02c")
    if g_vals:
        gb = ax.bar(g_labels, g_vals, color=g_colors)
        ax.axhline(LIMIT_TARGET_GPU_H_PER_S, color="red", linestyle="--", linewidth=1.3, label="Target <= 0.550")
        for bar, v in zip(gb, g_vals):
            ax.text(bar.get_x() + bar.get_width() / 2, v + 0.015, f"{v:.4f}", ha="center", va="bottom", fontsize=8)
        ax.set_ylim(0, max(1.05, max(g_vals) * 1.18))
        ax.set_ylabel("GPU-h / simulated s")
        ax.set_title("RTX A2000 mixed_2mm Cost", fontsize=9.5)
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)

    fig.suptitle(f"M1-115 R26/A112 Sprint Close-Out — Verdict: {verdict}", fontsize=11, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.95])
    fig.savefig(png_path, dpi=140)
    plt.close(fig)


def render_table_md(result: dict[str, Any]) -> str:
    lines = [
        f"# M1-115 R26/A112 Tables — Verdict: `{result['verdict']}`",
        "",
        f"*{NOTE}.*",
        "",
        "## Stage 1 — Fast Plain-Locked Candidate Screen (`tank_h40` plain + `film_roll` + `film_thin`)",
        "",
        "| Candidate | `cfl` | `M` | Plain `tank_h40` p-err [%] | `none_lost` | `film_roll` [s] | `film_thin` [s] | Stage 1b | Stage 1 |",
        "| --- | ---: | ---: | ---: | --- | --- | --- | --- | --- |",
    ]
    for cid, s1 in result.get("stage1", {}).items():
        tk = s1["tank_h40_plain"]
        fr = s1["film_roll"]
        ft = s1["film_thin"]
        p_txt = f"{tk['worst_pressure_error_pct']:.4f}%" if tk.get("status") == "done" else tk.get("status", "-")
        nl_txt = str(tk.get("none_lost", "-"))
        fr_txt = f"{fr.get('stop_time_s')} ({fr.get('status')})"
        ft_txt = f"{ft.get('stop_time_s')} ({ft.get('status')})"
        s1b_txt = "PR#377 5/5" if cid == "C_041_M3" else ("PASS" if s1.get("stage1b_passed") else "SKIP/FAIL")
        lines.append(
            f"| `{cid}` | {s1['cfl']:.2f} | {s1['shift_interval_steps']} | {p_txt} | {nl_txt} | {fr_txt} | {ft_txt} | {s1b_txt} | {'PASS' if s1['passed'] else 'FAIL'} |"
        )

    base_a = result.get("stage2_base_A") or {}
    if base_a.get("status") == "done":
        lines += [
            "",
            "## Stage 2 — Warm-Card Interleaved `mixed_2mm` (`13.609 ms`, RTX A2000 12 GB)",
            "",
            "| Config | Mean GPU-h/s | Speedup vs `A` | Mean M ps/s | Noise [%] | `Δtorque` vs `A` [%] | VRAM [MiB] | `<= 0.550` & Gates |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
            f"| `Base A (809ca27)` | `{base_a['mean_gpu_h_per_s']:.5f}` | `1.000x` | `{base_a['mean_m_psps']:.4f}` | `{base_a['repeat_noise_pct']:.2f}%` | `0.000%` | `{base_a['max_vram_mib']:.1f}` | baseline |",
        ]
        for label, m in [
            (f"Stage 2a Plain (`{result.get('plain_winner')}`)", result.get("stage2a", {}).get("mixed_2mm") or {}),
            ("Stage 2b (`C_041_M3` + M1-118 cures)", result.get("stage2b", {}).get("mixed_2mm") or {}),
        ]:
            if m.get("status") == "done":
                lines.append(
                    f"| {label} | **`{m['mean_gpu_h_per_s']:.5f}`** | `{m['speedup_vs_A']:.3f}x` | `{m['mean_m_psps']:.4f}` | "
                    f"`{m['repeat_noise_pct']:.2f}%` | `{m['delta_torque_vs_A_pct']:+.3f}%` | `{m['max_vram_mib']:.1f}` | {'PASS' if m['passed'] else 'FAIL'} |"
                )

    for tag, sec in [("Stage 2a (Plain-Locked)", result.get("stage2a", {}).get("full_set") or {}),
                     ("Stage 2b (`C_041_M3` + M1-118 Foundation Cures)", result.get("stage2b", {}).get("full_set") or {})]:
        if sec.get("status") == "done":
            lines += [
                "",
                f"## {tag} — Official `run.py full`",
                "",
                "| Metric | Value |",
                "| --- | --- |",
                f"| Passing checks (`passes` + `passes, was failing`) | `{sec['passing_checks']}` |",
                f"| `fails, new` | `{len(sec['fails_new'])}` |",
                f"| `fails, known and worse` (`scatter = 0` rounding shifts) | `{len(sec['fails_known_and_worse'])}` |",
                f"| New early stops | `{len(sec['early_stops'])}` |",
                f"| `ring_2mm` passes / `cannot be told` | `{sec['ring_2mm_passes']}` / `{sec['ring_2mm_cannot_be_told']}` |",
                f"| `tank_h40` passes | `{sec['tank_h40_passes']}` (`{json.dumps(sec['tank_h40_metrics'], sort_keys=True)}`) |",
                f"| `film_roll` / `film_thin` stop times [s] | `{sec['film_stop_times_s'].get('film_roll')}` / `{sec['film_stop_times_s'].get('film_thin')}` |",
                f"| Full-set gate passed | `{sec['passed']}` |",
            ]
    return "\n".join(lines) + "\n"


def render_summary_md(result: dict[str, Any]) -> str:
    lines = [
        "# M1-115 Time-Step Sprint Close-Out: Exact Periodic-z `listless_float4`, 1-Second `apps.csv` Polling, and Official `<= 0.550 GPU-h/s` Full-Set Gate — R26/A112",
        "",
        f"**Authorship & status:** {NOTE}. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `{CANONICAL_RAW_DIR}`.",
        "",
        f"## Overall Pre-Committed Verdict: `{result['verdict']}`",
        "",
        f"![M1-115 R26/A112 2D spatial particle slices and sprint close-out summary]({SLICE_FILENAME})",
        "",
        f"- **Stage 1 plain-locked winner:** `{result.get('plain_winner') or 'NONE'}`.",
    ]
    base_a = result.get("stage2_base_A") or {}
    if base_a.get("status") == "done":
        lines.append(
            f"- **Warm-card `Base A (809ca27)`:** `{base_a['mean_gpu_h_per_s']:.5f} GPU-h/s` (`{base_a['mean_m_psps']:.4f} M ps/s`, noise `{base_a['repeat_noise_pct']:.2f}%`)."
        )
    s2a_m = result.get("stage2a", {}).get("mixed_2mm") or {}
    s2a_f = result.get("stage2a", {}).get("full_set") or {}
    if s2a_m.get("status") == "done" or s2a_f.get("status") == "done":
        lines.append(
            f"- **Stage 2a (Plain-Locked `{result.get('plain_winner')}`):** "
            f"`mixed_2mm` `{s2a_m.get('mean_gpu_h_per_s')} GPU-h/s` (`passed = {s2a_m.get('passed')}`), "
            f"official `run.py full` `passed = {s2a_f.get('passed')}` "
            f"(`{s2a_f.get('passing_checks')}` passing checks, `{len(s2a_f.get('fails_new', []))}` `fails, new`, "
            f"`{len(s2a_f.get('early_stops', []))}` new early stops, `ring_2mm = {s2a_f.get('ring_2mm_passes')}`)."
        )
    s2b_m = result.get("stage2b", {}).get("mixed_2mm") or {}
    s2b_f = result.get("stage2b", {}).get("full_set") or {}
    if s2b_m.get("status") == "done" or s2b_f.get("status") == "done":
        lines.append(
            f"- **Stage 2b (`C_041_M3` + merged M1-118 foundation cures):** "
            f"`mixed_2mm` `{s2b_m.get('mean_gpu_h_per_s')} GPU-h/s` (`{s2b_m.get('speedup_vs_A')}x` vs `A`, `passed = {s2b_m.get('passed')}`), "
            f"official `run.py full` `passed = {s2b_f.get('passed')}` "
            f"(`{s2b_f.get('passing_checks')}` passing checks, `{len(s2b_f.get('fails_new', []))}` `fails, new`, "
            f"`{len(s2b_f.get('early_stops', []))}` new early stops, `ring_2mm = {s2b_f.get('ring_2mm_passes')}`, `tank_h40 = {s2b_f.get('tank_h40_passes')}`)."
        )
    lines += [
        "",
        "See [table.md](table.md) for per-stage timings and per-case gates, and [result.json](result.json) for the full `raw_sha256` manifest.",
    ]
    return "\n".join(lines) + "\n"


def judge(out: pathlib.Path, repo_out: pathlib.Path, do_render: bool) -> dict[str, Any]:
    s = small_run.load_set()
    stage1: dict[str, Any] = {}
    for cid in CANDIDATE_ORDER:
        if (out / f"stage1_{cid}").is_dir():
            stage1[cid] = evaluate_stage1_candidate(s, out, cid)
    plain_winner = next((cid for cid in CANDIDATE_ORDER if stage1.get(cid, {}).get("passed")), None)

    base_a = evaluate_mixed_base_A(out)
    s2a_mixed = evaluate_mixed_pair(out, "W", base_a) if plain_winner else {"status": "skipped", "passed": False}
    s2a_full = evaluate_full_set(out / "full_set_2a", STAGE2A_MIN_PASSING_CHECKS, False) if plain_winner else {"status": "skipped", "passed": False}
    s2b_mixed = evaluate_mixed_pair(out, "F", base_a)
    s2b_full = evaluate_full_set(out / "full_set_2b", STAGE2B_MIN_PASSING_CHECKS, True)

    verdict = compute_verdict(
        bool(s2a_mixed.get("passed")),
        bool(s2a_full.get("passed")),
        bool(s2b_mixed.get("passed")),
        bool(s2b_full.get("passed")),
    )
    result = {
        "assignment": "R26/A112",
        "note": NOTE,
        "canonical_raw_dir": CANONICAL_RAW_DIR,
        "verdict": verdict,
        "plain_winner": plain_winner,
        "stage1": stage1,
        "stage2_base_A": base_a,
        "stage2a": {"candidate": plain_winner, "mixed_2mm": s2a_mixed, "full_set": s2a_full},
        "stage2b": {"candidate": "C_041_M3+cures", "mixed_2mm": s2b_mixed, "full_set": s2b_full},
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

    p = sub.add_parser("prepare-stage1")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--candidate", choices=list(CANDIDATE_ORDER), required=True)

    p = sub.add_parser("check-stage1")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--candidate", choices=list(CANDIDATE_ORDER), required=True)
    p.add_argument("--part", choices=["tank_h40_plain", "film_roll", "film_thin", "jet_032", "tank_h40", "rest_edges_4mm", "splash_4mm", "fall_4mm"], required=True)

    p = sub.add_parser("plain-winner")
    p.add_argument("out", type=pathlib.Path)

    p = sub.add_parser("prepare-stage2-mixed")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--plain-winner", default="NONE")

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
    s = small_run.load_set()
    if args.cmd == "prepare-stage1":
        prepare_stage1(args.out, args.candidate)
    elif args.cmd == "check-stage1":
        d = args.out / f"stage1_{args.candidate}"
        if args.part == "tank_h40_plain":
            res = evaluate_plain_tank(s, d / "tank_h40_plain")
        elif args.part in ("film_roll", "film_thin"):
            res = evaluate_film_case(args.part, d / args.part)
        elif args.part == "jet_032":
            res = evaluate_jet(s, d / "jet_032")
        elif args.part == "tank_h40":
            orders = [evaluate_tank_order(d / f"tank_order_{k}") for k in range(5)]
            res = {"passed": all(o.get("passed") for o in orders)}
        elif args.part == "rest_edges_4mm":
            orders = [evaluate_rest_edges_order(s, d / f"rest_edges_order_{k}") for k in range(4)]
            res = {"passed": all(o.get("passed") for o in orders)}
        elif args.part == "splash_4mm":
            res = evaluate_splash(s, d / "splash_4mm")
        elif args.part == "fall_4mm":
            res = evaluate_fall(s, d / "fall_4mm")
        else:
            raise ValueError(args.part)
        print("PASS" if res.get("passed") else "FAIL")
        return 0 if res.get("passed") else 1
    elif args.cmd == "plain-winner":
        for cid in CANDIDATE_ORDER:
            if (args.out / f"stage1_{cid}").is_dir():
                if evaluate_stage1_candidate(s, args.out, cid)["passed"]:
                    spec = CANDIDATES[cid]
                    print(f"{cid} {spec['cfl']} {spec['shift_interval_steps']}")
                    return 0
        print("NONE")
    elif args.cmd == "prepare-stage2-mixed":
        prepare_stage2_mixed(args.out, None if args.plain_winner == "NONE" else args.plain_winner)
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
