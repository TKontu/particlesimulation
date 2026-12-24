#!/usr/bin/env python3
"""Analyse M1-035 base_1mm study records (2.0, 1.5, 1.0 mm) against pre-committed RULES.md.

LLM-built (R26/A132), not expert-reviewed.
Reuses validation/runs/M1-035/verdict.py math (at, flow, steady, gates, housing_walls,
removed_and_collected, geometry, role) and scripts/render_2d_slices.py without mutating any
existing M1-035 files.

Produces:
  - Deterministic summary.json (with provenance, scheme diff vs SCHEME.json, SHA-256 manifest
    of raw outputs > 100 kB, per-spacing health/steadiness/Q/U_stat/E/M1-084/guard/VRAM/GPU-h/s,
    U_num for (1.5, 1.0) mm with (2.0, 1.5, 1.0) monotonicity check, scheme-delta vs historical
    base_1.5mm = 64.3 mL/s, and pre-committed outcome-ladder verdict)
  - Multi-panel summary chart PNG (summary_chart.png)
  - Optional 2D spatial particle slices via scripts/render_2d_slices.py (--render-slices)
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import pathlib
import struct
import subprocess
import sys
import tempfile
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[3]
VERDICT_PATH = REPO_ROOT / "validation/runs/M1-035/verdict.py"
SCHEME_PATH = REPO_ROOT / "validation/runs/M1-035/SCHEME.json"
HIST_15MM_PATH = REPO_ROOT / "validation/runs/M1-035/step2_15mm_summary.json"
RENDER_SLICES_PATH = REPO_ROOT / "scripts/render_2d_slices.py"
DEFAULT_RAW_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-035/base_1mm")

SUPPORTED_SPACINGS_MM: tuple[float, ...] = (2.0, 1.5, 1.0)
RUNAWAY_SHARE_LIMIT: float = 0.01  # 1.0% of initial fluid
GUARD_EVER_PUT_BACK_LIMIT: float = 0.01  # 1.0% per simulated second (<= 1.0% at <= 1 s; <= 3.0% at 3 s)
GUARD_USES_PER_STEP_LIMIT: float = 0.0002  # 0.02% of initial fluid
GUARD_IMPULSE_SHARE_LIMIT: float = 0.01  # 1.0% of bath weight * T_sim
RAW_MANIFEST_MIN_BYTES: int = 100 * 1024  # 100 kB (validation/RAW_OUTPUTS.md)
FILM_CAVEAT: str = (
    "At 1.0 mm, the ~1.3 mm disk oil film estimated by Leprince et al. (2012) is ~1.3 particles thick "
    "(barely above one layer); three spacings (2.0, 1.5, 1.0) mm do not by themselves prove asymptotic convergence order."
)


def _load_verdict() -> Any:
    spec = importlib.util.spec_from_file_location("m1_035_verdict", VERDICT_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load verdict.py from {VERDICT_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


VERDICT = _load_verdict()


def _extract_initial_fluid(scene: dict[str, Any]) -> int | None:
    if isinstance(scene.get("fluid_particles"), int):
        return scene["fluid_particles"]
    init = scene.get("initial_state")
    if isinstance(init, dict) and isinstance(init.get("fluid_particles"), int):
        return init["fluid_particles"]
    circ = scene.get("circulation")
    if isinstance(circ, dict):
        ledger = circ.get("ledger")
        if isinstance(ledger, dict) and isinstance(ledger.get("initial"), int):
            return ledger["initial"]
    return None


def _extract_perf(scene: dict[str, Any], end_s: float) -> dict[str, Any]:
    perf = scene.get("performance") if isinstance(scene.get("performance"), dict) else {}
    dev_mem = scene.get("device_memory") if isinstance(scene.get("device_memory"), dict) else {}
    elapsed_s = perf.get("elapsed_s")
    peak_mib = dev_mem.get("peak_device_memory_mib", perf.get("peak_device_memory_mib", scene.get("peak_device_memory_mib")))
    gpu_h_per_s = (float(elapsed_s) / 3600.0 / end_s) if isinstance(elapsed_s, (int, float)) and end_s > 0 else None
    return {
        "elapsed_s": float(elapsed_s) if isinstance(elapsed_s, (int, float)) else None,
        "gpu_h_per_s": round(gpu_h_per_s, 6) if gpu_h_per_s is not None else None,
        "peak_device_memory_mib": float(peak_mib) if isinstance(peak_mib, (int, float)) else None,
    }


def scheme_diff_vs_legacy(wcsph: dict[str, Any], legacy_scheme: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return sorted key-level diff of wcsph against validation/runs/M1-035/SCHEME.json."""
    ref = legacy_scheme if legacy_scheme is not None else json.loads(SCHEME_PATH.read_text())
    added: dict[str, Any] = {}
    changed: dict[str, dict[str, Any]] = {}
    removed: dict[str, Any] = {}
    for k in sorted(set(wcsph) | set(ref)):
        if k not in ref:
            added[k] = wcsph[k]
        elif k not in wcsph:
            removed[k] = ref[k]
        elif wcsph[k] != ref[k]:
            changed[k] = {"legacy": ref[k], "current": wcsph[k]}
    return {"added": added, "changed": changed, "removed": removed}


