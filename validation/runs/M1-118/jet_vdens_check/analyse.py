#!/usr/bin/env python3
"""Confirmatory RTX A2000 check of wcsph.wall_density_prescribed_velocity = true (M1-118, R26/A90).

LLM-built (R26/A90), not expert-reviewed. Zero solver edits; uses canonical small_set/run.py,
small_set/judges.py, and jet_pressure_cause/analyse.py.

Usage:
    analyse.py prepare --binary BIN --out OUT [--state STATE]
    analyse.py run --stage {1,2,all} --out OUT [--state STATE]
    analyse.py judge --out OUT [--report-dir DIR] [--render-slices]
"""

from __future__ import annotations

import argparse
import copy
import datetime
import hashlib
import importlib.util
import json
import math
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from typing import Any

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SMALL_SET_DIR = ROOT / "validation/metrics/small_set"
JET_CAUSE_SCRIPT = ROOT / "validation/runs/M1-118/jet_pressure_cause/analyse.py"
DEFAULT_STATE = pathlib.Path("/work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin")
DEFAULT_JET_LOCKED = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-118/option_switches/jet_locked")
FALLBACK_FIG20_ROOT = pathlib.Path("/work/particlesimulation")
SLICE_FILENAME = "slices_jet_vdens_check.png"

sys.path.insert(0, str(SMALL_SET_DIR))
import judges  # noqa: E402
import run as small_run  # noqa: E402

STAGE1_RUNS: list[tuple[str, str, dict[str, Any]]] = [
    ("jet_vdens_locked", "jet_032", {"wall_density_prescribed_velocity": True}),
    (
        "jet_vdens_reset_off",
        "jet_032",
        {
            "wall_density_prescribed_velocity": True,
            "density_reset_interval_steps": 0,
            "density_reset_two_sided": False,
            "density_reset_relaxation": 1.0,
        },
    ),
    (
        "jet_vdens_listless",
        "jet_032",
        {
            "wall_density_prescribed_velocity": True,
            "listless_float4": True,
            "wall_map_reach_test": True,
            "shift_single_precision": True,
        },
    ),
]

STAGE2_REGRESSION_CASES = ["rest_4mm", "ring_2mm", "splash_4mm", "mixed_2mm", "fall_4mm"]
STAGE2_DIAGNOSTIC_CASES = ["dam_5mm", "tank_h40"]
STAGE2_ORDER = ["rest_4mm", "ring_2mm", "splash_4mm", "mixed_2mm", "tank_h40", "dam_5mm", "fall_4mm"]

LOCKED_DAM_BASELINE = {
    "front_speed": 1.78707,
    "area_peak_mb": 360.3938,
    "later_over_measured": 1.88874,
    "impulse_88ms_mb_s": 8.13805,
}
LOCKED_TANK_BASELINE = {
    "worst_pressure_error_pct": 1.74,
    "fastest_mm_s": 295.44671,
    "none_lost": True,
}
LOCKED_FALL_BASELINE = {
    "folded_excess_points": 1.63,
    "clumps_pct": 0.0,
    "deepest_oil_in_wall_spacings": 0.0,
}

_jet_cause_mod = None


