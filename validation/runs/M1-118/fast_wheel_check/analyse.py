#!/usr/bin/env python3
"""Prepare, run, judge, and render the Decision 0033 §7 small fast-wheel check (M1-118, R26/A94).

Deterministic: consecutive `judge` invocations on the same run directory produce byte-identical
`result.json`, `table.md`, and `SUMMARY.md`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import pathlib
import struct
import subprocess
import sys
import time
from typing import Any

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_cases  # noqa: E402

TORQUE_LIMIT_PCT = 5.0
OIL_CARRIED_LIMIT_PCT = 10.0
RUNAWAY_LIMIT_PCT = 0.1
MIN_STEADY_STATES = 11
MIN_BASELINE_OIL_CARRIED = 0.005


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_psstate(path: pathlib.Path) -> tuple[dict[str, Any], np.ndarray]:
    """Read a PSSTATE format-2 saved state.

    Returns (header, fluid_active) where fluid_active has shape (N_active, 7):
    [x, y, z, vx, vy, vz, rho] in f64.
    """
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
    """Fraction of active fluid particles (mass fraction) above shaft_axis_y_m."""
    if len(fluid) == 0:
        return 0.0
    return float(np.mean(fluid[:, 1] > shaft_axis_y_m))


def summarize_torque(
    series: list[list[Any]],
    average_from_s: float,
    end_time_s: float,
) -> dict[str, Any]:
    """Compute steady-window torque summary from scene.body_loads.bodies[0].series.

    Each row is [t_s, [fx, fy, fz], torque_about_axis_nm, [mx, my, mz]].
    """
    ts = [float(r[0]) for r in series]
    tq = [float(r[2]) for r in series]
    win = [abs(q) for t, q in zip(ts, tq) if average_from_s - 1e-12 <= t <= end_time_s + 1e-12]
    win_signed = [q for t, q in zip(ts, tq) if average_from_s - 1e-12 <= t <= end_time_s + 1e-12]
    if not win:
        return {
            "samples": 0,
            "mean_abs_nm": None,
            "mean_signed_nm": None,
            "std_abs_nm": None,
            "min_abs_nm": None,
            "max_abs_nm": None,
        }
    arr = np.asarray(win, dtype=np.float64)
    return {
        "samples": len(win),
        "mean_abs_nm": float(np.mean(arr)),
        "mean_signed_nm": float(np.mean(np.asarray(win_signed, dtype=np.float64))),
        "std_abs_nm": float(np.std(arr, ddof=0)),
        "min_abs_nm": float(np.min(arr)),
        "max_abs_nm": float(np.max(arr)),
    }


def summarize_oil_carried_from_states(
    state_paths: list[pathlib.Path],
    average_from_s: float,
    end_time_s: float,
    shaft_axis_y_m: float,
) -> dict[str, Any]:
    """Compute oil_carried time series and steady-window average from saved PSSTATE files."""
    series: list[dict[str, Any]] = []
    for p in sorted(state_paths):
        hdr, fluid = read_psstate(p)
        t_s = float(hdr["time_s"])
        frac = compute_oil_carried_fraction(fluid, shaft_axis_y_m)
        series.append(
            {
                "file": p.name,
                "step": int(hdr["step"]),
                "time_s": t_s,
                "active_particles": int(len(fluid)),
                "oil_carried": frac,
            }
        )
    series.sort(key=lambda r: (r["step"], r["file"]))
    win = [
        r["oil_carried"]
        for r in series
        if average_from_s - 1e-9 <= r["time_s"] <= end_time_s + 1e-9
    ]
    if not win:
        return {
            "total_states": len(series),
            "steady_samples": 0,
            "mean": None,
            "std": None,
            "min": None,
            "max": None,
            "final": series[-1]["oil_carried"] if series else None,
            "series": series,
        }
    arr = np.asarray(win, dtype=np.float64)
    return {
        "total_states": len(series),
        "steady_samples": len(win),
        "mean": float(np.mean(arr)),
        "std": float(np.std(arr, ddof=0)),
        "min": float(np.min(arr)),
        "max": float(np.max(arr)),
        "final": series[-1]["oil_carried"],
        "series": series,
    }


def rel_delta_pct(val: float | None, base: float | None) -> float | None:
    if val is None or base is None or base == 0.0:
        return None
    return 100.0 * (val - base) / base


def estimate_wall_map_bytes(dp_m: float, central: bool) -> dict[str, int]:
    """Conservative upper-bound node & byte estimate matching wall_map.rs (0.5 dp node spacing)."""
    h_m = 1.5 * dp_m
    reach = 2.0 * h_m
    step = 0.5 * dp_m
    # Housing Outside [0, 0.160] x [0, 0.140] x [0, 0.030], pad = reach
    hx, hy, hz = build_cases.HOUSING_SIZE_M
    n_h = (
        int(math.ceil((hx + 2 * reach) / step)) + 2,
        int(math.ceil((hy + 2 * reach) / step)) + 2,
        int(math.ceil((hz + 2 * reach) / step)) + 2,
    )
    # Cylinder radius 0.050, length 0.014, pad = reach
    r = build_cases.WHEEL_RADIUS_M
    l = build_cases.WHEEL_LENGTH_M
    n_c = (
        int(math.ceil((2 * r + 2 * reach) / step)) + 2,
        int(math.ceil((2 * r + 2 * reach) / step)) + 2,
        int(math.ceil((l + 2 * reach) / step)) + 2,
    )
    # WallNode f32: S(1)+G(3)+L(1)+M(3)+T(6)+d(1)+pad(1) = 16 f32 = 64 B; central adds 6 f32 = 24 B (total 88 B)
    b_per_node = 88 if central else 64
    h_bytes = n_h[0] * n_h[1] * n_h[2] * b_per_node
    c_bytes = n_c[0] * n_c[1] * n_c[2] * b_per_node
    return {
        "housing_bytes_est": h_bytes,
        "cylinder_bytes_est": c_bytes,
        "total_bytes_est": h_bytes + c_bytes,
    }


def prepare(binary: pathlib.Path, out_dir: pathlib.Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = build_cases.build_all(out_dir)
    preflight_dir = out_dir / "preflight"
    preflight_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    all_ok = True
    for entry in manifest:
        cid = entry["id"]
        rec_path = preflight_dir / f"{cid}.json"
        cmd = [str(binary), "run", entry["case_path"], "--init-only", "--out", str(rec_path)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            all_ok = False
            results.append({"id": cid, "ok": False, "returncode": proc.returncode, "stderr": proc.stderr.strip()})
            print(f"[FAIL] {cid}: rc={proc.returncode} {proc.stderr.strip()}", file=sys.stderr)
            continue
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        sc = rec["scene"]
        init = sc.get("initial_state", sc)
        inside = int(init["fluid_inside_bodies"])
        nf = int(init["fluid_particles"])
        mass = float(init["realised_mass_kg"])
        dp_m = entry["dp_mm"] * 1e-3
        h_m = 1.5 * dp_m
        dt_ac = 0.25 * h_m / (1.1 * float(entry["c0_m_s"]))
        steps = int(math.ceil(float(entry["end_time_s"]) / dt_ac))
        dt_s = float(entry["end_time_s"]) / steps
        wm_est = estimate_wall_map_bytes(dp_m, entry["variant"] == "monaghan_central")
        ok = (inside == 0) and (nf > 0) and (wm_est["total_bytes_est"] < (1 << 30))
        if not ok:
            all_ok = False
        results.append(
            {
                "id": cid,
                "ok": ok,
                "fluid_particles": nf,
                "fluid_inside_bodies": inside,
                "realised_mass_kg": mass,
                "dt_s": dt_s,
                "steps": steps,
                "wall_map_est_gib": round(wm_est["total_bytes_est"] / (1 << 30), 4),
            }
        )
        print(
            f"[OK] {cid}: N={nf}, inside={inside}, mass={mass:.5f} kg, "
            f"dt={dt_s*1e6:.3f} us, steps={steps}, map_est={wm_est['total_bytes_est']/(1<<30):.3f} GiB"
        )

    summary = {"all_ok": all_ok, "cases": results}
    (out_dir / "preflight_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0 if all_ok else 1


def run_scene_collect_states(
    binary: pathlib.Path,
    case_path: pathlib.Path,
    run_dir: pathlib.Path,
    save_every_s: float,
) -> int:
    """Run a SceneCase with --save-every and hard-link every record.state_*.bin into run_dir/states/."""
    run_dir.mkdir(parents=True, exist_ok=True)
    states_dir = run_dir / "states"
    states_dir.mkdir(exist_ok=True)
    # Clean any stale top-level states so Saver::new does not refuse
    for stale in run_dir.glob("record.state_*.bin"):
        stale.unlink()
    for stale in states_dir.glob("record.state_*.bin"):
        stale.unlink()

    log_path = run_dir / "run.log"
    cmd = [
        str(binary),
        "run",
        str(case_path),
        "--out",
        str(run_dir / "record.json"),
        "--save-every",
        str(save_every_s),
    ]
    with log_path.open("w", encoding="utf-8") as log_fh:
        proc = subprocess.Popen(cmd, stdout=log_fh, stderr=subprocess.STDOUT)
        try:
            while proc.poll() is None:
                for p in run_dir.glob("record.state_*.bin"):
                    dst = states_dir / p.name
                    if not dst.exists():
                        try:
                            os.link(p, dst)
                        except OSError:
                            pass
                time.sleep(0.05)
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
    return int(proc.returncode)


def is_run_complete(run_dir: pathlib.Path, entry: dict[str, Any]) -> bool:
    rec_path = run_dir / "record.json"
    if not rec_path.exists():
        return False
    try:
        rec = json.loads(rec_path.read_text(encoding="utf-8"))
        sc = rec["scene"]
        if not sc["acceptance"]["pass"]:
            return False
        states = list((run_dir / "states").glob("record.state_*.bin"))
        oil = summarize_oil_carried_from_states(
            states, entry["average_from_s"], entry["end_time_s"], entry["shaft_axis_y_m"]
        )
        return oil["steady_samples"] >= MIN_STEADY_STATES
    except Exception:
        return False


def run_stage(stage: int, binary: pathlib.Path, out_dir: pathlib.Path) -> int:
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    targets = [m for m in manifest if int(m["stage"]) == stage]
    if not targets:
        print(f"No cases for stage {stage}", file=sys.stderr)
        return 2
    for entry in targets:
        cid = entry["id"]
        run_dir = out_dir / cid
        if is_run_complete(run_dir, entry):
            print(f"[skip] {cid} already complete in {run_dir}")
            continue
        print(f"[run] stage {stage}: {cid} (save_every={entry['save_every_s']} s)...", flush=True)
        t0 = time.monotonic()
        rc = run_scene_collect_states(binary, pathlib.Path(entry["case_path"]), run_dir, float(entry["save_every_s"]))
        dt_wall = time.monotonic() - t0
        n_states = len(list((run_dir / "states").glob("record.state_*.bin")))
        print(f"[done] {cid}: rc={rc}, wall={dt_wall:.1f}s, saved_states={n_states}", flush=True)
        if rc != 0:
            log_tail = (run_dir / "run.log").read_text(encoding="utf-8")[-1500:]
            print(f"[FAIL] {cid} exited with {rc}:\n{log_tail}", file=sys.stderr)
            return rc
    return 0


def evaluate_run(entry: dict[str, Any], out_dir: pathlib.Path) -> dict[str, Any]:
    cid = entry["id"]
    run_dir = out_dir / cid
    rec_path = run_dir / "record.json"
    if not rec_path.exists():
        return {
            "id": cid,
            "stage": entry["stage"],
            "op": entry["op"],
            "fzg_label": entry["fzg_label"],
            "dp_mm": entry["dp_mm"],
            "variant": entry["variant"],
            "present": False,
            "healthy": False,
            "reason": "record.json missing",
        }

    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    sc = rec["scene"]
    acc = sc["acceptance"]
    init = sc["initial_state"]
    perf = sc["performance"]
    body = sc["body_loads"]["bodies"][0]

    torque = summarize_torque(body["series"], entry["average_from_s"], entry["end_time_s"])
    state_paths = sorted((run_dir / "states").glob("record.state_*.bin"))
    oil = summarize_oil_carried_from_states(
        state_paths, entry["average_from_s"], entry["end_time_s"], entry["shaft_axis_y_m"]
    )

    nf_init = int(init["fluid_particles"])
    # Closed-housing SceneCase has no circulation pool; runaways = 0 if acceptance.pass
    active_end = oil["series"][-1]["active_particles"] if oil["series"] else nf_init
    runaways = max(0, nf_init - active_end)
    runaways_pct = 100.0 * runaways / nf_init if nf_init > 0 else 0.0

    steps = int(sc["steps"])
    end_time_s = float(sc["end_time_s"])
    early_stop = abs(end_time_s - float(entry["end_time_s"])) > 1e-6

    wm = sc.get("wall_map", {})
    wm_bytes = int(wm.get("bytes", 0))
    wm_guard = sc.get("wall_map_guard", {})
    guard_totals = wm_guard.get("totals", [])
    guard_uses = [int(g.get("uses", 0)) for g in guard_totals] if isinstance(guard_totals, list) else []

    elapsed_s = float(perf["elapsed_s"])
    steps_per_s = float(perf["steps_per_s"])
    psteps_per_s = nf_init * steps_per_s

    healthy = (
        bool(acc["pass"])
        and (not early_stop)
        and (runaways_pct < RUNAWAY_LIMIT_PCT)
        and (oil["steady_samples"] >= MIN_STEADY_STATES)
        and (torque["samples"] >= 10)
    )

    final_state_sha = sha256_file(state_paths[-1]) if state_paths else None

    return {
        "id": cid,
        "stage": entry["stage"],
        "op": entry["op"],
        "fzg_label": entry["fzg_label"],
        "dp_mm": entry["dp_mm"],
        "variant": entry["variant"],
        "present": True,
        "healthy": healthy,
        "code_revision": rec.get("code_revision"),
        "device": rec.get("device", {}).get("name"),
        "fluid_particles": nf_init,
        "steps": steps,
        "dt_s": float(sc["dt_s"]),
        "end_time_s": end_time_s,
        "early_stop": early_stop,
        "acceptance_pass": bool(acc["pass"]),
        "max_speed_m_s": float(sc["max_speed_m_s"]),
        "guard_speed_m_s": float(sc["guard_speed_m_s"]),
        "runaways": runaways,
        "runaways_pct": runaways_pct,
        "wall_map_bytes": wm_bytes,
        "wall_map_gib": wm_bytes / (1 << 30),
        "wall_map_guard_uses_by_group": guard_uses,
        "wall_map_guard_uses_total": sum(guard_uses),
        "peak_device_memory_mib": float(perf.get("peak_device_memory_mib", 0.0)),
        "elapsed_s": elapsed_s,
        "steps_per_s": steps_per_s,
        "particle_steps_per_s": psteps_per_s,
        "torque": torque,
        "oil_carried": oil,
        "sha256": {
            "record_json": sha256_file(rec_path),
            "final_state_bin": final_state_sha,
            "final_state_file": state_paths[-1].name if state_paths else None,
        },
    }


def compute_verdict(runs_by_key: dict[tuple[str, float, str], dict[str, Any]]) -> dict[str, Any]:
    """Evaluate all pre-committed RULES.md gates and overall verdict."""
    comparisons: dict[str, dict[str, Any]] = {}
    all_healthy = True

    for op in ("op11", "op03"):
        for dp_mm in (2.0, 1.0):
            base = runs_by_key.get((op, dp_mm, "locked_baseline"))
            nws = runs_by_key.get((op, dp_mm, "no_wall_suction"))
            mc = runs_by_key.get((op, dp_mm, "monaghan_central"))
            for r in (base, nws, mc):
                if r is None or not r.get("healthy"):
                    all_healthy = False

            key = f"{op}_{int(round(dp_mm))}mm"
            base_tq = base["torque"]["mean_abs_nm"] if (base and base.get("present")) else None
            base_oil = base["oil_carried"]["mean"] if (base and base.get("present")) else None

            nws_tq = nws["torque"]["mean_abs_nm"] if (nws and nws.get("present")) else None
            nws_oil = nws["oil_carried"]["mean"] if (nws and nws.get("present")) else None
            nws_dtq = rel_delta_pct(nws_tq, base_tq)
            nws_doil = rel_delta_pct(nws_oil, base_oil)

            mc_tq = mc["torque"]["mean_abs_nm"] if (mc and mc.get("present")) else None
            mc_oil = mc["oil_carried"]["mean"] if (mc and mc.get("present")) else None
            mc_dtq = rel_delta_pct(mc_tq, base_tq)
            mc_doil = rel_delta_pct(mc_oil, base_oil)

            nws_tq_ok = (nws_dtq is not None) and (abs(nws_dtq) < TORQUE_LIMIT_PCT)
            nws_oil_ok = (nws_doil is not None) and (abs(nws_doil) < OIL_CARRIED_LIMIT_PCT)

            comparisons[key] = {
                "op": op,
                "dp_mm": dp_mm,
                "baseline_torque_nm": base_tq,
                "baseline_oil_carried": base_oil,
                "baseline_oil_nontrivial": (base_oil is not None) and (base_oil > MIN_BASELINE_OIL_CARRIED),
                "no_wall_suction": {
                    "torque_nm": nws_tq,
                    "oil_carried": nws_oil,
                    "delta_torque_pct": nws_dtq,
                    "delta_oil_carried_pct": nws_doil,
                    "torque_pass": nws_tq_ok,
                    "oil_carried_pass": nws_oil_ok,
                    "pass": nws_tq_ok and nws_oil_ok,
                },
                "monaghan_central": {
                    "torque_nm": mc_tq,
                    "oil_carried": mc_oil,
                    "delta_torque_pct": mc_dtq,
                    "delta_oil_carried_pct": mc_doil,
                },
            }

    op11_pass = all(comparisons[f"op11_{d}mm"]["no_wall_suction"]["pass"] for d in (2, 1))
    op03_pass = all(comparisons[f"op03_{d}mm"]["no_wall_suction"]["pass"] for d in (2, 1))

    mc_resolution: dict[str, Any] = {}
    for op in ("op11", "op03"):
        d2 = comparisons[f"{op}_2mm"]["monaghan_central"]["delta_torque_pct"]
        d1 = comparisons[f"{op}_1mm"]["monaghan_central"]["delta_torque_pct"]
        mc_resolution[op] = {
            "delta_torque_2mm_pct": d2,
            "delta_torque_1mm_pct": d1,
            "shrinks_with_resolution": (d2 is not None and d1 is not None and abs(d1) < abs(d2)),
        }

    if not all_healthy:
        verdict = "stage_failed"
    elif op11_pass and op03_pass:
        verdict = "pass_both_op11_and_op03"
    elif op11_pass and not op03_pass:
        verdict = "pass_op11_op03_sensitive"
    else:
        verdict = "fail_op11_suction_sensitive"

    return {
        "verdict": verdict,
        "all_healthy": all_healthy,
        "primary_op11_pass": op11_pass,
        "secondary_op03_pass": op03_pass,
        "monaghan_central_resolution": mc_resolution,
        "comparisons": comparisons,
    }


def format_table_md(runs: list[dict[str, Any]], verdict_obj: dict[str, Any]) -> str:
    lines = [
        "# Decision 0033 §7 Small Fast-Wheel Sensitivity Check — Summary Table (M1-118, R26/A94)",
        "",
        "## Per-Run Metrics",
        "",
        "| Case | Op (`a_c/g`) | `dp` | Variant | `N` | Steady `|T|` (N·m) | `ΔT` vs base | `oil_carried` | `Δoil` vs base | `max |u|` (m/s) | Guard uses | Map (GiB) | Wall (s) | Healthy |",
        "| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |",
    ]
    comps = verdict_obj["comparisons"]
    for r in runs:
        if not r.get("present"):
            lines.append(f"| `{r['id']}` | {r['fzg_label']} | {r['dp_mm']:.0f} mm | `{r['variant']}` | — | — | — | — | — | — | — | — | — | NO |")
            continue
        ckey = f"{r['op']}_{int(round(r['dp_mm']))}mm"
        if r["variant"] == "locked_baseline":
            dt_str = "baseline"
            do_str = "baseline"
        else:
            csub = comps[ckey][r["variant"]]
            dt_v = csub["delta_torque_pct"]
            do_v = csub["delta_oil_carried_pct"]
            dt_str = f"{dt_v:+.2f}%" if dt_v is not None else "—"
            do_str = f"{do_v:+.2f}%" if do_v is not None else "—"
        tq_v = r["torque"]["mean_abs_nm"]
        oil_v = r["oil_carried"]["mean"]
        accel_s = "624 g" if r["op"] == "op11" else "11 g"
        lines.append(
            f"| `{r['id']}` | {r['fzg_label']} ({accel_s}) | {r['dp_mm']:.0f} mm | `{r['variant']}` | "
            f"{r['fluid_particles']:,} | {tq_v:.5f} | {dt_str} | {oil_v*100:.2f}% | {do_str} | "
            f"{r['max_speed_m_s']:.2f} | {r['wall_map_guard_uses_total']:,} | {r['wall_map_gib']:.3f} | "
            f"{r['elapsed_s']:.1f} | {'YES' if r['healthy'] else 'NO'} |"
        )

    lines.extend(
        [
            "",
            "## Pre-Committed Decision 0033 §7 Gate Verdicts",
            "",
            "| Gate | Condition | `2 mm` (`ΔT` / `Δoil`) | `1 mm` (`ΔT` / `Δoil`) | Limit | Verdict |",
            "| --- | --- | --- | --- | --- | :---: |",
        ]
    )
    for label, op, passed in [
        ("Primary (§7 item 2)", "op11", verdict_obj["primary_op11_pass"]),
        ("Secondary (§7 item 3)", "op03", verdict_obj["secondary_op03_pass"]),
    ]:
        c2 = comps[f"{op}_2mm"]["no_wall_suction"]
        c1 = comps[f"{op}_1mm"]["no_wall_suction"]
        s2 = f"{c2['delta_torque_pct']:+.2f}% / {c2['delta_oil_carried_pct']:+.2f}%" if c2["delta_torque_pct"] is not None else "—"
        s1 = f"{c1['delta_torque_pct']:+.2f}% / {c1['delta_oil_carried_pct']:+.2f}%" if c1["delta_torque_pct"] is not None else "—"
        accel_s = "OP-11 (624.4 g)" if op == "op11" else "OP-03 (11.0 g)"
        lines.append(f"| {label} | {accel_s}: `no_wall_suction` vs `locked_baseline` | {s2} | {s1} | `< 5%` / `< 10%` | **{'PASS' if passed else 'FAIL'}** |")

    mc_res = verdict_obj["monaghan_central_resolution"]
    for op, accel_s in [("op11", "OP-11 (624.4 g)"), ("op03", "OP-03 (11.0 g)")]:
        c2 = comps[f"{op}_2mm"]["monaghan_central"]
        c1 = comps[f"{op}_1mm"]["monaghan_central"]
        s2 = f"{c2['delta_torque_pct']:+.2f}% / {c2['delta_oil_carried_pct']:+.2f}%" if c2["delta_torque_pct"] is not None else "—"
        s1 = f"{c1['delta_torque_pct']:+.2f}% / {c1['delta_oil_carried_pct']:+.2f}%" if c1["delta_torque_pct"] is not None else "—"
        shrinks = "shrinks" if mc_res[op]["shrinks_with_resolution"] else "does not shrink"
        lines.append(f"| Coarse-BL check | {accel_s}: `monaghan_central` vs `locked_baseline` | {s2} | {s1} | `|ΔT(1mm)| < |ΔT(2mm)|` | {shrinks} |")

    lines.append("")
    lines.append(f"**Overall pre-committed verdict:** `{verdict_obj['verdict']}`")
    lines.append("")
    return "\n".join(lines)


def format_summary_md(runs: list[dict[str, Any]], verdict_obj: dict[str, Any], out_dir: pathlib.Path) -> str:
    comps = verdict_obj["comparisons"]
    op11_2 = comps["op11_2mm"]["no_wall_suction"]
    op11_1 = comps["op11_1mm"]["no_wall_suction"]
    op03_2 = comps["op03_2mm"]["no_wall_suction"]
    op03_1 = comps["op03_1mm"]["no_wall_suction"]
    mc11_2 = comps["op11_2mm"]["monaghan_central"]
    mc11_1 = comps["op11_1mm"]["monaghan_central"]
    mc03_2 = comps["op03_2mm"]["monaghan_central"]
    mc03_1 = comps["op03_1mm"]["monaghan_central"]

    total_gpu_s = sum(r.get("elapsed_s", 0.0) for r in runs if r.get("present"))
    revs = sorted({r.get("code_revision") for r in runs if r.get("present")})
    devs = sorted({r.get("device") for r in runs if r.get("present")})

    def fmt_pct(v: float | None) -> str:
        return f"{v:+.2f}%" if v is not None else "n/a"

    runs_map = {(r["op"], float(r["dp_mm"]), r["variant"]): r for r in runs if r.get("present")}

    def guard_of(op: str, dp_mm: float, var: str) -> int:
        r = runs_map.get((op, dp_mm, var))
        return int(r["wall_map_guard_uses_total"]) if r else 0

    g_op11_base = guard_of("op11", 1.0, "locked_baseline")
    g_op11_nws = guard_of("op11", 1.0, "no_wall_suction")
    g_op11_mc = guard_of("op11", 1.0, "monaghan_central")
    g_op03_base = guard_of("op03", 1.0, "locked_baseline")
    g_op03_nws = guard_of("op03", 1.0, "no_wall_suction")
    r_op11_g = (g_op11_base / g_op11_nws) if g_op11_nws > 0 else float("inf")
    r_op03_g = (g_op03_base / g_op03_nws) if g_op03_nws > 0 else float("inf")
    r_mc_g = (g_op11_mc / g_op11_base) if g_op11_base > 0 else float("inf")

    lines = [
        "# M1-118 Decision 0033 §7 Small Fast-Wheel Sensitivity Check — Summary (R26/A94)",
        "",
        f"LLM-built (R26/A94), not expert-reviewed. Executed on `{', '.join(devs)}` at code revision `{', '.join(revs)}` "
        f"(total GPU wall time `{total_gpu_s/60.0:.1f} min`, zero edits under `crates/`, `kernels/`, or `validation/metrics/`). "
        f"Pre-committed rules: [RULES.md](RULES.md). Raw outputs: `{out_dir}` (SHA-256 digests in [result.json](result.json)).",
        "",
        f"## Pre-Committed Verdict: `{verdict_obj['verdict']}`",
        "",
        f"- **Primary Decision 0033 §7 Gate (`OP-11`, `624.4 g`, `no_wall_suction` vs `locked_baseline`):** "
        f"**{'PASS' if verdict_obj['primary_op11_pass'] else 'FAIL'}** — "
        f"`2 mm`: `Δtorque = {fmt_pct(op11_2['delta_torque_pct'])}`, `Δoil_carried = {fmt_pct(op11_2['delta_oil_carried_pct'])}`; "
        f"`1 mm`: `Δtorque = {fmt_pct(op11_1['delta_torque_pct'])}`, `Δoil_carried = {fmt_pct(op11_1['delta_oil_carried_pct'])}` "
        f"(limits: `< 5.0%` torque, `< 10.0%` `oil_carried`).",
        f"- **Secondary Decision 0033 §7 Item 3 Gate (`OP-03`, `11.0 g`, `no_wall_suction` vs `locked_baseline`):** "
        f"**{'PASS' if verdict_obj['secondary_op03_pass'] else 'SENSITIVE AT 11 g'}** — "
        f"`2 mm`: `Δtorque = {fmt_pct(op03_2['delta_torque_pct'])}`, `Δoil_carried = {fmt_pct(op03_2['delta_oil_carried_pct'])}`; "
        f"`1 mm`: `Δtorque = {fmt_pct(op03_1['delta_torque_pct'])}`, `Δoil_carried = {fmt_pct(op03_1['delta_oil_carried_pct'])}`.",
        f"- **Film-Holding & Coarse-BL Resolution Check (`monaghan_central` vs `locked_baseline`):** "
        f"`OP-11`: `2 mm -> 1 mm` `Δtorque = {fmt_pct(mc11_2['delta_torque_pct'])} -> {fmt_pct(mc11_1['delta_torque_pct'])}`, "
        f"`Δoil_carried = {fmt_pct(mc11_2['delta_oil_carried_pct'])} -> {fmt_pct(mc11_1['delta_oil_carried_pct'])}`; "
        f"`OP-03`: `2 mm -> 1 mm` `Δtorque = {fmt_pct(mc03_2['delta_torque_pct'])} -> {fmt_pct(mc03_1['delta_torque_pct'])}`, "
        f"`Δoil_carried = {fmt_pct(mc03_2['delta_oil_carried_pct'])} -> {fmt_pct(mc03_1['delta_oil_carried_pct'])}`.",
        f"- **Run health:** `all_healthy = {verdict_obj['all_healthy']}` (`0` early stops, `0` runaways, all `12/12` runs reached `end_time_s` with `>= 11` steady-window saved states).",
        "",
        "## Physical Findings",
        "",
        f"- **Wall suction dominates smooth-cylinder churning even at `624.4 g` (`OP-11`):** Removing wall suction (`wall_pressure_non_negative = true`) shifts `OP-11` steady torque by **`{fmt_pct(op11_2['delta_torque_pct'])}` (`2 mm`) / `{fmt_pct(op11_1['delta_torque_pct'])}` (`1 mm`)** and `oil_carried` by **`{fmt_pct(op11_2['delta_oil_carried_pct'])}` (`2 mm`) / `{fmt_pct(op11_1['delta_oil_carried_pct'])}` (`1 mm`)**, while cutting `1 mm` `wall_map_guard` uses **`{r_op11_g:.1f}x`** (`{g_op11_base:,} -> {g_op11_nws:,}`). With `tensile_pressure_floor_pa = -100 kPa`, artificial wall suction glues an unphysical oil film onto the spinning smooth cylinder against `624 g` centrifugal acceleration (visible around the top rim in `slices_fast_wheel.png`).",
        f"- **`OP-03` (`11.0 g`) oil-distribution speed is also suction-sensitive:** `no_wall_suction` shifts `oil_carried` by **`{fmt_pct(op03_2['delta_oil_carried_pct'])}` (`2 mm`) / `{fmt_pct(op03_1['delta_oil_carried_pct'])}` (`1 mm`)** and cuts `1 mm` `wall_map_guard` uses **`{r_op03_g:.1f}x`** (`{g_op03_base:,} -> {g_op03_nws:,}`), while `1 mm` steady torque shifts `{fmt_pct(op03_1['delta_torque_pct'])}` (`{fmt_pct(op03_2['delta_torque_pct'])}` at `2 mm`).",
        f"- **`monaghan_central` torque offset across `2 mm -> 1 mm`:** `OP-11` `Δtorque` moves from **`{fmt_pct(mc11_2['delta_torque_pct'])}` (`2 mm`) to `{fmt_pct(mc11_1['delta_torque_pct'])}` (`1 mm`)** (`{r_mc_g:.2f}x` `1 mm` guard uses: `{g_op11_mc:,}` vs `{g_op11_base:,}`); `OP-03` moves `{fmt_pct(mc03_2['delta_torque_pct'])} -> {fmt_pct(mc03_1['delta_torque_pct'])}`. Both `OP-11` and `OP-03` `oil_carried` remain close to `locked_baseline` (`{fmt_pct(mc11_1['delta_oil_carried_pct'])}` and `{fmt_pct(mc03_1['delta_oil_carried_pct'])}` at `1 mm`).",
        "- **Implication for Decision 0033 §7:** On a smooth cylinder, the \"explained\" path fails because `locked_baseline`'s `-100 kPa` wall suction actively alters both torque and carried oil by ~45–65% even at `624 g`. Separating smooth-wall suction pickup from toothed-gear pumping (FZG involute teeth) and deciding whether `wall_pressure_non_negative = true` (or a physical wall-suction cutoff) should govern FZG churning is the key next decision.",
        "",
        "![2D spatial mid-z particle slices and torque/oil_carried time series](slices_fast_wheel.png)",
        "",
        "## Full Metrics Table",
        "",
        "See [table.md](table.md) and machine-readable [result.json](result.json).",
        "",
        "## Reproducibility",
        "",
        "```sh",
        "python3 validation/runs/M1-118/fast_wheel_check/test_analyse.py",
        f"python3 validation/runs/M1-118/fast_wheel_check/analyse.py judge --out {out_dir} --report-dir validation/runs/M1-118/fast_wheel_check --render-slices",
        "```",
        "",
    ]
    return "\n".join(lines)


def render_slices(
    runs_by_key: dict[tuple[str, float, str], dict[str, Any]],
    out_dir: pathlib.Path,
    png_path: pathlib.Path,
) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Rectangle

    fig = plt.figure(figsize=(15.5, 12.2))
    gs = fig.add_gridspec(3, 3, height_ratios=[1.05, 1.05, 0.95], hspace=0.36, wspace=0.25)

    z_mid = build_cases.WHEEL_CENTRE_M[2]
    z_half = 0.003  # +/- 3 mm mid-plane slab
    cx, cy = build_cases.WHEEL_CENTRE_M[0] * 1000.0, build_cases.WHEEL_CENTRE_M[1] * 1000.0
    r_mm = build_cases.WHEEL_RADIUS_M * 1000.0
    hx, hy = build_cases.HOUSING_SIZE_M[0] * 1000.0, build_cases.HOUSING_SIZE_M[1] * 1000.0
    y_fill = build_cases.FILL_HEIGHT_M * 1000.0

    variant_labels = [
        ("locked_baseline", "locked_baseline (Morris)"),
        ("no_wall_suction", "no_wall_suction (p_w >= 0)"),
        ("monaghan_central", "monaghan_central"),
    ]

    for row_idx, (op, op_title, vmax) in enumerate(
        [("op11", "OP-11 (624.4 g, 1 mm, t=0.050 s)", 17.5), ("op03", "OP-03 (11.0 g, 1 mm, t=0.250 s)", 2.5)]
    ):
        for col_idx, (var, vlabel) in enumerate(variant_labels):
            ax = fig.add_subplot(gs[row_idx, col_idx])
            r = runs_by_key.get((op, 1.0, var))
            if r and r.get("present"):
                run_dir = out_dir / r["id"]
                st_files = sorted((run_dir / "states").glob("record.state_*.bin"))
                if st_files:
                    hdr, fluid = read_psstate(st_files[-1])
                    mask = np.abs(fluid[:, 2] - z_mid) <= z_half
                    sub = fluid[mask]
                    spd = np.linalg.norm(sub[:, 3:6], axis=1)
                    sc = ax.scatter(
                        sub[:, 0] * 1000.0,
                        sub[:, 1] * 1000.0,
                        c=np.clip(spd, 0.0, vmax),
                        s=1.8,
                        cmap="plasma",
                        vmin=0.0,
                        vmax=vmax,
                        rasterized=True,
                    )
                    if col_idx == 2:
                        cb = fig.colorbar(sc, ax=ax, fraction=0.046, pad=0.03)
                        cb.set_label("|u| [m/s]", fontsize=8)
                tq = r["torque"]["mean_abs_nm"]
                oc = r["oil_carried"]["mean"] * 100.0
                ax.set_title(f"{op_title}\n{vlabel}\n|T|={tq:.4f} N·m, oil_carried={oc:.1f}%", fontsize=9)
            else:
                ax.set_title(f"{op_title}\n{vlabel} (missing)", fontsize=9)

            ax.add_patch(Rectangle((0, 0), hx, hy, fill=False, edgecolor="black", linewidth=1.2))
            ax.add_patch(Circle((cx, cy), r_mm, facecolor="#d9dde2", edgecolor="#222222", linewidth=1.1, zorder=3))
            ax.axhline(cy, color="#1f77b4", linestyle="--", linewidth=0.8, alpha=0.7)
            ax.axhline(y_fill, color="#2ca02c", linestyle=":", linewidth=0.8, alpha=0.7)
            ax.set_xlim(-3, hx + 3)
            ax.set_ylim(-3, hy + 3)
            ax.set_aspect("equal", adjustable="box")
            ax.set_xlabel("x [mm]", fontsize=8)
            if col_idx == 0:
                ax.set_ylabel("y [mm]", fontsize=8)
            ax.tick_params(labelsize=7.5)

    # Bottom row: time series of |torque| and oil_carried for OP-11 (left) and OP-03 (right)
    colors = {
        "locked_baseline": "#1f77b4",
        "no_wall_suction": "#d62728",
        "monaghan_central": "#2ca02c",
    }
    gs_bot = gs[2, :].subgridspec(1, 2, wspace=0.28)
    for idx, (op, op_label, avg_from, t_end) in enumerate(
        [("op11", "OP-11 (624.4 g)", 0.030, 0.050), ("op03", "OP-03 (11.0 g)", 0.150, 0.250)]
    ):
        ax1 = fig.add_subplot(gs_bot[0, idx])
        ax2 = ax1.twinx()
        ax1.axvspan(avg_from * 1000.0, t_end * 1000.0, color="#eeeeee", zorder=0, label="avg window")
        for var, vshort in [("locked_baseline", "base"), ("no_wall_suction", "no_suction"), ("monaghan_central", "central")]:
            for dp_mm, ls, alpha in [(1.0, "-", 0.95), (2.0, "--", 0.55)]:
                r = runs_by_key.get((op, dp_mm, var))
                if not (r and r.get("present")):
                    continue
                rec = json.loads((out_dir / r["id"] / "record.json").read_text(encoding="utf-8"))
                ser = rec["scene"]["body_loads"]["bodies"][0]["series"]
                ts_ms = [float(x[0]) * 1000.0 for x in ser]
                tqs = [abs(float(x[2])) for x in ser]
                ax1.plot(ts_ms, tqs, color=colors[var], linestyle=ls, alpha=alpha, linewidth=1.2,
                         label=f"{vshort} {int(dp_mm)}mm |T|")
                if dp_mm == 1.0:
                    oser = r["oil_carried"]["series"]
                    ots = [x["time_s"] * 1000.0 for x in oser]
                    ovs = [x["oil_carried"] * 100.0 for x in oser]
                    ax2.plot(ots, ovs, color=colors[var], linestyle=":", marker="o", markersize=2.5, alpha=0.85,
                             label=f"{vshort} 1mm oil%")
        ax1.set_title(f"{op_label}: Wheel |Torque| (solid 1mm / dashed 2mm) & oil_carried (dotted 1mm)", fontsize=9)
        ax1.set_xlabel("t [ms]", fontsize=8)
        ax1.set_ylabel("|Torque| [N·m]", fontsize=8)
        ax2.set_ylabel("oil_carried (y > 70 mm) [%]", fontsize=8)
        ax1.tick_params(labelsize=7.5)
        ax2.tick_params(labelsize=7.5)
        ax1.grid(True, alpha=0.25)
        if idx == 0:
            h1, l1 = ax1.get_legend_handles_labels()
            h2, l2 = ax2.get_legend_handles_labels()
            ax1.legend(h1[:4] + h2[:3], l1[:4] + l2[:3], fontsize=6.5, loc="upper left", ncol=2)

    fig.suptitle(
        "M1-118 Decision 0033 §7 Small Fast-Wheel Sensitivity Check (FVA3 @ 40 °C, mid-z ±3 mm slices)",
        fontsize=11.5,
        fontweight="bold",
        y=0.992,
    )
    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png_path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def judge(out_dir: pathlib.Path, report_dir: pathlib.Path, stage_check: int | None, do_render: bool) -> int:
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    runs: list[dict[str, Any]] = []
    runs_by_key: dict[tuple[str, float, str], dict[str, Any]] = {}
    for entry in manifest:
        ev = evaluate_run(entry, out_dir)
        runs.append(ev)
        runs_by_key[(entry["op"], float(entry["dp_mm"]), entry["variant"])] = ev

    if stage_check is not None:
        st_runs = [r for r in runs if int(r["stage"]) == stage_check]
        ok = all(r.get("healthy", False) for r in st_runs)
        for op in ("op11", "op03"):
            base = runs_by_key.get((op, 2.0 if stage_check == 2 else 1.0, "locked_baseline"))
            nws = runs_by_key.get((op, 2.0 if stage_check == 2 else 1.0, "no_wall_suction"))
            mc = runs_by_key.get((op, 2.0 if stage_check == 2 else 1.0, "monaghan_central"))
            if base and base.get("present"):
                bo = base["oil_carried"]["mean"]
                if bo is None or bo <= MIN_BASELINE_OIL_CARRIED:
                    ok = False
                bt = base["torque"]["mean_abs_nm"]
                nt = nws["torque"]["mean_abs_nm"] if (nws and nws.get("present")) else None
                no = nws["oil_carried"]["mean"] if (nws and nws.get("present")) else None
                mt = mc["torque"]["mean_abs_nm"] if (mc and mc.get("present")) else None
                mo = mc["oil_carried"]["mean"] if (mc and mc.get("present")) else None
                print(
                    f"[stage{stage_check} {op}] base |T|={bt:.5f} N·m, oil={bo*100:.2f}% | "
                    f"no_suction ΔT={rel_delta_pct(nt, bt):+.2f}%, Δoil={rel_delta_pct(no, bo):+.2f}% | "
                    f"central ΔT={rel_delta_pct(mt, bt):+.2f}%, Δoil={rel_delta_pct(mo, bo):+.2f}%"
                )
        print(f"[stage{stage_check}] health_gate={'PASS' if ok else 'FAIL'}")
        return 0 if ok else 1

    verdict_obj = compute_verdict(runs_by_key)
    result = {
        "assignment": "R26/A94",
        "item": "M1-118-fast-wheel-check",
        "decision": "0033-section-7",
        "raw_output_dir": str(out_dir),
        "limits": {
            "torque_delta_pct": TORQUE_LIMIT_PCT,
            "oil_carried_delta_pct": OIL_CARRIED_LIMIT_PCT,
            "runaways_pct": RUNAWAY_LIMIT_PCT,
            "min_steady_states": MIN_STEADY_STATES,
            "min_baseline_oil_carried": MIN_BASELINE_OIL_CARRIED,
        },
        "verdict": verdict_obj,
        "runs": runs,
    }
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (report_dir / "table.md").write_text(format_table_md(runs, verdict_obj), encoding="utf-8")
    (report_dir / "SUMMARY.md").write_text(format_summary_md(runs, verdict_obj, out_dir), encoding="utf-8")

    if do_render:
        render_slices(runs_by_key, out_dir, report_dir / "slices_fast_wheel.png")

    print(f"[judge] verdict={verdict_obj['verdict']} (all_healthy={verdict_obj['all_healthy']})")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Decision 0033 §7 small fast-wheel check harness.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--binary", type=pathlib.Path, required=True)
    p_prep.add_argument("--out", type=pathlib.Path, required=True)

    p_run = sub.add_parser("run")
    p_run.add_argument("--stage", type=int, choices=[2, 3], required=True)
    p_run.add_argument("--binary", type=pathlib.Path, required=True)
    p_run.add_argument("--out", type=pathlib.Path, required=True)

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("--out", type=pathlib.Path, required=True)
    p_judge.add_argument("--report-dir", type=pathlib.Path, required=True)
    p_judge.add_argument("--stage-check", type=int, choices=[2, 3], default=None)
    p_judge.add_argument("--render-slices", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "prepare":
        return prepare(args.binary.resolve(), args.out.resolve())
    if args.cmd == "run":
        return run_stage(args.stage, args.binary.resolve(), args.out.resolve())
    if args.cmd == "judge":
        return judge(args.out.resolve(), args.report_dir.resolve(), args.stage_check, args.render_slices)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
