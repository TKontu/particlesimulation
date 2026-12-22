#!/usr/bin/env python3
"""M1-118 tank_h40 tighter low-Mach operating-point sweep: prepare, judge, and plot (R26/A100).

LLM-built (R26/A100), not expert-reviewed.

Subcommands:
  analyse.py prepare-stage1 OUT
      Write Stage-1 case JSONs (P1, P2, P3: splash_4mm, tank_h40, rest_edges_4mm) into OUT/cases/.
  analyse.py select-stage2 OUT
      Evaluate Stage 1 and print the winning point ('P1', 'P2', 'P3') with largest tank_h40
      speed margin, or 'none' if no Stage-1 point passes all 3 checks.
  analyse.py prepare-stage2 OUT --point P1|P2|P3
      Write Stage-2 case JSONs (ring_2mm, mixed_2mm std/listless, couette_050 morris/central,
      baseline_mixed_2mm_listless) and header-updated mixed_2mm start states into OUT/cases/.
  analyse.py run-scene PROG CASE RUN_DIR --save-every S
      Run a scene case and preserve all record.state_*.bin snapshots under RUN_DIR/states/.
  analyse.py judge OUT --repo-out DIR [--render-slices]
      Judge all evaluated Stage-1 and Stage-2 runs in OUT against RULES.md, write deterministic
      DIR/result.json, DIR/table.md, and (with --render-slices)
      DIR/slices_tank_h40_low_mach_tune.png.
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
PR350_RESULT_PATH = ROOT / "validation/runs/M1-118/tank_h40_low_mach_gate/result.json"
DATA_ROOT = pathlib.Path("/work/particlesimulation-data")
BASE_2MM_STATE = DATA_ROOT / "validation/metrics/small_set/states/base_2mm_3s.bin"
PR350_RAW_DIR = DATA_ROOT / "validation/runs/M1-118/tank_h40_low_mach_gate/run1"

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

# Physical constants for diagnosis
C0_SPLASH_M_S = 80.0
C0_TANK_M_S = 14.0
H_SPLASH_M = 0.006  # 1.5 * 4 mm
H_TANK_M = 0.00375  # 1.5 * 2.5 mm
NU_OIL_M2_S = 95.0e-6
NU_WATER_M2_S = 1.0e-6

# PR #350 reference points (#1 and #2) for the 5-point response surface
PR350_POINTS: list[dict[str, Any]] = [
    {
        "id": "PR350_#1",
        "beta_min": 1.0,
        "low_mach_cut": 2.0e-4,
        "tank_order0_end_fastest_mm_s": 1.2464,
        "tank_order0_worst_p_pct": 1.6418,
        "rest_edges_scatter_pa": 15.37,
        "splash_torque_nm": 0.0973,
        "splash_torque_delta_pct": -32.7574,
        "splash_put_back_pct": 0.1686,
        "splash_sump_scatter_pa": 36.95,
        "splash_passed": False,
        "tank_order0_passed": True,
        "rest_edges_passed": True,
    },
    {
        "id": "PR350_#2",
        "beta_min": 0.5,
        "low_mach_cut": 2.0e-4,
        "tank_order0_end_fastest_mm_s": 1.9341,
        "tank_order0_worst_p_pct": 1.5501,
        "rest_edges_scatter_pa": 23.09,
        "splash_torque_nm": 0.1057,
        "splash_torque_delta_pct": -26.9523,
        "splash_put_back_pct": 0.1373,
        "splash_sump_scatter_pa": 43.37,
        "splash_passed": False,
        "tank_order0_passed": True,
        "rest_edges_passed": True,
    },
]

STAGE1_ORDER = ("P1", "P2", "P3")

POINTS: dict[str, dict[str, Any]] = {
    "P1": {
        "label": "P1 (beta_min=0.20, low_mach_cut=1.0e-4)",
        "wall_map_corner_convex_only": True,
        "riemann_dissipation_limiter": True,
        "riemann_dissipation_min_beta": 0.20,
        "riemann_dissipation_low_mach_cut": 1.0e-4,
    },
    "P2": {
        "label": "P2 (beta_min=0.15, low_mach_cut=7.5e-5)",
        "wall_map_corner_convex_only": True,
        "riemann_dissipation_limiter": True,
        "riemann_dissipation_min_beta": 0.15,
        "riemann_dissipation_low_mach_cut": 7.5e-5,
    },
    "P3": {
        "label": "P3 (beta_min=0.10, low_mach_cut=5.0e-5)",
        "wall_map_corner_convex_only": True,
        "riemann_dissipation_limiter": True,
        "riemann_dissipation_min_beta": 0.10,
        "riemann_dissipation_low_mach_cut": 5.0e-5,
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
            continue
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


def _point_opts(point: str) -> dict[str, Any]:
    cfg = POINTS[point]
    return {
        "wall_map_corner_convex_only": cfg["wall_map_corner_convex_only"],
        "riemann_dissipation_limiter": cfg["riemann_dissipation_limiter"],
        "riemann_dissipation_min_beta": cfg["riemann_dissipation_min_beta"],
        "riemann_dissipation_low_mach_cut": cfg["riemann_dissipation_low_mach_cut"],
    }


def prepare_stage1(out: pathlib.Path) -> None:
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    base = build_base_cases(["splash_4mm", "tank_h40", "rest_edges_4mm"])
    for pt in STAGE1_ORDER:
        opts = _point_opts(pt)
        for cname in ("splash_4mm", "tank_h40", "rest_edges_4mm"):
            c = copy.deepcopy(base[cname])
            _block(c)["wcsph"].update(opts)
            (cases_dir / f"{pt}_{cname}.json").write_text(json.dumps(c, indent=1) + "\n")


def prepare_stage2(out: pathlib.Path, point: str) -> None:
    if point not in POINTS:
        raise ValueError(f"unknown point {point}")
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    opts = _point_opts(point)
    base = build_base_cases(["ring_2mm", "mixed_2mm", "couette_050"])

    def write_case(fname: str, base_name: str, overrides: dict[str, Any]) -> None:
        c = copy.deepcopy(base[base_name])
        _block(c)["wcsph"].update(overrides)
        (cases_dir / f"{fname}.json").write_text(json.dumps(c, indent=1) + "\n")

    write_case(
        "baseline_mixed_2mm_listless",
        "mixed_2mm",
        {
            "wall_map_reach_test": True,
            "shift_single_precision": True,
            "listless_float4": True,
        },
    )
    write_case(f"{point}_ring_2mm", "ring_2mm", opts)
    write_case(f"{point}_mixed_2mm", "mixed_2mm", opts)
    write_case(
        f"{point}_mixed_2mm_listless",
        "mixed_2mm",
        {
            **opts,
            "wall_map_reach_test": True,
            "shift_single_precision": True,
            "listless_float4": True,
        },
    )
    write_case(f"{point}_couette_050_morris", "couette_050", opts)
    write_case(
        f"{point}_couette_050_central",
        "couette_050",
        {
            **opts,
            "viscosity_form": "monaghan_central",
            "viscous_cfl": 0.05,
        },
    )

    if BASE_2MM_STATE.is_file():
        raw = BASE_2MM_STATE.read_bytes()
        (cases_dir / "base_2mm_3s_baseline_listless.bin").write_bytes(
            patch_state_header(raw, {"shift_single_precision": True, "listless_float4": True})
        )
        state_opts = {
            "wall_map_corner_convex_only": opts["wall_map_corner_convex_only"],
            "riemann_dissipation_min_beta": opts["riemann_dissipation_min_beta"],
            "riemann_dissipation_low_mach_cut": opts["riemann_dissipation_low_mach_cut"],
        }
        (cases_dir / f"{point}_base_2mm_3s.bin").write_bytes(patch_state_header(raw, state_opts))
        (cases_dir / f"{point}_base_2mm_3s_listless.bin").write_bytes(
            patch_state_header(raw, {**state_opts, "shift_single_precision": True, "listless_float4": True})
        )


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
    guard_uses = int((r.get("wall_map_guard") or {}).get("uses", 0))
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
        and (guard_uses == 0)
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
        "guard_uses": guard_uses,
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


def judge_ring_run(run_dir: pathlib.Path) -> dict[str, Any]:
    rec_path = run_dir / "record.json"
    if not rec_path.is_file():
        return {"status": "missing", "passed": False}
    rec = json.loads(rec_path.read_text())
    spec = small_run.load_set()["cases"]["ring_2mm"]
    vals = judges.ring(rec_path, spec)
    return {
        "status": "done",
        "code_revision": rec.get("code_revision"),
        "metrics": vals,
        "elapsed_s": round(float(rec.get("couette", {}).get("performance", {}).get("elapsed_s", 0.0)), 2),
    }


def judge_couette_run(run_dir: pathlib.Path) -> dict[str, Any]:
    rec_path = run_dir / "record.json"
    if not rec_path.is_file():
        return {"status": "missing", "passed": False}
    rec = json.loads(rec_path.read_text())
    spec = small_run.load_set()["cases"]["couette_050"]
    vals = judges.couette(rec_path, spec)
    return {
        "status": "done",
        "code_revision": rec.get("code_revision"),
        "metrics": {
            "profile_error_pct": round(float(vals["profile_error_pct"]), 4),
            "torque_error_pct": round(float(vals["torque_error_pct"]), 4),
            "torque_error_with_sign_pct": round(float(vals["torque_error_with_sign_pct"]), 4),
            "oil_inside_gap": bool(vals["oil_inside_gap"]),
        },
        "elapsed_s": round(float(rec.get("couette", {}).get("performance", {}).get("elapsed_s", 0.0)), 2),
    }


def evaluate_stage1_point(out: pathlib.Path, point: str) -> dict[str, Any]:
    pdir = out / point
    cfg = POINTS[point]
    beta = cfg["riemann_dissipation_min_beta"]
    ma_cut = cfg["riemann_dissipation_low_mach_cut"]

    # 1. splash_4mm (9/9 checks)
    sp_res = judge_scene_run(pdir / "splash_4mm", "splash_4mm")
    if sp_res["status"] == "done":
        m = sp_res["metrics"]
        tq_delta_pct = 100.0 * (m["torque_nm"] - BASELINE_SPLASH_TORQUE) / BASELINE_SPLASH_TORQUE
        pb_delta_pp = m["put_back_pct"] - BASELINE_SPLASH_PUT_BACK_PCT
        m["torque_delta_pct"] = round(tq_delta_pct, 4)
        m["put_back_delta_pp"] = round(pb_delta_pp, 4)
        sp_checks = {
            "sump_scatter_lt_100": m["sump_scatter_pa"] is not None and m["sump_scatter_pa"] < 100.0,
            "runaways_le_0": m["runaways"] <= 0,
            "torque_in_range": 0.1 <= m["torque_nm"] <= 0.2,
            "torque_within_5pct": abs(tq_delta_pct) <= 5.0,
            "late_bath_spread_lt_0_5": m["late_bath_spread_pct"] < 0.5,
            "put_back_lt_0_161": m["put_back_pct"] < 0.161,
            "put_back_within_0_10pp": abs(pb_delta_pp) <= 0.10,
            "ledger_closes": m["ledger_closes"] is True,
            "program_checks": m["program_checks"] is True,
        }
        sp_res["checks"] = sp_checks
        sp_res["checks_passed_count"] = sum(1 for v in sp_checks.values() if v)
        sp_res["passed"] = all(sp_checks.values())

    # 2. tank_h40 order 0
    tk0 = judge_tank_watch_run(pdir / "tank_order_0")

    # 3. rest_edges_4mm
    re_res = judge_scene_run(pdir / "rest_edges_4mm", "rest_edges_4mm")
    if re_res["status"] == "done":
        m = re_res["metrics"]
        re_res["passed"] = (
            m["sump_scatter_pa"] is not None
            and m["sump_scatter_pa"] < 100.0
            and m["housing_guard_uses"] == 0
            and m["box_guard_uses"] == 0
            and m["program_checks"] is True
        )

    stage1_passed = bool(sp_res.get("passed", False) and tk0.get("passed", False) and re_res.get("passed", False))
    nu_art_splash = beta * C0_SPLASH_M_S * H_SPLASH_M / 10.0
    nu_art_tank = beta * C0_TANK_M_S * H_TANK_M / 10.0
    return {
        "point": point,
        "label": cfg["label"],
        "params": {
            "wall_map_corner_convex_only": cfg["wall_map_corner_convex_only"],
            "riemann_dissipation_limiter": cfg["riemann_dissipation_limiter"],
            "riemann_dissipation_min_beta": beta,
            "riemann_dissipation_low_mach_cut": ma_cut,
            "v_cut_splash_mm_s": round(C0_SPLASH_M_S * ma_cut * 1000.0, 3),
            "v_cut_tank_mm_s": round(C0_TANK_M_S * ma_cut * 1000.0, 3),
            "quiescent_nu_art_over_nu_oil": round(nu_art_splash / NU_OIL_M2_S, 2),
            "quiescent_nu_art_over_nu_water": round(nu_art_tank / NU_WATER_M2_S, 2),
        },
        "stage1_passed": stage1_passed,
        "splash_4mm": sp_res,
        "tank_h40_order_0": tk0,
        "rest_edges_4mm": re_res,
    }


def select_stage2_point(stage1: dict[str, dict[str, Any]]) -> str | None:
    """Return the passing Stage-1 point with largest tank_h40 speed margin (lowest
    order-0 end_fastest_mm_s; ties broken by STAGE1_ORDER), or None if none pass.
    """
    passing = [pt for pt in STAGE1_ORDER if stage1.get(pt, {}).get("stage1_passed")]
    if not passing:
        return None
    return min(
        passing,
        key=lambda pt: (
            float(stage1[pt]["tank_h40_order_0"]["end_fastest_mm_s"]),
            STAGE1_ORDER.index(pt),
        ),
    )


def evaluate_stage2(out: pathlib.Path, point: str, baseline_ll_psps: float | None) -> dict[str, Any]:
    pdir = out / point

    orders = {}
    for k in range(5):
        orders[f"order_{k}"] = judge_tank_watch_run(pdir / f"tank_order_{k}")
    tank_5_of_5 = all(v.get("passed", False) for v in orders.values())

    rg_res = judge_ring_run(pdir / "ring_2mm")
    if rg_res["status"] == "done":
        m = rg_res["metrics"]
        rel_pct = 100.0 * (m["drag_D_14ms"] - BASELINE_RING_DRAG) / BASELINE_RING_DRAG
        m["drag_delta_pct"] = round(rel_pct, 4)
        rg_res["passed"] = (
            0.75 <= m["drag_D_14ms"] <= 1.25
            and abs(rel_pct) <= 2.0
            and m["deepest_oil_in_wall_spacings"] <= 0.5
            and m["oil_inside_gap"] is True
        )

    mx_res = judge_scene_run(pdir / "mixed_2mm", "mixed_2mm")
    if mx_res["status"] == "done":
        m = mx_res["metrics"]
        tq_delta_pct = 100.0 * (m["torque_nm"] - BASELINE_MIXED_TORQUE) / BASELINE_MIXED_TORQUE
        m["torque_delta_pct"] = round(tq_delta_pct, 4)
        mx_res["passed"] = (
            abs(tq_delta_pct) <= 2.0
            and m["runaways"] <= 1
            and m["ledger_closes"] is True
            and m["program_checks"] is True
        )

    mxl_res = judge_scene_run(pdir / "mixed_2mm_listless", "mixed_2mm")
    if mxl_res["status"] == "done":
        m = mxl_res["metrics"]
        tq_delta_pct = 100.0 * (m["torque_nm"] - BASELINE_MIXED_TORQUE) / BASELINE_MIXED_TORQUE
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

    cm_res = judge_couette_run(pdir / "couette_050_morris")
    if cm_res["status"] == "done":
        m = cm_res["metrics"]
        delta_pp = m["torque_error_with_sign_pct"] - BASELINE_COUETTE_MORRIS_TORQUE_PCT
        m["torque_delta_pp"] = round(delta_pp, 4)
        cm_res["passed"] = abs(delta_pp) <= 0.2 and m["oil_inside_gap"] is True

    cc_res = judge_couette_run(pdir / "couette_050_central")
    if cc_res["status"] == "done":
        m = cc_res["metrics"]
        delta_pp = m["torque_error_with_sign_pct"] - BASELINE_COUETTE_CENTRAL_TORQUE_PCT
        m["torque_delta_pp"] = round(delta_pp, 4)
        cc_res["passed"] = (
            abs(delta_pp) <= 0.2
            and m["profile_error_pct"] <= 3.0
            and m["torque_error_pct"] <= 3.0
            and m["oil_inside_gap"] is True
        )

    all_stage2 = bool(
        tank_5_of_5
        and rg_res.get("passed", False)
        and mx_res.get("passed", False)
        and mxl_res.get("passed", False)
        and cm_res.get("passed", False)
        and cc_res.get("passed", False)
    )
    return {
        "point": point,
        "passed": all_stage2,
        "tank_h40": {"passed_5_of_5": tank_5_of_5, "orders": orders},
        "ring_2mm": rg_res,
        "mixed_2mm": mx_res,
        "mixed_2mm_listless": mxl_res,
        "couette_050_morris": cm_res,
        "couette_050_central": cc_res,
    }


def build_response_surface(stage1: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ref in PR350_POINTS:
        beta = ref["beta_min"]
        ma = ref["low_mach_cut"]
        rows.append(
            {
                **ref,
                "v_cut_splash_mm_s": round(C0_SPLASH_M_S * ma * 1000.0, 3),
                "v_cut_tank_mm_s": round(C0_TANK_M_S * ma * 1000.0, 3),
                "quiescent_nu_art_over_nu_oil": round((beta * C0_SPLASH_M_S * H_SPLASH_M / 10.0) / NU_OIL_M2_S, 2),
                "quiescent_nu_art_over_nu_water": round((beta * C0_TANK_M_S * H_TANK_M / 10.0) / NU_WATER_M2_S, 2),
            }
        )
    for pt in STAGE1_ORDER:
        d = stage1.get(pt)
        if not d:
            continue
        p = d["params"]
        tk0 = d["tank_h40_order_0"]
        re = d["rest_edges_4mm"]
        sp = d["splash_4mm"]
        rows.append(
            {
                "id": pt,
                "beta_min": p["riemann_dissipation_min_beta"],
                "low_mach_cut": p["riemann_dissipation_low_mach_cut"],
                "v_cut_splash_mm_s": p["v_cut_splash_mm_s"],
                "v_cut_tank_mm_s": p["v_cut_tank_mm_s"],
                "quiescent_nu_art_over_nu_oil": p["quiescent_nu_art_over_nu_oil"],
                "quiescent_nu_art_over_nu_water": p["quiescent_nu_art_over_nu_water"],
                "tank_order0_end_fastest_mm_s": tk0.get("end_fastest_mm_s"),
                "tank_order0_worst_p_pct": tk0.get("worst_pressure_error_pct"),
                "rest_edges_scatter_pa": (re.get("metrics") or {}).get("sump_scatter_pa"),
                "splash_torque_nm": (sp.get("metrics") or {}).get("torque_nm"),
                "splash_torque_delta_pct": (sp.get("metrics") or {}).get("torque_delta_pct"),
                "splash_put_back_pct": (sp.get("metrics") or {}).get("put_back_pct"),
                "splash_sump_scatter_pa": (sp.get("metrics") or {}).get("sump_scatter_pa"),
                "splash_passed": sp.get("passed", False),
                "tank_order0_passed": tk0.get("passed", False),
                "rest_edges_passed": re.get("passed", False),
            }
        )
    return rows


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
                rel = p.relative_to(out).as_posix()
                manifest[rel] = sha256_file(p)
    return dict(sorted(manifest.items()))


def evaluate_all(out: pathlib.Path) -> dict[str, Any]:
    stage1: dict[str, dict[str, Any]] = {}
    for pt in STAGE1_ORDER:
        if (out / pt).is_dir():
            stage1[pt] = evaluate_stage1_point(out, pt)

    selected = select_stage2_point(stage1)
    base_ll = judge_scene_run(out / "baseline_mixed_2mm_listless", "mixed_2mm")
    base_ll_psps = base_ll.get("metrics", {}).get("particle_steps_per_s") if base_ll.get("status") == "done" else None

    stage2: dict[str, Any] | None = None
    if selected is not None:
        stage2 = evaluate_stage2(out, selected, base_ll_psps)
        verdict = "passed" if stage2["passed"] else "stage2_failed"
    else:
        verdict = "stage1_no_operating_point"

    return {
        "note": "LLM-built (R26/A100), not expert-reviewed",
        "verdict": verdict,
        "selected_stage2_point": selected,
        "winning_point": selected if verdict == "passed" else None,
        "stage1": stage1,
        "baseline_mixed_2mm_listless": base_ll if base_ll.get("status") == "done" else None,
        "stage2": stage2,
        "response_surface_5pt": build_response_surface(stage1),
        "raw_sha256": collect_raw_sha256(out),
    }


def format_table(res: dict[str, Any]) -> str:
    lines = [
        "# M1-118 `tank_h40` Tighter Low-Mach Operating-Point Sweep — Results Table (R26/A100)",
        "",
        f"Overall pre-committed verdict: **{res['verdict']}**"
        + (f" (winning point: `{res['winning_point']}`)" if res.get("winning_point") else ""),
        "",
        "## 1. 5-Point `(beta_min, Ma_cut)` Response Surface (PR #350 `#1/#2` + Stage 1 `P1..P3`)",
        "",
        "| Point | `beta_min` | `Ma_cut` | `v_cut` splash [mm/s] | `nu_art/nu_oil` | `tank_h40` ord 0 [mm/s] | `rest_edges` [Pa] | `splash_4mm` T [N m] | `splash` ΔT [%] | `put_back` [%] | Stage 1 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    for r in res.get("response_surface_5pt", []):
        tk = "-" if r.get("tank_order0_end_fastest_mm_s") is None else f"{r['tank_order0_end_fastest_mm_s']:.2f}"
        re_s = "-" if r.get("rest_edges_scatter_pa") is None else f"{r['rest_edges_scatter_pa']:.2f}"
        tq = "-" if r.get("splash_torque_nm") is None else f"{r['splash_torque_nm']:.4f}"
        dtq = "-" if r.get("splash_torque_delta_pct") is None else f"{r['splash_torque_delta_pct']:+.2f}%"
        pb = "-" if r.get("splash_put_back_pct") is None else f"{r['splash_put_back_pct']:.4f}"
        ok = bool(r.get("splash_passed") and r.get("tank_order0_passed") and r.get("rest_edges_passed"))
        lines.append(
            f"| `{r['id']}` | {r['beta_min']:.2f} | {r['low_mach_cut']:.1e} | {r['v_cut_splash_mm_s']:.1f} | "
            f"{r['quiescent_nu_art_over_nu_oil']:.1f}x | {tk} | {re_s} | {tq} | {dtq} | {pb} | {'PASS' if ok else 'FAIL'} |"
        )
    lines.append("")

    s2 = res.get("stage2")
    if s2:
        pt = s2["point"]
        lines += [
            f"## 2. Stage 2 Full 12/12 Confirmation (`{pt}` — `{'PASS' if s2['passed'] else 'FAIL'}`)",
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
            "### 2a. 5-Order `tank_h40` Foundation Gate",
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
            "### 2b. Dynamic Regression Suite",
            "",
            "| Case | Key metrics | Baseline / Limit | Delta | Verdict |",
            "| --- | --- | --- | --- | :---: |",
        ]
        rg = s2["ring_2mm"]
        if rg.get("status") == "done":
            m = rg["metrics"]
            lines.append(
                f"| `ring_2mm` | D_14ms={m['drag_D_14ms']:.4f}, deepest={m['deepest_oil_in_wall_spacings']:.4f} dp, inside={m['oil_inside_gap']} | 0.9075 (±2.0%) | {m['drag_delta_pct']:+.3f}% | {'PASS' if rg['passed'] else 'FAIL'} |"
            )
        mx = s2["mixed_2mm"]
        if mx.get("status") == "done":
            m = mx["metrics"]
            lines.append(
                f"| `mixed_2mm` (standard) | torque={m['torque_nm']:.5f} N m, runaways={m['runaways']}, ledger={m['ledger_closes']} | 0.11936 N m (±2.0%) | {m['torque_delta_pct']:+.3f}% | {'PASS' if mx['passed'] else 'FAIL'} |"
            )
        mxl = s2["mixed_2mm_listless"]
        if mxl.get("status") == "done":
            m = mxl["metrics"]
            pstr = f"parity={m.get('listless_parity_delta_pct', 0.0):+.4f}%"
            tstr = f", speed={m['throughput_delta_pct']:+.2f}%" if "throughput_delta_pct" in m else ""
            lines.append(
                f"| `mixed_2mm` (`listless_float4=true`) | torque={m['torque_nm']:.5f} N m, {pstr}{tstr} | 0.11936 N m (±0.5% parity, ±3% speed) | {m['torque_delta_pct']:+.3f}% | {'PASS' if mxl['passed'] else 'FAIL'} |"
            )
        cm = s2["couette_050_morris"]
        if cm.get("status") == "done":
            m = cm["metrics"]
            lines.append(
                f"| `couette_050` (locked Morris) | torque_err={m['torque_error_with_sign_pct']:+.4f}%, profile={m['profile_error_pct']:.4f}% | -37.7075% (±0.2 pp) | {m['torque_delta_pp']:+.4f} pp | {'PASS' if cm['passed'] else 'FAIL'} |"
            )
        cc = s2["couette_050_central"]
        if cc.get("status") == "done":
            m = cc["metrics"]
            lines.append(
                f"| `couette_050` (`monaghan_central`) | torque_err={m['torque_error_with_sign_pct']:+.4f}%, profile={m['profile_error_pct']:.4f}% | -0.9068% (±0.2 pp) | {m['torque_delta_pp']:+.4f} pp | {'PASS' if cc['passed'] else 'FAIL'} |"
            )
        lines.append("")
    return "\n".join(lines)


def _read_watch_state(path: pathlib.Path) -> tuple[float, np.ndarray]:
    b = path.read_bytes()
    n, t = struct.unpack("<dd", b[:16])
    arr = np.frombuffer(b, dtype="<f4", offset=16).reshape(int(n), 7)
    return t, arr


def _plot_splash_slice(ax: Any, fig: Any, states_dir: pathlib.Path, title: str) -> None:
    states = sorted(states_dir.glob("*.bin")) if states_dir.is_dir() else []
    if states:
        hdr, f = judges.read_saved(states[-1])
        z_mid = 0.5 * (float(f[:, 2].min()) + float(f[:, 2].max()))
        m = np.abs(f[:, 2] - z_mid) <= 0.006
        spd = np.linalg.norm(f[m, 3:6], axis=1)
        sc = ax.scatter(f[m, 0] * 1000.0, f[m, 1] * 1000.0, c=np.clip(spd, 0, 5.0), s=3.5, cmap="plasma", vmin=0, vmax=5.0)
        fig.colorbar(sc, ax=ax, label="Speed [m/s]", fraction=0.046, pad=0.04)
        ax.set_title(f"{title}\n(t={hdr['time_s']:.3f} s)", fontsize=9.5)
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.set_title(f"{title}\n(states unavailable)", fontsize=9.5)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")


def render_slices(out: pathlib.Path, res: dict[str, Any], png_path: pathlib.Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    fig, axes = plt.subplots(2, 3, figsize=(16.5, 9.6), dpi=150)

    # Panel (a): PR #350 #1 frozen-cavity splash_4mm slice
    pr350_sp = PR350_RAW_DIR / "primary/splash_4mm/states"
    _plot_splash_slice(
        axes[0, 0],
        fig,
        pr350_sp,
        "(a) PR #350 #1 (beta=1.0, Ma=2e-4)\nsplash T=0.0973 N m (-32.8%, frozen cavity)",
    )

    # Panels (b), (c), (d): Stage-1 P1, P2, P3 splash_4mm mid-plane slices
    panel_locs = [("P1", axes[0, 1], "(b)"), ("P2", axes[0, 2], "(c)"), ("P3", axes[1, 0], "(d)")]
    for pt, ax, tag in panel_locs:
        s1 = res.get("stage1", {}).get(pt, {})
        sp_m = (s1.get("splash_4mm") or {}).get("metrics") or {}
        sp_ok = (s1.get("splash_4mm") or {}).get("passed", False)
        cfg = POINTS[pt]
        tq = sp_m.get("torque_nm")
        dtq = sp_m.get("torque_delta_pct")
        tq_str = f"T={tq:.4f} N m ({dtq:+.2f}%)" if tq is not None and dtq is not None else "missing"
        _plot_splash_slice(
            ax,
            fig,
            out / pt / "splash_4mm/states",
            f"{tag} {pt} (beta={cfg['riemann_dissipation_min_beta']:.2f}, Ma={cfg['riemann_dissipation_low_mach_cut']:.1e})\n"
            f"splash {tq_str} ({'PASS' if sp_ok else 'FAIL'})",
        )

    # Panel (e): tank_h40 spatial slice (winning / selected point, else P1)
    ax_tk = axes[1, 1]
    chosen = res.get("selected_stage2_point") or "P1"
    s2 = res.get("stage2")
    if s2 and s2.get("point") == chosen:
        orders = s2["tank_h40"]["orders"]
        worst_k = max(range(5), key=lambda k: orders[f"order_{k}"].get("end_fastest_mm_s", -1.0))
        tk_dir = out / chosen / f"tank_order_{worst_k}"
        tk_info = orders[f"order_{worst_k}"]
        ord_label = f"worst order #{worst_k}"
    else:
        tk_dir = out / chosen / "tank_order_0"
        tk_info = (res.get("stage1", {}).get(chosen) or {}).get("tank_h40_order_0") or {}
        ord_label = "order #0"
    w_states = sorted(tk_dir.glob("state_*.bin")) if tk_dir.is_dir() else []
    if w_states:
        t_c, arr_c = _read_watch_state(w_states[-1])
        spd_c = np.linalg.norm(arr_c[:, 3:6], axis=1) * 1000.0
        m_c = arr_c[:, 1] <= 0.00375
        sc_tk = ax_tk.scatter(
            arr_c[m_c, 0] * 1000.0,
            arr_c[m_c, 2] * 1000.0,
            c=np.clip(spd_c[m_c], 0, 10.0),
            s=10,
            cmap="viridis",
            vmin=0,
            vmax=10.0,
        )
        fig.colorbar(sc_tk, ax=ax_tk, label="Speed [mm/s] (0..10)", fraction=0.046, pad=0.04)
        st = "PASS" if tk_info.get("passed") else "FAIL"
        ax_tk.set_title(
            f"(e) tank_h40 {chosen} {ord_label} (t={t_c:.2f} s)\n"
            f"max={tk_info.get('end_fastest_mm_s', float('nan')):.2f} mm/s, "
            f"p_err={tk_info.get('worst_pressure_error_pct', float('nan')):.2f}% ({st})",
            fontsize=9.5,
        )
    ax_tk.add_patch(Rectangle((0, 0), 50, 100, fill=False, edgecolor="black", lw=1.2))
    ax_tk.set_xlim(-2, 52)
    ax_tk.set_ylim(-2, 105)
    ax_tk.set_xlabel("x [mm]")
    ax_tk.set_ylabel("z [mm]")

    # Panel (f): 5-point (beta_min, Ma_cut) tradeoff curve
    ax_tr = axes[1, 2]
    surf = [r for r in res.get("response_surface_5pt", []) if r.get("splash_torque_delta_pct") is not None]
    if surf:
        xs = np.arange(len(surf))
        labels = [f"{r['id']}\n({r['beta_min']:.2f}, {r['low_mach_cut']:.1e})" for r in surf]
        tk_vals = [float(r["tank_order0_end_fastest_mm_s"]) for r in surf]
        re_vals = [float(r["rest_edges_scatter_pa"]) for r in surf]
        sp_vals = [float(r["splash_torque_delta_pct"]) for r in surf]

        l1 = ax_tr.plot(xs, tk_vals, "o-", color="#1b9e77", lw=2.0, label="tank_h40 ord 0 [mm/s] (<=9.9)")
        l2 = ax_tr.plot(xs, [v / 10.0 for v in re_vals], "s--", color="#386cb0", lw=1.8, label="rest_edges / 10 [10 Pa] (<10)")
        ax_tr.axhline(9.9, color="#1b9e77", ls=":", lw=1.2, alpha=0.8)
        ax_tr.axhline(10.0, color="#386cb0", ls=":", lw=1.0, alpha=0.7)
        ax_tr.set_ylabel("tank_h40 [mm/s] & rest_edges [10 Pa]", color="#1b9e77")
        ax_tr.set_xticks(xs)
        ax_tr.set_xticklabels(labels, fontsize=7.5)
        ax_tr.grid(True, alpha=0.25)

        ax_tr2 = ax_tr.twinx()
        l3 = ax_tr2.plot(xs, sp_vals, "D-", color="#d95f02", lw=2.0, label="splash_4mm ΔT [%] (±5%)")
        ax_tr2.axhspan(-5.0, 5.0, color="#d95f02", alpha=0.12)
        ax_tr2.axhline(-5.0, color="#d95f02", ls=":", lw=1.2, alpha=0.8)
        ax_tr2.axhline(5.0, color="#d95f02", ls=":", lw=1.2, alpha=0.8)
        ax_tr2.set_ylabel("splash_4mm torque delta [%]", color="#d95f02")

        all_lines = l1 + l2 + l3
        ax_tr.legend(all_lines, [ln.get_label() for ln in all_lines], fontsize=7.5, loc="lower right")
        ax_tr.set_title(f"(f) 5-point (beta_min, Ma_cut) tradeoff\nverdict: {res['verdict']}", fontsize=9.5)

    fig.tight_layout()
    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png_path, dpi=150)
    plt.close(fig)


def run_scene_collect_states(prog: pathlib.Path, case_path: pathlib.Path, run_dir: pathlib.Path, save_every: float) -> int:
    run_dir.mkdir(parents=True, exist_ok=True)
    states_dir = run_dir / "states"
    states_dir.mkdir(exist_ok=True)
    cmd = [str(prog), "run", str(case_path), "--out", str(run_dir / "record.json"), "--save-every", str(save_every)]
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
    ap = argparse.ArgumentParser(description="M1-118 tank_h40 tighter low-Mach sweep prepare & judge tool")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_s1 = sub.add_parser("prepare-stage1")
    p_s1.add_argument("out", type=pathlib.Path)

    p_sel = sub.add_parser("select-stage2")
    p_sel.add_argument("out", type=pathlib.Path)

    p_s2 = sub.add_parser("prepare-stage2")
    p_s2.add_argument("out", type=pathlib.Path)
    p_s2.add_argument("--point", choices=list(STAGE1_ORDER), required=True)

    p_run = sub.add_parser("run-scene")
    p_run.add_argument("prog", type=pathlib.Path)
    p_run.add_argument("case", type=pathlib.Path)
    p_run.add_argument("run_dir", type=pathlib.Path)
    p_run.add_argument("--save-every", type=float, required=True)

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("out", type=pathlib.Path)
    p_judge.add_argument("--repo-out", type=pathlib.Path, required=True)
    p_judge.add_argument("--render-slices", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "prepare-stage1":
        prepare_stage1(args.out)
        return 0
    if args.cmd == "select-stage2":
        stage1 = {pt: evaluate_stage1_point(args.out, pt) for pt in STAGE1_ORDER if (args.out / pt).is_dir()}
        sel = select_stage2_point(stage1)
        print(sel if sel is not None else "none")
        return 0
    if args.cmd == "prepare-stage2":
        prepare_stage2(args.out, args.point)
        return 0
    if args.cmd == "run-scene":
        return run_scene_collect_states(args.prog, args.case, args.run_dir, args.save_every)
    if args.cmd == "judge":
        res = evaluate_all(args.out)
        args.repo_out.mkdir(parents=True, exist_ok=True)
        (args.repo_out / "result.json").write_text(json.dumps(res, indent=2) + "\n")
        (args.repo_out / "table.md").write_text(format_table(res))
        if args.render_slices:
            render_slices(args.out, res, args.repo_out / "slices_tank_h40_low_mach_tune.png")
        print(f"Verdict: {res['verdict']} (selected_stage2={res['selected_stage2_point']}, winning={res['winning_point']})")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
