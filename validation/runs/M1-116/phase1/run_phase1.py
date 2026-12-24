#!/usr/bin/env python3
"""M1-116 Phase 1 (R26/A131) GPU validation runner: parity, memory/scale, and throughput.

LLM-built, not expert-reviewed. Run under a `gq run -c gpu.a2000` lease.
Raw outputs (>100 kB) are stored under /work/particlesimulation-data/validation/runs/M1-116/phase1/.
Summaries stay in git under validation/runs/M1-116/phase1/.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
from typing import Any

REPO = pathlib.Path(__file__).resolve().parents[4]
OUT_GIT = REPO / "validation/runs/M1-116/phase1"
RAW_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-116/phase1")
BIN = REPO / "target/release/particlesimulation"

CUDA_FLOOR_030 = {
    "exact_wall_map": True,
    "wall_map_reach_test": True,
    "wall_map_half": True,
    "wall_map_fast_f32": True,
    "wall_map_pinch_relief": True,
    "listless_float4": True,
    "listless_slim_f32": True,
    "shift_single_precision": True,
    "precision": "f32",
    "cfl": 0.41,
    "reorder_every": 1000,
}


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def gpu_telemetry() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=index,name,uuid,clocks.gr,clocks.mem,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        rows = []
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 8:
                rows.append(
                    {
                        "index": int(parts[0]),
                        "name": parts[1],
                        "uuid": parts[2],
                        "graphics_clock_mhz": int(parts[3]),
                        "mem_clock_mhz": int(parts[4]),
                        "temp_c": int(parts[5]),
                        "mem_used_mib": int(parts[6]),
                        "mem_total_mib": int(parts[7]),
                    }
                )
        return {"cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"), "gpus": rows}
    except Exception as e:
        return {"error": str(e)}


def run_timed(cmd: list[str], cwd: pathlib.Path = REPO) -> dict[str, Any]:
    """Run command and capture exact child peak host RSS via Linux wait4(2) `ru_maxrss`."""
    t0 = time.monotonic()
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None and proc.stderr is not None
    # Drain pipes using communicate-equivalent threads or read after wait? Read concurrently to avoid pipe deadlock.
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_out = ex.submit(proc.stdout.read)
        f_err = ex.submit(proc.stderr.read)
        _, status, rusage = os.wait4(proc.pid, 0)
        stdout = f_out.result()
        stderr = f_err.result()
    proc.returncode = os.waitstatus_to_exitcode(status)
    wall_s = time.monotonic() - t0
    rss_kb = rusage.ru_maxrss  # kilobytes on Linux
    if proc.returncode != 0:
        raise RuntimeError(
            f"Command failed (rc={proc.returncode}): {' '.join(cmd)}\nSTDOUT:\n{stdout[-2000:]}\nSTDERR:\n{stderr[-2000:]}"
        )
    return {
        "wall_s": round(wall_s, 4),
        "peak_host_rss_mib": round(rss_kb / 1024.0, 2),
        "stdout_tail": stdout.strip().splitlines()[-5:],
    }


def make_base_cases() -> dict[str, dict[str, Any]]:
    scheme = json.loads((REPO / "validation/runs/M1-035/SCHEME.json").read_text())
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(
            [
                sys.executable,
                "-I",
                str(REPO / "validation/runs/M1-035/make_cases.py"),
                str(REPO),
                str(REPO / "validation/runs/M1-035/SCHEME.json"),
                td,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        out = {}
        for name in ("base_2mm", "base_1.5mm"):
            out[name] = json.loads((pathlib.Path(td) / f"{name}.json").read_text())
    # M1-035 base_1.0mm matching validation/runs/M1-036/PREFLIGHT.md §2
    b10 = copy.deepcopy(out["base_1.5mm"])
    b10["scene"]["spacing_m"] = 0.001
    b10["scene"]["max_particles"] = 4000000
    b10["scene"]["wcsph"].update(CUDA_FLOOR_030)
    b10["scene"]["wcsph"]["density_reset_two_sided"] = False
    out["base_1.0mm"] = b10
    return out


def make_casing_case(spacing_m: float, end_time_s: float, wcsph_extra: dict[str, Any]) -> dict[str, Any]:
    """Target casing Outside interior (420 x 440 x 260 mm, M1-113 baseline ~7.38 L oil)."""
    wcsph = {
        "exact_wall_map": True,
        "wall_map_reach_test": True,
        "wall_map_guard": True,
        "wall_map_ksum_lattice": True,
        "wall_map_corner_exact_normal": True,
        "wall_map_corner_convex_only": True,
        "shift_wall_tangent_exact_normal": True,
        "density_diffusion_delta": 0.1,
        "density_follows_shift": "none",
        "density_rate_from_new_velocity": True,
        "density_reset_interval_steps": 100,
        "density_reset_relaxation": 0.02,
        "density_reset_two_sided": False,
        "particle_shifting": 2.0,
        "precision": "f32",
        "riemann_dissipation_limiter": True,
        "tensile_pressure_floor_pa": -100000.0,
        "wall_dissipation_normal_only": True,
        "wall_density_prescribed_velocity": True,
        "wall_pressure": "pair",
        "h_ratio": 1.5,
        "cfl": 0.41,
        "viscosity_pa_s": 0.08208,
        "end_time_s": end_time_s,
    }
    wcsph.update(wcsph_extra)
    return {
        "scene": {
            "spacing_m": spacing_m,
            "density_kg_m3": 864.0,
            "sound_speed_m_s": 25.0,
            "fill_height_m": 0.068,
            "clearance_spacings": 0.5,
            "max_particles": 4000000,
            "sample_every_steps": 200,
            "housing": {
                "size_m": [0.420, 0.440, 0.260],
            },
            "bodies": [
                {
                    "label": "shaft_stub",
                    "shape": {
                        "cylinder": {
                            "centre_m": [0.210, 0.220, 0.130],
                            "radius_m": 0.045,
                            "length_m": 0.200,
                        }
                    },
                    "omega_rad_s": 0.0,
                    "ramp_s": 0.0,
                }
            ],
            "wcsph": wcsph,
        }
    }


def strip_nondet_fields(rec: dict[str, Any]) -> dict[str, Any]:
    """Remove timing, memory, path, and sparse-metadata fields for byte-identity parity diff."""
    r = copy.deepcopy(rec)
    for k in ("unix_time_s", "case_fnv1a64", "code_revision", "case_path", "device"):
        r.pop(k, None)
    if "case" in r and isinstance(r["case"], dict):
        sc_case = r["case"].get("scene", r["case"])
        if isinstance(sc_case, dict) and isinstance(sc_case.get("wcsph"), dict):
            sc_case["wcsph"].pop("wall_map_sparse", None)
    if "scene" in r and isinstance(r["scene"], dict):
        sc = r["scene"]
        sc.pop("performance", None)
        sc.pop("saved_states", None)
        if isinstance(sc.get("circulation"), dict):
            sc["circulation"].pop("particle_steps_per_s", None)
        if "wall_map" in sc and isinstance(sc["wall_map"], dict):
            sc["wall_map"].pop("sparse", None)
            sc["wall_map"].pop("bytes", None)
            if "maps" in sc["wall_map"] and isinstance(sc["wall_map"]["maps"], list):
                for m in sc["wall_map"]["maps"]:
                    m.pop("sparse", None)
                    m.pop("bytes", None)
    return r


def extract_metrics(rec: dict[str, Any], timed: dict[str, Any]) -> dict[str, Any]:
    sc = rec.get("scene", rec)
    perf = sc.get("performance", {})
    wm = sc.get("wall_map", {})
    acc = sc.get("acceptance", {})
    circ = sc.get("circulation", {}) or {}
    ledger = circ.get("ledger")
    inside = {
        "housing_walls": sc.get("fluid_inside_housing_walls_end"),
        "bodies": sc.get("fluid_inside_bodies_end"),
    }
    return {
        "steps_done": sc.get("steps_done") or sc.get("steps"),
        "dt_s": sc.get("dt_s"),
        "end_time_s": sc.get("end_time_s"),
        "n_fluid": rec.get("particle_count", sc.get("initial_state", {}).get("fluid_particles")),
        "acceptance_pass": acc.get("pass"),
        "stopped": sc.get("stopped"),
        "wall_map_bytes": wm.get("bytes"),
        "wall_map_sparse": wm.get("sparse"),
        "wall_map_bodies": wm.get("maps"),
        "peak_device_memory_mib": perf.get("peak_device_memory_mib"),
        "peak_host_rss_mib": timed.get("peak_host_rss_mib"),
        "total_wall_s": timed.get("wall_s"),
        "solver_wall_s": perf.get("wall_time_s", perf.get("elapsed_s")),
        "fluid_particle_steps_per_s": perf.get("particle_steps_per_second"),
        "ledger": ledger,
        "inside": inside,
    }


def run_case(
    tag: str,
    case_obj: dict[str, Any],
    extra_args: list[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], pathlib.Path]:
    cdir = RAW_DIR / "cases"
    rdir = RAW_DIR / "records" / tag
    cdir.mkdir(parents=True, exist_ok=True)
    rdir.mkdir(parents=True, exist_ok=True)
    case_path = cdir / f"{tag}.json"
    rec_path = rdir / f"{tag}.json"
    case_path.write_text(json.dumps(case_obj, indent=2) + "\n")
    cmd = [str(BIN), "run", str(case_path), "--out", str(rec_path)]
    if extra_args:
        cmd.extend(extra_args)
    print(f"[run] {tag} ...", flush=True)
    timed = run_timed(cmd)
    rec = json.loads(rec_path.read_text())
    return rec, timed, rec_path


def deep_leaf_diffs(a: Any, b: Any, path: str = "", limit: int = 20) -> tuple[int, float, list[dict[str, Any]]]:
    """Return (total_leaf_diffs, max_abs_numeric_diff, sample_diffs) without dumping large subtrees."""
    total = 0
    max_abs = 0.0
    sample: list[dict[str, Any]] = []

    def walk(x: Any, y: Any, p: str) -> None:
        nonlocal total, max_abs
        if type(x) != type(y):
            total += 1
            max_abs = float("inf")
            if len(sample) < limit:
                sample.append({"path": p, "dense": repr(x)[:120], "sparse": repr(y)[:120]})
            return
        if isinstance(x, dict):
            for k in sorted(set(x) | set(y)):
                if x.get(k) != y.get(k):
                    walk(x.get(k), y.get(k), f"{p}.{k}" if p else str(k))
            return
        if isinstance(x, list):
            if len(x) != len(y):
                total += 1
                max_abs = float("inf")
                if len(sample) < limit:
                    sample.append({"path": p, "dense": f"len={len(x)}", "sparse": f"len={len(y)}"})
                return
            for i, (xi, yi) in enumerate(zip(x, y)):
                if xi != yi:
                    walk(xi, yi, f"{p}[{i}]")
            return
        if x != y:
            total += 1
            if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                max_abs = max(max_abs, abs(float(x) - float(y)))
            else:
                max_abs = float("inf")
            if len(sample) < limit:
                sample.append({"path": p, "dense": x, "sparse": y})

    walk(a, b, path)
    return total, max_abs, sample


def diff_parity_pair(parity: dict[str, Any], path_key: str) -> None:
    if f"{path_key}_dense" not in parity or f"{path_key}_sparse" not in parity:
        return
    rd = json.loads(pathlib.Path(parity[f"{path_key}_dense"]["record_path"]).read_text())
    rs = json.loads(pathlib.Path(parity[f"{path_key}_sparse"]["record_path"]).read_text())
    sd = strip_nondet_fields(rd)
    ss = strip_nondet_fields(rs)
    identical = sd == ss
    n_leaf, max_abs, sample = deep_leaf_diffs(sd, ss) if not identical else (0, 0.0, [])
    diff_scene_keys = sorted(
        k for k in set(sd.get("scene", {})) | set(ss.get("scene", {})) if sd.get("scene", {}).get(k) != ss.get("scene", {}).get(k)
    )
    parity[f"{path_key}_diff"] = {
        "byte_identical_stripped": identical,
        "leaf_diff_count": n_leaf,
        "max_abs_leaf_diff": max_abs,
        "diff_scene_keys": diff_scene_keys,
        "sample_diffs": sample[:10],
    }
    print(f"[parity] {path_key}: byte_identical_stripped={identical} (leaf_diffs={n_leaf}, max_abs={max_abs:.3e})", flush=True)


def stage_parity(results: dict[str, Any], which: str = "both") -> None:
    bases = make_base_cases()
    parity = results.get("parity", {})

    # Path A: Locked M1-035 baseline (wall_map.cu, f32 maps, reach_test=true) to 0.30 s
    if which in ("both", "locked"):
        for mode, sparse in (("dense", False), ("sparse", True)):
            c = copy.deepcopy(bases["base_2mm"])
            c["scene"]["wcsph"]["wall_map_reach_test"] = True
            c["scene"]["wcsph"]["wall_map_sparse"] = sparse
            tag = f"parity_base2mm_locked_{mode}"
            rec, timed, rec_path = run_case(tag, c, ["--end-time", "0.30", "--save-every", "0.30"])
            parity[f"locked_{mode}"] = {
                "metrics": extract_metrics(rec, timed),
                "record_path": str(rec_path),
                "telemetry": gpu_telemetry(),
            }
        diff_parity_pair(parity, "locked")

    # Path B: cuda-floor-030 fast path (wall_map_fast_f32 + wall_map_half + listless_float4) to 0.30 s
    if which in ("both", "fast"):
        for mode, sparse in (("dense", False), ("sparse", True)):
            c = copy.deepcopy(bases["base_2mm"])
            c["scene"]["wcsph"].update(CUDA_FLOOR_030)
            c["scene"]["wcsph"]["density_reset_two_sided"] = False
            c["scene"]["wcsph"]["wall_map_sparse"] = sparse
            tag = f"parity_base2mm_fast030_{mode}"
            rec, timed, rec_path = run_case(tag, c, ["--end-time", "0.30", "--save-every", "0.30"])
            parity[f"fast030_{mode}"] = {
                "metrics": extract_metrics(rec, timed),
                "record_path": str(rec_path),
                "telemetry": gpu_telemetry(),
            }
        diff_parity_pair(parity, "fast030")

    results["parity"] = parity


def stage_scale(results: dict[str, Any]) -> None:
    bases = make_base_cases()
    scale = {}

    # 1. base_1.5mm: dense f32 vs sparse f32 vs sparse f16 (100 steps ~ 0.00051 s)
    for tag, sparse, half in (
        ("scale_base15mm_dense_f32", False, False),
        ("scale_base15mm_sparse_f32", True, False),
        ("scale_base15mm_sparse_f16", True, True),
    ):
        c = copy.deepcopy(bases["base_1.5mm"])
        c["scene"]["wcsph"]["wall_map_reach_test"] = True
        c["scene"]["wcsph"]["wall_map_sparse"] = sparse
        c["scene"]["wcsph"]["wall_map_half"] = half
        rec, timed, rec_path = run_case(tag, c, ["--end-time", "0.00055"])
        scale[tag] = {"metrics": extract_metrics(rec, timed), "record_path": str(rec_path)}

    # 2. M1-035 base_1.0mm: --init-only + 100-step GPU run (sparse f16 cuda-floor-030) + sparse f32 measurement
    c10_f16 = copy.deepcopy(bases["base_1.0mm"])
    c10_f16["scene"]["wcsph"]["wall_map_sparse"] = True
    c10_f16["scene"]["wcsph"]["wall_map_half"] = True
    # --init-only check
    rec_init, timed_init, p_init = run_case("scale_base10mm_init_only", c10_f16, ["--init-only"])
    scale["scale_base10mm_init_only"] = {"metrics": extract_metrics(rec_init, timed_init), "record_path": str(p_init)}
    # 100-step GPU run on A2000 12 GB (dt = 5.591 us => 100 steps = 0.00056 s)
    rec_10_f16, timed_10_f16, p_10_f16 = run_case("scale_base10mm_sparse_f16", c10_f16, ["--end-time", "0.00056"])
    scale["scale_base10mm_sparse_f16"] = {
        "metrics": extract_metrics(rec_10_f16, timed_10_f16),
        "record_path": str(p_10_f16),
        "telemetry": gpu_telemetry(),
    }
    c10_f32 = copy.deepcopy(c10_f16)
    c10_f32["scene"]["wcsph"]["wall_map_half"] = False
    rec_10_f32, timed_10_f32, p_10_f32 = run_case("scale_base10mm_sparse_f32", c10_f32, ["--end-time", "0.00012"])
    scale["scale_base10mm_sparse_f32"] = {
        "metrics": extract_metrics(rec_10_f32, timed_10_f32),
        "record_path": str(p_10_f32),
    }

    # 3. Target casing Outside interior (420 x 440 x 260 mm, M1-113) at 2.0 mm: dense vs sparse f32 vs sparse f16
    for tag, sparse, half in (
        ("scale_casing20mm_dense_f32", False, False),
        ("scale_casing20mm_sparse_f32", True, False),
        ("scale_casing20mm_sparse_f16", True, True),
    ):
        extra = dict(CUDA_FLOOR_030)
        extra.pop("reorder_every", None)
        extra["wall_map_sparse"] = sparse
        extra["wall_map_half"] = half
        c = make_casing_case(0.002, 0.005, extra)
        rec, timed, rec_path = run_case(tag, c, ["--end-time", "0.005"])
        scale[tag] = {"metrics": extract_metrics(rec, timed), "record_path": str(rec_path)}

    # 4. Target casing Outside interior (420 x 440 x 260 mm, M1-113) at 1.5 mm (136.4 M virtual nodes):
    #    sparse f16: 1,000 steps on one RTX A2000 12 GB! (h=2.25mm, c0=11.55 m/s => dt ~ 72.6 us => 1000 steps = 0.0726 s)
    #    First run --init-only to read exact dt_s so we hit >= 1,000 steps cleanly.
    extra_15_f16 = dict(CUDA_FLOOR_030)
    extra_15_f16.pop("reorder_every", None)
    extra_15_f16["wall_map_sparse"] = True
    extra_15_f16["wall_map_half"] = True
    c15_f16 = make_casing_case(0.0015, 0.034, extra_15_f16)
    rec_15_init, _, _ = run_case("scale_casing15mm_init_only", c15_f16, ["--init-only"])
    # h = 1.5 * 1.5mm = 2.25mm, c0 = 25.0 m/s, cfl = 0.41 => dt = 0.41 * 0.00225 / (1.1 * 25.0) = 33.545 us => 1014 steps at 0.034 s
    t_1000 = 0.034
    print(f"[scale] casing 1.5mm target end_time={t_1000} s for >=1000 steps", flush=True)
    rec_15_f16, timed_15_f16, p_15_f16 = run_case(
        "scale_casing15mm_sparse_f16_1000steps",
        c15_f16,
        ["--end-time", f"{t_1000}", "--save-every", f"{t_1000}"],
    )
    scale["scale_casing15mm_sparse_f16_1000steps"] = {
        "metrics": extract_metrics(rec_15_f16, timed_15_f16),
        "record_path": str(p_15_f16),
        "telemetry": gpu_telemetry(),
    }
    # Also measure sparse f32 on 1.5 mm casing (50 steps) for f32 vs f16 comparison
    extra_15_f32 = dict(CUDA_FLOOR_030)
    extra_15_f32.pop("reorder_every", None)
    extra_15_f32["wall_map_sparse"] = True
    extra_15_f32["wall_map_half"] = False
    c15_f32 = make_casing_case(0.0015, 0.0018, extra_15_f32)
    rec_15_f32, timed_15_f32, p_15_f32 = run_case(
        "scale_casing15mm_sparse_f32_50steps",
        c15_f32,
        ["--end-time", "0.0018"],
    )
    scale["scale_casing15mm_sparse_f32_50steps"] = {
        "metrics": extract_metrics(rec_15_f32, timed_15_f32),
        "record_path": str(p_15_f32),
    }

    results["scale"] = scale


def stage_throughput(results: dict[str, Any]) -> None:
    bases = make_base_cases()
    throughput = {}

    for stack_name, extra_wcsph, end_t in (
        ("base2mm_locked_wall_map_cu", {"wall_map_reach_test": True}, "0.025"),
        ("base2mm_cuda_floor_030", {**CUDA_FLOOR_030, "density_reset_two_sided": False}, "0.050"),
    ):
        # Warm-up run (discarded)
        c_warm = copy.deepcopy(bases["base_2mm"])
        c_warm["scene"]["wcsph"].update(extra_wcsph)
        c_warm["scene"]["wcsph"]["wall_map_sparse"] = False
        run_case(f"tput_{stack_name}_warmup", c_warm, ["--end-time", "0.005"])

        # Interleaved A-B-A-B (A = dense, B = sparse)
        trials = []
        for rep, (label, sparse) in enumerate(
            [("dense_1", False), ("sparse_1", True), ("dense_2", False), ("sparse_2", True)]
        ):
            c = copy.deepcopy(bases["base_2mm"])
            c["scene"]["wcsph"].update(extra_wcsph)
            c["scene"]["wcsph"]["wall_map_sparse"] = sparse
            tel_before = gpu_telemetry()
            rec, timed, rec_path = run_case(f"tput_{stack_name}_{label}", c, ["--end-time", end_t])
            tel_after = gpu_telemetry()
            m = extract_metrics(rec, timed)
            trials.append(
                {
                    "trial": label,
                    "sparse": sparse,
                    "fluid_particle_steps_per_s": m["fluid_particle_steps_per_s"],
                    "steps_done": m["steps_done"],
                    "solver_wall_s": m["solver_wall_s"],
                    "total_wall_s": m["total_wall_s"],
                    "peak_device_memory_mib": m["peak_device_memory_mib"],
                    "telemetry_before": tel_before,
                    "telemetry_after": tel_after,
                    "record_path": str(rec_path),
                }
            )
        dense_vals = [t["fluid_particle_steps_per_s"] for t in trials if not t["sparse"]]
        sparse_vals = [t["fluid_particle_steps_per_s"] for t in trials if t["sparse"]]
        dense_mean = sum(dense_vals) / len(dense_vals)
        sparse_mean = sum(sparse_vals) / len(sparse_vals)
        ratio = sparse_mean / dense_mean
        throughput[stack_name] = {
            "trials": trials,
            "dense_mean_ps_s": dense_mean,
            "sparse_mean_ps_s": sparse_mean,
            "ratio_sparse_over_dense": round(ratio, 5),
            "pass_ge_097x": ratio >= 0.97,
        }
        print(
            f"[throughput] {stack_name}: dense={dense_mean/1e6:.3f} M ps/s, sparse={sparse_mean/1e6:.3f} M ps/s, ratio={ratio:.4f}x",
            flush=True,
        )

    results["throughput"] = throughput


def build_manifest() -> list[dict[str, Any]]:
    manifest = []
    if not RAW_DIR.exists():
        return manifest
    for p in sorted(RAW_DIR.rglob("*")):
        if p.is_file() and p.stat().st_size > 100_000:
            manifest.append(
                {
                    "path": str(p.relative_to(RAW_DIR)),
                    "bytes": p.stat().st_size,
                    "sha256": sha256_file(p),
                }
            )
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--stage",
        choices=("all", "parity", "parity_fast", "parity_locked", "scale", "throughput", "summarize"),
        default="all",
    )
    args = ap.parse_args()

    OUT_GIT.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    comp_path = OUT_GIT / "comparison.json"
    results: dict[str, Any] = json.loads(comp_path.read_text()) if comp_path.exists() else {}
    results["code_revision"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    results["raw_data_dir"] = str(RAW_DIR)

    if args.stage in ("all", "parity"):
        stage_parity(results, "both")
    elif args.stage == "parity_fast":
        stage_parity(results, "fast")
    elif args.stage == "parity_locked":
        stage_parity(results, "locked")
    if args.stage in ("all", "scale"):
        stage_scale(results)
    if args.stage in ("all", "throughput"):
        stage_throughput(results)
    if args.stage in ("all", "summarize", "parity", "parity_fast", "parity_locked", "scale", "throughput"):
        results["raw_manifest_gt_100kb"] = build_manifest()
        comp_path.write_text(json.dumps(results, indent=2) + "\n")
        print(f"[wrote] {comp_path} (manifest entries >100 kB: {len(results['raw_manifest_gt_100kb'])})", flush=True)


if __name__ == "__main__":
    main()
