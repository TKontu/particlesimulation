#!/usr/bin/env python3
"""M1-118 Zero-Edit RTX A2000 Sweep of A103 Rank #1 jet_032 Cures T1 & T2 (below_ksum = 0.90) (R26/A104).

LLM-built (R26/A104), not expert-reviewed. Uses canonical small_set/run.py, small_set/judges.py,
and jet_pressure_cause/analyse.py. Deterministic outputs (byte-identical result.json, table.md,
SUMMARY.md across consecutive runs; zero absolute worktree paths).

Usage:
    analyse.py prepare-stage1 --binary BIN --out OUT
    analyse.py run-stage1 --out OUT
    analyse.py select-stage2 --out OUT
    analyse.py prepare-stage2 --out OUT --candidate {t1,t2} [--state STATE]
    analyse.py run-stage2 --out OUT --candidate {t1,t2}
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
DEFAULT_JET_PR356 = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118/jet_c2c_cure/run1/c1_jet_032")
FALLBACK_FIG20_ROOT = pathlib.Path("/work/particlesimulation")
SLICE_FILENAME = "slices_jet_c2c_tune.png"
CANONICAL_RAW_DIR = "/work/particlesimulation-data/validation/runs/M1-118/jet_c2c_tune/run1"

sys.path.insert(0, str(SMALL_SET_DIR))
import judges  # noqa: E402
import run as small_run  # noqa: E402

LISTLESS_OPTS = {
    "listless_float4": True,
    "wall_map_reach_test": True,
    "shift_single_precision": True,
}

CANDIDATES: dict[str, dict[str, Any]] = {
    "t1": {
        "label": "T1 (A103 Rank #1: ramp=0.50, vnear=0.75, mach=0.0015, below_ksum=0.90)",
        "wcsph": {
            "wall_density_prescribed_velocity": True,
            "wall_density_ghost_ramp_spacings": 0.50,
            "wall_density_ghost_within_spacings": 0.75,
            "wall_density_ghost_impact_mach": 0.0015,
            "density_reset_two_sided_below_ksum": 0.90,
        },
    },
    "t2": {
        "label": "T2 (A103 Rank #1b/#2: pure symmetric ramp=0.55, below_ksum=0.90)",
        "wcsph": {
            "wall_density_prescribed_velocity": True,
            "wall_density_ghost_ramp_spacings": 0.55,
            "wall_density_ghost_within_spacings": 0.0,
            "wall_density_ghost_impact_mach": 0.0,
            "density_reset_two_sided_below_ksum": 0.90,
        },
    },
}

CANDIDATE_ORDER = ["t1", "t2"]

STAGE1_CASE_KEYS = ["jet_032", "splash_4mm", "ring_2mm", "fall_4mm"]
STAGE2_REQUIRED_KEYS = ["jet_032_listless", "rest_4mm", "mixed_2mm", "mixed_2mm_listless"]

BASELINE_STAGE2_RUNS: list[tuple[str, str, dict[str, Any]]] = [
    ("base_mixed_2mm", "mixed_2mm", {}),
    ("base_mixed_2mm_listless", "mixed_2mm", {**LISTLESS_OPTS}),
]

# Reference constants from locked baseline & PR #356 (c1)
BASE_RING_DRAG = 0.9075
RING_ANALYTIC_D = 1.0000
RING_RHO_MAX_LIMIT = 892.0
BASE_SPLASH_TORQUE = 0.1447
BASE_SPLASH_PUT_BACK_PCT = 0.0843
BASE_MIXED_TORQUE = 0.11936
BASE_MIXED_PSPS_ACCEPTED = 1233776.472811868
JET_GUARD_LIMIT = 50_000

PR356_REF = {
    "jet_clamped": 1.0930,
    "jet_signed": 1.0351,
    "jet_std_t": 0.1537,
    "jet_guard": 219_827,
    "splash_torque": 0.1906,
    "splash_put_back_pct": 0.4649,
    "splash_guard": 26_716,
    "ring_drag": 0.9398,
    "ring_rho_max": 891.97,
    "fall_folded_excess_pp": 0.423,
}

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


def stage1_runs(cand_id: str) -> list[tuple[str, str, dict[str, Any]]]:
    opts = dict(CANDIDATES[cand_id]["wcsph"])
    return [
        (f"{cand_id}_jet_032", "jet_032", opts),
        (f"{cand_id}_splash_4mm", "splash_4mm", opts),
        (f"{cand_id}_ring_2mm", "ring_2mm", opts),
        (f"{cand_id}_fall_4mm", "fall_4mm", opts),
    ]


def stage2_runs(cand_id: str) -> list[tuple[str, str, dict[str, Any]]]:
    opts = dict(CANDIDATES[cand_id]["wcsph"])
    opts_ll = {**opts, **LISTLESS_OPTS}
    return [
        (f"{cand_id}_jet_032_listless", "jet_032", opts_ll),
        (f"{cand_id}_rest_4mm", "rest_4mm", opts),
        (f"{cand_id}_mixed_2mm", "mixed_2mm", opts),
        (f"{cand_id}_mixed_2mm_listless", "mixed_2mm", opts_ll),
        (f"{cand_id}_dam_5mm", "dam_5mm", opts),
    ]


def patch_state_header(raw: bytes, wcsph_extra: dict[str, Any]) -> bytes:
    """Return a copy of a PSSTATE format-2 saved state with identical liquid bits and
    `wcsph_extra` keys updated in-place or inserted in alphabetical order, updating
    `case_fnv1a64` and the trailing FNV-1a 64 checksum.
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
    state: pathlib.Path | None = None,
) -> dict[str, Any]:
    (out / "cases").mkdir(parents=True, exist_ok=True)
    configs = build_configs(s, runs)
    raw_state = state.read_bytes() if (state is not None and state.is_file()) else None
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
        "clumps_limit": clumps < 5.0,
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
    torque_delta_pct = 100.0 * (m["torque_nm"] - BASE_SPLASH_TORQUE) / BASE_SPLASH_TORQUE
    checks = {
        "sump_scatter_pa": m["sump_scatter_pa"] < 100.0,
        "runaways": m["runaways"] <= 0,
        "torque_band": 0.1 <= m["torque_nm"] <= 0.2,
        "late_bath_spread_pct": m["late_bath_spread_pct"] < 0.5,
        "put_back_limit": m["put_back_pct"] <= 0.161,
        "ledger_closes": bool(m["ledger_closes"]),
        "program_checks": bool(m["program_checks"]),
    }
    guard = sc.get("wall_map_guard", {})
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": m,
        "torque_delta_pct": torque_delta_pct,
        "torque_within_5pct_of_locked": abs(torque_delta_pct) <= 5.0,
        "put_back_delta_pp": m["put_back_pct"] - BASE_SPLASH_PUT_BACK_PCT,
        "guard_uses": int(guard.get("uses", 0)),
        "guard_by_group": {g: int(t.get("uses", 0)) for g, t in zip(guard.get("wall_groups", []), guard.get("totals", []))},
        "wall_time_s": float(rec.get("elapsed_wall_time_s", 0.0)),
    }


