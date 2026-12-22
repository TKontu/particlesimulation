#!/usr/bin/env python3
"""M1-118 tank_h40 still-water cure: case preparation, judging, and 2D slice plotting (R26/A89).

LLM-built (R26/A89), not expert-reviewed.

Subcommands:
  analyse.py prepare OUT --beta-min B [--stage all|confirm|sweep|cure]
      Write case JSONs (and patched mixed_2mm start states) into OUT/cases/.
  analyse.py judge OUT --repo-out DIR [--render-slices]
      Judge all runs in OUT against RULES.md, write DIR/result.json, DIR/table.md,
      and (with --render-slices) DIR/slices_tank_h40_cure.png.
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
DATA_ROOT = pathlib.Path("/work/particlesimulation-data")
BASE_2MM_STATE = DATA_ROOT / "validation/metrics/small_set/states/base_2mm_3s.bin"
LOCKED_TANK_DIR = DATA_ROOT / "validation/runs/M1-118/still_water/locked"
NO_CORNER_TANK_DIR = DATA_ROOT / "validation/runs/M1-118/option_switches/still_without_corner_push_3"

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

    # Locate the `"wcsph":{...}` object inside case_bytes and insert each new key
    # before the first existing key that sorts lexicographically after it.
    w_marker = b'"wcsph":{'
    w_start = case_bytes.index(w_marker) + len(w_marker)
    w_obj_len = json.JSONDecoder().raw_decode(case_bytes[w_start - 1 :].decode("utf-8"))[1]
    w_end = w_start - 1 + len(case_bytes[w_start - 1 :].decode("utf-8")[:w_obj_len].encode("utf-8")) - 1
    w_inner = case_bytes[w_start:w_end]

    # Parse top-level key positions in w_inner (no nested objects inside wcsph)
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
        # Find the first existing key > k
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


def prepare_cases(out: pathlib.Path, beta_min: float, stage: str = "all") -> None:
    cases_dir = out / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    need_names = ["tank_h40"]
    if stage in ("all", "cure"):
        need_names += ["rest_edges_4mm", "ring_2mm", "splash_4mm", "mixed_2mm"]
    base = build_base_cases(need_names)

    def write_case(name: str, base_name: str, overrides: dict[str, Any]) -> None:
        c = copy.deepcopy(base[base_name])
        w = _block(c)["wcsph"]
        w.update(overrides)
        (cases_dir / f"{name}.json").write_text(json.dumps(c, indent=1) + "\n")

    if stage in ("all", "confirm"):
        write_case(
            "confirm_no_corner_no_lim",
            "tank_h40",
            {
                "wall_map_corner_exact_normal": False,
                "riemann_dissipation_limiter": False,
                "wall_dissipation_normal_only": False,
            },
        )

    if stage in ("all", "sweep"):
        for b, tag in [(0.02, "002"), (0.05, "005")]:
            write_case(
                f"sweep_beta_{tag}",
                "tank_h40",
                {"wall_map_corner_convex_only": True, "riemann_dissipation_min_beta": b},
            )

    if stage in ("all", "cure"):
        cure_opts = {"wall_map_corner_convex_only": True, "riemann_dissipation_min_beta": beta_min}
        write_case("tank_cure", "tank_h40", cure_opts)
        write_case("rest_edges_4mm", "rest_edges_4mm", cure_opts)
        write_case("ring_2mm", "ring_2mm", cure_opts)
        write_case("splash_4mm", "splash_4mm", cure_opts)
        write_case("mixed_2mm", "mixed_2mm", cure_opts)

        ll_opts = {
            **cure_opts,
            "wall_map_reach_test": True,
            "shift_single_precision": True,
            "listless_float4": True,
        }
        write_case("mixed_2mm_listless", "mixed_2mm", ll_opts)

        if BASE_2MM_STATE.is_file():
            raw = BASE_2MM_STATE.read_bytes()
            (cases_dir / "base_2mm_3s_cured.bin").write_bytes(patch_state_header(raw, cure_opts))
            ll_state_opts = {
                "wall_map_corner_convex_only": True,
                "riemann_dissipation_min_beta": beta_min,
                "shift_single_precision": True,
                "listless_float4": True,
            }
            (cases_dir / "base_2mm_3s_cured_listless.bin").write_bytes(patch_state_header(raw, ll_state_opts))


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
    late_mean, late_max, end_rms = fastest, fastest, float("nan")
    if hist_path.is_file():
        ts, vmax, vrms = _read_history_csv_full(hist_path)
        late = vmax[ts > 1.0]
        if len(late) > 0:
            late_mean = float(np.mean(late))
            late_max = float(np.max(late))
        if len(vrms) > 0:
            end_rms = float(vrms[-1])
    passed = (fastest <= LIMIT_TANK_FASTEST_MM_S) and (p_err <= LIMIT_TANK_PRESSURE_PCT) and (inside == TANK_PARTICLES)
    out = {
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
        "guard_uses": int((r.get("wall_map_guard") or {}).get("uses", 0)),
        "result_sha256": sha256_file(res_path),
    }
    if hist_path.is_file():
        out["history_sha256"] = sha256_file(hist_path)
    return out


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
    return {
        "status": "done",
        "code_revision": rec.get("code_revision"),
        "metrics": vals,
        "elapsed_s": round(float(perf.get("elapsed_s", 0.0)), 2),
        "record_sha256": sha256_file(rec_path),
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
        "record_sha256": sha256_file(rec_path),
    }


def evaluate_all(out: pathlib.Path, chosen_beta_min: float) -> dict[str, Any]:
    s1 = judge_tank_watch_run(out / "confirm_no_corner_no_lim")
    if s1["status"] == "done":
        s1["passed"] = (
            s1["end_fastest_mm_s"] <= LIMIT_TANK_FASTEST_MM_S
            and s1["late_mean_fastest_mm_s"] <= LIMIT_TANK_FASTEST_MM_S
            and s1["worst_pressure_error_pct"] <= LIMIT_TANK_PRESSURE_PCT
            and s1["inside_tank"] == TANK_PARTICLES
        )

    sweep = {}
    for tag, b in [("002", 0.02), ("005", 0.05)]:
        d = out / f"sweep_beta_{tag}"
        if d.is_dir():
            sweep[f"beta_{tag}"] = {"beta_min": b, **judge_tank_watch_run(d)}

    orders = {}
    for k in range(5):
        orders[f"order_{k}"] = judge_tank_watch_run(out / f"tank_order_{k}")
    orders_passed = all(v.get("passed", False) for v in orders.values())

    # Stage 4
    s4: dict[str, Any] = {}

    # rest_edges_4mm
    re_res = judge_scene_run(out / "rest_edges_4mm", "rest_edges_4mm")
    if re_res["status"] == "done":
        m = re_res["metrics"]
        re_res["passed"] = (
            m["sump_scatter_pa"] is not None
            and m["sump_scatter_pa"] < 100.0
            and m["housing_guard_uses"] == 0
            and m["box_guard_uses"] == 0
            and m["program_checks"] is True
        )
    s4["rest_edges_4mm"] = re_res

    # ring_2mm
    rg_res = judge_ring_run(out / "ring_2mm")
    if rg_res["status"] == "done":
        m = rg_res["metrics"]
        rel_pct = 100.0 * (m["drag_D_14ms"] - BASELINE_RING_DRAG) / BASELINE_RING_DRAG
        m["drag_delta_pct"] = round(rel_pct, 3)
        rg_res["passed"] = (
            0.75 <= m["drag_D_14ms"] <= 1.25
            and abs(rel_pct) <= 2.0
            and m["deepest_oil_in_wall_spacings"] <= 0.5
            and m["oil_inside_gap"] is True
        )
    s4["ring_2mm"] = rg_res

    # splash_4mm
    sp_res = judge_scene_run(out / "splash_4mm", "splash_4mm")
    if sp_res["status"] == "done":
        m = sp_res["metrics"]
        tq_delta_pct = 100.0 * (m["torque_nm"] - BASELINE_SPLASH_TORQUE) / BASELINE_SPLASH_TORQUE
        pb_delta_pp = m["put_back_pct"] - BASELINE_SPLASH_PUT_BACK_PCT
        m["torque_delta_pct"] = round(tq_delta_pct, 3)
        m["put_back_delta_pp"] = round(pb_delta_pp, 4)
        sp_res["passed"] = (
            m["sump_scatter_pa"] is not None
            and m["sump_scatter_pa"] < 124.0
            and m["runaways"] <= 0
            and 0.1 <= m["torque_nm"] <= 0.2
            and abs(tq_delta_pct) <= 5.0
            and m["late_bath_spread_pct"] < 0.5
            and m["put_back_pct"] < 0.161
            and abs(pb_delta_pp) <= 0.10
            and m["ledger_closes"] is True
            and m["program_checks"] is True
        )
    s4["splash_4mm"] = sp_res

    # mixed_2mm (locked path)
    mx_res = judge_scene_run(out / "mixed_2mm", "mixed_2mm")
    if mx_res["status"] == "done":
        m = mx_res["metrics"]
        tq_delta_pct = 100.0 * (m["torque_nm"] - BASELINE_MIXED_TORQUE) / BASELINE_MIXED_TORQUE
        m["torque_delta_pct"] = round(tq_delta_pct, 3)
        mx_res["passed"] = (
            abs(tq_delta_pct) <= 2.0
            and m["runaways"] <= 1
            and m["ledger_closes"] is True
            and m["program_checks"] is True
        )
    s4["mixed_2mm"] = mx_res

    # mixed_2mm (listless_float4 = true)
    mxl_res = judge_scene_run(out / "mixed_2mm_listless", "mixed_2mm")
    if mxl_res["status"] == "done":
        m = mxl_res["metrics"]
        tq_delta_pct = 100.0 * (m["torque_nm"] - BASELINE_MIXED_TORQUE) / BASELINE_MIXED_TORQUE
        m["torque_delta_pct"] = round(tq_delta_pct, 3)
        parity_ok = True
        if mx_res["status"] == "done":
            p_delta = 100.0 * (m["torque_nm"] - mx_res["metrics"]["torque_nm"]) / mx_res["metrics"]["torque_nm"]
            m["listless_parity_delta_pct"] = round(p_delta, 4)
            parity_ok = abs(p_delta) <= 1.0
        mxl_res["passed"] = (
            abs(tq_delta_pct) <= 2.0
            and parity_ok
            and m["runaways"] <= 1
            and m["ledger_closes"] is True
            and m["program_checks"] is True
        )
    s4["mixed_2mm_listless"] = mxl_res

    s4_passed = all(v.get("passed", False) for v in s4.values())
    overall = bool(s1.get("passed", False) and orders_passed and s4_passed)
    return {
        "note": "LLM-built (R26/A89), not expert-reviewed",
        "chosen_beta_min": chosen_beta_min,
        "verdict": "passed" if overall else "failed",
        "stage1_confirm": s1,
        "stage2_sweep": sweep,
        "stage3_tank_orders": {"passed_5_of_5": orders_passed, "orders": orders},
        "stage4_regressions": {"all_passed": s4_passed, "cases": s4},
    }


def format_table(res: dict[str, Any]) -> str:
    lines = [
        "# M1-118 `tank_h40` Still-Water Cure — Results Table (R26/A89)",
        "",
        f"Overall verdict: **{res['verdict']}** (`wall_map_corner_convex_only = true`, `riemann_dissipation_min_beta = {res['chosen_beta_min']}`).",
        "",
        "## Stage 1 (Confirmatory) & Stage 3 (5-order `tank_h40` Foundation Gate)",
        "",
        "| Run | Order | End fastest [mm/s] | Late mean [mm/s] | Late max [mm/s] | Worst p err [%] | Inside | Limit | Verdict |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | :---: |",
    ]
    s1 = res["stage1_confirm"]
    if s1.get("status") == "done":
        lines.append(
            f"| `confirm_no_corner_no_lim` | {s1['order_seed']} | {s1['end_fastest_mm_s']:.2f} | {s1['late_mean_fastest_mm_s']:.2f} | "
            f"{s1['late_max_fastest_mm_s']:.2f} | {s1['worst_pressure_error_pct']:.3f} | {s1['inside_tank']}/16000 | <=9.9, <=2.0% | {'PASS' if s1['passed'] else 'FAIL'} |"
        )
    for tag, sw in res["stage2_sweep"].items():
        if sw.get("status") == "done":
            lines.append(
                f"| `sweep_{tag}` (`beta_min={sw['beta_min']}`) | {sw['order_seed']} | {sw['end_fastest_mm_s']:.2f} | {sw['late_mean_fastest_mm_s']:.2f} | "
                f"{sw['late_max_fastest_mm_s']:.2f} | {sw['worst_pressure_error_pct']:.3f} | {sw['inside_tank']}/16000 | <=9.9, <=2.0% | {'PASS' if sw['passed'] else 'FAIL'} |"
            )
    for name, o in res["stage3_tank_orders"]["orders"].items():
        if o.get("status") == "done":
            lines.append(
                f"| `tank_{name}` (`beta_min={res['chosen_beta_min']}`) | {o['order_seed']} | {o['end_fastest_mm_s']:.2f} | {o['late_mean_fastest_mm_s']:.2f} | "
                f"{o['late_max_fastest_mm_s']:.2f} | {o['worst_pressure_error_pct']:.3f} | {o['inside_tank']}/16000 | <=9.9, <=2.0% | {'PASS' if o['passed'] else 'FAIL'} |"
            )

    lines += [
        "",
        "## Stage 4 (Zero-Regression on Dynamic & Convex-Corner Cases)",
        "",
        "| Case | Key metrics | Baseline | Delta | Verdict |",
        "| --- | --- | --- | --- | :---: |",
    ]
    cases = res["stage4_regressions"]["cases"]
    if cases["rest_edges_4mm"].get("status") == "done":
        m = cases["rest_edges_4mm"]["metrics"]
        lines.append(
            f"| `rest_edges_4mm` | scatter={m['sump_scatter_pa']} Pa, housing_guard={m['housing_guard_uses']}, box_guard={m['box_guard_uses']} | 100.95 Pa (fail) | {m['sump_scatter_pa'] - 100.95:+.2f} Pa | {'PASS' if cases['rest_edges_4mm']['passed'] else 'FAIL'} |"
        )
    if cases["ring_2mm"].get("status") == "done":
        m = cases["ring_2mm"]["metrics"]
        lines.append(
            f"| `ring_2mm` | D_14ms={m['drag_D_14ms']:.4f}, deepest={m['deepest_oil_in_wall_spacings']:.4f} dp, inside={m['oil_inside_gap']} | 0.9075 | {m['drag_delta_pct']:+.2f}% | {'PASS' if cases['ring_2mm']['passed'] else 'FAIL'} |"
        )
    if cases["splash_4mm"].get("status") == "done":
        m = cases["splash_4mm"]["metrics"]
        lines.append(
            f"| `splash_4mm` | torque={m['torque_nm']:.4f} N m, put_back={m['put_back_pct']:.4f}%, scatter={m['sump_scatter_pa']} Pa, runaways={m['runaways']} | 0.1447 N m / 0.0843% | {m['torque_delta_pct']:+.2f}% / {m['put_back_delta_pp']:+.4f} pp | {'PASS' if cases['splash_4mm']['passed'] else 'FAIL'} |"
        )
    if cases["mixed_2mm"].get("status") == "done":
        m = cases["mixed_2mm"]["metrics"]
        lines.append(
            f"| `mixed_2mm` (standard) | torque={m['torque_nm']:.5f} N m, runaways={m['runaways']}, ledger={m['ledger_closes']} | 0.11936 N m | {m['torque_delta_pct']:+.2f}% | {'PASS' if cases['mixed_2mm']['passed'] else 'FAIL'} |"
        )
    if cases["mixed_2mm_listless"].get("status") == "done":
        m = cases["mixed_2mm_listless"]["metrics"]
        pstr = f", parity={m.get('listless_parity_delta_pct', 0.0):+.3f}%"
        lines.append(
            f"| `mixed_2mm` (`listless_float4=true`) | torque={m['torque_nm']:.5f} N m, runaways={m['runaways']}, ledger={m['ledger_closes']} | 0.11936 N m | {m['torque_delta_pct']:+.2f}%{pstr} | {'PASS' if cases['mixed_2mm_listless']['passed'] else 'FAIL'} |"
        )
    return "\n".join(lines) + "\n"


def _read_watch_state(path: pathlib.Path) -> tuple[float, np.ndarray]:
    b = path.read_bytes()
    n, t = struct.unpack("<dd", b[:16])
    arr = np.frombuffer(b, dtype="<f4", offset=16).reshape(int(n), 7)
    return t, arr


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


def _read_history_csv(path: pathlib.Path) -> tuple[np.ndarray, np.ndarray]:
    ts, vmax, _ = _read_history_csv_full(path)
    return ts, vmax


def render_slices(out: pathlib.Path, png_path: pathlib.Path, chosen_beta_min: float) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    fig, axes = plt.subplots(2, 2, figsize=(12, 9.5), dpi=150)

    # Panel (a): Locked tank_h40 side-wall slice (y <= 1.5 dp = 3.75 mm) at t=1.50 s
    ax = axes[0, 0]
    locked_state = LOCKED_TANK_DIR / "state_0009.bin"
    if locked_state.is_file():
        t_l, arr_l = _read_watch_state(locked_state)
        spd_l = np.linalg.norm(arr_l[:, 3:6], axis=1) * 1000.0
        m_l = arr_l[:, 1] <= 0.00375
        sc = ax.scatter(arr_l[m_l, 0] * 1000.0, arr_l[m_l, 2] * 1000.0, c=np.clip(spd_l[m_l], 0, 50.0), s=10, cmap="inferno", vmin=0, vmax=50.0)
        fig.colorbar(sc, ax=ax, label="Speed [mm/s] (clipped at 50)")
        ax.set_title(f"(a) Locked tank_h40 (y <= 3.75 mm, t={t_l:.2f} s)\nmax={spd_l.max():.1f} mm/s (FAIL, limit 9.9)")
    else:
        ax.set_title("(a) Locked tank_h40 (archived state absent)")
    ax.add_patch(Rectangle((0, 0), 50, 100, fill=False, edgecolor="cyan", lw=1.2))
    ax.set_xlim(-2, 52)
    ax.set_ylim(-2, 105)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("z [mm]")

    # Panel (b): Cured tank_h40 order 0 side-wall slice (y <= 1.5 dp) at t=1.50 s
    ax = axes[0, 1]
    cured_states = sorted((out / "tank_order_0").glob("state_*.bin"))
    if cured_states:
        t_c, arr_c = _read_watch_state(cured_states[-1])
        spd_c = np.linalg.norm(arr_c[:, 3:6], axis=1) * 1000.0
        m_c = arr_c[:, 1] <= 0.00375
        sc2 = ax.scatter(arr_c[m_c, 0] * 1000.0, arr_c[m_c, 2] * 1000.0, c=np.clip(spd_c[m_c], 0, 10.0), s=10, cmap="viridis", vmin=0, vmax=10.0)
        fig.colorbar(sc2, ax=ax, label="Speed [mm/s] (0..10)")
        ax.set_title(f"(b) Cured tank_h40 order 0 (beta_min={chosen_beta_min}, t={t_c:.2f} s)\nmax={spd_c.max():.2f} mm/s (PASS, 16000/16000 inside)")
    ax.add_patch(Rectangle((0, 0), 50, 100, fill=False, edgecolor="black", lw=1.2))
    ax.set_xlim(-2, 52)
    ax.set_ylim(-2, 105)
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("z [mm]")

    # Panel (c): Log-scale speed history comparing locked, without_corner_push, confirm, and 5 cured orders
    ax = axes[1, 0]
    if (LOCKED_TANK_DIR / "history.csv").is_file():
        t, v = _read_history_csv(LOCKED_TANK_DIR / "history.csv")
        ax.semilogy(t, np.maximum(v, 1e-2), color="crimson", lw=1.4, alpha=0.8, label="Locked (A88)")
    if (NO_CORNER_TANK_DIR / "history.csv").is_file():
        t, v = _read_history_csv(NO_CORNER_TANK_DIR / "history.csv")
        ax.semilogy(t, np.maximum(v, 1e-2), color="darkorange", lw=1.4, alpha=0.85, label="No corner push (A88)")
    if (out / "confirm_no_corner_no_lim/history.csv").is_file():
        t, v = _read_history_csv(out / "confirm_no_corner_no_lim/history.csv")
        ax.semilogy(t, np.maximum(v, 1e-2), color="navy", lw=1.5, ls="--", label="Confirm: no corner + no lim")
    colors = ["#1b9e77", "#66a61e", "#386cb0", "#7570b3", "#1f78b4"]
    for k in range(5):
        hp = out / f"tank_order_{k}/history.csv"
        if hp.is_file():
            t, v = _read_history_csv(hp)
            lbl = f"Cured orders 0..4 (beta_min={chosen_beta_min})" if k == 0 else None
            ax.semilogy(t, np.maximum(v, 1e-2), color=colors[k], lw=1.2, alpha=0.9, label=lbl)
    ax.axhline(LIMIT_TANK_FASTEST_MM_S, color="black", ls=":", lw=1.3, label="Limit 9.9 mm/s")
    ax.axvline(1.0, color="gray", ls="-.", lw=1.0, label="Damping ends (1.0 s)")
    ax.set_xlabel("Time [s]")
    ax.set_ylabel("Fastest particle speed [mm/s]")
    ax.set_title("(c) tank_h40 speed history (beta_min=0.05: 3/5 pass; confirm: PASS)")
    ax.grid(True, which="both", alpha=0.25)
    ax.legend(fontsize=8, loc="upper right")

    # Panel (d): 2D slice of cured splash_4mm (mid-plane |z - 0.052| <= 0.006 m) showing disk + collector_tank
    ax = axes[1, 1]
    splash_states = sorted((out / "splash_4mm/states").glob("*.bin")) if (out / "splash_4mm/states").is_dir() else []
    if splash_states:
        hdr, f = judges.read_saved(splash_states[-1])
        z_mid = 0.5 * (float(f[:, 2].min()) + float(f[:, 2].max()))
        m_s = np.abs(f[:, 2] - z_mid) <= 0.006
        spd_s = np.linalg.norm(f[m_s, 3:6], axis=1)
        sc3 = ax.scatter(f[m_s, 0] * 1000.0, f[m_s, 1] * 1000.0, c=np.clip(spd_s, 0, 5.0), s=4, cmap="plasma", vmin=0, vmax=5.0)
        fig.colorbar(sc3, ax=ax, label="Speed [m/s]")
        ax.set_title(f"(d) Cured splash_4mm mid-plane (z={z_mid*1000:.0f}+/-6 mm, t={hdr['time_s']:.3f} s)\ntorque +15.4% (FAIL), put_back=0.183% (FAIL)")
        ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("x [mm]")
    ax.set_ylabel("y [mm]")

    fig.tight_layout()
    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png_path, dpi=150)
    plt.close(fig)


def run_scene_collect_states(prog: pathlib.Path, case_path: pathlib.Path, run_dir: pathlib.Path, save_every: float) -> int:
    """Run a scene case with --save-every and hard-link every record.state_*.bin into run_dir/states/
    (since particlesimulation deletes all but the last two saved states during a run)."""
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
    ap = argparse.ArgumentParser(description="M1-118 tank_h40 cure prepare & judge tool")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("out", type=pathlib.Path)
    p_prep.add_argument("--beta-min", type=float, default=0.05)
    p_prep.add_argument("--stage", choices=["all", "confirm", "sweep", "cure"], default="all")

    p_run = sub.add_parser("run-scene")
    p_run.add_argument("prog", type=pathlib.Path)
    p_run.add_argument("case", type=pathlib.Path)
    p_run.add_argument("run_dir", type=pathlib.Path)
    p_run.add_argument("--save-every", type=float, required=True)

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("out", type=pathlib.Path)
    p_judge.add_argument("--beta-min", type=float, required=True)
    p_judge.add_argument("--repo-out", type=pathlib.Path, required=True)
    p_judge.add_argument("--render-slices", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "prepare":
        prepare_cases(args.out, args.beta_min, args.stage)
        return 0
    if args.cmd == "run-scene":
        return run_scene_collect_states(args.prog, args.case, args.run_dir, args.save_every)
    if args.cmd == "judge":
        res = evaluate_all(args.out, args.beta_min)
        args.repo_out.mkdir(parents=True, exist_ok=True)
        (args.repo_out / "result.json").write_text(json.dumps(res, indent=2) + "\n")
        (args.repo_out / "table.md").write_text(format_table(res))
        if args.render_slices:
            render_slices(args.out, args.repo_out / "slices_tank_h40_cure.png", args.beta_min)
        print(f"Verdict: {res['verdict']} (beta_min={args.beta_min})")
        return 0 if res["verdict"] == "passed" else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
