#!/usr/bin/env python3
"""Prepare, run, judge, and render M1-118 `no_suction_below_kernel_sum = 0.75` on `listless_float4` (R26/A106).

Reuses PR #360's archived FZG-width single-wheel baselines (`locked_baseline`, `no_wall_suction`)
at `/work/particlesimulation-data/validation/runs/M1-118/fzg_width_wheel_check/run1` (verifying
every archived SHA-256 digest against `validation/runs/M1-118/fzg_width_wheel_check/result.json`),
runs Stage 1 (`2 mm` `OP-11` & `OP-03` `thin_suction_075` + small-set regressions `splash_4mm`,
`ring_2mm`, `rest_4mm`, `mixed_2mm` std & `listless_float4`) and Stage 2 (`1 mm` `OP-11` & `OP-03`
`thin_suction_075`) on RTX A2000 12 GB.

Deterministic: consecutive `judge` invocations on the same run directory produce byte-identical
`result.json`, `table.md`, and `SUMMARY.md`. Zero absolute worktree paths written to outputs.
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

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
FZG_DIR = ROOT / "validation" / "runs" / "M1-118" / "fzg_width_wheel_check"
SMALL_SET_DIR = ROOT / "validation" / "metrics" / "small_set"
SCRIPTS_DIR = ROOT / "scripts"
for p in (str(FZG_DIR), str(SMALL_SET_DIR), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import build_cases as fzg_build  # type: ignore  # noqa: E402
import judges  # type: ignore  # noqa: E402
import run as small_run  # type: ignore  # noqa: E402

DATA_ROOT = pathlib.Path("/work/particlesimulation-data")
PR360_RAW_DIR = DATA_ROOT / "validation/runs/M1-118/fzg_width_wheel_check/run1"
PR360_RESULT_JSON = FZG_DIR / "result.json"
BASE_2MM_STATE = DATA_ROOT / "validation/metrics/small_set/states/base_2mm_3s.bin"

THIN_KSUM_THRESHOLD = 0.75

# Pre-committed Decision 0033 §7 & small-set regression limits from RULES.md (never loosened)
LIMIT_TORQUE_VS_NWS_PCT = 5.0
LIMIT_OIL_VS_NWS_PCT = 10.0
LIMIT_RUNAWAYS_PCT = 0.1
MIN_STEADY_STATES = 11

BASELINE_SPLASH_TORQUE_NM = 0.1447
LIMIT_SPLASH_TORQUE_PCT = 5.0
LIMIT_SPLASH_PUT_BACK_PCT = 0.161
LIMIT_SPLASH_SUMP_SCATTER_PA = 100.0

BASELINE_RING_DRAG = 0.9075
LIMIT_RING_DRAG_PCT = 2.0

LIMIT_REST_SUMP_SCATTER_PA = 100.0

BASELINE_MIXED_TORQUE_NM = 0.11936
LIMIT_MIXED_TORQUE_PCT = 2.0
LIMIT_MIXED_LISTLESS_PARITY_PCT = 0.5
LIMIT_MIXED_RUNAWAYS = 1


def fnv1a64(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h = ((h ^ b) * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def patch_state_header(raw: bytes, wcsph_updates: dict[str, Any]) -> bytes:
    """Return a copy of a PSSTATE format-2 saved state with identical liquid bits and
    `wcsph` keys updated (in-place replacement for existing keys, exact alphabetical
    insertion for new keys), updating `case_fnv1a64` and the trailing FNV-1a 64 checksum.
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

    for k, v in sorted(wcsph_updates.items()):
        key_token = f'"{k}":'.encode("utf-8")
        val_json = json.dumps(v, separators=(",", ":")).encode("utf-8")
        if key_token in new_w_inner:
            idx = new_w_inner.index(key_token) + len(key_token)
            tail_str = new_w_inner[idx:].decode("utf-8")
            _, val_len = dec.raw_decode(tail_str)
            val_byte_len = len(tail_str[:val_len].encode("utf-8"))
            new_w_inner = new_w_inner[:idx] + val_json + new_w_inner[idx + val_byte_len :]
        else:
            if v is False or v == 0.0 or v is None:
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


def read_psstate(path: pathlib.Path) -> tuple[dict[str, Any], np.ndarray]:
    """Read a PSSTATE format-2 saved state -> (header, fluid_active[N, 7])."""
    b = path.read_bytes()
    if len(b) < 28:
        raise ValueError(f"{path} is too short ({len(b)} bytes)")
    fmt, hdr_len = struct.unpack("<IQ", b[8:20])
    if b[:8] != b"PSSTATE\0" or fmt != 2:
        raise ValueError(f"{path} is not PSSTATE format 2")
    header = json.loads(b[20 : 20 + hdr_len])
    at = 20 + hdr_len

    def read_arr() -> np.ndarray:
        nonlocal at
        size, count = struct.unpack("<IQ", b[at : at + 12])
        if size not in (4, 8) or at + 12 + size * count > len(b) - 8:
            raise ValueError(f"{path} array truncated at offset {at}")
        arr = np.frombuffer(b, f"<u{size}", count, at + 12)
        at += 12 + size * count
        return arr

    for _ in range(int(header["host_arrays"])):
        read_arr()
    cols = [read_arr().view("<f8") for _ in range(7)]
    removed = read_arr()
    fluid = np.stack(cols, axis=1)
    return header, fluid[removed == 0]


def compute_oil_carried_fraction(fluid: np.ndarray, shaft_axis_y_m: float) -> float:
    if len(fluid) == 0:
        return 0.0
    return float(np.mean(fluid[:, 1] > shaft_axis_y_m))


def compute_near_gear_count(fluid: np.ndarray, dp_m: float) -> int:
    if len(fluid) == 0:
        return 0
    cx, cy, cz = fzg_build.WHEEL_CENTRE_M
    r = np.hypot(fluid[:, 0] - cx, fluid[:, 1] - cy)
    dz = np.abs(fluid[:, 2] - cz)
    mask = (r <= fzg_build.WHEEL_TIP_RADIUS_M + 3.0 * dp_m) & (
        dz <= 0.5 * fzg_build.WHEEL_FACE_WIDTH_M + 3.0 * dp_m
    )
    return int(np.sum(mask))


def summarize_torque(
    series: list[list[Any]],
    average_from_s: float,
    end_time_s: float,
    ramp_window_s: list[float],
) -> dict[str, Any]:
    ts = [float(r[0]) for r in series]
    tq = [float(r[2]) for r in series]
    win = [abs(q) for t, q in zip(ts, tq) if average_from_s - 1e-12 <= t <= end_time_s + 1e-12]
    win_signed = [q for t, q in zip(ts, tq) if average_from_s - 1e-12 <= t <= end_time_s + 1e-12]
    r0, r1 = float(ramp_window_s[0]), float(ramp_window_s[1])
    rwin = [abs(q) for t, q in zip(ts, tq) if r0 - 1e-12 <= t <= r1 + 1e-12]
    peak_abs = float(max((abs(q) for q in tq), default=0.0)) if tq else None
    ramp_mean = float(np.mean(np.asarray(rwin, dtype=np.float64))) if rwin else None
    if not win:
        return {
            "samples": 0,
            "mean_abs_nm": None,
            "mean_signed_nm": None,
            "std_abs_nm": None,
            "peak_abs_nm": peak_abs,
            "ramp_mean_abs_nm": ramp_mean,
            "ramp_to_steady_ratio": None,
        }
    arr = np.asarray(win, dtype=np.float64)
    mean_abs = float(np.mean(arr))
    return {
        "samples": len(win),
        "mean_abs_nm": mean_abs,
        "mean_signed_nm": float(np.mean(np.asarray(win_signed, dtype=np.float64))),
        "std_abs_nm": float(np.std(arr, ddof=0)),
        "peak_abs_nm": peak_abs,
        "ramp_mean_abs_nm": ramp_mean,
        "ramp_to_steady_ratio": (ramp_mean / mean_abs) if (ramp_mean is not None and mean_abs > 0.0) else None,
    }


