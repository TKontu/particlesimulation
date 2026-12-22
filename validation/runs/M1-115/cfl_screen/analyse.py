#!/usr/bin/env python3
"""M1-115 Time-Step Sprint Lane 1: Zero-Solver-Edit cfl in {0.34, 0.41, 0.50} Screen (R26/A109).

LLM-built (R26/A109), not expert-reviewed. Deterministic outputs (byte-identical result.json,
table.md, SUMMARY.md across consecutive runs; zero absolute worktree paths).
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
JET_CAUSE_SCRIPT = ROOT / "validation/runs/M1-118/jet_pressure_cause/analyse.py"
BASE_2MM_STATE = pathlib.Path("/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin")
BASE_2MM_STATE_SHA256 = "d003dc9194e174e4f708683b40df479da46f65c2f9f020ffdba92bf3918b789a"
CANONICAL_RAW_DIR = "/work/particlesimulation-data/validation/runs/M1-115/cfl_screen/run1"
SLICE_FILENAME = "slices_cfl_screen.png"
NOTE = "LLM-built (R26/A109), not expert-reviewed"

sys.path[:0] = [str(SMALL_SET_DIR)]
import judges  # type: ignore  # noqa: E402
import run as small_run  # type: ignore  # noqa: E402

CFL_BASELINE = 0.25
CFL_CANDIDATES: tuple[float, ...] = (0.34, 0.41, 0.50)
CFL_ALL: tuple[float, ...] = (CFL_BASELINE, *CFL_CANDIDATES)
CFL_TAGS: dict[float, str] = {
    0.25: "cfl_025",
    0.34: "cfl_034",
    0.41: "cfl_041",
    0.50: "cfl_050",
}
TAG_TO_CFL: dict[str, float] = {v: k for k, v in CFL_TAGS.items()}

LOCKED_SPEED_COMMON: dict[str, Any] = {
    "listless_float4": True,
    "wall_map_half": True,
    "wall_map_reach_test": True,
    "shift_single_precision": True,
}
LOCKED_SPEED_SCENE: dict[str, Any] = {
    **LOCKED_SPEED_COMMON,
    "reorder_every": 1000,
}

GRAVITY_GATE_OPTS: dict[str, Any] = {
    "wall_map_corner_convex_only": True,
    "riemann_dissipation_min_beta": 0.50,
    "riemann_dissipation_gravity_cut": 0.018,
    "riemann_dissipation_froude_scale": 40.0,
}

# Pre-committed limits from RULES.md (never loosened)
SPLASH_SCATTER_LIMIT_PA = 124.0
SPLASH_TORQUE_DELTA_PCT = 5.0
SPLASH_PUT_BACK_LIMIT_PCT = 0.161
SPLASH_BATH_SPREAD_LIMIT_PCT = 0.5
RING_DRAG_BAND = (0.75, 1.25)
RING_DRAG_DELTA_PCT = 2.0
RING_DEEPEST_LIMIT_DP = 0.5
JET_CLUMPS_LIMIT_PCT = 5.0
JET_BEHIND_LIMIT = 4
JET_FORCE_DELTA_PCT = 2.0
BLOB_CENTRE_LIMIT_DP = 0.10
BLOB_WORST_PLACE_LIMIT_DP = 1.685
REST_EDGES_SCATTER_LIMIT_PA = 100.0
TANK_FASTEST_LIMIT_MM_S = 9.9
TANK_PRESSURE_LIMIT_PCT = 2.0
TANK_PARTICLES = 16_000
FALL_FOLDED_LIMIT_PP = 3.0
FALL_CLUMPS_LIMIT_PCT = 5.0
FALL_DEEPEST_LIMIT_DP = 0.5

STAGE2_END_TIME_S = 3.0136
STAGE2_LIMIT_TORQUE_DELTA_PCT = 2.0
STAGE2_LIMIT_REPEAT_NOISE_PCT = 2.0
STAGE2_LIMIT_MAX_VRAM_MIB = 1200.0
STAGE2_LIMIT_MAX_RUNAWAYS = 1
TARGET_GPU_H_PER_S = 0.550
MIN_SPEEDUP_NEEDS_LEVER2 = 1.25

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


def jet_cfl_for_target(cfl_target: float) -> float:
    """Scale jet_032 cfl by (1.2/1.1) to match cases.json own_options.cfl = 0.2727272727272727 at 0.25."""
    return (1.2 / 1.1) * cfl_target


def const_ms_reset_interval(cfl_target: float) -> int:
    """Constant-ms density reset cadence fallback (NOTES.md §2): round(25 / cfl)."""
    return int(round(25.0 / cfl_target))


def base_2mm_dt_and_step(cfl_target: float) -> tuple[float, int, int]:
    """Return (dt_s, start_step, expected_run_steps) for base_2mm at cfl_target over --end-time 3.0136."""
    dt_s = cfl_target * (1.5 * 0.002) / (1.1 * 100.0)
    if abs(cfl_target - 0.25) < 1e-12:
        start_step = 439999
    else:
        start_step = int(math.floor(3.0 / dt_s))
    end_step = int(math.ceil(STAGE2_END_TIME_S / dt_s - 1e-6))
    return dt_s, start_step, end_step - start_step


def _replace_json_scalar_field(buf: bytes, key: str, value_json: bytes, skip_span: tuple[int, int]) -> bytes:
    """Replace a top-level JSON scalar field in `buf` outside `skip_span` (the `case` object)."""
    pattern = re.compile(rf'"{re.escape(key)}":(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)'.encode("utf-8"))
    matches = [m for m in pattern.finditer(buf) if not (skip_span[0] <= m.start() < skip_span[1])]
    if len(matches) != 1:
        raise ValueError(f"expected 1 top-level match for {key!r}, found {len(matches)}")
    m = matches[0]
    return buf[: m.start(1)] + value_json + buf[m.end(1) :]


def patch_state_header(raw: bytes, wcsph_extra: dict[str, Any], cfl_target: float | None = None) -> bytes:
    """Patch PSSTATE v2 header `wcsph` keys and (when cfl_target != 0.25) dt_bits/step/time_s/steps.

    Preserves every particle array byte-for-byte, updates case_fnv1a64 and the trailing FNV-1a 64-bit checksum.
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

    extra = dict(wcsph_extra)
    if cfl_target is not None:
        extra["cfl"] = cfl_target

    existing_keys = list(header_obj["case"]["wcsph"].keys())
    new_w_inner = w_inner
    dec = json.JSONDecoder()
    for k, v in sorted(extra.items()):
        if k in ("wall_map_reach_test", "reorder_every"):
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

    # When cfl_target != 0.25, also patch dt_bits, step, time_s, steps in the top-level header (outside case).
    if cfl_target is not None and abs(cfl_target - CFL_BASELINE) > 1e-12:
        case_obj = header_obj["case"]
        spacing_m = float(case_obj.get("spacing_m", 0.002))
        sound_speed = float(case_obj.get("sound_speed_m_s", 100.0))
        h_ratio = float(case_obj["wcsph"].get("h_ratio", 1.5))
        dt_new = cfl_target * (h_ratio * spacing_m) / (1.1 * sound_speed)
        dt_bits_new = struct.unpack("<Q", struct.pack("<d", dt_new))[0]
        step_new = int(math.floor(3.0 / dt_new))
        time_s_new = step_new * dt_new
        steps_new = step_new + 1

        # Re-locate case span after hash replacement
        c_at = new_head.index(b'"case":') + 7
        c_span = (c_at, c_at + len(new_case))
        # Also exclude the resumes array so we only touch top-level step/time_s
        r_idx = new_head.find(b'"resumes":[')
        resumes_tail = new_head[r_idx:] if r_idx != -1 else b""
        prefix = new_head[:r_idx] if r_idx != -1 else new_head
        for fkey, fval in (
            ("dt_bits", str(dt_bits_new).encode("ascii")),
            ("step", str(step_new).encode("ascii")),
            ("time_s", json.dumps(time_s_new).encode("ascii")),
            ("steps", str(steps_new).encode("ascii")),
        ):
            c_at = prefix.index(b'"case":') + 7
            prefix = _replace_json_scalar_field(prefix, fkey, fval, (c_at, c_at + len(new_case)))
        new_head = prefix + resumes_tail

    body = raw[:12] + struct.pack("<Q", len(new_head)) + new_head + rest
    return body + struct.pack("<Q", fnv1a64(body))


