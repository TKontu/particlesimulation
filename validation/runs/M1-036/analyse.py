#!/usr/bin/env python3
"""M1-036 FZG C-PT gearbox analysis, health-gate verdict, and 6-panel 2D slice renderer.

LLM-built (R26/A116), not expert-reviewed. CPU-only (stdlib + numpy + matplotlib Agg).
Reuses `scripts/render_2d_slices.py` involute gear outline helpers for 2D particle slices.

Parses production `record.json` (and optional per-body torque CSVs) to compute:
  - Steady-window pinion/wheel torques (T_1, T_2) and churning powers (P_1, P_2, P_total, pinion_share)
  - Liu et al. 2018 Fig. 7 z-score and band status (within_1sd / within_2sd / outside_2sd)
  - Mandatory health gates (acceptance, mass/ledger, 0 inside housing, runaways <= 1%, guard health, VRAM <= 12 GB)
  - Optional 6-panel 2D XY + XZ oil-distribution particle slices with involute gear outlines

Examples:
  python3 validation/runs/M1-036/analyse.py \\
      --run-dir /path/to/op11_15mm --op OP-11 \\
      --out-json /tmp/op11_analysis.json --render-slices /tmp/op11_slices.png
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import pathlib
import statistics
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
FZG_DATA_DIR = REPO_ROOT / "validation/data/fzg_cpt"

# Pre-committed draft limits from RULES.md
STEADY_WINDOWS_S: dict[str, tuple[float, float]] = {
    "OP-03": (0.40, 1.00),
    "OP-10": (0.20, 0.50),
    "OP-11": (0.20, 0.50),
    "OP-12": (0.20, 0.50),
}
DEFAULT_STEADY_WINDOW_S = (0.20, 0.50)

LIMIT_MAX_RUNAWAY_SHARE = 0.01
LIMIT_MAX_VRAM_MIB = 12288.0
LIMIT_MAX_GUARD_EVER_PUT_BACK_SHARE = 0.15
LIMIT_MAX_GUARD_IMPULSE_RATIO = 0.05
LIMIT_MIN_STEADY_SAMPLES = 10
PINION_SHARE_RANGE = (0.10, 0.30)
WHEEL_TIP_RADIUS_M = 0.1184 / 2.0


def load_operating_points() -> dict[str, dict[str, str]]:
    with (FZG_DATA_DIR / "operating_points.csv").open(newline="", encoding="utf-8") as fh:
        return {row["id"]: row for row in csv.DictReader(fh)}


def _load_render_2d_slices():
    path = REPO_ROOT / "scripts/render_2d_slices.py"
    spec = importlib.util.spec_from_file_location("render_2d_slices", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_body_torque_series_from_csv(csv_path: pathlib.Path, body_label: str | None = None) -> list[tuple[float, float]]:
    """Read (t_s, torque_nm) pairs from a per-body or combined torque CSV.

    Accepted headers:
      - `t_s,torque_nm` (or `t_s,torque_about_axis_nm`)
      - `t_s,body,torque_nm` (filtered by `body_label` when provided)
    """
    rows: list[tuple[float, float]] = []
    with csv_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError(f"Empty CSV: {csv_path}")
        torque_col = "torque_about_axis_nm" if "torque_about_axis_nm" in reader.fieldnames else "torque_nm"
        if "t_s" not in reader.fieldnames or torque_col not in reader.fieldnames:
            raise ValueError(f"CSV {csv_path} missing required columns (t_s, {torque_col})")
        has_body = "body" in reader.fieldnames or "label" in reader.fieldnames
        body_col = "body" if "body" in reader.fieldnames else "label"
        for row in reader:
            if has_body and body_label is not None and row[body_col].strip() != body_label:
                continue
            rows.append((float(row["t_s"]), float(row[torque_col])))
    return rows


def extract_body_torque_series(
    record: dict[str, Any],
    *,
    torque_csvs: dict[str, pathlib.Path] | None = None,
) -> dict[str, list[tuple[float, float]]]:
    """Extract per-body `(t_s, torque_about_axis_nm)` series from `record.json` or optional CSV overrides."""
    out: dict[str, list[tuple[float, float]]] = {}
    scene = record.get("scene") or {}
    body_loads = scene.get("body_loads") or {}
    for body in body_loads.get("bodies") or []:
        label = str(body["label"])
        series = [(float(row[0]), float(row[2])) for row in body.get("series") or []]
        out[label] = series

    if torque_csvs:
        for label, path in torque_csvs.items():
            out[label] = load_body_torque_series_from_csv(path, body_label=label)
    return out


def extract_body_omegas(record: dict[str, Any]) -> dict[str, float]:
    case = record.get("case") or {}
    if "scene" in case and isinstance(case["scene"], dict):
        case = case["scene"]
    omegas: dict[str, float] = {}
    for body in case.get("bodies") or []:
        omegas[str(body["label"])] = float(body.get("omega_rad_s") or 0.0)
    return omegas


def steady_stats(series: list[tuple[float, float]], window_s: tuple[float, float]) -> dict[str, Any]:
    t0, t1 = window_s
    vals = [val for t, val in series if t0 - 1e-12 <= t <= t1 + 1e-12 and math.isfinite(val)]
    n = len(vals)
    if n == 0:
        return {"samples": 0, "mean": None, "sd": None, "min": None, "max": None}
    mean_v = statistics.fmean(vals)
    sd_v = statistics.stdev(vals) if n >= 2 else 0.0
    return {
        "samples": n,
        "mean": mean_v,
        "sd": sd_v,
        "min": min(vals),
        "max": max(vals),
    }


def classify_fig7_band(
    op_id: str,
    p_total_w: float | None,
    ops: dict[str, dict[str, str]],
) -> dict[str, Any]:
    op = ops.get(op_id)
    if op is None:
        raise ValueError(f"Unknown operating point {op_id!r}")
    if op["quantity"] != "churning_power_loss":
        return {
            "quantity": op["quantity"],
            "measured_w": None,
            "measured_sd_w": None,
            "z_score": None,
            "band_status": "qualitative_only",
            "cfd_total_w": None,
            "cfd_pinion_share": None,
        }
    p_meas = float(op["measured_W"])
    sd_meas = float(op["measured_sd_W"])
    cfd_tot = float(op["cfd_total_W"])
    cfd_pin = float(op["cfd_pinion_W"])
    if p_total_w is None or not math.isfinite(p_total_w):
        z = None
        band = "missing"
    else:
        z = (p_total_w - p_meas) / sd_meas
        az = abs(z)
        band = "within_1sd" if az <= 1.0 else ("within_2sd" if az <= 2.0 else "outside_2sd")
    return {
        "quantity": op["quantity"],
        "measured_w": p_meas,
        "measured_sd_w": sd_meas,
        "z_score": z,
        "band_status": band,
        "cfd_total_w": cfd_tot,
        "cfd_pinion_share": cfd_pin / cfd_tot if cfd_tot > 0.0 else None,
    }


def evaluate_health(
    record: dict[str, Any],
    *,
    p_total_w: float | None,
    t1_abs_nm: float | None,
    t2_abs_nm: float | None,
    steady_samples: int,
) -> dict[str, Any]:
    scene = record.get("scene") or {}
    acc = scene.get("acceptance") or {}
    init = scene.get("initial_state") or {}
    n_fluid = int(init.get("fluid_particles") or 0)
    end_time_s = float(scene.get("end_time_s") or 0.0)

    acceptance_ok = bool(acc.get("pass") is True)
    finite_ok = bool(acc.get("finite", acceptance_ok) is True)
    deep_inside = int(acc.get("fluid_deeper_than_spacing_inside_bodies", 0))

    housing_end = scene.get("fluid_inside_housing_walls_end") or {}
    housing_inside = int(housing_end.get("inside", 0))
    housing_ok = housing_inside == 0

    circ = scene.get("circulation")
    if isinstance(circ, dict):
        ledger_ok = bool(circ.get("ledger_closes_every_step") is True and circ.get("stopped") is None)
        excl = circ.get("excluded_oil") or {}
        runaway_count = int(excl.get("particles", 0))
        runaway_share = float(excl.get("share", runaway_count / n_fluid if n_fluid > 0 else 0.0))
    else:
        # Closed-housing FZG case: acceptance.pass enforces exact fluid count conservation.
        ledger_ok = acceptance_ok
        runaway_count = 0
        runaway_share = 0.0
    runaways_ok = runaway_share <= LIMIT_MAX_RUNAWAY_SHARE

    perf = scene.get("performance") or {}
    peak_vram_mib = perf.get("peak_device_memory_mib")
    vram_ok = peak_vram_mib is not None and math.isfinite(float(peak_vram_mib)) and float(peak_vram_mib) <= LIMIT_MAX_VRAM_MIB

    # wall_map_guard health (exact production schema from crates/particlesimulation/src/wcsph.rs:3074-3109)
    case_cfg = record.get("case") or {}
    if "scene" in case_cfg and isinstance(case_cfg["scene"], dict):
        case_cfg = case_cfg["scene"]
    guard_expected = bool(((case_cfg.get("wcsph") or {}).get("wall_map_guard")) is True)
    guard = scene.get("wall_map_guard")
    guard_uses = 0
    guard_ever_put_back = 0
    guard_impulse_ns = 0.0
    guard_finite = True
    guard_schema_ok = True
    if isinstance(guard, dict):
        totals = guard.get("totals")
        epb_raw = guard.get("liquid_particles_ever_put_back")
        if not isinstance(totals, list) or len(totals) == 0 or epb_raw is None:
            guard_schema_ok = False
        else:
            guard_ever_put_back = int(epb_raw)
            if guard_ever_put_back < 0:
                guard_schema_ok = False
            for g in totals:
                if not isinstance(g, dict) or "uses" not in g or "impulse_n_s" not in g:
                    guard_schema_ok = False
                    continue
                u = int(g["uses"])
                imp_vec = g["impulse_n_s"]
                if not isinstance(imp_vec, (list, tuple)) or len(imp_vec) != 3:
                    guard_schema_ok = False
                    continue
                if not all(math.isfinite(float(x)) for x in imp_vec):
                    guard_finite = False
                    continue
                imp_mag = math.sqrt(sum(float(x) * float(x) for x in imp_vec))
                guard_uses += u
                guard_impulse_ns += imp_mag
    elif guard_expected:
        guard_schema_ok = False
    ever_put_back_share = (guard_ever_put_back / n_fluid) if n_fluid > 0 else 0.0
    torque_impulse_ref = ((t1_abs_nm or 0.0) + (t2_abs_nm or 0.0)) * end_time_s
    guard_impulse_ratio = (
        (guard_impulse_ns * WHEEL_TIP_RADIUS_M) / torque_impulse_ref
        if torque_impulse_ref > 0.0
        else 0.0
    )
    guard_ok = (
        guard_schema_ok
        and guard_finite
        and ever_put_back_share <= LIMIT_MAX_GUARD_EVER_PUT_BACK_SHARE
        and (guard_impulse_ratio <= LIMIT_MAX_GUARD_IMPULSE_RATIO if torque_impulse_ref > 0.0 else True)
    )

    samples_ok = steady_samples >= LIMIT_MIN_STEADY_SAMPLES
    checks = {
        "acceptance_pass": acceptance_ok,
        "finite": finite_ok,
        "deep_inside_zero": deep_inside == 0,
        "ledger_or_mass_ok": ledger_ok,
        "housing_inside_zero": housing_ok,
        "runaways_le_1pct": runaways_ok,
        "guard_healthy": guard_ok,
        "vram_le_12gb": vram_ok,
        "steady_samples_ge_10": samples_ok,
    }
    return {
        "health_pass": all(checks.values()),
        "checks": checks,
        "fluid_particles": n_fluid,
        "housing_inside_end": housing_inside,
        "runaway_count": runaway_count,
        "runaway_share": runaway_share,
        "peak_vram_mib": float(peak_vram_mib) if peak_vram_mib is not None else None,
        "guard": {
            "total_uses": guard_uses,
            "ever_put_back": guard_ever_put_back,
            "ever_put_back_share": ever_put_back_share,
            "total_impulse_ns": guard_impulse_ns,
            "impulse_ratio_upper": guard_impulse_ratio,
        },
        "p_total_w": p_total_w,
    }


def analyse_run(
    record: dict[str, Any],
    *,
    op_id: str,
    window_s: tuple[float, float] | None = None,
    torque_csvs: dict[str, pathlib.Path] | None = None,
) -> dict[str, Any]:
    """Compute steady-window churning metrics, Fig. 7 comparison, and health gates for one run."""
    ops = load_operating_points()
    win = window_s if window_s is not None else STEADY_WINDOWS_S.get(op_id, DEFAULT_STEADY_WINDOW_S)
    series_map = extract_body_torque_series(record, torque_csvs=torque_csvs)
    omegas = extract_body_omegas(record)

    pin_series = series_map.get("pinion", [])
    whl_series = series_map.get("wheel", [])
    pin_stats = steady_stats(pin_series, win)
    whl_stats = steady_stats(whl_series, win)

    w1 = omegas.get("pinion", 0.0)
    w2 = omegas.get("wheel", 0.0)
    t1 = pin_stats["mean"]
    t2 = whl_stats["mean"]
    p1 = abs(t1 * w1) if t1 is not None else None
    p2 = abs(t2 * w2) if t2 is not None else None
    p_total = (p1 + p2) if (p1 is not None and p2 is not None) else None
    pinion_share = (p1 / p_total) if (p1 is not None and p_total is not None and p_total > 0.0) else None
    pinion_share_ok = (
        PINION_SHARE_RANGE[0] <= pinion_share <= PINION_SHARE_RANGE[1]
        if pinion_share is not None
        else None
    )

    fig7 = classify_fig7_band(op_id, p_total, ops)
    steady_samples = min(pin_stats["samples"], whl_stats["samples"])
    health = evaluate_health(
        record,
        p_total_w=p_total,
        t1_abs_nm=abs(t1) if t1 is not None else None,
        t2_abs_nm=abs(t2) if t2 is not None else None,
        steady_samples=steady_samples,
    )

    scene = record.get("scene") or {}
    perf = scene.get("performance") or {}
    elapsed_s = float(perf.get("elapsed_s") or 0.0)
    end_time_s = float(scene.get("end_time_s") or 0.0)
    gpu_h_per_s = (elapsed_s / 3600.0 / end_time_s) if (elapsed_s > 0.0 and end_time_s > 0.0) else None

    return {
        "authorship": "LLM-built (R26/A116), not expert-reviewed",
        "op_id": op_id,
        "steady_window_s": [win[0], win[1]],
        "omega_rad_s": {"pinion": w1, "wheel": w2},
        "torque_nm": {"pinion": pin_stats, "wheel": whl_stats},
        "power_w": {
            "pinion": p1,
            "wheel": p2,
            "total": p_total,
            "pinion_share": pinion_share,
            "pinion_share_ok": pinion_share_ok,
        },
        "fig7": fig7,
        "health": health,
        "performance": {
            "elapsed_s": elapsed_s,
            "end_time_s": end_time_s,
            "gpu_h_per_s": gpu_h_per_s,
            "peak_vram_mib": health["peak_vram_mib"],
        },
    }


def compute_verdict(run_results: list[dict[str, Any]], *, primary_op: str = "OP-11") -> str:
    if not run_results:
        return "incomplete"
    if not all(r["health"]["health_pass"] for r in run_results):
        return "fail_health"
    primaries = [r for r in run_results if r["op_id"] == primary_op]
    if not primaries:
        return "pass_health_no_primary"
    p = primaries[-1]
    band = p["fig7"]["band_status"]
    share_ok = p["power_w"]["pinion_share_ok"]
    if band == "within_1sd" and share_ok:
        return "pass_primary_within_1sd"
    if band in ("within_1sd", "within_2sd"):
        return "pass_primary_within_2sd"
    return "pass_health_outside_band"


def render_six_panel_slices(
    run_dir: pathlib.Path,
    out_png: pathlib.Path,
    *,
    times_s: tuple[float, float, float] = (0.10, 0.30, 0.50),
    z_band_mm: float = 10.0,
    y_slice_mm: float = 53.3,
    y_band_mm: float = 8.0,
    title: str | None = None,
) -> pathlib.Path:
    """Render a 6-panel (2x3) XY mid-plane + XZ oil-level slice figure using render_2d_slices.py."""
    r2d = _load_render_2d_slices()
    case = r2d.load_case(run_dir)
    if "scene" in case and isinstance(case["scene"], dict):
        case = case["scene"]
    hx, hy, hz = [float(v) * 1e3 for v in case["housing"]["size_m"]]
    z_mid = 0.5 * hz

    fig, axes = plt.subplots(2, 3, figsize=(13.5, 7.2), constrained_layout=True)
    for col, t_want in enumerate(times_s):
        state_path, t_actual = r2d.pick_state_for_time(run_dir, t_want)
        _, arr = r2d.load_state(state_path)
        x_mm = arr[:, 0] * 1e3
        y_mm = arr[:, 1] * 1e3
        z_mm = arr[:, 2] * 1e3
        spd = np.sqrt(arr[:, 3] ** 2 + arr[:, 4] ** 2 + arr[:, 5] ** 2)

        # Row 0: XY mid-plane slice
        ax_xy = axes[0, col]
        mask_xy = np.abs(z_mm - z_mid) <= 0.5 * z_band_mm
        if np.any(mask_xy):
            ax_xy.scatter(
                x_mm[mask_xy],
                y_mm[mask_xy],
                c=spd[mask_xy],
                s=1.2,
                cmap="viridis",
                vmin=0.0,
                vmax=max(float(np.percentile(spd, 98)) if len(spd) else 1.0, 0.5),
                rasterized=True,
                zorder=1,
            )
        r2d.draw_geometry_xy(ax_xy, case, t_s=t_actual)
        ax_xy.set_xlim(-5.0, hx + 5.0)
        ax_xy.set_ylim(-5.0, hy + 5.0)
        ax_xy.set_aspect("equal")
        ax_xy.set_title(f"XY mid-plane | t = {t_actual:.3f} s")
        ax_xy.set_xlabel("x [mm]")
        if col == 0:
            ax_xy.set_ylabel("y [mm]")

        # Row 1: XZ slice near rest oil level
        ax_xz = axes[1, col]
        mask_xz = np.abs(y_mm - y_slice_mm) <= 0.5 * y_band_mm
        if np.any(mask_xz):
            ax_xz.scatter(
                x_mm[mask_xz],
                z_mm[mask_xz],
                c=spd[mask_xz],
                s=1.2,
                cmap="viridis",
                vmin=0.0,
                vmax=max(float(np.percentile(spd, 98)) if len(spd) else 1.0, 0.5),
                rasterized=True,
                zorder=1,
            )
        r2d.draw_geometry_xz(ax_xz, case, y_slice_mm=y_slice_mm)
        ax_xz.set_xlim(-5.0, hx + 5.0)
        ax_xz.set_ylim(-5.0, hz + 5.0)
        ax_xz.set_aspect("equal")
        ax_xz.set_title(f"XZ slice (y={y_slice_mm:.1f} mm) | t = {t_actual:.3f} s")
        ax_xz.set_xlabel("x [mm]")
        if col == 0:
            ax_xz.set_ylabel("z [mm]")

    if title:
        fig.suptitle(title, fontsize=11.5)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=140)
    plt.close(fig)
    return out_png


def main() -> None:
    p = argparse.ArgumentParser(description="Analyse an M1-036 FZG C-PT run directory.")
    p.add_argument("--run-dir", type=pathlib.Path, required=True, help="Directory containing record.json (and optional state_*.bin)")
    p.add_argument("--op", required=True, help="Operating point ID (e.g. OP-03, OP-10, OP-11, OP-12)")
    p.add_argument("--pinion-csv", type=pathlib.Path, default=None, help="Optional pinion torque CSV override")
    p.add_argument("--wheel-csv", type=pathlib.Path, default=None, help="Optional wheel torque CSV override")
    p.add_argument("--window", type=float, nargs=2, metavar=("T0", "T1"), default=None, help="Override steady window [s]")
    p.add_argument("--out-json", type=pathlib.Path, default=None, help="Write analysis JSON to this path")
    p.add_argument("--render-slices", type=pathlib.Path, default=None, help="Render 6-panel XY/XZ slice PNG to this path")
    p.add_argument("--slice-times", type=float, nargs=3, default=(0.10, 0.30, 0.50), help="Three snapshot times [s] for 6-panel slices")
    args = p.parse_args()

    rec_path = args.run_dir / "record.json"
    record = json.loads(rec_path.read_text(encoding="utf-8"))
    csvs: dict[str, pathlib.Path] = {}
    if args.pinion_csv is not None:
        csvs["pinion"] = args.pinion_csv
    if args.wheel_csv is not None:
        csvs["wheel"] = args.wheel_csv
    win = (args.window[0], args.window[1]) if args.window is not None else None

    result = analyse_run(record, op_id=args.op, window_s=win, torque_csvs=csvs or None)
    result["verdict"] = compute_verdict([result], primary_op=args.op if args.op != "OP-03" else "OP-11")

    if args.render_slices is not None:
        render_six_panel_slices(
            args.run_dir,
            args.render_slices,
            times_s=(args.slice_times[0], args.slice_times[1], args.slice_times[2]),
            title=f"M1-036 {args.op} — 2D XY/XZ oil distribution slices",
        )
        result["slices_png"] = args.render_slices.name

    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