def sha256_file(path: pathlib.Path) -> str:
    """Compute streaming SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_raw_sha256_manifest(raw_dir: pathlib.Path, min_bytes: int = RAW_MANIFEST_MIN_BYTES) -> list[dict[str, Any]]:
    """Return deterministic SHA-256 manifest for all files > min_bytes under raw_dir."""
    if not raw_dir.exists():
        return []
    entries: list[dict[str, Any]] = []
    for p in sorted(raw_dir.rglob("*")):
        if not p.is_file():
            continue
        size = p.stat().st_size
        if size > min_bytes:
            entries.append(
                {
                    "rel_path": p.relative_to(raw_dir).as_posix(),
                    "size_bytes": size,
                    "sha256": sha256_file(p),
                }
            )
    return entries


def judge_record(rec: dict[str, Any], name: str) -> dict[str, Any]:
    """Judge one M1-035 base_1mm-study record (2.0, 1.5, or 1.0 mm) using verdict.py math + RULES.md gates."""
    out: dict[str, Any] = {
        "record": name,
        "role": None,
        "spacing_mm": None,
        "status": "fail_health",
        "reasons": [],
        "notes": [],
    }
    try:
        case = VERDICT.get(rec, "case")
        s = VERDICT.get(rec, "scene")
        dp = out["spacing_mm"] = round(VERDICT.get(case, "spacing_m") * 1e3, 6)
        c = VERDICT.get(s, "circulation")
        rows = VERDICT.get(c, "series")
        levels = VERDICT.get(c, "levels")
        vp = dp**3 * 1e-3  # mL per particle

        if len(rows) < 2 or len(levels) != len(rows):
            raise VERDICT.Bad("the series is empty or has no level for every row")
        numbers = [v for r in rows for v in r] + [r[0] for r in levels] + [v for r in levels for v in r[1]]
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in numbers):
            raise VERDICT.Bad("the series holds a value that is not a number")

        t = [r[0] for r in rows]
        ml = [r[1] * vp for r in rows]
        dt = VERDICT.get(s, "dt_s")
        ledger = VERDICT.get(c, "ledger")
        n_init = _extract_initial_fluid(s)

        out["provenance"] = {
            "code_revision": rec.get("code_revision"),
            "device": s.get("device") or rec.get("device"),
            "lease": rec.get("lease"),
            "precision": case["wcsph"].get("precision"),
            "scheme_diff_vs_legacy": scheme_diff_vs_legacy(case["wcsph"]),
        }
        out["performance"] = _extract_perf(s, t[-1])
        out["seen"] = {
            "end_s": t[-1],
            "initial_fluid_particles": n_init,
            "crossed_the_window_particles": rows[-1][1],
            "fastest_oil_m_s": s.get("max_speed_m_s"),
            "speed_limit_m_s": s.get("guard_speed_m_s"),
            "resumes": [
                {
                    "at_s": r.get("time_s"),
                    "end_before_s": r.get("end_time_before_s"),
                    "end_s": r.get("end_time_s"),
                }
                for r in s.get("resumes") or []
            ],
        }

        out["removed_and_collected"] = VERDICT.removed_and_collected(c, case, t)
        why: list[str] = out["reasons"]

        # 1. Core M1-050 gates via verdict.py
        why += VERDICT.gates(s, c, rows)
        if (s.get("acceptance") or {}).get("pass") is not True:
            why.append("scene.acceptance.pass is not True")

        # 2. Tank & housing walls inside limits
        ends = {b["label"]: b["inside"] for b in VERDICT.get(s, "fluid_inside_bodies_end")}
        tank = case["circulation"]["window"]["body"]
        if tank not in ends:
            raise VERDICT.Bad("the liquid inside the tank is missing")
        out["seen"]["inside_at_end_particles"] = ends
        parts: dict[str, int] = {"the tank or its walls": ends[tank]}
        walls = VERDICT.housing_walls(s)
        out["seen"]["inside_housing_walls_at_end"] = walls
        if walls is None:
            why.append("the record does not say how much liquid is inside the housing walls")
        else:
            parts["the housing walls"] = walls["inside"]
        why += VERDICT.too_much_inside(parts, rows[-1][1], f"{rows[-1][1]:g} counted")

        # 3. Series monotonicity & hole check
        if any(b <= a for a, b in zip(t, t[1:])) or any(b < a for a, b in zip(ml, ml[1:])):
            why.append("time or count runs backwards in the series")
        if t[0] > VERDICT.EPS or max(b - a for a, b in zip(t, t[1:])) > 1.5 * VERDICT.get(
            case, "circulation.readback_interval_steps"
        ) * dt:
            why.append("the series has a hole")

        # 4. Runaway / excluded limit (<= 1.0% of initial fluid)
        excluded = int(ledger.get("excluded", 0))
        out["seen"]["excluded_particles"] = excluded
        if n_init is None or n_init <= 0:
            why.append("initial fluid particle count is missing")
        else:
            out["seen"]["excluded_pct_of_initial"] = round(100.0 * excluded / n_init, 6)
            if excluded > RUNAWAY_SHARE_LIMIT * n_init + VERDICT.EPS:
                why.append(f"runaways {excluded} ({100.0 * excluded / n_init:.3f}%) exceeds 1.0% of initial fluid")

        # 5. wall_map_guard health (M1-109 + 2026-12-24 duration-scaling amendment)
        guard = s.get("wall_map_guard")
        if not isinstance(guard, dict):
            why.append("scene.wall_map_guard is missing")
        elif n_init is not None and n_init > 0:
            ever_put_back = guard.get("liquid_particles_ever_put_back", guard.get("ever_put_back_particles"))
            steps_done = s.get("steps_done") or 1
            uses_per_step = guard.get("uses_per_step")
            if uses_per_step is None and isinstance(guard.get("uses"), (int, float)):
                uses_per_step = float(guard["uses"]) / float(steps_done)
            dur_scale = max(1.0, float(t[-1]))
            ever_limit_frac = GUARD_EVER_PUT_BACK_LIMIT * dur_scale
            impulse_pct: float | None = None
            totals = guard.get("totals")
            if isinstance(totals, list) and totals and t[-1] > 0.0:
                net_j = [0.0, 0.0, 0.0]
                for entry in totals:
                    imp = entry.get("impulse_n_s") if isinstance(entry, dict) else None
                    if isinstance(imp, list) and len(imp) == 3 and all(isinstance(v, (int, float)) for v in imp):
                        net_j[0] += float(imp[0])
                        net_j[1] += float(imp[1])
                        net_j[2] += float(imp[2])
                net_j_mag = math.sqrt(net_j[0] ** 2 + net_j[1] ** 2 + net_j[2] ** 2)
                rho = float(case.get("density_kg_m3", 885.0))
                g_acc = float(case.get("wcsph", {}).get("gravity_m_s2", 9.81))
                dp_m = float(case["spacing_m"])
                bath_weight_t = float(n_init) * rho * (dp_m**3) * g_acc * float(t[-1])
                if bath_weight_t > 0.0:
                    impulse_pct = round(100.0 * net_j_mag / bath_weight_t, 6)
            out["wall_map_guard"] = {
                "ever_put_back_particles": ever_put_back,
                "ever_put_back_pct_of_initial": (
                    round(100.0 * float(ever_put_back) / n_init, 6) if isinstance(ever_put_back, (int, float)) else None
                ),
                "ever_put_back_limit_pct": round(100.0 * ever_limit_frac, 4),
                "uses_per_step": float(uses_per_step) if isinstance(uses_per_step, (int, float)) else None,
                "uses_per_step_pct_of_initial": (
                    round(100.0 * float(uses_per_step) / n_init, 6) if isinstance(uses_per_step, (int, float)) else None
                ),
                "most_uses_of_one_particle": guard.get("most_uses_of_one_particle"),
                "net_impulse_pct_of_mgt": impulse_pct,
            }
            if not isinstance(ever_put_back, (int, float)) or not math.isfinite(ever_put_back):
                why.append("wall_map_guard.liquid_particles_ever_put_back is missing")
            elif ever_put_back > ever_limit_frac * n_init + VERDICT.EPS:
                why.append(
                    f"wall_map_guard ever_put_back {ever_put_back} ({100.0 * ever_put_back / n_init:.3f}%) exceeds {100.0 * ever_limit_frac:.2f}% of initial fluid"
                )
            if not isinstance(uses_per_step, (int, float)) or not math.isfinite(uses_per_step):
                why.append("wall_map_guard.uses_per_step is missing")
            elif uses_per_step > GUARD_USES_PER_STEP_LIMIT * n_init + VERDICT.EPS:
                why.append(
                    f"wall_map_guard uses_per_step {uses_per_step:.3f} ({100.0 * uses_per_step / n_init:.4f}%) exceeds 0.02% of initial fluid"
                )
            if impulse_pct is not None and impulse_pct > 100.0 * GUARD_IMPULSE_SHARE_LIMIT + VERDICT.EPS:
                why.append(
                    f"wall_map_guard net impulse {impulse_pct:.4f}% of m*g*T exceeds {100.0 * GUARD_IMPULSE_SHARE_LIMIT:.2f}%"
                )

        # 6. Geometry & spacing check
        try:
            out["role"], g = VERDICT.role(case)
        except VERDICT.Bad as exc:
            why.append(str(exc))
            g = {}
        if out["role"] is not None and out["role"] != "base":
            why.append(f"expected base geometry, got role {out['role']!r}")
        if all(abs(dp - allowed) > 1e-6 for allowed in SUPPORTED_SPACINGS_MM):
            why.append(f"{dp:g} mm is not in supported spacings {SUPPORTED_SPACINGS_MM}")
        if t[-1] < VERDICT.WINDOW[1] - 1e-6:
            why.append(f"run ends at {t[-1]:.4g} s before steady window {VERDICT.WINDOW[0]:g}-{VERDICT.WINDOW[1]:g} s")
        if why:
            return out

        # 7. Steadiness (1-3 s, optional 3-5 s if extended)
        k = [x["name"] for x in VERDICT.get(case, "circulation.gauges")].index("near_wall")
        lt = [r[0] for r in levels]
        lev = [r[1][k] * 1e3 for r in levels]
        tried = [VERDICT.steady(t, ml, lt, lev, *VERDICT.WINDOW)]
        if not tried[0]["steady"] and t[-1] >= VERDICT.LATER[1] - 1e-6:
            tried.append(VERDICT.steady(t, ml, lt, lev, *VERDICT.LATER))
        out["steadiness"] = tried
        if not tried[-1]["steady"]:
            out["status"] = "not_steady"
            why.append("not steady over 3-5 s either" if len(tried) == 2 else "not steady over 1-3 s")
            # Still compute diagnostic flow over 1-3 s for visibility without counting
            q_diag, u_diag = VERDICT.flow(t, ml, *VERDICT.WINDOW)
            out["diagnostic_flow_1_3s"] = {
                "Q_mL_s": round(q_diag, 4),
                "U_stat_mL_s": round(u_diag, 4),
                "E_mL_s": round(q_diag - VERDICT.MEASURED, 4),
            }
            return out

        a, b = tried[-1]["window_s"]
        out["removed_and_collected"] = VERDICT.removed_and_collected(c, case, t, (a, b))
        near_wall_rows = [v for s_, v in zip(lt, lev) if a - VERDICT.EPS <= s_ < b - VERDICT.EPS]
        out["near_wall_drop_mm"] = round(lev[0] - sum(near_wall_rows) / len(near_wall_rows), 4)

        crossed = (VERDICT.at(t, ml, b) - VERDICT.at(t, ml, a)) / vp
        why += VERDICT.too_much_inside(parts, crossed, f"{crossed:.0f} counted from {a:g} to {b:.4g} s")
        if why:
            out["status"] = "fail_health"
            return out

        q, u_stat = VERDICT.flow(t, ml, a, b)
        out.update(
            {
                "status": "counts",
                "window_s": [a, b],
                "Q_mL_s": round(q, 4),
                "U_stat_mL_s": round(u_stat, 4),
                "E_mL_s": round(q - VERDICT.MEASURED, 4),
                "Q_over_measured_pct": round(100.0 * q / VERDICT.MEASURED, 3),
                "level_below_axis_mm": round(g["level below axis"], 4),
            }
        )
    except (VERDICT.Bad, KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError) as exc:
        out["status"] = "fail_health"
        out["reasons"].append(str(exc) if isinstance(exc, VERDICT.Bad) else f"record parse error ({type(exc).__name__}: {exc})")
    return out


def compute_u_num(q2: float | None, q15: float, q10: float) -> tuple[float, str]:
    """First-order numerical uncertainty U_num for (1.5, 1.0) mm with (2.0, 1.5, 1.0) monotonicity check."""
    u_first = 2.0 * abs(q10 - q15)
    if q2 is None:
        return u_first, "2 x |Q(1.0) - Q(1.5)|; no steady 2.0 mm run to check trend"
    a = q15 - q2  # delta over 0.5 mm (2.0 -> 1.5)
    b = q10 - q15  # delta over 0.5 mm (1.5 -> 1.0)
    monotonic = a * b >= -VERDICT.EPS
    shrinking = abs(b) <= abs(a) + VERDICT.EPS
    if monotonic and shrinking:
        return u_first, "2 x |Q(1.0) - Q(1.5)| (monotonic and non-increasing slope across 2.0 -> 1.5 -> 1.0 mm)"
    full_range = max(q2, q15, q10) - min(q2, q15, q10)
    return (
        max(u_first, full_range),
        "non-monotonic or non-shrinking across (2.0, 1.5, 1.0) mm: max(2 x |Q(1.0) - Q(1.5)|, full range)",
    )


def evaluate_outcome_ladder(
    by_dp: dict[float, dict[str, Any]],
    *,
    historical_15mm_q: float | None = None,
) -> dict[str, Any]:
    """Apply RULES.md Section 6 pre-committed outcome ladder."""
    r10 = by_dp.get(1.0)
    r15 = by_dp.get(1.5)
    r20 = by_dp.get(2.0)

    # Priority 1: fail_health
    failed_reasons: list[str] = []
    for dp_req, rec in ((1.5, r15), (1.0, r10)):
        if rec is None:
            failed_reasons.append(f"required {dp_req:g} mm record is missing")
        elif rec["status"] == "fail_health":
            failed_reasons.append(f"{dp_req:g} mm failed health: " + "; ".join(rec["reasons"]))
    if r20 is not None and r20["status"] == "fail_health":
        failed_reasons.append("2 mm control failed health: " + "; ".join(r20["reasons"]))
    if failed_reasons:
        return {"verdict": "fail_health", "reasons": failed_reasons, "uncertainty": None}

    # Priority 2: not_steady
    assert r10 is not None and r15 is not None
    not_steady_reasons: list[str] = []
    if r15["status"] != "counts":
        not_steady_reasons.append(f"1.5 mm control status={r15['status']}: " + "; ".join(r15["reasons"]))
    if r10["status"] != "counts":
        not_steady_reasons.append(f"1.0 mm status={r10['status']}: " + "; ".join(r10["reasons"]))
    if not_steady_reasons:
        return {"verdict": "not_steady", "reasons": not_steady_reasons, "uncertainty": None}

    # Both 1.5 mm and 1.0 mm count and are steady
    q10 = float(r10["Q_mL_s"])
    q15 = float(r15["Q_mL_s"])
    q20 = float(r20["Q_mL_s"]) if (r20 is not None and r20["status"] == "counts") else None
    u_stat_10 = float(r10["U_stat_mL_s"])
    e10 = q10 - VERDICT.MEASURED
    e15 = q15 - VERDICT.MEASURED

    u_num, u_num_from = compute_u_num(q20, q15, q10)
    u_base = math.hypot(u_stat_10, u_num)
    u_exp = VERDICT.U_EXP

    uncertainty = {
        "U_exp_mL_s": u_exp,
        "U_exp_reported_beside_mL_s": VERDICT.U_EXP_BESIDE,
        "U_stat_1mm_mL_s": round(u_stat_10, 4),
        "U_num_mL_s": round(u_num, 4),
        "U_num_from": u_num_from,
        "U_base_mL_s": round(u_base, 4),
        "U_in_included": False,
        "E_1mm_mL_s": round(e10, 4),
        "E_1p5mm_mL_s": round(e15, 4),
        "delta_Q_1p5_to_1mm_mL_s": round(q10 - q15, 4),
        "scheme_delta_1p5mm_vs_historical_mL_s": (
            round(q15 - historical_15mm_q, 4) if historical_15mm_q is not None else None
        ),
    }

    # Priority 3: agrees_base_band
    if abs(e10) <= u_exp + VERDICT.EPS and u_base <= u_exp + VERDICT.EPS:
        return {
            "verdict": "agrees_base_band",
            "reasons": [
                f"|E(1.0)|={abs(e10):.2f} <= U_exp={u_exp:.1f} mL/s and U_base={u_base:.2f} <= U_exp={u_exp:.1f} mL/s"
            ],
            "uncertainty": uncertainty,
        }

    # Priority 4: gap_closed_partial
    inside_combined = abs(e10) <= u_exp + u_base + VERDICT.EPS
    meaningful_closure = abs(e10) < abs(e15) - u_exp + VERDICT.EPS
    if inside_combined or meaningful_closure:
        why = []
        if inside_combined:
            why.append(f"|E(1.0)|={abs(e10):.2f} <= U_exp + U_base = {u_exp + u_base:.2f} mL/s")
        if meaningful_closure:
            why.append(f"|E| improved from {abs(e15):.2f} (1.5 mm) to {abs(e10):.2f} mL/s (1.0 mm), gain >= U_exp ({u_exp:.1f})")
        return {"verdict": "gap_closed_partial", "reasons": why, "uncertainty": uncertainty}

    # Priority 5: does_not_agree_base
    return {
        "verdict": "does_not_agree_base",
        "reasons": [
            f"|E(1.0)|={abs(e10):.2f} > U_exp + U_base = {u_exp + u_base:.2f} mL/s without >= U_exp gap closure vs 1.5 mm"
        ],
        "uncertainty": uncertainty,
    }


def load_historical_15mm_q(path: pathlib.Path = HIST_15MM_PATH) -> float | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    return float(data["run"]["flow_1_3s"]["Q_mL_s"])


def analyse_records(
    records: list[tuple[str, dict[str, Any]]],
    *,
    raw_dir: pathlib.Path | None = None,
    historical_15mm_q: float | None = None,
) -> dict[str, Any]:
    """Combine judged records into deterministic summary.json payload."""
    judged = [judge_record(rec, name) for name, rec in records]
    by_dp: dict[float, dict[str, Any]] = {}
    cases_by_dp: dict[float, dict[str, Any]] = {}
    extra_reasons: list[str] = []

    for j, (_, rec) in zip(judged, records):
        dp = j["spacing_mm"]
        if dp is None:
            continue
        matched = next((a for a in SUPPORTED_SPACINGS_MM if abs(dp - a) <= 1e-6), None)
        if matched is None:
            continue
        if matched in by_dp:
            extra_reasons.append(f"duplicate record for spacing {matched:g} mm ({by_dp[matched]['record']}, {j['record']})")
            continue
        by_dp[matched] = j
        if isinstance(rec.get("case"), dict):
            cases_by_dp[matched] = rec["case"]

    # Check scheme parity across spacings
    ref_dp = next((dp for dp in (1.0, 1.5, 2.0) if dp in cases_by_dp), None)
    if ref_dp is not None:
        for dp, case_obj in sorted(cases_by_dp.items()):
            if dp == ref_dp:
                continue
            diff = VERDICT.alike(case_obj, cases_by_dp[ref_dp], True)
            if diff:
                extra_reasons.append(f"scheme/geometry mismatch between {dp:g} mm and {ref_dp:g} mm: {', '.join(diff)}")

    if extra_reasons:
        outcome = {"verdict": "fail_health", "reasons": extra_reasons, "uncertainty": None}
    else:
        outcome = evaluate_outcome_ladder(by_dp, historical_15mm_q=historical_15mm_q)

    manifest = build_raw_sha256_manifest(raw_dir) if raw_dir is not None else []
    return {
        "authorship": "LLM-built (R26/A132), not expert-reviewed",
        "rules": "validation/runs/M1-035/base_1mm/RULES.md",
        "reference": {
            "source": "Leprince et al. (2012) F047 (validation/data/leprince_2012/flow_measured.csv)",
            "measured_mL_s": VERDICT.MEASURED,
            "U_exp_mL_s": VERDICT.U_EXP,
            "U_exp_reported_beside_mL_s": VERDICT.U_EXP_BESIDE,
            "historical_legacy_1p5mm_Q_mL_s": historical_15mm_q,
        },
        "verdict": outcome["verdict"],
        "reasons": outcome["reasons"],
        "uncertainty": outcome["uncertainty"],
        "always_said": FILM_CAVEAT,
        "runs": sorted(judged, key=lambda r: (-(r["spacing_mm"] or 0.0), r["record"])),
        "raw_sha256_manifest": manifest,
    }


def render_summary_chart(summary: dict[str, Any], out_png: pathlib.Path) -> None:
    """Render a compact 2-panel convergence & cost summary chart."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    runs = [r for r in summary["runs"] if r.get("spacing_mm") is not None]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.2), dpi=150)

    # Panel 1: Flow Q vs spacing
    ax1.axhline(VERDICT.MEASURED, color="#1f8a70", lw=1.8, label="Measured F047 (177.5 mL/s)")
    ax1.axhspan(
        VERDICT.MEASURED - VERDICT.U_EXP,
        VERDICT.MEASURED + VERDICT.U_EXP,
        color="#1f8a70",
        alpha=0.15,
        label="±U_exp (14.2 mL/s)",
    )
    hist_q = summary["reference"].get("historical_legacy_1p5mm_Q_mL_s")
    if hist_q is not None:
        ax1.scatter([1.5], [hist_q], color="#8b8a84", marker="s", s=55, zorder=4, label=f"Legacy 1.5 mm ({hist_q:.1f})")

    xs, ys, yerrs = [], [], []
    for r in runs:
        if r["status"] == "counts":
            xs.append(r["spacing_mm"])
            ys.append(r["Q_mL_s"])
            yerrs.append(r["U_stat_mL_s"])
        elif "diagnostic_flow_1_3s" in r:
            d = r["diagnostic_flow_1_3s"]
            ax1.scatter([r["spacing_mm"]], [d["Q_mL_s"]], color="#c0392b", marker="x", s=60, label=f"{r['spacing_mm']:g} mm (not steady)")
    if xs:
        ax1.errorbar(xs, ys, yerr=yerrs, fmt="o-", color="#257de0", capsize=4, lw=1.8, label="cuda-floor-030 + sparse")
    ax1.invert_xaxis()
    ax1.set_xlabel("Particle spacing dp (mm)")
    ax1.set_ylabel("Collector flow Q (mL/s)")
    ax1.set_title(f"M1-035 Convergence (verdict: {summary['verdict']})")
    ax1.grid(True, alpha=0.25)
    ax1.legend(fontsize=8, loc="best")

    # Panel 2: Cost (GPU-h/s) vs spacing
    cxs, cys = [], []
    for r in runs:
        g = (r.get("performance") or {}).get("gpu_h_per_s")
        if g is not None:
            cxs.append(f"{r['spacing_mm']:g} mm")
            cys.append(g)
    if cxs:
        ax2.bar(cxs, cys, color="#257de0", alpha=0.85)
    ax2.set_ylabel("RTX A2000 GPU-h / simulated s")
    ax2.set_title("Throughput Cost by Spacing")
    ax2.grid(True, axis="y", alpha=0.25)

    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png)
    plt.close(fig)


