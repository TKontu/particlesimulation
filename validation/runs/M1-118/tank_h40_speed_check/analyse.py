#!/usr/bin/env python3
"""M1-118 tank_h40 gravity-scaled gate: warm-card interleaved mixed_2mm throughput verification (R26/A105).

LLM-built (R26/A105), not expert-reviewed.

Subcommands:
  analyse.py prepare OUT
  analyse.py judge OUT --repo-out DIR [--render-slices]
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import pathlib
import struct
import sys
import tempfile
from typing import Any

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[4]
SMALL_SET_DIR = ROOT / "validation/metrics/small_set"
DATA_ROOT = pathlib.Path("/work/particlesimulation-data")
BASE_2MM_STATE = DATA_ROOT / "validation/metrics/small_set/states/base_2mm_3s.bin"

sys.path[:0] = [str(SMALL_SET_DIR)]
import judges  # type: ignore  # noqa: E402
import run as small_run  # type: ignore  # noqa: E402

NOTE = "LLM-built (R26/A105), not expert-reviewed"

# Exact PR #361 Candidate #1 gravity-scaled gate overlay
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

# Part 1: exact PR #342 listless_full_set 2000-step stack
PART1_STACK: dict[str, Any] = {
    "reorder_every": 1000,
    "wall_map_reach_test": True,
    "wall_map_half": True,
    "shift_single_precision": True,
    "listless_float4": True,
}

# Part 2: exact PR #361 Stage 2 mixed_2mm_listless stack
PART2_STACK: dict[str, Any] = {
    "wall_map_reach_test": True,
    "wall_map_half": False,
    "shift_single_precision": True,
    "listless_float4": True,
}

# Pre-committed limits from RULES.md (never loosened)
LIMIT_REPEAT_NOISE_PCT = 2.0
LIMIT_MIN_SPEED_RATIO = 0.97  # Delta psps >= -3.0%
LIMIT_MAX_GPU_H_PER_S = 1.15
LIMIT_TORQUE_DELTA_PCT = 2.0
LIMIT_MAX_RUNAWAYS = 1
LIMIT_MAX_VRAM_MIB = 1200.0

PART1_RUN_NAMES = ("A1", "B1", "A2", "B2")
PART2_RUN_NAMES = ("A_500", "B_500")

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
    """Return a copy of a PSSTATE format-2 saved state with identical fluid bits and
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


def build_base_mixed_case() -> dict[str, Any]:
    spec = small_run.load_set()
    with tempfile.TemporaryDirectory() as td:
        written = small_run.write_cases(spec, ["mixed_2mm"], pathlib.Path(td) / "cases")
        return json.loads(written["mixed_2mm"].read_text())


def prepare(out: pathlib.Path) -> None:
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    base = build_base_mixed_case()

    configs = {
        "part1_A": ({**PART1_STACK, **LOCKED_SPEED_OPTS}, {"wall_map_half": True, "shift_single_precision": True, "listless_float4": True}),
        "part1_B": ({**PART1_STACK, **GRAVITY_GATE_OPTS}, {**GRAVITY_GATE_OPTS, "wall_map_half": True, "shift_single_precision": True, "listless_float4": True}),
        "part2_A": ({**PART2_STACK, **LOCKED_SPEED_OPTS}, {"shift_single_precision": True, "listless_float4": True}),
        "part2_B": ({**PART2_STACK, **GRAVITY_GATE_OPTS}, {**GRAVITY_GATE_OPTS, "shift_single_precision": True, "listless_float4": True}),
    }

    for name, (case_opts, state_opts) in configs.items():
        c = copy.deepcopy(base)
        c["scene"]["wcsph"].update(case_opts)
        (cases_dir / f"{name}.json").write_text(json.dumps(c, indent=1) + "\n")

    if not BASE_2MM_STATE.is_file():
        raise FileNotFoundError(f"missing base state {BASE_2MM_STATE}")
    raw = BASE_2MM_STATE.read_bytes()
    for name, (_, state_opts) in configs.items():
        (cases_dir / f"base_2mm_3s_{name}.bin").write_bytes(patch_state_header(raw, state_opts))


