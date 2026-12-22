#!/usr/bin/env python3
"""M1-118 Foundation: Decision 0033 §1 jet_032 Cure C2c + below_ksum = 0.95 on exact_wall_map (R26/A99).

LLM-built (R26/A99), not expert-reviewed. Uses canonical small_set/run.py, small_set/judges.py,
and jet_pressure_cause/analyse.py. Deterministic outputs (byte-identical result.json, table.md,
SUMMARY.md across consecutive runs; zero absolute worktree paths).

Usage:
    analyse.py prepare --binary BIN --out OUT [--state STATE]
    analyse.py run --out OUT [--state STATE]
    analyse.py judge --out OUT [--report-dir DIR] [--render-slices]
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import math
import os
import pathlib
import shutil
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
DEFAULT_STATE = pathlib.Path("/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin")
DEFAULT_JET_LOCKED = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118/option_switches/jet_locked")
DEFAULT_JET_VDENS = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118/jet_vdens_check/run1/jet_vdens_locked")
DEFAULT_JET_PR345 = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118/jet_and_convex_cure/run1/stage_b_jet_vnear075")
FALLBACK_FIG20_ROOT = pathlib.Path("/work/particlesimulation")
SLICE_FILENAME = "slices_jet_c2c_cure.png"
CANONICAL_RAW_DIR = "/work/particlesimulation-data/validation/runs/M1-118/jet_c2c_cure/run1"

sys.path.insert(0, str(SMALL_SET_DIR))
import judges  # noqa: E402
import run as small_run  # noqa: E402

LISTLESS_OPTS = {
    "listless_float4": True,
    "wall_map_reach_test": True,
    "shift_single_precision": True,
}

CANDIDATES: dict[str, dict[str, Any]] = {
    "c1": {
        "label": "Candidate #1 (C2c + below_ksum=0.95)",
        "wcsph": {
            "wall_density_prescribed_velocity": True,
            "wall_density_ghost_ramp_spacings": 0.30,
            "wall_density_ghost_within_spacings": 0.75,
            "wall_density_ghost_impact_mach": 0.0025,
            "density_reset_two_sided_below_ksum": 0.95,
        },
    },
    "f2a": {
        "label": "Fallback #2a (C2c + below_ksum=0.97)",
        "wcsph": {
            "wall_density_prescribed_velocity": True,
            "wall_density_ghost_ramp_spacings": 0.30,
            "wall_density_ghost_within_spacings": 0.75,
            "wall_density_ghost_impact_mach": 0.0025,
            "density_reset_two_sided_below_ksum": 0.97,
        },
    },
    "f2b": {
        "label": "Fallback #2b (ramp=0.25, vmach=0.0030, below_ksum=0.95)",
        "wcsph": {
            "wall_density_prescribed_velocity": True,
            "wall_density_ghost_ramp_spacings": 0.25,
            "wall_density_ghost_within_spacings": 0.75,
            "wall_density_ghost_impact_mach": 0.0030,
            "density_reset_two_sided_below_ksum": 0.95,
        },
    },
}

BASELINE_RUNS: list[tuple[str, str, dict[str, Any]]] = [
    ("base_mixed_2mm", "mixed_2mm", {}),
    ("base_mixed_2mm_listless", "mixed_2mm", {**LISTLESS_OPTS}),
]

# Locked baselines (accepted.json & prior M1-118 notes)
BASE_RING_DRAG = 0.9075
BASE_RING_RHO_LOCKED = (885.70, 885.84)
BASE_RING_RHO_PR338 = (884.51, 890.24)
BASE_RING_RHO_PR345 = (913.92, 917.56)
RING_RHO_MAX_LIMIT = 892.0
BASE_SPLASH_TORQUE = 0.1447
BASE_SPLASH_PUT_BACK_PCT = 0.0843
BASE_MIXED_TORQUE = 0.11936
BASE_MIXED_PSPS_ACCEPTED = 1233776.472811868
JET_GUARD_LIMIT = 50_000
BASE_DAM_LOCKED = {
    "front_speed": 1.78707,
    "area_peak_mb": 360.3938,
    "later_over_measured": 1.88874,
    "impulse_88ms_mb_s": 8.13805,
}
BASE_DAM_PR338 = {
    "front_speed": 1.7717,
    "area_peak_mb": 297.10,
    "later_over_measured": 1.6621,
    "impulse_88ms_mb_s": 7.1246,
}

REQUIRED_SUITE_KEYS = [
    "jet_032",
    "jet_032_listless",
    "splash_4mm",
    "ring_2mm",
    "rest_4mm",
    "fall_4mm",
    "mixed_2mm",
    "mixed_2mm_listless",
]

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


def candidate_runs(cand_id: str) -> list[tuple[str, str, dict[str, Any]]]:
    opts = dict(CANDIDATES[cand_id]["wcsph"])
    opts_ll = {**opts, **LISTLESS_OPTS}
    return [
        (f"{cand_id}_jet_032", "jet_032", opts),
        (f"{cand_id}_jet_032_listless", "jet_032", opts_ll),
        (f"{cand_id}_splash_4mm", "splash_4mm", opts),
        (f"{cand_id}_ring_2mm", "ring_2mm", opts),
        (f"{cand_id}_rest_4mm", "rest_4mm", opts),
        (f"{cand_id}_fall_4mm", "fall_4mm", opts),
        (f"{cand_id}_mixed_2mm", "mixed_2mm", opts),
        (f"{cand_id}_mixed_2mm_listless", "mixed_2mm", opts_ll),
        (f"{cand_id}_dam_5mm", "dam_5mm", opts),
    ]


def patch_state_header(raw: bytes, wcsph_extra: dict[str, Any]) -> bytes:
    """Return a copy of a PSSTATE format-2 saved state with identical liquid bits and
    `wcsph_extra` keys updated in-place (if already present) or inserted in exact
    alphabetical order, updating `case_fnv1a64` and the trailing FNV-1a 64 checksum.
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
    dec = json.JSONDecoder()
    for k, v in sorted(wcsph_extra.items()):
        if k == "wall_map_reach_test":
            # saved_state.rs strips wall_map_reach_test before computing case_hash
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


