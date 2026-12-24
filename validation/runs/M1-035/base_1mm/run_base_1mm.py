#!/usr/bin/env python3
"""Resumable multi-leg orchestrator for M1-035 base_1mm (Stage A controls + Stage B 4-leg base_1mm).

LLM-built (R26/A132), not expert-reviewed.
Supports --dry-run (zero GPU) and mandatory Leg-1 (0.30 s) fail-fast health gate before Legs 2-4.

Usage:
  python3 -I run_base_1mm.py --dry-run
  python3 -I run_base_1mm.py --stage stage-a --cases base_2mm
  python3 -I run_base_1mm.py --stage stage-b --leg leg1
  python3 -I run_base_1mm.py --check-leg1-health /path/to/leg1_0.30s.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import pathlib
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[3]
DEFAULT_RAW_DIR = pathlib.Path("/work/particlesimulation-data/validation/runs/M1-035/base_1mm")
DEFAULT_BIN = REPO_ROOT / "target/release/particlesimulation"
BUILD_CASES_PATH = HERE / "build_cases.py"
VERDICT_PATH = REPO_ROOT / "validation/runs/M1-035/verdict.py"

STAGE_A_CASES: tuple[str, ...] = ("base_2mm", "base_1.5mm")
DEFAULT_SAVE_EVERY_S: float = 0.05

# Leg-1 (0.30 s) safety-gate limits (RULES.md Section 2)
LEG1_TANK_COUNTED_SHARE_LIMIT: float = 0.01  # 1.0% of window-counted particles
LEG1_TANK_INIT_SHARE_LIMIT: float = 0.0005  # 0.05% of initial fluid particles
LEG1_RUNAWAY_SHARE_LIMIT: float = 0.01  # 1.0% of initial fluid particles
LEG1_GUARD_EVER_PUT_BACK_LIMIT: float = 0.01  # 1.0% of initial fluid particles
LEG1_GUARD_USES_PER_STEP_LIMIT: float = 0.0002  # 0.02% of initial fluid particles
LEG1_MAX_VRAM_MIB: float = 12288.0  # 12 GiB RTX A2000 limit
EPS: float = 1e-9

STATE_STEP_RE = re.compile(r"\.state_(\d+)\.bin$")


@dataclass(frozen=True)
class LegSpec:
    name: str
    end_time_s: float
    out_name: str
    frames_dir_name: str | None
    resume: bool
    check_leg1_gate: bool = False


STAGE_B_LEGS: tuple[LegSpec, ...] = (
    LegSpec("leg1", 0.30, "leg1_0.30s.json", "frames_0.30s", resume=False, check_leg1_gate=True),
    LegSpec("leg2", 1.00, "leg2_1.00s.json", None, resume=True),
    LegSpec("leg3", 2.00, "leg3_2.00s.json", None, resume=True),
    LegSpec("leg4", 3.00, "record.json", "frames_3.00s", resume=True),
)


def _load_module(name: str, path: pathlib.Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load module {name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BUILD_CASES = _load_module("m1_035_base1mm_build_cases", BUILD_CASES_PATH)
VERDICT = _load_module("m1_035_verdict", VERDICT_PATH)


def find_latest_state(run_dir: pathlib.Path) -> pathlib.Path | None:
    """Return the highest-step *.state_<step>.bin file in run_dir, or None if none exist."""
    if not run_dir.exists():
        return None
    candidates: list[tuple[int, str, pathlib.Path]] = []
    for p in run_dir.glob("*.state_*.bin"):
        m = STATE_STEP_RE.search(p.name)
        if m:
            candidates.append((int(m.group(1)), p.name, p))
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    return candidates[-1][2]


def _extract_initial_fluid(scene: dict[str, Any]) -> int | None:
    """Extract initial fluid particle count from a scene record."""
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


def _extract_peak_vram_mib(scene: dict[str, Any]) -> float | None:
    """Extract peak device memory in MiB from scene.device_memory or scene.performance."""
    for container_key in ("device_memory", "performance"):
        box = scene.get(container_key)
        if isinstance(box, dict) and isinstance(box.get("peak_device_memory_mib"), (int, float)):
            return float(box["peak_device_memory_mib"])
    if isinstance(scene.get("peak_device_memory_mib"), (int, float)):
        return float(scene["peak_device_memory_mib"])
    return None


def _has_finite_disk_torque(scene: dict[str, Any]) -> bool:
    """Return True if body_loads contains at least one finite torque sample for the disk."""
    bl = scene.get("body_loads")
    if not isinstance(bl, dict):
        return False
    bodies = bl.get("bodies")
    if isinstance(bodies, list):
        for body in bodies:
            if not isinstance(body, dict) or body.get("label") != "disk":
                continue
            series = body.get("series") or body.get("samples") or []
            for row in series:
                if isinstance(row, dict):
                    tq = row.get("torque_nm")
                    if isinstance(tq, (int, float)) and math.isfinite(tq):
                        return True
                elif isinstance(row, (list, tuple)) and row:
                    # Standard body_loads row ends with scalar torque or has finite entries
                    if all(isinstance(v, (int, float)) and math.isfinite(v) for v in row):
                        return True
    if isinstance(bl.get("disk_torque_nm"), (int, float)) and math.isfinite(bl["disk_torque_nm"]):
        return True
    return False


def check_leg1_health(record: dict[str, Any]) -> dict[str, Any]:
    """Evaluate all 8 mandatory Leg-1 (0.30 s) safety gates from RULES.md Section 2."""
    reasons: list[str] = []
    metrics: dict[str, Any] = {}

    if not isinstance(record, dict) or not isinstance(record.get("scene"), dict) or not isinstance(record.get("case"), dict):
        return {"pass": False, "reasons": ["record is missing 'case' or 'scene' dict"], "metrics": metrics}

    case = record["case"]
    scene = record["scene"]
    circ = scene.get("circulation")
    if not isinstance(circ, dict):
        return {"pass": False, "reasons": ["scene.circulation is missing"], "metrics": metrics}

    # 1. Acceptance & completion
    acceptance = scene.get("acceptance")
    if not isinstance(acceptance, dict) or acceptance.get("pass") is not True:
        reasons.append("scene.acceptance.pass is not True")
    if circ.get("stopped"):
        reasons.append(f"run stopped early: {circ['stopped']}")
    steps_done = scene.get("steps_done")
    steps_target = scene.get("steps")
    if not isinstance(steps_done, int) or not isinstance(steps_target, int) or steps_done != steps_target or steps_done <= 0:
        reasons.append(f"incomplete steps: steps_done={steps_done}, steps={steps_target}")
    metrics["steps_done"] = steps_done
    metrics["steps"] = steps_target

    # 2. Ledger closure, unique IDs, no escapes, no emit deficit
    ledger = circ.get("ledger")
    rows = circ.get("series") or []
    if not isinstance(ledger, dict):
        reasons.append("scene.circulation.ledger is missing")
    else:
        if not (
            circ.get("ledger_closes_every_step") is True
            and ledger.get("max_abs_residual") == 0
            and ledger.get("steps_not_closing") == 0
            and ledger.get("steps_checked") == steps_done
        ):
            reasons.append("particle ledger does not close on every step")
        if circ.get("ids_unique") is not True:
            reasons.append("particle IDs are not unique")
        if (ledger.get("max_escaped") or 0) > 0:
            reasons.append(f"{ledger['max_escaped']} particles escaped housing")
        if (ledger.get("emit_deficit") or 0) > 0:
            reasons.append(f"return pool emit_deficit = {ledger['emit_deficit']}")
        if rows and not circ.get("stopped") and ledger.get("drained") != rows[-1][1]:
            reasons.append("ledger.drained does not match last series count")

    # 3. Housing walls inside == 0
    hw = VERDICT.housing_walls(scene)
    if hw is None:
        reasons.append("fluid_inside_housing_walls_end is missing")
    else:
        metrics["inside_housing_walls"] = hw["inside"]
        if hw["inside"] > 0:
            reasons.append(f"{hw['inside']} particles inside housing walls (limit 0)")

    # 4. Tank inside <= 1% of counted OR <= 0.05% of initial fluid
    n_init = _extract_initial_fluid(scene)
    metrics["initial_fluid_particles"] = n_init
    counted = int(rows[-1][1]) if rows else 0
    metrics["counted_particles"] = counted

    inside_bodies = scene.get("fluid_inside_bodies_end")
    tank_label = ((case.get("circulation") or {}).get("window") or {}).get("body", "collector_tank")
    if not isinstance(inside_bodies, list):
        reasons.append("fluid_inside_bodies_end is missing")
    else:
        by_label = {b.get("label"): b.get("inside") for b in inside_bodies if isinstance(b, dict)}
        tank_inside = by_label.get(tank_label)
        metrics["inside_tank"] = tank_inside
        if not isinstance(tank_inside, int) or tank_inside < 0:
            reasons.append(f"fluid_inside_bodies_end missing '{tank_label}'")
        else:
            ok_counted = counted > 0 and tank_inside <= LEG1_TANK_COUNTED_SHARE_LIMIT * counted + EPS
            ok_init = n_init is not None and n_init > 0 and tank_inside <= LEG1_TANK_INIT_SHARE_LIMIT * n_init + EPS
            if not (ok_counted or ok_init):
                reasons.append(
                    f"tank inside={tank_inside} exceeds both 1% of counted ({counted}) and 0.05% of initial fluid ({n_init})"
                )

    # 5. Runaways (excluded) <= 1.0% of initial fluid
    excluded = int(ledger.get("excluded", 0)) if isinstance(ledger, dict) else 0
    metrics["excluded_particles"] = excluded
    if n_init is None or n_init <= 0:
        reasons.append("initial fluid particle count is missing or non-positive")
    elif excluded > LEG1_RUNAWAY_SHARE_LIMIT * n_init + EPS:
        reasons.append(f"runaways={excluded} ({100.0 * excluded / n_init:.3f}%) exceeds 1.0% of initial fluid")

    # 6. wall_map_guard health (M1-109)
    guard = scene.get("wall_map_guard")
    if not isinstance(guard, dict):
        reasons.append("scene.wall_map_guard is missing")
    elif n_init is not None and n_init > 0:
        ever_put_back = guard.get("liquid_particles_ever_put_back")
        if ever_put_back is None:
            ever_put_back = guard.get("ever_put_back_particles")
        uses_per_step = guard.get("uses_per_step")
        if uses_per_step is None and isinstance(guard.get("uses"), (int, float)) and isinstance(steps_done, int) and steps_done > 0:
            uses_per_step = float(guard["uses"]) / float(steps_done)
        metrics["guard_ever_put_back"] = ever_put_back
        metrics["guard_uses_per_step"] = uses_per_step
        if not isinstance(ever_put_back, (int, float)) or not math.isfinite(ever_put_back):
            reasons.append("wall_map_guard.liquid_particles_ever_put_back is missing")
        elif ever_put_back > LEG1_GUARD_EVER_PUT_BACK_LIMIT * n_init + EPS:
            reasons.append(
                f"wall_map_guard ever_put_back={ever_put_back} ({100.0 * ever_put_back / n_init:.3f}%) exceeds 1.0% of initial fluid"
            )
        if not isinstance(uses_per_step, (int, float)) or not math.isfinite(uses_per_step):
            reasons.append("wall_map_guard.uses_per_step is missing")
        elif uses_per_step > LEG1_GUARD_USES_PER_STEP_LIMIT * n_init + EPS:
            reasons.append(
                f"wall_map_guard uses_per_step={uses_per_step:.3f} ({100.0 * uses_per_step / n_init:.4f}%) exceeds 0.02% of initial fluid"
            )

    # 7. VRAM <= 12,288 MiB
    peak_mib = _extract_peak_vram_mib(scene)
    metrics["peak_device_memory_mib"] = peak_mib
    if peak_mib is not None and peak_mib > LEG1_MAX_VRAM_MIB + EPS:
        reasons.append(f"peak_device_memory_mib={peak_mib:.1f} exceeds {LEG1_MAX_VRAM_MIB:.0f} MiB")

    # 8. Physical activity check: nonzero window crossings OR finite disk torque
    has_torque = _has_finite_disk_torque(scene)
    metrics["has_finite_disk_torque"] = has_torque
    if counted <= 0 and not has_torque:
        reasons.append("no window crossings (counted=0) and no finite disk churning torque recorded")

    return {"pass": len(reasons) == 0, "reasons": reasons, "metrics": metrics}


def build_stage_a_command(
    *,
    binary: pathlib.Path,
    case_path: pathlib.Path,
    run_dir: pathlib.Path,
    save_every_s: float,
    device: int,
    end_time_s: float = 3.0,
) -> list[str]:
    """Build exact particlesimulation CLI command for a Stage A control run."""
    return [
        str(binary),
        "run",
        str(case_path),
        "--device",
        str(device),
        "--end-time",
        f"{end_time_s:g}",
        "--save-every",
        f"{save_every_s:g}",
        "--frames",
        str(run_dir / "frames"),
        "--out",
        str(run_dir / "record.json"),
    ]


def build_stage_b_command(
    *,
    binary: pathlib.Path,
    case_path: pathlib.Path,
    run_dir: pathlib.Path,
    leg: LegSpec,
    save_every_s: float,
    device: int,
    dry_run: bool,
) -> list[str]:
    """Build exact particlesimulation CLI command for one Stage B base_1mm leg."""
    cmd = [
        str(binary),
        "run",
        str(case_path),
        "--device",
        str(device),
        "--end-time",
        f"{leg.end_time_s:.2f}",
        "--save-every",
        f"{save_every_s:g}",
    ]
    if leg.resume:
        state_path = find_latest_state(run_dir)
        if state_path is None:
            if dry_run:
                state_str = f"<latest .state_*.bin in {run_dir}>"
            else:
                raise FileNotFoundError(f"Cannot resume {leg.name}: no *.state_*.bin found in {run_dir}")
        else:
            state_str = str(state_path)
        cmd += ["--resume", state_str]
    if leg.frames_dir_name is not None:
        cmd += ["--frames", str(run_dir / leg.frames_dir_name)]
    cmd += ["--out", str(run_dir / leg.out_name)]
    return cmd


def plan_steps(
    *,
    stage: str,
    stage_a_cases: list[str],
    leg_select: str,
    raw_dir: pathlib.Path,
    cases_dir: pathlib.Path,
    binary: pathlib.Path,
    save_every_s: float,
    device: int,
    dry_run: bool,
) -> list[dict[str, Any]]:
    """Construct the ordered execution plan for Stage A and/or Stage B."""
    steps: list[dict[str, Any]] = []
    if stage in ("all", "stage-a"):
        for name in stage_a_cases:
            if name not in STAGE_A_CASES:
                raise ValueError(f"Unknown Stage A case {name!r}; allowed: {STAGE_A_CASES}")
            run_dir = raw_dir / name
            cmd = build_stage_a_command(
                binary=binary,
                case_path=cases_dir / f"{name}.json",
                run_dir=run_dir,
                save_every_s=save_every_s,
                device=device,
            )
            steps.append(
                {
                    "stage": "stage-a",
                    "name": name,
                    "run_dir": run_dir,
                    "out_json": run_dir / "record.json",
                    "check_leg1_gate": False,
                    "cmd": cmd,
                }
            )

    if stage in ("all", "stage-b"):
        selected_legs = [lg for lg in STAGE_B_LEGS if leg_select == "all" or lg.name == leg_select]
        if not selected_legs:
            raise ValueError(f"Unknown Stage B leg {leg_select!r}; allowed: {[lg.name for lg in STAGE_B_LEGS]}")
        run_dir = raw_dir / "base_1mm"
        for lg in selected_legs:
            cmd = build_stage_b_command(
                binary=binary,
                case_path=cases_dir / "base_1mm.json",
                run_dir=run_dir,
                leg=lg,
                save_every_s=save_every_s,
                device=device,
                dry_run=dry_run,
            )
            steps.append(
                {
                    "stage": "stage-b",
                    "name": f"base_1mm/{lg.name}",
                    "end_time_s": lg.end_time_s,
                    "run_dir": run_dir,
                    "out_json": run_dir / lg.out_name,
                    "check_leg1_gate": lg.check_leg1_gate,
                    "cmd": cmd,
                }
            )
    return steps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Resumable multi-leg orchestrator for M1-035 base_1mm.")
    parser.add_argument("--stage", choices=("all", "stage-a", "stage-b"), default="all")
    parser.add_argument("--cases", default="base_2mm,base_1.5mm", help="Stage A cases (comma-separated)")
    parser.add_argument("--leg", choices=("all", "leg1", "leg2", "leg3", "leg4"), default="all")
    parser.add_argument("--raw-dir", type=pathlib.Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--cases-dir", type=pathlib.Path, default=None)
    parser.add_argument("--bin", dest="binary", type=pathlib.Path, default=DEFAULT_BIN)
    parser.add_argument("--save-every", type=float, default=DEFAULT_SAVE_EVERY_S)
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument("--sparse", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--dry-run", action="store_true", default=False)
    parser.add_argument("--check-leg1-health", type=pathlib.Path, default=None, help="Verify Leg-1 record JSON and exit")
    args = parser.parse_args(argv)

    if args.check_leg1_health is not None:
        rec = json.loads(args.check_leg1_health.read_text())
        verdict = check_leg1_health(rec)
        print(json.dumps(verdict, indent=2, sort_keys=True))
        return 0 if verdict["pass"] else 1

    if not math.isfinite(args.save_every) or args.save_every <= 0.0:
        raise ValueError(f"--save-every must be finite and > 0, got {args.save_every}")

    cases_dir = args.cases_dir if args.cases_dir is not None else args.raw_dir / "cases"
    stage_a_cases = [c.strip() for c in args.cases.split(",") if c.strip()]

    steps = plan_steps(
        stage=args.stage,
        stage_a_cases=stage_a_cases,
        leg_select=args.leg,
        raw_dir=args.raw_dir,
        cases_dir=cases_dir,
        binary=args.binary,
        save_every_s=args.save_every,
        device=args.device,
        dry_run=args.dry_run,
    )

    if args.dry_run:
        print(f"[DRY-RUN] M1-035 base_1mm staged plan (raw_dir={args.raw_dir}, sparse={args.sparse})")
        for idx, step in enumerate(steps, 1):
            gate_note = " [MANDATORY LEG-1 0.30s SAFETY GATE AFTER THIS STEP]" if step["check_leg1_gate"] else ""
            print(f"  {idx}. [{step['stage']}] {step['name']}{gate_note}")
            print("     " + " ".join(step["cmd"]))
        return 0

    if not args.binary.exists():
        raise FileNotFoundError(f"Solver binary not found at {args.binary}; build with cargo build --release first")

    # Ensure case JSONs exist before running
    BUILD_CASES.build_all(cases_dir, list(BUILD_CASES.ALLOWED_SPACINGS_MM), sparse=args.sparse)

    for step in steps:
        step["run_dir"].mkdir(parents=True, exist_ok=True)
        # Re-resolve resume state just before launching each leg in a multi-leg live run
        cmd = list(step["cmd"])
        if "--resume" in cmd:
            latest = find_latest_state(step["run_dir"])
            if latest is None:
                raise FileNotFoundError(f"Cannot resume {step['name']}: no *.state_*.bin found in {step['run_dir']}")
            cmd[cmd.index("--resume") + 1] = str(latest)

        print(f"[RUN] {step['name']}: {' '.join(cmd)}", flush=True)
        subprocess.run(cmd, check=True)

        if step["check_leg1_gate"]:
            out_json = step["out_json"]
            verdict = check_leg1_health(json.loads(out_json.read_text()))
            print(f"[LEG-1 GATE] {json.dumps(verdict, sort_keys=True)}", flush=True)
            if not verdict["pass"]:
                print(
                    f"[ABORT] Leg-1 0.30 s safety gate FAILED for {out_json}; aborting Legs 2-4.",
                    file=sys.stderr,
                )
                return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
