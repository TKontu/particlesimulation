#!/usr/bin/env python3
"""M1-118 Foundation: Isolate wall_map_corner_convex_only alone & cure jet_032 via
near-wall wall_density_ghost_within_spacings on exact_wall_map + density_reset_two_sided_below_ksum (R26/A92).

LLM-built (R26/A92), not expert-reviewed. Uses canonical small_set/run.py, small_set/judges.py,
and jet_pressure_cause/analyse.py.

Usage:
    analyse.py prepare --binary BIN --out OUT [--state STATE]
    analyse.py run --stage {a,b1,b2,all} --out OUT [--state STATE]
    analyse.py judge --out OUT [--report-dir DIR] [--render-slices]
"""

from __future__ import annotations

import argparse
import copy
import datetime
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
FALLBACK_FIG20_ROOT = pathlib.Path("/work/particlesimulation")
SLICE_FILENAME = "slices_jet_and_convex_cure.png"

sys.path.insert(0, str(SMALL_SET_DIR))
import judges  # noqa: E402
import run as small_run  # noqa: E402

LISTLESS_OPTS = {
    "listless_float4": True,
    "wall_map_reach_test": True,
    "shift_single_precision": True,
}

BELOW_KSUM = 0.97
VNEAR_SWEEP = [0.5, 0.75]

STAGE_A_RUNS: list[tuple[str, str, dict[str, Any]]] = [
    ("stage_a_rest_edges_4mm", "rest_edges_4mm", {"wall_map_corner_convex_only": True}),
    ("stage_a_ring_2mm", "ring_2mm", {"wall_map_corner_convex_only": True}),
    ("stage_a_splash_4mm", "splash_4mm", {"wall_map_corner_convex_only": True}),
    ("stage_a_mixed_2mm", "mixed_2mm", {"wall_map_corner_convex_only": True}),
    ("stage_a_mixed_2mm_listless", "mixed_2mm", {"wall_map_corner_convex_only": True, **LISTLESS_OPTS}),
]

# Locked baselines (accepted.json & prior M1-118 notes)
BASE_RING_DRAG = 0.9075
BASE_SPLASH_TORQUE = 0.1447
BASE_SPLASH_PUT_BACK_PCT = 0.0843
BASE_MIXED_TORQUE = 0.11936
BASE_REST_EDGES_SCATTER = 100.95
BASE_DAM_LOCKED = {
    "front_speed": 1.78707,
    "area_peak_mb": 360.3938,
    "later_over_measured": 1.88874,
    "impulse_88ms_mb_s": 8.13805,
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


def vnear_tag(vnear: float) -> str:
    return f"{int(round(vnear * 100)):03d}"


def stage_b_opts(vnear: float, listless: bool = False) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "wall_density_prescribed_velocity": True,
        "wall_density_ghost_within_spacings": float(vnear),
        "density_reset_two_sided_below_ksum": BELOW_KSUM,
    }
    if listless:
        opts.update(LISTLESS_OPTS)
    return opts


def stage_b1_runs() -> list[tuple[str, str, dict[str, Any]]]:
    runs: list[tuple[str, str, dict[str, Any]]] = []
    for vn in VNEAR_SWEEP:
        tag = vnear_tag(vn)
        opts = stage_b_opts(vn, listless=False)
        runs.append((f"stage_b_jet_vnear{tag}", "jet_032", opts))
        runs.append((f"stage_b_splash_vnear{tag}", "splash_4mm", opts))
    return runs