def build_configs(s: dict[str, Any], runs: list[tuple[str, str, dict[str, Any]]]) -> dict[str, tuple[str, dict[str, Any], dict[str, Any]]]:
    base_names = sorted({bn for _, bn, _ in runs})
    with tempfile.TemporaryDirectory() as tmp:
        base_paths = small_run.write_cases(s, base_names, pathlib.Path(tmp) / "cases")
        base_cases = {k: json.loads(p.read_text()) for k, p in base_paths.items()}
    out: dict[str, tuple[str, dict[str, Any], dict[str, Any]]] = {}
    for run_name, base_name, extra in runs:
        case = copy.deepcopy(base_cases[base_name])
        block = case.get("scene") or case.get("couette") or case.get("dam_break") or case
        block["wcsph"].update(extra)
        out[run_name] = (base_name, case, extra)
    return out


def write_and_preflight(
    s: dict[str, Any],
    prog: pathlib.Path,
    out: pathlib.Path,
    runs: list[tuple[str, str, dict[str, Any]]],
    state: pathlib.Path,
) -> dict[str, Any]:
    (out / "cases").mkdir(parents=True, exist_ok=True)
    configs = build_configs(s, runs)
    raw_state = state.read_bytes() if state.is_file() else None
    preflight: dict[str, Any] = {}
    for run_name, (base_name, case_obj, extra) in configs.items():
        case_path = out / "cases" / f"{run_name}.json"
        case_path.write_text(json.dumps(case_obj, indent=1) + "\n")
        use_state = None
        if s["cases"][base_name].get("resume"):
            if raw_state is None:
                raise SystemExit(f"error: resume state {state} missing for {run_name}")
            patched = patch_state_header(raw_state, extra)
            use_state = out / "cases" / f"{run_name}_state.bin"
            use_state.write_bytes(patched)
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": ""}
        c = s["cases"][base_name]
        if c.get("resume"):
            cmd = small_run.command(s, base_name, prog, case_path, case_path.parent, use_state)
            p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300)
            ok = p.returncode != 0 and small_run.NO_CARD in p.stderr
            why = "" if ok else (p.stderr.strip() or p.stdout.strip())[-400:]
        elif c["block"] == "scene":
            p = subprocess.run([str(prog), "run", str(case_path), "--init-only"], env=env, capture_output=True, text=True, timeout=300)
            ok = p.returncode == 0
            why = "" if ok else (p.stderr.strip() or p.stdout.strip())[-400:]
        else:
            p = subprocess.run([str(prog), "run", str(case_path)], env=env, capture_output=True, text=True, timeout=300)
            ok = p.returncode != 0 and small_run.NO_CARD in p.stderr
            why = "" if ok else (p.stderr.strip() or p.stdout.strip())[-400:]
        preflight[run_name] = {"base_case": base_name, "accepted": ok, "refusal": why}
        if not ok:
            raise SystemExit(f"error: program refused {run_name}: {why}")
    return preflight


def run_one(
    s: dict[str, Any],
    out: pathlib.Path,
    run_name: str,
    base_name: str,
    card: str,
) -> None:
    d = out / run_name
    leg_file = d / "leg.json"
    rec_file = d / "record.json"
    if leg_file.exists() and rec_file.exists():
        leg = small_run.read_leg(s, base_name, d)
        if leg["status"] == "done":
            print(f"[skip] {run_name}: already done", flush=True)
            return
        shutil.rmtree(d)
    elif d.exists():
        shutil.rmtree(d)

    c = s["cases"][base_name]
    case_path = out / "cases" / f"{run_name}.json"
    save = c.get("save_every_s")
    use_state = (out / "cases" / f"{run_name}_state.bin") if c.get("resume") else None
    small_run.run_leg(s, base_name, out / "program", case_path, d, card, state=use_state, save=save)


def evaluate_jet_run(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "jet_032", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    rec = leg["record"]
    db = rec["dam_break"]
    m_judge = small_run.figures(s, "jet_032", run_dir, leg)
    jc = load_jet_cause()
    probes_csv = run_dir / "record_probes.csv"
    wall_probes = [f"w{k}" for k in range(-40, 40)]
    t, p_mat = jc.load_probes_csv(probes_csv, wall_probes)
    w = (t >= 0.15) & (t <= 0.30)
    f_signed = (p_mat[w].sum(axis=1) * 0.01) / 781.648
    f_clamped = (np.maximum(p_mat[w], 0.0).sum(axis=1) * 0.01) / 781.648
    neg_frac = float((p_mat[w] < 0.0).mean())
    std_t = float(np.std(f_signed))
    dt_p = float(np.median(np.diff(t[w]))) if w.sum() > 2 else 1.0
    dom_freq = 0.0
    if w.sum() > 8:
        spec = np.abs(np.fft.rfft(f_signed - f_signed.mean()))
        freqs = np.fft.rfftfreq(len(f_signed), d=dt_p)
        if len(spec) > 1:
            dom_freq = float(freqs[1 + int(np.argmax(spec[1:]))])

    clamped_mean = float(f_clamped.mean())
    signed_mean = float(f_signed.mean())
    judge_f = m_judge.get("force_over_momentum_flux")
    clumps = float(m_judge.get("clumps_pct", 999.0))
    behind = int(m_judge.get("most_behind_plate_at_a_saved_time", 999))
    guard = db.get("wall_map_guard", {})
    guard_uses = int(guard.get("uses", 0))
    wall_s = float(db.get("wall_time_s", rec.get("elapsed_wall_time_s", 0.0)))

    checks = {
        "judge_steady_band": judge_f is not None and 0.95 <= float(judge_f) <= 1.05,
        "clamped_band": 0.95 <= clamped_mean <= 1.05,
        "signed_band": 0.95 <= signed_mean <= 1.05,
        "std_t_level": std_t < 0.05,
        "clumps_zero": clumps == 0.0,
        "behind_zero": behind == 0,
        "guard_target": guard_uses < JET_GUARD_LIMIT,
    }
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "judge_force": judge_f,
        "clamped_force": clamped_mean,
        "signed_force": signed_mean,
        "std_t_signed": std_t,
        "neg_probe_frac": neg_frac,
        "dom_freq_hz": dom_freq,
        "lost_momentum": m_judge.get("lost_momentum"),
        "clumps_pct": clumps,
        "most_behind_plate": behind,
        "guard_uses": guard_uses,
        "wall_time_s": wall_s,
        "judge_raw": m_judge,
    }