def parse_run(run_dir: pathlib.Path, state_elapsed_s: float) -> dict[str, Any]:
    rec_path = run_dir / "record.json"
    if not rec_path.is_file():
        return {"status": "missing"}
    rec = json.loads(rec_path.read_text())
    scene = rec["scene"]
    perf = scene["performance"]
    spec = small_run.load_set()["cases"]["mixed_2mm"]
    sp = judges.speed(rec, state_elapsed_s)
    mixed_vals = judges.mixed(rec, spec)
    dt_s = float(scene["dt_s"])
    steps = int(sp["steps"])
    particles = int(sp["particles"])
    sim_s = steps * dt_s
    loop_s = float(sp["loop_s"])
    saving_s = float(sp["saving_s"])
    wall_time_s = float(perf["wall_time_s"])
    psps = float(sp["psps"])
    gross_psps = float(particles) * float(steps) / wall_time_s if wall_time_s > 0 else 0.0
    gpu_h_per_s = (loop_s / 3600.0) / sim_s if sim_s > 0 else None
    gross_gpu_h_per_s = (wall_time_s / 3600.0) / sim_s if sim_s > 0 else None

    stages_out: dict[str, Any] = {}
    raw_stages = perf.get("stages") or {}
    for st_name in KEY_STAGES:
        st = raw_stages.get(st_name)
        if not st:
            continue
        if "total_s_estimate" in st:
            stages_out[st_name] = {
                "total_s": round(float(st["total_s_estimate"]), 6),
                "mean_ms_per_step": round(float(st["mean_ms_per_step"]), 5),
                "runs": int(st["runs"]),
                "timed_runs": int(st["timed_runs"]),
            }
        elif "total_s" in st:
            stages_out[st_name] = {
                "total_s": round(float(st["total_s"]), 6),
                "mean_ms_per_step": round(1000.0 * float(st["total_s"]) / steps, 5) if steps > 0 else None,
            }

    tel_path = run_dir / "telemetry.json"
    telemetry = json.loads(tel_path.read_text()) if tel_path.is_file() else None

    nl = perf.get("neighbour_lists") or {}
    wm = scene.get("wall_map") or {}
    prog_ok = scene.get("acceptance", {}).get("pass") is True

    return {
        "status": "done",
        "code_revision": rec.get("code_revision"),
        "device": (rec.get("device") or {}).get("name"),
        "pci_bus_id": (rec.get("device") or {}).get("pci_bus_id"),
        "steps": steps,
        "particles": particles,
        "dt_s": dt_s,
        "simulated_s": round(sim_s, 9),
        "wall_time_s": round(wall_time_s, 4),
        "saving_s": round(saving_s, 4),
        "loop_s": round(loop_s, 4),
        "gpu_stage_sum_s": round(float(perf.get("gpu_stage_sum_s_estimate", 0.0)), 4),
        "uncovered_fraction_of_wall": round(float(perf.get("uncovered_fraction_of_wall", 0.0)), 5),
        "particle_steps_per_s": round(psps, 1),
        "m_psps": round(psps / 1e6, 4),
        "gross_m_psps": round(gross_psps / 1e6, 4),
        "gpu_h_per_s": round(gpu_h_per_s, 5) if gpu_h_per_s is not None else None,
        "gross_gpu_h_per_s": round(gross_gpu_h_per_s, 5) if gross_gpu_h_per_s is not None else None,
        "peak_vram_mib": round(float(sp["peak_memory_mib"]), 2),
        "torque_nm": mixed_vals["torque_nm"],
        "torque_samples": mixed_vals["torque_samples"],
        "runaways": mixed_vals["runaways"],
        "ledger_closes": mixed_vals["ledger_closes"],
        "program_checks": prog_ok,
        "neighbour_lists": {
            "layout": nl.get("layout"),
            "entries": nl.get("entries"),
        },
        "wall_map_stored_as": wm.get("stored_as"),
        "stages": stages_out,
        "telemetry": telemetry,
    }


def _health_ok(r: dict[str, Any], check_vram: bool) -> list[str]:
    errs: list[str] = []
    if r.get("status") != "done":
        return ["missing or not done"]
    if r.get("runaways") is None or int(r["runaways"]) > LIMIT_MAX_RUNAWAYS:
        errs.append(f"runaways={r.get('runaways')} > {LIMIT_MAX_RUNAWAYS}")
    if r.get("ledger_closes") is not True:
        errs.append("ledger_closes is not true")
    if r.get("program_checks") is not True:
        errs.append("program_checks is not true")
    if check_vram and (r.get("peak_vram_mib") is None or float(r["peak_vram_mib"]) > LIMIT_MAX_VRAM_MIB):
        errs.append(f"peak_vram_mib={r.get('peak_vram_mib')} > {LIMIT_MAX_VRAM_MIB}")
    return errs