def evaluate_ring_2mm(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    if not (run_dir / "record.json").is_file():
        return {"status": "missing", "passed": False}
    leg = small_run.read_leg(s, "ring_2mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    rec = leg["record"]
    c = rec["couette"]
    m = small_run.figures(s, "ring_2mm", run_dir, leg)
    delta_locked_pct = 100.0 * (m["drag_D_14ms"] - BASE_RING_DRAG) / BASE_RING_DRAG
    error_vs_exact_pct = 100.0 * (m["drag_D_14ms"] - RING_ANALYTIC_D) / RING_ANALYTIC_D
    rho_range = c.get("final_density_range_kg_m3", [None, None])
    rho_min = float(rho_range[0]) if rho_range and rho_range[0] is not None else None
    rho_max = float(rho_range[1]) if rho_range and rho_range[1] is not None else None
    guard_uses = int(c.get("wall_map_guard", {}).get("uses", 0))
    checks = {
        "drag_band": 0.75 <= m["drag_D_14ms"] <= 1.25,
        "deepest": m["deepest_oil_in_wall_spacings"] <= 0.5,
        "oil_inside_gap": bool(m["oil_inside_gap"]),
        "zero_ratchet_rho_max": rho_max is not None and rho_max < RING_RHO_MAX_LIMIT,
        "guard_zero": guard_uses == 0,
    }
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": m,
        "drag_delta_locked_pct": delta_locked_pct,
        "drag_error_exact_pct": error_vs_exact_pct,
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


def evaluate_stage1_candidate(s: dict[str, Any], out: pathlib.Path, cand_id: str) -> dict[str, Any]:
    results = {
        "jet_032": evaluate_jet_run(s, out / f"{cand_id}_jet_032"),
        "splash_4mm": evaluate_splash_run(s, out / f"{cand_id}_splash_4mm"),
        "ring_2mm": evaluate_ring_2mm(s, out / f"{cand_id}_ring_2mm"),
        "fall_4mm": evaluate_fall_4mm(s, out / f"{cand_id}_fall_4mm"),
    }
    passed = all(results[k]["passed"] for k in STAGE1_CASE_KEYS)
    return {
        "id": cand_id,
        "label": CANDIDATES[cand_id]["label"],
        "wcsph": CANDIDATES[cand_id]["wcsph"],
        "stage1_passed": passed,
        "stage1_pass_count": sum(1 for k in STAGE1_CASE_KEYS if results[k]["passed"]),
        "stage1": results,
    }


def select_stage2_candidate(stage1_evals: dict[str, dict[str, Any]]) -> str | None:
    """Pre-committed Stage 2 selection: T1 preferred if both pass, else T2, else None."""
    if stage1_evals.get("t1", {}).get("stage1_passed"):
        return "t1"
    if stage1_evals.get("t2", {}).get("stage1_passed"):
        return "t2"
    return None


def evaluate_stage2_candidate(
    s: dict[str, Any],
    out: pathlib.Path,
    cand_id: str,
    jet_std: dict[str, Any],
    base_psps_std: float | None,
    base_psps_ll: float | None,
) -> dict[str, Any]:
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
        "jet_032_listless": jet_ll,
        "rest_4mm": evaluate_rest_4mm(s, out / f"{cand_id}_rest_4mm"),
        "mixed_2mm": mx_std,
        "mixed_2mm_listless": mx_ll,
        "dam_5mm": evaluate_dam_5mm(s, out / f"{cand_id}_dam_5mm"),
    }
    passed = all(results[k]["passed"] for k in STAGE2_REQUIRED_KEYS)
    return {
        "candidate": cand_id,
        "stage2_passed": passed,
        "stage2_pass_count": sum(1 for k in STAGE2_REQUIRED_KEYS if results[k]["passed"]),
        "results": results,
    }


def compute_verdict(selected: str | None, stage2_eval: dict[str, Any] | None) -> str:
    if selected is None:
        return "stage1_no_operating_point"
    if stage2_eval is not None and stage2_eval["stage2_passed"]:
        return f"passed_{selected}"
    return f"stage2_failed_{selected}"


def build_diagnostics(stage1_evals: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Explicitly answer the three required A104 diagnostic questions (a), (b), (c)."""
    t1 = stage1_evals["t1"]["stage1"]
    t2 = stage1_evals["t2"]["stage1"]

    def _safe(d: dict[str, Any], *keys: str) -> Any:
        cur: Any = d
        for k in keys:
            if not isinstance(cur, dict) or k not in cur:
                return None
            cur = cur[k]
        return cur

    t1_std = _safe(t1, "jet_032", "std_t_signed")
    t2_std = _safe(t2, "jet_032", "std_t_signed")
    sawtooth_silenced_t1 = (t1_std is not None) and (t1_std < 0.05)
    sawtooth_silenced_t2 = (t2_std is not None) and (t2_std < 0.05)

    t1_fall = _safe(t1, "fall_4mm", "metrics", "folded_excess_points")
    t2_fall = _safe(t2, "fall_4mm", "metrics", "folded_excess_points")
    fall_held_t1 = (t1_fall is not None) and (t1_fall < 3.0)
    fall_held_t2 = (t2_fall is not None) and (t2_fall < 3.0)
    needs_wall_excluded_reset = not (fall_held_t1 and fall_held_t2)

    t1_jg = _safe(t1, "jet_032", "guard_uses")
    t2_jg = _safe(t2, "jet_032", "guard_uses")
    t1_sg = _safe(t1, "splash_4mm", "guard_uses")
    t2_sg = _safe(t2, "splash_4mm", "guard_uses")
    t1_st = _safe(t1, "splash_4mm", "metrics", "torque_nm")
    t2_st = _safe(t2, "splash_4mm", "metrics", "torque_nm")
    t1_sd = _safe(t1, "splash_4mm", "torque_delta_pct")
    t2_sd = _safe(t2, "splash_4mm", "torque_delta_pct")

    both_exceed_5pct = (
        (t1_sd is None or abs(t1_sd) > 5.0) and (t2_sd is None or abs(t2_sd) > 5.0)
    )
    jet_or_guard_missed = not (
        stage1_evals["t1"]["stage1_passed"] or stage1_evals["t2"]["stage1_passed"]
    )
    needs_rank3_decoupling = bool(both_exceed_5pct or jet_or_guard_missed)

    return {
        "a_sawtooth_below_ksum_090": {
            "pr356_std_t": PR356_REF["jet_std_t"],
            "t1_std_t": t1_std,
            "t2_std_t": t2_std,
            "t1_ratio_vs_pr356": (PR356_REF["jet_std_t"] / t1_std) if (t1_std and t1_std > 0) else None,
            "t2_ratio_vs_pr356": (PR356_REF["jet_std_t"] / t2_std) if (t2_std and t2_std > 0) else None,
            "silenced_t1": sawtooth_silenced_t1,
            "silenced_t2": sawtooth_silenced_t2,
        },
        "b_fall_4mm_and_wall_excluded_reset": {
            "pr356_folded_excess_pp": PR356_REF["fall_folded_excess_pp"],
            "t1_folded_excess_pp": t1_fall,
            "t2_folded_excess_pp": t2_fall,
            "t1_held_below_3pp": fall_held_t1,
            "t2_held_below_3pp": fall_held_t2,
            "needs_a103_stage2_wall_excluded_reset": needs_wall_excluded_reset,
        },
        "c_ramp_guard_torque_and_rank3": {
            "pr356_jet_guard": PR356_REF["jet_guard"],
            "t1_jet_guard": t1_jg,
            "t2_jet_guard": t2_jg,
            "t1_jet_guard_reduction_x": (PR356_REF["jet_guard"] / t1_jg) if (t1_jg and t1_jg > 0) else None,
            "t2_jet_guard_reduction_x": (PR356_REF["jet_guard"] / t2_jg) if (t2_jg and t2_jg > 0) else None,
            "pr356_splash_guard": PR356_REF["splash_guard"],
            "t1_splash_guard": t1_sg,
            "t2_splash_guard": t2_sg,
            "t1_splash_guard_reduction_x": (PR356_REF["splash_guard"] / t1_sg) if (t1_sg and t1_sg > 0) else None,
            "t2_splash_guard_reduction_x": (PR356_REF["splash_guard"] / t2_sg) if (t2_sg and t2_sg > 0) else None,
            "pr356_splash_torque_nm": PR356_REF["splash_torque"],
            "t1_splash_torque_nm": t1_st,
            "t2_splash_torque_nm": t2_st,
            "t1_splash_delta_vs_locked_pct": t1_sd,
            "t2_splash_delta_vs_locked_pct": t2_sd,
            "rank3_decoupling_needed_for_5pct_or_pass": needs_rank3_decoupling,
        },
    }


def render_slices(out: pathlib.Path, report_dir: pathlib.Path, result: dict[str, Any]) -> pathlib.Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    jc = load_jet_cause()
    fig, axes = plt.subplots(2, 3, figsize=(18.0, 10.0), dpi=140)

    # Row 0, Col 0 & 1: 2D spatial pressure slices of jet_032 for T1 and T2
    for col, cid in enumerate(["t1", "t2"]):
        ax = axes[0, col]
        jdir = out / f"{cid}_jet_032"
        st_path = jdir / "record_states/state_0250.bin"
        jres = result["stage1"][cid]["stage1"]["jet_032"]
        if st_path.is_file():
            t_s, arr = jc.read_state_bin(st_path)
            x, y, z, p = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 6]
            slab_mid = 0.5 * (z.min() + z.max())
            sl = (np.abs(z - slab_mid) <= 0.006) & (x >= 1.48) & (np.abs(y - 2.40) <= 0.36)
            sc = ax.scatter(x[sl], y[sl] - 2.40, c=p[sl] / 1000.0, s=4, cmap="coolwarm", vmin=-2.0, vmax=4.5, rasterized=True)
            ax.axvline(1.61, color="black", lw=2.0, label="plate x=1.61 m")
            fig.colorbar(sc, ax=ax, label="p [kPa]")
            ax.set_title(
                f"{cid.upper()} jet_032 t={t_s:.2f}s\ncl={jres.get('clamped_force', 0):.4f}, "
                f"sg={jres.get('signed_force', 0):.4f}, std={jres.get('std_t_signed', 0):.4f}",
                fontsize=10,
            )
            ax.set_xlabel("x [m]")
            ax.set_ylabel("y - y_axis [m]")
            ax.set_xlim(1.48, 1.62)
            ax.set_ylim(-0.35, 0.35)
            ax.legend(loc="upper left", fontsize=8)
        else:
            ax.text(0.5, 0.5, f"{cid.upper()} jet state missing", ha="center", va="center")

    # Row 0, Col 2: jet_032 plate force time history (locked vs PR #356 vs T1 & T2)
    ax = axes[0, 2]
    series = [
        ("locked (false)", DEFAULT_JET_LOCKED, "#999999", 0.45, 1.0, "-"),
        ("PR#356 C2c (clamped)", DEFAULT_JET_PR356, "#d95f02", 0.65, 1.1, "-"),
        ("T1 clamped", out / "t1_jet_032", "#1b9e77", 0.95, 1.5, "-"),
        ("T2 clamped", out / "t2_jet_032", "#7570b3", 0.95, 1.5, "-"),
    ]
    for label, pdir, color, alpha, lw, ls in series:
        pcsv = pdir / "record_probes.csv"
        if pcsv.is_file():
            t, pm = jc.load_probes_csv(pcsv, [f"w{k}" for k in range(-40, 40)])
            w = (t >= 0.15) & (t <= 0.30)
            fc = (np.maximum(pm[w], 0.0).sum(axis=1) * 0.01) / 781.648
            ax.plot(t[w], fc, label=f"{label}: {fc.mean():.4f}", color=color, alpha=alpha, lw=lw, ls=ls)
    for cid, color in [("t1", "#00441b"), ("t2", "#3f007d")]:
        pcsv = out / f"{cid}_jet_032" / "record_probes.csv"
        if pcsv.is_file():
            t, pm = jc.load_probes_csv(pcsv, [f"w{k}" for k in range(-40, 40)])
            w = (t >= 0.15) & (t <= 0.30)
            fs = (pm[w].sum(axis=1) * 0.01) / 781.648
            ax.plot(t[w], fs, label=f"{cid.upper()} signed: {fs.mean():.4f}", color=color, ls="--", alpha=0.85, lw=1.1)
    ax.axhspan(0.95, 1.05, color="#1b9e77", alpha=0.14, label="[0.95, 1.05] target")
    ax.axhline(1.0, color="black", ls=":", lw=0.8)
    ax.set_title("jet_032 Plate Force / Momentum Flux (0.15-0.30 s)")
    ax.set_xlabel("t [s]")
    ax.set_ylabel("F / flux")
    ax.set_ylim(0.55, 1.85)
    ax.legend(loc="upper right", fontsize=7.2)

    # Row 1, Col 0 & 1: 2D spatial speed slices of splash_4mm for T1 and T2
    for col, cid in enumerate(["t1", "t2"]):
        ax = axes[1, col]
        sdir = out / f"{cid}_splash_4mm"
        f4 = sdir / "frames/frame_4.csv"
        sres = result["stage1"][cid]["stage1"]["splash_4mm"]
        if f4.is_file():
            arr = np.loadtxt(f4, delimiter=",", skiprows=2)
            x, y, z, spd = arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4]
            sl = np.abs(z - 0.052) <= 0.010
            sc = ax.scatter(x[sl], y[sl], c=spd[sl], s=4, cmap="viridis", vmin=0.0, vmax=6.0, rasterized=True)
            th = np.linspace(0, 2 * math.pi, 180)
            ax.plot(0.134 + 0.0805 * np.cos(th), 0.1364 + 0.0805 * np.sin(th), "r-", lw=1.4, label="disk")
            ax.plot([0.264, 0.344, 0.344, 0.264, 0.264], [0.0, 0.0, 0.266, 0.266, 0.0], "k-", lw=1.2, label="collector")
            fig.colorbar(sc, ax=ax, label="speed [m/s]")
            sm = sres.get("metrics", {})
            ax.set_title(
                f"{cid.upper()} splash_4mm t=0.15s\nT={sm.get('torque_nm', 0):.4f} N m "
                f"({sres.get('torque_delta_pct', 0):+.1f}%), pb={sm.get('put_back_pct', 0):.3f}%, g={sres.get('guard_uses', 0):,}",
                fontsize=10,
            )
            ax.set_xlabel("x [m]")
            ax.set_ylabel("y [m]")
            ax.set_aspect("equal")
            ax.set_xlim(0.0, 0.394)
            ax.set_ylim(0.0, 0.266)
        else:
            ax.text(0.5, 0.5, f"{cid.upper()} splash frame missing", ha="center", va="center")

    # Row 1, Col 2: fall_4mm folded_excess_points & ring_2mm drag_D_14ms comparison
    ax = axes[1, 2]
    t1_s1 = result["stage1"]["t1"]["stage1"]
    t2_s1 = result["stage1"]["t2"]["stage1"]
    labels = ["PR#356\n(C2c bk=0.95)", "T1\n(r=0.50 m=1.5e-3)", "T2\n(r=0.55 sym)"]
    fall_vals = [
        PR356_REF["fall_folded_excess_pp"],
        t1_s1["fall_4mm"].get("metrics", {}).get("folded_excess_points", 0.0),
        t2_s1["fall_4mm"].get("metrics", {}).get("folded_excess_points", 0.0),
    ]
    ring_vals = [
        PR356_REF["ring_drag"],
        t1_s1["ring_2mm"].get("metrics", {}).get("drag_D_14ms", 0.0),
        t2_s1["ring_2mm"].get("metrics", {}).get("drag_D_14ms", 0.0),
    ]
    xs = np.arange(len(labels))
    wbar = 0.36
    b1 = ax.bar(xs - wbar / 2, fall_vals, width=wbar, color="#e66101", alpha=0.85, edgecolor="black", label="fall_4mm folded_excess [pp] (<3.0)")
    ax.axhline(3.0, color="#e66101", ls="--", lw=1.0)
    ax.set_ylabel("fall_4mm folded_excess [pp]", color="#b34700")
    ax.set_ylim(0.0, max(3.6, max(fall_vals) * 1.25))
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=8.5)
    for rect, v in zip(b1, fall_vals):
        ax.text(rect.get_x() + rect.get_width() / 2, v + 0.07, f"{v:.2f}", ha="center", va="bottom", fontsize=8, color="#b34700")

    ax2 = ax.twinx()
    b2 = ax2.bar(xs + wbar / 2, ring_vals, width=wbar, color="#2b83ba", alpha=0.85, edgecolor="black", label="ring_2mm drag_D_14ms (exact=1.0)")
    ax2.axhline(1.0, color="#2b83ba", ls=":", lw=1.0)
    ax2.set_ylabel("ring_2mm drag_D_14ms", color="#1d5b82")
    ax2.set_ylim(0.70, 1.15)
    for rect, v in zip(b2, ring_vals):
        ax2.text(rect.get_x() + rect.get_width() / 2, v + 0.01, f"{v:.4f}", ha="center", va="bottom", fontsize=8, color="#1d5b82")

    ax.set_title("fall_4mm Folded Excess & ring_2mm Analytic Drag")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=7.3)

    fig.tight_layout()
    out_png = report_dir / SLICE_FILENAME
    fig.savefig(out_png)
    plt.close(fig)
    return out_png


def render_table_md(result: dict[str, Any]) -> str:
    verdict = result["verdict"]
    selected = result["stage2_selected_candidate"]
    lines = [
        "# M1-118 Results Table — Zero-Edit RTX A2000 Sweep of `T1` & `T2` (`below_ksum = 0.90`) (R26/A104)",
        "",
        f"- **Pre-committed verdict:** `{verdict}`",
        f"- **Stage 2 selected candidate:** `{selected if selected else 'none (Stage 2 skipped cleanly)'}`",
        "",
        "## Stage 1 — Fast RTX A2000 Screen (`T1` & `T2`)",
        "",
        "| Candidate | Case | Key metrics | Limit / reference | Verdict |",
        "| --- | --- | --- | --- | --- |",
    ]
    for cid in CANDIDATE_ORDER:
        c = result["stage1"][cid]
        r = c["stage1"]
        tag = cid.upper()
        j = r["jet_032"]
        if j["status"] == "done":
            lines.append(
                f"| `{tag}` | `jet_032` (std) | `clamped = {j['clamped_force']:.4f}`, `signed = {j['signed_force']:.4f}`, `std_t = {j['std_t_signed']:.4f}`, `clumps = {j['clumps_pct']:.3f}%`, `behind = {j['most_behind_plate']}`, `guard = {j['guard_uses']:,}` | `[0.95, 1.05]`, `std_t < 0.05`, `0` behind, `< 5%` clumps, `< 50k` guard | {'**PASS**' if j['passed'] else '**FAIL**'} |"
            )
        sp = r["splash_4mm"]
        if sp["status"] == "done":
            m = sp["metrics"]
            p5 = "yes" if sp["torque_within_5pct_of_locked"] else "no"
            lines.append(
                f"| `{tag}` | `splash_4mm` | `torque = {m['torque_nm']:.4f} N m` (`{sp['torque_delta_pct']:+.2f}%` vs `0.1447`, `|ΔT|<=5%`: {p5}), `put_back = {m['put_back_pct']:.4f}%`, `scatter = {m['sump_scatter_pa']:.2f} Pa`, `runaways = {m['runaways']}`, `guard = {sp['guard_uses']:,}` | `T in [0.1, 0.2]`, `pb <= 0.161%`, `< 100 Pa`, `0` runaways | {'**PASS**' if sp['passed'] else '**FAIL**'} |"
            )
        rg = r["ring_2mm"]
        if rg["status"] == "done":
            m = rg["metrics"]
            lines.append(
                f"| `{tag}` | `ring_2mm` | `drag_D_14ms = {m['drag_D_14ms']:.4f}` (`{rg['drag_error_exact_pct']:+.2f}%` vs `1.0000`, `{rg['drag_delta_locked_pct']:+.2f}%` vs `0.9075`), `rho = [{rg['rho_min_kg_m3']:.2f}, {rg['rho_max_kg_m3']:.2f}] kg/m³`, `deepest = {m['deepest_oil_in_wall_spacings']:.4f} dp`, `guard = {rg['guard_uses']:,}` | `D in [0.75, 1.25]`, `rho_max < 892`, `0` guard | {'**PASS**' if rg['passed'] else '**FAIL**'} |"
            )
        fl = r["fall_4mm"]
        if fl["status"] == "done":
            m = fl["metrics"]
            lines.append(
                f"| `{tag}` | `fall_4mm` | `folded_excess = {m['folded_excess_points']:.3f} pp`, `clumps = {m['clumps_pct']:.3f}%`, `deepest = {m['deepest_oil_in_wall_spacings']:.4f} dp` | `< 3.0 pp`, `< 5%`, `<= 0.5 dp` | {'**PASS**' if fl['passed'] else '**FAIL**'} |"
            )

    s2 = result.get("stage2")
    if s2 is not None:
        r2 = s2["results"]
        tag = s2["candidate"].upper()
        lines += [
            "",
            f"## Stage 2 — Gated Full Verification (`{tag}`)",
            "",
            "| Case | Key metrics | Limit / baseline | Verdict |",
            "| --- | --- | --- | --- |",
        ]
        jl = r2["jet_032_listless"]
        if jl["status"] == "done":
            lines.append(
                f"| `jet_032` (`listless_float4`) | `clamped = {jl['clamped_force']:.4f}` (`{jl.get('clamped_parity_pct', 0.0):.3f}%` parity), `signed = {jl['signed_force']:.4f}` (`{jl.get('signed_parity_pct', 0.0):.3f}%`), `std_t = {jl['std_t_signed']:.4f}`, `guard = {jl['guard_uses']:,}` | `[0.95, 1.05]`, `<= 1.0%` parity | {'**PASS**' if jl['passed'] else '**FAIL**'} |"
            )
        r4 = r2["rest_4mm"]
        if r4["status"] == "done":
            m = r4["metrics"]
            lines.append(
                f"| `rest_4mm` | `sump_scatter = {m['sump_scatter_pa']:.2f} Pa`, `housing_guard = {m['housing_guard_uses']}` | `< 100 Pa`, `0` guard | {'**PASS**' if r4['passed'] else '**FAIL**'} |"
            )
        mx = r2["mixed_2mm"]
        if mx["status"] == "done":
            m = mx["metrics"]
            ps_str = f", `psps = {mx['psps']/1e6:.3f} M/s` (`{mx['psps_delta_pct']:+.2f}%`)" if mx.get("psps") and mx.get("psps_delta_pct") is not None else ""
            lines.append(
                f"| `mixed_2mm` (std) | `torque = {m['torque_nm']:.5f} N m` (`{mx['torque_delta_base_pct']:+.2f}%`), `runaways = {m['runaways']}`{ps_str} | `±2%` of `0.11936`, `<= 1` runaway, `±3%` speed | {'**PASS**' if mx['passed'] else '**FAIL**'} |"
            )
        mxl = r2["mixed_2mm_listless"]
        if mxl["status"] == "done":
            m = mxl["metrics"]
            ps_str = f", `psps = {mxl['psps']/1e6:.3f} M/s` (`{mxl['psps_delta_pct']:+.2f}%`)" if mxl.get("psps") and mxl.get("psps_delta_pct") is not None else ""
            lines.append(
                f"| `mixed_2mm` (`listless_float4`) | `torque = {m['torque_nm']:.5f} N m` (`{mxl['torque_delta_base_pct']:+.2f}%` base, `{mxl['parity_ref_pct']:+.4f}%` parity), `runaways = {m['runaways']}`{ps_str} | `±2%` base, `±0.5%` parity, `±3%` speed | {'**PASS**' if mxl['passed'] else '**FAIL**'} |"
            )
        dm = r2["dam_5mm"]
        if dm.get("scored"):
            m = dm["metrics"]
            lines.append(
                f"| `dam_5mm` (diagnostic) | `front = {m['front_speed']:.4f}`, `peak = {m['area_peak_mb']:.2f} mb`, `later = {m['later_over_measured']:.4f}`, `imp88 = {m['impulse_88ms_mb_s']:.4f} mb s`, `guard = {dm['guard_uses']:,}` | locked: `1.7871 / 360.39 / 1.8887 / 8.1380`; PR#338: `1.7717 / 297.10 / 1.6621 / 7.1246` | Diagnostic |"
            )
        else:
            lines.append(f"| `dam_5mm` (diagnostic) | `{dm.get('why', 'not scored')}` | — | Skipped |")

    return "\n".join(lines) + "\n"


def render_summary_md(result: dict[str, Any]) -> str:
    verdict = result["verdict"]
    selected = result["stage2_selected_candidate"]
    diag = result["diagnostics"]
    da = diag["a_sawtooth_below_ksum_090"]
    db = diag["b_fall_4mm_and_wall_excluded_reset"]
    dc = diag["c_ramp_guard_torque_and_rank3"]

    t1 = result["stage1"]["t1"]
    t2 = result["stage1"]["t2"]

    lines = [
        "# M1-118 Zero-Edit RTX A2000 Sweep of A103 Rank #1 `jet_032` Cures `T1` & `T2` (`below_ksum = 0.90`) — Summary (R26/A104)",
        "",
        f"**Authorship & status:** LLM-built (R26/A104), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md) (committed before any GPU run). Complete machine-readable results and raw SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs (`> 100 kB`) live outside git at `{CANONICAL_RAW_DIR}`.",
        "",
        "**Zero solver/metrics edits:** `crates/`, `kernels/`, `validation/metrics/`, and `validation/runs/M1-035/SCHEME.json` are completely untouched. All tested parameters use existing opt-in flags merged in PR #356 (`default = 0.0`).",
        "",
        "## Executive Verdict",
        "",
        f"- **Pre-committed `RULES.md` verdict:** **`{verdict}`**",
        f"- **Stage 1 (`T1` — `ramp=0.50, vnear=0.75, mach=0.0015, below_ksum=0.90`):** `{t1['stage1_pass_count']}/4` cases passed (`stage1_passed = {t1['stage1_passed']}`).",
        f"- **Stage 1 (`T2` — `ramp=0.55, vnear=0.0, mach=0.0, below_ksum=0.90`):** `{t2['stage1_pass_count']}/4` cases passed (`stage1_passed = {t2['stage1_passed']}`).",
    ]
    if selected is not None and result.get("stage2") is not None:
        s2 = result["stage2"]
        lines.append(
            f"- **Stage 2 (`{selected.upper()}`):** `{s2['stage2_pass_count']}/4` required Stage 2 cases passed (`stage2_passed = {s2['stage2_passed']}`)."
        )
    else:
        lines.append("- **Stage 2:** Skipped cleanly (`stage1_no_operating_point`).")

    lines += [
        "",
        "## Required Diagnostics (a / b / c)",
        "",
        f"- **(a) `293 Hz` sawtooth under `below_ksum = 0.90` (vs PR #356 `std_t = {da['pr356_std_t']:.4f}`):** "
        f"`T1` `std_t = {da['t1_std_t']:.4f}` ({'silenced < 0.05' if da['silenced_t1'] else 'NOT silenced >= 0.05'}, "
        f"`{da['t1_ratio_vs_pr356']:.2f}x` drop vs PR #356); "
        f"`T2` `std_t = {da['t2_std_t']:.4f}` ({'silenced < 0.05' if da['silenced_t2'] else 'NOT silenced >= 0.05'}, "
        f"`{da['t2_ratio_vs_pr356']:.2f}x` drop vs PR #356).",
        f"- **(b) `fall_4mm` under `below_ksum = 0.90` (vs PR #356 `{db['pr356_folded_excess_pp']:.3f} pp`, limit `< 3.0 pp`):** "
        f"`T1` = `{db['t1_folded_excess_pp']:.3f} pp` ({'PASS < 3.0' if db['t1_held_below_3pp'] else 'FAIL >= 3.0'}), "
        f"`T2` = `{db['t2_folded_excess_pp']:.3f} pp` ({'PASS < 3.0' if db['t2_held_below_3pp'] else 'FAIL >= 3.0'}). "
        f"A103 Stage 2 1-line wall-excluded reset (`d >= 2.0 dp`): "
        f"{'**NEEDED**' if db['needs_a103_stage2_wall_excluded_reset'] else '**NOT required for fall_4mm** (both held < 3.0 pp)'}.",
        f"- **(c) Guard uses & `splash_4mm` torque shift under `ramp = 0.50/0.55 dp` (vs PR #356 `jet` guard `{dc['pr356_jet_guard']:,}`, `splash` guard `{dc['pr356_splash_guard']:,}`, `splash` `T = {dc['pr356_splash_torque_nm']:.4f} N m`):** "
        f"`jet_032` guard: `T1 = {dc['t1_jet_guard']:,}` (`{dc['t1_jet_guard_reduction_x']:.2f}x` drop), `T2 = {dc['t2_jet_guard']:,}` (`{dc['t2_jet_guard_reduction_x']:.2f}x` drop); "
        f"`splash_4mm` guard: `T1 = {dc['t1_splash_guard']:,}` (`{dc['t1_splash_guard_reduction_x']:.2f}x` drop), `T2 = {dc['t2_splash_guard']:,}` (`{dc['t2_splash_guard_reduction_x']:.2f}x` drop); "
        f"`splash_4mm` torque: `T1 = {dc['t1_splash_torque_nm']:.4f} N m` (`{dc['t1_splash_delta_vs_locked_pct']:+.2f}%` vs locked `0.1447`), "
        f"`T2 = {dc['t2_splash_torque_nm']:.4f} N m` (`{dc['t2_splash_delta_vs_locked_pct']:+.2f}%` vs locked `0.1447`). "
        f"Rank #3 continuity/momentum decoupling: "
        f"{'**RECOMMENDED** (needed to restore splash_4mm within ±5% of locked or close remaining Stage 1 gap)' if dc['rank3_decoupling_needed_for_5pct_or_pass'] else '**NOT required**'}.",
        "",
        f"![M1-118 jet_c2c_tune 2D particle slices (jet_032 pressure, splash_4mm speed), plate-force history, and fall_4mm/ring_2mm comparison]({SLICE_FILENAME})",
        "",
        "## Full Results Table",
        "",
    ]

    tbl_lines = render_table_md(result).splitlines()
    tbl_start = next((i for i, ln in enumerate(tbl_lines) if ln.startswith("## Stage 1")), 0)
    lines += tbl_lines[tbl_start:]

    lines += [
        "",
        "## Reproducibility & Raw SHA-256 Manifest",
        "",
        "```sh",
        "python3 validation/runs/M1-118/jet_c2c_tune/test_analyse.py",
        f"python3 validation/runs/M1-118/jet_c2c_tune/analyse.py judge --out {CANONICAL_RAW_DIR} --report-dir validation/runs/M1-118/jet_c2c_tune --render-slices",
        "```",
        "",
        f"All `{len(result['raw_sha256'])}` raw-output SHA-256 digests (`program`, `*/record.json`, `*/record_probes.csv`, `cases/*.json`) are recorded in [result.json](result.json) (`raw_sha256`).",
    ]
    return "\n".join(lines) + "\n"


def cmd_prepare_stage1(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    prog_src = pathlib.Path(args.binary).resolve()
    out.mkdir(parents=True, exist_ok=True)
    prog = out / "program"
    shutil.copy2(prog_src, prog)

    runs = stage1_runs("t1") + stage1_runs("t2")
    preflight = write_and_preflight(s, prog, out, runs)
    meta = {
        "note": "LLM-built (R26/A104), not expert-reviewed",
        "program_sha256": sha256_file(prog),
        "scheme_sha256": s["scheme"]["sha256"],
        "preflight_stage1": preflight,
    }
    (out / "prepare_stage1_meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    print(f"Prepared {len(runs)} Stage 1 cases (T1 + T2) in {out}")
    return 0


def cmd_run_stage1(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    card = small_run.check_card(s)
    if card == "3":
        raise SystemExit("error: GPU 3 is paused; refusing to run on GPU 3")

    for cid in CANDIDATE_ORDER:
        for run_name, base_name, _ in stage1_runs(cid):
            run_one(s, out, run_name, base_name, card)
    return 0


def cmd_select_stage2(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    s1 = {cid: evaluate_stage1_candidate(s, out, cid) for cid in CANDIDATE_ORDER}
    sel = select_stage2_candidate(s1)
    print(sel if sel is not None else "none")
    return 0


def cmd_prepare_stage2(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    state = pathlib.Path(args.state).resolve()
    cid = args.candidate
    runs = BASELINE_STAGE2_RUNS + stage2_runs(cid)
    preflight = write_and_preflight(s, out / "program", out, runs, state=state)
    meta = {
        "note": "LLM-built (R26/A104), not expert-reviewed",
        "candidate": cid,
        "state_sha256": sha256_file(state) if state.is_file() else None,
        "preflight_stage2": preflight,
    }
    (out / "prepare_stage2_meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    print(f"Prepared {len(runs)} Stage 2 + baseline cases for {cid} in {out}")
    return 0


def cmd_run_stage2(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    cid = args.candidate
    card = small_run.check_card(s)
    if card == "3":
        raise SystemExit("error: GPU 3 is paused; refusing to run on GPU 3")

    for run_name, base_name, _ in BASELINE_STAGE2_RUNS + stage2_runs(cid):
        run_one(s, out, run_name, base_name, card)
    return 0


def cmd_judge(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    report_dir = pathlib.Path(args.report_dir).resolve()
    report_dir.mkdir(parents=True, exist_ok=True)

    stage1_evals = {cid: evaluate_stage1_candidate(s, out, cid) for cid in CANDIDATE_ORDER}
    selected = select_stage2_candidate(stage1_evals)

    baseline_s2: dict[str, Any] | None = None
    stage2_eval: dict[str, Any] | None = None
    if selected is not None and (out / f"{selected}_rest_4mm/record.json").is_file():
        base_std = evaluate_mixed_2mm(s, out / "base_mixed_2mm")
        base_ll = evaluate_mixed_2mm(s, out / "base_mixed_2mm_listless")
        baseline_s2 = {
            "mixed_2mm": base_std,
            "mixed_2mm_listless": base_ll,
            "accepted_mixed_2mm_psps": BASE_MIXED_PSPS_ACCEPTED,
        }
        stage2_eval = evaluate_stage2_candidate(
            s,
            out,
            selected,
            stage1_evals[selected]["stage1"]["jet_032"],
            base_std.get("psps"),
            base_ll.get("psps"),
        )

    verdict = compute_verdict(selected, stage2_eval)
    diagnostics = build_diagnostics(stage1_evals)

    raw_sha256: dict[str, str] = {}
    for p in sorted(out.glob("*/record.json")) + sorted(out.glob("*/record_probes.csv")) + sorted(out.glob("cases/*.json")):
        if p.is_file():
            raw_sha256[str(p.relative_to(out))] = sha256_file(p)
    if (out / "program").is_file():
        raw_sha256["program"] = sha256_file(out / "program")

    result = {
        "note": "LLM-built (R26/A104), not expert-reviewed",
        "raw_dir": CANONICAL_RAW_DIR,
        "verdict": verdict,
        "stage2_selected_candidate": selected,
        "stage1": stage1_evals,
        "baseline_stage2": baseline_s2,
        "stage2": stage2_eval,
        "diagnostics": diagnostics,
        "raw_sha256": raw_sha256,
    }
    (report_dir / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    (report_dir / "table.md").write_text(render_table_md(result))
    (report_dir / "SUMMARY.md").write_text(render_summary_md(result))

    if args.render_slices:
        render_slices(out, report_dir, result)

    print(f"Judged results -> {report_dir / 'result.json'} (verdict={verdict}, selected={selected})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("prepare-stage1")
    p1.add_argument("--binary", required=True)
    p1.add_argument("--out", required=True)

    r1 = sub.add_parser("run-stage1")
    r1.add_argument("--out", required=True)

    sel = sub.add_parser("select-stage2")
    sel.add_argument("--out", required=True)

    p2 = sub.add_parser("prepare-stage2")
    p2.add_argument("--out", required=True)
    p2.add_argument("--candidate", required=True, choices=CANDIDATE_ORDER)
    p2.add_argument("--state", default=str(DEFAULT_STATE))

    r2 = sub.add_parser("run-stage2")
    r2.add_argument("--out", required=True)
    r2.add_argument("--candidate", required=True, choices=CANDIDATE_ORDER)

    jd = sub.add_parser("judge")
    jd.add_argument("--out", required=True)
    jd.add_argument("--report-dir", default=str(HERE))
    jd.add_argument("--render-slices", action="store_true")

    args = ap.parse_args()
    if args.cmd == "prepare-stage1":
        return cmd_prepare_stage1(args)
    if args.cmd == "run-stage1":
        return cmd_run_stage1(args)
    if args.cmd == "select-stage2":
        return cmd_select_stage2(args)
    if args.cmd == "prepare-stage2":
        return cmd_prepare_stage2(args)
    if args.cmd == "run-stage2":
        return cmd_run_stage2(args)
    return cmd_judge(args)


if __name__ == "__main__":
    raise SystemExit(main())