def evaluate_splash_run(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "splash_4mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    rec = leg["record"]
    sc = rec["scene"]
    m = small_run.figures(s, "splash_4mm", run_dir, leg)
    checks = {
        "sump_scatter_pa": m["sump_scatter_pa"] < 100.0,
        "runaways": m["runaways"] <= 0,
        "torque_band": 0.1 <= m["torque_nm"] <= 0.2,
        "torque_parity": abs(m["torque_nm"] - BASE_SPLASH_TORQUE) / BASE_SPLASH_TORQUE <= 0.05,
        "late_bath_spread_pct": m["late_bath_spread_pct"] < 0.5,
        "put_back_limit": m["put_back_pct"] <= 0.161,
        "put_back_parity": abs(m["put_back_pct"] - BASE_SPLASH_PUT_BACK_PCT) <= 0.10,
        "ledger_closes": bool(m["ledger_closes"]),
        "program_checks": bool(m["program_checks"]),
    }
    guard = sc.get("wall_map_guard", {})
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": m,
        "torque_delta_pct": 100.0 * (m["torque_nm"] - BASE_SPLASH_TORQUE) / BASE_SPLASH_TORQUE,
        "put_back_delta_pp": m["put_back_pct"] - BASE_SPLASH_PUT_BACK_PCT,
        "guard_uses": int(guard.get("uses", 0)),
        "guard_by_group": {g: int(t.get("uses", 0)) for g, t in zip(guard.get("wall_groups", []), guard.get("totals", []))},
        "wall_time_s": float(rec.get("elapsed_wall_time_s", 0.0)),
    }


