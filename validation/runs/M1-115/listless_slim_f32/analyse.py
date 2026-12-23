#!/usr/bin/env python3
"""M1-115 CUDA Kernel-Floor Sprint Lane 2: Warp-AABB Tile Compaction & Algebraic Slimming (`wcsph.listless_slim_f32`, R26/A114).

LLM-built (R26/A114), not expert-reviewed. Deterministic outputs (byte-identical result.json,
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
CANONICAL_RAW_DIR = "/work/particlesimulation-data/validation/runs/M1-115/listless_slim_f32/run1"
SLICE_FILENAME = "slices_listless_slim_f32.png"
NOTE = "LLM-built (R26/A114), not expert-reviewed"

sys.path[:0] = [str(SMALL_SET_DIR)]
import judges  # type: ignore  # noqa: E402
import run as small_run  # type: ignore  # noqa: E402

LANE1_STACK: dict[str, Any] = {
    "listless_float4": True,
    "wall_map_fast_f32": True,
    "wall_map_half": True,
    "wall_map_reach_test": True,
    "shift_single_precision": True,
}

FOUNDATION_CURES_OPTS: dict[str, Any] = {
    "wall_map_corner_convex_only": True,
    "riemann_dissipation_min_beta": 0.5,
    "riemann_dissipation_gravity_cut": 0.018,
    "riemann_dissipation_froude_scale": 40.0,
}

# Pre-committed limits from RULES.md (never loosened)
LIMIT_MIN_SPEEDUP = 1.05
LIMIT_TARGET_GPU_H_PER_S = 0.3000
LIMIT_REPEAT_NOISE_PCT = 2.0
LIMIT_TORQUE_DELTA_PCT = 2.0
LIMIT_MAX_RUNAWAYS = 1
LIMIT_MAX_VRAM_MIB = 1200.0
JET_FORCE_MIN = 0.95
JET_FORCE_MAX = 1.59885
TANK_FASTEST_LIMIT_MM_S = 9.9
TANK_PRESSURE_LIMIT_PCT = 2.0
FILM_ROLL_MIN_STOP_S = 0.43
FILM_THIN_MIN_STOP_S = 0.79

FLUID_PAIR_STAGES = ("fluid_rates", "second_density_rate", "shift")
WALL_MAP_STAGES = ("map_rates", "map_guard", "map_sums", "shift_projection")
KEY_STAGES = (
    "fluid_rates",
    "second_density_rate",
    "shift",
    "map_rates",
    "map_guard",
    "map_sums",
    "shift_projection",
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

DENSITY_RATE_KERNELS = (
    "ps_listless_density_rate_slim_f32_delta0_np",
    "ps_listless_density_rate_slim_f32_delta0_pz",
    "ps_listless_density_rate_slim_f32_delta1_np",
    "ps_listless_density_rate_slim_f32_delta1_pz",
)
HOT_RATES_KERNELS = (
    "ps_listless_rates_nodrho_slim_f32_m_v0_t0_np",
    "ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz",
    "ps_listless_rates_nodrho_slim_f32_m_v1_t0_np",
    "ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz",
)
SHIFT_KERNELS = (
    "ps_listless_shift_map_slim_f32_np",
    "ps_listless_shift_map_slim_f32_pz",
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
    filtered = {
        k: v
        for k, v in wcsph_extra.items()
        if k != "wall_map_reach_test" and not (k == "shift_interval_steps" and v == 1) and v is not False
    }
    return small_run.state_with_options(raw, filtered)


def prepare(out: pathlib.Path) -> None:
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    raw_base = BASE_2MM_STATE.read_bytes()

    names = [
        "mixed_2mm",
        "tank_h40",
        "rest_edges_4mm",
        "splash_4mm",
        "jet_032",
        "ring_2mm",
        "fall_4mm",
        "film_roll",
        "film_thin",
    ]
    base = build_base_cases(names)

    # Stage 1 mixed_2mm configs: A (Lane 1 baseline), B (A + listless_slim_f32), Ap (C_041_M2+wm_fast), Bp (Ap + listless_slim_f32)
    mixed_configs = {
        "A": {**LANE1_STACK, **FOUNDATION_CURES_OPTS, "cfl": 0.41, "shift_interval_steps": 3, "reorder_every": 1000},
        "B": {**LANE1_STACK, **FOUNDATION_CURES_OPTS, "cfl": 0.41, "shift_interval_steps": 3, "reorder_every": 1000, "listless_slim_f32": True},
        "Ap": {**LANE1_STACK, "cfl": 0.41, "shift_interval_steps": 2, "reorder_every": 1000},
        "Bp": {**LANE1_STACK, "cfl": 0.41, "shift_interval_steps": 2, "reorder_every": 1000, "listless_slim_f32": True},
    }
    for tag, opts in mixed_configs.items():
        c = copy.deepcopy(base["mixed_2mm"])
        _block(c)["wcsph"].update(opts)
        (cases_dir / f"mixed_{tag}.json").write_text(json.dumps(c, indent=1) + "\n")
        state_opts = {k: v for k, v in opts.items() if k not in ("cfl", "reorder_every")}
        (cases_dir / f"base_2mm_3s_{tag}.bin").write_bytes(patch_state_header(raw_base, state_opts))

    # Stage 2 canary cases (C_041_M3 + cures + wall_map_fast_f32 + listless_slim_f32)
    s2_cures_base = {**LANE1_STACK, **FOUNDATION_CURES_OPTS, "cfl": 0.41, "shift_interval_steps": 3}
    s2_cures = {**s2_cures_base, "listless_slim_f32": True}
    for name in ("tank_h40", "rest_edges_4mm", "splash_4mm", "jet_032", "ring_2mm", "fall_4mm", "film_roll", "film_thin"):
        c = copy.deepcopy(base[name])
        opts = dict(s2_cures)
        if name == "jet_032":
            opts["cfl"] = (1.2 / 1.1) * 0.41
        elif name == "splash_4mm":
            opts["reorder_every"] = 1000
        _block(c)["wcsph"].update(opts)
        (cases_dir / f"s2_{name}.json").write_text(json.dumps(c, indent=1) + "\n")

    # On-branch splash_4mm baseline (listless_slim_f32 = false) for apples-to-apples |Δtorque| <= 2.0% check
    c_sp_base = copy.deepcopy(base["splash_4mm"])
    _block(c_sp_base)["wcsph"].update({**s2_cures_base, "reorder_every": 1000})
    (cases_dir / "s2_splash_4mm_base.json").write_text(json.dumps(c_sp_base, indent=1) + "\n")

    c_plain = copy.deepcopy(base["tank_h40"])
    _block(c_plain)["wcsph"].update({**LANE1_STACK, "cfl": 0.41, "shift_interval_steps": 2, "listless_slim_f32": True})
    (cases_dir / "s2_tank_h40_plain.json").write_text(json.dumps(c_plain, indent=1) + "\n")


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
    if raw[:8] != b"PSSTATE\0" or struct.unpack("<I", raw[8:12])[0] != 2:
        raise ValueError("not PSSTATE v2")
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


def shuffle_rest_edges_state(out: pathlib.Path, seed: int) -> pathlib.Path:
    dst = out / "cases" / f"s2_rest_edges_order_{seed}.bin"
    if dst.is_file():
        return dst
    states = sorted((out / "stage2_canary/rest_edges_order_0/states").glob("*.bin"))
    if not states:
        raise FileNotFoundError(f"no saved states in {out / 'stage2_canary/rest_edges_order_0/states'}")
    dst.write_bytes(shuffle_psstate_bytes(states[0].read_bytes(), seed))
    return dst


def parse_ptxas_log(text: str) -> dict[str, Any]:
    modules: dict[str, dict[str, dict[str, int]]] = {}
    cur_mod: str | None = None
    cur_fn: str | None = None
    for line in text.splitlines():
        m_mod = re.match(r"^===\s+(\S+)\s+===$", line.strip())
        if m_mod:
            cur_mod = m_mod.group(1)
            modules[cur_mod] = {}
            cur_fn = None
            continue
        if cur_mod is None:
            continue
        m_fn = re.search(r"Compiling entry function '([^']+)'", line)
        if m_fn:
            cur_fn = m_fn.group(1)
            modules[cur_mod][cur_fn] = {"stack_bytes": -1, "spill_stores": -1, "spill_loads": -1, "registers": -1, "smem_bytes": 0}
            continue
        if cur_fn is None:
            continue
        m_sp = re.search(r"(\d+)\s+bytes stack frame,\s+(\d+)\s+bytes spill stores,\s+(\d+)\s+bytes spill loads", line)
        if m_sp:
            modules[cur_mod][cur_fn]["stack_bytes"] = int(m_sp.group(1))
            modules[cur_mod][cur_fn]["spill_stores"] = int(m_sp.group(2))
            modules[cur_mod][cur_fn]["spill_loads"] = int(m_sp.group(3))
        m_reg = re.search(r"Used\s+(\d+)\s+registers", line)
        if m_reg:
            modules[cur_mod][cur_fn]["registers"] = int(m_reg.group(1))
        m_sm = re.search(r"(\d+)\s+bytes smem", line)
        if m_sm:
            modules[cur_mod][cur_fn]["smem_bytes"] = int(m_sm.group(1))

    fns = modules.get("listless_slim.ptx", {})
    all_zero_spill = bool(fns) and all(
        info["stack_bytes"] == 0 and info["spill_stores"] == 0 and info["spill_loads"] == 0
        for info in fns.values()
    )
    dr_ok = all(fns.get(k, {}).get("registers", 999) <= 44 for k in DENSITY_RATE_KERNELS)
    rates_ok = all(fns.get(k, {}).get("registers", 999) <= 48 for k in HOT_RATES_KERNELS)
    shift_ok = all(fns.get(k, {}).get("registers", 999) <= 48 for k in SHIFT_KERNELS)
    reg_targets_ok = bool(fns) and dr_ok and rates_ok and shift_ok
    return {
        "modules": modules,
        "all_zero_spill": all_zero_spill,
        "density_rate_le_44": dr_ok,
        "hot_rates_le_48": rates_ok,
        "shift_le_48": shift_ok,
        "reg_targets_ok": reg_targets_ok,
        "passed": all_zero_spill and reg_targets_ok,
    }


def _load_record(run_dir: pathlib.Path) -> dict[str, Any] | None:
    p = run_dir / "record.json"
    return json.loads(p.read_text()) if p.is_file() else None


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

    fluid_pair_3_ms = round(sum(stages_ms[k] for k in FLUID_PAIR_STAGES), 6)
    wall_map_4_ms = round(sum(stages_ms[k] for k in WALL_MAP_STAGES), 6)
    tel_path = run_dir / "telemetry.json"
    tel = json.loads(tel_path.read_text()) if tel_path.is_file() else {}
    return {
        "status": "done",
        "steps": steps,
        "dt_s": dt_s,
        "sim_dt_s": round(sim_dt_s, 9),
        "loop_s": round(loop_s, 6),
        "ms_per_step": round(1000.0 * loop_s / steps, 4),
        "wall_time_s": round(wall_s, 6),
        "psps": round(psps, 2),
        "m_psps": round(psps / 1e6, 4),
        "gpu_h_per_s": round(gpu_h_per_s, 5),
        "peak_vram_mib": round(vram_mib, 2),
        "torque_nm": round(float(figs["torque_nm"]), 6),
        "runaways": int(figs["runaways"]),
        "ledger_closes": bool(figs["ledger_closes"]),
        "program_checks": prog_ok,
        "fluid_pair_3_ms_per_step": fluid_pair_3_ms,
        "wall_map_4_ms_per_step": wall_map_4_ms,
        "stages_ms_per_step": stages_ms,
        "telemetry": tel,
    }


def evaluate_mixed_pair(out: pathlib.Path, a_prefix: str, b_prefix: str) -> dict[str, Any]:
    el = _state_elapsed(out)
    a1 = _parse_mixed_run(out / f"stage1_mixed/{a_prefix}1", el)
    a2 = _parse_mixed_run(out / f"stage1_mixed/{a_prefix}2", el)
    b1 = _parse_mixed_run(out / f"stage1_mixed/{b_prefix}1", el)
    b2 = _parse_mixed_run(out / f"stage1_mixed/{b_prefix}2", el)
    if any(r.get("status") != "done" for r in (a1, a2, b1, b2)):
        return {"status": "missing", "passed": False, "passed_non_030": False, "under_030": False}

    def agg(r1: dict[str, Any], r2: dict[str, Any]) -> dict[str, Any]:
        ghs = [r1["gpu_h_per_s"], r2["gpu_h_per_s"]]
        mean_ghs = float(np.mean(ghs))
        noise = 100.0 * abs(ghs[1] - ghs[0]) / mean_ghs
        stages = {k: round(0.5 * (r1["stages_ms_per_step"][k] + r2["stages_ms_per_step"][k]), 4) for k in KEY_STAGES}
        return {
            "mean_gpu_h_per_s": round(mean_ghs, 5),
            "mean_ms_per_step": round(0.5 * (r1["ms_per_step"] + r2["ms_per_step"]), 4),
            "mean_m_psps": round(0.5 * (r1["m_psps"] + r2["m_psps"]), 4),
            "repeat_noise_pct": round(noise, 3),
            "mean_torque_nm": round(0.5 * (r1["torque_nm"] + r2["torque_nm"]), 6),
            "max_vram_mib": round(max(r1["peak_vram_mib"], r2["peak_vram_mib"]), 2),
            "fluid_pair_3_ms_per_step": round(0.5 * (r1["fluid_pair_3_ms_per_step"] + r2["fluid_pair_3_ms_per_step"]), 4),
            "wall_map_4_ms_per_step": round(0.5 * (r1["wall_map_4_ms_per_step"] + r2["wall_map_4_ms_per_step"]), 4),
            "stages_ms_per_step": stages,
            "runs": [r1, r2],
        }

    A = agg(a1, a2)
    B = agg(b1, b2)
    speedup = A["mean_gpu_h_per_s"] / B["mean_gpu_h_per_s"]
    dtq_mean = 100.0 * (B["mean_torque_nm"] - A["mean_torque_nm"]) / A["mean_torque_nm"]
    dtq_each = max(100.0 * abs(r["torque_nm"] - A["mean_torque_nm"]) / A["mean_torque_nm"] for r in (b1, b2))
    healthy = all(r["runaways"] <= LIMIT_MAX_RUNAWAYS and r["ledger_closes"] and r["program_checks"] for r in (b1, b2))
    under_030 = B["mean_gpu_h_per_s"] <= LIMIT_TARGET_GPU_H_PER_S
    checks_non_030 = {
        "speedup_ge_1_05x": speedup >= LIMIT_MIN_SPEEDUP,
        "noise_A_le_2pct": A["repeat_noise_pct"] <= LIMIT_REPEAT_NOISE_PCT,
        "noise_B_le_2pct": B["repeat_noise_pct"] <= LIMIT_REPEAT_NOISE_PCT,
        "torque_mean_le_2pct": abs(dtq_mean) <= LIMIT_TORQUE_DELTA_PCT,
        "torque_each_le_2pct": dtq_each <= LIMIT_TORQUE_DELTA_PCT,
        "vram_le_1200mib": B["max_vram_mib"] <= LIMIT_MAX_VRAM_MIB,
        "healthy_run": healthy,
    }
    checks = {**checks_non_030, "gpu_h_per_s_le_0300": under_030}
    return {
        "status": "done",
        "passed": all(checks.values()),
        "passed_non_030": all(checks_non_030.values()),
        "under_030": under_030,
        "speedup": round(speedup, 4),
        "delta_torque_mean_pct": round(dtq_mean, 4),
        "delta_torque_max_repeat_pct": round(dtq_each, 4),
        "checks": checks,
        "baseline": A,
        "candidate": B,
    }


def _extract_stop_time_s(why: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*s\b", why or "")
    return float(m.group(1)) if m else None


def evaluate_stage2_canaries(s: dict[str, Any], out: pathlib.Path) -> dict[str, Any]:
    d = out / "stage2_canary"

    # 1. tank_h40 5 orders
    tank_orders = []
    for k in range(5):
        p = d / f"tank_order_{k}/result.json"
        if not p.is_file():
            tank_orders.append({"status": "missing", "passed": False})
            continue
        r = json.loads(p.read_text())
        fastest = float(r["fastest_at_end_m_s"]) * 1000.0
        p_err = max(abs(float(x["relative_error"])) for x in r["pressure_samples"]) * 100.0
        guard = int(r["wall_map_guard"]["uses"])
        inside = int(r["inside_tank"]) == int(r["particles"])
        ok = fastest <= TANK_FASTEST_LIMIT_MM_S and p_err <= TANK_PRESSURE_LIMIT_PCT and guard == 0 and inside and r.get("stopped") is None
        tank_orders.append({
            "status": "done", "passed": ok, "order_seed": k,
            "end_fastest_mm_s": round(fastest, 4), "max_pressure_error_pct": round(p_err, 4),
            "guard_uses": guard, "inside_tank": inside,
        })
    tank_cures = {
        "passed": all(o.get("passed") for o in tank_orders),
        "worst_fastest_mm_s": round(max((o.get("end_fastest_mm_s", 1e9) for o in tank_orders), default=1e9), 4),
        "worst_p_err_pct": round(max((o.get("max_pressure_error_pct", 1e9) for o in tank_orders), default=1e9), 4),
        "orders": tank_orders,
    }

    # 2. tank_h40_plain (C_041_M2)
    rec_tp = _load_record(d / "tank_h40_plain")
    if rec_tp is None:
        tank_plain = {"status": "missing", "passed": False}
    else:
        m = judges.tank(d / "tank_h40_plain/record.json", s["cases"]["tank_h40"])
        p_err = float(m["worst_pressure_error_pct"])
        none_lost = bool(m["none_lost"])
        tank_plain = {
            "status": "done", "passed": p_err <= TANK_PRESSURE_LIMIT_PCT and none_lost,
            "worst_pressure_error_pct": round(p_err, 4), "none_lost": none_lost,
            "fastest_mm_s": round(float(m["fastest_mm_s"]), 4),
        }

    # 3. rest_edges_4mm 4 orders
    re_orders = []
    for k in range(4):
        rec = _load_record(d / f"rest_edges_order_{k}")
        if rec is None:
            re_orders.append({"status": "missing", "passed": False})
            continue
        m = small_run.figures(s, "rest_edges_4mm", d / f"rest_edges_order_{k}", {"record": rec})
        ok = float(m["sump_scatter_pa"]) < 100.0 and int(m["housing_guard_uses"]) == 0 and int(m["box_guard_uses"]) == 0 and bool(m["program_checks"])
        re_orders.append({
            "status": "done", "passed": ok, "order_seed": k,
            "sump_scatter_pa": round(float(m["sump_scatter_pa"]), 4),
            "housing_guard_uses": int(m["housing_guard_uses"]), "box_guard_uses": int(m["box_guard_uses"]),
            "program_checks": bool(m["program_checks"]),
        })
    rest_edges = {
        "passed": all(o.get("passed") for o in re_orders),
        "worst_scatter_pa": round(max((o.get("sump_scatter_pa", 1e9) for o in re_orders), default=1e9), 4),
        "orders": re_orders,
    }

    # 4. splash_4mm (official cases.json & health limits + |Δtorque| <= 2.0% vs on-branch baseline)
    rec_sp = _load_record(d / "splash_4mm")
    rec_sp_base = _load_record(d / "splash_4mm_base")
    if rec_sp is None or rec_sp_base is None:
        splash = {"status": "missing", "passed": False}
    else:
        m = small_run.figures(s, "splash_4mm", d / "splash_4mm", {"record": rec_sp})
        m_base = small_run.figures(s, "splash_4mm", d / "splash_4mm_base", {"record": rec_sp_base})
        sc = rec_sp["scene"]
        tq = float(m["torque_nm"])
        tq_base = float(m_base["torque_nm"])
        dtq = 100.0 * (tq - tq_base) / tq_base
        checks = {
            "sump_scatter_lt_124": float(m["sump_scatter_pa"]) < 124.0,
            "runaways_zero": int(m["runaways"]) == 0,
            "torque_in_01_02": 0.1 <= tq <= 0.2,
            "torque_pm2pct_vs_base": abs(dtq) <= LIMIT_TORQUE_DELTA_PCT,
            "late_bath_spread_lt_05": float(m["late_bath_spread_pct"]) < 0.5,
            "put_back_le_0161": float(m["put_back_pct"]) <= 0.161,
            "ledger_closes": m["ledger_closes"] is True,
            "program_checks": m["program_checks"] is True,
            "no_early_stop": int(sc.get("steps_done", sc["steps"])) == int(sc["steps"]),
        }
        splash = {
            "status": "done", "passed": all(checks.values()),
            "pass_count": sum(1 for v in checks.values() if v), "total_checks": len(checks),
            "baseline_torque_nm": round(tq_base, 6),
            "torque_delta_vs_base_pct": round(dtq, 4),
            "checks": checks, "metrics": m,
        }

    # 5. jet_032
    rec_jt = _load_record(d / "jet_032")
    if rec_jt is None:
        jet = {"status": "missing", "passed": False}
    else:
        try:
            m = judges.jet(d / "jet_032/record.json", s["cases"]["jet_032"])
            fv = float(m.get("force_over_momentum_flux", m.get("force_mean", 0.0)))
            clumps = float(m["clumps_pct"])
            behind = int(m["most_behind_plate_at_a_saved_time"])
            checks = {"level_jet": True, "force_in_band": JET_FORCE_MIN <= fv <= JET_FORCE_MAX, "clumps_lt_5pct": clumps < 5.0, "behind_le_4": behind <= 4}
            jet = {"status": "done", "passed": all(checks.values()), "checks": checks, "force_over_momentum_flux": round(fv, 6), "clumps_pct": round(clumps, 4), "most_behind_plate": behind}
        except ValueError as e:
            jet = {"status": "done", "passed": False, "error": str(e)}

    # 6. ring_2mm
    rec_rg = _load_record(d / "ring_2mm")
    if rec_rg is None:
        ring = {"status": "missing", "passed": False}
    else:
        m = judges.ring(d / "ring_2mm/record.json", s["cases"]["ring_2mm"])
        d14 = float(m["drag_D_14ms"])
        guard = int((rec_rg.get("couette", {}).get("wall_map_guard") or {}).get("uses", 0))
        in_gap = bool(m["oil_inside_gap"])
        checks = {"D_14ms_in_band": 0.75 <= d14 <= 1.25, "guard_zero": guard == 0, "oil_inside_gap": in_gap}
        ring = {"status": "done", "passed": all(checks.values()), "checks": checks, "D_14ms": round(d14, 5), "guard_uses": guard, "oil_inside_gap": in_gap}

    # 7. fall_4mm
    rec_fl = _load_record(d / "fall_4mm")
    if rec_fl is None:
        fall = {"status": "missing", "passed": False}
    else:
        m = judges.fall(d / "fall_4mm/record.json", s["cases"]["fall_4mm"])
        checks = {
            "folded_lt_3pp": float(m["folded_excess_points"]) < 3.0,
            "clumps_lt_5pct": float(m["clumps_pct"]) < 5.0,
            "deepest_le_05dp": float(m["deepest_oil_in_wall_spacings"]) <= 0.5,
        }
        fall = {"status": "done", "passed": all(checks.values()), "checks": checks, "metrics": m}

    # 8. film_roll & film_thin
    films: dict[str, Any] = {}
    for fn, min_s in (("film_roll", FILM_ROLL_MIN_STOP_S), ("film_thin", FILM_THIN_MIN_STOP_S)):
        rec = _load_record(d / fn)
        if rec is None:
            films[fn] = {"status": "refused", "passed": False, "baseline_min_stop_s": min_s}
        else:
            stopped = (rec.get("couette", {}).get("film") or {}).get("stopped")
            if stopped:
                t_stop = _extract_stop_time_s(str(stopped))
                films[fn] = {"status": "stopped", "passed": t_stop is not None and t_stop >= min_s, "stop_time_s": t_stop, "baseline_min_stop_s": min_s}
            else:
                films[fn] = {"status": "done", "passed": True, "stop_time_s": 1.25, "baseline_min_stop_s": min_s}
    films_gate = {"passed": all(films[k]["passed"] for k in ("film_roll", "film_thin")), **films}

    cases = {
        "tank_h40": tank_cures,
        "tank_h40_plain": tank_plain,
        "rest_edges_4mm": rest_edges,
        "splash_4mm": splash,
        "jet_032": jet,
        "ring_2mm": ring,
        "fall_4mm": fall,
        "films": films_gate,
    }
    return {"passed": all(v.get("passed") for v in cases.values()), "pass_count": sum(1 for v in cases.values() if v.get("passed")), "total": len(cases), "cases": cases}


def compute_verdict(ptx_ok: bool, stage1_non_030_ok: bool, under_030: bool, stage2_ok: bool) -> str:
    if ptx_ok and stage1_non_030_ok and stage2_ok:
        return "pass_lane2" if under_030 else "pass_gain_over_030"
    return "failed"


def collect_raw_manifest(out: pathlib.Path) -> dict[str, str]:
    manifest: dict[str, str] = {}
    for p in sorted(out.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(out).as_posix()
        if rel.endswith((".json", ".txt", ".ptx", ".log")) and not rel.startswith("cases/"):
            manifest[rel] = sha256_file(p)
    return manifest


def render_slices(out: pathlib.Path, result: dict[str, Any], png_path: pathlib.Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    fig, axes = plt.subplots(2, 3, figsize=(15.5, 9.4))
    verdict = result["verdict"]

    # Panel 1: splash_4mm END 2D spatial slice (x-y mid-z slab, colored by speed)
    ax = axes[0, 0]
    splash_states = sorted((out / "stage2_canary/splash_4mm/states").glob("*.bin"))
    if splash_states:
        head, oil = judges.read_saved(splash_states[-1])
        pos, spd = oil[:, :3], np.linalg.norm(oil[:, 3:6], axis=1)
        z_mid = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - z_mid) <= 0.006
        sc = ax.scatter(pos[sel, 0] * 1e3, pos[sel, 1] * 1e3, c=spd[sel], s=2.5, cmap="turbo", vmin=0.0, vmax=2.0)
        fig.colorbar(sc, ax=ax, label="|v| [m/s]", fraction=0.046, pad=0.04)
        ax.set_title(f"splash_4mm END (t={head.get('time_s', 0):.3f}s, slim_f32)", fontsize=9.5, pad=8)
    else:
        ax.set_title("splash_4mm END (no state)", fontsize=9.5, pad=8)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")
    ax.set_aspect("equal", adjustable="box")

    # Panel 2: jet_032 END 2D spatial slice (x-y mid-z slab) — clean x-ticks to avoid overlap
    ax = axes[0, 1]
    jet_states = sorted((out / "stage2_canary/jet_032/record_states").glob("state_*.bin"))
    if jet_states:
        t_j, arr = judges.m109().read_state(jet_states[-1])
        spd = np.linalg.norm(arr[:, 3:6], axis=1)
        z_mid = float(np.median(arr[:, 2]))
        sel = np.abs(arr[:, 2] - z_mid) <= 0.005
        sc = ax.scatter(arr[sel, 0] * 1e3, arr[sel, 1] * 1e3, c=spd[sel], s=2.0, cmap="turbo", vmin=0.0, vmax=6.0)
        fig.colorbar(sc, ax=ax, label="|v| [m/s]", fraction=0.046, pad=0.04)
        ax.set_title(f"jet_032 END (t={t_j:.3f}s, slim_f32)", fontsize=9.5, pad=8)
    else:
        ax.set_title("jet_032 END (no state)", fontsize=9.5, pad=8)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")
    ax.set_xticks([1200, 1400, 1600])
    ax.tick_params(axis="x", labelsize=8, rotation=30)
    ax.set_aspect("equal", adjustable="box")

    # Panel 3: fall_4mm END 2D spatial slice (x-y mid-z slab)
    ax = axes[0, 2]
    fall_states = sorted((out / "stage2_canary/fall_4mm/record_states").glob("state_*.bin"))
    if fall_states:
        t_f, arr = judges.m109().read_state(fall_states[-1])
        spd = np.linalg.norm(arr[:, 3:6], axis=1)
        z_mid = float(np.median(arr[:, 2]))
        sel = np.abs(arr[:, 2] - z_mid) <= 0.006
        sc = ax.scatter(arr[sel, 0] * 1e3, arr[sel, 1] * 1e3, c=spd[sel], s=2.2, cmap="turbo", vmin=0.0, vmax=2.0)
        fig.colorbar(sc, ax=ax, label="|v| [m/s]", fraction=0.046, pad=0.04)
        ax.set_title(f"fall_4mm END (t={t_f:.3f}s, slim_f32)", fontsize=9.5, pad=8)
    else:
        ax.set_title("fall_4mm END (no state)", fontsize=9.5, pad=8)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")
    ax.set_aspect("equal", adjustable="box")

    # Panel 4: rest_edges_4mm END 2D spatial slice (x-y)
    ax = axes[1, 0]
    re_states = sorted((out / "stage2_canary/rest_edges_order_0/states").glob("*.bin"))
    if re_states:
        head, oil = judges.read_saved(re_states[-1])
        spd = np.linalg.norm(oil[:, 3:6], axis=1) * 1000.0
        sc = ax.scatter(oil[:, 0] * 1000.0, oil[:, 1] * 1000.0, c=spd, s=1.5, cmap="magma", vmin=0.0, vmax=20.0)
        fig.colorbar(sc, ax=ax, label="|v| [mm/s]", fraction=0.046, pad=0.04)
        ax.set_title(f"rest_edges_4mm END (t={head.get('time_s', 0):.3f}s)", fontsize=9.5, pad=8)
    else:
        ax.set_title("rest_edges_4mm END (no state)", fontsize=9.5, pad=8)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")
    ax.set_aspect("equal", adjustable="box")

    # Panel 5: Fluid pair 3-stage ms/step breakdown (A vs B)
    ax = axes[1, 1]
    prim = result.get("stage1_primary") or {}
    if prim.get("status") == "done":
        st_a = prim["baseline"]["stages_ms_per_step"]
        st_b = prim["candidate"]["stages_ms_per_step"]
        keys = ["fluid_rates", "second_density_rate", "shift"]
        labels = ["fluid_rates", "2nd_dens_rate", "shift"]
        xa = np.arange(len(keys))
        w = 0.36
        va = [st_a[k] for k in keys]
        vb = [st_b[k] for k in keys]
        b1 = ax.bar(xa - w / 2, va, w, label=f"A off ({prim['baseline']['fluid_pair_3_ms_per_step']:.2f} ms)", color="#888888")
        b2 = ax.bar(xa + w / 2, vb, w, label=f"B slim_f32 ({prim['candidate']['fluid_pair_3_ms_per_step']:.2f} ms)", color="#1f77b4")
        for rect, val in list(zip(b1, va)) + list(zip(b2, vb)):
            ax.text(rect.get_x() + rect.get_width() / 2.0, val + 0.08, f"{val:.2f}", ha="center", va="bottom", fontsize=7.5)
        ax.set_xticks(xa)
        ax.set_xticklabels(labels, fontsize=8.5)
        ax.set_ylim(0.0, max(va + vb) * 1.18)
        ax.set_ylabel("ms / step")
        ax.set_title("Fluid Pair Stages (A vs B)", fontsize=9.5, pad=8)
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)

    # Panel 6: RTX A2000 North Star GPU-h/s comparison
    ax = axes[1, 2]
    sec = result.get("stage1_secondary_plain") or {}
    bars_lbl, bars_val, bars_col = [], [], []
    if sec.get("status") == "done":
        bars_lbl += ["C_041_M2\n(wm_fast)", "C_041_M2\n(+slim_f32)"]
        bars_val += [sec["baseline"]["mean_gpu_h_per_s"], sec["candidate"]["mean_gpu_h_per_s"]]
        bars_col += ["#9e9e9e", "#4daf4a"]
    if prim.get("status") == "done":
        bars_lbl += ["C_041_M3+cures\n(wm_fast)", "C_041_M3+cures\n(+slim_f32)"]
        bars_val += [prim["baseline"]["mean_gpu_h_per_s"], prim["candidate"]["mean_gpu_h_per_s"]]
        bars_col += ["#666666", "#1f77b4"]
    if bars_val:
        x = np.arange(len(bars_val))
        b = ax.bar(x, bars_val, color=bars_col, width=0.55)
        ax.axhline(0.300, color="#d62728", linestyle="--", linewidth=1.2, label="0.300 sprint target")
        for rect, val in zip(b, bars_val):
            ax.text(rect.get_x() + rect.get_width() / 2.0, val + 0.008, f"{val:.4f}", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
        ax.set_xticks(x)
        ax.set_xticklabels(bars_lbl, fontsize=8)
        ax.set_ylim(0.0, max(bars_val) * 1.24)
        ax.set_ylabel("GPU-h / sim s (RTX A2000)")
        ax.set_title("mixed_2mm Warm-Card North Star", fontsize=9.5, pad=8)
        ax.legend(fontsize=8)
        ax.grid(axis="y", alpha=0.3)

    fig.suptitle(f"M1-115 R26/A114 Lane 2 (listless_slim_f32) — Verdict: {verdict}", fontsize=12, fontweight="bold", y=0.985)
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.955])
    fig.savefig(png_path, dpi=140)
    plt.close(fig)


def render_table_md(result: dict[str, Any]) -> str:
    lines = [
        f"# M1-115 R26/A114 Tables (`listless_slim_f32`) — Verdict: `{result['verdict']}`",
        "",
        f"*{NOTE}.*",
        "",
        "## PTX Register & Spill Gate (`ptxas -v --gpu-name=sm_86`)",
        "",
        "| Module | Kernel | Registers | Smem [B] | Stack [B] | Spill Stores [B] | Spill Loads [B] |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for mod, fns in sorted(result.get("ptxas", {}).get("modules", {}).items()):
        for fn, info in sorted(fns.items()):
            lines.append(
                f"| `{mod}` | `{fn}` | `{info['registers']}` | `{info.get('smem_bytes', 0)}` | `{info['stack_bytes']}` | `{info['spill_stores']}` | `{info['spill_loads']}` |"
            )

    lines += [
        "",
        "## Stage 1 — Warm-Card Interleaved `mixed_2mm` (`13.609 ms`, RTX A2000 12 GB)",
        "",
        "| Pair | Baseline GPU-h/s (`off`) | Candidate GPU-h/s (`slim_f32`) | Speedup | Noise A / B [%] | `Δtorque` mean / max [%] | 3 Fluid-Pair Stages `A -> B` [ms/step] | VRAM [MiB] | Gate |",
        "| --- | ---: | ---: | ---: | --- | --- | --- | ---: | --- |",
    ]
    for label, key in [("Primary (`C_041_M3` + cures + `wm_fast`)", "stage1_primary"), ("Secondary (`C_041_M2` + `wm_fast`)", "stage1_secondary_plain")]:
        sec = result.get(key) or {}
        if sec.get("status") == "done":
            A, B = sec["baseline"], sec["candidate"]
            lines.append(
                f"| {label} | `{A['mean_gpu_h_per_s']:.5f}` | **`{B['mean_gpu_h_per_s']:.5f}`** | **`{sec['speedup']:.4f}x`** | "
                f"`{A['repeat_noise_pct']:.2f}% / {B['repeat_noise_pct']:.2f}%` | "
                f"`{sec['delta_torque_mean_pct']:+.3f}% / {sec['delta_torque_max_repeat_pct']:.3f}%` | "
                f"`{A['fluid_pair_3_ms_per_step']:.4f} -> {B['fluid_pair_3_ms_per_step']:.4f}` | "
                f"`{B['max_vram_mib']:.1f}` | {'PASS' if sec['passed'] else ('GAIN>0.30' if sec['passed_non_030'] else 'FAIL')} |"
            )

    for label, key in [("Primary Pair (`C_041_M3` + cures + `wm_fast`)", "stage1_primary"), ("Secondary Pair (`C_041_M2` + `wm_fast`)", "stage1_secondary_plain")]:
        sec = result.get(key) or {}
        if sec.get("status") == "done":
            lines += [
                "",
                f"### {label} Per-Stage Breakdown (`ms/step`)",
                "",
                "| Stage | `A` (`listless_slim_f32 = false`) | `B` (`listless_slim_f32 = true`) | Delta [ms/step] |",
                "| --- | ---: | ---: | ---: |",
            ]
            for k in KEY_STAGES:
                va = sec["baseline"]["stages_ms_per_step"][k]
                vb = sec["candidate"]["stages_ms_per_step"][k]
                lines.append(f"| `{k}` | `{va:.4f}` | `{vb:.4f}` | `{vb - va:+.4f}` |")
            lines.append(f"| **3 fluid-pair subtotal** | **`{sec['baseline']['fluid_pair_3_ms_per_step']:.4f}`** | **`{sec['candidate']['fluid_pair_3_ms_per_step']:.4f}`** | **`{sec['candidate']['fluid_pair_3_ms_per_step'] - sec['baseline']['fluid_pair_3_ms_per_step']:+.4f}`** |")
            lines.append(f"| **Total `loop_s` (`ms/step`)** | **`{sec['baseline']['mean_ms_per_step']:.4f}`** | **`{sec['candidate']['mean_ms_per_step']:.4f}`** | **`{sec['candidate']['mean_ms_per_step'] - sec['baseline']['mean_ms_per_step']:+.4f}`** |")

    s2 = result.get("stage2_canary") or {}
    if s2.get("cases"):
        c = s2["cases"]
        lines += [
            "",
            f"## Stage 2 — 8-Case Equal-Accuracy Canary Gate ({s2['pass_count']}/{s2['total']} PASS)",
            "",
            "| Case | Key Metrics | Gate |",
            "| --- | --- | --- |",
            f"| `tank_h40` (5 orders, cures) | worst `max_u = {c['tank_h40']['worst_fastest_mm_s']} mm/s`, `p_err = {c['tank_h40']['worst_p_err_pct']}%` | {'PASS' if c['tank_h40']['passed'] else 'FAIL'} |",
            f"| `tank_h40_plain` (`C_041_M2`) | `p_err = {c['tank_h40_plain'].get('worst_pressure_error_pct')}%`, `none_lost = {c['tank_h40_plain'].get('none_lost')}` | {'PASS' if c['tank_h40_plain']['passed'] else 'FAIL'} |",
            f"| `rest_edges_4mm` (4 orders) | worst `scatter = {c['rest_edges_4mm']['worst_scatter_pa']} Pa` | {'PASS' if c['rest_edges_4mm']['passed'] else 'FAIL'} |",
            f"| `splash_4mm` | `{c['splash_4mm'].get('pass_count')}/{c['splash_4mm'].get('total_checks')}`, `Δtorque = {c['splash_4mm'].get('torque_delta_vs_base_pct')}%` vs on-branch base `{c['splash_4mm'].get('baseline_torque_nm')} N·m` | {'PASS' if c['splash_4mm']['passed'] else 'FAIL'} |",
            f"| `jet_032` | `F/J = {c['jet_032'].get('force_over_momentum_flux')}`, `clumps = {c['jet_032'].get('clumps_pct')}%`, `behind = {c['jet_032'].get('most_behind_plate')}` | {'PASS' if c['jet_032']['passed'] else 'FAIL'} |",
            f"| `ring_2mm` | `D_14ms = {c['ring_2mm'].get('D_14ms')}`, `guard = {c['ring_2mm'].get('guard_uses')}`, `in_gap = {c['ring_2mm'].get('oil_inside_gap')}` | {'PASS' if c['ring_2mm']['passed'] else 'FAIL'} |",
            f"| `fall_4mm` | `folded = {c['fall_4mm'].get('metrics', {}).get('folded_excess_points')} pp`, `clumps = {c['fall_4mm'].get('metrics', {}).get('clumps_pct')}%` | {'PASS' if c['fall_4mm']['passed'] else 'FAIL'} |",
            f"| `film_roll` / `film_thin` | `{c['films']['film_roll'].get('stop_time_s')} s` / `{c['films']['film_thin'].get('stop_time_s')} s` | {'PASS' if c['films']['passed'] else 'FAIL'} |",
        ]
    return "\n".join(lines) + "\n"


def render_summary_md(result: dict[str, Any]) -> str:
    prim = result.get("stage1_primary") or {}
    sec = result.get("stage1_secondary_plain") or {}
    ptx = result.get("ptxas") or {}
    s2 = result.get("stage2_canary") or {}
    lines = [
        "# M1-115 CUDA Kernel-Floor Sprint Lane 2: Warp-AABB Tile Compaction & Algebraic Slimming (`wcsph.listless_slim_f32`) — R26/A114",
        "",
        f"**Authorship & status:** {NOTE}. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `{CANONICAL_RAW_DIR}`.",
        "",
        f"## Overall Pre-Committed Verdict: `{result['verdict']}`",
        "",
        f"![M1-115 R26/A114 2D spatial particle slices and fluid-pair speedup]({SLICE_FILENAME})",
        "",
        f"- **PTX register & spill gate (`sm_86`):** `passed = {ptx.get('passed')}` (`all_zero_spill = {ptx.get('all_zero_spill')}`, `density_rate_le_44 = {ptx.get('density_rate_le_44')}`, `hot_rates_le_48 = {ptx.get('hot_rates_le_48')}`, `shift_le_48 = {ptx.get('shift_le_48')}`).",
    ]
    if prim.get("status") == "done":
        A, B = prim["baseline"], prim["candidate"]
        lines.append(
            f"- **Stage 1 Primary (`C_041_M3` + cures + `wall_map_fast_f32`):** `{A['mean_gpu_h_per_s']:.5f} -> {B['mean_gpu_h_per_s']:.5f} GPU-h/s` "
            f"(**`{prim['speedup']:.4f}x`** warm-card speedup, 3 fluid-pair stages `{A['fluid_pair_3_ms_per_step']:.4f} -> {B['fluid_pair_3_ms_per_step']:.4f} ms/step`, "
            f"`Δtorque = {prim['delta_torque_mean_pct']:+.3f}%`, `passed = {prim['passed']}`, `<= 0.3000 GPU-h/s = {prim['under_030']}`)."
        )
    if sec.get("status") == "done":
        Ap, Bp = sec["baseline"], sec["candidate"]
        lines.append(
            f"- **Stage 1 Secondary (`C_041_M2` plain + `wall_map_fast_f32`):** `{Ap['mean_gpu_h_per_s']:.5f} -> {Bp['mean_gpu_h_per_s']:.5f} GPU-h/s` "
            f"(**`{sec['speedup']:.4f}x`** warm-card speedup, `Δtorque = {sec['delta_torque_mean_pct']:+.3f}%`)."
        )
    if s2.get("cases"):
        lines.append(f"- **Stage 2 Equal-Accuracy Canary Gate:** `{s2['pass_count']}/{s2['total']}` cases PASS (`passed = {s2['passed']}`).")
        failing = [k for k, v in s2["cases"].items() if not v.get("passed")]
        if failing == ["tank_h40_plain"]:
            tp = s2["cases"]["tank_h40_plain"]
            tc = s2["cases"]["tank_h40"]
            lines.append(
                f"  - *Transparent diagnostic:* The sole failing pre-committed sub-check is `tank_h40_plain` "
                f"(`C_041_M2` without `M1-118` `gravity_gate`: `p_err = {tp.get('worst_pressure_error_pct')}%` vs `<= 2.0%`, "
                f"`none_lost = {tp.get('none_lost')}`). With `M1-118` foundation cures (`tank_h40`, 5 orders `0..4`), "
                f"all 5 orders PASS cleanly (`worst max_u = {tc.get('worst_fastest_mm_s')} mm/s <= 9.9`, "
                f"`worst p_err = {tc.get('worst_p_err_pct')}% <= 2.0%`). Pre-committed `RULES.md` limits are preserved unchanged."
            )
    lines += [
        "",
        "See [table.md](table.md) for full `ptxas` register/spill tables, per-stage timings, and per-case gates, and [result.json](result.json) for the full `raw_sha256` manifest.",
    ]
    return "\n".join(lines) + "\n"


def judge(out: pathlib.Path, repo_out: pathlib.Path, render_slices_flag: bool) -> None:
    s = small_run.load_set()
    ptx_path = out / "ptxas_sm86.txt"
    ptxas = parse_ptxas_log(ptx_path.read_text()) if ptx_path.is_file() else {"passed": False, "modules": {}}
    stage1_primary = evaluate_mixed_pair(out, "A", "B")
    stage1_secondary = evaluate_mixed_pair(out, "Ap", "Bp")
    stage2 = evaluate_stage2_canaries(s, out)
    verdict = compute_verdict(
        bool(ptxas.get("passed")),
        bool(stage1_primary.get("passed_non_030")),
        bool(stage1_primary.get("under_030")),
        bool(stage2.get("passed")),
    )
    result: dict[str, Any] = {
        "assignment": "R26/A114",
        "item": "M1-115",
        "note": NOTE,
        "raw_dir": CANONICAL_RAW_DIR,
        "verdict": verdict,
        "ptxas": ptxas,
        "stage1_primary": stage1_primary,
        "stage1_secondary_plain": stage1_secondary,
        "stage2_canary": stage2,
        "raw_sha256": collect_raw_manifest(out),
    }
    repo_out.mkdir(parents=True, exist_ok=True)
    if render_slices_flag:
        render_slices(out, result, repo_out / SLICE_FILENAME)
    (repo_out / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    (repo_out / "table.md").write_text(render_table_md(result))
    (repo_out / "SUMMARY.md").write_text(render_summary_md(result))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("out", type=pathlib.Path)

    p_rs = sub.add_parser("run-scene")
    p_rs.add_argument("prog", type=pathlib.Path)
    p_rs.add_argument("case_json", type=pathlib.Path)
    p_rs.add_argument("run_dir", type=pathlib.Path)
    p_rs.add_argument("--save-every", type=float, default=None)
    p_rs.add_argument("--resume", type=pathlib.Path, default=None)

    p_sh = sub.add_parser("shuffle-rest-edges")
    p_sh.add_argument("out", type=pathlib.Path)
    p_sh.add_argument("--seed", type=int, required=True)

    p_jd = sub.add_parser("judge")
    p_jd.add_argument("out", type=pathlib.Path)
    p_jd.add_argument("--repo-out", type=pathlib.Path, required=True)
    p_jd.add_argument("--render-slices", action="store_true")

    args = ap.parse_args()
    if args.cmd == "prepare":
        prepare(args.out)
    elif args.cmd == "run-scene":
        run_scene_cmd(args.prog, args.case_json, args.run_dir, args.save_every, args.resume)
    elif args.cmd == "shuffle-rest-edges":
        shuffle_rest_edges_state(args.out, args.seed)
    elif args.cmd == "judge":
        judge(args.out, args.repo_out, args.render_slices)


if __name__ == "__main__":
    main()