def prepare_stage1(out: pathlib.Path) -> None:
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    base = build_base_cases(["splash_4mm", "ring_2mm", "jet_032", "blob_flight", "rest_edges_4mm", "tank_h40", "fall_4mm"])

    for cfl in CFL_ALL:
        tag = CFL_TAGS[cfl]

        # 1. splash_4mm (scene, locked_speed)
        c = copy.deepcopy(base["splash_4mm"])
        c["scene"]["wcsph"].update({**LOCKED_SPEED_SCENE, "cfl": cfl})
        (cases_dir / f"{tag}_splash_4mm.json").write_text(json.dumps(c, indent=1) + "\n")

        # 2. ring_2mm (couette, locked_speed without reorder_every)
        c = copy.deepcopy(base["ring_2mm"])
        c["couette"]["wcsph"].update({**LOCKED_SPEED_COMMON, "cfl": cfl})
        (cases_dir / f"{tag}_ring_2mm.json").write_text(json.dumps(c, indent=1) + "\n")

        # 3. jet_032 (dam_break, locked_speed, cfl scaled by 1.2/1.1)
        c = copy.deepcopy(base["jet_032"])
        c["dam_break"]["wcsph"].update({**LOCKED_SPEED_COMMON, "cfl": jet_cfl_for_target(cfl)})
        (cases_dir / f"{tag}_jet_032.json").write_text(json.dumps(c, indent=1) + "\n")

        # 4. blob_flight (dam_break, locked_speed)
        c = copy.deepcopy(base["blob_flight"])
        c["dam_break"]["wcsph"].update({**LOCKED_SPEED_COMMON, "cfl": cfl})
        (cases_dir / f"{tag}_blob_flight.json").write_text(json.dumps(c, indent=1) + "\n")

        # 5. rest_edges_4mm (scene without circulation, locked_speed without reorder_every + gravity_gate)
        c = copy.deepcopy(base["rest_edges_4mm"])
        c["scene"]["wcsph"].update({**LOCKED_SPEED_COMMON, **GRAVITY_GATE_OPTS, "cfl": cfl})
        (cases_dir / f"{tag}_rest_edges_4mm.json").write_text(json.dumps(c, indent=1) + "\n")

        # 5b. rest_edges_4mm constant-ms reset fallback (only run if triggered)
        if cfl > CFL_BASELINE:
            c_fb = copy.deepcopy(base["rest_edges_4mm"])
            c_fb["scene"]["wcsph"].update(
                {
                    **LOCKED_SPEED_COMMON,
                    **GRAVITY_GATE_OPTS,
                    "cfl": cfl,
                    "density_reset_interval_steps": const_ms_reset_interval(cfl),
                }
            )
            (cases_dir / f"{tag}_rest_edges_4mm_const_reset.json").write_text(json.dumps(c_fb, indent=1) + "\n")

        # 6. tank_h40 (wcsph, locked_speed + gravity_gate)
        c = copy.deepcopy(base["tank_h40"])
        c["wcsph"].update({**LOCKED_SPEED_COMMON, **GRAVITY_GATE_OPTS, "cfl": cfl})
        (cases_dir / f"{tag}_tank_h40.json").write_text(json.dumps(c, indent=1) + "\n")

        # 7. fall_4mm (dam_break, locked_speed; run for Stage 1 passing candidates)
        if cfl > CFL_BASELINE:
            c = copy.deepcopy(base["fall_4mm"])
            c["dam_break"]["wcsph"].update({**LOCKED_SPEED_COMMON, "cfl": cfl})
            (cases_dir / f"{tag}_fall_4mm.json").write_text(json.dumps(c, indent=1) + "\n")


def prepare_stage2(out: pathlib.Path, cfl_list: list[float], gg_cfl: float) -> None:
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    base = build_base_cases(["mixed_2mm"])["mixed_2mm"]

    if not BASE_2MM_STATE.is_file():
        raise FileNotFoundError(f"missing base state {BASE_2MM_STATE}")
    got_sha = sha256_file(BASE_2MM_STATE)
    if got_sha != BASE_2MM_STATE_SHA256:
        raise ValueError(f"base_2mm_3s.bin SHA-256 mismatch: {got_sha} != {BASE_2MM_STATE_SHA256}")
    raw = BASE_2MM_STATE.read_bytes()

    state_opts_locked = {"wall_map_half": True, "shift_single_precision": True, "listless_float4": True}
    state_opts_gg = {**state_opts_locked, **GRAVITY_GATE_OPTS}

    for cfl in cfl_list:
        tag = CFL_TAGS[cfl]
        c = copy.deepcopy(base)
        c["scene"]["wcsph"].update({**LOCKED_SPEED_SCENE, "cfl": cfl})
        (cases_dir / f"s2_{tag}_locked.json").write_text(json.dumps(c, indent=1) + "\n")
        (cases_dir / f"base_2mm_3s_{tag}_locked.bin").write_bytes(
            patch_state_header(raw, state_opts_locked, cfl_target=cfl)
        )

    # Winning cfl* (or diagnostic 0.34) with locked_speed + gravity_gate
    gg_tag = CFL_TAGS[gg_cfl]
    c_gg = copy.deepcopy(base)
    c_gg["scene"]["wcsph"].update({**LOCKED_SPEED_SCENE, **GRAVITY_GATE_OPTS, "cfl": gg_cfl})
    (cases_dir / f"s2_{gg_tag}_gg.json").write_text(json.dumps(c_gg, indent=1) + "\n")
    (cases_dir / f"base_2mm_3s_{gg_tag}_gg.bin").write_bytes(
        patch_state_header(raw, state_opts_gg, cfl_target=gg_cfl)
    )

    meta = {
        "cfl_list": cfl_list,
        "gg_cfl": gg_cfl,
        "gg_tag": gg_tag,
        "base_state_sha256": got_sha,
    }
    (cases_dir / "stage2_meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")


def run_scene_cmd(prog: pathlib.Path, case_json: pathlib.Path, run_dir: pathlib.Path, save_every: float | None) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    states_dir = run_dir / "states"
    states_dir.mkdir(exist_ok=True)
    cmd = [str(prog), "run", str(case_json), "--out", str(run_dir / "record.json")]
    if save_every is not None:
        cmd += ["--save-every", str(save_every)]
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


def _load_record(run_dir: pathlib.Path) -> dict[str, Any] | None:
    p = run_dir / "record.json"
    if not p.is_file():
        return None
    return json.loads(p.read_text())


def _scene_figures(s: dict[str, Any], case_name: str, run_dir: pathlib.Path, rec: dict[str, Any]) -> dict[str, Any]:
    """Run small_set judges on a scene run directory with states/ subdirectory."""
    states = sorted((run_dir / "states").glob("*.bin"))
    with tempfile.TemporaryDirectory() as td:
        watch = pathlib.Path(td) / "watch"
        judges.bridge(rec, states, watch)
        fn = getattr(judges, s["cases"][case_name]["judge"])
        figs = fn(rec, watch, s["cases"][case_name])
    figs["program_checks"] = rec["scene"].get("acceptance", {}).get("pass") is True
    return figs