def evaluate_rest_4mm(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "rest_4mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    m = small_run.figures(s, "rest_4mm", run_dir, leg)
    checks = {
        "sump_scatter_pa": m["sump_scatter_pa"] < 100.0,
        "housing_guard_uses": m["housing_guard_uses"] == 0,
        "program_checks": bool(m["program_checks"]),
    }
    return {"status": "done", "passed": all(checks.values()), "checks": checks, "metrics": m}


def evaluate_ring_2mm(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "ring_2mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    rec = leg["record"]
    c = rec["couette"]
    m = small_run.figures(s, "ring_2mm", run_dir, leg)
    delta_pct = 100.0 * (m["drag_D_14ms"] - BASE_RING_DRAG) / BASE_RING_DRAG
    rho_range = c.get("final_density_range_kg_m3", [None, None])
    rho_min = float(rho_range[0]) if rho_range and rho_range[0] is not None else None
    rho_max = float(rho_range[1]) if rho_range and rho_range[1] is not None else None
    guard_uses = int(c.get("wall_map_guard", {}).get("uses", 0))
    checks = {
        "drag_band": 0.75 <= m["drag_D_14ms"] <= 1.25,
        "drag_parity": abs(delta_pct) <= 2.0,
        "deepest": m["deepest_oil_in_wall_spacings"] <= 0.5,
        "oil_inside_gap": bool(m["oil_inside_gap"]),
        "zero_ratchet_rho_max": rho_max is not None and rho_max < RING_RHO_MAX_LIMIT,
    }
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": m,
        "drag_delta_pct": delta_pct,
        "rho_min_kg_m3": rho_min,
        "rho_max_kg_m3": rho_max,
        "guard_uses": guard_uses,
    }


def evaluate_fall_4mm(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "fall_4mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    m = small_run.figures(s, "fall_4mm", run_dir, leg)
    checks = {
        "folded_excess_points": m["folded_excess_points"] < 3.0,
        "clumps_pct": m["clumps_pct"] < 5.0,
        "deepest": m["deepest_oil_in_wall_spacings"] <= 0.5,
    }
    return {"status": "done", "passed": all(checks.values()), "checks": checks, "metrics": m}


def evaluate_mixed_2mm(
    s: dict[str, Any],
    run_dir: pathlib.Path,
    ref_torque: float | None = None,
    ref_psps: float | None = None,
) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "mixed_2mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    m = small_run.figures(s, "mixed_2mm", run_dir, leg)
    psps = float(leg["speed"]["psps"]) if leg.get("speed") and leg["speed"].get("psps") else None
    delta_base_pct = 100.0 * (m["torque_nm"] - BASE_MIXED_TORQUE) / BASE_MIXED_TORQUE
    checks = {
        "torque_parity_base": abs(delta_base_pct) <= 2.0,
        "runaways": m["runaways"] <= 1,
        "ledger_closes": bool(m["ledger_closes"]),
        "program_checks": bool(m["program_checks"]),
    }
    parity_ref_pct = None
    if ref_torque is not None and ref_torque != 0.0:
        parity_ref_pct = 100.0 * (m["torque_nm"] - ref_torque) / ref_torque
        checks["listless_parity"] = abs(parity_ref_pct) <= 0.5
    psps_delta_pct = None
    if psps is not None and ref_psps is not None and ref_psps > 0.0:
        psps_delta_pct = 100.0 * (psps - ref_psps) / ref_psps
        checks["throughput_parity"] = abs(psps_delta_pct) <= 3.0
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": m,
        "torque_delta_base_pct": delta_base_pct,
        "parity_ref_pct": parity_ref_pct,
        "psps": psps,
        "psps_delta_pct": psps_delta_pct,
        "clock_mhz": leg.get("clock", {}).get("mhz"),
    }


def evaluate_dam_5mm(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "scored": False}
    leg = small_run.read_leg(s, "dam_5mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "scored": False}
    rec = leg["record"]
    db = rec["dam_break"]
    fig20 = ROOT / "validation/runs/M1-027/fig20_curves.csv"
    root_for_dam = ROOT
    if not fig20.is_file():
        fb = FALLBACK_FIG20_ROOT / "validation/runs/M1-027/fig20_curves.csv"
        if fb.is_file():
            root_for_dam = FALLBACK_FIG20_ROOT
        else:
            return {
                "status": "done",
                "scored": False,
                "why": "fig20_curves.csv not present locally",
                "guard_uses": int(db.get("wall_map_guard", {}).get("uses", 0)),
            }
    old_root = judges.ROOT
    try:
        judges.ROOT = root_for_dam
        m = small_run.figures(s, "dam_5mm", run_dir, leg)
    finally:
        judges.ROOT = old_root
    return {
        "status": "done",
        "scored": True,
        "metrics": m,
        "guard_uses": int(db.get("wall_map_guard", {}).get("uses", 0)),
    }


def evaluate_candidate(
    s: dict[str, Any],
    out: pathlib.Path,
    cand_id: str,
    base_psps_std: float | None,
    base_psps_ll: float | None,
) -> dict[str, Any]:
    jet_std = evaluate_jet_run(s, out / f"{cand_id}_jet_032")
    jet_ll = evaluate_jet_run(s, out / f"{cand_id}_jet_032_listless")
    if jet_std.get("status") == "done" and jet_ll.get("status") == "done":
        cl_diff = 100.0 * abs(jet_ll["clamped_force"] - jet_std["clamped_force"]) / jet_std["clamped_force"]
        sg_diff = 100.0 * abs(jet_ll["signed_force"] - jet_std["signed_force"]) / jet_std["signed_force"]
        jet_ll["clamped_parity_pct"] = cl_diff
        jet_ll["signed_parity_pct"] = sg_diff
        jet_ll["checks"]["listless_parity"] = cl_diff <= 1.0 and sg_diff <= 1.0
        jet_ll["passed"] = all(jet_ll["checks"].values())

    mx_std = evaluate_mixed_2mm(s, out / f"{cand_id}_mixed_2mm", ref_psps=base_psps_std)
    mx_ref_t = mx_std["metrics"]["torque_nm"] if mx_std.get("status") == "done" else None
    mx_ll = evaluate_mixed_2mm(
        s,
        out / f"{cand_id}_mixed_2mm_listless",
        ref_torque=mx_ref_t,
        ref_psps=base_psps_ll,
    )
    results = {
        "jet_032": jet_std,
        "jet_032_listless": jet_ll,
        "splash_4mm": evaluate_splash_run(s, out / f"{cand_id}_splash_4mm"),
        "ring_2mm": evaluate_ring_2mm(s, out / f"{cand_id}_ring_2mm"),
        "rest_4mm": evaluate_rest_4mm(s, out / f"{cand_id}_rest_4mm"),
        "fall_4mm": evaluate_fall_4mm(s, out / f"{cand_id}_fall_4mm"),
        "mixed_2mm": mx_std,
        "mixed_2mm_listless": mx_ll,
        "dam_5mm": evaluate_dam_5mm(s, out / f"{cand_id}_dam_5mm"),
    }
    passed = all(results[k]["passed"] for k in REQUIRED_SUITE_KEYS)
    return {
        "id": cand_id,
        "label": CANDIDATES[cand_id]["label"],
        "wcsph": CANDIDATES[cand_id]["wcsph"],
        "passed": passed,
        "results": results,
    }


def select_fallback(c1_eval: dict[str, Any]) -> str | None:
    """Pre-committed RULES.md bounded fallback trigger."""
    r = c1_eval["results"]
    if c1_eval["passed"]:
        return None
    others_for_2a = ["jet_032", "jet_032_listless", "splash_4mm", "ring_2mm", "rest_4mm", "mixed_2mm", "mixed_2mm_listless"]
    if all(r[k]["passed"] for k in others_for_2a) and not r["fall_4mm"]["passed"]:
        return "f2a"
    others_for_2b = ["fall_4mm", "splash_4mm", "ring_2mm", "rest_4mm"]
    jet_missed = not (r["jet_032"]["passed"] and r["jet_032_listless"]["passed"])
    if all(r[k]["passed"] for k in others_for_2b) and jet_missed:
        return "f2b"
    return None


def compute_verdict(c1_eval: dict[str, Any], fb_eval: dict[str, Any] | None) -> str:
    if c1_eval["passed"]:
        return "passed_primary"
    if fb_eval is not None and fb_eval["passed"]:
        return f"passed_fallback_{fb_eval['id'][1:]}"
    return "failed"


def render_slices(out: pathlib.Path, report_dir: pathlib.Path, active_id: str, active_eval: dict[str, Any]) -> pathlib.Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    jc = load_jet_cause()
    jet_dir = out / f"{active_id}_jet_032"
    splash_dir = out / f"{active_id}_splash_4mm"
    ring_res = active_eval["results"]["ring_2mm"]
    cfg = CANDIDATES[active_id]["wcsph"]

    fig, axes = plt.subplots(2, 2, figsize=(13.8, 9.4), dpi=140)

    # Panel 1: 2D spatial particle slice of jet_032 C2c at t=0.25s (colored by pressure)
    ax = axes[0, 0]
    st_path = jet_dir / "record_states/state_0250.bin"
    if st_path.is_file():
        t_s, arr = jc.read_state_bin(st_path)
        x, y, z, p = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 6]
        slab_mid = 0.5 * (z.min() + z.max())
        sl = (np.abs(z - slab_mid) <= 0.006) & (x >= 1.48) & (np.abs(y - 2.40) <= 0.36)
        sc = ax.scatter(x[sl], y[sl] - 2.40, c=p[sl] / 1000.0, s=4, cmap="coolwarm", vmin=-2.0, vmax=4.5, rasterized=True)
        ax.axvline(1.61, color="black", lw=2.0, label="plate x=1.61 m")
        fig.colorbar(sc, ax=ax, label="p [kPa]")
        ax.set_title(
            f"jet_032 {active_id} (ramp={cfg['wall_density_ghost_ramp_spacings']}, "
            f"mach={cfg['wall_density_ghost_impact_mach']}, bk={cfg['density_reset_two_sided_below_ksum']}) t={t_s:.2f}s"
        )
        ax.set_xlabel("x [m]")
        ax.set_ylabel("y - y_axis [m]")
        ax.set_xlim(1.48, 1.62)
        ax.set_ylim(-0.35, 0.35)
        ax.legend(loc="upper left", fontsize=8)
    else:
        ax.text(0.5, 0.5, "jet state missing", ha="center", va="center")

    # Panel 2: jet_032 plate force time series (locked vs PR#338 vs PR#345 vs C2c)
    ax = axes[0, 1]
    for label, pdir, color, alpha, lw in [
        ("locked (false)", DEFAULT_JET_LOCKED, "#999999", 0.50, 1.0),
        ("vdens=true (PR#338)", DEFAULT_JET_VDENS, "#d95f02", 0.55, 1.0),
        ("vnear=0.75 (PR#345)", DEFAULT_JET_PR345, "#7570b3", 0.55, 1.0),
        (f"{active_id} C2c (clamped)", jet_dir, "#1b9e77", 0.95, 1.6),
    ]:
        pcsv = pdir / "record_probes.csv"
        if pcsv.is_file():
            t, pm = jc.load_probes_csv(pcsv, [f"w{k}" for k in range(-40, 40)])
            w = (t >= 0.15) & (t <= 0.30)
            fc = (np.maximum(pm[w], 0.0).sum(axis=1) * 0.01) / 781.648
            ax.plot(t[w], fc, label=f"{label}: {fc.mean():.4f}", color=color, alpha=alpha, lw=lw)
    pcsv_c2c = jet_dir / "record_probes.csv"
    if pcsv_c2c.is_file():
        t, pm = jc.load_probes_csv(pcsv_c2c, [f"w{k}" for k in range(-40, 40)])
        w = (t >= 0.15) & (t <= 0.30)
        fs = (pm[w].sum(axis=1) * 0.01) / 781.648
        ax.plot(t[w], fs, label=f"{active_id} C2c (signed): {fs.mean():.4f}", color="#00441b", ls="--", alpha=0.9, lw=1.2)
    ax.axhspan(0.95, 1.05, color="#1b9e77", alpha=0.14, label="[0.95, 1.05] target")
    ax.axhline(1.0, color="black", ls=":", lw=0.8)
    ax.set_title("jet_032 Plate Force / Momentum Flux (0.15-0.30 s)")
    ax.set_xlabel("t [s]")
    ax.set_ylabel("F / flux")
    ax.set_ylim(0.5, 2.1)
    ax.legend(loc="upper right", fontsize=7.5)

    # Panel 3: 2D spatial particle slice of splash_4mm (z mid-plane, colored by speed)
    ax = axes[1, 0]
    f4 = splash_dir / "frames/frame_4.csv"
    if f4.is_file():
        arr = np.loadtxt(f4, delimiter=",", skiprows=2)
        x, y, z, spd = arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4]
        sl = np.abs(z - 0.052) <= 0.010
        sc = ax.scatter(x[sl], y[sl], c=spd[sl], s=4, cmap="viridis", vmin=0.0, vmax=6.0, rasterized=True)
        th = np.linspace(0, 2 * math.pi, 180)
        ax.plot(0.134 + 0.0805 * np.cos(th), 0.1364 + 0.0805 * np.sin(th), "r-", lw=1.4, label="disk")
        ax.plot([0.264, 0.344, 0.344, 0.264, 0.264], [0.0, 0.0, 0.266, 0.266, 0.0], "k-", lw=1.2, label="collector")
        fig.colorbar(sc, ax=ax, label="speed [m/s]")
        sp_m = active_eval["results"]["splash_4mm"].get("metrics", {})
        ax.set_title(
            f"splash_4mm {active_id} t=0.15s (T={sp_m.get('torque_nm', 0):.4f} N m, "
            f"pb={sp_m.get('put_back_pct', 0):.4f}%)"
        )
        ax.set_xlabel("x [m]")
        ax.set_ylabel("y [m]")
        ax.set_aspect("equal")
        ax.set_xlim(0.0, 0.394)
        ax.set_ylim(0.0, 0.266)
    else:
        ax.text(0.5, 0.5, "splash frame missing", ha="center", va="center")

    # Panel 4: ring_2mm final density range (confirming zero ratchet vs PR#345)
    ax = axes[1, 1]
    labels = ["locked\n(vfac=2)", "PR#338\n(vfac=1)", "PR#345\n(vnear=0.75)", f"{active_id} C2c\n(ramp+mach)"]
    c_min = ring_res.get("rho_min_kg_m3") or 885.0
    c_max = ring_res.get("rho_max_kg_m3") or 885.0
    ranges = [BASE_RING_RHO_LOCKED, BASE_RING_RHO_PR338, BASE_RING_RHO_PR345, (c_min, c_max)]
    colors = ["#4c72b0", "#dd8452", "#c44e52", "#1b9e77"]
    xs = np.arange(len(labels))
    for i, ((rlo, rhi), col) in enumerate(zip(ranges, colors)):
        ax.bar(i, max(rhi - rlo, 0.4), bottom=rlo, width=0.52, color=col, alpha=0.85, edgecolor="black", lw=0.8)
        ax.text(i, rhi + 0.6, f"[{rlo:.2f},\n{rhi:.2f}]", ha="center", va="bottom", fontsize=8)
    ax.axhline(885.0, color="black", ls=":", lw=0.9, label="rho0 = 885 kg/m³")
    ax.axhline(RING_RHO_MAX_LIMIT, color="#c44e52", ls="--", lw=1.1, label="ratchet limit = 892 kg/m³")
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=9)
    ax.set_ylabel("Final fluid density range [kg/m³]")
    rg_m = ring_res.get("metrics", {})
    ax.set_title(f"ring_2mm Density Ratchet Check (drag_D={rg_m.get('drag_D_14ms', 0):.4f})")
    ax.set_ylim(880.0, 924.0)
    ax.legend(loc="upper left", fontsize=8)

    fig.tight_layout()
    out_png = report_dir / SLICE_FILENAME
    fig.savefig(out_png)
    plt.close(fig)
    return out_png