def stage_b2_runs(vnear: float) -> list[tuple[str, str, dict[str, Any]]]:
    opts = stage_b_opts(vnear, listless=False)
    opts_ll = stage_b_opts(vnear, listless=True)
    return [
        ("stage_b_jet_listless", "jet_032", opts_ll),
        ("stage_b_rest_4mm", "rest_4mm", opts),
        ("stage_b_ring_2mm", "ring_2mm", opts),
        ("stage_b_fall_4mm", "fall_4mm", opts),
        ("stage_b_mixed_2mm", "mixed_2mm", opts),
        ("stage_b_mixed_2mm_listless", "mixed_2mm", opts_ll),
        ("stage_b_dam_5mm", "dam_5mm", opts),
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
            # Replace existing value in-place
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
        # Preflight without GPU (matches small_set/run.py & jet_vdens_check/analyse.py)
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
    leg = small_run.read_leg(s, "jet_032", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    rec = leg["record"]
    db = rec["dam_break"]
    m_judge = small_run.figures(s, "jet_032", run_dir, leg)
    jc = load_jet_cause()
    # Read probe CSV for exact clamped/signed/std_t/neg_frac/dom_freq
    probes_csv = run_dir / "record_probes.csv"
    wall_probes = [f"w{k}" for k in range(-40, 40)]
    t, p_mat = jc.load_probes_csv(probes_csv, wall_probes)
    w = (t >= 0.15) & (t <= 0.30)
    # 80 wall probes w-40..w39, dx = 0.01 m, flux = 781.648 N/m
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

    passed = (
        judge_f is not None
        and 0.95 <= float(judge_f) <= 1.05
        and 0.95 <= clamped_mean <= 1.05
        and 0.95 <= signed_mean <= 1.05
        and clumps < 5.0
        and behind <= 4
    )
    return {
        "status": "done",
        "passed": passed,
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
    leg = small_run.read_leg(s, "splash_4mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    rec = leg["record"]
    sc = rec["scene"]
    m = small_run.figures(s, "splash_4mm", run_dir, leg)
    checks = {
        "sump_scatter_pa": m["sump_scatter_pa"] < 124.0,
        "runaways": m["runaways"] <= 0,
        "torque_band": 0.1 <= m["torque_nm"] <= 0.2,
        "torque_parity": abs(m["torque_nm"] - BASE_SPLASH_TORQUE) / BASE_SPLASH_TORQUE <= 0.05,
        "late_bath_spread_pct": m["late_bath_spread_pct"] < 0.5,
        "put_back_limit": m["put_back_pct"] < 0.161,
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


def evaluate_rest_edges(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    leg = small_run.read_leg(s, "rest_edges_4mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    m = small_run.figures(s, "rest_edges_4mm", run_dir, leg)
    checks = {
        "sump_scatter_pa": m["sump_scatter_pa"] < 100.0,
        "housing_guard_uses": m["housing_guard_uses"] == 0,
        "box_guard_uses": m["box_guard_uses"] == 0,
        "program_checks": bool(m["program_checks"]),
    }
    return {"status": "done", "passed": all(checks.values()), "checks": checks, "metrics": m}


def evaluate_rest_4mm(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    leg = small_run.read_leg(s, "rest_4mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    m = small_run.figures(s, "rest_4mm", run_dir, leg)
    checks = {
        "sump_scatter_pa": m["sump_scatter_pa"] < 100.0,
        "housing_guard_uses": m["housing_guard_uses"] <= 0,
        "program_checks": bool(m["program_checks"]),
    }
    return {"status": "done", "passed": all(checks.values()), "checks": checks, "metrics": m}


def evaluate_ring_2mm(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    leg = small_run.read_leg(s, "ring_2mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    m = small_run.figures(s, "ring_2mm", run_dir, leg)
    delta_pct = 100.0 * (m["drag_D_14ms"] - BASE_RING_DRAG) / BASE_RING_DRAG
    checks = {
        "drag_band": 0.75 <= m["drag_D_14ms"] <= 1.25,
        "drag_parity": abs(delta_pct) <= 2.0,
        "deepest": m["deepest_oil_in_wall_spacings"] <= 0.5,
        "oil_inside_gap": bool(m["oil_inside_gap"]),
    }
    return {"status": "done", "passed": all(checks.values()), "checks": checks, "metrics": m, "drag_delta_pct": delta_pct}


def evaluate_fall_4mm(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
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


def evaluate_mixed_2mm(s: dict[str, Any], run_dir: pathlib.Path, ref_torque: float | None = None) -> dict[str, Any]:
    leg = small_run.read_leg(s, "mixed_2mm", run_dir)
    if leg["status"] != "done":
        return {"status": leg["status"], "why": leg.get("why", ""), "passed": False}
    m = small_run.figures(s, "mixed_2mm", run_dir, leg)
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
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "metrics": m,
        "torque_delta_base_pct": delta_base_pct,
        "parity_ref_pct": parity_ref_pct,
    }


def evaluate_dam_5mm(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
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


def select_b1_vnear(b1_eval: dict[float, dict[str, Any]]) -> float:
    """Pre-committed RULES.md Stage B1 selection rule."""
    for vn in sorted(b1_eval.keys()):
        if b1_eval[vn]["jet"]["passed"] and b1_eval[vn]["splash"]["passed"]:
            return vn
    # Neither passed both: pick fewer failed checks (tie-break: smaller vnear)
    def fail_count(vn: float) -> tuple[int, float]:
        j = b1_eval[vn]["jet"]
        sp = b1_eval[vn]["splash"]
        jf = 0 if j["passed"] else 1
        sf = sum(1 for ok in sp.get("checks", {}).values() if not ok) if sp.get("status") == "done" else 9
        return (jf + sf, vn)
    return min(b1_eval.keys(), key=fail_count)


def compute_verdicts(stage_a: dict[str, Any], stage_b: dict[str, Any]) -> tuple[str, str, str]:
    a_ok = all(stage_a[k]["passed"] for k in ["rest_edges_4mm", "ring_2mm", "splash_4mm", "mixed_2mm", "mixed_2mm_listless"])
    b_keys = ["jet", "splash", "jet_listless", "rest_4mm", "ring_2mm", "fall_4mm", "mixed_2mm", "mixed_2mm_listless"]
    b_ok = all(stage_b["selected_results"][k]["passed"] for k in b_keys)
    va = "passed" if a_ok else "failed"
    vb = "passed" if b_ok else "failed"
    if a_ok and b_ok:
        ov = "passed"
    elif a_ok and not b_ok:
        ov = "stage_a_passed_stage_b_failed"
    elif not a_ok and b_ok:
        ov = "stage_a_failed_stage_b_passed"
    else:
        ov = "failed"
    return va, vb, ov


def render_slices(out: pathlib.Path, report_dir: pathlib.Path, chosen_vnear: float, jet_res: dict[str, Any]) -> pathlib.Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    jc = load_jet_cause()
    tag = vnear_tag(chosen_vnear)
    jet_dir = out / f"stage_b_jet_vnear{tag}"
    splash_dir = out / f"stage_b_splash_vnear{tag}"

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.2), dpi=140)

    # Panel 1: 2D spatial particle slice of jet_032 hybrid cure at t=0.25s (colored by pressure)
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
        ax.set_title(f"jet_032 hybrid (vnear={chosen_vnear} dp, below_ksum={BELOW_KSUM}) t={t_s:.2f}s")
        ax.set_xlabel("x [m]")
        ax.set_ylabel("y - y_axis [m]")
        ax.set_xlim(1.48, 1.62)
        ax.set_ylim(-0.35, 0.35)
        ax.legend(loc="upper left", fontsize=8)
    else:
        ax.text(0.5, 0.5, "jet state missing", ha="center", va="center")

    # Panel 2: jet_032 plate force time series (locked vs vdens vs hybrid)
    ax = axes[0, 1]
    for label, pdir, color, alpha in [
        ("locked (false)", DEFAULT_JET_LOCKED, "#999999", 0.55),
        ("vdens=true (PR#338)", DEFAULT_JET_VDENS, "#d95f02", 0.65),
        (f"hybrid vnear={chosen_vnear} (clamped)", jet_dir, "#1b9e77", 0.95),
    ]:
        pcsv = pdir / "record_probes.csv"
        if pcsv.is_file():
            t, pm = jc.load_probes_csv(pcsv, [f"w{k}" for k in range(-40, 40)])
            w = (t >= 0.15) & (t <= 0.30)
            fc = (np.maximum(pm[w], 0.0).sum(axis=1) * 0.01) / 781.648
            ax.plot(t[w], fc, label=f"{label}: {fc.mean():.4f}", color=color, alpha=alpha, lw=1.2)
    ax.axhspan(0.95, 1.05, color="#1b9e77", alpha=0.12, label="[0.95, 1.05] target")
    ax.axhline(1.0, color="black", ls="--", lw=0.8)
    ax.set_title("jet_032 Clamped Plate Force / Momentum Flux (0.15-0.30 s)")
    ax.set_xlabel("t [s]")
    ax.set_ylabel("F_clamped / flux")
    ax.set_ylim(0.5, 2.2)
    ax.legend(loc="upper right", fontsize=8)

    # Panel 3: 2D spatial particle slice of Stage B splash_4mm (z mid-plane, colored by speed)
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
        ax.set_title(f"Stage B splash_4mm (vnear={chosen_vnear} dp) z-slice t=0.15s")
        ax.set_xlabel("x [m]")
        ax.set_ylabel("y [m]")
        ax.set_aspect("equal")
        ax.set_xlim(0.0, 0.394)
        ax.set_ylim(0.0, 0.266)
    else:
        ax.text(0.5, 0.5, "splash frame missing", ha="center", va="center")

    # Panel 4: 2D spatial particle slice of Stage A splash_4mm (wall_map_corner_convex_only alone)
    ax = axes[1, 1]
    f4a = out / "stage_a_splash_4mm/frames/frame_4.csv"
    if f4a.is_file():
        arr = np.loadtxt(f4a, delimiter=",", skiprows=2)
        x, y, z, spd = arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4]
        sl = np.abs(z - 0.052) <= 0.010
        sc = ax.scatter(x[sl], y[sl], c=spd[sl], s=4, cmap="viridis", vmin=0.0, vmax=6.0, rasterized=True)
        th = np.linspace(0, 2 * math.pi, 180)
        ax.plot(0.134 + 0.0805 * np.cos(th), 0.1364 + 0.0805 * np.sin(th), "r-", lw=1.4, label="disk")
        ax.plot([0.264, 0.344, 0.344, 0.264, 0.264], [0.0, 0.0, 0.266, 0.266, 0.0], "k-", lw=1.2, label="collector")
        fig.colorbar(sc, ax=ax, label="speed [m/s]")
        ax.set_title("Stage A splash_4mm (wall_map_corner_convex_only alone) t=0.15s")
        ax.set_xlabel("x [m]")
        ax.set_ylabel("y [m]")
        ax.set_aspect("equal")
        ax.set_xlim(0.0, 0.394)
        ax.set_ylim(0.0, 0.266)
    else:
        ax.text(0.5, 0.5, "stage A splash frame missing", ha="center", va="center")

    fig.tight_layout()
    out_png = report_dir / SLICE_FILENAME
    fig.savefig(out_png)
    plt.close(fig)
    return out_png


def cmd_prepare(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    prog_src = pathlib.Path(args.binary).resolve()
    state = pathlib.Path(args.state).resolve()
    out.mkdir(parents=True, exist_ok=True)
    prog = out / "program"
    shutil.copy2(prog_src, prog)

    runs = STAGE_A_RUNS + stage_b1_runs()
    preflight = write_and_preflight(s, prog, out, runs, state)
    meta = {
        "note": "LLM-built (R26/A92), not expert-reviewed",
        "program_sha256": sha256_file(prog),
        "scheme_sha256": s["scheme"]["sha256"],
        "state_path": str(state),
        "state_sha256": sha256_file(state) if state.is_file() else None,
        "preflight_stage_a_b1": preflight,
    }
    (out / "prepare_meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    print(f"Prepared {len(runs)} Stage A + Stage B1 cases in {out}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    state = pathlib.Path(args.state).resolve()
    card = small_run.check_card(s)
    if card == "3":
        raise SystemExit("error: GPU 3 is paused; refusing to run on GPU 3")

    if args.stage in ("a", "all"):
        for run_name, base_name, _ in STAGE_A_RUNS:
            run_one(s, out, run_name, base_name, card)

    if args.stage in ("b1", "all"):
        for run_name, base_name, _ in stage_b1_runs():
            run_one(s, out, run_name, base_name, card)

    if args.stage in ("b2", "all"):
        b1_eval = {}
        for vn in VNEAR_SWEEP:
            tag = vnear_tag(vn)
            b1_eval[vn] = {
                "jet": evaluate_jet_run(s, out / f"stage_b_jet_vnear{tag}"),
                "splash": evaluate_splash_run(s, out / f"stage_b_splash_vnear{tag}"),
            }
        chosen = select_b1_vnear(b1_eval)
        (out / "chosen_vnear.txt").write_text(f"{chosen}\n")
        print(f"[stage B1] Selected wall_density_ghost_within_spacings = {chosen} dp", flush=True)
        b2_runs = stage_b2_runs(chosen)
        write_and_preflight(s, out / "program", out, b2_runs, state)
        for run_name, base_name, _ in b2_runs:
            run_one(s, out, run_name, base_name, card)
    return 0


def cmd_judge(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    report_dir = pathlib.Path(args.report_dir).resolve()
    report_dir.mkdir(parents=True, exist_ok=True)

    # Stage A
    sa_mixed = evaluate_mixed_2mm(s, out / "stage_a_mixed_2mm")
    sa_ref_t = sa_mixed["metrics"]["torque_nm"] if sa_mixed.get("status") == "done" else None
    stage_a = {
        "rest_edges_4mm": evaluate_rest_edges(s, out / "stage_a_rest_edges_4mm"),
        "ring_2mm": evaluate_ring_2mm(s, out / "stage_a_ring_2mm"),
        "splash_4mm": evaluate_splash_run(s, out / "stage_a_splash_4mm"),
        "mixed_2mm": sa_mixed,
        "mixed_2mm_listless": evaluate_mixed_2mm(s, out / "stage_a_mixed_2mm_listless", ref_torque=sa_ref_t),
    }

    # Stage B1
    b1_eval: dict[float, dict[str, Any]] = {}
    for vn in VNEAR_SWEEP:
        tag = vnear_tag(vn)
        b1_eval[vn] = {
            "jet": evaluate_jet_run(s, out / f"stage_b_jet_vnear{tag}"),
            "splash": evaluate_splash_run(s, out / f"stage_b_splash_vnear{tag}"),
        }
    chosen = select_b1_vnear(b1_eval)
    chosen_tag = vnear_tag(chosen)

    # Stage B2
    sb_jet = b1_eval[chosen]["jet"]
    sb_jet_ll = evaluate_jet_run(s, out / "stage_b_jet_listless")
    if sb_jet.get("status") == "done" and sb_jet_ll.get("status") == "done":
        cl_diff = 100.0 * abs(sb_jet_ll["clamped_force"] - sb_jet["clamped_force"]) / sb_jet["clamped_force"]
        sg_diff = 100.0 * abs(sb_jet_ll["signed_force"] - sb_jet["signed_force"]) / sb_jet["signed_force"]
        sb_jet_ll["clamped_parity_pct"] = cl_diff
        sb_jet_ll["signed_parity_pct"] = sg_diff
        sb_jet_ll["passed"] = sb_jet_ll["passed"] and cl_diff <= 1.0 and sg_diff <= 1.0

    sb_mixed = evaluate_mixed_2mm(s, out / "stage_b_mixed_2mm")
    sb_ref_t = sb_mixed["metrics"]["torque_nm"] if sb_mixed.get("status") == "done" else None
    stage_b = {
        "below_ksum": BELOW_KSUM,
        "sweep": {str(vn): b1_eval[vn] for vn in VNEAR_SWEEP},
        "chosen_vnear": chosen,
        "selected_results": {
            "jet": sb_jet,
            "splash": b1_eval[chosen]["splash"],
            "jet_listless": sb_jet_ll,
            "rest_4mm": evaluate_rest_4mm(s, out / "stage_b_rest_4mm"),
            "ring_2mm": evaluate_ring_2mm(s, out / "stage_b_ring_2mm"),
            "fall_4mm": evaluate_fall_4mm(s, out / "stage_b_fall_4mm"),
            "mixed_2mm": sb_mixed,
            "mixed_2mm_listless": evaluate_mixed_2mm(s, out / "stage_b_mixed_2mm_listless", ref_torque=sb_ref_t),
            "dam_5mm": evaluate_dam_5mm(s, out / "stage_b_dam_5mm"),
        },
    }

    va, vb, ov = compute_verdicts(stage_a, stage_b)

    # Collect SHA-256 of raw artifacts
    raw_sha256: dict[str, str] = {}
    for p in sorted(out.glob("*/record.json")) + sorted(out.glob("*/record_probes.csv")) + sorted(out.glob("cases/*.json")):
        if p.is_file():
            raw_sha256[str(p.relative_to(out))] = sha256_file(p)
    if (out / "program").is_file():
        raw_sha256["program"] = sha256_file(out / "program")

    result = {
        "note": "LLM-built (R26/A92), not expert-reviewed",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "raw_dir": str(out),
        "verdicts": {
            "stage_a": va,
            "stage_b": vb,
            "overall": ov,
        },
        "stage_a": stage_a,
        "stage_b": stage_b,
        "raw_sha256": raw_sha256,
    }
    (report_dir / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")

    if args.render_slices:
        render_slices(out, report_dir, chosen, sb_jet)

    # Write table.md
    lines = [
        "# M1-118 Results Table — `wall_map_corner_convex_only` Isolation & `jet_032` Hybrid Cure (R26/A92)",
        "",
        f"- **Stage A verdict:** `{va}`",
        f"- **Stage B verdict:** `{vb}` (selected `wall_density_ghost_within_spacings = {chosen}` dp, `density_reset_two_sided_below_ksum = {BELOW_KSUM}`)",
        f"- **Overall verdict:** `{ov}`",
        "",
        "## Stage A — `wall_map_corner_convex_only = true` Alone (`beta_min = 0.0`)",
        "",
        "| Case | Key metrics | Locked baseline | Verdict |",
        "| --- | --- | --- | --- |",
    ]
    re = stage_a["rest_edges_4mm"]
    if re["status"] == "done":
        m = re["metrics"]
        lines.append(f"| `rest_edges_4mm` | `sump_scatter = {m['sump_scatter_pa']:.2f} Pa`, `guard = {m['housing_guard_uses']}/{m['box_guard_uses']}` | `100.95 Pa` (FAIL) | {'**PASS**' if re['passed'] else '**FAIL**'} |")
    rg = stage_a["ring_2mm"]
    if rg["status"] == "done":
        m = rg["metrics"]
        lines.append(f"| `ring_2mm` | `drag_D_14ms = {m['drag_D_14ms']:.4f}` (`{rg['drag_delta_pct']:+.2f}%`), `deepest = {m['deepest_oil_in_wall_spacings']:.4f} dp` | `0.9075` | {'**PASS**' if rg['passed'] else '**FAIL**'} |")
    sp = stage_a["splash_4mm"]
    if sp["status"] == "done":
        m = sp["metrics"]
        lines.append(f"| `splash_4mm` | `torque = {m['torque_nm']:.4f} N m` (`{sp['torque_delta_pct']:+.2f}%`), `put_back = {m['put_back_pct']:.4f}%` (`{sp['put_back_delta_pp']:+.4f} pp`), `scatter = {m['sump_scatter_pa']:.2f} Pa`, `guard = {sp['guard_uses']}` | `0.1447 N m`, `0.0843%` | {'**PASS**' if sp['passed'] else '**FAIL**'} |")
    mx = stage_a["mixed_2mm"]
    if mx["status"] == "done":
        m = mx["metrics"]
        lines.append(f"| `mixed_2mm` | `torque = {m['torque_nm']:.5f} N m` (`{mx['torque_delta_base_pct']:+.2f}%`), `runaways = {m['runaways']}` | `0.11936 N m` | {'**PASS**' if mx['passed'] else '**FAIL**'} |")
    mxl = stage_a["mixed_2mm_listless"]
    if mxl["status"] == "done":
        m = mxl["metrics"]
        lines.append(f"| `mixed_2mm` (`listless_float4`) | `torque = {m['torque_nm']:.5f} N m` (`{mxl['torque_delta_base_pct']:+.2f}%` base, `{mxl['parity_ref_pct']:+.4f}%` parity), `runaways = {m['runaways']}` | `0.11936 N m` | {'**PASS**' if mxl['passed'] else '**FAIL**'} |")

    lines += [
        "",
        "## Stage B1 — `wall_density_ghost_within_spacings` Sweep (`wall_vdens = true`, `below_ksum = 0.97`)",
        "",
        "| `wall_vnear` [dp] | `jet_032` Clamped | `jet_032` Signed | `std_t` | `jet` Guard | `splash` Torque [N m] | `splash` Put-back [%] | `splash` Guard | Sweep status |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for vn in VNEAR_SWEEP:
        j = b1_eval[vn]["jet"]
        spb = b1_eval[vn]["splash"]
        j_cl = f"{j['clamped_force']:.4f}" if j["status"] == "done" else j["status"]
        j_sg = f"{j['signed_force']:.4f}" if j["status"] == "done" else "—"
        j_sd = f"{j['std_t_signed']:.4f}" if j["status"] == "done" else "—"
        j_gu = f"{j['guard_uses']:,}" if j["status"] == "done" else "—"
        s_tq = f"{spb['metrics']['torque_nm']:.4f} ({spb['torque_delta_pct']:+.1f}%)" if spb["status"] == "done" else spb["status"]
        s_pb = f"{spb['metrics']['put_back_pct']:.4f} ({spb['put_back_delta_pp']:+.3f} pp)" if spb["status"] == "done" else "—"
        s_gu = f"{spb['guard_uses']:,}" if spb["status"] == "done" else "—"
        st_lbl = "**BOTH PASS**" if (j["passed"] and spb["passed"]) else ("jet PASS" if j["passed"] else "FAIL")
        lines.append(f"| `{vn:.2f}` | `{j_cl}` | `{j_sg}` | `{j_sd}` | `{j_gu}` | `{s_tq}` | `{s_pb}` | `{s_gu}` | {st_lbl} |")

    lines += [
        "",
        f"## Stage B2 — Full Regression & Parity at Selected `wall_vnear = {chosen:.2f}` dp",
        "",
        "| Case | Key metrics | Limit / baseline | Verdict |",
        "| --- | --- | --- | --- |",
    ]
    sr = stage_b["selected_results"]
    jl = sr["jet_listless"]
    if jl["status"] == "done":
        lines.append(f"| `jet_032` (`listless_float4`) | `clamped = {jl['clamped_force']:.4f}`, `signed = {jl['signed_force']:.4f}`, `clumps = {jl['clumps_pct']:.3f}%`, `behind = {jl['most_behind_plate']}`, `guard = {jl['guard_uses']:,}`, `parity = {jl.get('clamped_parity_pct', 0.0):.3f}%` | `[0.95, 1.05]`, `±1%` parity | {'**PASS**' if jl['passed'] else '**FAIL**'} |")
    r4 = sr["rest_4mm"]
    if r4["status"] == "done":
        m = r4["metrics"]
        lines.append(f"| `rest_4mm` | `sump_scatter = {m['sump_scatter_pa']:.2f} Pa`, `housing_guard = {m['housing_guard_uses']}` | `< 100 Pa`, `<= 0` guard | {'**PASS**' if r4['passed'] else '**FAIL**'} |")
    rg2 = sr["ring_2mm"]
    if rg2["status"] == "done":
        m = rg2["metrics"]
        lines.append(f"| `ring_2mm` | `drag_D_14ms = {m['drag_D_14ms']:.4f}` (`{rg2['drag_delta_pct']:+.2f}%`), `deepest = {m['deepest_oil_in_wall_spacings']:.4f} dp` | `[0.75, 1.25]`, `±2%` | {'**PASS**' if rg2['passed'] else '**FAIL**'} |")
    fl = sr["fall_4mm"]
    if fl["status"] == "done":
        m = fl["metrics"]
        lines.append(f"| `fall_4mm` | `folded_excess = {m['folded_excess_points']:.3f} pp`, `clumps = {m['clumps_pct']:.3f}%`, `deepest = {m['deepest_oil_in_wall_spacings']:.4f} dp` | `< 3.0 pp`, `< 5%`, `<= 0.5 dp` | {'**PASS**' if fl['passed'] else '**FAIL**'} |")
    mx2 = sr["mixed_2mm"]
    if mx2["status"] == "done":
        m = mx2["metrics"]
        lines.append(f"| `mixed_2mm` | `torque = {m['torque_nm']:.5f} N m` (`{mx2['torque_delta_base_pct']:+.2f}%`), `runaways = {m['runaways']}` | `±2%` of `0.11936`, `<= 1` | {'**PASS**' if mx2['passed'] else '**FAIL**'} |")
    mx2l = sr["mixed_2mm_listless"]
    if mx2l["status"] == "done":
        m = mx2l["metrics"]
        lines.append(f"| `mixed_2mm` (`listless_float4`) | `torque = {m['torque_nm']:.5f} N m` (`{mx2l['torque_delta_base_pct']:+.2f}%` base, `{mx2l['parity_ref_pct']:+.4f}%` parity), `runaways = {m['runaways']}` | `±2%` base, `±0.5%` parity | {'**PASS**' if mx2l['passed'] else '**FAIL**'} |")
    dm = sr["dam_5mm"]
    if dm.get("scored"):
        m = dm["metrics"]
        lines.append(f"| `dam_5mm` (diagnostic) | `front = {m['front_speed']:.4f}`, `peak = {m['area_peak_mb']:.2f} mb`, `later = {m['later_over_measured']:.4f}`, `imp88 = {m['impulse_88ms_mb_s']:.4f} mb s`, `guard = {dm['guard_uses']:,}` | locked: `1.7871 / 360.39 / 1.8887 / 8.1380` | Diagnostic |")
    else:
        lines.append(f"| `dam_5mm` (diagnostic) | `{dm.get('why', 'not scored')}` | — | Skipped |")

    (report_dir / "table.md").write_text("\n".join(lines) + "\n")
    print(f"Judged results -> {report_dir / 'result.json'} (stage_a={va}, stage_b={vb}, overall={ov})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--binary", required=True)
    p_prep.add_argument("--out", required=True)
    p_prep.add_argument("--state", default=str(DEFAULT_STATE))

    p_run = sub.add_parser("run")
    p_run.add_argument("--stage", choices=["a", "b1", "b2", "all"], default="all")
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