def evaluate_splash(s: dict[str, Any], run_dir: pathlib.Path, base_torque: float | None) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    try:
        sc = rec["scene"]
        steps_expected = int(sc["steps"])
        steps_done = int(sc.get("steps_done", steps_expected))
        stopped = sc.get("stopped")
        steps_ok = steps_done == steps_expected and stopped is None
        m = _scene_figures(s, "splash_4mm", run_dir, rec)
        tq = float(m["torque_nm"])
        if base_torque is not None and base_torque > 0:
            tq_delta_pct = 100.0 * (tq - base_torque) / base_torque
            tq_rel_ok = abs(tq_delta_pct) <= SPLASH_TORQUE_DELTA_PCT
        else:
            tq_delta_pct = 0.0
            tq_rel_ok = True
        checks = {
            "steps_complete": steps_ok,
            "sump_scatter_pa": m["sump_scatter_pa"] is not None and float(m["sump_scatter_pa"]) < SPLASH_SCATTER_LIMIT_PA,
            "runaways": int(m["runaways"]) == 0,
            "torque_band": 0.1 <= tq <= 0.2,
            "torque_within_5pct_base": tq_rel_ok,
            "late_bath_spread_pct": m["late_bath_spread_pct"] is not None and float(m["late_bath_spread_pct"]) < SPLASH_BATH_SPREAD_LIMIT_PCT,
            "put_back_pct": float(m["put_back_pct"]) <= SPLASH_PUT_BACK_LIMIT_PCT,
            "ledger_closes": bool(m["ledger_closes"]),
            "program_checks": bool(m["program_checks"]),
        }
        return {
            "status": "done",
            "passed": all(checks.values()),
            "checks": checks,
            "checks_passed": sum(1 for v in checks.values() if v),
            "checks_total": len(checks),
            "steps_done": steps_done,
            "steps_expected": steps_expected,
            "dt_s": float(sc["dt_s"]),
            "torque_nm": round(tq, 6),
            "torque_delta_pct": round(tq_delta_pct, 4),
            "sump_scatter_pa": round(float(m["sump_scatter_pa"]), 4) if m["sump_scatter_pa"] is not None else None,
            "put_back_pct": round(float(m["put_back_pct"]), 5),
            "late_bath_spread_pct": round(float(m["late_bath_spread_pct"]), 5) if m["late_bath_spread_pct"] is not None else None,
            "runaways": int(m["runaways"]),
            "ledger_closes": bool(m["ledger_closes"]),
            "program_checks": bool(m["program_checks"]),
            "wall_time_s": round(float(sc["performance"].get("wall_time_s", rec.get("elapsed_wall_time_s", 0.0))), 3),
        }
    except Exception as exc:
        return {"status": "error", "passed": False, "error": str(exc)}


def evaluate_ring(s: dict[str, Any], run_dir: pathlib.Path, base_drag: float | None) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    try:
        c = rec["couette"]
        steps_done = int(c["steps"])
        steps_expected = int(c["derived"]["steps"])
        steps_ok = steps_done == steps_expected
        m = judges.ring(run_dir / "record.json", s["cases"]["ring_2mm"])
        drag = float(m["drag_D_14ms"])
        if base_drag is not None and base_drag > 0:
            drag_delta_pct = 100.0 * (drag - base_drag) / base_drag
            drag_rel_ok = abs(drag_delta_pct) <= RING_DRAG_DELTA_PCT
        else:
            drag_delta_pct = 0.0
            drag_rel_ok = True
        guard_uses = int(c.get("wall_map_guard", {}).get("uses", 0))
        deepest = float(m["deepest_oil_in_wall_spacings"])
        checks = {
            "steps_complete": steps_ok,
            "drag_band": RING_DRAG_BAND[0] <= drag <= RING_DRAG_BAND[1],
            "drag_within_2pct_base": drag_rel_ok,
            "deepest": deepest <= RING_DEEPEST_LIMIT_DP,
            "oil_inside_gap": bool(m["oil_inside_gap"]),
            "guard_zero": guard_uses == 0,
        }
        return {
            "status": "done",
            "passed": all(checks.values()),
            "checks": checks,
            "steps_done": steps_done,
            "steps_expected": steps_expected,
            "dt_s": float(c["derived"]["dt_s"]),
            "drag_D_14ms": round(drag, 6),
            "drag_delta_pct": round(drag_delta_pct, 4),
            "deepest_oil_in_wall_spacings": round(deepest, 6),
            "oil_inside_gap": bool(m["oil_inside_gap"]),
            "guard_uses": guard_uses,
        }
    except Exception as exc:
        return {"status": "error", "passed": False, "error": str(exc)}


def evaluate_jet(
    s: dict[str, Any],
    run_dir: pathlib.Path,
    base_clamped: float | None,
    base_signed: float | None,
) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    try:
        db = rec["dam_break"]
        steps_done = int(db["steps"])
        steps_expected = int(db["derived"]["steps"])
        steps_ok = steps_done == steps_expected
        jc = load_jet_cause()
        probes_csv = run_dir / "record_probes.csv"
        wall_probes = [f"w{k}" for k in range(-40, 40)]
        t, p_mat = jc.load_probes_csv(probes_csv, wall_probes)
        w = (t >= 0.15) & (t <= 0.30)
        f_signed = (p_mat[w].sum(axis=1) * 0.01) / 781.648
        f_clamped = (np.maximum(p_mat[w], 0.0).sum(axis=1) * 0.01) / 781.648
        clamped_mean = float(np.mean(f_clamped))
        signed_mean = float(np.mean(f_signed))
        if base_clamped is not None and base_clamped > 0:
            clamped_delta_pct = 100.0 * (clamped_mean - base_clamped) / base_clamped
            clamped_ok = abs(clamped_delta_pct) <= JET_FORCE_DELTA_PCT
        else:
            clamped_delta_pct = 0.0
            clamped_ok = True
        if base_signed is not None and base_signed > 0:
            signed_delta_pct = 100.0 * (signed_mean - base_signed) / base_signed
            signed_ok = abs(signed_delta_pct) <= JET_FORCE_DELTA_PCT
        else:
            signed_delta_pct = 0.0
            signed_ok = True
        guard_uses = int(db.get("wall_map_guard", {}).get("uses", 0))
        judge_error = None
        try:
            m_judge = judges.jet(run_dir / "record.json", s["cases"]["jet_032"])
            clumps = float(m_judge["clumps_pct"])
            behind = int(m_judge["most_behind_plate_at_a_saved_time"])
            level_ok = True
        except Exception as jexc:
            judge_error = str(jexc)
            # Extract clumps and behind from judges.jet error message if available
            m_b = re.search(r"seen:\s*(\d+)\s+particles behind", judge_error)
            m_c = re.search(r"clumps\s+([0-9.eE+-]+)\s*%", judge_error)
            behind = int(m_b.group(1)) if m_b else -1
            clumps = float(m_c.group(1)) if m_c else float("nan")
            level_ok = False
        checks = {
            "steps_complete": steps_ok,
            "jet_level": level_ok,
            "clumps_pct": math.isfinite(clumps) and clumps < JET_CLUMPS_LIMIT_PCT,
            "most_behind_plate": behind >= 0 and behind <= JET_BEHIND_LIMIT,
            "clamped_within_2pct_base": clamped_ok,
            "signed_within_2pct_base": signed_ok,
        }
        return {
            "status": "done",
            "passed": all(checks.values()),
            "checks": checks,
            "judge_error": judge_error,
            "steps_done": steps_done,
            "steps_expected": steps_expected,
            "dt_s": float(db["derived"]["dt_s"]),
            "clamped_force": round(clamped_mean, 6),
            "clamped_delta_pct": round(clamped_delta_pct, 4),
            "signed_force": round(signed_mean, 6),
            "signed_delta_pct": round(signed_delta_pct, 4),
            "clumps_pct": round(clumps, 4) if math.isfinite(clumps) else None,
            "most_behind_plate": behind,
            "guard_uses": guard_uses,
        }
    except Exception as exc:
        return {"status": "error", "passed": False, "error": str(exc)}