def fzg_case_id(op_key: str, dp_mm: float) -> str:
    dp_tag = f"{int(round(dp_mm))}mm"
    return f"fzg_width_wheel_{op_key}_{dp_tag}_thin_suction_075"


def build_fzg_thin_suction_case(op_key: str, dp_mm: float) -> dict[str, Any]:
    """Build exact PR #360 FZG-width single-wheel case with `no_suction_below_kernel_sum = 0.75`."""
    case = fzg_build.build_case(op_key, dp_mm, "locked_baseline")
    cid = fzg_case_id(op_key, dp_mm)
    case["name"] = cid
    case["description"] = (
        f"M1-118 R26/A106 FZG-width single wheel {op_key} {dp_mm:g} mm with "
        f"no_suction_below_kernel_sum={THIN_KSUM_THRESHOLD} on listless_float4"
    )
    w = case["scene"]["wcsph"]
    w["wall_pressure_non_negative"] = False
    w["tensile_pressure_floor_pa"] = None
    w["no_suction_below_kernel_sum"] = THIN_KSUM_THRESHOLD
    return case


def _block(case: dict[str, Any]) -> dict[str, Any]:
    return case.get("scene") or case.get("couette") or case.get("dam_break") or case


def build_small_set_cases() -> dict[str, dict[str, Any]]:
    spec = small_run.load_set()
    with tempfile.TemporaryDirectory() as td:
        written = small_run.write_cases(
            spec,
            ["splash_4mm", "ring_2mm", "rest_4mm", "mixed_2mm"],
            pathlib.Path(td) / "cases",
        )
        base = {k: json.loads(p.read_text()) for k, p in written.items()}

    thin_common = {
        "wall_map_corner_convex_only": True,
        "wall_pressure_non_negative": False,
        "tensile_pressure_floor_pa": None,
        "no_suction_below_kernel_sum": THIN_KSUM_THRESHOLD,
    }
    listless_opts = {
        "wall_map_reach_test": True,
        "shift_single_precision": True,
        "listless_float4": True,
    }

    out: dict[str, dict[str, Any]] = {}
    for name in ("splash_4mm", "ring_2mm", "rest_4mm"):
        c = copy.deepcopy(base[name])
        _block(c)["wcsph"].update(thin_common)
        _block(c)["wcsph"].update(listless_opts)
        out[name] = c

    # mixed_2mm standard (listless_float4 = false)
    c_mx = copy.deepcopy(base["mixed_2mm"])
    _block(c_mx)["wcsph"].update(thin_common)
    out["mixed_2mm_std"] = c_mx

    # mixed_2mm listless_float4 = true
    c_mxl = copy.deepcopy(base["mixed_2mm"])
    _block(c_mxl)["wcsph"].update(thin_common)
    _block(c_mxl)["wcsph"].update(listless_opts)
    out["mixed_2mm_listless"] = c_mxl
    return out