def _convert_frame_csv_to_state_bin(csv_path: pathlib.Path, out_bin: pathlib.Path) -> float:
    """Convert a solver --frames CSV (# t_s=...; id,x,y,z,speed) to state_*.bin for render_2d_slices.py."""
    import numpy as np

    with csv_path.open("r", encoding="utf-8") as fh:
        first_line = fh.readline().strip()
        if not first_line.startswith("# t_s="):
            raise ValueError(f"Unexpected frame CSV header in {csv_path}: {first_line!r}")
        t_s = float(first_line.split("=", 1)[1])
        data = np.loadtxt(fh, delimiter=",", skiprows=1, dtype=np.float32, ndmin=2)
    n = 0 if data.size == 0 else int(data.shape[0])
    arr = np.zeros((n, 7), dtype="<f4")
    if n > 0:
        arr[:, 0:3] = data[:, 1:4]  # x, y, z
        arr[:, 3] = data[:, 4]  # vx = speed, vy = vz = 0 so |v| == speed
    with out_bin.open("wb") as out_fh:
        out_fh.write(struct.pack("<dd", float(n), t_s))
        out_fh.write(arr.tobytes())
    return t_s


def _discover_frame_csvs(run_dir: pathlib.Path) -> list[pathlib.Path]:
    """Return sorted frame_*.csv files under run_dir/frames* directories."""
    csvs: list[pathlib.Path] = []
    for sub in sorted(run_dir.glob("frames*")):
        if sub.is_dir():
            csvs.extend(sorted(sub.glob("frame_*.csv")))
    return csvs