def evaluate_blob(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    try:
        db = rec["dam_break"]
        steps_done = int(db["steps"])
        steps_expected = int(db["derived"]["steps"])
        steps_ok = steps_done == steps_expected
        m = judges.flight(run_dir / "record.json", s["cases"]["blob_flight"])
        centre = float(m["centre_off_parabola_spacings"])
        worst = float(m["worst_place_off_spacings"])
        checks = {
            "steps_complete": steps_ok,
            "centre_off": centre <= BLOB_CENTRE_LIMIT_DP,
            "worst_place_off": worst <= BLOB_WORST_PLACE_LIMIT_DP,
        }
        return {
            "status": "done",
            "passed": all(checks.values()),
            "checks": checks,
            "steps_done": steps_done,
            "steps_expected": steps_expected,
            "dt_s": float(db["derived"]["dt_s"]),
            "centre_off_parabola_spacings": round(centre, 6),
            "worst_place_off_spacings": round(worst, 6),
        }
    except Exception as exc:
        return {"status": "error", "passed": False, "error": str(exc)}


def evaluate_rest_edges(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    try:
        sc = rec["scene"]
        steps_expected = int(sc["steps"])
        steps_done = int(sc.get("steps_done", steps_expected))
        stopped = sc.get("stopped")
        steps_ok = steps_done == steps_expected and stopped is None
        m = _scene_figures(s, "rest_edges_4mm", run_dir, rec)
        scatter = float(m["sump_scatter_pa"])
        h_guard = int(m["housing_guard_uses"])
        b_guard = int(m["box_guard_uses"])
        prog_ok = bool(m["program_checks"])
        checks = {
            "steps_complete": steps_ok,
            "sump_scatter_pa": scatter < REST_EDGES_SCATTER_LIMIT_PA,
            "housing_guard_zero": h_guard == 0,
            "box_guard_zero": b_guard == 0,
            "program_checks": prog_ok,
        }
        return {
            "status": "done",
            "passed": all(checks.values()),
            "checks": checks,
            "steps_done": steps_done,
            "steps_expected": steps_expected,
            "dt_s": float(sc["dt_s"]),
            "sump_scatter_pa": round(scatter, 4),
            "housing_guard_uses": h_guard,
            "box_guard_uses": b_guard,
            "program_checks": prog_ok,
            "reset_interval_steps": int(rec["case"]["wcsph"]["density_reset_interval_steps"]),
        }
    except Exception as exc:
        return {"status": "error", "passed": False, "error": str(exc)}


def evaluate_tank_order(run_dir: pathlib.Path) -> dict[str, Any]:
    res_path = run_dir / "result.json"
    if not res_path.is_file():
        return {"status": "missing", "passed": False}
    try:
        r = json.loads(res_path.read_text())
        steps_expected = int(r["steps"])
        steps_done = int(r["steps_done"])
        stopped = r.get("stopped")
        steps_ok = steps_done == steps_expected and stopped is None
        fastest = 1000.0 * float(r["fastest_at_end_m_s"])
        p_samples = r.get("pressure_samples") or []
        p_err = 100.0 * max(abs(float(x["relative_error"])) for x in p_samples) if p_samples else float("nan")
        particles = int(r.get("particles", TANK_PARTICLES))
        inside = int(r["inside_tank"])
        guard = int((r.get("wall_map_guard") or {}).get("uses", 0))
        checks = {
            "steps_complete": steps_ok,
            "fastest_limit": fastest <= TANK_FASTEST_LIMIT_MM_S,
            "pressure_error": math.isfinite(p_err) and p_err <= TANK_PRESSURE_LIMIT_PCT,
            "none_lost": inside == particles,
            "guard_zero": guard == 0,
        }
        return {
            "status": "done",
            "passed": all(checks.values()),
            "checks": checks,
            "order_seed": int(r.get("order_seed", 0)),
            "steps_done": steps_done,
            "steps_expected": steps_expected,
            "end_fastest_mm_s": round(fastest, 4),
            "max_pressure_error_pct": round(p_err, 4),
            "particles": particles,
            "inside_tank": inside,
            "guard_uses": guard,
        }
    except Exception as exc:
        return {"status": "error", "passed": False, "error": str(exc)}


def evaluate_fall(s: dict[str, Any], run_dir: pathlib.Path) -> dict[str, Any]:
    rec = _load_record(run_dir)
    if rec is None:
        return {"status": "missing", "passed": False}
    try:
        db = rec["dam_break"]
        steps_done = int(db["steps"])
        steps_expected = int(db["derived"]["steps"])
        steps_ok = steps_done == steps_expected
        m = judges.fall(run_dir / "record.json", s["cases"]["fall_4mm"])
        folded = float(m["folded_excess_points"])
        clumps = float(m["clumps_pct"])
        deepest = float(m["deepest_oil_in_wall_spacings"])
        checks = {
            "steps_complete": steps_ok,
            "folded_excess_points": folded < FALL_FOLDED_LIMIT_PP,
            "clumps_pct": clumps < FALL_CLUMPS_LIMIT_PCT,
            "deepest": deepest <= FALL_DEEPEST_LIMIT_DP,
        }
        return {
            "status": "done",
            "passed": all(checks.values()),
            "checks": checks,
            "steps_done": steps_done,
            "steps_expected": steps_expected,
            "dt_s": float(db["derived"]["dt_s"]),
            "folded_excess_points": round(folded, 4),
            "clumps_pct": round(clumps, 4),
            "deepest_oil_in_wall_spacings": round(deepest, 6),
        }
    except Exception as exc:
        return {"status": "error", "passed": False, "error": str(exc)}


def evaluate_stage1_cfl(
    s: dict[str, Any],
    out: pathlib.Path,
    cfl: float,
    baseline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    tag = CFL_TAGS[cfl]
    cdir = out / f"stage1/{tag}"
    base_tq = baseline["cases"]["splash_4mm"].get("torque_nm") if baseline else None
    base_drag = baseline["cases"]["ring_2mm"].get("drag_D_14ms") if baseline else None
    base_clamped = baseline["cases"]["jet_032"].get("clamped_force") if baseline else None
    base_signed = baseline["cases"]["jet_032"].get("signed_force") if baseline else None

    splash = evaluate_splash(s, cdir / "splash_4mm", base_tq)
    ring = evaluate_ring(s, cdir / "ring_2mm", base_drag)
    jet = evaluate_jet(s, cdir / "jet_032", base_clamped, base_signed)
    blob = evaluate_blob(s, cdir / "blob_flight")
    rest_edges = evaluate_rest_edges(s, cdir / "rest_edges_4mm")
    tank_orders = [evaluate_tank_order(cdir / f"tank_h40_order_{k}") for k in (0, 1)]
    tank_passed = all(o["passed"] for o in tank_orders)
    tank = {
        "status": "done" if all(o.get("status") == "done" for o in tank_orders) else "incomplete",
        "passed": tank_passed,
        "orders": tank_orders,
    }

    rest_edges_fb = None
    if (cdir / "rest_edges_4mm_const_reset/record.json").is_file():
        rest_edges_fb = evaluate_rest_edges(s, cdir / "rest_edges_4mm_const_reset")

    fall = None
    if (cdir / "fall_4mm/record.json").is_file():
        fall = evaluate_fall(s, cdir / "fall_4mm")

    core_cases = {
        "splash_4mm": splash,
        "ring_2mm": ring,
        "jet_032": jet,
        "blob_flight": blob,
        "rest_edges_4mm": rest_edges,
        "tank_h40": tank,
    }
    other_5_passed = all(core_cases[k]["passed"] for k in ("splash_4mm", "ring_2mm", "jet_032", "blob_flight", "tank_h40"))
    rest_only_scatter_miss = (
        other_5_passed
        and not rest_edges["passed"]
        and rest_edges.get("status") == "done"
        and rest_edges["checks"].get("steps_complete")
        and rest_edges["checks"].get("housing_guard_zero")
        and rest_edges["checks"].get("box_guard_zero")
        and rest_edges["checks"].get("program_checks")
        and not rest_edges["checks"].get("sump_scatter_pa")
    )
    rest_effective_passed = rest_edges["passed"] or bool(rest_edges_fb and rest_edges_fb["passed"])
    core_6_passed = other_5_passed and rest_effective_passed
    fall_passed = True if cfl == CFL_BASELINE else bool(fall and fall["passed"])

    return {
        "cfl": cfl,
        "tag": tag,
        "jet_cfl": round(jet_cfl_for_target(cfl), 12),
        "core_6_passed": core_6_passed,
        "core_pass_count": sum(1 for k in core_cases if (rest_effective_passed if k == "rest_edges_4mm" else core_cases[k]["passed"])),
        "rest_only_scatter_miss": rest_only_scatter_miss,
        "rest_edges_const_reset_used": bool(rest_edges_fb and not rest_edges["passed"] and rest_edges_fb["passed"]),
        "fall_passed": fall_passed,
        "passed": core_6_passed and fall_passed,
        "cases": {
            **core_cases,
            "rest_edges_4mm_const_reset": rest_edges_fb,
            "fall_4mm": fall,
        },
    }


def evaluate_stage1_all(s: dict[str, Any], out: pathlib.Path) -> dict[str, Any]:
    base = evaluate_stage1_cfl(s, out, CFL_BASELINE, None)
    results: dict[str, Any] = {CFL_TAGS[CFL_BASELINE]: base}
    for cfl in CFL_CANDIDATES:
        results[CFL_TAGS[cfl]] = evaluate_stage1_cfl(s, out, cfl, base)
    return results


def _parse_stage2_run(run_dir: pathlib.Path, cfl: float, state_elapsed_s: float) -> dict[str, Any]:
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
    _, _, expected_steps = base_2mm_dt_and_step(cfl)
    # Note: for cfl != 0.25 patched header resumes from base_2mm_3s.bin (orig step 439999),
    # the untouched pool array keeps steps_checked = 439999 + steps while steps_done = start_step + steps.
    # Verify exact physical ledger closure: steps_not_closing == 0, max_abs_residual == 0, steps_checked == 439999 + steps.
    circ = sc.get("circulation") or {}
    ledger = circ.get("ledger") or {}
    acc = sc.get("acceptance") or {}
    raw_ledger_closes = bool(figs["ledger_closes"])
    raw_prog_ok = acc.get("pass") is True
    patched_ledger_ok = (
        int(ledger.get("steps_not_closing", -1)) == 0
        and int(ledger.get("max_abs_residual", -1)) == 0
        and int(ledger.get("steps_checked", -1)) == 439999 + steps
    )
    patched_prog_ok = (
        acc.get("finite") is True
        and acc.get("pose_ok") is True
        and int(acc.get("fluid_deeper_than_spacing_inside_bodies", -1)) == 0
        and sc.get("stopped") is None
        and patched_ledger_ok
    )
    ledger_closes_eff = raw_ledger_closes if abs(cfl - CFL_BASELINE) < 1e-12 else patched_ledger_ok
    prog_ok_eff = raw_prog_ok if abs(cfl - CFL_BASELINE) < 1e-12 else patched_prog_ok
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
        elif "total_s" in st:
            stages_ms[k] = round(1000.0 * float(st["total_s"]) / steps, 6) if steps > 0 else 0.0
        else:
            stages_ms[k] = 0.0

    tel = {}
    tel_path = run_dir / "telemetry.json"
    if tel_path.is_file():
        tel = json.loads(tel_path.read_text())

    return {
        "status": "done",
        "cfl": cfl,
        "steps": steps,
        "expected_steps": expected_steps,
        "steps_exact": steps == expected_steps,
        "dt_s": dt_s,
        "sim_dt_s": round(sim_dt_s, 9),
        "loop_s": round(loop_s, 6),
        "wall_time_s": round(wall_s, 6),
        "ms_per_step": round(1000.0 * loop_s / steps, 4) if steps > 0 else None,
        "psps": round(psps, 2),
        "m_psps": round(psps / 1e6, 4),
        "gpu_h_per_s": round(gpu_h_per_s, 5),
        "gross_gpu_h_per_s": round(gross_gpu_h_per_s, 5),
        "peak_vram_mib": round(vram_mib, 2),
        "torque_nm": round(float(figs["torque_nm"]), 6),
        "torque_samples": int(figs["torque_samples"]),
        "runaways": int(figs["runaways"]),
        "ledger_closes": ledger_closes_eff,
        "program_checks": prog_ok_eff,
        "raw_ledger_closes": raw_ledger_closes,
        "raw_program_checks": raw_prog_ok,
        "ledger_steps_not_closing": int(ledger.get("steps_not_closing", -1)),
        "ledger_max_abs_residual": int(ledger.get("max_abs_residual", -1)),
        "ledger_steps_checked": int(ledger.get("steps_checked", -1)),
        "stages_ms_per_step": stages_ms,
        "telemetry": tel,
    }


def _summarize_stage2_pair(
    label: str,
    cfl: float,
    r1: dict[str, Any],
    r2: dict[str, Any],
    base_summary: dict[str, Any] | None,
) -> dict[str, Any]:
    if r1.get("status") != "done" or r2.get("status") != "done":
        return {"label": label, "cfl": cfl, "status": "incomplete", "passed": False, "runs": {"1": r1, "2": r2}}

    ghs_vals = [r1["gpu_h_per_s"], r2["gpu_h_per_s"]]
    psps_vals = [r1["psps"], r2["psps"]]
    tq_vals = [r1["torque_nm"], r2["torque_nm"]]
    mean_ghs = float(np.mean(ghs_vals))
    mean_psps = float(np.mean(psps_vals))
    mean_tq = float(np.mean(tq_vals))
    noise_pct = 100.0 * abs(psps_vals[1] - psps_vals[0]) / mean_psps
    max_vram = max(r1["peak_vram_mib"], r2["peak_vram_mib"])
    max_runaways = max(r1["runaways"], r2["runaways"])
    all_healthy = all(r["ledger_closes"] and r["program_checks"] and r["steps_exact"] for r in (r1, r2))

    if base_summary is not None:
        base_ghs = base_summary["mean_gpu_h_per_s"]
        base_tq = base_summary["mean_torque_nm"]
        speedup = base_ghs / mean_ghs
        delta_tq_pct = 100.0 * (mean_tq - base_tq) / base_tq
        max_each_tq_pct = max(abs(100.0 * (tq - base_tq) / base_tq) for tq in tq_vals)
        base_noise_ok = base_summary["repeat_noise_pct"] <= STAGE2_LIMIT_REPEAT_NOISE_PCT
        base_healthy = base_summary["checks"]["all_healthy"]
    else:
        speedup = 1.0
        delta_tq_pct = 0.0
        max_each_tq_pct = 0.0
        base_noise_ok = True
        base_healthy = True

    mean_stages = {
        k: round(0.5 * (r1["stages_ms_per_step"][k] + r2["stages_ms_per_step"][k]), 4) for k in KEY_STAGES
    }
    checks = {
        "torque_delta_mean": abs(delta_tq_pct) <= STAGE2_LIMIT_TORQUE_DELTA_PCT,
        "torque_delta_each": max_each_tq_pct <= STAGE2_LIMIT_TORQUE_DELTA_PCT,
        "repeat_noise": noise_pct <= STAGE2_LIMIT_REPEAT_NOISE_PCT and base_noise_ok,
        "vram_limit": max_vram <= STAGE2_LIMIT_MAX_VRAM_MIB,
        "runaways_limit": max_runaways <= STAGE2_LIMIT_MAX_RUNAWAYS,
        "all_healthy": all_healthy and base_healthy,
    }
    return {
        "label": label,
        "cfl": cfl,
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "steps": r1["steps"],
        "sim_dt_s": r1["sim_dt_s"],
        "mean_loop_s": round(0.5 * (r1["loop_s"] + r2["loop_s"]), 4),
        "mean_ms_per_step": round(0.5 * (r1["ms_per_step"] + r2["ms_per_step"]), 4),
        "mean_m_psps": round(mean_psps / 1e6, 4),
        "mean_gpu_h_per_s": round(mean_ghs, 5),
        "speedup_vs_025": round(speedup, 4),
        "meets_055_target": mean_ghs <= TARGET_GPU_H_PER_S,
        "repeat_noise_pct": round(noise_pct, 3),
        "mean_torque_nm": round(mean_tq, 6),
        "delta_torque_pct": round(delta_tq_pct, 4),
        "max_each_torque_delta_pct": round(max_each_tq_pct, 4),
        "max_vram_mib": round(max_vram, 2),
        "max_runaways": max_runaways,
        "mean_stages_ms_per_step": mean_stages,
        "runs": {"1": r1, "2": r2},
    }


def evaluate_stage2(out: pathlib.Path) -> dict[str, Any]:
    s2_dir = out / "stage2"
    meta_path = out / "cases/stage2_meta.json"
    meta = json.loads(meta_path.read_text()) if meta_path.is_file() else {}
    lease_path = s2_dir / "lease.json"
    lease = json.loads(lease_path.read_text()) if lease_path.is_file() else {}

    state_elapsed_s = 0.0
    raw_state = out / "cases/base_2mm_3s_cfl_025_locked.bin"
    if raw_state.is_file():
        b = raw_state.read_bytes()
        hlen = struct.unpack("<Q", b[12:20])[0]
        state_elapsed_s = float(json.loads(b[20 : 20 + hlen]).get("elapsed_s", 0.0))

    a1 = _parse_stage2_run(s2_dir / "A_025_1", 0.25, state_elapsed_s)
    a2 = _parse_stage2_run(s2_dir / "A_025_2", 0.25, state_elapsed_s)
    base_sum = _summarize_stage2_pair("cfl_025_locked", 0.25, a1, a2, None)

    by_cfl: dict[str, Any] = {"cfl_025": base_sum}
    for cfl in CFL_CANDIDATES:
        tag = CFL_TAGS[cfl]
        r1 = _parse_stage2_run(s2_dir / f"B_{tag}_1", cfl, state_elapsed_s)
        r2 = _parse_stage2_run(s2_dir / f"B_{tag}_2", cfl, state_elapsed_s)
        if r1.get("status") == "done" or r2.get("status") == "done":
            by_cfl[tag] = _summarize_stage2_pair(f"{tag}_locked", cfl, r1, r2, base_sum if base_sum["status"] == "done" else None)

    gg_summary = None
    gg_cfl = meta.get("gg_cfl")
    if gg_cfl is not None:
        gg_tag = CFL_TAGS[float(gg_cfl)]
        g1 = _parse_stage2_run(s2_dir / f"G_{gg_tag}_1", float(gg_cfl), state_elapsed_s)
        g2 = _parse_stage2_run(s2_dir / f"G_{gg_tag}_2", float(gg_cfl), state_elapsed_s)
        if g1.get("status") == "done" or g2.get("status") == "done":
            gg_summary = _summarize_stage2_pair(
                f"{gg_tag}_gravity_gate", float(gg_cfl), g1, g2, base_sum if base_sum["status"] == "done" else None
            )

    return {
        "status": "done" if base_sum["status"] == "done" else "incomplete",
        "meta": meta,
        "lease": lease,
        "by_cfl": by_cfl,
        "gravity_gate_winning": gg_summary,
    }


def compute_verdict(stage1: dict[str, Any], stage2: dict[str, Any]) -> tuple[str, float | None]:
    """Compute pre-committed verdict and winning cfl* (highest cfl passing Stage 1 + Stage 2)."""
    base_s2 = stage2.get("by_cfl", {}).get("cfl_025", {})
    if base_s2.get("status") != "done" or not base_s2.get("passed"):
        return "failed", None

    passing: list[tuple[float, float, float]] = []
    for cfl in reversed(CFL_CANDIDATES):  # 0.50 -> 0.41 -> 0.34
        tag = CFL_TAGS[cfl]
        s1_ok = bool(stage1.get(tag, {}).get("passed", False))
        s2_entry = stage2.get("by_cfl", {}).get(tag, {})
        s2_ok = bool(s2_entry.get("passed", False))
        if s1_ok and s2_ok:
            passing.append((cfl, float(s2_entry["mean_gpu_h_per_s"]), float(s2_entry["speedup_vs_025"])))

    if not passing:
        return "failed", None

    best_cfl, best_ghs, best_speedup = passing[0]
    if best_ghs <= TARGET_GPU_H_PER_S:
        return "pass_cfl_target_055", best_cfl
    if best_speedup >= MIN_SPEEDUP_NEEDS_LEVER2:
        return "pass_cfl_needs_lever2", best_cfl
    return "failed", best_cfl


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


def _find_last_state(run_dir: pathlib.Path) -> pathlib.Path | None:
    for pat in ("record_states/*.bin", "states/*.bin", "record.state_*.bin", "state_*.bin", "*.bin"):
        found = sorted(run_dir.glob(pat))
        if found:
            return found[-1]
    return None


def _load_positions_speed(path: pathlib.Path) -> tuple[np.ndarray, np.ndarray]:
    raw = path.read_bytes()
    if raw[:8] == b"PSSTATE\0":
        _, arr = judges.read_saved(path)
    else:
        arr = np.frombuffer(raw[16:], "<f4").reshape(-1, 7).astype(np.float64)
    pos = arr[:, 0:3]
    spd = np.sqrt(arr[:, 3] ** 2 + arr[:, 4] ** 2 + arr[:, 5] ** 2)
    return pos, spd


def render_slices(out: pathlib.Path, result: dict[str, Any], png_path: pathlib.Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 3, figsize=(16.0, 9.4), dpi=140)
    fig.patch.set_facecolor("white")

    win_cfl = result.get("winning_cfl") or 0.34
    win_tag = CFL_TAGS[float(win_cfl)]
    s1_dir = out / f"stage1/{win_tag}"

    # Panel 1: splash_4mm 2D x-y slice at winning cfl*
    ax = axes[0, 0]
    sp_st = _find_last_state(s1_dir / "splash_4mm")
    if sp_st is not None:
        pos, spd = _load_positions_speed(sp_st)
        zm = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - zm) < 0.008
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=4, cmap="plasma", vmin=0, vmax=1.5)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"splash_4mm (cfl={win_cfl:.2f}) 2D x-y slice")
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "splash_4mm state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 2: tank_h40 2D x-z slice at winning cfl*
    ax = axes[0, 1]
    tk_st = _find_last_state(s1_dir / "tank_h40_order_0")
    if tk_st is not None:
        pos, spd = _load_positions_speed(tk_st)
        ym = float(np.median(pos[:, 1]))
        sel = np.abs(pos[:, 1] - ym) < 0.006
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 2] * 1e3, c=spd[sel] * 1e3, s=4, cmap="cividis", vmin=0, vmax=10.0)
        plt.colorbar(sc, ax=ax, label="|u| [mm/s]", fraction=0.046)
        ax.set_title(f"tank_h40 (cfl={win_cfl:.2f}, order 0) 2D x-z slice")
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("z [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "tank_h40 state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 3: jet_032 2D x-y slice at winning cfl*
    ax = axes[0, 2]
    j_st = _find_last_state(s1_dir / "jet_032")
    if j_st is not None:
        pos, spd = _load_positions_speed(j_st)
        zm = float(np.median(pos[:, 2]))
        ym = float(np.median(pos[:, 1]))
        sel = (np.abs(pos[:, 2] - zm) < 0.015) & (np.abs(pos[:, 1] - ym) < 0.8)
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=4, cmap="viridis", vmin=0, vmax=2.5)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"jet_032 (cfl={win_cfl:.2f}×1.2/1.1)")
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "jet_032 state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 4: mixed_2mm 2D x-y slice at winning cfl*
    ax = axes[1, 0]
    mx_st = _find_last_state(out / f"stage2/B_{win_tag}_2") or _find_last_state(out / "stage2/A_025_2")
    if mx_st is not None:
        pos, spd = _load_positions_speed(mx_st)
        zm = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - zm) < 0.004
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=2, cmap="turbo", vmin=0, vmax=2.0)
        plt.colorbar(sc, ax=ax, label="|u| [m/s]", fraction=0.046)
        ax.set_title(f"mixed_2mm (cfl={win_cfl:.2f}) 2D x-y slice")
        ax.set_xlabel("x [mm]")
        ax.set_ylabel("y [mm]")
        ax.set_aspect("equal", adjustable="box")
    else:
        ax.text(0.5, 0.5, "mixed_2mm state absent", ha="center", va="center", transform=ax.transAxes)

    # Panel 5: GPU-h/s across cfl (+ gravity_gate at winning cfl*)
    ax = axes[1, 1]
    s2 = result.get("stage2", {})
    by_cfl = s2.get("by_cfl", {})
    labels, vals, colors = [], [], []
    for cfl in CFL_ALL:
        tag = CFL_TAGS[cfl]
        ent = by_cfl.get(tag)
        if ent and ent.get("status") == "done":
            labels.append(f"cfl={cfl:.2f}")
            vals.append(ent["mean_gpu_h_per_s"])
            colors.append("#4c78a8" if cfl == 0.25 else ("#2ca02c" if ent["mean_gpu_h_per_s"] <= TARGET_GPU_H_PER_S else "#f58518"))
    gg = s2.get("gravity_gate_winning")
    if gg and gg.get("status") == "done":
        labels.append(f"{gg['cfl']:.2f}+gg")
        vals.append(gg["mean_gpu_h_per_s"])
        colors.append("#9467bd")
    if vals:
        bars = ax.bar(labels, vals, color=colors)
        ax.axhline(TARGET_GPU_H_PER_S, color="red", linestyle="--", linewidth=1.2, label="Sprint <= 0.550")
        ax.axhline(1.15, color="gray", linestyle=":", linewidth=1.0, label="D0033 <= 1.15")
        for bar, v in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width() / 2, v + 0.015, f"{v:.3f}", ha="center", va="bottom", fontsize=8)
        ax.set_ylim(0, max(1.22, max(vals) * 1.18))
        ax.set_ylabel("GPU-h / simulated s")
        ax.set_title("mixed_2mm Cost (13.609 ms Warm A-B-A-B)")
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)

    # Panel 6: Per-stage ms/step comparison (cfl=0.25 vs winning cfl*)
    ax = axes[1, 2]
    top_stages = ["fluid_rates", "second_density_rate", "shift", "map_rates", "map_sums", "shift_projection", "map_guard", "io"]
    base_st = by_cfl.get("cfl_025", {}).get("mean_stages_ms_per_step", {})
    win_st = by_cfl.get(win_tag, {}).get("mean_stages_ms_per_step", {})
    if base_st and win_st:
        y = np.arange(len(top_stages))
        a_vals = [base_st.get(k, 0.0) for k in top_stages]
        b_vals = [win_st.get(k, 0.0) for k in top_stages]
        ax.barh(y - 0.18, a_vals, height=0.34, label="cfl=0.25", color="#4c78a8")
        ax.barh(y + 0.18, b_vals, height=0.34, label=f"cfl={win_cfl:.2f}", color="#f58518")
        ax.set_yticks(y)
        ax.set_yticklabels(top_stages, fontsize=8)
        ax.invert_yaxis()
        ax.set_xlabel("ms / step")
        ax.set_title(f"Stage Timings (ms/step): 0.25 vs {win_cfl:.2f}")
        ax.legend(fontsize=8)
        ax.grid(axis="x", alpha=0.3)

    fig.suptitle(
        f"M1-115 R26/A109: Zero-Edit cfl Screen — Verdict: {result['verdict']} (winning cfl* = {result['winning_cfl']})",
        fontsize=12,
        fontweight="bold",
    )
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(png_path, dpi=140)
    plt.close(fig)