def prepare(binary: pathlib.Path, out_dir: pathlib.Path) -> dict[str, Any]:
    cases_dir = out_dir / "cases"
    preflight_dir = out_dir / "preflight"
    cases_dir.mkdir(parents=True, exist_ok=True)
    preflight_dir.mkdir(parents=True, exist_ok=True)

    manifest_entries: list[dict[str, Any]] = []

    # 1. FZG-width thin_suction_075 cases (Stage 1: 2mm, Stage 2: 1mm)
    for dp_mm, stage in ((2.0, 1), (1.0, 2)):
        for op_key in ("op11", "op03"):
            cid = fzg_case_id(op_key, dp_mm)
            case = build_fzg_thin_suction_case(op_key, dp_mm)
            cpath = cases_dir / f"{cid}.json"
            cpath.write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
            op = fzg_build.OPERATING_POINTS[op_key]
            manifest_entries.append(
                {
                    "id": cid,
                    "kind": "fzg_wheel",
                    "stage": stage,
                    "op_key": op_key,
                    "dp_mm": dp_mm,
                    "save_every_s": op["save_every_s"],
                    "case_file": f"cases/{cid}.json",
                    "resume_file": None,
                }
            )

    # 2. Small-set regressions (all Stage 1)
    small_cases = build_small_set_cases()
    spec = small_run.load_set()["cases"]
    for cname, case in small_cases.items():
        cpath = cases_dir / f"{cname}.json"
        cpath.write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
        base_name = "mixed_2mm" if cname.startswith("mixed_2mm") else cname
        save_every = spec[base_name].get("save_every_s")
        if base_name in ("splash_4mm", "rest_4mm") and save_every is None:
            save_every = 0.005
        resume_file = None
        if base_name == "mixed_2mm" and BASE_2MM_STATE.is_file():
            raw = BASE_2MM_STATE.read_bytes()
            updates: dict[str, Any] = {
                "wall_map_corner_convex_only": True,
                "wall_pressure_non_negative": False,
                "tensile_pressure_floor_pa": None,
                "no_suction_below_kernel_sum": THIN_KSUM_THRESHOLD,
            }
            if cname == "mixed_2mm_listless":
                updates.update(
                    {
                        "shift_single_precision": True,
                        "listless_float4": True,
                    }
                )
            rpath = cases_dir / f"{cname}_resume.bin"
            rpath.write_bytes(patch_state_header(raw, updates))
            resume_file = f"cases/{cname}_resume.bin"
        manifest_entries.append(
            {
                "id": cname,
                "kind": "small_set",
                "base_name": base_name,
                "stage": 1,
                "save_every_s": save_every,
                "case_file": f"cases/{cname}.json",
                "resume_file": resume_file,
            }
        )

    manifest = {
        "assignment": "R26/A106",
        "thin_ksum_threshold": THIN_KSUM_THRESHOLD,
        "cases": manifest_entries,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    # Run --init-only preflight on all scene cases (couette does not take --init-only)
    preflight_results: dict[str, Any] = {}
    for entry in manifest_entries:
        cid = entry["id"]
        if entry.get("base_name") == "ring_2mm":
            preflight_results[cid] = {"skipped": "couette case (no --init-only)"}
            continue
        cpath = out_dir / entry["case_file"]
        out_json = preflight_dir / f"{cid}_init.json"
        cmd = [str(binary), "run", str(cpath), "--init-only", "--out", str(out_json)]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"--init-only failed for {cid} (rc={res.returncode}):\n{res.stderr}\n{res.stdout}")
        rec = json.loads(out_json.read_text(encoding="utf-8"))
        blk = rec.get("scene") or rec.get("couette") or {}
        init_st = blk.get("initial_state") or {}
        preflight_results[cid] = {
            "fluid_particles": init_st.get("fluid_particles"),
            "fluid_inside_bodies": init_st.get("fluid_inside_bodies", 0),
        }
        print(f"[preflight] {cid}: ok (fluid={init_st.get('fluid_particles')})")

    (out_dir / "preflight_summary.json").write_text(
        json.dumps(preflight_results, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return preflight_results


def run_stage(stage: int, binary: pathlib.Path, out_dir: pathlib.Path) -> None:
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    entries = [e for e in manifest["cases"] if int(e["stage"]) == stage]
    if not entries:
        raise ValueError(f"No cases for stage {stage}")

    for entry in entries:
        cid = entry["id"]
        cpath = out_dir / entry["case_file"]
        run_dir = out_dir / cid
        run_dir.mkdir(parents=True, exist_ok=True)
        rec_path = run_dir / "record.json"
        log_path = run_dir / "stdout.log"

        if rec_path.is_file():
            try:
                existing = json.loads(rec_path.read_text(encoding="utf-8"))
                blk = existing.get("scene") or existing.get("couette") or {}
                if blk.get("stopped_early") is None:
                    print(f"[stage{stage}] {cid}: already completed cleanly, skipping.")
                    continue
            except Exception:
                pass

        cmd = [str(binary), "run", str(cpath), "--out", str(rec_path)]
        collect_states = False
        if entry.get("resume_file"):
            cmd.extend([
                "--resume", str(out_dir / entry["resume_file"]),
                "--allow-other-revision",
                "--end-time", "3.00272",
                "--save-every", "1",
            ])
        elif entry.get("save_every_s") is not None:
            cmd.extend(["--save-every", f"{float(entry['save_every_s']):.6g}"])
            collect_states = True

        states_dir = run_dir / "states"
        if collect_states:
            states_dir.mkdir(parents=True, exist_ok=True)
            for stale in run_dir.glob("record.state_*.bin"):
                stale.unlink()

        print(f"[stage{stage}] Running {cid}...", flush=True)
        t0 = time.monotonic()
        with log_path.open("w", encoding="utf-8") as log_fh:
            log_fh.write(f"# cmd: {' '.join(cmd)}\n")
            log_fh.flush()
            proc = subprocess.Popen(cmd, stdout=log_fh, stderr=subprocess.STDOUT)
            try:
                while proc.poll() is None:
                    if collect_states:
                        for p in run_dir.glob("record.state_*.bin"):
                            dst = states_dir / p.name
                            if not dst.exists():
                                try:
                                    os.link(p, dst)
                                except OSError:
                                    pass
                    time.sleep(0.05)
                if collect_states:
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
            rc = int(proc.returncode)
        dt_s = time.monotonic() - t0
        if not rec_path.is_file():
            raise RuntimeError(f"Run {cid} exited rc={rc} without writing record.json (see {log_path})")
        print(f"[stage{stage}] Done {cid}: rc={rc}, wall={dt_s:.1f}s", flush=True)


def verify_pr360_archives(pr360_raw: pathlib.Path, pr360_result_path: pathlib.Path) -> dict[str, Any]:
    """Verify archived PR #360 record.json & final state SHA-256s for locked_baseline and no_wall_suction."""
    ref = json.loads(pr360_result_path.read_text(encoding="utf-8"))
    ref_hashes = ref["raw_sha256"]
    checked: dict[str, Any] = {}
    all_ok = True
    for op_key in ("op11", "op03"):
        for dp_mm in (2.0, 1.0):
            dp_tag = f"{int(round(dp_mm))}mm"
            for var in ("locked_baseline", "no_wall_suction"):
                cid = f"fzg_width_wheel_{op_key}_{dp_tag}_{var}"
                expected = ref_hashes[cid]
                rdir = pr360_raw / cid
                rec_p = rdir / "record.json"
                fin_p = rdir / expected["final_state_file"]
                rec_ok = rec_p.is_file() and sha256_file(rec_p) == expected["record_json"]
                fin_ok = fin_p.is_file() and sha256_file(fin_p) == expected["final_state_bin"]
                ok = bool(rec_ok and fin_ok)
                if not ok:
                    all_ok = False
                checked[cid] = {
                    "ok": ok,
                    "record_json_sha256": expected["record_json"],
                    "final_state_file": expected["final_state_file"],
                    "final_state_sha256": expected["final_state_bin"],
                }
    ref_runs_by_id: dict[str, dict[str, Any]] = {}
    for r in ref["runs"]:
        ref_runs_by_id[r["id"]] = {
            "torque_nm": float(r["torque"]["mean_abs_nm"]),
            "power_w": float(r["power_w"]),
            "oil_carried": float(r["oil_carried"]["mean"]),
            "wall_map_guard_uses": int(r["wall_map_guard_uses_total"]),
        }
    return {"all_ok": all_ok, "verified_runs": checked, "ref_runs": ref_runs_by_id}


def analyze_fzg_run(out_dir: pathlib.Path, op_key: str, dp_mm: float) -> tuple[dict[str, Any], dict[str, str]]:
    cid = fzg_case_id(op_key, dp_mm)
    op = fzg_build.OPERATING_POINTS[op_key]
    dp_m = dp_mm * 1e-3
    run_dir = out_dir / cid
    rec_path = run_dir / "record.json"
    if not rec_path.is_file():
        return {"id": cid, "status": "missing", "healthy": False}, {}

    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    scene = rec["scene"]
    stopped_early = scene.get("stopped_early")
    acc_pass = bool(scene.get("acceptance", {}).get("pass", False))
    n_fluid = int(scene["initial_state"]["fluid_particles"])
    runaways = int((scene.get("runaways") or {}).get("count", 0))
    runaways_pct = 100.0 * runaways / max(n_fluid, 1)

    bodies = scene.get("body_loads", {}).get("bodies", [])
    series = bodies[0]["series"] if bodies else []
    tq = summarize_torque(series, op["average_from_s"], op["end_time_s"], op["ramp_window_s"])
    power_w = (tq["mean_abs_nm"] * op["omega_rad_s"]) if tq["mean_abs_nm"] is not None else None

    state_files = sorted((run_dir / "states").glob("record.state_*.bin")) if (run_dir / "states").is_dir() else []
    if not state_files:
        state_files = sorted(run_dir.glob("record.state_*.bin"))
    steady_oils: list[float] = []
    near_start: int | None = None
    near_end: int | None = None
    for idx, sp in enumerate(state_files):
        hdr, fluid = read_psstate(sp)
        t_s = float(hdr["time_s"])
        if idx == 0:
            near_start = compute_near_gear_count(fluid, dp_m)
        if idx == len(state_files) - 1:
            near_end = compute_near_gear_count(fluid, dp_m)
        if op["average_from_s"] - 1e-9 <= t_s <= op["end_time_s"] + 1e-9:
            steady_oils.append(compute_oil_carried_fraction(fluid, fzg_build.SHAFT_AXIS_Y_M))

    oil_mean = float(np.mean(steady_oils)) if steady_oils else None
    near_drop_pct = (
        100.0 * (near_end - near_start) / near_start
        if (near_start is not None and near_start > 0 and near_end is not None)
        else None
    )

    guard = scene.get("wall_map_guard") or {}
    guard_uses = int(guard.get("uses", 0))
    guard_imp = guard.get("impulse_ns") or [0.0, 0.0, 0.0]
    guard_imp_norm = float(math.sqrt(sum(float(x) ** 2 for x in guard_imp)))

    healthy = (
        stopped_early is None
        and acc_pass
        and runaways == 0
        and runaways_pct < LIMIT_RUNAWAYS_PCT
        and len(steady_oils) >= MIN_STEADY_STATES
        and tq["mean_abs_nm"] is not None
        and oil_mean is not None
    )

    hashes: dict[str, str] = {"record_json": sha256_file(rec_path)}
    if state_files:
        hashes["first_state_file"] = state_files[0].name
        hashes["first_state_bin"] = sha256_file(state_files[0])
        hashes["final_state_file"] = state_files[-1].name
        hashes["final_state_bin"] = sha256_file(state_files[-1])

    summary = {
        "id": cid,
        "status": "done",
        "op_key": op_key,
        "fzg_label": op["fzg_label"],
        "dp_mm": dp_mm,
        "healthy": healthy,
        "stopped_early": stopped_early,
        "acceptance_pass": acc_pass,
        "code_revision": rec.get("code_revision"),
        "fluid_particles": n_fluid,
        "steps_done": int(scene.get("steps_done", scene.get("steps", 0))),
        "runaways": runaways,
        "runaways_pct": round(runaways_pct, 6),
        "wall_time_s": round(float(scene.get("performance", {}).get("wall_time_s", 0.0)), 2),
        "torque_nm": None if tq["mean_abs_nm"] is None else round(tq["mean_abs_nm"], 6),
        "ramp_torque_nm": None if tq["ramp_mean_abs_nm"] is None else round(tq["ramp_mean_abs_nm"], 6),
        "ramp_to_steady_ratio": None if tq["ramp_to_steady_ratio"] is None else round(tq["ramp_to_steady_ratio"], 4),
        "power_w": None if power_w is None else round(power_w, 4),
        "oil_carried": None if oil_mean is None else round(oil_mean, 6),
        "steady_states": len(steady_oils),
        "n_near_gear_start": near_start,
        "n_near_gear_end": near_end,
        "near_gear_drop_pct": None if near_drop_pct is None else round(near_drop_pct, 2),
        "wall_map_guard_uses": guard_uses,
        "wall_map_guard_impulse_norm_ns": round(guard_imp_norm, 6),
    }
    return summary, hashes


def analyze_small_set_runs(out_dir: pathlib.Path) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    spec_all = small_run.load_set()["cases"]
    results: dict[str, Any] = {}
    hashes: dict[str, dict[str, str]] = {}

    # 1. splash_4mm
    sp_dir = out_dir / "splash_4mm"
    sp_rec_p = sp_dir / "record.json"
    if not sp_rec_p.is_file():
        results["splash_4mm"] = {"status": "missing", "healthy": False, "passed": False}
    else:
        rec = json.loads(sp_rec_p.read_text(encoding="utf-8"))
        states = sorted((sp_dir / "states").glob("record.state_*.bin")) if (sp_dir / "states").is_dir() else []
        if not states:
            states = sorted(sp_dir.glob("record.state_*.bin"))
        with tempfile.TemporaryDirectory() as td:
            watch = pathlib.Path(td) / "watch"
            judges.bridge(rec, states, watch)
            vals = judges.splash(rec, watch, spec_all["splash_4mm"])
        stopped = rec.get("scene", {}).get("stopped_early")
        prog_ok = bool(rec.get("scene", {}).get("acceptance", {}).get("pass", True))
        tq = float(vals["torque_nm"])
        tq_delta_pct = 100.0 * (tq - BASELINE_SPLASH_TORQUE_NM) / BASELINE_SPLASH_TORQUE_NM
        pb = float(vals["put_back_pct"])
        pb_delta_pp = pb - 0.0843
        sc = float(vals["sump_scatter_pa"])
        late_spread = float(vals["late_bath_spread_pct"])
        runaways = int(vals.get("runaways", 0))
        ledger_ok = bool(vals.get("ledger_closes", False))
        checks = {
            "sump_scatter_lt_100": sc < LIMIT_SPLASH_SUMP_SCATTER_PA,
            "runaways_le_0": runaways <= 0,
            "torque_in_range": 0.1 <= tq <= 0.2,
            "torque_within_5pct": abs(tq_delta_pct) <= LIMIT_SPLASH_TORQUE_PCT,
            "late_bath_spread_lt_0_5": late_spread < 0.5,
            "put_back_le_0_161": pb <= LIMIT_SPLASH_PUT_BACK_PCT,
            "put_back_within_0_10pp": abs(pb_delta_pp) <= 0.10,
            "ledger_closes": ledger_ok,
            "program_checks": prog_ok,
        }
        n_pass = sum(1 for v in checks.values() if v)
        n_tot = len(checks)
        all_9 = n_pass == n_tot
        healthy = stopped is None
        passed = healthy and all_9
        results["splash_4mm"] = {
            "status": "done",
            "healthy": healthy,
            "passed": passed,
            "stopped_early": stopped,
            "m109_checks_passed": n_pass,
            "m109_checks_total": n_tot,
            "checks": checks,
            "disk_torque_nm": round(tq, 6),
            "torque_delta_pct": round(tq_delta_pct, 3),
            "put_back_pct": round(pb, 5),
            "sump_scatter_pa": round(sc, 3),
            "late_bath_spread_pct": round(late_spread, 5),
            "runaways": runaways,
            "ledger_closes": ledger_ok,
            "wall_map_guard_uses": int((rec.get("scene", {}).get("wall_map_guard") or {}).get("uses", 0)),
        }
        hashes["splash_4mm"] = {"record_json": sha256_file(sp_rec_p)}
        if states:
            hashes["splash_4mm"]["final_state_file"] = states[-1].name
            hashes["splash_4mm"]["final_state_bin"] = sha256_file(states[-1])

    # 2. ring_2mm
    rg_dir = out_dir / "ring_2mm"
    rg_rec_p = rg_dir / "record.json"
    if not rg_rec_p.is_file():
        results["ring_2mm"] = {"status": "missing", "healthy": False, "passed": False}
    else:
        rec = json.loads(rg_rec_p.read_text(encoding="utf-8"))
        vals = judges.ring(rg_rec_p, spec_all["ring_2mm"])
        stopped = rec.get("couette", {}).get("stopped_early")
        drag = float(vals["drag_D_14ms"])
        drag_delta_pct = 100.0 * (drag - BASELINE_RING_DRAG) / BASELINE_RING_DRAG
        guard_uses = int((rec.get("couette", {}).get("wall_map_guard") or {}).get("uses", 0))
        healthy = stopped is None
        passed = healthy and abs(drag_delta_pct) <= LIMIT_RING_DRAG_PCT and guard_uses == 0
        results["ring_2mm"] = {
            "status": "done",
            "healthy": healthy,
            "passed": passed,
            "stopped_early": stopped,
            "drag_D_14ms": round(drag, 6),
            "drag_delta_pct": round(drag_delta_pct, 3),
            "guard_uses": guard_uses,
        }
        hashes["ring_2mm"] = {"record_json": sha256_file(rg_rec_p)}

    # 3. rest_4mm
    rs_dir = out_dir / "rest_4mm"
    rs_rec_p = rs_dir / "record.json"
    if not rs_rec_p.is_file():
        results["rest_4mm"] = {"status": "missing", "healthy": False, "passed": False}
    else:
        rec = json.loads(rs_rec_p.read_text(encoding="utf-8"))
        states = sorted((rs_dir / "states").glob("record.state_*.bin")) if (rs_dir / "states").is_dir() else []
        if not states:
            states = sorted(rs_dir.glob("record.state_*.bin"))
        with tempfile.TemporaryDirectory() as td:
            watch = pathlib.Path(td) / "watch"
            judges.bridge(rec, states, watch)
            vals = judges.rest(rec, watch, spec_all["rest_4mm"])
        stopped = rec.get("scene", {}).get("stopped_early")
        sc = float(vals["sump_scatter_pa"])
        guard_uses = int((rec.get("scene", {}).get("wall_map_guard") or {}).get("uses", 0))
        healthy = stopped is None
        passed = healthy and sc < LIMIT_REST_SUMP_SCATTER_PA and guard_uses == 0
        results["rest_4mm"] = {
            "status": "done",
            "healthy": healthy,
            "passed": passed,
            "stopped_early": stopped,
            "sump_scatter_pa": round(sc, 3),
            "guard_uses": guard_uses,
        }
        hashes["rest_4mm"] = {"record_json": sha256_file(rs_rec_p)}

    # 4. mixed_2mm_std and mixed_2mm_listless
    mx_torques: dict[str, float] = {}
    for key in ("mixed_2mm_std", "mixed_2mm_listless"):
        mdir = out_dir / key
        mrec_p = mdir / "record.json"
        if not mrec_p.is_file():
            results[key] = {"status": "missing", "healthy": False, "passed": False}
            continue
        rec = json.loads(mrec_p.read_text(encoding="utf-8"))
        vals = judges.mixed(rec, spec_all["mixed_2mm"])
        stopped = rec.get("scene", {}).get("stopped_early")
        tq = float(vals["torque_nm"])
        tq_delta_pct = 100.0 * (tq - BASELINE_MIXED_TORQUE_NM) / BASELINE_MIXED_TORQUE_NM
        runaways = int(vals.get("runaways", 0))
        ledger_ok = bool(vals.get("ledger_closes", False))
        healthy = stopped is None
        mx_torques[key] = tq
        results[key] = {
            "status": "done",
            "healthy": healthy,
            "passed": False,  # finalized after parity check
            "stopped_early": stopped,
            "disk_torque_nm": round(tq, 6),
            "torque_delta_pct": round(tq_delta_pct, 3),
            "runaways": runaways,
            "ledger_closes": ledger_ok,
        }
        hashes[key] = {"record_json": sha256_file(mrec_p)}

    parity_pct = None
    if "mixed_2mm_std" in mx_torques and "mixed_2mm_listless" in mx_torques:
        parity_pct = 100.0 * (mx_torques["mixed_2mm_listless"] - mx_torques["mixed_2mm_std"]) / mx_torques["mixed_2mm_std"]
        results["mixed_2mm_listless"]["listless_parity_pct"] = round(parity_pct, 4)

    for key in ("mixed_2mm_std", "mixed_2mm_listless"):
        r = results[key]
        if r.get("status") != "done":
            continue
        ok_base = (
            r["healthy"]
            and abs(r["torque_delta_pct"]) <= LIMIT_MIXED_TORQUE_PCT
            and r["runaways"] <= LIMIT_MIXED_RUNAWAYS
            and r["ledger_closes"] is True
        )
        if key == "mixed_2mm_listless":
            r["passed"] = bool(ok_base and parity_pct is not None and abs(parity_pct) <= LIMIT_MIXED_LISTLESS_PARITY_PCT)
        else:
            r["passed"] = bool(ok_base)

    return results, hashes


def compute_verdict(
    fzg_runs: dict[str, dict[str, Any]],
    pr360_ref_runs: dict[str, dict[str, Any]],
    pr360_hashes_ok: bool,
    small_set: dict[str, dict[str, Any]],
    stage_only: int | None = None,
) -> dict[str, Any]:
    """Pure deterministic verdict function (unit-tested directly by test_analyse.py)."""
    spacings = (2.0,) if stage_only == 1 else (2.0, 1.0)
    fzg_healthy = all(
        fzg_runs.get(fzg_case_id(op, dp), {}).get("healthy", False)
        for dp in spacings
        for op in ("op11", "op03")
    )
    small_healthy = all(
        small_set.get(k, {}).get("healthy", False)
        for k in ("splash_4mm", "ring_2mm", "rest_4mm", "mixed_2mm_std", "mixed_2mm_listless")
    )
    all_healthy = bool(pr360_hashes_ok and fzg_healthy and small_healthy)

    comparisons: dict[str, dict[str, Any]] = {}
    for dp in spacings:
        dp_tag = f"{int(round(dp))}mm"
        for op in ("op11", "op03"):
            pair_key = f"{op}_{dp_tag}"
            thin = fzg_runs.get(fzg_case_id(op, dp), {})
            base = pr360_ref_runs.get(f"fzg_width_wheel_{op}_{dp_tag}_locked_baseline", {})
            nws = pr360_ref_runs.get(f"fzg_width_wheel_{op}_{dp_tag}_no_wall_suction", {})
            if not (thin.get("healthy") and base.get("torque_nm") and nws.get("torque_nm")):
                comparisons[pair_key] = {"available": False}
                continue
            dt_vs_nws = 100.0 * (thin["torque_nm"] - nws["torque_nm"]) / nws["torque_nm"]
            do_vs_nws = 100.0 * (thin["oil_carried"] - nws["oil_carried"]) / nws["oil_carried"]
            dt_vs_base = 100.0 * (thin["torque_nm"] - base["torque_nm"]) / base["torque_nm"]
            do_vs_base = 100.0 * (thin["oil_carried"] - base["oil_carried"]) / base["oil_carried"]
            g_base = int(base.get("wall_map_guard_uses", 0))
            g_thin = int(thin.get("wall_map_guard_uses", 0))
            g_ratio = round(g_base / g_thin, 3) if g_thin > 0 else None
            passes_nws_gate = bool(abs(dt_vs_nws) < LIMIT_TORQUE_VS_NWS_PCT and abs(do_vs_nws) < LIMIT_OIL_VS_NWS_PCT)
            comparisons[pair_key] = {
                "available": True,
                "thin_torque_nm": thin["torque_nm"],
                "nws_torque_nm": nws["torque_nm"],
                "base_torque_nm": base["torque_nm"],
                "thin_power_w": thin["power_w"],
                "nws_power_w": nws.get("power_w"),
                "base_power_w": base.get("power_w"),
                "thin_oil_carried": thin["oil_carried"],
                "nws_oil_carried": nws["oil_carried"],
                "base_oil_carried": base["oil_carried"],
                "delta_torque_vs_nws_pct": round(dt_vs_nws, 2),
                "delta_oil_vs_nws_pct": round(do_vs_nws, 2),
                "delta_torque_vs_base_pct": round(dt_vs_base, 2),
                "delta_oil_vs_base_pct": round(do_vs_base, 2),
                "guard_base_uses": g_base,
                "guard_thin_uses": g_thin,
                "guard_reduction_vs_base": g_ratio,
                "n_near_gear_start": thin.get("n_near_gear_start"),
                "n_near_gear_end": thin.get("n_near_gear_end"),
                "near_gear_drop_pct": thin.get("near_gear_drop_pct"),
                "passes_nws_gate": passes_nws_gate,
            }

    small_all_pass = all(
        small_set.get(k, {}).get("passed", False)
        for k in ("splash_4mm", "ring_2mm", "rest_4mm", "mixed_2mm_std", "mixed_2mm_listless")
    )
    op11_1mm_pass = bool(comparisons.get("op11_1mm", {}).get("passes_nws_gate", False))

    if not all_healthy:
        verdict = "unhealthy_or_failed"
    elif stage_only == 1:
        verdict = "stage1_healthy"
    elif op11_1mm_pass and small_all_pass:
        verdict = "pass_thin_suction_cured"
    else:
        verdict = "partial_or_sensitive"

    return {
        "verdict": verdict,
        "all_healthy": all_healthy,
        "fzg_healthy": fzg_healthy,
        "small_set_healthy": small_healthy,
        "small_set_all_passed": small_all_pass,
        "op11_1mm_nws_gate_passed": op11_1mm_pass,
        "comparisons": comparisons,
    }


def render_slices(out_dir: pathlib.Path, pr360_raw: pathlib.Path, png_path: pathlib.Path) -> None:
    """Render 2D mid-z spatial particle slices of 1 mm locked_baseline vs thin_suction_075 vs
    no_wall_suction for OP-11 and OP-03, plus splash_4mm 2D slice and torque/oil_carried curves."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(3, 3, figsize=(15.5, 13.0), dpi=140)
    zc = fzg_build.WHEEL_CENTRE_M[2]
    cx, cy = fzg_build.WHEEL_CENTRE_M[0] * 1000.0, fzg_build.WHEEL_CENTRE_M[1] * 1000.0
    ra_mm = fzg_build.WHEEL_TIP_RADIUS_M * 1000.0
    rf_mm = 0.5 * fzg_build.WHEEL_ROOT_DIAMETER_M * 1000.0
    theta = np.linspace(0.0, 2.0 * np.pi, 180)

    def plot_fzg_slice(ax: Any, run_dir: pathlib.Path, title: str) -> None:
        states = sorted((run_dir / "states").glob("record.state_*.bin")) if (run_dir / "states").is_dir() else []
        if not states:
            states = sorted(run_dir.glob("record.state_*.bin"))
        if not states:
            ax.set_title(f"{title} (missing)")
            return
        hdr, fluid = read_psstate(states[-1])
        mask = np.abs(fluid[:, 2] - zc) <= 0.0025
        sub = fluid[mask]
        x_mm = sub[:, 0] * 1000.0
        y_mm = sub[:, 1] * 1000.0
        speed = np.linalg.norm(sub[:, 3:6], axis=1)
        ax.scatter(x_mm, y_mm, c=speed, s=1.2, cmap="viridis", vmin=0.0, vmax=max(2.0, float(np.percentile(speed, 98)) if len(speed) else 2.0), rasterized=True)
        ax.plot(cx + ra_mm * np.cos(theta), cy + ra_mm * np.sin(theta), "r-", lw=0.9, alpha=0.85)
        ax.plot(cx + rf_mm * np.cos(theta), cy + rf_mm * np.sin(theta), "k--", lw=0.7, alpha=0.7)
        ax.axhline(cy, color="white", ls=":", lw=0.7, alpha=0.8)
        ax.set_xlim(0.0, fzg_build.HOUSING_SIZE_M[0] * 1000.0)
        ax.set_ylim(0.0, fzg_build.HOUSING_SIZE_M[1] * 1000.0)
        ax.set_aspect("equal", adjustable="box")
        ax.set_facecolor("#11161d")
        ax.set_title(f"{title}\nt={float(hdr['time_s']):.3f} s, N={len(sub)}", fontsize=9.5)
        ax.set_xlabel("x [mm]", fontsize=8)
        ax.set_ylabel("y [mm]", fontsize=8)
        ax.tick_params(labelsize=7.5)

    for row_idx, (op_key, op_lbl) in enumerate((("op11", "OP-11 1mm"), ("op03", "OP-03 1mm"))):
        dirs = [
            (pr360_raw / f"fzg_width_wheel_{op_key}_1mm_locked_baseline", f"{op_lbl} locked_baseline (PR #360)"),
            (out_dir / fzg_case_id(op_key, 1.0), f"{op_lbl} thin_suction_075 (ksum<0.75)"),
            (pr360_raw / f"fzg_width_wheel_{op_key}_1mm_no_wall_suction", f"{op_lbl} no_wall_suction (PR #360)"),
        ]
        for col_idx, (rdir, title) in enumerate(dirs):
            plot_fzg_slice(axes[row_idx, col_idx], rdir, title)

    # Row 2 Col 0: splash_4mm 2D particle slice
    ax_sp = axes[2, 0]
    sp_states = sorted((out_dir / "splash_4mm" / "states").glob("record.state_*.bin")) if (out_dir / "splash_4mm" / "states").is_dir() else []
    if not sp_states:
        sp_states = sorted((out_dir / "splash_4mm").glob("record.state_*.bin"))
    if sp_states:
        hdr, fluid = read_psstate(sp_states[-1])
        zmid = float(np.median(fluid[:, 2])) if len(fluid) else 0.0
        sub = fluid[np.abs(fluid[:, 2] - zmid) <= 0.008]
        spd = np.linalg.norm(sub[:, 3:6], axis=1)
        ax_sp.scatter(sub[:, 0] * 1000.0, sub[:, 1] * 1000.0, c=spd, s=3.5, cmap="viridis", rasterized=True)
        ax_sp.set_aspect("equal", adjustable="box")
        ax_sp.set_facecolor("#11161d")
        ax_sp.set_title(f"splash_4mm thin_suction_075\nt={float(hdr['time_s']):.3f} s, N_slice={len(sub)}", fontsize=9.5)
        ax_sp.set_xlabel("x [mm]", fontsize=8)
        ax_sp.set_ylabel("y [mm]", fontsize=8)
    else:
        ax_sp.set_title("splash_4mm (no states)")

    # Row 2 Col 1 & 2: OP-11 1mm and OP-03 1mm torque time series
    for col_idx, (op_key, op_lbl) in enumerate((("op11", "OP-11 1mm |T(t)|"), ("op03", "OP-03 1mm |T(t)|")), start=1):
        ax_t = axes[2, col_idx]
        curves = [
            (pr360_raw / f"fzg_width_wheel_{op_key}_1mm_locked_baseline" / "record.json", "locked_baseline", "#1f77b4", "-"),
            (out_dir / fzg_case_id(op_key, 1.0) / "record.json", "thin_suction_075", "#d62728", "-"),
            (pr360_raw / f"fzg_width_wheel_{op_key}_1mm_no_wall_suction" / "record.json", "no_wall_suction", "#2ca02c", "--"),
        ]
        for rp, lbl, color, ls in curves:
            if not rp.is_file():
                continue
            rec = json.loads(rp.read_text(encoding="utf-8"))
            series = rec["scene"]["body_loads"]["bodies"][0]["series"]
            ts = [float(r[0]) * 1000.0 for r in series]
            tq = [abs(float(r[2])) for r in series]
            ax_t.plot(ts, tq, label=lbl, color=color, ls=ls, lw=1.4)
        op = fzg_build.OPERATING_POINTS[op_key]
        ax_t.axvspan(op["average_from_s"] * 1000.0, op["end_time_s"] * 1000.0, color="#aaaaaa", alpha=0.18, label="steady window")
        ax_t.set_title(op_lbl, fontsize=9.5)
        ax_t.set_xlabel("t [ms]", fontsize=8)
        ax_t.set_ylabel("|T| [N m]", fontsize=8)
        ax_t.grid(True, alpha=0.3)
        ax_t.legend(fontsize=7.5)
        ax_t.tick_params(labelsize=7.5)

    fig.suptitle("M1-118 R26/A106: no_suction_below_kernel_sum = 0.75 on listless_float4 vs PR #360 FZG-Width Baselines", fontsize=12)
    fig.tight_layout(rect=[0, 0, 1, 0.97])
    fig.savefig(png_path, dpi=140)
    plt.close(fig)


def format_table_md(result: dict[str, Any]) -> str:
    lines = [
        "# M1-118 `listless_thin_suction` Metrics Table (R26/A106)",
        "",
        "## FZG-Width Single-Wheel (`260×171×56 mm`, `thin_suction_075` vs PR #360 Baselines)",
        "",
        "| Case | `thin_075` `|T|` [N·m] | `nws` `|T|` [N·m] | `base` `|T|` [N·m] | `ΔT` vs `nws` | `ΔT` vs `base` | `Δoil` vs `nws` | `Δoil` vs `base` | `P` [W] | `guard` (`base/thin`) | `nws` gate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    comps = result["judgment"]["comparisons"]
    for key in ("op11_2mm", "op11_1mm", "op03_2mm", "op03_1mm"):
        c = comps.get(key)
        if not c or not c.get("available"):
            continue
        g_str = f"{c['guard_thin_uses']:,} ({c['guard_reduction_vs_base']:.2f}x)" if c.get("guard_reduction_vs_base") else f"{c['guard_thin_uses']:,}"
        gate_str = "PASS" if c["passes_nws_gate"] else "FAIL"
        lines.append(
            f"| `{key}` | {c['thin_torque_nm']:.5f} | {c['nws_torque_nm']:.5f} | {c['base_torque_nm']:.5f} "
            f"| {c['delta_torque_vs_nws_pct']:+.2f}% | {c['delta_torque_vs_base_pct']:+.2f}% "
            f"| {c['delta_oil_vs_nws_pct']:+.2f}% | {c['delta_oil_vs_base_pct']:+.2f}% "
            f"| {c['thin_power_w']:.2f} | {g_str} | **{gate_str}** |"
        )
    lines.extend(
        [
            "",
            "## Small-Set Regressions (`no_suction_below_kernel_sum = 0.75`, `wall_map_corner_convex_only = true`)",
            "",
            "| Case | Key Metric | Limit | Guard / Runaways | Status |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    ss = result["small_set"]
    sp = ss.get("splash_4mm", {})
    if sp.get("status") == "done":
        lines.append(
            f"| `splash_4mm` (`listless_float4`) | {sp['m109_checks_passed']}/{sp['m109_checks_total']} checks, `T={sp['disk_torque_nm']:.4f} N·m` ({sp['torque_delta_pct']:+.2f}%), `put_back={sp['put_back_pct']:.4f}%`, `scatter={sp['sump_scatter_pa']:.2f} Pa` | 9/9, ±5.0%, ≤0.161%, <100 Pa | runaways={sp['runaways']} | **{'PASS' if sp['passed'] else 'FAIL'}** |"
        )
    rg = ss.get("ring_2mm", {})
    if rg.get("status") == "done":
        lines.append(
            f"| `ring_2mm` (`listless_float4`) | `drag_D_14ms={rg['drag_D_14ms']:.4f}` ({rg['drag_delta_pct']:+.2f}%) | ±2.0% of 0.9075, 0 guard | guard={rg['guard_uses']} | **{'PASS' if rg['passed'] else 'FAIL'}** |"
        )
    rs = ss.get("rest_4mm", {})
    if rs.get("status") == "done":
        lines.append(
            f"| `rest_4mm` (`listless_float4`) | `sump_scatter_pa={rs['sump_scatter_pa']:.2f} Pa` | <100.0 Pa, 0 guard | guard={rs['guard_uses']} | **{'PASS' if rs['passed'] else 'FAIL'}** |"
        )
    for k, lbl in (("mixed_2mm_std", "mixed_2mm (std)"), ("mixed_2mm_listless", "mixed_2mm (`listless_float4`)")):
        mx = ss.get(k, {})
        if mx.get("status") == "done":
            par = f", parity={mx['listless_parity_pct']:+.4f}%" if "listless_parity_pct" in mx else ""
            lines.append(
                f"| `{lbl}` | `T={mx['disk_torque_nm']:.5f} N·m` ({mx['torque_delta_pct']:+.2f}%){par} | ±2.0%, parity ≤0.5%, ≤1 runaway | runaways={mx['runaways']}, ledger={mx['ledger_closes']} | **{'PASS' if mx['passed'] else 'FAIL'}** |"
            )
    return "\n".join(lines) + "\n"


def format_summary_md(result: dict[str, Any]) -> str:
    j = result["judgment"]
    comps = j["comparisons"]
    op11_1 = comps.get("op11_1mm", {})
    op11_2 = comps.get("op11_2mm", {})
    op03_1 = comps.get("op03_1mm", {})
    op03_2 = comps.get("op03_2mm", {})

    lines = [
        "# M1-118 `no_suction_below_kernel_sum = 0.75` on `listless_float4` — Summary (R26/A106)",
        "",
        "LLM-built (R26/A106), not expert-reviewed. Executed on `NVIDIA RTX A2000 12GB` against pre-committed [RULES.md](RULES.md). Archived PR #360 FZG-width single-wheel baselines (`locked_baseline`, `no_wall_suction`) verified by SHA-256 against `validation/runs/M1-118/fzg_width_wheel_check/result.json`. Raw outputs: `/work/particlesimulation-data/validation/runs/M1-118/listless_thin_suction/run1` (full `raw_sha256` manifest in [result.json](result.json)).",
        "",
        f"## Pre-Committed Verdict: `{j['verdict']}`",
        "",
    ]
    if op11_1.get("available"):
        lines.append(
            f"- **Primary Decision 0033 §7 Gate (`OP-11 1 mm`, `thin_suction_075` vs `no_wall_suction`):** "
            f"**{'PASS' if op11_1['passes_nws_gate'] else 'FAIL'}** — `Δtorque = {op11_1['delta_torque_vs_nws_pct']:+.2f}%` (limit `< 5.0%`), "
            f"`Δoil_carried = {op11_1['delta_oil_vs_nws_pct']:+.2f}%` (limit `< 10.0%`). "
            f"Vs `locked_baseline`: `Δtorque = {op11_1['delta_torque_vs_base_pct']:+.2f}%`, `Δoil_carried = {op11_1['delta_oil_vs_base_pct']:+.2f}%`, "
            f"`P = {op11_1['thin_power_w']:.2f} W` (vs `{op11_1['base_power_w']:.2f} W` baseline, `{op11_1['nws_power_w']:.2f} W` `no_wall_suction`), "
            f"`wall_map_guard` = `{op11_1['guard_thin_uses']:,}` (`{op11_1['guard_reduction_vs_base']:.2f}x` cut vs `{op11_1['guard_base_uses']:,}`)."
        )
    if op11_2.get("available"):
        lines.append(
            f"- **`OP-11 2 mm` (`thin_suction_075` vs `no_wall_suction` / `locked_baseline`):** "
            f"vs `nws` `Δtorque = {op11_2['delta_torque_vs_nws_pct']:+.2f}%`, `Δoil = {op11_2['delta_oil_vs_nws_pct']:+.2f}%`; "
            f"vs `base` `Δtorque = {op11_2['delta_torque_vs_base_pct']:+.2f}%`, `Δoil = {op11_2['delta_oil_vs_base_pct']:+.2f}%`."
        )
    if op03_1.get("available"):
        lines.append(
            f"- **`OP-03 1 mm` (`thin_suction_075` vs `no_wall_suction` / `locked_baseline`):** "
            f"vs `nws` `Δtorque = {op03_1['delta_torque_vs_nws_pct']:+.2f}%`, `Δoil = {op03_1['delta_oil_vs_nws_pct']:+.2f}%`; "
            f"vs `base` `Δtorque = {op03_1['delta_torque_vs_base_pct']:+.2f}%`, `Δoil = {op03_1['delta_oil_vs_base_pct']:+.2f}%`, "
            f"`wall_map_guard` = `{op03_1['guard_thin_uses']:,}` (`{op03_1['guard_reduction_vs_base']:.2f}x` cut vs `{op03_1['guard_base_uses']:,}`)."
        )
    if op03_2.get("available"):
        lines.append(
            f"- **`OP-03 2 mm` (`thin_suction_075` vs `no_wall_suction` / `locked_baseline`):** "
            f"vs `nws` `Δtorque = {op03_2['delta_torque_vs_nws_pct']:+.2f}%`, `Δoil = {op03_2['delta_oil_vs_nws_pct']:+.2f}%`; "
            f"vs `base` `Δtorque = {op03_2['delta_torque_vs_base_pct']:+.2f}%`, `Δoil = {op03_2['delta_oil_vs_base_pct']:+.2f}%`."
        )
    lines.extend(
        [
            f"- **Small-Set Non-Regression (`splash_4mm`, `ring_2mm`, `rest_4mm`, `mixed_2mm` std & `listless_float4`):** "
            f"**{'ALL PASS' if j['small_set_all_passed'] else 'FAIL'}** (`all_healthy = {j['all_healthy']}`).",
            "",
            "![2D spatial mid-z particle slices and torque time series](slices_listless_thin_suction.png)",
            "",
            "## Full Metrics Table",
            "",
            "See [table.md](table.md) and machine-readable [result.json](result.json).",
            "",
            "## Reproducibility",
            "",
            "```sh",
            "python3 validation/runs/M1-118/listless_thin_suction/test_analyse.py",
            "python3 validation/runs/M1-118/listless_thin_suction/analyse.py judge --out /work/particlesimulation-data/validation/runs/M1-118/listless_thin_suction/run1 --report-dir validation/runs/M1-118/listless_thin_suction --render-slices",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def judge(
    out_dir: pathlib.Path,
    report_dir: pathlib.Path,
    stage_check: int | None = None,
    render_slices_flag: bool = False,
) -> dict[str, Any]:
    pr360 = verify_pr360_archives(PR360_RAW_DIR, PR360_RESULT_JSON)
    spacings = (2.0,) if stage_check == 1 else (2.0, 1.0)
    fzg_runs: dict[str, dict[str, Any]] = {}
    raw_sha256: dict[str, dict[str, str]] = {}
    for dp in spacings:
        for op in ("op11", "op03"):
            summary, hashes = analyze_fzg_run(out_dir, op, dp)
            fzg_runs[summary["id"]] = summary
            if hashes:
                raw_sha256[summary["id"]] = hashes

    small_set, small_hashes = analyze_small_set_runs(out_dir)
    raw_sha256.update(small_hashes)

    judgment = compute_verdict(
        fzg_runs=fzg_runs,
        pr360_ref_runs=pr360["ref_runs"],
        pr360_hashes_ok=pr360["all_ok"],
        small_set=small_set,
        stage_only=stage_check,
    )

    result = {
        "assignment": "R26/A106",
        "item": "M1-118-listless-thin-suction",
        "decision": "0033-section-7",
        "thin_ksum_threshold": THIN_KSUM_THRESHOLD,
        "raw_output_dir": "/work/particlesimulation-data/validation/runs/M1-118/listless_thin_suction/run1",
        "pr360_archive_dir": "/work/particlesimulation-data/validation/runs/M1-118/fzg_width_wheel_check/run1",
        "pr360_archive_hashes_ok": pr360["all_ok"],
        "pr360_archive_verified": pr360["verified_runs"],
        "fzg_runs": fzg_runs,
        "small_set": small_set,
        "judgment": judgment,
        "raw_sha256": raw_sha256,
    }

    if stage_check == 1:
        print(f"[stage1-check] verdict={judgment['verdict']} all_healthy={judgment['all_healthy']} fzg_healthy={judgment['fzg_healthy']} small_set_healthy={judgment['small_set_healthy']}")
        if not judgment["all_healthy"]:
            print(json.dumps(result, indent=2, sort_keys=True))
            sys.exit(1)
        return result

    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (report_dir / "table.md").write_text(format_table_md(result), encoding="utf-8")
    (report_dir / "SUMMARY.md").write_text(format_summary_md(result), encoding="utf-8")
    if render_slices_flag:
        render_slices(out_dir, PR360_RAW_DIR, report_dir / "slices_listless_thin_suction.png")
    print(f"[judge] verdict={judgment['verdict']} all_healthy={judgment['all_healthy']} op11_1mm_pass={judgment['op11_1mm_nws_gate_passed']} small_set_pass={judgment['small_set_all_passed']}")
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="M1-118 R26/A106 listless thin-suction check")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--binary", required=True, type=pathlib.Path)
    p_prep.add_argument("--out", required=True, type=pathlib.Path)

    p_run = sub.add_parser("run")
    p_run.add_argument("--stage", required=True, type=int, choices=(1, 2))
    p_run.add_argument("--binary", required=True, type=pathlib.Path)
    p_run.add_argument("--out", required=True, type=pathlib.Path)

    p_j = sub.add_parser("judge")
    p_j.add_argument("--out", required=True, type=pathlib.Path)
    p_j.add_argument("--report-dir", required=True, type=pathlib.Path)
    p_j.add_argument("--stage-check", type=int, default=None, choices=(1,))
    p_j.add_argument("--render-slices", action="store_true")

    args = ap.parse_args()
    if args.cmd == "prepare":
        prepare(args.binary, args.out)
    elif args.cmd == "run":
        run_stage(args.stage, args.binary, args.out)
    elif args.cmd == "judge":
        judge(args.out, args.report_dir, stage_check=args.stage_check, render_slices_flag=args.render_slices)


if __name__ == "__main__":
    main()