def render_2d_slices_for_runs(raw_dir: pathlib.Path, out_dir: pathlib.Path) -> list[pathlib.Path]:
    """Invoke scripts/render_2d_slices.py for each run directory containing state_*.bin or frames*/frame_*.csv."""
    rendered: list[pathlib.Path] = []
    for name in ("base_2mm", "base_1.5mm", "base_1mm"):
        run_dir = raw_dir / name
        if not run_dir.exists():
            continue
        out_png = out_dir / f"slices_{name}.png"
        if list(run_dir.glob("state_*.bin")):
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(RENDER_SLICES_PATH),
                    "slice",
                    "--run",
                    str(run_dir),
                    "--times",
                    "0.30,3.00",
                    "--plane",
                    "xy",
                    "--color",
                    "speed",
                    "--out",
                    str(out_png),
                ],
                check=True,
            )
            rendered.append(out_png)
            continue

        frame_csvs = _discover_frame_csvs(run_dir)
        rec_path = run_dir / "record.json"
        if not frame_csvs or not rec_path.exists():
            continue
        with tempfile.TemporaryDirectory(prefix=f"m1_035_slices_{name}_") as td:
            tmp_dir = pathlib.Path(td)
            (tmp_dir / "record.json").symlink_to(rec_path)
            times: list[float] = []
            for idx, csv_p in enumerate(frame_csvs):
                t_s = _convert_frame_csv_to_state_bin(csv_p, tmp_dir / f"state_{idx:03d}.bin")
                times.append(t_s)
            # Pick representative non-zero times (prefer 0.30,3.00 if near 0.30 s exists, else 0.75,1.50,3.00)
            has_030 = any(abs(t - 0.30) <= 0.10 for t in times)
            want_times = "0.30,3.00" if has_030 else "0.75,1.50,3.00"
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(RENDER_SLICES_PATH),
                    "slice",
                    "--run",
                    str(tmp_dir),
                    "--times",
                    want_times,
                    "--plane",
                    "xy",
                    "--color",
                    "speed",
                    "--out",
                    str(out_png),
                ],
                check=True,
            )
            rendered.append(out_png)
    return rendered