def render_table_md(result: dict[str, Any]) -> str:
    verdict = result["verdict"]
    active_id = result["active_candidate"]
    active = result["candidates"][active_id]
    r = active["results"]
    cfg = active["wcsph"]
    lines = [
        "# M1-118 Results Table — `jet_032` Cure `C2c` + `below_ksum` on `exact_wall_map` (R26/A99)",
        "",
        f"- **Pre-committed verdict:** `{verdict}`",
        f"- **Active candidate:** `{active_id}` — {active['label']} (`ramp={cfg['wall_density_ghost_ramp_spacings']}`, `vnear={cfg['wall_density_ghost_within_spacings']}`, `vmach={cfg['wall_density_ghost_impact_mach']}`, `below_ksum={cfg['density_reset_two_sided_below_ksum']}`)",
        "",
        "| Case | Key metrics | Limit / baseline | Verdict |",
        "| --- | --- | --- | --- |",
    ]

    def add_candidate_rows(cand: dict[str, Any]) -> list[str]:
        res = cand["results"]
        out_rows: list[str] = []
        j = res["jet_032"]
        if j["status"] == "done":
            out_rows.append(
                f"| `jet_032` (std) | `clamped = {j['clamped_force']:.4f}`, `signed = {j['signed_force']:.4f}`, `std_t = {j['std_t_signed']:.4f}`, `clumps = {j['clumps_pct']:.3f}%`, `behind = {j['most_behind_plate']}`, `guard = {j['guard_uses']:,}` | `[0.95, 1.05]`, `std_t < 0.05`, `0` behind/clumps, `< 50,000` guard | {'**PASS**' if j['passed'] else '**FAIL**'} |"
            )
        jl = res["jet_032_listless"]
        if jl["status"] == "done":
            out_rows.append(
                f"| `jet_032` (`listless_float4`) | `clamped = {jl['clamped_force']:.4f}` (`{jl.get('clamped_parity_pct', 0.0):.3f}%` parity), `signed = {jl['signed_force']:.4f}` (`{jl.get('signed_parity_pct', 0.0):.3f}%`), `std_t = {jl['std_t_signed']:.4f}`, `behind = {jl['most_behind_plate']}`, `guard = {jl['guard_uses']:,}` | `[0.95, 1.05]`, `<= 1.0%` parity | {'**PASS**' if jl['passed'] else '**FAIL**'} |"
            )
        sp = res["splash_4mm"]
        if sp["status"] == "done":
            m = sp["metrics"]
            out_rows.append(
                f"| `splash_4mm` | `torque = {m['torque_nm']:.4f} N m` (`{sp['torque_delta_pct']:+.2f}%`), `put_back = {m['put_back_pct']:.4f}%` (`{sp['put_back_delta_pp']:+.4f} pp`), `scatter = {m['sump_scatter_pa']:.2f} Pa`, `runaways = {m['runaways']}`, `guard = {sp['guard_uses']:,}` | `0.1447 ±5%`, `pb <= 0.161%`, `< 100 Pa`, `0` runaways | {'**PASS**' if sp['passed'] else '**FAIL**'} |"
            )
        rg = res["ring_2mm"]
        if rg["status"] == "done":
            m = rg["metrics"]
            out_rows.append(
                f"| `ring_2mm` | `drag_D_14ms = {m['drag_D_14ms']:.4f}` (`{rg['drag_delta_pct']:+.2f}%`), `rho = [{rg['rho_min_kg_m3']:.2f}, {rg['rho_max_kg_m3']:.2f}] kg/m³`, `deepest = {m['deepest_oil_in_wall_spacings']:.4f} dp`, `guard = {rg['guard_uses']:,}` | `[0.75, 1.25]`, `±2%` of `0.9075`, `rho_max < 892` | {'**PASS**' if rg['passed'] else '**FAIL**'} |"
            )
        r4 = res["rest_4mm"]
        if r4["status"] == "done":
            m = r4["metrics"]
            out_rows.append(
                f"| `rest_4mm` | `sump_scatter = {m['sump_scatter_pa']:.2f} Pa`, `housing_guard = {m['housing_guard_uses']}` | `< 100 Pa`, `0` guard | {'**PASS**' if r4['passed'] else '**FAIL**'} |"
            )
        fl = res["fall_4mm"]
        if fl["status"] == "done":
            m = fl["metrics"]
            out_rows.append(
                f"| `fall_4mm` | `folded_excess = {m['folded_excess_points']:.3f} pp`, `clumps = {m['clumps_pct']:.3f}%`, `deepest = {m['deepest_oil_in_wall_spacings']:.4f} dp` | `< 3.0 pp`, `< 5%`, `<= 0.5 dp` | {'**PASS**' if fl['passed'] else '**FAIL**'} |"
            )
        mx = res["mixed_2mm"]
        if mx["status"] == "done":
            m = mx["metrics"]
            ps_str = f", `psps = {mx['psps']/1e6:.3f} M/s` (`{mx['psps_delta_pct']:+.2f}%`)" if mx.get("psps") and mx.get("psps_delta_pct") is not None else ""
            out_rows.append(
                f"| `mixed_2mm` (std) | `torque = {m['torque_nm']:.5f} N m` (`{mx['torque_delta_base_pct']:+.2f}%`), `runaways = {m['runaways']}`{ps_str} | `±2%` of `0.11936`, `<= 1` runaway, `±3%` speed | {'**PASS**' if mx['passed'] else '**FAIL**'} |"
            )
        mxl = res["mixed_2mm_listless"]
        if mxl["status"] == "done":
            m = mxl["metrics"]
            ps_str = f", `psps = {mxl['psps']/1e6:.3f} M/s` (`{mxl['psps_delta_pct']:+.2f}%`)" if mxl.get("psps") and mxl.get("psps_delta_pct") is not None else ""
            out_rows.append(
                f"| `mixed_2mm` (`listless_float4`) | `torque = {m['torque_nm']:.5f} N m` (`{mxl['torque_delta_base_pct']:+.2f}%` base, `{mxl['parity_ref_pct']:+.4f}%` parity), `runaways = {m['runaways']}`{ps_str} | `±2%` base, `±0.5%` parity, `±3%` speed | {'**PASS**' if mxl['passed'] else '**FAIL**'} |"
            )
        dm = res["dam_5mm"]
        if dm.get("scored"):
            m = dm["metrics"]
            out_rows.append(
                f"| `dam_5mm` (diagnostic) | `front = {m['front_speed']:.4f}`, `peak = {m['area_peak_mb']:.2f} mb`, `later = {m['later_over_measured']:.4f}`, `imp88 = {m['impulse_88ms_mb_s']:.4f} mb s`, `guard = {dm['guard_uses']:,}` | locked: `1.7871 / 360.39 / 1.8887 / 8.1380`; PR#338: `1.7717 / 297.10 / 1.6621 / 7.1246` | Diagnostic |"
            )
        else:
            out_rows.append(f"| `dam_5mm` (diagnostic) | `{dm.get('why', 'not scored')}` | — | Skipped |")
        return out_rows

    lines += add_candidate_rows(active)

    if len(result["candidates"]) > 1:
        other_id = "c1" if active_id != "c1" else next(k for k in result["candidates"] if k != active_id)
        other = result["candidates"][other_id]
        lines += [
            "",
            f"## Secondary Record: `{other_id}` — {other['label']}",
            "",
            "| Case | Key metrics | Limit / baseline | Verdict |",
            "| --- | --- | --- | --- |",
        ]
        lines += add_candidate_rows(other)

    return "\n".join(lines) + "\n"


