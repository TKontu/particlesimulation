#!/usr/bin/env python3
"""M1-118 tank_h40 host-computed gravity-scaled gate: prepare, judge, and 2D slice plotting (R26/A102).

LLM-built (R26/A102), not expert-reviewed.

Subcommands:
  analyse.py prepare-stage1 OUT --candidate primary|fallback_2a|fallback_2b
  analyse.py decide-stage1-fallback OUT
  analyse.py select-stage2 OUT
  analyse.py prepare-stage2 OUT --candidate primary|fallback_2a|fallback_2b
  analyse.py shuffle-rest-edges OUT --candidate NAME --seed K
  analyse.py run-scene PROG CASE RUN_DIR --save-every S [--resume STATE]
  analyse.py judge OUT --repo-out DIR [--render-slices]
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[4]
SMALL_SET_DIR = ROOT / "validation/metrics/small_set"
STILL_WATER_DIR = ROOT / "validation/runs/M1-118/still_water"
REORDER_SCRIPT = ROOT / "validation/runs/M1-115/order_test/reorder_state.py"
DATA_ROOT = pathlib.Path("/work/particlesimulation-data")
BASE_2MM_STATE = DATA_ROOT / "validation/metrics/small_set/states/base_2mm_3s.bin"
LOCKED_TANK_DIR = DATA_ROOT / "validation/runs/M1-118/still_water/locked"
NO_CORNER_TANK_DIR = DATA_ROOT / "validation/runs/M1-118/option_switches/still_without_corner_push_3"

sys.path[:0] = [str(SMALL_SET_DIR), str(STILL_WATER_DIR)]
import judges  # type: ignore  # noqa: E402
import run as small_run  # type: ignore  # noqa: E402

# Pre-committed baselines and limits from RULES.md (never loosened)
LIMIT_TANK_FASTEST_MM_S = 9.9
LIMIT_TANK_PRESSURE_PCT = 2.0
TANK_PARTICLES = 16000

BASELINE_RING_DRAG = 0.9075
BASELINE_SPLASH_TORQUE = 0.1447
BASELINE_SPLASH_PUT_BACK_PCT = 0.0843
BASELINE_MIXED_TORQUE = 0.11936
BASELINE_COUETTE_MORRIS_TORQUE_PCT = -37.70748
BASELINE_COUETTE_CENTRAL_TORQUE_PCT = -0.90683

CANDIDATES: dict[str, dict[str, Any]] = {
    "primary": {
        "label": "#1 Primary (beta_min=0.50, gravity_cut=0.018, froude_scale=40.0)",
        "wall_map_corner_convex_only": True,
        "riemann_dissipation_min_beta": 0.50,
        "riemann_dissipation_gravity_cut": 0.018,
        "riemann_dissipation_froude_scale": 40.0,
    },
    "fallback_2a": {
        "label": "#2a Fallback (beta_min=0.50, gravity_cut=0.015, froude_scale=36.0)",
        "wall_map_corner_convex_only": True,
        "riemann_dissipation_min_beta": 0.50,
        "riemann_dissipation_gravity_cut": 0.015,
        "riemann_dissipation_froude_scale": 36.0,
    },
    "fallback_2b": {
        "label": "#2b Fallback (beta_min=0.50, gravity_cut=0.020, froude_scale=44.0)",
        "wall_map_corner_convex_only": True,
        "riemann_dissipation_min_beta": 0.50,
        "riemann_dissipation_gravity_cut": 0.020,
        "riemann_dissipation_froude_scale": 44.0,
    },
}


def fnv1a64(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def patch_state_header(raw: bytes, wcsph_extra: dict[str, Any]) -> bytes:
    """Return a copy of a PSSTATE format-2 saved state with identical liquid bits and
    extra `wcsph` keys inserted in exact alphabetical order, updating `case_fnv1a64`
    and the trailing FNV-1a 64 file checksum.
    """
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
    for k, v in sorted(wcsph_extra.items()):
        if v is False or v == 0.0:
            continue
        key_token = f'"{k}":'.encode("utf-8")
        if key_token in new_w_inner:
            raise ValueError(f"key {k} already present in saved state wcsph")
        val_json = json.dumps(v, separators=(",", ":")).encode("utf-8")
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


def _block(case: dict[str, Any]) -> dict[str, Any]:
    return case.get("scene") or case.get("couette") or case.get("dam_break") or case


def build_base_cases(names: list[str]) -> dict[str, dict[str, Any]]:
    spec = small_run.load_set()
    with tempfile.TemporaryDirectory() as td:
        written = small_run.write_cases(spec, names, pathlib.Path(td) / "cases")
        return {n: json.loads(p.read_text()) for n, p in written.items()}


def _cure_opts(candidate: str) -> dict[str, Any]:
    cfg = CANDIDATES[candidate]
    return {
        "wall_map_corner_convex_only": cfg["wall_map_corner_convex_only"],
        "riemann_dissipation_min_beta": cfg["riemann_dissipation_min_beta"],
        "riemann_dissipation_gravity_cut": cfg["riemann_dissipation_gravity_cut"],
        "riemann_dissipation_froude_scale": cfg["riemann_dissipation_froude_scale"],
    }


def prepare_stage1(out: pathlib.Path, candidate: str) -> None:
    if candidate not in CANDIDATES:
        raise ValueError(f"unknown candidate {candidate}")
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    cure = _cure_opts(candidate)
    base = build_base_cases(["tank_h40", "rest_edges_4mm", "splash_4mm"])
    for name in ("tank_h40", "rest_edges_4mm", "splash_4mm"):
        c = copy.deepcopy(base[name])
        _block(c)["wcsph"].update(cure)
        (cases_dir / f"{candidate}_{name}.json").write_text(json.dumps(c, indent=1) + "\n")


def prepare_stage2(out: pathlib.Path, candidate: str) -> None:
    if candidate not in CANDIDATES:
        raise ValueError(f"unknown candidate {candidate}")
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    cure = _cure_opts(candidate)
    base = build_base_cases(["ring_2mm", "couette_050", "mixed_2mm", "fall_4mm"])

    # Same-card baseline mixed_2mm (listless_float4 = true, gate off)
    c_base = copy.deepcopy(base["mixed_2mm"])
    _block(c_base)["wcsph"].update(
        {
            "wall_map_reach_test": True,
            "shift_single_precision": True,
            "listless_float4": True,
        }
    )
    (cases_dir / "baseline_mixed_2mm_listless.json").write_text(json.dumps(c_base, indent=1) + "\n")

    def write_case(fname: str, base_name: str, overrides: dict[str, Any]) -> None:
        c = copy.deepcopy(base[base_name])
        _block(c)["wcsph"].update(overrides)
        (cases_dir / f"{candidate}_{fname}.json").write_text(json.dumps(c, indent=1) + "\n")

    write_case("ring_2mm", "ring_2mm", cure)
    write_case("couette_050_morris", "couette_050", cure)
    write_case(
        "couette_050_central",
        "couette_050",
        {
            **cure,
            "viscosity_form": "monaghan_central",
            "viscous_cfl": 0.05,
        },
    )
    write_case("mixed_2mm", "mixed_2mm", cure)
    write_case(
        "mixed_2mm_listless",
        "mixed_2mm",
        {
            **cure,
            "wall_map_reach_test": True,
            "shift_single_precision": True,
            "listless_float4": True,
        },
    )
    write_case("fall_4mm", "fall_4mm", cure)

    if BASE_2MM_STATE.is_file():
        raw = BASE_2MM_STATE.read_bytes()
        (cases_dir / "base_2mm_3s_baseline_listless.bin").write_bytes(
            patch_state_header(raw, {"shift_single_precision": True, "listless_float4": True})
        )
        (cases_dir / f"{candidate}_base_2mm_3s.bin").write_bytes(patch_state_header(raw, cure))
        (cases_dir / f"{candidate}_base_2mm_3s_listless.bin").write_bytes(
            patch_state_header(
                raw,
                {
                    **cure,
                    "shift_single_precision": True,
                    "listless_float4": True,
                },
            )
        )


def shuffle_rest_edges_state(out: pathlib.Path, candidate: str, seed: int) -> pathlib.Path:
    dst = out / "cases" / f"{candidate}_rest_edges_order_{seed}.bin"
    if dst.is_file():
        return dst
    states = sorted((out / candidate / "rest_edges_order_0/states").glob("*.bin"))
    if not states:
        raise FileNotFoundError(f"no saved states in {out / candidate / 'rest_edges_order_0/states'}")
    src = states[0]
    subprocess.run(
        [sys.executable, "-I", str(REORDER_SCRIPT), str(src), str(dst), "--shuffle", str(seed)],
        check=True,
    )
    return dst


def _read_history_csv_full(path: pathlib.Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ts, vmax, vrms = [], [], []
    with path.open() as f:
        header = f.readline().strip().split(",")
        t_idx = header.index("t_s") if "t_s" in header else header.index("time_s")
        v_idx = header.index("fastest_m_s") if "fastest_m_s" in header else header.index("fastest_mm_s")
        r_idx = header.index("rms_m_s") if "rms_m_s" in header else -1
        scale = 1000.0 if "fastest_m_s" in header else 1.0
        for line in f:
            parts = line.strip().split(",")
            if len(parts) <= max(t_idx, v_idx):
                continue
            ts.append(float(parts[t_idx]))
            vmax.append(float(parts[v_idx]) * scale)
            if r_idx >= 0 and len(parts) > r_idx:
                vrms.append(float(parts[r_idx]) * 1000.0)
    return np.array(ts), np.array(vmax), np.array(vrms)


def judge_tank_watch_run(run_dir: pathlib.Path) -> dict[str, Any]:
    res_path = run_dir / "result.json"
    hist_path = run_dir / "history.csv"
    if not res_path.is_file():
        return {"status": "missing", "passed": False}
    r = json.loads(res_path.read_text())
    fastest = 1000.0 * float(r["fastest_at_end_m_s"])
    p_samples = r.get("pressure_samples") or []
    p_err = 100.0 * max(abs(float(s["relative_error"])) for s in p_samples) if p_samples else float("nan")
    inside = int(r["inside_tank"])
    guard = int((r.get("wall_map_guard") or {}).get("uses", 0))
    late_mean, late_max, end_rms = fastest, fastest, float("nan")
    if hist_path.is_file():
        ts, vmax, vrms = _read_history_csv_full(hist_path)
        late = vmax[ts > 1.0]
        if len(late) > 0:
            late_mean = float(np.mean(late))
            late_max = float(np.max(late))
        if len(vrms) > 0:
            end_rms = float(vrms[-1])
    passed = (
        (fastest <= LIMIT_TANK_FASTEST_MM_S)
        and (p_err <= LIMIT_TANK_PRESSURE_PCT)
        and (inside == TANK_PARTICLES)
        and (guard == 0)
    )
    return {
        "status": "done",
        "passed": passed,
        "order_seed": int(r.get("order_seed", 0)),
        "code_revision": r.get("code_revision"),
        "end_fastest_mm_s": round(fastest, 4),
        "late_mean_fastest_mm_s": round(late_mean, 4),
        "late_max_fastest_mm_s": round(late_max, 4),
        "end_rms_mm_s": None if math.isnan(end_rms) else round(end_rms, 4),
        "worst_pressure_error_pct": round(p_err, 4),
        "inside_tank": inside,
        "guard_uses": guard,
    }


def _extract_scene_psps(rec: dict[str, Any]) -> float | None:
    s = rec.get("scene", {})
    perf = s.get("performance", {})
    n = s.get("initial_state", {}).get("fluid_particles")
    steps = s.get("steps_done", s.get("steps"))
    if s.get("resumes"):
        start_step = s["resumes"][-1].get("step", 0)
        if steps is not None:
            steps = int(steps) - int(start_step)
    wall_s = perf.get("wall_time_s") or perf.get("elapsed_s")
    if n and steps and wall_s and float(wall_s) > 0:
        return round(float(n) * float(steps) / float(wall_s), 1)
    return None


def judge_scene_run(run_dir: pathlib.Path, case_name: str) -> dict[str, Any]:
    rec_path = run_dir / "record.json"
    if not rec_path.is_file():
        return {"status": "missing", "passed": False}
    rec = json.loads(rec_path.read_text())
    spec = small_run.load_set()["cases"][case_name]
    prog_ok = rec.get("scene", {}).get("acceptance", {}).get("all_passed", True)
    if case_name == "mixed_2mm":
        vals = judges.mixed(rec, spec)
    else:
        states = sorted((run_dir / "states").glob("*.bin")) if (run_dir / "states").is_dir() else []
        with tempfile.TemporaryDirectory() as td:
            watch = pathlib.Path(td) / "watch"
            judges.bridge(rec, states, watch)
            if case_name == "rest_edges_4mm":
                vals = judges.edges(rec, watch, spec)
            elif case_name == "splash_4mm":
                vals = judges.splash(rec, watch, spec)
            else:
                raise ValueError(f"unsupported scene case {case_name}")
    vals["program_checks"] = bool(prog_ok)
    perf = rec.get("scene", {}).get("performance", {})
    psps = _extract_scene_psps(rec)
    if psps is not None:
        vals["particle_steps_per_s"] = psps
    return {
        "status": "done",
        "code_revision": rec.get("code_revision"),
        "metrics": vals,
        "elapsed_s": round(float(perf.get("elapsed_s", 0.0)), 2),
    }


def judge_rest_edges_order(run_dir: pathlib.Path) -> dict[str, Any]:
    res = judge_scene_run(run_dir, "rest_edges_4mm")
    if res["status"] == "done":
        m = res["metrics"]
        res["passed"] = (
            m["sump_scatter_pa"] is not None
            and m["sump_scatter_pa"] < 100.0
            and m["housing_guard_uses"] == 0
            and m["box_guard_uses"] == 0
            and m["program_checks"] is True
        )
    return res


def judge_splash(run_dir: pathlib.Path) -> dict[str, Any]:
    res = judge_scene_run(run_dir, "splash_4mm")
    if res["status"] == "done":
        m = res["metrics"]
        tq_delta_pct = 100.0 * (m["torque_nm"] - BASELINE_SPLASH_TORQUE) / BASELINE_SPLASH_TORQUE
        pb_delta_pp = m["put_back_pct"] - BASELINE_SPLASH_PUT_BACK_PCT
        m["torque_delta_pct"] = round(tq_delta_pct, 4)
        m["put_back_delta_pp"] = round(pb_delta_pp, 4)
        checks = {
            "sump_scatter_lt_100": m["sump_scatter_pa"] is not None and m["sump_scatter_pa"] < 100.0,
            "runaways_le_0": m["runaways"] <= 0,
            "torque_in_range": 0.1 <= m["torque_nm"] <= 0.2,
            "torque_within_5pct": abs(tq_delta_pct) <= 5.0,
            "late_bath_spread_lt_0_5": m["late_bath_spread_pct"] < 0.5,
            "put_back_le_0_161": m["put_back_pct"] <= 0.161,
            "put_back_within_0_10pp": abs(pb_delta_pp) <= 0.10,
            "ledger_closes": m["ledger_closes"] is True,
            "program_checks": m["program_checks"] is True,
        }
        res["checks"] = checks
        res["passed"] = all(checks.values())
    return res


def judge_ring_run(run_dir: pathlib.Path) -> dict[str, Any]:
    rec_path = run_dir / "record.json"
    if not rec_path.is_file():
        return {"status": "missing", "passed": False}
    rec = json.loads(rec_path.read_text())
    spec = small_run.load_set()["cases"]["ring_2mm"]
    vals = judges.ring(rec_path, spec)
    rel_pct = 100.0 * (vals["drag_D_14ms"] - BASELINE_RING_DRAG) / BASELINE_RING_DRAG
    vals["drag_delta_pct"] = round(rel_pct, 4)
    passed = (
        0.75 <= vals["drag_D_14ms"] <= 1.25
        and abs(rel_pct) <= 2.0
        and vals["deepest_oil_in_wall_spacings"] <= 0.5
        and vals["oil_inside_gap"] is True
    )
    return {
        "status": "done",
        "passed": passed,
        "code_revision": rec.get("code_revision"),
        "metrics": vals,
        "elapsed_s": round(float(rec.get("couette", {}).get("performance", {}).get("elapsed_s", 0.0)), 2),
    }


def judge_couette_run(run_dir: pathlib.Path, central: bool) -> dict[str, Any]:
    rec_path = run_dir / "record.json"
    if not rec_path.is_file():
        return {"status": "missing", "passed": False}
    rec = json.loads(rec_path.read_text())
    spec = small_run.load_set()["cases"]["couette_050"]
    vals = judges.couette(rec_path, spec)
    m = {
        "profile_error_pct": round(float(vals["profile_error_pct"]), 4),
        "torque_error_pct": round(float(vals["torque_error_pct"]), 4),
        "torque_error_with_sign_pct": round(float(vals["torque_error_with_sign_pct"]), 4),
        "oil_inside_gap": bool(vals["oil_inside_gap"]),
    }
    base_tq = BASELINE_COUETTE_CENTRAL_TORQUE_PCT if central else BASELINE_COUETTE_MORRIS_TORQUE_PCT
    delta_pp = m["torque_error_with_sign_pct"] - base_tq
    m["torque_delta_pp"] = round(delta_pp, 4)
    if central:
        passed = (
            abs(delta_pp) <= 0.2
            and m["profile_error_pct"] <= 3.0
            and m["torque_error_pct"] <= 3.0
            and m["oil_inside_gap"] is True
        )
    else:
        passed = abs(delta_pp) <= 0.2 and m["oil_inside_gap"] is True
    return {
        "status": "done",
        "passed": passed,
        "code_revision": rec.get("code_revision"),
        "metrics": m,
        "elapsed_s": round(float(rec.get("couette", {}).get("performance", {}).get("elapsed_s", 0.0)), 2),
    }


def judge_fall_run(run_dir: pathlib.Path) -> dict[str, Any]:
    rec_path = run_dir / "record.json"
    if not rec_path.is_file():
        return {"status": "missing", "passed": False}
    rec = json.loads(rec_path.read_text())
    spec = small_run.load_set()["cases"]["fall_4mm"]
    vals = judges.fall(rec_path, spec)
    fold = vals.get("folded_excess_points")
    clumps = vals.get("clumps_pct")
    deep = vals.get("deepest_oil_in_wall_spacings")
    passed = (
        fold is not None
        and float(fold) < 3.0
        and clumps is not None
        and float(clumps) < 5.0
        and deep is not None
        and float(deep) <= 0.5
    )
    return {
        "status": "done",
        "passed": passed,
        "code_revision": rec.get("code_revision"),
        "metrics": {
            "folded_excess_points": None if fold is None else round(float(fold), 4),
            "clumps_pct": None if clumps is None else round(float(clumps), 4),
            "deepest_oil_in_wall_spacings": None if deep is None else round(float(deep), 4),
            "guard_uses": vals.get("guard_uses"),
            "states_in_window": vals.get("states_in_window"),
        },
        "elapsed_s": round(float(rec.get("dam_break", {}).get("wall_time_s", 0.0)), 2),
    }


def evaluate_stage1(out: pathlib.Path, candidate: str) -> dict[str, Any]:
    cdir = out / candidate
    t0 = judge_tank_watch_run(cdir / "tank_order_0")
    re0 = judge_rest_edges_order(cdir / "rest_edges_order_0")
    sp = judge_splash(cdir / "splash_4mm")
    passed = bool(t0.get("passed") and re0.get("passed") and sp.get("passed"))
    return {
        "passed": passed,
        "tank_order_0": t0,
        "rest_edges_order_0": re0,
        "splash_4mm": sp,
    }


def decide_stage1_fallback_from_eval(s1: dict[str, Any]) -> str:
    """Pure decision helper for RULES.md Stage 1 fallback after primary."""
    if s1["passed"]:
        return "stage2:primary"
    t0_ok = bool(s1["tank_order_0"].get("passed"))
    re0_ok = bool(s1["rest_edges_order_0"].get("passed"))
    sp_ok = bool(s1["splash_4mm"].get("passed"))
    if t0_ok and re0_ok and not sp_ok:
        sp_m = s1["splash_4mm"].get("metrics") or {}
        if sp_m.get("torque_delta_pct", 0.0) < -5.0:
            return "fallback:fallback_2a"
    if t0_ok and sp_ok and not re0_ok:
        re_m = s1["rest_edges_order_0"].get("metrics") or {}
        sc = re_m.get("sump_scatter_pa")
        if sc is not None and sc >= 100.0:
            return "fallback:fallback_2b"
    return "stop:none"


def select_stage2_candidate(out: pathlib.Path) -> str:
    for cand in ("primary", "fallback_2a", "fallback_2b"):
        if (out / cand).is_dir() and evaluate_stage1(out, cand)["passed"]:
            return cand
    return "none"


def evaluate_candidate(
    out: pathlib.Path,
    candidate: str,
    baseline_ll_torque: float,
    baseline_ll_psps: float | None,
) -> dict[str, Any]:
    cdir = out / candidate
    cfg = CANDIDATES[candidate]
    s1 = evaluate_stage1(out, candidate)

    # Check if Stage 2 ran for this candidate
    stage2_ran = any(
        (cdir / sub).exists()
        for sub in ("tank_order_1", "rest_edges_order_1", "ring_2mm", "mixed_2mm", "couette_050_morris", "fall_4mm")
    )

    stage2: dict[str, Any] | None = None
    if stage2_ran:
        # 1. tank_h40 5 orders
        tank_orders = {f"order_{k}": judge_tank_watch_run(cdir / f"tank_order_{k}") for k in range(5)}
        tank_5_of_5 = all(v.get("passed", False) for v in tank_orders.values())

        # 2. rest_edges_4mm 4 orders
        re_orders = {f"order_{k}": judge_rest_edges_order(cdir / f"rest_edges_order_{k}") for k in range(4)}
        re_4_of_4 = all(v.get("passed", False) for v in re_orders.values())

        # 3. ring_2mm
        rg_res = judge_ring_run(cdir / "ring_2mm")

        # 4. couette_050
        cm_res = judge_couette_run(cdir / "couette_050_morris", central=False)
        cc_res = judge_couette_run(cdir / "couette_050_central", central=True)

        # 5a. mixed_2mm standard
        mx_res = judge_scene_run(cdir / "mixed_2mm", "mixed_2mm")
        if mx_res["status"] == "done":
            m = mx_res["metrics"]
            tq_delta_pct = 100.0 * (m["torque_nm"] - baseline_ll_torque) / baseline_ll_torque
            m["torque_delta_pct"] = round(tq_delta_pct, 4)
            mx_res["passed"] = (
                abs(tq_delta_pct) <= 2.0
                and m["runaways"] <= 1
                and m["ledger_closes"] is True
                and m["program_checks"] is True
            )

        # 5b. mixed_2mm listless_float4
        mxl_res = judge_scene_run(cdir / "mixed_2mm_listless", "mixed_2mm")
        if mxl_res["status"] == "done":
            m = mxl_res["metrics"]
            tq_delta_pct = 100.0 * (m["torque_nm"] - baseline_ll_torque) / baseline_ll_torque
            m["torque_delta_pct"] = round(tq_delta_pct, 4)
            parity_ok = False
            if mx_res["status"] == "done":
                p_delta = 100.0 * (m["torque_nm"] - mx_res["metrics"]["torque_nm"]) / mx_res["metrics"]["torque_nm"]
                m["listless_parity_delta_pct"] = round(p_delta, 4)
                parity_ok = abs(p_delta) <= 0.5
            speed_ok = True
            if baseline_ll_psps and m.get("particle_steps_per_s"):
                sp_delta = 100.0 * (m["particle_steps_per_s"] - baseline_ll_psps) / baseline_ll_psps
                m["throughput_delta_pct"] = round(sp_delta, 3)
                speed_ok = abs(sp_delta) <= 3.0
            mxl_res["passed"] = (
                abs(tq_delta_pct) <= 2.0
                and parity_ok
                and speed_ok
                and m["runaways"] <= 1
                and m["ledger_closes"] is True
                and m["program_checks"] is True
            )

        # 6. fall_4mm
        fl_res = judge_fall_run(cdir / "fall_4mm")

        s2_passed = bool(
            s1["passed"]
            and tank_5_of_5
            and re_4_of_4
            and rg_res.get("passed")
            and cm_res.get("passed")
            and cc_res.get("passed")
            and mx_res.get("passed")
            and mxl_res.get("passed")
            and fl_res.get("passed")
        )
        stage2 = {
            "passed": s2_passed,
            "tank_h40": {"passed_5_of_5": tank_5_of_5, "orders": tank_orders},
            "rest_edges_4mm": {"passed_4_of_4": re_4_of_4, "orders": re_orders},
            "ring_2mm": rg_res,
            "couette_050_morris": cm_res,
            "couette_050_central": cc_res,
            "mixed_2mm": mx_res,
            "mixed_2mm_listless": mxl_res,
            "fall_4mm": fl_res,
        }

    return {
        "candidate": candidate,
        "label": cfg["label"],
        "params": _cure_opts(candidate),
        "stage1": s1,
        "stage2": stage2,
        "passed": bool(stage2 and stage2["passed"]),
    }


def collect_raw_sha256(out: pathlib.Path) -> dict[str, str]:
    manifest: dict[str, str] = {}
    if not out.is_dir():
        return manifest
    patterns = [
        "particlesimulation",
        "m1118-still-water",
        "cases/*.json",
        "baseline_mixed_2mm_listless/record.json",
        "*/*/result.json",
        "*/*/history.csv",
        "*/*/record.json",
    ]
    seen: set[pathlib.Path] = set()
    for pat in patterns:
        for p in sorted(out.glob(pat)):
            if p.is_file() and p not in seen:
                seen.add(p)
                manifest[p.relative_to(out).as_posix()] = sha256_file(p)
    return dict(sorted(manifest.items()))


def evaluate_all(out: pathlib.Path) -> dict[str, Any]:
    base_ll = judge_scene_run(out / "baseline_mixed_2mm_listless", "mixed_2mm")
    base_ll_torque = (
        float(base_ll["metrics"]["torque_nm"])
        if base_ll.get("status") == "done" and base_ll.get("metrics", {}).get("torque_nm")
        else BASELINE_MIXED_TORQUE
    )
    base_ll_psps = base_ll.get("metrics", {}).get("particle_steps_per_s") if base_ll.get("status") == "done" else None

    evaluated: dict[str, Any] = {}
    for cand in ("primary", "fallback_2a", "fallback_2b"):
        if (out / cand).is_dir():
            evaluated[cand] = evaluate_candidate(out, cand, base_ll_torque, base_ll_psps)

    stage1_winner = next((k for k, v in evaluated.items() if v["stage1"]["passed"]), None)
    winning = next((k for k, v in evaluated.items() if v["passed"]), None)
    if winning is not None:
        verdict = "passed"
    elif stage1_winner is not None:
        verdict = "stage2_failed"
    else:
        verdict = "stage1_failed"

    return {
        "note": "LLM-built (R26/A102), not expert-reviewed",
        "verdict": verdict,
        "stage1_winner": stage1_winner,
        "winning_candidate": winning,
        "baseline_mixed_2mm_listless": base_ll,
        "candidates": evaluated,
        "raw_sha256": collect_raw_sha256(out),
    }


def format_table(res: dict[str, Any]) -> str:
    lines = [
        "# M1-118 `tank_h40` Host-Computed Gravity-Scaled Gate — Results Table (R26/A102)",
        "",
        f"Overall verdict: **{res['verdict']}**"
        + (f" (winning candidate: `{res['winning_candidate']}`)" if res.get("winning_candidate") else ""),
        "",
    ]
    base_ll = res.get("baseline_mixed_2mm_listless") or {}
    if base_ll.get("status") == "done":
        bm = base_ll["metrics"]
        lines += [
            f"Same-card baseline `mixed_2mm` (`listless_float4=true`, gate off): "
            f"`torque={bm['torque_nm']:.5f} N m`, `psps={bm.get('particle_steps_per_s')}`.",
            "",
        ]

    lines += [
        "## Stage 1 Fast Screen",
        "",
        "| Candidate | `tank_h40` ord 0 [mm/s] | `rest_edges_4mm` ord 0 [Pa] | `splash_4mm` T [N m] (ΔT) | `put_back` [%] | Stage 1 |",
        "| --- | ---: | ---: | ---: | ---: | :---: |",
    ]
    for cname, c in res.get("candidates", {}).items():
        s1 = c["stage1"]
        t0 = s1["tank_order_0"]
        re0 = s1["rest_edges_order_0"]
        sp = s1["splash_4mm"]
        t0_s = f"{t0['end_fastest_mm_s']:.2f} ({'PASS' if t0['passed'] else 'FAIL'})" if t0.get("status") == "done" else "missing"
        re0_s = (
            f"{re0['metrics']['sump_scatter_pa']:.2f} ({'PASS' if re0['passed'] else 'FAIL'})"
            if re0.get("status") == "done"
            else "missing"
        )
        sp_s = (
            f"{sp['metrics']['torque_nm']:.4f} ({sp['metrics']['torque_delta_pct']:+.2f}%)"
            if sp.get("status") == "done"
            else "missing"
        )
        pb_s = f"{sp['metrics']['put_back_pct']:.4f}" if sp.get("status") == "done" else "-"
        lines.append(f"| `{cname}` | {t0_s} | {re0_s} | {sp_s} | {pb_s} | {'PASS' if s1['passed'] else 'FAIL'} |")
    lines.append("")

    for cname, c in res.get("candidates", {}).items():
        s2 = c.get("stage2")
        if not s2:
            continue
        lines += [
            f"## Stage 2 Full Foundation Verification — `{cname}` ({'PASS' if s2['passed'] else 'FAIL'})",
            "",
            "### 1. `tank_h40` 5 Memory Orders",
            "",
            "| Order | End fastest [mm/s] | Late mean [mm/s] | Late max [mm/s] | End RMS [mm/s] | Worst p err [%] | Inside | Guard | Verdict |",
            "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
        ]
        for oname, o in s2["tank_h40"]["orders"].items():
            if o.get("status") == "done":
                rms_s = "-" if o.get("end_rms_mm_s") is None else f"{o['end_rms_mm_s']:.3f}"
                lines.append(
                    f"| `{oname}` | {o['end_fastest_mm_s']:.2f} | {o['late_mean_fastest_mm_s']:.2f} | "
                    f"{o['late_max_fastest_mm_s']:.2f} | {rms_s} | {o['worst_pressure_error_pct']:.3f} | "
                    f"{o['inside_tank']}/16000 | {o['guard_uses']} | {'PASS' if o['passed'] else 'FAIL'} |"
                )
        lines += [
            "",
            "### 2. `rest_edges_4mm` 4 Memory Orders",
            "",
            "| Order | `sump_scatter_pa` [Pa] | Housing/Box guard | Program checks | Verdict |",
            "| ---: | ---: | ---: | :---: | :---: |",
        ]
        for oname, o in s2["rest_edges_4mm"]["orders"].items():
            if o.get("status") == "done":
                m = o["metrics"]
                lines.append(
                    f"| `{oname}` | {m['sump_scatter_pa']:.2f} | {m['housing_guard_uses']}/{m['box_guard_uses']} | {m['program_checks']} | {'PASS' if o['passed'] else 'FAIL'} |"
                )
        lines += [
            "",
            "### 3. Dynamic & Drift Regression Suite",
            "",
            "| Case | Key metrics | Baseline / Limit | Delta | Verdict |",
            "| --- | --- | --- | --- | :---: |",
        ]
        if s2["ring_2mm"].get("status") == "done":
            m = s2["ring_2mm"]["metrics"]
            lines.append(
                f"| `ring_2mm` | D_14ms={m['drag_D_14ms']:.4f}, deepest={m['deepest_oil_in_wall_spacings']:.4f} dp, inside={m['oil_inside_gap']} | 0.9075 (±2.0%) | {m['drag_delta_pct']:+.3f}% | {'PASS' if s2['ring_2mm']['passed'] else 'FAIL'} |"
            )
        if s2["couette_050_morris"].get("status") == "done":
            m = s2["couette_050_morris"]["metrics"]
            lines.append(
                f"| `couette_050` (locked Morris) | torque_err={m['torque_error_with_sign_pct']:+.4f}%, profile={m['profile_error_pct']:.4f}% | -37.7075% (±0.2 pp) | {m['torque_delta_pp']:+.4f} pp | {'PASS' if s2['couette_050_morris']['passed'] else 'FAIL'} |"
            )
        if s2["couette_050_central"].get("status") == "done":
            m = s2["couette_050_central"]["metrics"]
            lines.append(
                f"| `couette_050` (`monaghan_central`) | torque_err={m['torque_error_with_sign_pct']:+.4f}%, profile={m['profile_error_pct']:.4f}% | -0.9068% (±0.2 pp) | {m['torque_delta_pp']:+.4f} pp | {'PASS' if s2['couette_050_central']['passed'] else 'FAIL'} |"
            )
        if s2["mixed_2mm"].get("status") == "done":
            m = s2["mixed_2mm"]["metrics"]
            lines.append(
                f"| `mixed_2mm` (standard) | torque={m['torque_nm']:.5f} N m, runaways={m['runaways']}, ledger={m['ledger_closes']} | ±2.0% of baseline | {m['torque_delta_pct']:+.3f}% | {'PASS' if s2['mixed_2mm']['passed'] else 'FAIL'} |"
            )
        if s2["mixed_2mm_listless"].get("status") == "done":
            m = s2["mixed_2mm_listless"]["metrics"]
            pstr = f"parity={m.get('listless_parity_delta_pct', 0.0):+.4f}%"
            tstr = f", speed={m['throughput_delta_pct']:+.2f}%" if "throughput_delta_pct" in m else ""
            lines.append(
                f"| `mixed_2mm` (`listless_float4=true`) | torque={m['torque_nm']:.5f} N m, {pstr}{tstr} | ±0.5% parity, ±3% speed | {m['torque_delta_pct']:+.3f}% | {'PASS' if s2['mixed_2mm_listless']['passed'] else 'FAIL'} |"
            )
        if s2["fall_4mm"].get("status") == "done":
            m = s2["fall_4mm"]["metrics"]
            lines.append(
                f"| `fall_4mm` | folded_excess={m['folded_excess_points']} pp, clumps={m['clumps_pct']}%, deepest={m['deepest_oil_in_wall_spacings']} dp | <3.0 pp / <5% / <=0.5 dp | - | {'PASS' if s2['fall_4mm']['passed'] else 'FAIL'} |"
            )
        lines.append("")
    return "\n".join(lines)


def _read_watch_state(path: pathlib.Path) -> tuple[float, np.ndarray]:
    b = path.read_bytes()
    n, t = struct.unpack("<dd", b[:16])
    arr = np.frombuffer(b, dtype="<f4", offset=16).reshape(int(n), 7)
    return t, arr


def render_slices(out: pathlib.Path, res: dict[str, Any], png_path: pathlib.Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    chosen = res.get("winning_candidate") or res.get("stage1_winner") or (
        "primary" if "primary" in res.get("candidates", {}) else next(iter(res["candidates"]))
    )
    cdir = out / chosen
    cdata = res["candidates"][chosen]
    s2 = cdata.get("stage2")

    if s2:
        orders = s2["tank_h40"]["orders"]
        available = [k for k in range(5) if orders[f"order_{k}"].get("status") == "done"]
    else:
        orders = {"order_0": cdata["stage1"]["tank_order_0"]}
        available = [0] if orders["order_0"].get("status") == "done" else []
    worst_k = max(available, key=lambda k: orders[f"order_{k}"].get("end_fastest_mm_s", -1.0)) if available else 0

    fig, axes = plt.subplots(2, 2, figsize=(12.5, 9.6), dpi=150)

    # Panel (a): tank_h40 worst memory order 2D slice (y <= 3.75 mm)
    ax = axes[0, 0]
    w_states = sorted((cdir / f"tank_order_{worst_k}").glob("state_*.bin"))
    if w_states:
        t_c, arr_c = _read_watch_state(w_states[-1])
        spd_c = np.linalg.norm(arr_c[:, 3:6], axis=1) * 1000.0
        m_c = arr_c[:, 1] <= 0.00375
        sc = ax.scatter(
            arr_c[m_c, 0] * 1000.0,
            arr_c[m_c, 2] * 1000.0,
            c=np.clip(spd_c[m_c], 0, 10.0),
            s=10,
            cmap="viridis",
            vmin=0,
            vmax=10.0,
        )
        fig.colorbar(sc, ax=ax, label="Speed [mm/s] (0..10)")
        o_w = orders[f"order_{worst_k}"]
        st = "PASS" if o_w.get("passed") else "FAIL"
        ax.set_title(
            f"(a) tank_h40 worst order #{worst_k} ({chosen}, t={t_c:.2f} s)\n"
            f"max={o_w['end_fastest_mm_s']:.2f} mm/s, p_err={o_w['worst_pressure_error_pct']:.2f}% ({st})"
        )
    ax.add_patch(Rectangle((0, 0), 50, 100, fill=False, edgecolor="black", lw=1.2))
    ax.set_xlim(-2, 52)
    ax.set_ylim(-2, 105)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("z [mm]")

    # Panel (b): rest_edges_4mm order 0 mid-plane 2D particle slice
    ax = axes[0, 1]
    re_states = sorted((cdir / "rest_edges_order_0/states").glob("*.bin")) if (cdir / "rest_edges_order_0/states").is_dir() else []
    if re_states:
        hdr_re, f_re = judges.read_saved(re_states[-1])
        z_mid = 0.5 * (float(f_re[:, 2].min()) + float(f_re[:, 2].max()))
        m_re = np.abs(f_re[:, 2] - z_mid) <= 0.006
        spd_re = np.linalg.norm(f_re[m_re, 3:6], axis=1) * 1000.0
        sc2 = ax.scatter(
            f_re[m_re, 0] * 1000.0,
            f_re[m_re, 1] * 1000.0,
            c=np.clip(spd_re, 0, 50.0),
            s=6,
            cmap="viridis",
            vmin=0,
            vmax=50.0,
        )
        fig.colorbar(sc2, ax=ax, label="Speed [mm/s] (0..50)")
        re0 = cdata["stage1"]["rest_edges_order_0"]
        re_m = re0.get("metrics", {})
        re_st = "PASS" if re0.get("passed") else "FAIL"
        ax.set_title(
            f"(b) rest_edges_4mm ord 0 mid-plane (t={hdr_re['time_s']:.3f} s)\n"
            f"scatter={re_m.get('sump_scatter_pa')} Pa (<100), guard={re_m.get('housing_guard_uses')}/{re_m.get('box_guard_uses')} ({re_st})"
        )
        ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")

    # Panel (c): splash_4mm mid-plane 2D particle slice
    ax = axes[1, 0]
    sp_states = sorted((cdir / "splash_4mm/states").glob("*.bin")) if (cdir / "splash_4mm/states").is_dir() else []
    if sp_states:
        hdr_sp, f_sp = judges.read_saved(sp_states[-1])
        z_mid = 0.5 * (float(f_sp[:, 2].min()) + float(f_sp[:, 2].max()))
        m_sp = np.abs(f_sp[:, 2] - z_mid) <= 0.006
        spd_sp = np.linalg.norm(f_sp[m_sp, 3:6], axis=1)
        sc3 = ax.scatter(
            f_sp[m_sp, 0] * 1000.0,
            f_sp[m_sp, 1] * 1000.0,
            c=np.clip(spd_sp, 0, 5.0),
            s=4,
            cmap="plasma",
            vmin=0,
            vmax=5.0,
        )
        fig.colorbar(sc3, ax=ax, label="Speed [m/s] (0..5)")
        sp = cdata["stage1"]["splash_4mm"]
        sp_m = sp.get("metrics", {})
        sp_st = "PASS" if sp.get("passed") else "FAIL"
        ax.set_title(
            f"(c) splash_4mm mid-plane (t={hdr_sp['time_s']:.3f} s)\n"
            f"torque={sp_m.get('torque_nm')} N m ({sp_m.get('torque_delta_pct', 0):+.2f}%), put_back={sp_m.get('put_back_pct')}% ({sp_st})"
        )
        ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")

    # Panel (d): tank_h40 speed history across all run memory orders vs 9.9 mm/s limit
    ax = axes[1, 1]
    if (LOCKED_TANK_DIR / "history.csv").is_file():
        t, v, _ = _read_history_csv_full(LOCKED_TANK_DIR / "history.csv")
        ax.semilogy(t, np.maximum(v, 1e-2), color="crimson", lw=1.3, alpha=0.75, label="Locked (A88)")
    if (NO_CORNER_TANK_DIR / "history.csv").is_file():
        t, v, _ = _read_history_csv_full(NO_CORNER_TANK_DIR / "history.csv")
        ax.semilogy(t, np.maximum(v, 1e-2), color="darkorange", lw=1.3, alpha=0.8, label="No corner push (A88)")
    colors = ["#1b9e77", "#66a61e", "#386cb0", "#7570b3", "#1f78b4"]
    for idx, k in enumerate(available):
        hp = cdir / f"tank_order_{k}/history.csv"
        if hp.is_file():
            t, v, _ = _read_history_csv_full(hp)
            lbl = f"{chosen} orders 0..{max(available)}" if idx == 0 else None
            ax.semilogy(t, np.maximum(v, 1e-2), color=colors[k], lw=1.25, alpha=0.92, label=lbl)
    ax.axhline(LIMIT_TANK_FASTEST_MM_S, color="black", ls=":", lw=1.4, label="Limit 9.9 mm/s")
    ax.axvline(1.0, color="gray", ls="-.", lw=1.0, label="Damping ends (1.0 s)")
    n_pass = sum(1 for k in available if orders[f"order_{k}"].get("passed"))
    ax.set_title(f"(d) tank_h40 speed history ({chosen}: {n_pass}/{len(available)} orders PASS)")
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Fastest particle speed [mm/s]")
    ax.grid(True, which="both", alpha=0.25)
    ax.legend(fontsize=8, loc="upper right")

    fig.tight_layout()
    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png_path, dpi=150)
    plt.close(fig)


def run_scene_collect_states(
    prog: pathlib.Path,
    case_path: pathlib.Path,
    run_dir: pathlib.Path,
    save_every: float,
    resume: pathlib.Path | None = None,
) -> int:
    run_dir.mkdir(parents=True, exist_ok=True)
    states_dir = run_dir / "states"
    states_dir.mkdir(exist_ok=True)
    cmd = [str(prog), "run", str(case_path), "--out", str(run_dir / "record.json"), "--save-every", str(save_every)]
    if resume is not None:
        cmd += ["--resume", str(resume)]
    proc = subprocess.Popen(cmd)
    try:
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
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait()
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="M1-118 tank_h40 gravity-scaled gate prepare & judge tool")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_s1 = sub.add_parser("prepare-stage1")
    p_s1.add_argument("out", type=pathlib.Path)
    p_s1.add_argument("--candidate", choices=["primary", "fallback_2a", "fallback_2b"], required=True)

    p_fb = sub.add_parser("decide-stage1-fallback")
    p_fb.add_argument("out", type=pathlib.Path)

    p_sel = sub.add_parser("select-stage2")
    p_sel.add_argument("out", type=pathlib.Path)

    p_s2 = sub.add_parser("prepare-stage2")
    p_s2.add_argument("out", type=pathlib.Path)
    p_s2.add_argument("--candidate", choices=["primary", "fallback_2a", "fallback_2b"], required=True)

    p_sh = sub.add_parser("shuffle-rest-edges")
    p_sh.add_argument("out", type=pathlib.Path)
    p_sh.add_argument("--candidate", choices=["primary", "fallback_2a", "fallback_2b"], required=True)
    p_sh.add_argument("--seed", type=int, required=True)

    p_run = sub.add_parser("run-scene")
    p_run.add_argument("prog", type=pathlib.Path)
    p_run.add_argument("case", type=pathlib.Path)
    p_run.add_argument("run_dir", type=pathlib.Path)
    p_run.add_argument("--save-every", type=float, required=True)
    p_run.add_argument("--resume", type=pathlib.Path, default=None)

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("out", type=pathlib.Path)
    p_judge.add_argument("--repo-out", type=pathlib.Path, required=True)
    p_judge.add_argument("--render-slices", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "prepare-stage1":
        prepare_stage1(args.out, args.candidate)
        return 0
    if args.cmd == "decide-stage1-fallback":
        s1 = evaluate_stage1(args.out, "primary")
        print(decide_stage1_fallback_from_eval(s1))
        return 0
    if args.cmd == "select-stage2":
        print(select_stage2_candidate(args.out))
        return 0
    if args.cmd == "prepare-stage2":
        prepare_stage2(args.out, args.candidate)
        return 0
    if args.cmd == "shuffle-rest-edges":
        shuffle_rest_edges_state(args.out, args.candidate, args.seed)
        return 0
    if args.cmd == "run-scene":
        return run_scene_collect_states(args.prog, args.case, args.run_dir, args.save_every, args.resume)
    if args.cmd == "judge":
        res = evaluate_all(args.out)
        args.repo_out.mkdir(parents=True, exist_ok=True)
        (args.repo_out / "result.json").write_text(json.dumps(res, indent=2) + "\n")
        (args.repo_out / "table.md").write_text(format_table(res))
        if args.render_slices:
            render_slices(args.out, res, args.repo_out / "slices_tank_h40_gravity_gate.png")
        print(f"Verdict: {res['verdict']} (stage1_winner={res['stage1_winner']}, winning={res['winning_candidate']})")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