def load_jet_cause():
    global _jet_cause_mod
    if _jet_cause_mod is None:
        spec = importlib.util.spec_from_file_location("m118_jet_pressure_cause_analyse", JET_CAUSE_SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _jet_cause_mod = mod
    return _jet_cause_mod


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def build_case_configs(s: dict[str, Any]) -> dict[str, tuple[str, dict[str, Any]]]:
    """Return mapping run_name -> (base_case_name, case_dict) for Stage 1 and Stage 2."""
    all_base = sorted({"jet_032", *STAGE2_ORDER})
    with tempfile.TemporaryDirectory() as tmp:
        base_paths = small_run.write_cases(s, all_base, pathlib.Path(tmp) / "cases")
        base_cases = {k: json.loads(p.read_text()) for k, p in base_paths.items()}

    out: dict[str, tuple[str, dict[str, Any]]] = {}
    for run_name, base_name, extra in STAGE1_RUNS:
        case = copy.deepcopy(base_cases[base_name])
        small_run.solver_options(case, s["cases"][base_name]["block"]).update(extra)
        out[run_name] = (base_name, case)
    for base_name in STAGE2_ORDER:
        case = copy.deepcopy(base_cases[base_name])
        small_run.solver_options(case, s["cases"][base_name]["block"]).update({"wall_density_prescribed_velocity": True})
        out[base_name] = (base_name, case)
    return out


def check_case_without_gpu(
    s: dict[str, Any],
    program: pathlib.Path,
    run_name: str,
    base_name: str,
    case_path: pathlib.Path,
    state_path: pathlib.Path,
) -> tuple[bool, str | None, str | None]:
    """Verify program accepts case without a GPU. Returns (accepted, refusal_reason, code_revision)."""
    c = s["cases"][base_name]
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": ""}
    if c.get("resume"):
        cmd = small_run.command(s, base_name, program, case_path, case_path.parent, state_path)
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300)
        if r.returncode != 0 and small_run.NO_CARD in r.stderr:
            return True, None, None
        return False, (r.stderr.strip() or r.stdout.strip())[-400:], None
    if c["block"] == "scene":
        r = subprocess.run([str(program), "run", str(case_path), "--init-only"], env=env, capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            return False, (r.stderr.strip() or r.stdout.strip())[-400:], None
        rec = json.loads(r.stdout)
        n = rec["scene"]["fluid_particles"]
        if n != c["particles"]:
            return False, f"particle count {n} != {c['particles']}", None
        return True, None, rec.get("code_revision")
    r = subprocess.run([str(program), "run", str(case_path)], env=env, capture_output=True, text=True, timeout=300)
    if r.returncode != 0 and small_run.NO_CARD in r.stderr:
        return True, None, None
    return False, (r.stderr.strip() or r.stdout.strip())[-400:], None


def cmd_prepare(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    binary = pathlib.Path(args.binary).resolve()
    state = pathlib.Path(args.state).resolve()

    if ROOT in out.parents or out == ROOT:
        raise SystemExit(f"error: output dir {out} must lie outside repository {ROOT}")
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise SystemExit(f"error: binary {binary} is not executable")
    small_run.check_state(s, state)

    (out / "cases").mkdir(parents=True, exist_ok=True)
    prog = out / "program"
    if not prog.exists() or sha256_file(prog) != sha256_file(binary):
        shutil.copy2(binary, prog)

    configs = build_case_configs(s)
    revisions: set[str] = set()
    preflight: dict[str, Any] = {}
    for run_name, (base_name, case_obj) in configs.items():
        case_path = out / "cases" / f"{run_name}.json"
        case_path.write_text(json.dumps(case_obj, indent=1) + "\n")
        ok, why, rev = check_case_without_gpu(s, prog, run_name, base_name, case_path, state)
        if rev:
            revisions.add(rev)
        preflight[run_name] = {"base_case": base_name, "accepted": ok, "refusal": why}
        if not ok and base_name != "mixed_2mm":
            raise SystemExit(f"error: program refused {run_name}: {why}")

    revision = sorted(revisions)[0] if len(revisions) == 1 else "unknown"
    meta = {
        "note": "LLM-built (R26/A90), not expert-reviewed",
        "code_revision": revision,
        "program_sha256": sha256_file(prog),
        "scheme_sha256": s["scheme"]["sha256"],
        "state_path": str(state),
        "state_sha256": s["state"]["sha256"],
        "preflight": preflight,
    }
    (out / "prepare_meta.json").write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    print(f"Prepared {len(configs)} cases in {out} (revision={revision})")
    for rn, info in preflight.items():
        status = "OK" if info["accepted"] else f"REFUSED ({info['refusal']})"
        print(f"  {rn:24s}: {status}")
    return 0


def stage1_gate_passes(j_locked: dict[str, Any]) -> tuple[bool, bool, str]:
    """Evaluate pre-committed Stage 1 pass and Stage 2 gate rules on jet_vdens_locked.

    Returns (stage1_passed, stage2_gate_open, reason).
    """
    if j_locked.get("status") != "done":
        return False, False, f"jet_vdens_locked status={j_locked.get('status')}: {j_locked.get('why', '')}"
    clamped = j_locked.get("force_over_momentum_flux_clamped")
    judge_f = j_locked.get("force_over_momentum_flux")
    clumps = j_locked.get("clumps_pct")
    behind = j_locked.get("most_behind_plate_at_a_saved_time")
    if clamped is None or clumps is None or behind is None:
        return False, False, "missing required Stage 1 metrics"
    if behind > 4:
        return False, False, f"most_behind_plate={behind} > 4"
    if clumps >= 5.0:
        return False, False, f"clumps_pct={clumps:.3f} >= 5.0"
    passed = (judge_f is not None) and (0.95 <= judge_f <= 1.05) and (0.95 <= clamped <= 1.05)
    gate_open = passed or (abs(clamped - 1.0) <= 0.15)
    if passed:
        return True, True, f"Stage 1 PASSED (force={judge_f:.4f} in [0.95, 1.05], clumps={clumps:.3f}%, behind={behind})"
    if gate_open:
        return False, True, f"Stage 1 IMPROVED (clamped={clamped:.4f}, |clamped-1|={abs(clamped-1.0):.4f} <= 0.15; Stage 2 gate open)"
    return False, False, f"Stage 1 FAILED gate (clamped={clamped:.4f}, |clamped-1|={abs(clamped-1.0):.4f} > 0.15)"


def run_one(
    s: dict[str, Any],
    out: pathlib.Path,
    run_name: str,
    base_name: str,
    card: str,
    state: pathlib.Path,
) -> None:
    d = out / run_name
    leg_file = d / "leg.json"
    rec_file = d / "record.json"
    if leg_file.exists() and rec_file.exists():
        leg = small_run.read_leg(s, base_name, d)
        if leg["status"] == "done":
            print(f"[skip] {run_name}: already done", flush=True)
            return
        shutil.rmtree(d)
    elif d.exists():
        shutil.rmtree(d)

    c = s["cases"][base_name]
    case_path = out / "cases" / f"{run_name}.json"
    save = c.get("save_every_s")
    use_state = state if c.get("resume") else None
    small_run.run_leg(s, base_name, out / "program", case_path, d, card, state=use_state, save=save)


def cmd_run(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    out = pathlib.Path(args.out).resolve()
    state = pathlib.Path(args.state).resolve()
    meta_path = out / "prepare_meta.json"
    if not meta_path.is_file():
        raise SystemExit(f"error: {meta_path} missing; run `prepare` first")
    meta = json.loads(meta_path.read_text())

    card = small_run.check_card(s)
    if card == "3":
        raise SystemExit("error: GPU 3 is paused; refusing to run on GPU 3")

    if args.stage in ("1", "all"):
        for run_name, base_name, _ in STAGE1_RUNS:
            run_one(s, out, run_name, base_name, card, state)

    if args.stage in ("2", "all"):
        j_locked = judge_jet_run(s, out / "jet_vdens_locked", "jet_vdens_locked")
        passed, gate_open, why = stage1_gate_passes(j_locked)
        print(f"[gate] {why}", flush=True)
        if not gate_open and not getattr(args, "force_stage2", False):
            print("[gate] Skipping Stage 2 per pre-committed RULES.md.", flush=True)
            return 0
        if not gate_open and getattr(args, "force_stage2", False):
            print("[gate] Pre-committed gate not met; running Stage 2 in diagnostic mode (--force-stage2).", flush=True)
        for base_name in STAGE2_ORDER:
            pf = meta.get("preflight", {}).get(base_name, {})
            if not pf.get("accepted", True):
                print(f"[skip] {base_name}: refused in preflight ({pf.get('refusal')})", flush=True)
                continue
            run_one(s, out, base_name, base_name, card, state)
    return 0


def _fallback_behind_and_clumps(rec_path: pathlib.Path, judge_err: str | None) -> tuple[int | None, float | None, float | None]:
    """Compute behind-plate count/farthest and parse clumps_pct from judge_err when judges.jet aborts on not-level."""
    import re
    clumps_pct = None
    if judge_err:
        m = re.search(r"clumps ([0-9.eE+-]+) %", judge_err)
        if m:
            clumps_pct = float(m.group(1))
    try:
        case, _, files = judges.dam_states(rec_path)
        plate, dp = case["tank_size_m"][0], case["spacing_m"]
        behind, farthest = 0, -math.inf
        for p in files:
            _, a = judges.m109().read_state(p)
            cnt = int((a[:, 0] > plate + judges.BEHIND * dp).sum())
            behind = max(behind, cnt)
            farthest = max(farthest, float(a[:, 0].max() - plate) / dp)
        return behind, farthest, clumps_pct
    except Exception:
        return None, None, clumps_pct


def judge_jet_run(s: dict[str, Any], run_dir: pathlib.Path, run_name: str, is_archived_baseline: bool = False) -> dict[str, Any]:
    """Judge one jet_032 run using both canonical judges.jet and jet_pressure_cause/analyse.py."""
    c = s["cases"]["jet_032"]
    rec_path = run_dir / "record.json"
    if not rec_path.is_file():
        return {"run": run_name, "status": "missing", "why": "record.json not found"}

    leg_info: dict[str, Any] = {}
    if not is_archived_baseline and (run_dir / "leg.json").is_file():
        leg = small_run.read_leg(s, "jet_032", run_dir)
        leg_info = {
            "status": leg["status"],
            "why": leg["why"],
            "device": leg.get("device"),
            "alone": leg.get("alone"),
            "speed": leg.get("speed"),
            "clock": leg.get("clock"),
        }
        if leg["status"] != "done":
            return {"run": run_name, **leg_info}
    else:
        leg_info = {"status": "done", "why": ""}

    # Canonical judge
    judge_err = None
    try:
        jvals = judges.jet(rec_path, c)
    except Exception as e:
        jvals = {}
        judge_err = f"{type(e).__name__}: {e}"
        fb_behind, fb_far, fb_clumps = _fallback_behind_and_clumps(rec_path, judge_err)
        if fb_behind is not None:
            jvals["most_behind_plate_at_a_saved_time"] = fb_behind
        if fb_far is not None:
            jvals["farthest_beyond_plate_spacings"] = fb_far
        if fb_clumps is not None:
            jvals["clumps_pct"] = fb_clumps

    # Detailed probe & wall-map diagnostics from R26/A87
    jca = load_jet_cause()
    diag = jca.analyse_run(run_dir, run_name, detailed=False)
    fm = diag["force_over_momentum_flux"]
    wm = diag["wall_map_force_balance"]
    fl = diag["first_layer_summary_core"]
    rec = json.loads(rec_path.read_text())
    guard = (rec["dam_break"].get("wall_map_guard") or {})

    out = {
        "run": run_name,
        **leg_info,
        "judge_error": judge_err,
        "force_over_momentum_flux": jvals.get("force_over_momentum_flux"),
        "force_mean": jvals.get("force_mean"),
        "force_half_range": jvals.get("force_half_range"),
        "force_over_momentum_flux_clamped": fm["probe_clamped_all"],
        "force_over_momentum_flux_signed": fm["probe_signed_all"],
        "clamping_bias": fm["clamping_bias"],
        "std_t_F": fm["probe_signed_std_t"],
        "neg_probe_fraction": fm["negative_probe_fraction_all"],
        "neg_probe_fraction_core": fm["core_neg_fraction"],
        "neg_probe_fraction_wing": fm["wing_neg_fraction"],
        "dom_freq_hz": fm["dominant_freq_hz"],
        "lost_momentum_over_flux": fm["from_lost_momentum"],
        "wall_map_F_p": wm["F_pressure_over_flux"],
        "wall_map_F_diss": wm["F_dissipation_over_flux"],
        "phi_G_core": wm["phi_G_core"],
        "first_layer_occ_0_1dp": fl["filled_0_to_1"],
        "first_layer_p_mean_pa": fl["p_mean_pa"],
        "first_layer_s_tot": fl["S_tot_mean"],
        "clumps_pct": jvals.get("clumps_pct"),
        "most_behind_plate_at_a_saved_time": jvals.get("most_behind_plate_at_a_saved_time"),
        "farthest_beyond_plate_spacings": jvals.get("farthest_beyond_plate_spacings"),
        "guard_uses": guard.get("uses"),
        "guard_moved_m": guard.get("moved_m"),
        "guard_ever_put_back": guard.get("ever_put_back"),
        "radial_profile": diag["radial_profile"],
    }
    return out


def judge_dam_with_fallback(record_path: pathlib.Path, spec: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None, str]:
    """Judge dam_5mm, resolving fig20_curves.csv from repo root or fallback main checkout."""
    rel = pathlib.Path("validation/runs/M1-027/fig20_curves.csv")
    fig_root = ROOT if (ROOT / rel).is_file() else (FALLBACK_FIG20_ROOT if (FALLBACK_FIG20_ROOT / rel).is_file() else None)
    if fig_root is None:
        return None, "fig20_curves.csv not present locally; dam_5mm Lobovsky scores skipped", "absent"
    dbs_path = fig_root / "validation/metrics/dam_break/dam_break_scores.py"
    spec_mod = importlib.util.spec_from_file_location("m118_dam_break_scores", dbs_path)
    m = importlib.util.module_from_spec(spec_mod)
    spec_mod.loader.exec_module(m)
    r = json.loads(record_path.read_text())["dam_break"]
    run_spec = {"run": "jet_vdens_check", "history": record_path.with_name("record_probes.csv"), "record": record_path}
    try:
        v = m.load_run(
            run_spec,
            {"spacing_m": spec["spacing_m"], "c0_m_s": spec["c0_m_s"], "probes": {"line": "p_s1_pa", "area": "pa_s1_pa"}},
            fig_root,
        )
    except SystemExit as e:
        return None, str(e), str(fig_root / rel)
    out = {
        "front_speed": v["front"].get("speed"),
        "arrival_s": v["arrival_s"],
        "recorded_after_arrival_ms": v.get("recorded_after_arrival_ms"),
        "impulse_a_mb_s": v["impulse"].get("a_mb_s"),
        "max_speed_m_s": r["stability"]["max_speed_over_run_m_s"],
        "guard_uses": (r.get("wall_map_guard") or {}).get("uses"),
    }
    if (out["recorded_after_arrival_ms"] or 0.0) >= m.SPAN:
        out |= {
            "area_peak_mb": v["area_peak"]["mb"],
            "later_over_measured": v["later"]["mean_over_measured_median"],
            "impulse_88ms_mb_s": v["impulse"]["b_mb_s"],
        }
    return out, None, str(fig_root / rel)


def evaluate_stage2_regression(
    case_name: str,
    values: dict[str, Any],
    spec: dict[str, Any],
    accepted: dict[str, Any],
) -> tuple[bool, dict[str, Any]]:
    """Evaluate all cases.json limits and RULES.md parity bounds for one Stage 2 regression case."""
    acc_vals = ((accepted.get("cases") or {}).get(case_name) or {}).get("values") or {}
    checks_out: dict[str, Any] = {}
    all_ok = True
    for chk, q in spec["checks"].items():
        val = values.get(chk)
        before = acc_vals.get(chk)
        ok = small_run.inside(q["limit"], val, before)
        checks_out[chk] = {"value": val, "limit": q["limit"], "accepted": before, "passed": bool(ok)}
        if ok is not True:
            all_ok = False

    # Extra pre-committed parity checks for splash_4mm
    if case_name == "splash_4mm":
        tq = values.get("torque_nm")
        acc_tq = acc_vals.get("torque_nm")
        if tq is not None and acc_tq is not None:
            rel_diff = (tq - acc_tq) / abs(acc_tq)
            tq_ok = abs(rel_diff) <= 0.05
            checks_out["parity_torque_pct"] = {
                "value": round(100.0 * rel_diff, 3),
                "limit": {"range": [-5.0, 5.0]},
                "accepted": acc_tq,
                "passed": tq_ok,
            }
            if not tq_ok:
                all_ok = False
        pb = values.get("put_back_pct")
        acc_pb = acc_vals.get("put_back_pct")
        if pb is not None and acc_pb is not None:
            pp_diff = pb - acc_pb
            pb_ok = abs(pp_diff) <= 0.1
            checks_out["parity_put_back_pp"] = {
                "value": round(pp_diff, 4),
                "limit": {"range": [-0.1, 0.1]},
                "accepted": acc_pb,
                "passed": pb_ok,
            }
            if not pb_ok:
                all_ok = False

    return all_ok, checks_out


def compute_overall_verdict(
    stage1_passed: bool,
    stage2_gate_open: bool,
    stage2_ran: bool,
    stage2_regression_passed: bool,
) -> str:
    """Pre-committed RULES.md verdict logic."""
    if not stage2_gate_open:
        return "stage1_failed"
    if stage1_passed and stage2_ran and stage2_regression_passed:
        return "pass"
    if stage1_passed:
        return "partial_stage1_pass_regression_shift"
    return "partial_stage1_improved"


def collect_raw_digests(out: pathlib.Path) -> dict[str, str]:
    """Compute SHA-256 digests of raw outputs in deterministic sorted key order."""
    digests: dict[str, str] = {}
    targets: list[pathlib.Path] = []
    if (out / "program").is_file():
        targets.append(out / "program")
    for p in sorted((out / "cases").glob("*.json")):
        targets.append(p)
    for run_dir in sorted(p for p in out.iterdir() if p.is_dir() and p.name != "cases"):
        for fname in ("record.json", "record_probes.csv"):
            fp = run_dir / fname
            if fp.is_file():
                targets.append(fp)
    for fp in sorted(targets):
        rel = str(fp.relative_to(out))
        digests[rel] = sha256_file(fp)
    return digests


def render_slices_figure(
    jet_locked_dir: pathlib.Path,
    out: pathlib.Path,
    fig_path: pathlib.Path,
) -> None:
    """Render inline-ready 2D particle slice & plate-force figure comparing locked vs wall_vdens=true."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    jca = load_jet_cause()

    def load_slice(rdir: pathlib.Path, target_t: float = 0.25):
        rec = json.loads((rdir / "record.json").read_text())
        case = rec["case"]
        lx, ly = float(case["tank_size_m"][0]), float(case["tank_size_m"][1])
        y_axis = 0.5 * ly
        dp = float(case["spacing_m"])
        h = float(case["wcsph"]["h_ratio"]) * dp
        rho0 = float(case["density_kg_m3"])
        u0 = float(case["initial_velocity_m_s"][0])
        h_jet = float(case["column_m"][1])
        p_stag = 0.5 * rho0 * u0 * u0
        flux = rho0 * u0 * u0 * h_jet
        depth = dp * int(case["slab_layers"])
        sigma0 = jca.lattice_sigma0(dp, h)

        states = sorted((rdir / "record_states").glob("state_*.bin"))
        best_p, best_dt = None, math.inf
        for sp in states:
            t_s, _ = jca.read_state_bin(sp)
            if abs(t_s - target_t) < best_dt:
                best_dt = abs(t_s - target_t)
                best_p = sp
        t_s, arr = jca.read_state_bin(best_p)
        # Single z-layer slice near mid-slab
        z_mid = 0.5 * depth
        sl = np.abs(arr[:, 2] - z_mid) <= 0.6 * dp
        pts = arr[sl]
        # Keep near plate region x in [lx - 0.16, lx + 0.01], |y - y_axis| <= 0.30
        roi = (pts[:, 0] >= lx - 0.16) & (np.abs(pts[:, 1] - y_axis) <= 0.30)
        pts = pts[roi]
        # Probe CSV time series
        w_probes = [pr for pr in case["probes"] if pr["name"].startswith("w")]
        pnames = [pr["name"] for pr in w_probes]
        py = np.array([float(pr["y_m"]) for pr in w_probes], dtype=np.float64) - y_axis
        pt, pmat = jca.load_probes_csv(rdir / "record_probes.csv", pnames)
        win = (pt >= 0.15) & (pt < 0.30)
        f_signed = pmat[win].sum(axis=1) * 0.01 / flux
        f_clamped = np.clip(pmat[win], 0.0, None).sum(axis=1) * 0.01 / flux
        p_mean_profile = pmat[win].mean(axis=0) / p_stag
        return {
            "t_s": t_s,
            "lx": lx,
            "y_axis": y_axis,
            "dp": dp,
            "p_stag": p_stag,
            "x_rel_mm": (pts[:, 0] - lx) * 1000.0,
            "y_rel_mm": (pts[:, 1] - y_axis) * 1000.0,
            "p_norm": pts[:, 6] / p_stag,
            "pt_win": pt[win],
            "f_signed": f_signed,
            "f_clamped": f_clamped,
            "py_mm": py * 1000.0,
            "p_mean_profile": p_mean_profile,
        }

    d_locked = load_slice(jet_locked_dir)
    d_vdens = load_slice(out / "jet_vdens_locked")
    d_reset_off = load_slice(out / "jet_vdens_reset_off") if (out / "jet_vdens_reset_off/record.json").is_file() else None
    d_listless = load_slice(out / "jet_vdens_listless") if (out / "jet_vdens_listless/record.json").is_file() else None

    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.5), dpi=150)

    # Panel A: 2D particle slice — locked (wall_vdens = false)
    ax = axes[0, 0]
    sc0 = ax.scatter(
        d_locked["x_rel_mm"],
        d_locked["y_rel_mm"],
        c=d_locked["p_norm"],
        s=7,
        cmap="coolwarm",
        vmin=-0.5,
        vmax=1.5,
        edgecolors="none",
    )
    ax.axvline(0.0, color="black", lw=2.0, label="Plate (x = Lx)")
    ax.set_xlim(-160, 8)
    ax.set_ylim(-260, 260)
    ax.set_xlabel("x - Lx [mm]")
    ax.set_ylabel("y - y_axis [mm]")
    ax.set_title(f"Locked jet_032 (wall_vdens = false, t = {d_locked['t_s']:.3f} s)\nCarried pressure p / p_stag")
    fig.colorbar(sc0, ax=ax, label="p / p_stag")

    # Panel B: 2D particle slice — wall_vdens = true (locked reset)
    ax = axes[0, 1]
    sc1 = ax.scatter(
        d_vdens["x_rel_mm"],
        d_vdens["y_rel_mm"],
        c=d_vdens["p_norm"],
        s=7,
        cmap="coolwarm",
        vmin=-0.5,
        vmax=1.5,
        edgecolors="none",
    )
    ax.axvline(0.0, color="black", lw=2.0, label="Plate (x = Lx)")
    ax.set_xlim(-160, 8)
    ax.set_ylim(-260, 260)
    ax.set_xlabel("x - Lx [mm]")
    ax.set_ylabel("y - y_axis [mm]")
    ax.set_title(f"wall_vdens = true (locked reset@100, t = {d_vdens['t_s']:.3f} s)\nCarried pressure p / p_stag")
    fig.colorbar(sc1, ax=ax, label="p / p_stag")

    # Panel C: Radial mean plate pressure profile along y - y_axis
    ax = axes[1, 0]
    ax.plot(d_locked["py_mm"], d_locked["p_mean_profile"], color="#d62728", lw=1.8, label="Locked (wall_vdens=false)")
    ax.plot(d_vdens["py_mm"], d_vdens["p_mean_profile"], color="#1f77b4", lw=2.0, label="wall_vdens=true (reset@100)")
    if d_reset_off is not None:
        ax.plot(d_reset_off["py_mm"], d_reset_off["p_mean_profile"], color="#2ca02c", lw=1.4, ls="--", label="wall_vdens=true (reset=off)")
    if d_listless is not None:
        ax.plot(d_listless["py_mm"], d_listless["p_mean_profile"], color="#9467bd", lw=1.2, ls=":", label="wall_vdens=true (listless_float4)")
    ax.axhline(1.0, color="gray", lw=0.9, ls="--", label="p_stag = 1.0")
    ax.axhline(0.0, color="black", lw=0.7)
    ax.set_xlabel("y - y_axis [mm]")
    ax.set_ylabel("Mean probe pressure p / p_stag")
    ax.set_title("Plate Pressure Profile (0.15–0.30 s mean)")
    ax.legend(fontsize=8, loc="upper right")
    ax.grid(alpha=0.25)

    # Panel D: Plate force time series F(t) / flux over 0.15–0.30 s
    ax = axes[1, 1]
    ax.axhspan(0.95, 1.05, color="#2ca02c", alpha=0.15, label="[0.95, 1.05] target band")
    ax.plot(d_locked["pt_win"], d_locked["f_signed"], color="#d62728", lw=0.8, alpha=0.7, label=f"Locked signed (mean={d_locked['f_signed'].mean():.3f})")
    ax.plot(d_vdens["pt_win"], d_vdens["f_clamped"], color="#1f77b4", lw=1.4, label=f"vdens+reset@100 clamped ({d_vdens['f_clamped'].mean():.3f})")
    ax.plot(d_vdens["pt_win"], d_vdens["f_signed"], color="#ff7f0e", lw=1.0, ls="--", label=f"vdens+reset@100 signed ({d_vdens['f_signed'].mean():.3f})")
    if d_reset_off is not None:
        ax.plot(d_reset_off["pt_win"], d_reset_off["f_clamped"], color="#2ca02c", lw=1.2, ls=":", label=f"vdens+reset=off ({d_reset_off['f_clamped'].mean():.3f})")
    ax.set_xlabel("Time t [s]")
    ax.set_ylabel("Plate force / momentum flux")
    ax.set_title("Plate Force Time Series (0.15–0.30 s)")
    ax.legend(fontsize=8, loc="upper right")
    ax.grid(alpha=0.25)

    fig.suptitle("M1-118 jet_032 Confirmatory Check: wall_density_prescribed_velocity = false vs true", fontsize=12, fontweight="bold")
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(fig_path, dpi=150)
    plt.close(fig)


def format_table_md(result: dict[str, Any]) -> str:
    """Build deterministic Markdown summary table from result dict."""
    lines: list[str] = []
    lines.append("# M1-118 `wall_density_prescribed_velocity = true` Check — Results Table (R26/A90)")
    lines.append("")
    lines.append(f"- **Overall verdict (per `RULES.md`):** `{result['verdict']}`")
    lines.append(f"- **Code revision:** `{result['code_revision']}`")
    lines.append(f"- **Raw output directory:** `{result['raw_dir']}`")
    lines.append("")

    lines.append("## Stage 1 — `jet_032` Confirmation (`0.15–0.30 s`)")
    lines.append("")
    lines.append("| Run | Judge `F/flux` (clamped) | Signed `F/flux` | `std_t(F)` | Neg. frac. | Lost mom. | `F_p` | `phi_G` | 1st-layer `S_tot` | Clumps [%] | Behind plate | Guard uses |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    s1 = result["stage1"]
    order_s1 = [("jet_locked_baseline", "Archived `jet_locked` (`false`)")] + [(r, f"`{r}`") for r, _, _ in STAGE1_RUNS]
    for key, label in order_s1:
        q = s1.get(key) or {}
        if q.get("status") != "done":
            lines.append(f"| {label} | {q.get('status', 'missing')} | — | — | — | — | — | — | — | — | — | — |")
            continue

        def fmt(v, spec=".4f"):
            return "—" if v is None else format(v, spec)

        neg_s = "—" if q.get("neg_probe_fraction") is None else f"{100.0 * q['neg_probe_fraction']:.1f} %"
        lines.append(
            f"| {label} | {fmt(q.get('force_over_momentum_flux_clamped'))} | {fmt(q.get('force_over_momentum_flux_signed'))} | "
            f"{fmt(q.get('std_t_F'))} | {neg_s} | {fmt(q.get('lost_momentum_over_flux'))} | "
            f"{fmt(q.get('wall_map_F_p'))} | {fmt(q.get('phi_G_core'))} | {fmt(q.get('first_layer_s_tot'))} | "
            f"{fmt(q.get('clumps_pct'), '.3f')} | {q.get('most_behind_plate_at_a_saved_time', '—')} | {q.get('guard_uses', '—')} |"
        )
    lines.append("")

    lines.append("## Stage 2 — Small-Set Regression & Diagnostics (`wall_density_prescribed_velocity = true`)")
    lines.append("")
    s2 = result["stage2"]
    if not s2.get("ran"):
        lines.append(f"Stage 2 skipped: {s2.get('why', 'Stage 1 gate not met')}.")
        lines.append("")
    else:
        lines.append("### Regression Cases")
        lines.append("")
        lines.append("| Case | Status | Check | Locked (`false`) | `wall_vdens = true` | Limit | Result |")
        lines.append("| --- | --- | --- | ---: | ---: | --- | --- |")
        for cname in STAGE2_REGRESSION_CASES:
            entry = (s2.get("regression") or {}).get(cname) or {}
            st = entry.get("status", "missing")
            if st != "done":
                lines.append(f"| `{cname}` | `{st}` | — | — | — | — | {entry.get('why', '')} |")
                continue
            for chk, q in (entry.get("checks") or {}).items():
                lim = small_run.limit_text(q["limit"])
                acc_v = "—" if q.get("accepted") is None else str(q["accepted"])
                val_v = "—" if q.get("value") is None else (f"{q['value']:.5g}" if isinstance(q["value"], float) else str(q["value"]))
                res = "PASS" if q.get("passed") else "FAIL"
                lines.append(f"| `{cname}` | `{st}` | `{chk}` | {acc_v} | {val_v} | {lim} | **{res}** |")
        lines.append("")

        lines.append("### Diagnostic Cases (`dam_5mm`, `tank_h40` order 0)")
        lines.append("")
        lines.append("| Case | Metric | Locked (`false`) | `wall_vdens = true` | `cases.json` limit |")
        lines.append("| --- | --- | ---: | ---: | --- |")
        dam_e = (s2.get("diagnostic") or {}).get("dam_5mm") or {}
        if dam_e.get("status") == "done" and dam_e.get("values"):
            dv = dam_e["values"]
            for mkey, lim_s in [
                ("front_speed", "1.4 to 1.72"),
                ("area_peak_mb", "75.06 to 130.98"),
                ("later_over_measured", "0.9166 to 1.1348"),
                ("impulse_88ms_mb_s", "2.124 to 7.672"),
            ]:
                vv = dv.get(mkey)
                vs = "—" if vv is None else f"{vv:.5g}"
                lines.append(f"| `dam_5mm` | `{mkey}` | {LOCKED_DAM_BASELINE[mkey]:.5g} | {vs} | {lim_s} |")
        else:
            lines.append(f"| `dam_5mm` | status | — | `{dam_e.get('status', 'missing')}` ({dam_e.get('why', '')}) | — |")
        tank_e = (s2.get("diagnostic") or {}).get("tank_h40") or {}
        if tank_e.get("status") == "done" and tank_e.get("values"):
            tv = tank_e["values"]
            for mkey, lim_s in [
                ("worst_pressure_error_pct", "at most 2"),
                ("fastest_mm_s", "at most 9.9"),
                ("none_lost", "yes"),
            ]:
                vv = tv.get(mkey)
                vs = "—" if vv is None else (f"{vv:.4f}" if isinstance(vv, float) else str(vv))
                lines.append(f"| `tank_h40` | `{mkey}` | {LOCKED_TANK_BASELINE[mkey]} | {vs} | {lim_s} |")
        else:
            lines.append(f"| `tank_h40` | status | — | `{tank_e.get('status', 'missing')}` ({tank_e.get('why', '')}) | — |")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def cmd_judge(args: argparse.Namespace) -> int:
    s = small_run.load_set()
    accepted = small_run.accepted_record() or {}
    out = pathlib.Path(args.out).resolve()
    report_dir = pathlib.Path(args.report_dir).resolve()
    jet_locked_dir = pathlib.Path(args.jet_locked).resolve()
    meta = json.loads((out / "prepare_meta.json").read_text())

    # Stage 1
    stage1: dict[str, Any] = {}
    if jet_locked_dir.is_dir():
        stage1["jet_locked_baseline"] = judge_jet_run(s, jet_locked_dir, "jet_locked", is_archived_baseline=True)
    for run_name, _, _ in STAGE1_RUNS:
        stage1[run_name] = judge_jet_run(s, out / run_name, run_name)

    stage1_passed, stage2_gate_open, gate_reason = stage1_gate_passes(stage1["jet_vdens_locked"])

    # Stage 2
    stage2: dict[str, Any] = {"ran": False, "why": gate_reason, "regression": {}, "diagnostic": {}}
    stage2_reg_all_ok = True
    any_s2_dir = any((out / name).is_dir() for name in STAGE2_ORDER)
    if any_s2_dir:
        stage2["ran"] = True
        stage2["diagnostic_override"] = not stage2_gate_open
        for cname in STAGE2_REGRESSION_CASES:
            pf = (meta.get("preflight") or {}).get(cname) or {}
            if not pf.get("accepted", True):
                stage2["regression"][cname] = {
                    "status": "refused_saved_state",
                    "why": pf.get("refusal"),
                    "passed": None,
                }
                continue
            d = out / cname
            leg = small_run.read_leg(s, cname, d)
            if leg["status"] != "done":
                stage2["regression"][cname] = {"status": leg["status"], "why": leg["why"], "passed": False}
                stage2_reg_all_ok = False
                continue
            vals = small_run.figures(s, cname, d, leg)
            ok, checks = evaluate_stage2_regression(cname, vals, s["cases"][cname], accepted)
            extra = {}
            if cname == "splash_4mm":
                rec = leg["record"]
                wg = dict(rec["scene"].get("wall_map_guard") or {})
                wg.pop("series", None)
                wg.pop("series_columns", None)
                extra["wall_map_guard"] = wg
            stage2["regression"][cname] = {
                "status": "done",
                "values": vals,
                "checks": checks,
                "passed": ok,
                "speed": leg.get("speed"),
                **extra,
            }
            if not ok:
                stage2_reg_all_ok = False

        # Diagnostics: dam_5mm and tank_h40
        for cname in STAGE2_DIAGNOSTIC_CASES:
            d = out / cname
            leg = small_run.read_leg(s, cname, d)
            if leg["status"] != "done":
                stage2["diagnostic"][cname] = {"status": leg["status"], "why": leg["why"]}
                continue
            if cname == "dam_5mm":
                vals, err, fig_src = judge_dam_with_fallback(d / "record.json", s["cases"][cname])
                stage2["diagnostic"][cname] = {
                    "status": "done" if vals is not None else "skipped",
                    "values": vals,
                    "why": err,
                    "fig20_source": fig_src,
                    "locked_baseline": LOCKED_DAM_BASELINE,
                    "speed": leg.get("speed"),
                }
            else:
                vals = judges.tank(d / "record.json", s["cases"][cname])
                stage2["diagnostic"][cname] = {
                    "status": "done",
                    "values": vals,
                    "locked_baseline": LOCKED_TANK_BASELINE,
                    "speed": leg.get("speed"),
                }

    verdict = compute_overall_verdict(stage1_passed, stage2_gate_open, stage2["ran"], stage2_reg_all_ok)
    result = {
        "note": "LLM-built (R26/A90), not expert-reviewed",
        "code_revision": meta.get("code_revision"),
        "program_sha256": meta.get("program_sha256"),
        "scheme_sha256": meta.get("scheme_sha256"),
        "raw_dir": str(out),
        "verdict": verdict,
        "stage1_passed": stage1_passed,
        "stage2_gate_open": stage2_gate_open,
        "stage1_gate_reason": gate_reason,
        "stage2_regression_passed": stage2_reg_all_ok if stage2["ran"] else None,
        "stage1": stage1,
        "stage2": stage2,
        "raw_sha256": collect_raw_digests(out),
    }

    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    (report_dir / "table.md").write_text(format_table_md(result))

    if args.render_slices and jet_locked_dir.is_dir() and (out / "jet_vdens_locked/record.json").is_file():
        render_slices_figure(jet_locked_dir, out, report_dir / SLICE_FILENAME)
        print(f"Rendered {report_dir / SLICE_FILENAME}")

    print(f"Verdict: {verdict} ({gate_reason})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="M1-118 wall_density_prescribed_velocity check (R26/A90)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_prep = sub.add_parser("prepare")
    p_prep.add_argument("--binary", required=True)
    p_prep.add_argument("--out", required=True)
    p_prep.add_argument("--state", default=str(DEFAULT_STATE))
    p_prep.set_defaults(func=cmd_prepare)

    p_run = sub.add_parser("run")
    p_run.add_argument("--stage", choices=("1", "2", "all"), default="all")
    p_run.add_argument("--out", required=True)
    p_run.add_argument("--state", default=str(DEFAULT_STATE))
    p_run.add_argument("--force-stage2", action="store_true")
    p_run.set_defaults(func=cmd_run)

    p_judge = sub.add_parser("judge")
    p_judge.add_argument("--out", required=True)
    p_judge.add_argument("--report-dir", default=str(HERE))
    p_judge.add_argument("--jet-locked", default=str(DEFAULT_JET_LOCKED))
    p_judge.add_argument("--render-slices", action="store_true")
    p_judge.set_defaults(func=cmd_judge)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