def render_summary_md(result: dict[str, Any]) -> str:
    verdict = result["verdict"]
    active_id = result["active_candidate"]
    active = result["candidates"][active_id]
    r = active["results"]
    cfg = active["wcsph"]
    j = r["jet_032"]
    jl = r["jet_032_listless"]
    sp = r["splash_4mm"]
    rg = r["ring_2mm"]
    r4 = r["rest_4mm"]
    fl = r["fall_4mm"]
    mx = r["mixed_2mm"]
    mxl = r["mixed_2mm_listless"]
    dm = r["dam_5mm"]
    base_std = result["baseline"]["mixed_2mm"]
    base_ll = result["baseline"]["mixed_2mm_listless"]

    passed_n = sum(1 for k in REQUIRED_SUITE_KEYS if r[k]["passed"])
    lines = [
        "# M1-118 Foundation: `jet_032` Cure `C2c` + `below_ksum` on `exact_wall_map` — RTX A2000 Validation Summary (R26/A99)",
        "",
        f"**Authorship & status:** LLM-built (R26/A99), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md) (committed before any GPU run). Complete machine-readable results and raw SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs (`> 100 kB`) live outside git at `{CANONICAL_RAW_DIR}`.",
        "",
        "**Defaults & kernel budget:** Both new opt-in fields (`wall_density_ghost_ramp_spacings`, `wall_density_ghost_impact_mach`) default to `0.0` (omitted from JSON, bit-identical to prior behavior when off). `kernels/listless.cu`, `kernels/wcsph.cu`, `validation/metrics/`, and `validation/runs/M1-035/SCHEME.json` are untouched; `kernels/wall_map.cu` keeps `0 B` stack frame and `0 B` spill across all `ps_wall_map_rates*` kernels.",
        "",
        "## Executive Verdict",
        "",
        f"- **Pre-committed `RULES.md` verdict:** **`{verdict}`** (`{passed_n}/{len(REQUIRED_SUITE_KEYS)}` required checks passed on active candidate `{active_id}`).",
        f"- **Active candidate (`{active_id}`):** `wall_density_prescribed_velocity = true`, `wall_density_ghost_ramp_spacings = {cfg['wall_density_ghost_ramp_spacings']}`, `wall_density_ghost_within_spacings = {cfg['wall_density_ghost_within_spacings']}`, `wall_density_ghost_impact_mach = {cfg['wall_density_ghost_impact_mach']}`, `density_reset_two_sided_below_ksum = {cfg['density_reset_two_sided_below_ksum']}`.",
    ]
    if result.get("fallback_triggered"):
        lines.append(f"- **Bounded fallback:** Candidate `#1` triggered pre-committed fallback `{result['fallback_triggered']}`.")
    else:
        lines.append("- **Bounded fallback:** Not triggered.")

    if j["status"] == "done":
        lines.append(
            f"- **`jet_032` (std & `listless_float4`):** `clamped = {j['clamped_force']:.4f}`, `signed = {j['signed_force']:.4f}`, `std_t = {j['std_t_signed']:.4f}`, `behind = {j['most_behind_plate']}`, `clumps = {j['clumps_pct']:.3f}%`, `guard = {j['guard_uses']:,}` (vs `927,847` in PR #338); `listless_float4` parity `{jl.get('clamped_parity_pct', 0.0):.3f}%` clamped / `{jl.get('signed_parity_pct', 0.0):.3f}%` signed -> **{'PASS' if (j['passed'] and jl['passed']) else 'FAIL'}**."
        )
    if sp["status"] == "done":
        m = sp["metrics"]
        lines.append(
            f"- **`splash_4mm`:** `torque = {m['torque_nm']:.4f} N m` (`{sp['torque_delta_pct']:+.2f}%`), `put_back = {m['put_back_pct']:.4f}%` (`{sp['put_back_delta_pp']:+.4f} pp`), `scatter = {m['sump_scatter_pa']:.2f} Pa`, `runaways = {m['runaways']}`, `guard = {sp['guard_uses']:,}` -> **{'PASS' if sp['passed'] else 'FAIL'}**."
        )
    if rg["status"] == "done":
        m = rg["metrics"]
        lines.append(
            f"- **`ring_2mm`:** `drag_D_14ms = {m['drag_D_14ms']:.4f}` (`{rg['drag_delta_pct']:+.2f}%` vs `0.9075`), `rho = [{rg['rho_min_kg_m3']:.2f}, {rg['rho_max_kg_m3']:.2f}] kg/m³` (vs PR #345 ratchet `[913.92, 917.56] kg/m³`), `guard = {rg['guard_uses']:,}` -> **{'PASS' if rg['passed'] else 'FAIL'}**."
        )
    if r4["status"] == "done" and fl["status"] == "done":
        lines.append(
            f"- **`rest_4mm` & `fall_4mm`:** `rest_4mm` `scatter = {r4['metrics']['sump_scatter_pa']:.2f} Pa`, `housing_guard = {r4['metrics']['housing_guard_uses']}` (**{'PASS' if r4['passed'] else 'FAIL'}**); `fall_4mm` `folded_excess = {fl['metrics']['folded_excess_points']:.3f} pp < 3.0`, `clumps = {fl['metrics']['clumps_pct']:.3f}%` (**{'PASS' if fl['passed'] else 'FAIL'}**)."
        )
    if mx["status"] == "done" and mxl["status"] == "done":
        lines.append(
            f"- **`mixed_2mm` (std & `listless_float4`):** std `torque = {mx['metrics']['torque_nm']:.5f} N m` (`{mx['torque_delta_base_pct']:+.2f}%`), `psps = {mx['psps']/1e6:.3f} M/s` (`{mx['psps_delta_pct']:+.2f}%` vs same-card base `{base_std['psps']/1e6:.3f} M/s`); `listless_float4` `torque = {mxl['metrics']['torque_nm']:.5f} N m` (`{mxl['parity_ref_pct']:+.4f}%` parity), `psps = {mxl['psps']/1e6:.3f} M/s` (`{mxl['psps_delta_pct']:+.2f}%` vs same-card base `{base_ll['psps']/1e6:.3f} M/s`) -> **{'PASS' if (mx['passed'] and mxl['passed']) else 'FAIL'}**."
        )
    if dm.get("scored"):
        m = dm["metrics"]
        lines.append(
            f"- **`dam_5mm` (1 draw, diagnostic):** `front = {m['front_speed']:.4f}`, `area_peak = {m['area_peak_mb']:.2f} mb`, `later = {m['later_over_measured']:.4f}`, `impulse_88ms = {m['impulse_88ms_mb_s']:.4f} mb s`, `guard = {dm['guard_uses']:,}` (vs locked `1.7871 / 360.39 / 1.8887 / 8.1380` and PR #338 `1.7717 / 297.10 / 1.6621 / 7.1246`)."
        )
    else:
        lines.append(f"- **`dam_5mm` (diagnostic):** skipped (`{dm.get('why', 'fig20_curves.csv absent')}`).")

    lines += [
        "",
        f"![M1-118 jet_c2c_cure 2D particle slices, jet plate-force history, splash mid-plane, and ring density ratchet check]({SLICE_FILENAME})",
        "",
        "## Full Results Table",
        "",
    ]
    # Embed compact table from render_table_md (skip title & header bullets)
    tbl_lines = render_table_md(result).splitlines()
    tbl_start = next((i for i, ln in enumerate(tbl_lines) if ln.startswith("| Case")), 0)
    lines += tbl_lines[tbl_start:]

    lines += [
        "",
        "## Reproducibility & Raw SHA-256 Manifest",
        "",
        "```sh",
        "python3 validation/runs/M1-118/jet_c2c_cure/test_analyse.py",
        f"python3 validation/runs/M1-118/jet_c2c_cure/analyse.py judge --out {CANONICAL_RAW_DIR} --report-dir validation/runs/M1-118/jet_c2c_cure --render-slices",
        "```",
        "",
        f"All `{len(result['raw_sha256'])}` raw-output SHA-256 digests (`program`, `*/record.json`, `*/record_probes.csv`, `cases/*.json`) are recorded in [result.json](result.json) (`raw_sha256`).",
    ]
    return "\n".join(lines) + "\n"