def discover_records(raw_dir: pathlib.Path) -> list[tuple[str, dict[str, Any]]]:
    """Discover record.json files for base_2mm, base_1.5mm, base_1mm inside raw_dir."""
    found: list[tuple[str, dict[str, Any]]] = []
    for name in ("base_2mm", "base_1.5mm", "base_1mm"):
        rec_path = raw_dir / name / "record.json"
        if rec_path.exists():
            found.append((f"{name}/record.json", json.loads(rec_path.read_text())))
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyse M1-035 base_1mm study records.")
    parser.add_argument("--raw-dir", type=pathlib.Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--out-dir", type=pathlib.Path, default=HERE)
    parser.add_argument("--records", nargs="*", type=pathlib.Path, default=None, help="Explicit record JSON paths")
    parser.add_argument("--no-chart", action="store_true", default=False)
    parser.add_argument("--render-slices", action="store_true", default=False)
    args = parser.parse_args(argv)

    if args.records:
        records = [(p.name, json.loads(p.read_text())) for p in args.records]
    else:
        records = discover_records(args.raw_dir)
        if not records:
            raise FileNotFoundError(f"No record.json files found under {args.raw_dir}")

    summary = analyse_records(
        records,
        raw_dir=args.raw_dir if args.raw_dir.exists() else None,
        historical_15mm_q=load_historical_15mm_q(),
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_json = args.out_dir / "summary.json"
    out_json.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(f"wrote {out_json} (verdict={summary['verdict']})")

    if not args.no_chart:
        out_png = args.out_dir / "summary_chart.png"
        render_summary_chart(summary, out_png)
        print(f"wrote {out_png}")

    if args.render_slices:
        for png in render_2d_slices_for_runs(args.raw_dir, args.out_dir):
            print(f"wrote {png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
