#!/usr/bin/env python3
"""M1-118 Foundation Close-Out: B3_B1 Wall-Jet Barrier + listless.cu __fdividef Speed Recovery + Step-Averaged body_loads (R26/A108).

LLM-built (R26/A108), not expert-reviewed. Deterministic outputs (byte-identical result.json,
table.md, SUMMARY.md across consecutive runs; zero absolute worktree paths).
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import pathlib
import struct
import subprocess
import sys
import tempfile
from typing import Any

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SMALL_SET_DIR = ROOT / "validation/metrics/small_set"
JET_CAUSE_SCRIPT = ROOT / "validation/runs/M1-118/jet_pressure_cause/analyse.py"
REORDER_SCRIPT = ROOT / "validation/runs/M1-118/still_water/reorder_state.py"
BASE_2MM_STATE = pathlib.Path("/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin")
CANONICAL_RAW_DIR = "/work/particlesimulation-data/validation/runs/M1-118/jet_barrier_and_speed/run1"
SLICE_FILENAME = "slices_jet_barrier_and_speed.png"
NOTE = "LLM-built (R26/A108), not expert-reviewed"

sys.path[:0] = [str(SMALL_SET_DIR)]
import judges  # type: ignore  # noqa: E402
import run as small_run  # type: ignore  # noqa: E402

# Stage 1 B3_B1 candidates (all overlay SCHEME.json)
B3_B1_COMMON: dict[str, Any] = {
    "wall_density_prescribed_velocity": True,
    "density_reset_two_sided_below_ksum": 0.90,
    "wall_map_corner_convex_only": True,
}

CANDIDATES: dict[str, dict[str, Any]] = {
    "b1": {
        "label": "#1 Primary B3_B1 (r=0.48, k=0.02, p=2, damp=0.25)",
        "wcsph": {
            **B3_B1_COMMON,
            "wall_barrier_spacings": 0.48,
            "wall_barrier_stiffness": 0.02,
            "wall_barrier_exponent": 2,
            "wall_barrier_damping": 0.25,
        },
    },
    "b2": {
        "label": "#2 Fallback B3_B1 (r=0.45, k=0.05, p=3, damp=0.25)",
        "wcsph": {
            **B3_B1_COMMON,
            "wall_barrier_spacings": 0.45,
            "wall_barrier_stiffness": 0.05,
            "wall_barrier_exponent": 3,
            "wall_barrier_damping": 0.25,
        },
    },
}

GRAVITY_GATE_OPTS: dict[str, Any] = {
    "wall_map_corner_convex_only": True,
    "riemann_dissipation_min_beta": 0.50,
    "riemann_dissipation_gravity_cut": 0.018,
    "riemann_dissipation_froude_scale": 40.0,
}

LOCKED_SPEED_OPTS: dict[str, Any] = {
    "wall_map_corner_convex_only": False,
    "riemann_dissipation_min_beta": 0.0,
    "riemann_dissipation_gravity_cut": 0.0,
    "riemann_dissipation_froude_scale": 0.0,
}

LISTLESS_OPTS: dict[str, Any] = {
    "listless_float4": True,
    "wall_map_reach_test": True,
    "shift_single_precision": True,
}

PART2B_STACK: dict[str, Any] = {
    "reorder_every": 1000,
    "wall_map_reach_test": True,
    "wall_map_half": True,
    "shift_single_precision": True,
    "listless_float4": True,
}

PART2B_RUN_NAMES = ("A1", "B1", "A2", "B2")

# Pre-committed limits from RULES.md (never loosened)
BASE_SPLASH_TORQUE = 0.1447
JET_STD_T_LIMIT = 0.02
JET_GUARD_LIMIT = 50_000
RING_RHO_MAX_LIMIT = 892.0
TANK_FASTEST_LIMIT_MM_S = 9.9
TANK_PRESSURE_LIMIT_PCT = 2.0
TANK_PARTICLES = 64_000
LIMIT_REPEAT_NOISE_PCT = 2.0
LIMIT_MIN_SPEED_RATIO = 0.97
LIMIT_MAX_GPU_H_PER_S = 1.15
LIMIT_TORQUE_DELTA_PCT = 2.0
LIMIT_MAX_RUNAWAYS = 1
LIMIT_MAX_VRAM_MIB = 1200.0

KEY_STAGES = (
    "fluid_rates",
    "second_density_rate",
    "shift",
    "map_rates",
    "map_sums",
    "shift_projection",
    "map_guard",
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

_jet_cause_mod = None


def load_jet_cause():
    global _jet_cause_mod
    if _jet_cause_mod is None:
        spec = importlib.util.spec_from_file_location("m118_jet_pressure_cause_analyse", JET_CAUSE_SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _jet_cause_mod = mod
    return _jet_cause_mod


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
    """Patch PSSTATE v2 header `wcsph` keys in exact alphabetical order, updating `case_fnv1a64` and FNV-1a checksum."""
    if raw[:8] != b"PSSTATE\0" or struct.unpack("<I", raw[8:12])[0] != 2:
        raise ValueError("saved state is not PSSTATE format 2")
    if struct.unpack("<Q", raw[-8:])[0] != fnv1a64(raw[:-8]):
        raise ValueError("saved state checksum is damaged")
    head_len = struct.unpack("<Q", raw[12:20])[0]
    head = raw[20 : 20 + head_len]
    rest = raw[20 + head_len : -8]

    header_obj = json.loads(head)
    old_hash = header_obj["case_fnv1a64"].encode("ascii")
    at = head.index(b'"case":') + 7
    _, case_str_len = json.JSONDecoder().raw_decode(head[at:].decode("utf-8"))
    case_bytes = head[at : at + len(head[at:].decode("utf-8")[:case_str_len].encode("utf-8"))]
    if f"{fnv1a64(case_bytes):016x}".encode("ascii") != old_hash:
        raise ValueError("case_fnv1a64 in saved state does not match case JSON")

    w_marker = b'"wcsph":{'
    w_start = case_bytes.index(w_marker) + len(w_marker)
    w_obj_len = json.JSONDecoder().raw_decode(case_bytes[w_start - 1 :].decode("utf-8"))[1]
    w_end = w_start - 1 + len(case_bytes[w_start - 1 :].decode("utf-8")[:w_obj_len].encode("utf-8")) - 1
    w_inner = case_bytes[w_start:w_end]

    existing_keys = list(header_obj["case"]["wcsph"].keys())
    new_w_inner = w_inner
    dec = json.JSONDecoder()
    for k, v in sorted(wcsph_extra.items()):
        if k == "wall_map_reach_test":
            continue
        if k == "wall_barrier_exponent" and v == 2:
            continue
        key_token = f'"{k}":'.encode("utf-8")
        val_json = json.dumps(v, separators=(",", ":")).encode("utf-8")
        if key_token in new_w_inner:
            idx = new_w_inner.index(key_token) + len(key_token)
            _, vlen = dec.raw_decode(new_w_inner[idx:].decode("utf-8"))
            vbytes_len = len(new_w_inner[idx:].decode("utf-8")[:vlen].encode("utf-8"))
            new_w_inner = new_w_inner[:idx] + val_json + new_w_inner[idx + vbytes_len :]
        else:
            if v is False or v == 0.0:
                continue
            entry = key_token + val_json
            after = next((ek for ek in sorted(existing_keys) if ek > k), None)
            if after is not None:
                anchor = f'"{after}":'.encode("utf-8")
                idx = new_w_inner.index(anchor)
                new_w_inner = new_w_inner[:idx] + entry + b"," + new_w_inner[idx:]
            else:
                new_w_inner = new_w_inner + b"," + entry
            existing_keys.append(k)

    new_case = case_bytes[:w_start] + new_w_inner + case_bytes[w_end:]
    new_hash = f"{fnv1a64(new_case):016x}".encode("ascii")
    if head.count(old_hash) != 1:
        raise ValueError("case_fnv1a64 appears more than once in header")
    new_head = (head[:at] + new_case + head[at + len(case_bytes) :]).replace(old_hash, new_hash)
    body = raw[:12] + struct.pack("<Q", len(new_head)) + new_head + rest
    return body + struct.pack("<Q", fnv1a64(body))


def prepare_stage1(out: pathlib.Path, candidate: str) -> None:
    if candidate not in CANDIDATES:
        raise ValueError(f"unknown candidate {candidate}")
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    opts = CANDIDATES[candidate]["wcsph"]
    base = build_base_cases(["jet_032", "splash_4mm", "ring_2mm", "fall_4mm"])
    for name in ("jet_032", "splash_4mm", "ring_2mm", "fall_4mm"):
        c = copy.deepcopy(base[name])
        _block(c)["wcsph"].update(opts)
        (cases_dir / f"{candidate}_{name}.json").write_text(json.dumps(c, indent=1) + "\n")


def prepare_stage2a(out: pathlib.Path, candidate: str) -> None:
    if candidate not in CANDIDATES:
        raise ValueError(f"unknown candidate {candidate}")
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    combined = {**CANDIDATES[candidate]["wcsph"], **GRAVITY_GATE_OPTS}
    base = build_base_cases(["tank_h40", "rest_edges_4mm", "jet_032", "splash_4mm"])

    for name in ("tank_h40", "rest_edges_4mm"):
        c = copy.deepcopy(base[name])
        _block(c)["wcsph"].update(combined)
        (cases_dir / f"s2a_{candidate}_{name}.json").write_text(json.dumps(c, indent=1) + "\n")

    c_jll = copy.deepcopy(base["jet_032"])
    _block(c_jll)["wcsph"].update({**combined, **LISTLESS_OPTS})
    (cases_dir / f"s2a_{candidate}_jet_032_listless.json").write_text(json.dumps(c_jll, indent=1) + "\n")

    c_sp_inst = copy.deepcopy(base["splash_4mm"])
    _block(c_sp_inst)["wcsph"].update(combined)
    c_sp_inst["scene"]["step_average_body_loads"] = False
    (cases_dir / f"s2a_{candidate}_splash_4mm_instant.json").write_text(json.dumps(c_sp_inst, indent=1) + "\n")

    c_sp_avg = copy.deepcopy(base["splash_4mm"])
    _block(c_sp_avg)["wcsph"].update(combined)
    c_sp_avg["scene"]["step_average_body_loads"] = True
    (cases_dir / f"s2a_{candidate}_splash_4mm_stepavg.json").write_text(json.dumps(c_sp_avg, indent=1) + "\n")


def prepare_stage2b(out: pathlib.Path, candidate: str) -> None:
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    base = build_base_cases(["mixed_2mm"])["mixed_2mm"]

    b_physics = {**GRAVITY_GATE_OPTS}
    if candidate in CANDIDATES:
        b_physics.update(CANDIDATES[candidate]["wcsph"])

    a_case_opts = {**PART2B_STACK, **LOCKED_SPEED_OPTS}
    a_state_opts = {"wall_map_half": True, "shift_single_precision": True, "listless_float4": True}

    b_case_opts = {**PART2B_STACK, **b_physics}
    b_state_opts = {**b_physics, "wall_map_half": True, "shift_single_precision": True, "listless_float4": True}

    for name, case_opts in [("part2b_A", a_case_opts), ("part2b_B", b_case_opts)]:
        c = copy.deepcopy(base)
        c["scene"]["wcsph"].update(case_opts)
        (cases_dir / f"{name}.json").write_text(json.dumps(c, indent=1) + "\n")

    if not BASE_2MM_STATE.is_file():
        raise FileNotFoundError(f"missing base state {BASE_2MM_STATE}")
    raw = BASE_2MM_STATE.read_bytes()
    (cases_dir / "base_2mm_3s_part2b_A.bin").write_bytes(patch_state_header(raw, a_state_opts))
    (cases_dir / "base_2mm_3s_part2b_B.bin").write_bytes(patch_state_header(raw, b_state_opts))
    meta = {"part2b_candidate": candidate, "b_physics_opts": b_physics}
    (cases_dir / "part2b_meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")


def run_scene_cmd(prog: pathlib.Path, case_json: pathlib.Path, run_dir: pathlib.Path, save_every: float | None, resume: pathlib.Path | None) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    cmd = [str(prog), "run", str(case_json), "--out", str(run_dir / "record.json")]
    if save_every is not None:
        (run_dir / "states").mkdir(parents=True, exist_ok=True)
        cmd += ["--save-dir", str(run_dir / "states"), "--save-every", str(save_every)]
    if resume is not None:
        cmd += ["--resume", str(resume), "--allow-other-revision"]
    subprocess.run(cmd, check=True)


def shuffle_rest_edges_state(out: pathlib.Path, candidate: str, seed: int) -> pathlib.Path:
    dst = out / "cases" / f"s2a_{candidate}_rest_edges_order_{seed}.bin"
    if dst.is_file():
        return dst
    states = sorted((out / f"stage2a_{candidate}/rest_edges_order_0/states").glob("*.bin"))
    if not states:
        raise FileNotFoundError(f"no saved states in {out / f'stage2a_{candidate}/rest_edges_order_0/states'}")
    subprocess.run([sys.executable, "-I", str(REORDER_SCRIPT), str(states[0]), str(dst), "--shuffle", str(seed)], check=True)
    return dst


def evaluate_jet(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "jet_032", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    rec = leg["record"]
    db = rec["dam_break"]
    m_judge = judges.jet(run_dir, s["cases"]["jet_032"], rec)
    jc = load_jet_cause()
    st_res = jc.analyse_jet_run(run_dir, "jet")
    clamped_mean = float(st_res["clamped_mean"])
    signed_mean = float(st_res["signed_mean"])
    std_t = float(st_res["std_t_signed"])
    judge_f = m_judge.get("force_over_momentum_flux")
    clumps = float(m_judge.get("clumps_pct", 100.0))
    behind = int(m_judge.get("most_behind_plate_at_a_saved_time", 999))
    guard_uses = int(db.get("wall_map_guard", {}).get("uses", 0))
    wall_s = float(db.get("wall_time_s", rec.get("elapsed_wall_time_s", 0.0)))

    checks = {
        "clamped_band": 0.95 <= clamped_mean <= 1.05,
        "signed_band": 0.95 <= signed_mean <= 1.05,
        "std_t_level": std_t < JET_STD_T_LIMIT,
        "guard_target": guard_uses < JET_GUARD_LIMIT,
        "behind_zero": behind == 0,
        "clumps_zero": clumps == 0.0,
    }
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "judge_force": round(float(judge_f), 6) if judge_f is not None else None,
        "clamped_force": round(clamped_mean, 6),
        "signed_force": round(signed_mean, 6),
        "std_t_signed": round(std_t, 6),
        "clumps_pct": round(clumps, 4),
        "most_behind_plate": behind,
        "guard_uses": guard_uses,
        "wall_time_s": round(wall_s, 3),
    }


def _torque_series_stats(rec: dict[str, Any]) -> dict[str, Any]:
    bodies = rec.get("scene", {}).get("body_loads", {}).get("bodies", [])
    if not bodies:
        return {}
    series = bodies[0].get("series", [])
    late = [float(r[2]) for r in series if float(r[0]) >= 0.02]
    if not late:
        late = [float(r[2]) for r in series]
    arr = np.asarray(late, dtype=float)
    mean = float(np.mean(arr)) if len(arr) else 0.0
    std = float(np.std(arr)) if len(arr) else 0.0
    cv_pct = 100.0 * std / abs(mean) if abs(mean) > 1e-12 else 0.0
    peak_spike_pct = 100.0 * float(np.max(np.abs(arr - mean))) / abs(mean) if len(arr) and abs(mean) > 1e-12 else 0.0
    return {
        "n_late_samples": len(late),
        "late_mean_nm": round(mean, 6),
        "late_std_nm": round(std, 6),
        "late_cv_pct": round(cv_pct, 4),
        "late_max_dev_pct": round(peak_spike_pct, 4),
        "step_averaged": bool(rec.get("scene", {}).get("body_loads", {}).get("step_averaged", False)),
    }


def evaluate_splash(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "splash_4mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    rec = leg["record"]
    sc = rec["scene"]
    m = small_run.figures(s, "splash_4mm", run_dir, leg)
    torque_delta_pct = 100.0 * (m["torque_nm"] - BASE_SPLASH_TORQUE) / BASE_SPLASH_TORQUE
    checks = {
        "sump_scatter_pa": m["sump_scatter_pa"] < 100.0,
        "runaways": m["runaways"] == 0,
        "torque_band": 0.1 <= m["torque_nm"] <= 0.2,
        "torque_within_5pct_locked": abs(torque_delta_pct) <= 5.0,
        "late_bath_spread_pct": m["late_bath_spread_pct"] < 0.5,
        "put_back_limit": m["put_back_pct"] <= 0.161,
        "ledger_closes": bool(m["ledger_closes"]),
        "program_checks": bool(m["program_checks"]),
    }
    # Count canonical 9/9 checks from small_set cases.json
    case_checks = s["cases"]["splash_4mm"]["checks"]
    canonical_pass = 0
    for chk_name, spec_chk in case_checks.items():
        val = m.get(chk_name)
        ok = False
        if isinstance(spec_chk, dict):
            if "exact" in spec_chk:
                ok = val == spec_chk["exact"]
            elif "max" in spec_chk:
                ok = val is not None and val <= spec_chk["max"]
            elif "min" in spec_chk and "max" in spec_chk:
                ok = val is not None and spec_chk["min"] <= val <= spec_chk["max"]
            elif "band" in spec_chk:
                ok = val is not None and spec_chk["band"][0] <= val <= spec_chk["band"][1]
        if ok:
            canonical_pass += 1
    guard = sc.get("wall_map_guard", {})
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "canonical_checks_passed": canonical_pass,
        "canonical_checks_total": len(case_checks),
        "metrics": m,
        "torque_delta_pct": round(torque_delta_pct, 4),
        "guard_uses": int(guard.get("uses", 0)),
        "torque_series_stats": _torque_series_stats(rec),
        "wall_time_s": round(float(rec.get("elapsed_wall_time_s", 0.0)), 3),
    }


def evaluate_ring(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "ring_2mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    rec = leg["record"]
    c = rec["couette"]
    m = small_run.figures(s, "ring_2mm", run_dir, leg)
    rho_range = c.get("final_density_range_kg_m3", [None, None])
    rho_max = float(rho_range[1]) if rho_range and rho_range[1] is not None else None
    guard_uses = int(c.get("wall_map_guard", {}).get("uses", 0))
    checks = {
        "drag_band": 0.75 <= m["drag_D_14ms"] <= 1.25,
        "deepest": m["deepest_oil_in_wall_spacings"] <= 0.5,
        "oil_inside_gap": bool(m["oil_inside_gap"]),
        "rho_max_limit": rho_max is not None and rho_max < RING_RHO_MAX_LIMIT,
        "guard_zero": guard_uses == 0,
    }
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": m,
        "rho_max_kg_m3": round(rho_max, 4) if rho_max is not None else None,
        "guard_uses": guard_uses,
    }


def evaluate_fall(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "fall_4mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    m = small_run.figures(s, "fall_4mm", run_dir, leg)
    checks = {
        "folded_excess_points": m["folded_excess_points"] < 3.0,
        "clumps_zero": m["clumps_pct"] == 0.0,
        "deepest_zero": m["deepest_oil_in_wall_spacings"] == 0.0,
    }
    return {"status": "done", "passed": all(checks.values()), "checks": checks, "metrics": m}


def evaluate_stage1_candidate(s: dict[str, Any], out: pathlib.Path, cand_id: str) -> dict[str, Any]:
    cdir = out / f"stage1_{cand_id}"
    res = {
        "jet_032": evaluate_jet(s, cdir / "jet_032"),
        "splash_4mm": evaluate_splash(s, cdir / "splash_4mm"),
        "ring_2mm": evaluate_ring(s, cdir / "ring_2mm"),
        "fall_4mm": evaluate_fall(s, cdir / "fall_4mm"),
    }
    passed = all(res[k]["passed"] for k in ("jet_032", "splash_4mm", "ring_2mm", "fall_4mm"))
    return {
        "id": cand_id,
        "label": CANDIDATES[cand_id]["label"],
        "wcsph": CANDIDATES[cand_id]["wcsph"],
        "passed": passed,
        "pass_count": sum(1 for k in res if res[k]["passed"]),
        "cases": res,
    }


def decide_stage1_fallback(out: pathlib.Path) -> str:
    s = small_run.load_set()
    b1 = evaluate_stage1_candidate(s, out, "b1")
    return "pass:b1" if b1["passed"] else "fallback:b2"


def select_stage2(out: pathlib.Path) -> str:
    s = small_run.load_set()
    if evaluate_stage1_candidate(s, out, "b1")["passed"]:
        return "b1"
    if (out / "stage1_b2").is_dir() and evaluate_stage1_candidate(s, out, "b2")["passed"]:
        return "b2"
    return "none"


def evaluate_tank_order(run_dir: pathlib.Path) -> dict[str, Any]:
    res_path = run_dir / "result.json"
    if not res_path.is_file():
        return {"status": "missing", "passed": False}
    r = json.loads(res_path.read_text())
    fastest = 1000.0 * float(r["fastest_at_end_m_s"])
    p_samples = r.get("pressure_samples") or []
    p_err = 100.0 * max(abs(float(x["relative_error"])) for x in p_samples) if p_samples else float("nan")
    inside = int(r["inside_tank"])
    guard = int((r.get("wall_map_guard") or {}).get("uses", 0))
    passed = (
        fastest <= TANK_FASTEST_LIMIT_MM_S
        and p_err <= TANK_PRESSURE_LIMIT_PCT
        and inside == TANK_PARTICLES
        and guard == 0
    )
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
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "rest_edges_4mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    m = small_run.figures(s, "rest_edges_4mm", run_dir, leg)
    guard = int(leg["record"]["scene"].get("wall_map_guard", {}).get("uses", 0))
    passed = m["sump_scatter_pa"] < 100.0 and guard == 0 and bool(m["program_checks"])
    return {
        "status": "done",
        "passed": passed,
        "sump_scatter_pa": round(float(m["sump_scatter_pa"]), 4),
        "guard_uses": guard,
        "program_checks": bool(m["program_checks"]),
    }


def evaluate_stage2a(s: dict[str, Any], out: pathlib.Path, cand_id: str, jet_std: dict[str, Any]) -> dict[str, Any]:
    d = out / f"stage2a_{cand_id}"
    tank_orders = [evaluate_tank_order(d / f"tank_order_{k}") for k in range(5)]
    rest_orders = [evaluate_rest_edges_order(s, d / f"rest_edges_order_{k}") for k in range(4)]
    jet_ll = evaluate_jet(s, d / "jet_032_listless")
    if jet_std.get("status") == "done" and jet_ll.get("status") == "done":
        cl_diff = 100.0 * abs(jet_ll["clamped_force"] - jet_std["clamped_force"]) / jet_std["clamped_force"]
        sg_diff = 100.0 * abs(jet_ll["signed_force"] - jet_std["signed_force"]) / jet_std["signed_force"]
        jet_ll["clamped_parity_pct"] = round(cl_diff, 4)
        jet_ll["signed_parity_pct"] = round(sg_diff, 4)
        jet_ll["checks"]["listless_parity_0p5pct"] = cl_diff <= 0.5 and sg_diff <= 0.5
        jet_ll["passed"] = all(jet_ll["checks"].values())
    sp_inst = evaluate_splash(s, d / "splash_4mm_instant")
    sp_avg = evaluate_splash(s, d / "splash_4mm_stepavg")
    cv_reduction = None
    if sp_inst.get("status") == "done" and sp_avg.get("status") == "done":
        ci = sp_inst["torque_series_stats"].get("late_cv_pct", 0.0)
        ca = sp_avg["torque_series_stats"].get("late_cv_pct", 0.0)
        if ci > 0.0:
            cv_reduction = round(100.0 * (ci - ca) / ci, 2)
    passed = (
        all(x["passed"] for x in tank_orders)
        and all(x["passed"] for x in rest_orders)
        and jet_ll["passed"]
        and sp_inst["passed"]
        and sp_avg["passed"]
    )
    return {
        "candidate": cand_id,
        "passed": passed,
        "tank_h40": {"orders": tank_orders, "passed": all(x["passed"] for x in tank_orders)},
        "rest_edges_4mm": {"orders": rest_orders, "passed": all(x["passed"] for x in rest_orders)},
        "jet_032_listless": jet_ll,
        "splash_4mm_instant": sp_inst,
        "splash_4mm_stepavg": sp_avg,
        "step_average_cv_reduction_pct": cv_reduction,
    }


def _parse_part2b_run(run_dir: pathlib.Path, state_elapsed_s: float) -> dict[str, Any]:
    rec_path = run_dir / "record.json"
    if not rec_path.is_file():
        return {"status": "missing"}
    rec = json.loads(rec_path.read_text())
    sc = rec["scene"]
    spd = judges.speed(rec, state_elapsed_s)
    spec = small_run.load_set()
    leg = small_run.read_leg(spec, "mixed_2mm", run_dir)
    figs = small_run.figures(spec, "mixed_2mm", run_dir, leg)

    st = sc["step_times"]
    steps = int(st["steps"])
    dt_s = float(sc["dt_s"])
    sim_dt_s = steps * dt_s
    loop_s = float(spd["loop_s"])
    wall_s = float(spd["wall_time_s"])
    psps = float(spd["psps"])
    gpu_h_per_s = (loop_s / 3600.0) / sim_dt_s
    gross_gpu_h_per_s = (wall_s / 3600.0) / sim_dt_s
    vram_mib = float(sc["performance"]["peak_device_memory_mib"])

    stages_s: dict[str, float] = {}
    stages_ms: dict[str, float] = {}
    for k in KEY_STAGES:
        v = float(st["stages_s"].get(k, 0.0))
        stages_s[k] = round(v, 6)
        stages_ms[k] = round(1000.0 * v / steps, 6)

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
        "gpu_stage_sum_s": round(float(st["gpu_stage_sum_s"]), 6),
        "psps": round(psps, 2),
        "m_psps": round(psps / 1e6, 4),
        "gpu_h_per_s": round(gpu_h_per_s, 5),
        "gross_gpu_h_per_s": round(gross_gpu_h_per_s, 5),
        "peak_vram_mib": round(vram_mib, 2),
        "torque_nm": round(float(figs["torque_nm"]), 6),
        "runaways": int(figs["runaways"]),
        "ledger_closes": bool(figs["ledger_closes"]),
        "program_checks": bool(figs["program_checks"]),
        "stages_s": stages_s,
        "stages_ms_per_step": stages_ms,
        "telemetry": tel,
    }


def evaluate_stage2b(out: pathlib.Path) -> dict[str, Any]:
    raw_state = out / "cases/base_2mm_3s_part2b_A.bin"
    state_elapsed_s = 0.0
    if raw_state.is_file():
        b = raw_state.read_bytes()
        hlen = struct.unpack("<Q", b[12:20])[0]
        state_elapsed_s = float(json.loads(b[20 : 20 + hlen]).get("elapsed_s", 0.0))

    runs = {name: _parse_part2b_run(out / f"stage2b/{name}", state_elapsed_s) for name in PART2B_RUN_NAMES}
    if any(r.get("status") != "done" for r in runs.values()):
        return {"passed": False, "status": "incomplete", "runs": runs}

    a_psps = [runs["A1"]["psps"], runs["A2"]["psps"]]
    b_psps = [runs["B1"]["psps"], runs["B2"]["psps"]]
    mean_a = float(np.mean(a_psps))
    mean_b = float(np.mean(b_psps))
    noise_a = 100.0 * abs(a_psps[1] - a_psps[0]) / mean_a
    noise_b = 100.0 * abs(b_psps[1] - b_psps[0]) / mean_b
    ratio = mean_b / mean_a
    delta_psps_pct = 100.0 * (ratio - 1.0)
    mean_a_ghs = float(np.mean([runs["A1"]["gpu_h_per_s"], runs["A2"]["gpu_h_per_s"]]))
    mean_b_ghs = float(np.mean([runs["B1"]["gpu_h_per_s"], runs["B2"]["gpu_h_per_s"]]))
    mean_a_tq = float(np.mean([runs["A1"]["torque_nm"], runs["A2"]["torque_nm"]]))
    mean_b_tq = float(np.mean([runs["B1"]["torque_nm"], runs["B2"]["torque_nm"]]))
    delta_tq_pct = 100.0 * (mean_b_tq - mean_a_tq) / mean_a_tq
    max_bi_tq_pct = max(abs(100.0 * (runs[n]["torque_nm"] - mean_a_tq) / mean_a_tq) for n in ("B1", "B2"))
    max_vram = max(runs[n]["peak_vram_mib"] for n in PART2B_RUN_NAMES)
    max_runaways = max(runs[n]["runaways"] for n in PART2B_RUN_NAMES)
    all_healthy = all(runs[n]["ledger_closes"] and runs[n]["program_checks"] for n in PART2B_RUN_NAMES)

    stage_comp = {}
    for k in KEY_STAGES:
        ma = 0.5 * (runs["A1"]["stages_ms_per_step"][k] + runs["A2"]["stages_ms_per_step"][k])
        mb = 0.5 * (runs["B1"]["stages_ms_per_step"][k] + runs["B2"]["stages_ms_per_step"][k])
        stage_comp[k] = {
            "A_ms": round(ma, 4),
            "B_ms": round(mb, 4),
            "delta_ms": round(mb - ma, 4),
            "ratio": round(mb / ma, 4) if ma > 0 else None,
        }

    checks = {
        "north_star_gpu_h_per_s": mean_b_ghs <= LIMIT_MAX_GPU_H_PER_S,
        "speed_ratio": ratio >= LIMIT_MIN_SPEED_RATIO,
        "repeat_noise_A": noise_a <= LIMIT_REPEAT_NOISE_PCT,
        "repeat_noise_B": noise_b <= LIMIT_REPEAT_NOISE_PCT,
        "vram_limit": max_vram <= LIMIT_MAX_VRAM_MIB,
        "torque_delta_mean": abs(delta_tq_pct) <= LIMIT_TORQUE_DELTA_PCT,
        "torque_delta_each": max_bi_tq_pct <= LIMIT_TORQUE_DELTA_PCT,
        "runaways_limit": max_runaways <= LIMIT_MAX_RUNAWAYS,
        "all_healthy": all_healthy,
    }
    meta = {}
    meta_path = out / "cases/part2b_meta.json"
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text())
    lease = {}
    lease_path = out / "stage2b/lease.json"
    if lease_path.is_file():
        lease = json.loads(lease_path.read_text())

    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "meta": meta,
        "lease": lease,
        "mean_A_m_psps": round(mean_a / 1e6, 4),
        "mean_B_m_psps": round(mean_b / 1e6, 4),
        "speed_ratio": round(ratio, 5),
        "delta_psps_pct": round(delta_psps_pct, 3),
        "repeat_noise_A_pct": round(noise_a, 3),
        "repeat_noise_B_pct": round(noise_b, 3),
        "mean_A_gpu_h_per_s": round(mean_a_ghs, 5),
        "mean_B_gpu_h_per_s": round(mean_b_ghs, 5),
        "mean_A_torque_nm": round(mean_a_tq, 6),
        "mean_B_torque_nm": round(mean_b_tq, 6),
        "delta_torque_pct": round(delta_tq_pct, 4),
        "max_vram_mib": round(max_vram, 2),
        "max_runaways": max_runaways,
        "stage_comparison": stage_comp,
        "runs": runs,
    }


def compute_verdict(stage1_passed: bool, stage2a_passed: bool, stage2b_passed: bool, healthy: bool) -> str:
    if not healthy:
        return "failed"
    phys_ok = stage1_passed and stage2a_passed
    if phys_ok and stage2b_passed:
        return "pass_all"
    if stage2b_passed and not phys_ok:
        return "pass_speed_only"
    if phys_ok and not stage2b_passed:
        return "pass_physics_only"
    return "failed"


def collect_raw_manifest(out: pathlib.Path) -> dict[str, dict[str, Any]]:
    manifest: dict[str, dict[str, Any]] = {}
    if not out.is_dir():
        return manifest
    for p in sorted(out.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(out).as_posix()
        if rel in ("particlesimulation", "m1118-still-water"):
            continue
        if p.suffix in (".json", ".csv", ".bin"):
            manifest[rel] = {"bytes": p.stat().st_size, "sha256": sha256_file(p)}
    return manifest


def _load_psstate_positions_speed(path: pathlib.Path) -> tuple[np.ndarray, np.ndarray]:
    b = path.read_bytes()
    hlen = struct.unpack("<Q", b[12:20])[0]
    hdr = json.loads(b[20 : 20 + hlen])
    off = 20 + hlen
    # PSSTATE v2: host arrays, then device arrays (x, y, z, vx, vy, vz, rho, ...)
    # Read array table from header
    arrs: dict[str, np.ndarray] = {}
    for entry in hdr.get("host_arrays", []):
        nbytes = int(entry["bytes"])
        off += nbytes
    for entry in hdr.get("arrays", []):
        name = entry["name"]
        dtype = {"f64": np.float64, "f32": np.float32, "u32": np.uint32, "u64": np.uint64}.get(entry["dtype"], np.float64)
        count = int(entry["len"])
        nbytes = count * np.dtype(dtype).itemsize
        if name in ("x", "y", "z", "vx", "vy", "vz", "removed"):
            arrs[name] = np.frombuffer(b[off : off + nbytes], dtype=dtype).copy()
        off += nbytes
    nf = int(hdr.get("n_fluid", len(arrs.get("x", []))))
    x = arrs["x"][:nf]
    y = arrs["y"][:nf]
    z = arrs["z"][:nf]
    vx = arrs["vx"][:nf]
    vy = arrs["vy"][:nf]
    vz = arrs["vz"][:nf]
    mask = np.ones(nf, dtype=bool)
    if "removed" in arrs:
        mask &= arrs["removed"][:nf] == 0
    pos = np.column_stack([x[mask], y[mask], z[mask]])
    spd = np.sqrt(vx[mask] ** 2 + vy[mask] ** 2 + vz[mask] ** 2)
    return pos, spd


def _find_last_state(run_dir: pathlib.Path) -> pathlib.Path | None:
    for pat in ("states/*.bin", "*.bin"):
        found = sorted(run_dir.glob(pat))
        if found:
            return found[-1]
    return None


def render_slices(out: pathlib.Path, result: dict[str, Any], png_path: pathlib.Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 3, figsize=(15.5, 9.2), dpi=140)
    fig.patch.set_facecolor("white")

    winner = result.get("stage1_winner") or "b1"
    s1_dir = out / f"stage1_{winner}"
    s2a_dir = out / f"stage2a_{winner}"

    # Panel 1: jet_032 2D slice (x-y near z midplane)
    ax = axes[0, 0]
    j_rec = s1_dir / "jet_032/record.json"
    j_st = _find_last_state(s1_dir / "jet_032")
    if j_st is not None:
        pos, spd = _load_psstate_positions_speed(j_st)
        zm = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - zm) < 0.015
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=4, cmap="viridis", vmin=0, vmax=2.5)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"jet_032 ({winner}) 2D x-y slice")
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "jet_032 state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 2: splash_4mm 2D slice (x-y near z midplane)
    ax = axes[0, 1]
    sp_st = _find_last_state(s1_dir / "splash_4mm")
    if sp_st is not None:
        pos, spd = _load_psstate_positions_speed(sp_st)
        zm = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - zm) < 0.008
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=4, cmap="plasma", vmin=0, vmax=1.5)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"splash_4mm ({winner}) 2D x-y slice")
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "splash_4mm state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 3: tank_h40 (if 2a ran) or fall_4mm 2D slice
    ax = axes[0, 2]
    tk_st = _find_last_state(s2a_dir / "tank_order_0") if s2a_dir.is_dir() else None
    fl_st = _find_last_state(s1_dir / "fall_4mm")
    if tk_st is not None:
        pos, spd = _load_psstate_positions_speed(tk_st)
        ym = float(np.median(pos[:, 1]))
        sel = np.abs(pos[:, 1] - ym) < 0.006
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 2] * 1e3, c=spd[sel] * 1e3, s=4, cmap="cividis", vmin=0, vmax=10.0)
        plt.colorbar(sc, ax=ax, label="|u| [mm/s]", fraction=0.046)
        ax.set_title(f"tank_h40 ({winner}+gate) 2D x-z slice")
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("z [mm]")
        ax.set_aspect("equal", adjustable="box")
    elif fl_st is not None:
        pos, spd = _load_psstate_positions_speed(fl_st)
        zm = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - zm) < 0.008
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=4, cmap="viridis")
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"fall_4mm ({winner}) 2D x-y slice")
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "tank_h40 / fall_4mm state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 4: mixed_2mm (B2) 2D slice
    ax = axes[1, 0]
    mx_st = _find_last_state(out / "stage2b/B2")
    if mx_st is not None:
        pos, spd = _load_psstate_positions_speed(mx_st)
        zm = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - zm) < 0.004
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=2, cmap="turbo", vmin=0, vmax=2.0)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title("mixed_2mm (Part 2b B2) 2D x-y slice")
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "mixed_2mm B2 state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 5: Part 2b per-stage CUDA timing comparison bar chart
    ax = axes[1, 1]
    s2b = result.get("stage2b", {})
    scmp = s2b.get("stage_comparison", {})
    top_stages = ["fluid_rates", "second_density_rate", "shift", "map_rates", "map_sums", "shift_projection", "map_guard", "io"]
    if scmp:
        y = np.arange(len(top_stages))
        a_vals = [scmp.get(k, {}).get("A_ms", 0.0) for k in top_stages]
        b_vals = [scmp.get(k, {}).get("B_ms", 0.0) for k in top_stages]
        ax.barh(y - 0.18, a_vals, height=0.34, label="A (locked_speed)", color="#4c78a8")
        ax.barh(y + 0.18, b_vals, height=0.34, label="B (opt __fdividef)", color="#f58518")
        ax.set_yticks(y)
        ax.set_yticklabels(top_stages, fontsize=8)
        ax.invert_yaxis()
        ax.set_xlabel("ms / step")
        ax.set_title(f"mixed_2mm Stage Timings (Δpsps={s2b.get('delta_psps_pct', 0):+.2f}%)")
        ax.legend(fontsize=8)
        ax.grid(axis="x", alpha=0.3)

    # Panel 6: Decision 0033 GPU-h/s summary bar chart
    ax = axes[1, 2]
    if s2b.get("status") == "done":
        labels = ["A1", "B1", "A2", "B2", "Mean A", "Mean B"]
        vals = [
            s2b["runs"]["A1"]["gpu_h_per_s"],
            s2b["runs"]["B1"]["gpu_h_per_s"],
            s2b["runs"]["A2"]["gpu_h_per_s"],
            s2b["runs"]["B2"]["gpu_h_per_s"],
            s2b["mean_A_gpu_h_per_s"],
            s2b["mean_B_gpu_h_per_s"],
        ]
        colors = ["#4c78a8", "#f58518", "#4c78a8", "#f58518", "#2b5c8f", "#d95f02"]
        bars = ax.bar(labels, vals, color=colors)
        ax.axhline(LIMIT_MAX_GPU_H_PER_S, color="red", linestyle="--", linewidth=1.2, label="North Star <= 1.15")
        for bar, v in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width() / 2, v + 0.02, f"{v:.3f}", ha="center", va="bottom", fontsize=8)
        ax.set_ylim(0, max(1.30, max(vals) * 1.18))
        ax.set_ylabel("GPU-h / simulated s")
        ax.set_title(f"Decision 0033 North Star ({result['verdict']})")
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)

    fig.suptitle(f"M1-118 R26/A108: B3_B1 Barrier + listless.cu __fdividef Speed Recovery — Verdict: {result['verdict']}", fontsize=12, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(png_path, dpi=140)
    plt.close(fig)


def render_table_md(result: dict[str, Any]) -> str:
    lines = [
        f"# M1-118 R26/A108 Tables — Verdict: `{result['verdict']}`",
        "",
        f"*{NOTE}.*",
        "",
        "## Stage 1 — `B3_B1` Wall-Jet Barrier Screen",
        "",
        "| Candidate | `jet_032` clamped / signed / `std_t` / guard | `splash_4mm` torque (`Δ%`) / `put_back%` / pass | `ring_2mm` `D_14ms` / `rho_max` / guard | `fall_4mm` folded / clumps / deepest | Stage 1 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for cid in ("b1", "b2"):
        c = result["stage1"].get(cid)
        if not c:
            continue
        j = c["cases"]["jet_032"]
        sp = c["cases"]["splash_4mm"]
        rg = c["cases"]["ring_2mm"]
        fl = c["cases"]["fall_4mm"]
        j_s = f"{j.get('clamped_force')} / {j.get('signed_force')} / {j.get('std_t_signed')} / {j.get('guard_uses')}" if j.get("status") == "done" else j.get("status")
        sp_s = f"{sp['metrics']['torque_nm']:.4f} ({sp['torque_delta_pct']:+.2f}%) / {sp['metrics']['put_back_pct']:.4f}% / {sp['passed']}" if sp.get("status") == "done" else sp.get("status")
        rg_s = f"{rg['metrics']['drag_D_14ms']:.4f} / {rg['rho_max_kg_m3']} / {rg['guard_uses']}" if rg.get("status") == "done" else rg.get("status")
        fl_s = f"{fl['metrics']['folded_excess_points']:.3f} pp / {fl['metrics']['clumps_pct']}% / {fl['metrics']['deepest_oil_in_wall_spacings']}" if fl.get("status") == "done" else fl.get("status")
        lines.append(f"| `{cid}` | {j_s} | {sp_s} | {rg_s} | {fl_s} | {'PASS' if c['passed'] else 'FAIL'} ({c['pass_count']}/4) |")

    if result.get("stage2a"):
        s2a = result["stage2a"]
        lines += [
            "",
            f"## Stage 2a — Combined Foundation Verification (`{s2a['candidate']}` + `gravity_gate`)",
            "",
            "| Check | Result | Pass |",
            "| --- | --- | --- |",
        ]
        tk_max_u = max((o.get("end_fastest_mm_s", 999) for o in s2a["tank_h40"]["orders"]), default=None)
        tk_max_p = max((o.get("max_pressure_error_pct", 999) for o in s2a["tank_h40"]["orders"]), default=None)
        tk_guard = sum(o.get("guard_uses", 0) for o in s2a["tank_h40"]["orders"])
        lines.append(f"| `tank_h40` (5 orders) | max_u={tk_max_u} mm/s, max_p_err={tk_max_p}%, guard={tk_guard} | {'PASS' if s2a['tank_h40']['passed'] else 'FAIL'} |")
        re_max_s = max((o.get("sump_scatter_pa", 999) for o in s2a["rest_edges_4mm"]["orders"]), default=None)
        re_guard = sum(o.get("guard_uses", 0) for o in s2a["rest_edges_4mm"]["orders"])
        lines.append(f"| `rest_edges_4mm` (4 orders) | max_scatter={re_max_s} Pa, guard={re_guard} | {'PASS' if s2a['rest_edges_4mm']['passed'] else 'FAIL'} |")
        jll = s2a["jet_032_listless"]
        lines.append(f"| `jet_032` (`listless_float4`) | clamped={jll.get('clamped_force')} (Δ={jll.get('clamped_parity_pct')}%), signed={jll.get('signed_force')} (Δ={jll.get('signed_parity_pct')}%) | {'PASS' if jll['passed'] else 'FAIL'} |")
        si = s2a["splash_4mm_instant"]
        sa = s2a["splash_4mm_stepavg"]
        if si.get("status") == "done" and sa.get("status") == "done":
            lines.append(
                f"| `splash_4mm` step-avg vs instant | instant CV={si['torque_series_stats']['late_cv_pct']}% vs stepavg CV={sa['torque_series_stats']['late_cv_pct']}% (reduction={s2a['step_average_cv_reduction_pct']}%) | {'PASS' if (si['passed'] and sa['passed']) else 'FAIL'} |"
            )

    s2b = result.get("stage2b", {})
    if s2b.get("status") == "done":
        lines += [
            "",
            "## Stage 2b — Warm-Card Interleaved `A-B-A-B` `mixed_2mm` Throughput (2000-Step Official Decision 0033 §2)",
            "",
            "| Run | Steps | Loop [s] | M ps/s | GPU-h/s | VRAM [MiB] | Torque [N m] | `fluid_rates` [ms/step] |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for n in PART2B_RUN_NAMES:
            r = s2b["runs"][n]
            lines.append(
                f"| `{n}` | {r['steps']} | {r['loop_s']:.3f} | {r['m_psps']:.4f} | {r['gpu_h_per_s']:.4f} | {r['peak_vram_mib']:.1f} | {r['torque_nm']:.5f} | {r['stages_ms_per_step']['fluid_rates']:.4f} |"
            )
        lines += [
            "",
            f"- **Mean A:** `{s2b['mean_A_m_psps']:.4f} M ps/s` (`{s2b['mean_A_gpu_h_per_s']:.4f} GPU-h/s`, noise `{s2b['repeat_noise_A_pct']:.2f}%`)",
            f"- **Mean B:** `{s2b['mean_B_m_psps']:.4f} M ps/s` (`{s2b['mean_B_gpu_h_per_s']:.4f} GPU-h/s`, noise `{s2b['repeat_noise_B_pct']:.2f}%`)",
            f"- **Speed ratio:** `{s2b['speed_ratio']:.5f}` (`Δpsps = {s2b['delta_psps_pct']:+.2f}%`), `Δtorque = {s2b['delta_torque_pct']:+.4f}%`, max VRAM `{s2b['max_vram_mib']:.1f} MiB`",
        ]
    return "\n".join(lines) + "\n"


def render_summary_md(result: dict[str, Any]) -> str:
    s2b = result.get("stage2b", {})
    lines = [
        f"# M1-118 Foundation Close-Out (`B3_B1` Wall-Jet Barrier + `listless.cu` `__fdividef` Speed Recovery + Step-Averaged `body_loads`) — R26/A108",
        "",
        f"**Authorship & status:** {NOTE}. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `{CANONICAL_RAW_DIR}`.",
        "",
        f"## Overall Pre-Committed Verdict: `{result['verdict']}`",
        "",
        f"![M1-118 R26/A108 2D spatial particle slices and timing summary]({SLICE_FILENAME})",
        "",
        f"- **Stage 1 (`B3_B1` screen):** winner = `{result['stage1_winner'] or 'none'}` (`passed = {result['stage1_passed']}`)",
        f"- **Stage 2a (combined foundation verification):** `passed = {result['stage2a_passed']}` (`ran = {result['stage2a'] is not None}`)",
    ]
    if s2b.get("status") == "done":
        fr = s2b["stage_comparison"]["fluid_rates"]
        lines.append(
            f"- **Stage 2b (`mixed_2mm` warm-card `A-B-A-B`):** `passed = {s2b['passed']}` — "
            f"`mean(B) = {s2b['mean_B_gpu_h_per_s']:.4f} GPU-h/s` (`<= 1.15`), "
            f"`Δpsps = {s2b['delta_psps_pct']:+.2f}%` (`ratio = {s2b['speed_ratio']:.4f}`), "
            f"`fluid_rates` `{fr['A_ms']:.4f} -> {fr['B_ms']:.4f} ms/step` (`{fr['delta_ms']:+.4f} ms/step`), "
            f"`Δtorque = {s2b['delta_torque_pct']:+.4f}%`, repeat noise `A={s2b['repeat_noise_A_pct']:.2f}% / B={s2b['repeat_noise_B_pct']:.2f}%`."
        )
    lines += [
        "",
        "See [table.md](table.md) for full per-case and per-stage numbers and [result.json](result.json) for the complete `raw_sha256` manifest.",
    ]
    return "\n".join(lines) + "\n"


def judge(out: pathlib.Path, repo_out: pathlib.Path, do_render: bool) -> dict[str, Any]:
    s = small_run.load_set()
    s1: dict[str, Any] = {"b1": evaluate_stage1_candidate(s, out, "b1")}
    if (out / "stage1_b2").is_dir():
        s1["b2"] = evaluate_stage1_candidate(s, out, "b2")
    winner = "b1" if s1["b1"]["passed"] else ("b2" if "b2" in s1 and s1["b2"]["passed"] else None)
    stage1_passed = winner is not None

    s2a = None
    stage2a_passed = False
    if winner is not None and (out / f"stage2a_{winner}").is_dir():
        s2a = evaluate_stage2a(s, out, winner, s1[winner]["cases"]["jet_032"])
        stage2a_passed = bool(s2a["passed"])

    s2b = evaluate_stage2b(out)
    stage2b_passed = bool(s2b.get("passed", False))
    healthy = s2b.get("status") == "done" and s2b["checks"].get("all_healthy", False)
    verdict = compute_verdict(stage1_passed, stage2a_passed, stage2b_passed, healthy)

    result = {
        "assignment": "R26/A108",
        "note": NOTE,
        "canonical_raw_dir": CANONICAL_RAW_DIR,
        "verdict": verdict,
        "stage1_winner": winner,
        "stage1_passed": stage1_passed,
        "stage2a_passed": stage2a_passed,
        "stage2b_passed": stage2b_passed,
        "stage1": s1,
        "stage2a": s2a,
        "stage2b": s2b,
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
    p.add_argument("--candidate", choices=sorted(CANDIDATES.keys()), required=True)

    p = sub.add_parser("decide-stage1-fallback")
    p.add_argument("out", type=pathlib.Path)

    p = sub.add_parser("select-stage2")
    p.add_argument("out", type=pathlib.Path)

    p = sub.add_parser("prepare-stage2a")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--candidate", choices=sorted(CANDIDATES.keys()), required=True)

    p = sub.add_parser("prepare-stage2b")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--candidate", choices=["b1", "b2", "none"], required=True)

    p = sub.add_parser("run-scene")
    p.add_argument("prog", type=pathlib.Path)
    p.add_argument("case_json", type=pathlib.Path)
    p.add_argument("run_dir", type=pathlib.Path)
    p.add_argument("--save-every", type=float, default=None)
    p.add_argument("--resume", type=pathlib.Path, default=None)

    p = sub.add_parser("shuffle-rest-edges")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--candidate", choices=sorted(CANDIDATES.keys()), required=True)
    p.add_argument("--seed", type=int, required=True)

    p = sub.add_parser("judge")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--repo-out", type=pathlib.Path, default=HERE)
    p.add_argument("--render-slices", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "prepare-stage1":
        prepare_stage1(args.out, args.candidate)
    elif args.cmd == "decide-stage1-fallback":
        print(decide_stage1_fallback(args.out))
    elif args.cmd == "select-stage2":
        print(select_stage2(args.out))
    elif args.cmd == "prepare-stage2a":
        prepare_stage2a(args.out, args.candidate)
    elif args.cmd == "prepare-stage2b":
        prepare_stage2b(args.out, args.candidate)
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