def render_table_md(result: dict[str, Any]) -> str:
    lines = [
        f"# M1-115 R26/A109 Tables — Verdict: `{result['verdict']}` (winning `cfl* = {result['winning_cfl']}`)",
        "",
        f"*{NOTE}.*",
        "",
        "## Stage 1 — 6-Case Equal-Accuracy Screen + `fall_4mm`",
        "",
        "| `cfl` | `splash_4mm` (torque `Δ%` / scatter / `put_back%` / 9-chk) | `ring_2mm` (`D_14ms` `Δ%` / deepest / guard) | `jet_032` (clamped `Δ%` / signed `Δ%` / clumps / behind) | `blob_flight` (centre / worst dp) | `rest_edges_4mm` (scatter / guard) | `tank_h40` (o0, o1 max `u` / `p_err`) | `fall_4mm` (folded / clumps / deepest) | Stage 1 |",
        "| ---: | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for cfl in CFL_ALL:
        tag = CFL_TAGS[cfl]
        e = result["stage1"][tag]
        cs = e["cases"]

        sp = cs["splash_4mm"]
        sp_s = (
            f"{sp['torque_nm']:.4f} ({sp['torque_delta_pct']:+.2f}%) / {sp['sump_scatter_pa']:.1f} Pa / {sp['put_back_pct']:.4f}% / {sp['checks_passed']}/{sp['checks_total']}"
            if sp.get("status") == "done"
            else sp.get("status")
        )
        rg = cs["ring_2mm"]
        rg_s = (
            f"{rg['drag_D_14ms']:.4f} ({rg['drag_delta_pct']:+.2f}%) / {rg['deepest_oil_in_wall_spacings']:.3f} / {rg['guard_uses']}"
            if rg.get("status") == "done"
            else rg.get("status")
        )
        jt = cs["jet_032"]
        jt_s = (
            f"{jt['clamped_force']:.4f} ({jt['clamped_delta_pct']:+.2f}%) / {jt['signed_force']:.4f} ({jt['signed_delta_pct']:+.2f}%) / {jt['clumps_pct']:.2f}% / {jt['most_behind_plate']}"
            if jt.get("status") == "done"
            else jt.get("status")
        )
        bl = cs["blob_flight"]
        bl_s = (
            f"{bl['centre_off_parabola_spacings']:.4f} / {bl['worst_place_off_spacings']:.4f}"
            if bl.get("status") == "done"
            else bl.get("status")
        )
        re_c = cs["rest_edges_4mm"]
        re_s = (
            f"{re_c['sump_scatter_pa']:.2f} Pa / h={re_c['housing_guard_uses']},b={re_c['box_guard_uses']}"
            if re_c.get("status") == "done"
            else re_c.get("status")
        )
        if cs.get("rest_edges_4mm_const_reset") and cs["rest_edges_4mm_const_reset"].get("status") == "done":
            fb = cs["rest_edges_4mm_const_reset"]
            re_s += f" (const-ms N={fb['reset_interval_steps']}: {fb['sump_scatter_pa']:.2f} Pa)"
        tk = cs["tank_h40"]
        if tk.get("status") == "done":
            o0, o1 = tk["orders"]
            tk_s = f"{o0['end_fastest_mm_s']:.2f},{o1['end_fastest_mm_s']:.2f} mm/s / {o0['max_pressure_error_pct']:.2f}%,{o1['max_pressure_error_pct']:.2f}%"
        else:
            tk_s = tk.get("status")
        fl = cs.get("fall_4mm")
        if fl is None:
            fl_s = "—"
        elif fl.get("status") == "done":
            fl_s = f"{fl['folded_excess_points']:.3f} pp / {fl['clumps_pct']:.2f}% / {fl['deepest_oil_in_wall_spacings']:.4f}"
        else:
            fl_s = fl.get("status")
        verdict_cell = f"{'PASS' if e['passed'] else 'FAIL'} ({e['core_pass_count']}/6)"
        lines.append(f"| `{cfl:.2f}` | {sp_s} | {rg_s} | {jt_s} | {bl_s} | {re_s} | {tk_s} | {fl_s} | {verdict_cell} |")

    s2 = result.get("stage2", {})
    if s2.get("status") == "done":
        lines += [
            "",
            "## Stage 2 — Warm-Card Interleaved `13.609 ms` `mixed_2mm` Throughput (Official Decision 0033 §2)",
            "",
            "| Config | Steps | `dt` [µs] | Mean Loop [s] | ms/step | Mean M ps/s | **Mean GPU-h/s** | Speedup vs `0.25` | Repeat Noise | Torque [N m] (`Δ%`) | Max VRAM [MiB] | Runaways | Stage 2 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |",
        ]
        entries = [s2["by_cfl"][CFL_TAGS[c]] for c in CFL_ALL if CFL_TAGS[c] in s2["by_cfl"]]
        if s2.get("gravity_gate_winning"):
            entries.append(s2["gravity_gate_winning"])
        for ent in entries:
            if ent.get("status") != "done":
                continue
            dt_us = ent["runs"]["1"]["dt_s"] * 1e6
            lines.append(
                f"| `{ent['label']}` | {ent['steps']} | {dt_us:.3f} | {ent['mean_loop_s']:.3f} | {ent['mean_ms_per_step']:.3f} | "
                f"{ent['mean_m_psps']:.4f} | **{ent['mean_gpu_h_per_s']:.4f}** | {ent['speedup_vs_025']:.3f}× | "
                f"{ent['repeat_noise_pct']:.2f}% | {ent['mean_torque_nm']:.5f} ({ent['delta_torque_pct']:+.3f}%) | "
                f"{ent['max_vram_mib']:.1f} | {ent['max_runaways']} | {'PASS' if ent['passed'] else 'FAIL'} |"
            )
    return "\n".join(lines) + "\n"


def render_summary_md(result: dict[str, Any]) -> str:
    s2 = result.get("stage2", {})
    win_cfl = result.get("winning_cfl")
    lines = [
        "# M1-115 Time-Step Sprint Lane 1: Zero-Solver-Edit `cfl in {0.34, 0.41, 0.50}` Screen — R26/A109",
        "",
        f"**Authorship & status:** {NOTE}. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `{CANONICAL_RAW_DIR}`.",
        "",
        f"## Overall Pre-Committed Verdict: `{result['verdict']}` (winning `cfl* = {win_cfl}`)",
        "",
        f"![M1-115 R26/A109 2D spatial particle slices and GPU-h/s summary]({SLICE_FILENAME})",
        "",
    ]
    by_cfl = s2.get("by_cfl", {})
    base_s2 = by_cfl.get("cfl_025", {})
    if base_s2.get("status") == "done":
        lines.append(
            f"- **Baseline (`cfl = 0.25`, `locked_speed`, `1996` steps):** `{base_s2['mean_gpu_h_per_s']:.4f} GPU-h/s` "
            f"(`{base_s2['mean_m_psps']:.4f} M ps/s`, `{base_s2['mean_ms_per_step']:.3f} ms/step`, noise `{base_s2['repeat_noise_pct']:.2f}%`, "
            f"torque `{base_s2['mean_torque_nm']:.5f} N m`, VRAM `{base_s2['max_vram_mib']:.1f} MiB`)."
        )
    for cfl in CFL_CANDIDATES:
        tag = CFL_TAGS[cfl]
        s1_e = result["stage1"][tag]
        s2_e = by_cfl.get(tag)
        s2_txt = (
            f"`{s2_e['mean_gpu_h_per_s']:.4f} GPU-h/s` (`{s2_e['speedup_vs_025']:.3f}×`, `Δtorque={s2_e['delta_torque_pct']:+.3f}%`, noise `{s2_e['repeat_noise_pct']:.2f}%`, Stage 2 `{'PASS' if s2_e['passed'] else 'FAIL'}`)"
            if s2_e and s2_e.get("status") == "done"
            else "Stage 2 not run"
        )
        lines.append(
            f"- **`cfl = {cfl:.2f}`:** Stage 1 `{'PASS' if s1_e['passed'] else 'FAIL'}` (`{s1_e['core_pass_count']}/6` core, `fall_4mm={s1_e['fall_passed']}`); {s2_txt}."
        )
    gg = s2.get("gravity_gate_winning")
    if gg and gg.get("status") == "done":
        lines.append(
            f"- **With `gravity_gate` (`cfl = {gg['cfl']:.2f}`):** `{gg['mean_gpu_h_per_s']:.4f} GPU-h/s` "
            f"(`{gg['speedup_vs_025']:.3f}×` vs `0.25 locked`, `Δtorque={gg['delta_torque_pct']:+.3f}%`, noise `{gg['repeat_noise_pct']:.2f}%`, Stage 2 `{'PASS' if gg['passed'] else 'FAIL'}`)."
        )
    lines += [
        "",
        "See [table.md](table.md) for full per-case and per-stage numbers and [result.json](result.json) for the complete `raw_sha256` manifest.",
    ]
    return "\n".join(lines) + "\n"


def judge(out: pathlib.Path, repo_out: pathlib.Path, do_render: bool) -> dict[str, Any]:
    s = small_run.load_set()
    s1 = evaluate_stage1_all(s, out)
    s2 = evaluate_stage2(out)
    verdict, winning_cfl = compute_verdict(s1, s2)

    result = {
        "assignment": "R26/A109",
        "note": NOTE,
        "canonical_raw_dir": CANONICAL_RAW_DIR,
        "verdict": verdict,
        "winning_cfl": winning_cfl,
        "stage1": s1,
        "stage2": s2,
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

    p = sub.add_parser("check-rest-fallback")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--tag", choices=sorted(TAG_TO_CFL.keys()), required=True)

    p = sub.add_parser("list-fall-candidates")
    p.add_argument("out", type=pathlib.Path)

    p = sub.add_parser("stage2-plan")
    p.add_argument("out", type=pathlib.Path)

    p = sub.add_parser("prepare-stage2")
    p.add_argument("out", type=pathlib.Path)

    p = sub.add_parser("run-scene")
    p.add_argument("prog", type=pathlib.Path)
    p.add_argument("case_json", type=pathlib.Path)
    p.add_argument("run_dir", type=pathlib.Path)
    p.add_argument("--save-every", type=float, default=None)

    p = sub.add_parser("judge")
    p.add_argument("out", type=pathlib.Path)
    p.add_argument("--repo-out", type=pathlib.Path, default=HERE)
    p.add_argument("--render-slices", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "prepare-stage1":
        prepare_stage1(args.out)
    elif args.cmd == "check-rest-fallback":
        s = small_run.load_set()
        s1 = evaluate_stage1_all(s, args.out)
        print("yes" if s1[args.tag]["rest_only_scatter_miss"] else "no")
    elif args.cmd == "list-fall-candidates":
        s = small_run.load_set()
        s1 = evaluate_stage1_all(s, args.out)
        passing = [CFL_TAGS[c] for c in reversed(CFL_CANDIDATES) if s1[CFL_TAGS[c]]["core_6_passed"]]
        print(" ".join(passing))
    elif args.cmd == "stage2-plan":
        s = small_run.load_set()
        s1 = evaluate_stage1_all(s, args.out)
        cfls = [0.25, 0.34, 0.41]
        if s1["cfl_050"]["passed"]:
            cfls.append(0.50)
        passing = [c for c in reversed(CFL_CANDIDATES) if s1[CFL_TAGS[c]]["passed"]]
        gg_cfl = passing[0] if passing else 0.34
        print(json.dumps({"cfl_list": cfls, "gg_cfl": gg_cfl, "gg_tag": CFL_TAGS[gg_cfl]}))
    elif args.cmd == "prepare-stage2":
        s = small_run.load_set()
        s1 = evaluate_stage1_all(s, args.out)
        cfls = [0.25, 0.34, 0.41]
        if s1["cfl_050"]["passed"]:
            cfls.append(0.50)
        passing = [c for c in reversed(CFL_CANDIDATES) if s1[CFL_TAGS[c]]["passed"]]
        gg_cfl = passing[0] if passing else 0.34
        prepare_stage2(args.out, cfls, gg_cfl)
    elif args.cmd == "run-scene":
        run_scene_cmd(args.prog, args.case_json, args.run_dir, args.save_every)
    elif args.cmd == "judge":
        res = judge(args.out, args.repo_out, args.render_slices)
        print(f"verdict={res['verdict']} winning_cfl={res['winning_cfl']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