def cmd_prepare(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    prog_src = pathlib.Path(args.binary).resolve()
    state = pathlib.Path(args.state).resolve()
    out.mkdir(parents=True, exist_ok=True)
    prog = out / "program"
    shutil.copy2(prog_src, prog)

    runs = BASELINE_RUNS + candidate_runs("c1")
    preflight = write_and_preflight(s, prog, out, runs, state)
    meta = {
        "note": "LLM-built (R26/A99), not expert-reviewed",
        "program_sha256": sha256_file(prog),
        "scheme_sha256": s["scheme"]["sha256"],
        "state_sha256": sha256_file(state) if state.is_file() else None,
        "preflight_c1": preflight,
    }
    (out / "prepare_meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    print(f"Prepared {len(runs)} baseline + Candidate #1 cases in {out}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    state = pathlib.Path(args.state).resolve()
    card = small_run.check_card(s)
    if card == "3":
        raise SystemExit("error: GPU 3 is paused; refusing to run on GPU 3")

    for run_name, base_name, _ in BASELINE_RUNS:
        run_one(s, out, run_name, base_name, card)
    for run_name, base_name, _ in candidate_runs("c1"):
        run_one(s, out, run_name, base_name, card)

    base_std = evaluate_mixed_2mm(s, out / "base_mixed_2mm")
    base_ll = evaluate_mixed_2mm(s, out / "base_mixed_2mm_listless")
    c1_eval = evaluate_candidate(s, out, "c1", base_std.get("psps"), base_ll.get("psps"))
    fb_id = select_fallback(c1_eval)
    if fb_id is not None:
        print(f"[fallback] Candidate #1 triggered pre-committed fallback {fb_id}", flush=True)
        fb_runs = candidate_runs(fb_id)
        write_and_preflight(s, out / "program", out, fb_runs, state)
        for run_name, base_name, _ in fb_runs:
            run_one(s, out, run_name, base_name, card)
    else:
        print(f"[done] Candidate #1 passed={c1_eval['passed']}; no fallback triggered.", flush=True)
    return 0


def cmd_judge(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    report_dir = pathlib.Path(args.report_dir).resolve()
    report_dir.mkdir(parents=True, exist_ok=True)

    base_std = evaluate_mixed_2mm(s, out / "base_mixed_2mm")
    base_ll = evaluate_mixed_2mm(s, out / "base_mixed_2mm_listless")
    base_psps_std = base_std.get("psps")
    base_psps_ll = base_ll.get("psps")

    c1_eval = evaluate_candidate(s, out, "c1", base_psps_std, base_psps_ll)
    fb_triggered = select_fallback(c1_eval)
    candidates: dict[str, Any] = {"c1": c1_eval}
    fb_eval = None
    if fb_triggered is not None and (out / f"{fb_triggered}_jet_032/record.json").is_file():
        fb_eval = evaluate_candidate(s, out, fb_triggered, base_psps_std, base_psps_ll)
        candidates[fb_triggered] = fb_eval

    active_id = fb_triggered if (fb_eval is not None and fb_eval["passed"]) else (fb_triggered if fb_eval is not None else "c1")
    verdict = compute_verdict(c1_eval, fb_eval)

    raw_sha256: dict[str, str] = {}
    for p in sorted(out.glob("*/record.json")) + sorted(out.glob("*/record_probes.csv")) + sorted(out.glob("cases/*.json")):
        if p.is_file():
            raw_sha256[str(p.relative_to(out))] = sha256_file(p)
    if (out / "program").is_file():
        raw_sha256["program"] = sha256_file(out / "program")

    result = {
        "note": "LLM-built (R26/A99), not expert-reviewed",
        "raw_dir": CANONICAL_RAW_DIR,
        "verdict": verdict,
        "active_candidate": active_id,
        "fallback_triggered": fb_triggered,
        "baseline": {
            "mixed_2mm": base_std,
            "mixed_2mm_listless": base_ll,
            "accepted_mixed_2mm_psps": BASE_MIXED_PSPS_ACCEPTED,
        },
        "candidates": candidates,
        "raw_sha256": raw_sha256,
    }
    (report_dir / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    (report_dir / "table.md").write_text(render_table_md(result))
    (report_dir / "SUMMARY.md").write_text(render_summary_md(result))

    if args.render_slices:
        render_slices(out, report_dir, active_id, candidates[active_id])

    print(f"Judged results -> {report_dir / 'result.json'} (verdict={verdict}, active={active_id})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--binary", required=True)
    p_prep.add_argument("--out", required=True)
    p_prep.add_argument("--state", default=str(DEFAULT_STATE))

    p_run = sub.add_parser("run")
    p_run.add_argument("--out", required=True)
    p_run.add_argument("--state", default=str(DEFAULT_STATE))

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("--out", required=True)
    p_judge.add_argument("--report-dir", default=str(HERE))
    p_judge.add_argument("--render-slices", action="store_true")

    args = ap.parse_args()
    if args.cmd == "prepare":
        return cmd_prepare(args)
    if args.cmd == "run":
        return cmd_run(args)
    return cmd_judge(args)


if __name__ == "__main__":
    raise SystemExit(main())