def evaluate(part1_runs: dict[str, dict[str, Any]], part2_runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Pure pre-committed RULES.md verdict logic (unit-tested)."""
    failed_gates: list[str] = []

    # ---- Part 1 (2000-step A1 -> B1 -> A2 -> B2) ----
    p1_gates: dict[str, bool] = {}
    p1_health_errs: dict[str, list[str]] = {}
    for name in PART1_RUN_NAMES:
        r = part1_runs.get(name) or {"status": "missing"}
        errs = _health_ok(r, check_vram=True)
        p1_health_errs[name] = errs
        if errs:
            failed_gates.append(f"part1.{name}.health: {'; '.join(errs)}")

    p1_all_done = all((part1_runs.get(n) or {}).get("status") == "done" for n in PART1_RUN_NAMES)
    p1_summary: dict[str, Any] = {}
    stage_cmp: dict[str, Any] = {}

    if p1_all_done:
        a1, b1, a2, b2 = (part1_runs[n] for n in PART1_RUN_NAMES)
        mean_a_psps = 0.5 * (a1["particle_steps_per_s"] + a2["particle_steps_per_s"])
        mean_b_psps = 0.5 * (b1["particle_steps_per_s"] + b2["particle_steps_per_s"])
        noise_a_pct = 100.0 * abs(a2["particle_steps_per_s"] - a1["particle_steps_per_s"]) / mean_a_psps
        noise_b_pct = 100.0 * abs(b2["particle_steps_per_s"] - b1["particle_steps_per_s"]) / mean_b_psps
        speed_ratio = mean_b_psps / mean_a_psps
        delta_psps_pct = 100.0 * (speed_ratio - 1.0)

        mean_a_gpu_h = 0.5 * (a1["gpu_h_per_s"] + a2["gpu_h_per_s"])
        mean_b_gpu_h = 0.5 * (b1["gpu_h_per_s"] + b2["gpu_h_per_s"])
        mean_a_gross_gpu_h = 0.5 * (a1["gross_gpu_h_per_s"] + a2["gross_gpu_h_per_s"])
        mean_b_gross_gpu_h = 0.5 * (b1["gross_gpu_h_per_s"] + b2["gross_gpu_h_per_s"])

        mean_a_tq = 0.5 * (a1["torque_nm"] + a2["torque_nm"])
        mean_b_tq = 0.5 * (b1["torque_nm"] + b2["torque_nm"])
        delta_tq_b1_pct = 100.0 * (b1["torque_nm"] - mean_a_tq) / mean_a_tq
        delta_tq_b2_pct = 100.0 * (b2["torque_nm"] - mean_a_tq) / mean_a_tq
        delta_tq_mean_pct = 100.0 * (mean_b_tq - mean_a_tq) / mean_a_tq

        p1_gates = {
            "repeat_noise_A_le_2pct": noise_a_pct <= LIMIT_REPEAT_NOISE_PCT,
            "repeat_noise_B_le_2pct": noise_b_pct <= LIMIT_REPEAT_NOISE_PCT,
            "speed_ratio_ge_0_97": speed_ratio >= LIMIT_MIN_SPEED_RATIO,
            "north_star_gpu_h_le_1_15": mean_b_gpu_h <= LIMIT_MAX_GPU_H_PER_S,
            "torque_delta_le_2pct": (
                abs(delta_tq_b1_pct) <= LIMIT_TORQUE_DELTA_PCT
                and abs(delta_tq_b2_pct) <= LIMIT_TORQUE_DELTA_PCT
                and abs(delta_tq_mean_pct) <= LIMIT_TORQUE_DELTA_PCT
            ),
            "health_and_vram_all_ok": all(len(v) == 0 for v in p1_health_errs.values()),
        }
        if not p1_gates["repeat_noise_A_le_2pct"]:
            failed_gates.append(f"part1.repeat_noise_A={noise_a_pct:.3f}% > {LIMIT_REPEAT_NOISE_PCT}%")
        if not p1_gates["repeat_noise_B_le_2pct"]:
            failed_gates.append(f"part1.repeat_noise_B={noise_b_pct:.3f}% > {LIMIT_REPEAT_NOISE_PCT}%")
        if not p1_gates["speed_ratio_ge_0_97"]:
            failed_gates.append(f"part1.speed_ratio={speed_ratio:.4f} (Delta={delta_psps_pct:+.2f}%) < {LIMIT_MIN_SPEED_RATIO}")
        if not p1_gates["north_star_gpu_h_le_1_15"]:
            failed_gates.append(f"part1.mean_B_gpu_h_per_s={mean_b_gpu_h:.5f} > {LIMIT_MAX_GPU_H_PER_S}")
        if not p1_gates["torque_delta_le_2pct"]:
            failed_gates.append(f"part1.torque_delta_pct={delta_tq_mean_pct:+.4f}% exceeds +-2.0%")

        p1_summary = {
            "mean_A_psps": round(mean_a_psps, 1),
            "mean_B_psps": round(mean_b_psps, 1),
            "mean_A_m_psps": round(mean_a_psps / 1e6, 4),
            "mean_B_m_psps": round(mean_b_psps / 1e6, 4),
            "repeat_noise_A_pct": round(noise_a_pct, 3),
            "repeat_noise_B_pct": round(noise_b_pct, 3),
            "speed_ratio_B_over_A": round(speed_ratio, 5),
            "delta_psps_pct": round(delta_psps_pct, 3),
            "mean_A_gpu_h_per_s": round(mean_a_gpu_h, 5),
            "mean_B_gpu_h_per_s": round(mean_b_gpu_h, 5),
            "mean_A_gross_gpu_h_per_s": round(mean_a_gross_gpu_h, 5),
            "mean_B_gross_gpu_h_per_s": round(mean_b_gross_gpu_h, 5),
            "mean_A_torque_nm": round(mean_a_tq, 5),
            "mean_B_torque_nm": round(mean_b_tq, 5),
            "delta_torque_pct": round(delta_tq_mean_pct, 4),
            "max_peak_vram_mib": round(max(part1_runs[n]["peak_vram_mib"] for n in PART1_RUN_NAMES), 2),
        }

        # Per-stage CUDA event comparison (mean of A1,A2 vs mean of B1,B2)
        for st_name in KEY_STAGES:
            sa = [part1_runs[n]["stages"].get(st_name) for n in ("A1", "A2")]
            sb = [part1_runs[n]["stages"].get(st_name) for n in ("B1", "B2")]
            if all(sa) and all(sb):
                a_ms = 0.5 * (sa[0]["mean_ms_per_step"] + sa[1]["mean_ms_per_step"])
                b_ms = 0.5 * (sb[0]["mean_ms_per_step"] + sb[1]["mean_ms_per_step"])
                a_tot = 0.5 * (sa[0]["total_s"] + sa[1]["total_s"])
                b_tot = 0.5 * (sb[0]["total_s"] + sb[1]["total_s"])
                ratio = (b_ms / a_ms) if a_ms > 0 else None
                stage_cmp[st_name] = {
                    "A_mean_ms_per_step": round(a_ms, 5),
                    "B_mean_ms_per_step": round(b_ms, 5),
                    "delta_ms_per_step": round(b_ms - a_ms, 5),
                    "A_total_s": round(a_tot, 4),
                    "B_total_s": round(b_tot, 4),
                    "ratio_B_over_A": round(ratio, 4) if ratio is not None else None,
                }
        a_gsum = 0.5 * (a1["gpu_stage_sum_s"] + a2["gpu_stage_sum_s"])
        b_gsum = 0.5 * (b1["gpu_stage_sum_s"] + b2["gpu_stage_sum_s"])
        a_wall = 0.5 * (a1["wall_time_s"] + a2["wall_time_s"])
        b_wall = 0.5 * (b1["wall_time_s"] + b2["wall_time_s"])
        a_loop = 0.5 * (a1["loop_s"] + a2["loop_s"])
        b_loop = 0.5 * (b1["loop_s"] + b2["loop_s"])
        stage_cmp["gpu_stage_sum"] = {
            "A_total_s": round(a_gsum, 4),
            "B_total_s": round(b_gsum, 4),
            "delta_s": round(b_gsum - a_gsum, 4),
            "ratio_B_over_A": round(b_gsum / a_gsum, 4) if a_gsum > 0 else None,
        }
        stage_cmp["loop_s"] = {
            "A_total_s": round(a_loop, 4),
            "B_total_s": round(b_loop, 4),
            "delta_s": round(b_loop - a_loop, 4),
            "ratio_B_over_A": round(b_loop / a_loop, 4) if a_loop > 0 else None,
        }
        stage_cmp["wall_time_s"] = {
            "A_total_s": round(a_wall, 4),
            "B_total_s": round(b_wall, 4),
            "delta_s": round(b_wall - a_wall, 4),
            "ratio_B_over_A": round(b_wall / a_wall, 4) if a_wall > 0 else None,
        }
    else:
        p1_gates = {"all_runs_present": False}

    # ---- Part 2 (500-step A_500 -> B_500, PR #361 Stage 2 config) ----
    p2_gates: dict[str, bool] = {}
    p2_health_errs: dict[str, list[str]] = {}
    for name in PART2_RUN_NAMES:
        r = part2_runs.get(name) or {"status": "missing"}
        errs = _health_ok(r, check_vram=False)
        p2_health_errs[name] = errs
        if errs:
            failed_gates.append(f"part2.{name}.health: {'; '.join(errs)}")

    p2_all_done = all((part2_runs.get(n) or {}).get("status") == "done" for n in PART2_RUN_NAMES)
    p2_summary: dict[str, Any] = {}
    if p2_all_done:
        a5, b5 = part2_runs["A_500"], part2_runs["B_500"]
        speed_ratio_2 = b5["particle_steps_per_s"] / a5["particle_steps_per_s"]
        delta_psps_2_pct = 100.0 * (speed_ratio_2 - 1.0)
        delta_tq_2_pct = 100.0 * (b5["torque_nm"] - a5["torque_nm"]) / a5["torque_nm"]
        p2_gates = {
            "speed_ratio_ge_0_97": speed_ratio_2 >= LIMIT_MIN_SPEED_RATIO,
            "torque_delta_le_2pct": abs(delta_tq_2_pct) <= LIMIT_TORQUE_DELTA_PCT,
            "health_all_ok": all(len(v) == 0 for v in p2_health_errs.values()),
        }
        if not p2_gates["speed_ratio_ge_0_97"]:
            failed_gates.append(f"part2.speed_ratio={speed_ratio_2:.4f} (Delta={delta_psps_2_pct:+.2f}%) < {LIMIT_MIN_SPEED_RATIO}")
        if not p2_gates["torque_delta_le_2pct"]:
            failed_gates.append(f"part2.torque_delta_pct={delta_tq_2_pct:+.4f}% exceeds +-2.0%")
        p2_summary = {
            "A_500_psps": a5["particle_steps_per_s"],
            "B_500_psps": b5["particle_steps_per_s"],
            "A_500_m_psps": a5["m_psps"],
            "B_500_m_psps": b5["m_psps"],
            "speed_ratio_B_over_A": round(speed_ratio_2, 5),
            "delta_psps_pct": round(delta_psps_2_pct, 3),
            "A_500_torque_nm": a5["torque_nm"],
            "B_500_torque_nm": b5["torque_nm"],
            "delta_torque_pct": round(delta_tq_2_pct, 4),
            "A_500_gpu_stage_sum_s": a5["gpu_stage_sum_s"],
            "B_500_gpu_stage_sum_s": b5["gpu_stage_sum_s"],
            "A_500_wall_time_s": a5["wall_time_s"],
            "B_500_wall_time_s": b5["wall_time_s"],
        }
    else:
        p2_gates = {"all_runs_present": False}

    part1_passed = p1_all_done and all(p1_gates.values())
    part2_passed = p2_all_done and all(p2_gates.values())
    verdict = "pass_gravity_gate_speed" if (part1_passed and part2_passed) else "fail_gravity_gate_speed"

    return {
        "verdict": verdict,
        "part1_passed": part1_passed,
        "part2_passed": part2_passed,
        "part1_gates": p1_gates,
        "part2_gates": p2_gates,
        "part1_summary": p1_summary,
        "part2_summary": p2_summary,
        "part1_stage_comparison": stage_cmp,
        "failed_gates": failed_gates,
    }


def _fmt_tel(tel: dict[str, Any] | None) -> str:
    if not tel or not tel.get("before") or not tel.get("after"):
        return "-"
    b, a = tel["before"], tel["after"]
    return f"{b['clocks_sm_mhz']:.0f}->{a['clocks_sm_mhz']:.0f} MHz, {b['temperature_gpu_c']:.0f}->{a['temperature_gpu_c']:.0f}°C"


def format_table(
    eval_res: dict[str, Any],
    part1_runs: dict[str, dict[str, Any]],
    part2_runs: dict[str, dict[str, Any]],
) -> str:
    lines = [
        "# M1-118 `tank_h40` Gravity-Scaled Gate — Warm-Card Interleaved `mixed_2mm` Timing Table (R26/A105)",
        "",
        f"{NOTE}. Pre-committed rules: [RULES.md](RULES.md). Verdict: **`{eval_res['verdict']}`**.",
        "",
        "## Part 1 — Official Decision 0033 §2 2000-Step `mixed_2mm` (`listless_float4`, `wall_map_half`, `reorder_every=1000`)",
        "",
        "| run | config | steps | loop [s] | wall [s] | GPU sum [s] | M ps/s | GPU-h/s | VRAM [MiB] | torque [N m] | runaways | sm clock / temp (before->after) |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for name in PART1_RUN_NAMES:
        r = part1_runs.get(name, {})
        cfg = "locked_speed" if name.startswith("A") else "gravity_gate"
        if r.get("status") != "done":
            lines.append(f"| `{name}` | `{cfg}` | - | - | - | - | - | - | - | - | - | missing |")
            continue
        lines.append(
            f"| `{name}` | `{cfg}` | {r['steps']} | {r['loop_s']:.3f} | {r['wall_time_s']:.3f} | "
            f"{r['gpu_stage_sum_s']:.3f} | {r['m_psps']:.4f} | **{r['gpu_h_per_s']:.4f}** | "
            f"{r['peak_vram_mib']:.1f} | {r['torque_nm']:.5f} | {r['runaways']} | {_fmt_tel(r.get('telemetry'))} |"
        )
    s1 = eval_res.get("part1_summary") or {}
    if s1:
        lines.append("")
        lines.append(
            f"- **Part 1 Summary:** `mean(A) = {s1['mean_A_m_psps']:.4f} M ps/s` (`{s1['mean_A_gpu_h_per_s']:.4f} GPU-h/s`, "
            f"repeat noise `{s1['repeat_noise_A_pct']:.2f}%`), "
            f"`mean(B) = {s1['mean_B_m_psps']:.4f} M ps/s` (**`{s1['mean_B_gpu_h_per_s']:.4f} GPU-h/s`** <= `1.15`, "
            f"repeat noise `{s1['repeat_noise_B_pct']:.2f}%`), "
            f"**`Δpsps = {s1['delta_psps_pct']:+.2f}%`** (ratio `{s1['speed_ratio_B_over_A']:.4f} >= 0.97`), "
            f"`Δtorque = {s1['delta_torque_pct']:+.4f}%`."
        )

    lines += [
        "",
        "## Part 1 — Per-Stage CUDA Event Timings (`mean(A1, A2)` vs `mean(B1, B2)`)",
        "",
        "| stage | `locked_speed` [ms/step] | `gravity_gate` [ms/step] | Δ [ms/step] | `locked_speed` [s] | `gravity_gate` [s] | B / A |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    sc = eval_res.get("part1_stage_comparison") or {}
    for st in ("fluid_rates", "second_density_rate", "shift", "map_rates", "map_sums", "shift_projection", "map_guard", "density_reset", "integrate", "collector", "io"):
        q = sc.get(st)
        if not q:
            continue
        lines.append(
            f"| `{st}` | {q['A_mean_ms_per_step']:.4f} | {q['B_mean_ms_per_step']:.4f} | "
            f"{q['delta_ms_per_step']:+.4f} | {q['A_total_s']:.3f} | {q['B_total_s']:.3f} | "
            f"{q['ratio_B_over_A']:.4f}x |"
        )
    for tot_key, label in (("gpu_stage_sum", "**`gpu_stage_sum`**"), ("loop_s", "**`loop_s`**"), ("wall_time_s", "**`wall_time_s`**")):
        q = sc.get(tot_key)
        if q:
            lines.append(
                f"| {label} | - | - | - | {q['A_total_s']:.3f} | {q['B_total_s']:.3f} | **{q['ratio_B_over_A']:.4f}x** |"
            )

    lines += [
        "",
        "## Part 2 — Direct Apples-to-Apples 500-Step `mixed_2mm` (PR #361 Stage 2 Config: `wall_map_half=false`, no `reorder_every`)",
        "",
        "| run | config | steps | loop [s] | wall [s] | GPU sum [s] | M ps/s | VRAM [MiB] | torque [N m] | runaways | sm clock / temp (before->after) |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for name in PART2_RUN_NAMES:
        r = part2_runs.get(name, {})
        cfg = "locked_speed" if name.startswith("A") else "gravity_gate"
        if r.get("status") != "done":
            lines.append(f"| `{name}` | `{cfg}` | - | - | - | - | - | - | - | - | missing |")
            continue
        lines.append(
            f"| `{name}` | `{cfg}` | {r['steps']} | {r['loop_s']:.3f} | {r['wall_time_s']:.3f} | "
            f"{r['gpu_stage_sum_s']:.3f} | {r['m_psps']:.4f} | {r['peak_vram_mib']:.1f} | "
            f"{r['torque_nm']:.5f} | {r['runaways']} | {_fmt_tel(r.get('telemetry'))} |"
        )
    s2 = eval_res.get("part2_summary") or {}
    if s2:
        lines.append("")
        lines.append(
            f"- **Part 2 Summary:** `A_500 = {s2['A_500_m_psps']:.4f} M ps/s`, `B_500 = {s2['B_500_m_psps']:.4f} M ps/s`, "
            f"**`Δpsps = {s2['delta_psps_pct']:+.2f}%`** (ratio `{s2['speed_ratio_B_over_A']:.4f} >= 0.97`), "
            f"`Δtorque = {s2['delta_torque_pct']:+.4f}%`."
        )
    return "\n".join(lines) + "\n"


def _plot_mixed_slice(ax, run_dir: pathlib.Path, title: str, vmax_speed: float) -> Any:
    import matplotlib.patches as patches

    rec = json.loads((run_dir / "record.json").read_text())
    states = sorted(run_dir.glob("record.state_*.bin"))
    if not states:
        ax.text(0.5, 0.5, "No saved state", ha="center", va="center", transform=ax.transAxes)
        ax.set_title(title)
        return None
    header, fluid = judges.read_saved(states[-1])
    case = rec["case"]
    box = case["housing"]["size_m"]
    Lx, Ly, Lz = [float(v) * 1e3 for v in box]
    dp_mm = float(case["spacing_m"]) * 1e3
    z_mid = 0.5 * Lz
    x_mm = fluid[:, 0] * 1e3
    y_mm = fluid[:, 1] * 1e3
    z_mm = fluid[:, 2] * 1e3
    speed = np.sqrt(fluid[:, 3] ** 2 + fluid[:, 4] ** 2 + fluid[:, 5] ** 2)

    mask = np.abs(z_mm - z_mid) <= 2.0 * dp_mm
    # Draw housing outline
    ax.add_patch(patches.Rectangle((0.0, 0.0), Lx, Ly, fill=False, edgecolor="#444444", linewidth=1.2))
    # Draw disk body if present
    for b in case.get("bodies", []):
        geom = b.get("geometry") or {}
        if "cylinder" in geom:
            cyl = geom["cylinder"]
            rad = float(cyl["radius_m"]) * 1e3
            c = b.get("initial_pose", {}).get("position_m") or b.get("center_m") or [0.5 * box[0], 0.5 * box[1], 0.5 * box[2]]
            ax.add_patch(patches.Circle((float(c[0]) * 1e3, float(c[1]) * 1e3), rad, facecolor="#e2e1da", edgecolor="#52514e", linewidth=1.0, zorder=2))
        elif "disk" in geom:
            dk = geom["disk"]
            rad = float(dk["radius_m"]) * 1e3
            c = b.get("initial_pose", {}).get("position_m") or [0.5 * box[0], 0.5 * box[1], 0.5 * box[2]]
            ax.add_patch(patches.Circle((float(c[0]) * 1e3, float(c[1]) * 1e3), rad, facecolor="#e2e1da", edgecolor="#52514e", linewidth=1.0, zorder=2))

    sc = ax.scatter(
        x_mm[mask],
        y_mm[mask],
        c=speed[mask],
        s=1.8,
        cmap="viridis",
        vmin=0.0,
        vmax=vmax_speed,
        linewidths=0,
        rasterized=True,
        zorder=3,
    )
    ax.set_xlim(-2.0, Lx + 2.0)
    ax.set_ylim(-2.0, Ly + 2.0)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")
    t_s = float(header.get("time_s", 0.0))
    ax.set_title(f"{title}\n(t = {t_s:.4f} s, |z - z_mid| <= 2 dp, n = {int(mask.sum()):,})", fontsize=9.5, fontweight="bold")
    return sc


def render_slices(
    out: pathlib.Path,
    eval_res: dict[str, Any],
    part1_runs: dict[str, dict[str, Any]],
    png_path: pathlib.Path,
) -> str | None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "font.size": 9.0,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "#fcfcfb",
            "axes.facecolor": "#fcfcfb",
        }
    )

    fig, axes = plt.subplots(2, 2, figsize=(14.5, 10.5), dpi=140)
    fig.subplots_adjust(left=0.07, right=0.90, top=0.90, bottom=0.06, wspace=0.22, hspace=0.34)
    vmax_speed = 4.0

    sc_a = _plot_mixed_slice(axes[0, 0], out / "runs/A2", "Part 1 A2: locked_speed (2000 steps)", vmax_speed)
    sc_b = _plot_mixed_slice(axes[0, 1], out / "runs/B2", "Part 1 B2: gravity_gate (2000 steps)", vmax_speed)
    if sc_b is not None or sc_a is not None:
        cax = fig.add_axes([0.92, 0.56, 0.015, 0.31])
        cbar = fig.colorbar(sc_b or sc_a, cax=cax)
        cbar.set_label("speed |v| [m/s]")

    # Bottom-left: Per-stage CUDA event timings (total_s over 2000 steps, A vs B)
    ax_st = axes[1, 0]
    sc = eval_res.get("part1_stage_comparison") or {}
    stage_keys = [
        "fluid_rates",
        "second_density_rate",
        "shift",
        "map_rates",
        "map_sums",
        "shift_projection",
        "map_guard",
        "density_reset",
        "io",
        "gpu_stage_sum",
        "wall_time_s",
    ]
    present = [k for k in stage_keys if k in sc]
    y_pos = np.arange(len(present))
    a_vals = [sc[k]["A_total_s"] for k in present]
    b_vals = [sc[k]["B_total_s"] for k in present]
    h = 0.36
    ax_st.barh(y_pos + h / 2, a_vals, height=h, color="#257de0", label="locked_speed (A mean)")
    ax_st.barh(y_pos - h / 2, b_vals, height=h, color="#1f8a70", label="gravity_gate (B mean)")
    for i, k in enumerate(present):
        ratio = sc[k].get("ratio_B_over_A")
        if ratio is not None:
            ax_st.text(max(a_vals[i], b_vals[i]) + 0.5, y_pos[i], f"{ratio:.3f}x", va="center", fontsize=8.0)
    ax_st.set_yticks(y_pos)
    ax_st.set_yticklabels(present, fontsize=8.5)
    ax_st.invert_yaxis()
    ax_st.set_xlabel("Time over 2000-step window [s]")
    ax_st.set_title("Part 1 Stage Timings (CUDA events + wall_time_s)", fontsize=9.5, fontweight="bold")
    ax_st.legend(loc="center right", fontsize=8.0, framealpha=0.92)
    ax_st.set_xlim(0.0, max(a_vals + b_vals) * 1.18 if present else 1.0)

    # Bottom-right: Official Decision 0033 §2 GPU-h/s vs 1.15 North Star target
    ax_ns = axes[1, 1]
    s1 = eval_res.get("part1_summary") or {}
    if s1 and all((part1_runs.get(n) or {}).get("status") == "done" for n in PART1_RUN_NAMES):
        labels = ["A1", "A2", "mean(A)", "B1", "B2", "mean(B)"]
        vals = [
            part1_runs["A1"]["gpu_h_per_s"],
            part1_runs["A2"]["gpu_h_per_s"],
            s1["mean_A_gpu_h_per_s"],
            part1_runs["B1"]["gpu_h_per_s"],
            part1_runs["B2"]["gpu_h_per_s"],
            s1["mean_B_gpu_h_per_s"],
        ]
        colors = ["#6ba3e8", "#6ba3e8", "#257de0", "#5ab89e", "#5ab89e", "#1f8a70"]
        x_pos = np.arange(len(labels))
        bars = ax_ns.bar(x_pos, vals, color=colors, width=0.58)
        ax_ns.axhline(LIMIT_MAX_GPU_H_PER_S, color="#c0392b", linestyle="--", linewidth=1.6, label=f"Decision 0033 §3 target ({LIMIT_MAX_GPU_H_PER_S:.2f} GPU-h/s)")
        for bar, v in zip(bars, vals):
            ax_ns.text(bar.get_x() + bar.get_width() / 2, v + 0.02, f"{v:.4f}", ha="center", va="bottom", fontsize=8.0)
        ax_ns.set_xticks(x_pos)
        ax_ns.set_xticklabels(labels, fontsize=8.5)
        ax_ns.set_ylabel("GPU-h / simulated second")
        ax_ns.set_ylim(0.0, max(max(vals), LIMIT_MAX_GPU_H_PER_S) * 1.22)
        ax_ns.set_title(
            f"Official Decision 0033 §2 2000-Step Cost\n(Δpsps = {s1['delta_psps_pct']:+.2f}%, verdict: {eval_res['verdict']})",
            fontsize=9.5,
            fontweight="bold",
        )
        ax_ns.legend(loc="upper right", fontsize=8.0)

    fig.suptitle(
        "M1-118 tank_h40 Gravity-Scaled Gate: Warm-Card Interleaved mixed_2mm Verification (RTX A2000 12 GB)",
        fontsize=11.5,
        fontweight="bold",
        y=0.96,
    )
    fig.savefig(png_path, bbox_inches="tight")
    plt.close(fig)
    return str(png_path)


def judge_cmd(out: pathlib.Path, repo_out: pathlib.Path, do_slices: bool) -> int:
    state_elapsed_s = float(judges.order_test().state_head(BASE_2MM_STATE)[1]) if BASE_2MM_STATE.is_file() else 0.0
    part1_runs = {name: parse_run(out / "runs" / name, state_elapsed_s) for name in PART1_RUN_NAMES}
    part2_runs = {name: parse_run(out / "runs" / name, state_elapsed_s) for name in PART2_RUN_NAMES}
    eval_res = evaluate(part1_runs, part2_runs)

    raw_sha256: dict[str, str] = {}
    candidates_for_hash = [
        "particlesimulation",
        "cases/part1_A.json",
        "cases/part1_B.json",
        "cases/part2_A.json",
        "cases/part2_B.json",
    ]
    for name in (*PART1_RUN_NAMES, *PART2_RUN_NAMES):
        candidates_for_hash.append(f"runs/{name}/record.json")
        candidates_for_hash.append(f"runs/{name}/telemetry.json")
    for rel in sorted(candidates_for_hash):
        p = out / rel
        if p.is_file():
            raw_sha256[rel] = sha256_file(p)

    lease_file = out / "lease.json"
    lease_info = json.loads(lease_file.read_text()) if lease_file.is_file() else None

    result: dict[str, Any] = {
        "note": NOTE,
        "rules": "validation/runs/M1-118/tank_h40_speed_check/RULES.md",
        "raw_dir": "/work/particlesimulation-data/validation/runs/M1-118/tank_h40_speed_check/run1",
        "verdict": eval_res["verdict"],
        "part1_passed": eval_res["part1_passed"],
        "part2_passed": eval_res["part2_passed"],
        "lease": lease_info,
        "part1_gates": eval_res["part1_gates"],
        "part2_gates": eval_res["part2_gates"],
        "part1_summary": eval_res["part1_summary"],
        "part2_summary": eval_res["part2_summary"],
        "part1_stage_comparison": eval_res["part1_stage_comparison"],
        "failed_gates": eval_res["failed_gates"],
        "part1_runs": part1_runs,
        "part2_runs": part2_runs,
        "raw_sha256": raw_sha256,
    }

    repo_out.mkdir(parents=True, exist_ok=True)
    png_path = repo_out / "slices_tank_h40_speed_check.png"
    if do_slices:
        render_slices(out, eval_res, part1_runs, png_path)
    result["slices_png"] = "slices_tank_h40_speed_check.png" if png_path.is_file() else None

    table_md = format_table(eval_res, part1_runs, part2_runs)
    res_json = json.dumps(result, indent=2) + "\n"
    (repo_out / "result.json").write_text(res_json)
    (repo_out / "table.md").write_text(table_md)
    if repo_out != out:
        (out / "result.json").write_text(res_json)
        (out / "table.md").write_text(table_md)

    print(f"Verdict: {eval_res['verdict']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("out", type=pathlib.Path)
    p_judge = sub.add_parser("judge")
    p_judge.add_argument("out", type=pathlib.Path)
    p_judge.add_argument("--repo-out", type=pathlib.Path, required=True)
    p_judge.add_argument("--render-slices", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "prepare":
        prepare(args.out.resolve())
        return 0
    return judge_cmd(args.out.resolve(), args.repo_out.resolve(), args.render_slices)


if __name__ == "__main__":
    sys.exit(main())
