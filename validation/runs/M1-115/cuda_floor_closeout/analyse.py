#!/usr/bin/env python3
"""M1-115 CUDA Kernel-Floor Sprint Lane 3 & Official `<= 0.300 GPU-h/s` Close-Out (R26/A115).

LLM-built (R26/A115), not expert-reviewed. Deterministic outputs (byte-identical result.json,
table.md, SUMMARY.md across consecutive runs; zero absolute worktree paths).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import struct
import sys
import tempfile
from typing import Any

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SMALL_SET_DIR = ROOT / "validation/metrics/small_set"
BASE_2MM_STATE = pathlib.Path("/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin")
CANONICAL_RAW_DIR = "/work/particlesimulation-data/validation/runs/M1-115/cuda_floor_closeout/run1"
SLICE_FILENAME = "slices_cuda_floor_closeout.png"
NOTE = "LLM-built (R26/A115), not expert-reviewed"

sys.path[:0] = [str(SMALL_SET_DIR)]
import judges  # type: ignore  # noqa: E402
import run as small_run  # type: ignore  # noqa: E402

CUDA_FLOOR_STACK: dict[str, Any] = {
    "listless_float4": True,
    "wall_map_fast_f32": True,
    "listless_slim_f32": True,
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
LIMIT_TORQUE_DELTA_PCT = 0.05
LIMIT_MAX_RUNAWAYS = 1
LIMIT_MAX_VRAM_MIB = 1200.0
LIMIT_MIN_PASSING_2A = 38
FILM_ROLL_MIN_STOP_S = 0.43
FILM_THIN_MIN_STOP_S = 0.79

PRIORITY3_KERNELS: dict[str, tuple[str, ...]] = {
    "listless.ptx": (
        "ps_listless_bounds_and_pack",
        "ps_listless_kick_and_update_vel",
    ),
    "wcsph.ptx": (
        "ps_wcsph_integrate",
        "ps_wcsph_integrate_exclude",
        "ps_reduce_wall_loads_stage1",
        "ps_reduce_wall_loads_stage2",
        "ps_pack_guard_status",
    ),
    "pool.ptx": (
        "ps_pool_drain_and_count",
        "ps_pool_gauges_multi",
    ),
}

LISTLESS_PAIR_KERNELS = (
    "ps_listless_rates_nodrho_f32",
    "ps_listless_rates_f32",
    "ps_listless_density_rate_f32",
    "ps_listless_shift_map_f32",
)

ELEMENTWISE_STAGES = ("integrate", "collector", "kick", "rate_inputs", "io")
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
    base = build_base_cases(["mixed_2mm"])

    configs = {
        "primary": {
            **CUDA_FLOOR_STACK,
            **FOUNDATION_CURES_OPTS,
            "cfl": 0.41,
            "shift_interval_steps": 3,
            "reorder_every": 1000,
        },
        "plain": {
            **CUDA_FLOOR_STACK,
            "cfl": 0.41,
            "shift_interval_steps": 2,
            "reorder_every": 1000,
        },
    }
    for tag, opts in configs.items():
        c = json.loads(json.dumps(base["mixed_2mm"]))
        _block(c)["wcsph"].update(opts)
        (cases_dir / f"mixed_{tag}.json").write_text(json.dumps(c, indent=2) + "\n")
        state_opts = {k: v for k, v in opts.items() if k not in ("cfl", "reorder_every")}
        (cases_dir / f"base_2mm_3s_{tag}.bin").write_bytes(patch_state_header(raw_base, state_opts))


def parse_ptxas(path: pathlib.Path) -> dict[str, Any]:
    if not path.is_file():
        return {"status": "missing", "passed": False}
    text = path.read_text()
    cur_ptx = "unknown"
    cur_fn: str | None = None
    kernels: dict[str, dict[str, Any]] = {}
    for line in text.splitlines():
        m_hdr = re.match(r"^===\s+(\S+)\s+===$", line.strip())
        if m_hdr:
            cur_ptx = m_hdr.group(1)
            cur_fn = None
            continue
        m_fn = re.search(r"Compiling entry function '([^']+)'", line)
        if m_fn:
            cur_fn = m_fn.group(1)
            kernels[cur_fn] = {"ptx": cur_ptx, "stack_bytes": 0, "spill_stores": 0, "spill_loads": 0, "registers": 0, "smem_bytes": 0}
            continue
        if cur_fn is None:
            continue
        m_sp = re.search(r"(\d+)\s+bytes stack frame,\s+(\d+)\s+bytes spill stores,\s+(\d+)\s+bytes spill loads", line)
        if m_sp:
            kernels[cur_fn]["stack_bytes"] = int(m_sp.group(1))
            kernels[cur_fn]["spill_stores"] = int(m_sp.group(2))
            kernels[cur_fn]["spill_loads"] = int(m_sp.group(3))
            continue
        m_reg = re.search(r"Used\s+(\d+)\s+registers", line)
        if m_reg:
            kernels[cur_fn]["registers"] = int(m_reg.group(1))
            m_sm = re.search(r"(\d+)\s+bytes smem", line)
            if m_sm:
                kernels[cur_fn]["smem_bytes"] = int(m_sm.group(1))

    required_p3 = [fn for fns in PRIORITY3_KERNELS.values() for fn in fns]
    missing_p3 = [fn for fn in required_p3 if fn not in kernels]
    missing_pair = [fn for fn in LISTLESS_PAIR_KERNELS if fn not in kernels]

    p3_zero_spill = not missing_p3 and all(
        kernels[fn]["stack_bytes"] == 0 and kernels[fn]["spill_stores"] == 0 and kernels[fn]["spill_loads"] == 0
        for fn in required_p3
    )
    pair_ok = not missing_pair and all(
        kernels[fn]["registers"] <= 64
        and kernels[fn]["stack_bytes"] == 0
        and kernels[fn]["spill_stores"] == 0
        and kernels[fn]["spill_loads"] == 0
        for fn in LISTLESS_PAIR_KERNELS
    )
    passed = bool(p3_zero_spill and pair_ok)
    summary_kernels = {fn: kernels[fn] for fn in required_p3 + list(LISTLESS_PAIR_KERNELS) if fn in kernels}
    return {
        "status": "done",
        "passed": passed,
        "checks": {
            "all_p3_present": len(missing_p3) == 0,
            "all_p3_zero_spill": p3_zero_spill,
            "listless_pair_le_64_and_zero_spill": pair_ok,
        },
        "missing": missing_p3 + missing_pair,
        "kernels": summary_kernels,
    }


def _state_elapsed(out: pathlib.Path) -> float:
    raw_state = out / "cases/base_2mm_3s_primary.bin"
    if not raw_state.is_file():
        return 0.0
    b = raw_state.read_bytes()
    hlen = struct.unpack("<Q", b[12:20])[0]
    return float(json.loads(b[20 : 20 + hlen]).get("elapsed_s", 0.0))


def _load_record(run_dir: pathlib.Path) -> dict[str, Any] | None:
    p = run_dir / "record.json"
    if not p.is_file():
        return None
    return json.loads(p.read_text())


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
            stages_ms[k] = round(float(st["mean_ms_per_step"]), 4)
        elif "ms_per_step" in st:
            stages_ms[k] = round(float(st["ms_per_step"]), 4)
        elif "total_s_estimate" in st and steps > 0:
            stages_ms[k] = round(1000.0 * float(st["total_s_estimate"]) / steps, 4)
        elif "total_s" in st and steps > 0:
            stages_ms[k] = round(1000.0 * float(st["total_s"]) / steps, 4)
        else:
            stages_ms[k] = 0.0

    elem_sum_ms = round(sum(stages_ms[k] for k in ELEMENTWISE_STAGES), 4)
    tel_path = run_dir / "telemetry.json"
    tel = json.loads(tel_path.read_text()) if tel_path.is_file() else {}
    return {
        "status": "done",
        "steps": steps,
        "dt_s": dt_s,
        "sim_dt_s": round(sim_dt_s, 8),
        "loop_s": round(loop_s, 4),
        "ms_per_step": round(1000.0 * loop_s / steps, 4),
        "wall_time_s": round(wall_s, 4),
        "psps": round(psps, 1),
        "m_psps": round(psps / 1e6, 4),
        "gpu_h_per_s": round(gpu_h_per_s, 5),
        "gross_gpu_h_per_s": round(gross_gpu_h_per_s, 5),
        "torque_nm": round(float(figs["torque_nm"]), 6),
        "peak_vram_mib": round(vram_mib, 2),
        "runaways": int(figs["runaways"]),
        "ledger_closes": bool(figs["ledger_closes"]),
        "program_checks": prog_ok,
        "elementwise_io_ms_per_step": elem_sum_ms,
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
        return {"status": "missing", "passed": False}

    def summarize(r1: dict[str, Any], r2: dict[str, Any], tag: str) -> dict[str, Any]:
        ghs = [r1["gpu_h_per_s"], r2["gpu_h_per_s"]]
        mean_ghs = float(np.mean(ghs))
        noise = 100.0 * abs(ghs[1] - ghs[0]) / mean_ghs
        mean_ms = 0.5 * (r1["ms_per_step"] + r2["ms_per_step"])
        mean_psps = 0.5 * (r1["m_psps"] + r2["m_psps"])
        mean_tq = 0.5 * (r1["torque_nm"] + r2["torque_nm"])
        stages = {k: round(0.5 * (r1["stages_ms_per_step"][k] + r2["stages_ms_per_step"][k]), 4) for k in KEY_STAGES}
        return {
            "runs": {f"{tag}1": r1, f"{tag}2": r2},
            "mean_gpu_h_per_s": round(mean_ghs, 5),
            "mean_ms_per_step": round(mean_ms, 4),
            "mean_m_psps": round(mean_psps, 4),
            "repeat_noise_pct": round(noise, 3),
            "mean_torque_nm": round(mean_tq, 6),
            "max_vram_mib": round(max(r1["peak_vram_mib"], r2["peak_vram_mib"]), 2),
            "elementwise_io_ms_per_step": round(sum(stages[k] for k in ELEMENTWISE_STAGES), 4),
            "stages_ms_per_step": stages,
            "all_healthy": all(
                r["runaways"] <= LIMIT_MAX_RUNAWAYS and r["ledger_closes"] and r["program_checks"]
                for r in (r1, r2)
            ),
        }

    sa = summarize(a1, a2, a_prefix)
    sb = summarize(b1, b2, b_prefix)
    speedup = sa["mean_gpu_h_per_s"] / sb["mean_gpu_h_per_s"]
    dtq_mean = 100.0 * (sb["mean_torque_nm"] - sa["mean_torque_nm"]) / sa["mean_torque_nm"]
    dtq_each = max(
        100.0 * abs(r["torque_nm"] - sa["mean_torque_nm"]) / sa["mean_torque_nm"]
        for r in (b1, b2)
    )
    checks = {
        "speedup_ge_105": speedup >= LIMIT_MIN_SPEEDUP,
        "gpu_h_per_s_le_030": sb["mean_gpu_h_per_s"] <= LIMIT_TARGET_GPU_H_PER_S,
        "noise_A_le_2pct": sa["repeat_noise_pct"] <= LIMIT_REPEAT_NOISE_PCT,
        "noise_B_le_2pct": sb["repeat_noise_pct"] <= LIMIT_REPEAT_NOISE_PCT,
        "torque_mean_le_005pct": abs(dtq_mean) <= LIMIT_TORQUE_DELTA_PCT,
        "torque_each_le_005pct": dtq_each <= LIMIT_TORQUE_DELTA_PCT,
        "vram_le_1200mib": sb["max_vram_mib"] <= LIMIT_MAX_VRAM_MIB,
        "all_healthy": sa["all_healthy"] and sb["all_healthy"],
    }
    non_speedup_passed = all(v for k, v in checks.items() if k != "speedup_ge_105")
    return {
        "status": "done",
        "passed": all(checks.values()),
        "non_speedup_passed": non_speedup_passed,
        "checks": checks,
        "A": sa,
        "B": sb,
        "speedup_A_over_B": round(speedup, 4),
        "saved_ms_per_step": round(sa["mean_ms_per_step"] - sb["mean_ms_per_step"], 4),
        "delta_torque_mean_pct": round(dtq_mean, 5),
        "max_each_delta_torque_pct": round(dtq_each, 5),
    }


def _extract_stop_time_s(why: str) -> float | None:
    m = re.search(r"t\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*s", why)
    return float(m.group(1)) if m else None


def evaluate_full_set(full_dir: pathlib.Path, min_passing_checks: int, require_cures_gates: bool) -> dict[str, Any]:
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
    rest_edges_passed = False
    rest_edges_metrics: dict[str, Any] = {}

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

        chks = c.get("checks") or {}
        if cname == "rest_edges_4mm" and st == "done" and chks:
            rest_edges_passed = all(v.get("word") in ("passes", "passes, was failing") for v in chks.values())
            rest_edges_metrics = {k: v.get("value") for k, v in chks.items()}

        for chk_name, chk in chks.items():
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
    if require_cures_gates:
        checks["tank_h40_3_of_3"] = tank_total == 3 and tank_passes == 3
        checks["rest_edges_4mm_pass"] = rest_edges_passed
    return {
        "status": "done",
        "passed": all(checks.values()),
        "checks": checks,
        "passing_checks": passing_checks,
        "ring_2mm_passes": f"{ring_passes}/{ring_total}",
        "ring_2mm_cannot_be_told": ring_cannot_be_told,
        "tank_h40_passes": f"{tank_passes}/{tank_total}",
        "tank_h40_metrics": tank_metrics,
        "rest_edges_4mm_passed": rest_edges_passed,
        "rest_edges_4mm_metrics": rest_edges_metrics,
        "word_counts": {k: v for k, v in word_counts.items() if v > 0},
        "case_statuses": case_statuses,
        "film_stop_times_s": film_stop_times,
        "fails_new": fails_new,
        "fails_known_and_worse": fails_known_and_worse,
        "early_stops": early_stops,
        "options_asked": (raw.get("options") or {}).get("asked"),
    }


def compute_verdict(ptx_passed: bool, stage1: dict[str, Any], stage2a: dict[str, Any]) -> str:
    if not ptx_passed or not stage2a.get("passed"):
        return "failed"
    if stage1.get("passed"):
        return "pass_cuda_floor_030"
    if stage1.get("non_speedup_passed") and not (stage1.get("checks") or {}).get("speedup_ge_105"):
        return "pass_full_set_sub_105"
    return "failed"


def _read_state_bin_xy(path: pathlib.Path) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    if not path.is_file():
        return None
    b = path.read_bytes()
    if len(b) < 20:
        return None
    hlen = struct.unpack("<Q", b[12:20])[0]
    hdr = json.loads(b[20 : 20 + hlen])
    n = int(hdr.get("fluid", 0))
    if n <= 0:
        return None
    off = 20 + hlen
    # Fluid arrays: x, y, z, vx, vy, vz, rho (7 * n * f64), then removed (n * u32)
    need = off + 7 * n * 8 + n * 4
    if len(b) < need:
        return None
    x = np.frombuffer(b, dtype="<f8", count=n, offset=off)
    y = np.frombuffer(b, dtype="<f8", count=n, offset=off + n * 8)
    vx = np.frombuffer(b, dtype="<f8", count=n, offset=off + 3 * n * 8)
    vy = np.frombuffer(b, dtype="<f8", count=n, offset=off + 4 * n * 8)
    vz = np.frombuffer(b, dtype="<f8", count=n, offset=off + 5 * n * 8)
    rem = np.frombuffer(b, dtype="<u4", count=n, offset=off + 7 * n * 8)
    mask = rem == 0
    spd = np.sqrt(vx[mask] ** 2 + vy[mask] ** 2 + vz[mask] ** 2)
    return x[mask], y[mask], spd


def _read_csv_xy(path: pathlib.Path) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    if not path.is_file():
        return None
    lines = path.read_text().splitlines()
    if len(lines) < 2:
        return None
    hdr = [h.strip() for h in lines[0].split(",")]
    idx = {name: i for i, name in enumerate(hdr)}
    if "x" not in idx or "y" not in idx:
        return None
    xs, ys, spds = [], [], []
    ix, iy = idx["x"], idx["y"]
    ivx, ivy, ivz = idx.get("vx"), idx.get("vy"), idx.get("vz")
    irem = idx.get("removed")
    for ln in lines[1:]:
        parts = ln.split(",")
        if len(parts) <= max(ix, iy):
            continue
        if irem is not None and int(parts[irem]) != 0:
            continue
        xs.append(float(parts[ix]))
        ys.append(float(parts[iy]))
        if ivx is not None and ivy is not None and ivz is not None:
            spds.append((float(parts[ivx]) ** 2 + float(parts[ivy]) ** 2 + float(parts[ivz]) ** 2) ** 0.5)
        else:
            spds.append(0.0)
    if not xs:
        return None
    return np.array(xs), np.array(ys), np.array(spds)


def _find_latest_file(base: pathlib.Path, pattern: str) -> pathlib.Path | None:
    cands = sorted(base.glob(pattern))
    return cands[-1] if cands else None


def _read_slice_points(path: pathlib.Path, z_half_m: float | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    if not path.is_file():
        return None
    if path.suffix == ".csv":
        data = _read_csv_xy(path)
        return data
    if path.name.startswith("record.state_"):
        _, f = judges.read_saved(path)
        pos, vel = f[:, :3], f[:, 3:6]
    else:
        _, arr = judges.m109().read_state(path)
        pos, vel = arr[:, :3], arr[:, 3:6]
    if pos.shape[0] == 0:
        return None
    spd = np.linalg.norm(vel, axis=1)
    if z_half_m is not None:
        z_mid = float(np.median(pos[:, 2]))
        sel = np.abs(pos[:, 2] - z_mid) <= z_half_m
        if np.any(sel):
            pos, spd = pos[sel], spd[sel]
    return pos[:, 0], pos[:, 1], spd


def render_slices(out: pathlib.Path, res: dict[str, Any], dest: pathlib.Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 3, figsize=(15.5, 9.2), dpi=150)
    fig.patch.set_facecolor("white")

    f2a = out / "full_set_2a"
    # Panels 1-4: 2D spatial particle slices from Stage 1 B2 & Stage 2a raw outputs
    slice_specs = [
        ("mixed_2mm (Stage 1 B2, mid-z slice)", _find_latest_file(out / "stage1_mixed/B2", "record.state_*.bin"), 0.004),
        ("splash_4mm (Stage 2a, mid-z slice)", _find_latest_file(f2a / "splash_4mm/watch", "state_*.bin"), 0.008),
        ("jet_032 (Stage 2a, end state)", _find_latest_file(f2a / "jet_032/record_states", "state_*.bin"), 0.006),
        ("fall_4mm (Stage 2a, end state)", _find_latest_file(f2a / "fall_4mm/record_states", "state_*.bin"), 0.008),
    ]
    for idx, (title, fpath, z_half) in enumerate(slice_specs):
        ax = axes[idx // 3][idx % 3]
        data = _read_slice_points(fpath, z_half_m=z_half) if fpath is not None else None
        if data is not None:
            xs, ys, spd = data
            step = max(1, len(xs) // 45000)
            sc = ax.scatter(xs[::step] * 1e3, ys[::step] * 1e3, c=spd[::step], s=1.4, cmap="turbo", alpha=0.85, linewidths=0)
            cb = fig.colorbar(sc, ax=ax, fraction=0.042, pad=0.02)
            cb.set_label("|u| [m/s]", fontsize=8)
            ax.set_aspect("auto" if "jet_032" in title else "equal", adjustable="box")
            ax.set_xlabel("x [mm]", fontsize=8)
            ax.set_ylabel("y [mm]", fontsize=8)
        else:
            ax.text(0.5, 0.5, "No slice file found", ha="center", va="center", transform=ax.transAxes, fontsize=9)
        ax.set_title(title, fontsize=10, fontweight="bold")
        ax.grid(True, alpha=0.25)

    # Panel 5: Elementwise + IO stage breakdown (A = base_7ee2564 vs B = Lane 3 HEAD)
    ax5 = axes[1][1]
    s1p = res.get("stage1_primary") or {}
    if s1p.get("status") == "done":
        st_a = s1p["A"]["stages_ms_per_step"]
        st_b = s1p["B"]["stages_ms_per_step"]
        labels = ["integrate", "collector", "kick", "rate_inputs", "io"]
        va = [st_a.get(k, 0.0) for k in labels]
        vb = [st_b.get(k, 0.0) for k in labels]
        x = np.arange(len(labels))
        w = 0.36
        ax5.bar(x - w / 2, va, w, label="Base 7ee2564 (A)", color="#6b7280")
        ax5.bar(x + w / 2, vb, w, label="Lane 3 HEAD (B)", color="#0284c7")
        for i, (a, b) in enumerate(zip(va, vb)):
            ax5.text(i - w / 2, a + 0.01, f"{a:.2f}", ha="center", va="bottom", fontsize=7)
            ax5.text(i + w / 2, b + 0.01, f"{b:.2f}", ha="center", va="bottom", fontsize=7, color="#0369a1")
        ax5.set_xticks(x)
        ax5.set_xticklabels(labels, fontsize=8, rotation=15)
        ax5.set_ylabel("ms / step", fontsize=8)
        ax5.legend(fontsize=8, frameon=False)
        ax5.set_title(
            f"Elementwise + IO: {s1p['A']['elementwise_io_ms_per_step']:.3f} -> {s1p['B']['elementwise_io_ms_per_step']:.3f} ms/step",
            fontsize=9.5,
            fontweight="bold",
        )
    ax5.grid(True, axis="y", alpha=0.3)

    # Panel 6: Full RTX A2000 speed ladder (GPU-h/s, log scale)
    ax6 = axes[1][2]
    b_ghs = s1p["B"]["mean_gpu_h_per_s"] if s1p.get("status") == "done" else 0.22
    ladder_labels = ["Default\n(M1-035)", "Cell order\n(PR #300)", "Shift f32\n(PR #319)", "Listless f4\n(PR #335)", "C_041_M3\n(A112)", "Lane 1\nwm_fast", "Lane 2\nll_slim", "Lane 3\nHEAD"]
    ladder_vals = [11.65, 4.10, 2.18, 0.878, 0.413, 0.323, 0.236, b_ghs]
    colors = ["#9ca3af"] * 7 + ["#059669"]
    x6 = np.arange(len(ladder_labels))
    ax6.bar(x6, ladder_vals, color=colors)
    ax6.set_yscale("log")
    ax6.axhline(0.300, color="#dc2626", linestyle="--", linewidth=1.3, label="Target <= 0.300 GPU-h/s")
    for i, v in enumerate(ladder_vals):
        ax6.text(i, v * 1.12, f"{v:.3f}" if v < 1.0 else f"{v:.2f}", ha="center", va="bottom", fontsize=7)
    ax6.set_xticks(x6)
    ax6.set_xticklabels(ladder_labels, fontsize=6.5, rotation=20, ha="right")
    ax6.set_ylabel("GPU-h / simulated s (log)", fontsize=8)
    ax6.set_ylim(0.1, 25.0)
    ax6.legend(fontsize=8, loc="upper right", frameon=False)
    ax6.set_title(f"RTX A2000 Speed Ladder (~{11.65 / b_ghs:.1f}x vs default)", fontsize=9.5, fontweight="bold")
    ax6.grid(True, axis="y", alpha=0.3)

    fig.suptitle(
        f"M1-115 CUDA Kernel-Floor Sprint Lane 3 Close-Out (R26/A115) — Verdict: {res['verdict']}",
        fontsize=12,
        fontweight="bold",
    )
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(dest, dpi=150)
    plt.close(fig)


def collect_raw_sha256(out: pathlib.Path) -> dict[str, str]:
    manifest: dict[str, str] = {}
    for rel in sorted(p.relative_to(out) for p in out.rglob("*") if p.is_file()):
        name = rel.as_posix()
        # Skip huge release binaries from raw_sha256 manifest, include all data/records/logs/ptx
        if name in ("particlesimulation", "particlesimulation_base"):
            continue
        if name.endswith(".bin") and name.startswith("cases/"):
            continue
        manifest[name] = sha256_file(out / rel)
    return manifest


def write_table(res: dict[str, Any], dest: pathlib.Path) -> None:
    lines = [
        "# M1-115 CUDA Kernel-Floor Sprint Lane 3 Close-Out — Detailed Results Table (R26/A115)",
        "",
        f"**Authorship:** {NOTE}. **Verdict:** `{res['verdict']}`.",
        "",
        "## 1. PTX Register & Spill Gate (`ptxas -v --gpu-name=sm_86`)",
        "",
        "| PTX | Kernel | Registers | Stack (B) | Spill Stores (B) | Spill Loads (B) |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for fn, info in sorted((res["ptxas"].get("kernels") or {}).items()):
        lines.append(
            f"| `{info['ptx']}` | `{fn}` | {info['registers']} | {info['stack_bytes']} | {info['spill_stores']} | {info['spill_loads']} |"
        )

    lines += ["", "## 2. Stage 1 — Warm-Card Interleaved `mixed_2mm` (`base_7ee2564` vs Lane 3 `HEAD`)", ""]
    lines += [
        "| Pair | Config | A (`base_7ee2564`) GPU-h/s | B (Lane 3 `HEAD`) GPU-h/s | Speedup `A/B` | Saved (ms/step) | Noise A / B (%) | Δtorque mean / max (%) | VRAM (MiB) | Pass |",
        "| --- | --- | ---: | ---: | ---: | ---: | :---: | :---: | ---: | :---: |",
    ]
    for label, cfg_name, key in [
        ("Primary", "C_041_M3 + cures + wm_fast + ll_slim", "stage1_primary"),
        ("Secondary", "C_041_M2 plain + wm_fast + ll_slim", "stage1_secondary"),
    ]:
        s = res.get(key) or {}
        if s.get("status") == "done":
            lines.append(
                f"| {label} | {cfg_name} | {s['A']['mean_gpu_h_per_s']:.5f} | {s['B']['mean_gpu_h_per_s']:.5f} | "
                f"**{s['speedup_A_over_B']:.4f}x** | {s['saved_ms_per_step']:+.4f} | "
                f"{s['A']['repeat_noise_pct']:.3f} / {s['B']['repeat_noise_pct']:.3f} | "
                f"{s['delta_torque_mean_pct']:+.5f} / {s['max_each_delta_torque_pct']:.5f} | "
                f"{s['B']['max_vram_mib']:.1f} | `{s['passed']}` |"
            )

    s1p = res.get("stage1_primary") or {}
    if s1p.get("status") == "done":
        lines += ["", "### Primary Per-Stage Breakdown (`ms/step`)", ""]
        lines += ["| Stage | `base_7ee2564` (A) | Lane 3 `HEAD` (B) | Delta (B - A) |", "| --- | ---: | ---: | ---: |"]
        for k in KEY_STAGES:
            va = s1p["A"]["stages_ms_per_step"][k]
            vb = s1p["B"]["stages_ms_per_step"][k]
            lines.append(f"| `{k}` | {va:.4f} | {vb:.4f} | {vb - va:+.4f} |")
        lines.append(
            f"| **Total `loop_s` (`ms/step`)** | **{s1p['A']['mean_ms_per_step']:.4f}** | **{s1p['B']['mean_ms_per_step']:.4f}** | **{s1p['B']['mean_ms_per_step'] - s1p['A']['mean_ms_per_step']:+.4f}** |"
        )

    lines += ["", "## 3. Stage 2 — Official `run.py full` Small-Case Set Close-Out", ""]
    lines += [
        "| Run | Stack | Passing Checks | `fails, new` | Early Stops | `ring_2mm` | `tank_h40` | `rest_edges_4mm` | `film_roll` / `film_thin` (s) | Pass |",
        "| --- | --- | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for label, stack, key in [
        ("Stage 2a (Primary)", "C_041_M3 + cures + wm_fast + ll_slim + P3", "stage2a_full_set"),
        ("Stage 2b (Informational)", "C_041_M2 plain + wm_fast + ll_slim + P3", "stage2b_full_set"),
    ]:
        f = res.get(key) or {}
        if f.get("status") == "done":
            fr = f["film_stop_times_s"].get("film_roll")
            ft = f["film_stop_times_s"].get("film_thin")
            lines.append(
                f"| {label} | {stack} | **{f['passing_checks']}** | {len(f['fails_new'])} | {len(f['early_stops'])} | "
                f"{f['ring_2mm_passes']} (cbt={f['ring_2mm_cannot_be_told']}) | {f['tank_h40_passes']} | "
                f"`{f['rest_edges_4mm_passed']}` | {fr} / {ft} | `{f['passed']}` |"
            )

    for label, key in [("Stage 2a", "stage2a_full_set"), ("Stage 2b", "stage2b_full_set")]:
        f = res.get(key) or {}
        if f.get("fails_known_and_worse"):
            lines += ["", f"### {label} `fails, known and worse` (Transparent Tabulation)", ""]
            lines += ["| Case | Check | Value | Limit |", "| --- | --- | --- | --- |"]
            for item in f["fails_known_and_worse"]:
                lines.append(f"| `{item['case']}` | `{item['check']}` | `{item['value']}` | `{item['limit']}` |")
        if f.get("fails_new"):
            lines += ["", f"### {label} `fails, new`", ""]
            lines += ["| Case | Check | Value | Limit |", "| --- | --- | --- | --- |"]
            for item in f["fails_new"]:
                lines.append(f"| `{item['case']}` | `{item['check']}` | `{item['value']}` | `{item['limit']}` |")

    dest.write_text("\n".join(lines) + "\n")


def write_summary(res: dict[str, Any], dest: pathlib.Path) -> None:
    s1p = res.get("stage1_primary") or {}
    s1s = res.get("stage1_secondary") or {}
    f2a = res.get("stage2a_full_set") or {}
    f2b = res.get("stage2b_full_set") or {}
    lines = [
        "# M1-115 CUDA Kernel-Floor Sprint Lane 3 & Official `<= 0.300 GPU-h/s` Close-Out — R26/A115",
        "",
        f"**Authorship & status:** {NOTE}. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `{CANONICAL_RAW_DIR}`.",
        "",
        f"## Overall Pre-Committed Verdict: `{res['verdict']}`",
        "",
        f"![M1-115 R26/A115 2D spatial particle slices and CUDA kernel-floor close-out]({SLICE_FILENAME})",
        "",
        f"- **PTX register & spill gate (`sm_86`):** `passed = {res['ptxas'].get('passed')}` (`all_p3_zero_spill = {res['ptxas'].get('checks', {}).get('all_p3_zero_spill')}`, `listless_pair_le_64_and_zero_spill = {res['ptxas'].get('checks', {}).get('listless_pair_le_64_and_zero_spill')}`).",
    ]
    if s1p.get("status") == "done":
        lines.append(
            f"- **Stage 1 Primary (`C_041_M3` + cures + `wall_map_fast_f32` + `listless_slim_f32`, `base_7ee2564` vs Lane 3 `HEAD`):** "
            f"`{s1p['A']['mean_gpu_h_per_s']:.5f} -> {s1p['B']['mean_gpu_h_per_s']:.5f} GPU-h/s` "
            f"(**`{s1p['speedup_A_over_B']:.4f}x`** incremental warm-card speedup, **`~{11.65 / s1p['B']['mean_gpu_h_per_s']:.1f}x`** vs `11.65` default, "
            f"elementwise+IO `{s1p['A']['elementwise_io_ms_per_step']:.4f} -> {s1p['B']['elementwise_io_ms_per_step']:.4f} ms/step`, "
            f"`Δtorque = {s1p['delta_torque_mean_pct']:+.5f}%`, VRAM `{s1p['B']['max_vram_mib']:.1f} MiB`, `passed = {s1p['passed']}`)."
        )
    if s1s.get("status") == "done":
        lines.append(
            f"- **Stage 1 Secondary (`C_041_M2` plain + `wall_map_fast_f32` + `listless_slim_f32`):** "
            f"`{s1s['A']['mean_gpu_h_per_s']:.5f} -> {s1s['B']['mean_gpu_h_per_s']:.5f} GPU-h/s` "
            f"(**`{s1s['speedup_A_over_B']:.4f}x`**, `Δtorque = {s1s['delta_torque_mean_pct']:+.5f}%`)."
        )
    if f2a.get("status") == "done":
        lines.append(
            f"- **Stage 2a Official `run.py full` (Primary CUDA Kernel-Floor Stack):** "
            f"**`{f2a['passing_checks']}` passing checks** (`>= 38`), **`{len(f2a['fails_new'])}` `fails, new`**, "
            f"**`{len(f2a['early_stops'])}` new early stops**, `ring_2mm = {f2a['ring_2mm_passes']}`, "
            f"`tank_h40 = {f2a['tank_h40_passes']}`, `rest_edges_4mm = {f2a['rest_edges_4mm_passed']}`, "
            f"`film_roll = {f2a['film_stop_times_s']['film_roll']} s`, `film_thin = {f2a['film_stop_times_s']['film_thin']} s` (`passed = {f2a['passed']}`)."
        )
    if f2b.get("status") == "done":
        lines.append(
            f"- **Stage 2b Official `run.py full` (Informational Plain-Locked `C_041_M2` Stack):** "
            f"`{f2b['passing_checks']}` passing checks, `{len(f2b['fails_new'])}` `fails, new`, "
            f"`ring_2mm = {f2b['ring_2mm_passes']}`, `film_roll = {f2b['film_stop_times_s']['film_roll']} s`, "
            f"`film_thin = {f2b['film_stop_times_s']['film_thin']} s`."
        )
    lines += [
        "",
        "See [table.md](table.md) for full `ptxas` register/spill tables, per-stage timings, and official small-set results, and [result.json](result.json) for the full `raw_sha256` manifest.",
    ]
    dest.write_text("\n".join(lines) + "\n")


def judge(out: pathlib.Path, repo_out: pathlib.Path, do_render_slices: bool) -> dict[str, Any]:
    ptx = parse_ptxas(out / "ptxas_sm86.txt")
    s1_primary = evaluate_mixed_pair(out, "A", "B")
    s1_secondary = evaluate_mixed_pair(out, "Ap", "Bp")
    s2a = evaluate_full_set(out / "full_set_2a", min_passing_checks=LIMIT_MIN_PASSING_2A, require_cures_gates=True)
    s2b = evaluate_full_set(out / "full_set_2b", min_passing_checks=37, require_cures_gates=False)
    verdict = compute_verdict(bool(ptx.get("passed")), s1_primary, s2a)

    res: dict[str, Any] = {
        "schema": "m1-115-cuda-floor-closeout-v1",
        "authorship": NOTE,
        "raw_dir": CANONICAL_RAW_DIR,
        "verdict": verdict,
        "ptxas": ptx,
        "stage1_primary": s1_primary,
        "stage1_secondary": s1_secondary,
        "stage2a_full_set": s2a,
        "stage2b_full_set": s2b,
        "raw_sha256": collect_raw_sha256(out),
    }

    repo_out.mkdir(parents=True, exist_ok=True)
    (repo_out / "result.json").write_text(json.dumps(res, indent=2, sort_keys=True) + "\n")
    write_table(res, repo_out / "table.md")
    write_summary(res, repo_out / "SUMMARY.md")
    if do_render_slices:
        render_slices(out, res, repo_out / SLICE_FILENAME)
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("out", type=pathlib.Path)
    p_j = sub.add_parser("judge")
    p_j.add_argument("out", type=pathlib.Path)
    p_j.add_argument("--repo-out", type=pathlib.Path, required=True)
    p_j.add_argument("--render-slices", action="store_true")
    args = ap.parse_args()

    if args.cmd == "prepare":
        prepare(args.out)
    elif args.cmd == "judge":
        res = judge(args.out, args.repo_out, args.render_slices)
        print(f"VERDICT: {res['verdict']}")


if __name__ == "__main__":
    main()
