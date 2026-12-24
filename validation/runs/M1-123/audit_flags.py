#!/usr/bin/env python3
"""Programmatic WcsphParams flag audit for M1-123 (R26/A134).

Authorship: LLM-built (R26/A134), not expert-reviewed.

Parses `pub struct WcsphParams` and `impl Default for WcsphParams` directly from
`crates/particlesimulation/src/wcsph.rs`, scans repository references, and either
generates `flag_audit.json` + `AUDIT.md` (`--generate`) or verifies 100% coverage
and metadata freshness (`--check`).
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import pathlib
import re
import sys
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
WCSPH_RS = REPO_ROOT / "crates/particlesimulation/src/wcsph.rs"
DEFAULT_AUDIT_JSON = HERE / "flag_audit.json"
DEFAULT_AUDIT_MD = HERE / "AUDIT.md"

VALID_CLASSES = (
    "CORE_PARAM",
    "PROMOTE_DEFAULT",
    "KEEP_OPT_IN",
    "RETIRE_DEAD",
    "MERGE_DUPLICATE",
)

ACTIVE_RUN_DIRS = ("M1-035", "M1-036", "M1-115", "M1-118", "M1-122", "M1-116")


@dataclasses.dataclass(frozen=True)
class FieldSpec:
    classification: str
    proposed_default: str
    origin: str
    rationale: str
    migration_note: str = ""


# Complete classification table for all 71 WcsphParams fields.
FIELD_CLASSIFICATIONS: dict[str, FieldSpec] = {
    # --- CORE_PARAM (17) ---
    "h_ratio": FieldSpec(
        "CORE_PARAM",
        "1.5",
        "M1-001",
        "Fundamental smoothing-length ratio h / dp (Wendland C2 support 2h).",
    ),
    "sound_speed_factor": FieldSpec(
        "CORE_PARAM",
        "10.0",
        "M1-001",
        "Fundamental WCSPH artificial sound-speed multiplier c0 / sqrt(2 g H).",
    ),
    "viscosity_pa_s": FieldSpec(
        "CORE_PARAM",
        "1.0e-3",
        "M1-001",
        "Fundamental physical liquid dynamic viscosity [Pa s].",
    ),
    "gravity_m_s2": FieldSpec(
        "CORE_PARAM",
        "9.81",
        "M1-001",
        "Fundamental physical gravity magnitude along -z [m/s^2].",
    ),
    "wall_layers": FieldSpec(
        "CORE_PARAM",
        "3",
        "M1-001",
        "Dummy wall layer count; still validated by legacy dummy-wall cases and SceneCase::validate.",
        "Relax or bypass wall_layers check when exact_wall_map is true (0 wall particles).",
    ),
    "cfl": FieldSpec(
        "CORE_PARAM",
        "0.41",
        "M1-001 / M1-115",
        "Acoustic/advective Courant number; promoted default 0.25 -> 0.41 per M1-115 cuda-floor-030.",
        "Legacy FP64/M1-035 locked fixtures explicitly set cfl = 0.25 in JSON.",
    ),
    "damping_time_s": FieldSpec(
        "CORE_PARAM",
        "0.05",
        "M1-001",
        "Initial velocity-relaxation time constant tau [s] (0 = off).",
    ),
    "damping_end_s": FieldSpec(
        "CORE_PARAM",
        "1.0",
        "M1-001",
        "Simulation time [s] at which initial velocity relaxation ends.",
    ),
    "end_time_s": FieldSpec(
        "CORE_PARAM",
        "1.5",
        "M1-001",
        "Target simulated physical end time [s].",
    ),
    "sample_depth_fractions": FieldSpec(
        "CORE_PARAM",
        "vec![0.25, 0.5, 0.75]",
        "M1-001",
        "Hydrostatic tank pressure sampling depth fractions.",
    ),
    "residual_velocity_fraction": FieldSpec(
        "CORE_PARAM",
        "0.01",
        "M1-001",
        "Hydrostatic tank acceptance threshold on residual velocity / sqrt(g H).",
    ),
    "pressure_tolerance": FieldSpec(
        "CORE_PARAM",
        "0.02",
        "M1-001",
        "Hydrostatic tank acceptance relative pressure error tolerance.",
    ),
    "max_neighbours": FieldSpec(
        "CORE_PARAM",
        "192",
        "M1-001",
        "Per-particle neighbour cap for legacy stored/pooled neighbour lists.",
    ),
    "viscous_cfl": FieldSpec(
        "CORE_PARAM",
        "0.125",
        "M1-001",
        "Viscous time-step coefficient (<= 0.05 enforced for MonaghanCentral on wall maps).",
    ),
    "hydrostatic_init": FieldSpec(
        "CORE_PARAM",
        "true",
        "M1-001",
        "Initialise liquid density hydrostatically vs uniform rho0.",
    ),
    "guard_interval_steps": FieldSpec(
        "CORE_PARAM",
        "50",
        "M1-007 / M1-115",
        "Device guard readback cadence [steps]; promoted default 1 -> 50 per cuda-floor-030.",
        "Step-exact host/GPU unit tests keep explicit guard_interval_steps = 1 if needed.",
    ),
    "speed_guard_fraction": FieldSpec(
        "CORE_PARAM",
        "0.1",
        "M1-015",
        "Weakly compressible speed guard threshold max |u| / c0.",
    ),
    # --- PROMOTE_DEFAULT (20) ---
    "riemann_dissipation_limiter": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-001",
        "Zhang et al. low-dissipation Riemann limiter; core part of locked scheme and cuda-floor-030.",
        "Legacy M1-001/M1-002 cases explicitly set false if testing full acoustic dissipation.",
    ),
    "riemann_dissipation_min_beta": FieldSpec(
        "PROMOTE_DEFAULT",
        "0.5",
        "M1-118",
        "Fluid-fluid low-speed Riemann dissipation floor beta_min (paired with gravity_cut & froude_scale).",
        "Validated in M1-115 Stage 2a (39 passing checks, tank_h40 3/3) and M1-122 FZG C-PT.",
    ),
    "riemann_dissipation_gravity_cut": FieldSpec(
        "PROMOTE_DEFAULT",
        "0.018",
        "M1-118",
        "Dimensionless gravity-velocity cutoff c_v; zero-gravity safe (ring_2mm, couette_050).",
        "Validated in M1-115 Stage 2a and M1-122 FZG C-PT.",
    ),
    "riemann_dissipation_froude_scale": FieldSpec(
        "PROMOTE_DEFAULT",
        "40.0",
        "M1-118",
        "Dimensionless Froude-to-Mach floor cap k_g scaling inversely with c0 across water/oil.",
        "Validated in M1-115 Stage 2a and M1-122 FZG C-PT.",
    ),
    "precision": FieldSpec(
        "PROMOTE_DEFAULT",
        "Precision::F32",
        "M1-007 / M1-115",
        "Promote FP32 hot-loop math (with FP64 canonical state/ledgers/kinematics) to default.",
        "Keep Precision::F64 variant opt-in for FP64 reference/parity regression tests.",
    ),
    "density_diffusion_delta": FieldSpec(
        "PROMOTE_DEFAULT",
        "0.1",
        "M1-012",
        "Molteni & Colagrossi delta-SPH density diffusion coefficient; standard in locked scheme.",
        "Legacy dam-break/hydrostatic tests without delta-SPH explicitly set 0.0.",
    ),
    "particle_shifting": FieldSpec(
        "PROMOTE_DEFAULT",
        "2.0",
        "M1-015",
        "Lind et al. / Sun et al. particle shifting coefficient A; standard in locked scheme.",
        "Legacy unit tests checking unshifted motion explicitly set 0.0.",
    ),
    "shift_interval_steps": FieldSpec(
        "PROMOTE_DEFAULT",
        "3",
        "M1-115",
        "Outer-step shifting cadence M = 3 (Lever 2A); validated in cuda-floor-030.",
        "Tests checking single-step shift parity set shift_interval_steps = 1.",
    ),
    "shift_wall_tangent_exact_normal": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-103",
        "Exact-normal wall-tangent shift projection; supersedes all other wall-shift modes.",
        "Becomes the sole wall-shift rule once legacy modes are retired.",
    ),
    "tensile_pressure_floor_pa": FieldSpec(
        "PROMOTE_DEFAULT",
        "Some(-100_000.0)",
        "M1-017 / M1-035",
        "Fluid tensile pressure floor (-100 kPa); validated across M1-035, M1-115, and M1-122.",
        "ring_2mm keeps explicit own_option 0.0; legacy tests set null if needed.",
    ),
    "density_rate_from_new_velocity": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-060",
        "Symplectic two-pass update order (density rate from updated velocity, Decision 0013).",
        "ring_2mm keeps explicit own_option false; legacy Euler tests set false.",
    ),
    "density_reset_interval_steps": FieldSpec(
        "PROMOTE_DEFAULT",
        "100",
        "M1-064 / M1-108",
        "Periodic density reset cadence (every 100 steps); standard in locked scheme.",
        "Tests requiring no density reset explicitly set 0.",
    ),
    "density_reset_two_sided": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-096",
        "Marrone-gated two-sided density reset outside the 2h free-surface band.",
        "Validated in M1-035, M1-115, and M1-122.",
    ),
    "density_reset_relaxation": FieldSpec(
        "PROMOTE_DEFAULT",
        "0.02",
        "M1-108",
        "Relaxation factor beta = 0.02 damping hydrostatic-wipeout acoustic impulse.",
        "Validated in M1-108, M1-035, M1-115, and M1-122.",
    ),
    "wall_dissipation_normal_only": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-056",
        "Wall Riemann dissipation acts along wall normal only, preventing spurious sliding drag.",
        "Standard in locked scheme and cuda-floor-030.",
    ),
    "exact_wall_map": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-080",
        "Exact-wall map boundaries without dummy wall particles; core production wall model.",
        "Legacy dummy-wall tests and tank_drain cases explicitly set exact_wall_map = false.",
    ),
    "wall_map_guard": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-087",
        "Exact-wall map surface backstop with impulse/load accounting.",
        "Standard in locked scheme, cuda-floor-030, and M1-122.",
    ),
    "wall_map_sparse": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-116",
        "Block-sparse 4x4x4 exact-wall map storage; 0 ULP bit-identical to dense, 2.4-4.6x smaller.",
        "Unlocks 1.0-1.5 mm cases on RTX A2000 12 GB; keep opt-out false for dense parity tests.",
    ),
    "wall_map_ksum_lattice": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-103",
        "Discrete-lattice-consistent wall kernel sum S_lat for ksum/density reset.",
        "Standard in locked scheme and cuda-floor-030.",
    ),
    "wall_map_corner_exact_normal": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-106 / M1-118",
        "Exact-normal wall pressure at sharp convex edges/corners (absorbs convex-only gate).",
        "Validated on rest_edges_4mm and collector_tank.",
    ),
    "wall_map_pinch_relief": FieldSpec(
        "PROMOTE_DEFAULT",
        "true",
        "M1-121 / M1-122",
        "Decision 0035 sub-dp multi-body pinch relief + M1-122 trailing-flank suction cure.",
        "0 ULP change on single walls >= 0.45 dp; 5/5 FZG C-PT cases pass 9/9 health gates.",
    ),
    # --- MERGE_DUPLICATE (7) ---
    "shift_single_precision": FieldSpec(
        "MERGE_DUPLICATE",
        "folded into precision == Precision::F32",
        "M1-115",
        "Redundant with precision = F32; FP32 runs always use FP32 shift pair sums (FP64 cap/surface).",
        "Remove boolean; select shift_f32 automatically when precision == Precision::F32.",
    ),
    "listless_float4": FieldSpec(
        "MERGE_DUPLICATE",
        "folded into default FP32 exact_wall_map path",
        "M1-115",
        "Overlaps with listless_slim_f32; collapse into single default listless FP32 path.",
        "Use listless_slim + listless automatically when exact_wall_map && precision == F32.",
    ),
    "listless_slim_f32": FieldSpec(
        "MERGE_DUPLICATE",
        "folded into default FP32 exact_wall_map path",
        "M1-115",
        "Warp-AABB compacted slim kernels supersede baseline listless pair loops (0 B spill).",
        "Remove boolean; always dispatch slim kernels on the default FP32 exact_wall_map path.",
    ),
    "wall_map_fast_f32": FieldSpec(
        "MERGE_DUPLICATE",
        "folded into default FP32 exact_wall_map path",
        "M1-115",
        "Multi-body FP32 wall_map_fast.cu supersedes per-body wall_map.cu FP32 launches.",
        "Remove boolean; dispatch FastWallMaps whenever exact_wall_map && precision == F32.",
    ),
    "wall_map_half": FieldSpec(
        "MERGE_DUPLICATE",
        "folded into default FP32 exact_wall_map path (f16 storage)",
        "M1-115",
        "IEEE f16 wall-map storage validated in M1-115 and M1-116 (7-9x compression with sparse).",
        "Default on for FP32 fast wall maps; keep FP32 storage fallback only if value > 65504 or F64.",
    ),
    "wall_map_reach_test": FieldSpec(
        "MERGE_DUPLICATE",
        "always-on for exact_wall_map",
        "M1-115",
        "0 ULP bit-identical block-reach skip bitmap; no physics reason to ever disable.",
        "Remove boolean; always build and use ReachMap for exact_wall_map.",
    ),
    "wall_map_corner_convex_only": FieldSpec(
        "MERGE_DUPLICATE",
        "folded into wall_map_corner_exact_normal",
        "M1-118",
        "Half-space convexity gate fixes concave inner corners (rest_edges_4mm) with zero cost.",
        "Remove boolean; always apply convexity gate whenever wall_map_corner_exact_normal is on.",
    ),
    # --- KEEP_OPT_IN (7) ---
    "neighbour_pool_entries": FieldSpec(
        "KEEP_OPT_IN",
        "None",
        "M1-024",
        "Pool sizing override for legacy/dummy-wall and FP64 neighbour-list paths.",
    ),
    "wall_velocity": FieldSpec(
        "KEEP_OPT_IN",
        "WallVelocity::Mirror",
        "M1-001",
        "Dummy-wall ghost velocity rule needed by legacy cases/couette fixtures.",
        "Retire MirrorPoint variant together with scheme_profile.",
    ),
    "viscosity_form": FieldSpec(
        "KEEP_OPT_IN",
        "ViscosityForm::Morris",
        "M1-002 / M1-118",
        "Active diagnostic/ablation choice (MonaghanCentral required by M1-036 RULES.md §4 & couette).",
    ),
    "wall_acceleration_pressure": FieldSpec(
        "KEEP_OPT_IN",
        "false",
        "M1-002",
        "Legacy dummy-wall Adami acceleration term (always active on exact_wall_map).",
        "Remove once dummy-particle wall model is retired.",
    ),
    "wall_pressure": FieldSpec(
        "KEEP_OPT_IN",
        "WallPressure::Pair",
        "M1-016",
        "Dummy-wall pressure model (Pair vs Adami) needed by legacy cases/ fixtures.",
        "Retire MirrorPoint variant together with scheme_profile.",
    ),
    "wall_pressure_non_negative": FieldSpec(
        "KEEP_OPT_IN",
        "false",
        "M1-016",
        "Actively used by ring_2mm (small_set) and M1-036 RULES.md §4 --no-wall-suction diagnostic.",
    ),
    "reorder_every": FieldSpec(
        "KEEP_OPT_IN",
        "0",
        "M1-115",
        "Periodic cell-order reorder for circulation-pool cases (refused on closed-housing cases).",
        "Consider auto-enabling at 1000 when a circulation pool is present in M1-123.",
    ),
    # --- RETIRE_DEAD (19) ---
    "riemann_dissipation_low_mach_cut": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-118",
        "Superseded by riemann_dissipation_gravity_cut + froude_scale (zero-gravity safe); 0 uses in cases/small_set.",
        "Remove field, validate_run_controls branch, and low_mach_cut test.",
    ),
    "no_shift_at_walls": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-072",
        "Superseded by shift_wall_tangent_exact_normal (M1-103); false in M1-035/SCHEME.json.",
        "Remove field, shift_displacement_off_walls, wall_mode==1 kernel branch, and stale JSON keys.",
    ),
    "shift_tangent_at_walls": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-094",
        "Inward-only G-normal shift projection superseded by shift_wall_tangent_exact_normal (M1-103).",
        "Remove field, wall_mode==2 kernel branch, and stale JSON keys.",
    ),
    "shift_wall_tangent_symmetric": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-099",
        "Symmetric G-normal shift projection superseded by shift_wall_tangent_exact_normal (M1-103).",
        "Remove field, wall_mode==3 kernel branch, and stale JSON keys.",
    ),
    "wall_density_prescribed_velocity": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-047",
        "Rejected wall continuity-velocity experiment; 0 uses in cases/ and small_set/.",
        "Remove field, wall_density_velocity*, and kernel branches.",
    ),
    "density_reset_two_sided_below_ksum": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-118",
        "Rejected M1-118 jet_032 threshold experiment; not in cuda-floor-030, 0 uses in cases/small_set.",
        "Remove field, reset_density_two_sided_below, and kernel parameter.",
    ),
    "no_suction_below_kernel_sum": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-068",
        "Superseded by tensile_pressure_floor_pa + density_reset_two_sided + wall_map_pinch_relief.",
        "Remove field, kernel_sum thin-mask path, and dedicated tests.",
    ),
    "wall_density_ghost_within_spacings": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-055",
        "Companion to retired wall_density_prescribed_velocity; 0 uses in cases/small_set.",
        "Remove field and wall_density_velocity_near.",
    ),
    "wall_density_ghost_ramp_spacings": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-118",
        "Rejected M1-118 C2c ramp experiment on top of wall_density_prescribed_velocity.",
        "Remove field and wall_map.cu/wall_map.rs ramp logic.",
    ),
    "wall_density_ghost_impact_mach": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-118",
        "Rejected M1-118 C2c impact-Mach gate on top of wall_density_ghost_within_spacings.",
        "Remove field and wall_map.cu/wall_map.rs impact-Mach logic.",
    ),
    "wall_barrier_spacings": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-118",
        "Rejected M1-118 B3_B1 barrier; superseded by M1-122 steric contact barrier in wall_map_pinch_relief.",
        "Remove all 4 wall_barrier_* fields and wall_map.cu/wall_map.rs barrier branches.",
    ),
    "wall_barrier_stiffness": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-118",
        "Companion stiffness parameter to retired wall_barrier_spacings.",
        "Remove with wall_barrier_spacings.",
    ),
    "wall_barrier_exponent": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-118",
        "Companion exponent parameter to retired wall_barrier_spacings.",
        "Remove with wall_barrier_spacings.",
    ),
    "wall_barrier_damping": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-118",
        "Companion damping parameter to retired wall_barrier_spacings.",
        "Remove with wall_barrier_spacings.",
    ),
    "wall_no_penetration": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-069",
        "Dummy-wall mirror-velocity backstop superseded by wall_map_guard (incompatible with listless_float4).",
        "Remove field, ps_wall_no_penetration kernel, NoPenetrationTotals, and host oracle.",
    ),
    "wall_map_inward_damping": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-099",
        "Rejected M1-099 wall-only inward Riemann damping; false in M1-035/SCHEME.json and cuda-floor-030.",
        "Remove field, wall_map.cu/wall_map.rs branch, and stale JSON keys.",
    ),
    "scheme_profile": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-074",
        "Completed M1-074 DualsphysicsLike comparison profile; 0 uses in cases/ and small_set/.",
        "Remove field, SchemeProfile, expand_profile, MirrorPoint variants, and ps_wall_mirror_point* kernels.",
    ),
    "tension_control": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-078",
        "Rejected non-conservative delta-plus tension switch (incompatible with listless_float4).",
        "Remove field, TensionTotals, ps_tension_switch, and *_tension kernels in wcsph.cu.",
    ),
    "density_follows_shift": FieldSpec(
        "RETIRE_DEAD",
        "REMOVED",
        "M1-083",
        "Rejected M1-083 experiment (incompatible with shift_single_precision, shift_interval_steps>1, listless_float4).",
        "Remove field, DensityFollowsShift, density_change_by_shift, and ps_density_follows_shift* kernels.",
    ),
}


@dataclasses.dataclass(frozen=True)
class ParsedField:
    name: str
    rust_type: str
    wcsph_line: int
    current_default: str


def parse_wcsph_params(wcsph_path: pathlib.Path = WCSPH_RS) -> list[ParsedField]:
    """Parse `pub struct WcsphParams` and `impl Default for WcsphParams` from wcsph.rs."""
    text = wcsph_path.read_text(encoding="utf-8")
    struct_m = re.search(r"pub struct WcsphParams \{(.*?)\n\}", text, re.S)
    if not struct_m:
        raise RuntimeError(f"Could not find `pub struct WcsphParams` in {wcsph_path}")
    struct_start_line = text[: struct_m.start()].count("\n") + 1

    default_m = re.search(
        r"impl Default for WcsphParams \{\s*fn default\(\) -> Self \{\s*Self \{(.*?)\n\s*\}\s*\}\s*\}",
        text,
        re.S,
    )
    if not default_m:
        raise RuntimeError(f"Could not find `impl Default for WcsphParams` in {wcsph_path}")
    defaults: dict[str, str] = {}
    for m in re.finditer(r"^\s*([a-z0-9_]+)\s*:\s*(.+?),$", default_m.group(1), re.M):
        defaults[m.group(1)] = m.group(2).strip()

    fields: list[ParsedField] = []
    body = struct_m.group(1)
    for idx, line in enumerate(body.splitlines(), start=0):
        fm = re.match(r"^\s*pub\s+([a-z0-9_]+)\s*:\s*([^,\n]+),\s*$", line)
        if fm:
            name = fm.group(1)
            rust_type = fm.group(2).strip()
            if name not in defaults:
                raise RuntimeError(f"Field `{name}` missing from `impl Default for WcsphParams`")
            fields.append(
                ParsedField(
                    name=name,
                    rust_type=rust_type,
                    wcsph_line=struct_start_line + idx,
                    current_default=defaults[name],
                )
            )
    if not fields:
        raise RuntimeError(f"Parsed 0 fields from `WcsphParams` in {wcsph_path}")
    return fields


def _collect_bucket_files(repo_root: pathlib.Path) -> dict[str, list[pathlib.Path]]:
    def sorted_files(paths: list[pathlib.Path]) -> list[pathlib.Path]:
        return sorted(p for p in paths if p.is_file())

    active_runs: list[pathlib.Path] = []
    for run_id in ACTIVE_RUN_DIRS:
        run_dir = repo_root / "validation/runs" / run_id
        if run_dir.exists():
            for p in run_dir.rglob("*"):
                if p.is_file() and p.suffix in {".py", ".json", ".md"} and p.stat().st_size <= 2_000_000:
                    active_runs.append(p)

    return {
        "src": sorted_files(list((repo_root / "crates/particlesimulation/src").rglob("*.rs"))),
        "tests": sorted_files(list((repo_root / "crates/particlesimulation/tests").rglob("*.rs"))),
        "kernels": sorted_files(list((repo_root / "kernels").rglob("*.cu"))),
        "cases": sorted_files(list((repo_root / "cases").rglob("*.json"))),
        "small_set": sorted_files(
            [
                p
                for p in (repo_root / "validation/metrics/small_set").rglob("*")
                if p.is_file() and p.suffix in {".py", ".json", ".md"}
            ]
        ),
        "active_runs": sorted_files(active_runs),
    }


def scan_references(
    fields: list[ParsedField], repo_root: pathlib.Path = REPO_ROOT
) -> dict[str, dict[str, Any]]:
    """Scan repo buckets for exact file:line references of each WcsphParams field."""
    buckets = _collect_bucket_files(repo_root)
    compiled = {f.name: re.compile(r"\b" + re.escape(f.name) + r"\b") for f in fields}
    result: dict[str, dict[str, Any]] = {
        f.name: {
            "counts": {b: 0 for b in buckets},
            "file_counts": {b: 0 for b in buckets},
            "refs": {b: [] for b in ("src", "tests", "kernels", "cases", "small_set")},
        }
        for f in fields
    }

    for bucket, paths in buckets.items():
        for path in paths:
            rel = path.relative_to(repo_root).as_posix()
            text = path.read_text(encoding="utf-8", errors="ignore")
            lines = text.splitlines()
            for f in fields:
                pat = compiled[f.name]
                if not pat.search(text):
                    continue
                entry = result[f.name]
                entry["file_counts"][bucket] += 1
                line_hits = [ln for ln, line in enumerate(lines, 1) if pat.search(line)]
                entry["counts"][bucket] += len(line_hits)
                if bucket in entry["refs"]:
                    # Compact representation: file:l1,l2,... (capped per file for JSON size)
                    if len(line_hits) <= 8:
                        loc = f"{rel}:{','.join(str(x) for x in line_hits)}"
                    else:
                        head = ",".join(str(x) for x in line_hits[:6])
                        loc = f"{rel}:{head},...(+{len(line_hits) - 6})"
                    entry["refs"][bucket].append(loc)
    return result


def build_audit_payload(
    wcsph_path: pathlib.Path = WCSPH_RS, repo_root: pathlib.Path = REPO_ROOT
) -> dict[str, Any]:
    parsed = parse_wcsph_params(wcsph_path)
    parsed_names = {f.name for f in parsed}
    spec_names = set(FIELD_CLASSIFICATIONS)
    missing = sorted(parsed_names - spec_names)
    extra = sorted(spec_names - parsed_names)
    if missing or extra:
        raise RuntimeError(
            f"Classification table mismatch with WcsphParams: missing={missing}, extra={extra}"
        )

    refs = scan_references(parsed, repo_root)
    by_class: dict[str, int] = {c: 0 for c in VALID_CLASSES}
    field_records: list[dict[str, Any]] = []
    for f in parsed:
        spec = FIELD_CLASSIFICATIONS[f.name]
        if spec.classification not in VALID_CLASSES:
            raise RuntimeError(f"Invalid classification for {f.name}: {spec.classification}")
        by_class[spec.classification] += 1
        r = refs[f.name]
        # Keep full file:line refs for RETIRE_DEAD and MERGE_DUPLICATE; concise top-3 refs for others
        compact_refs = r["refs"]
        if spec.classification not in ("RETIRE_DEAD", "MERGE_DUPLICATE"):
            compact_refs = {
                k: (v[:3] + ([f"...(+{len(v) - 3} files)"] if len(v) > 3 else []))
                for k, v in r["refs"].items()
                if v
            }
        else:
            compact_refs = {k: v for k, v in r["refs"].items() if v}
        field_records.append(
            {
                "name": f.name,
                "rust_type": f.rust_type,
                "wcsph_line": f.wcsph_line,
                "current_default": f.current_default,
                "classification": spec.classification,
                "proposed_default": spec.proposed_default,
                "origin": spec.origin,
                "rationale": spec.rationale,
                "migration_note": spec.migration_note,
                "file_counts": r["file_counts"],
                "occurrence_counts": r["counts"],
                "refs": compact_refs,
            }
        )

    return {
        "schema_version": "1.0",
        "authorship": "LLM-built (R26/A134), not expert-reviewed",
        "source_file": "crates/particlesimulation/src/wcsph.rs",
        "total_fields": len(parsed),
        "summary_by_classification": by_class,
        "fields": field_records,
    }


def render_audit_markdown(payload: dict[str, Any]) -> str:
    by_cls = payload["summary_by_classification"]
    fields = payload["fields"]
    lines: list[str] = [
        "# M1-123 — `WcsphParams` Complete Flag Audit & Draft Decision 0038 Table",
        "",
        "**Authorship & status:** LLM-built (R26/A134), not expert-reviewed. Offline preparation package (zero GPU, zero `crates/`/`kernels/` edits).",
        f"**Source audited:** `{payload['source_file']}` (`{payload['total_fields']}` fields, 100% covered and machine-checked by `python3 -I validation/runs/M1-123/audit_flags.py --check`).",
        "**Machine-readable record:** [flag_audit.json](flag_audit.json).",
        "",
        "---",
        "",
        "## 1. Classification Summary",
        "",
        "| Classification | Count | Meaning |",
        "| --- | ---: | --- |",
        f"| `CORE_PARAM` | {by_cls['CORE_PARAM']} | Fundamental physical/numerical/run parameters kept as normal config fields (with `cfl` and `guard_interval_steps` default updates). |",
        f"| `PROMOTE_DEFAULT` | {by_cls['PROMOTE_DEFAULT']} | Validated `cuda-floor-030` + `wall_map_pinch_relief` + `wall_map_sparse` + M1-118 foundation cures promoted to default. |",
        f"| `MERGE_DUPLICATE` | {by_cls['MERGE_DUPLICATE']} | Overlapping fast-path switches collapsed cleanly into the promoted default FP32/FP16 sparse path. |",
        f"| `KEEP_OPT_IN` | {by_cls['KEEP_OPT_IN']} | Still-needed opt-in, diagnostic (`M1-036/RULES.md` §4), or legacy fixture knobs. |",
        f"| `RETIRE_DEAD` | {by_cls['RETIRE_DEAD']} | Rejected, superseded, or dead opt-in flags accumulated across `M1-015`–`M1-122`. |",
        f"| **Total** | **{payload['total_fields']}** | **Net `WcsphParams` size after `M1-123`: `{payload['total_fields'] - by_cls['RETIRE_DEAD'] - by_cls['MERGE_DUPLICATE']}` fields (`-{by_cls['RETIRE_DEAD'] + by_cls['MERGE_DUPLICATE']}` removed/collapsed).** |",
        "",
        "---",
        "",
        "## 2. Draft Decision 0038 Promotion & Retirement Summary Table",
        "",
        "> [!NOTE]",
        "> Operator-owned Decision 0038 PR will be opened during `M1-123` execution (after `M1-035` R26/A133 closes and `M1-123` GPU verification passes). The table below is the exact pre-committed draft specification.",
        "",
        "### 2.1 Promoted Defaults (`PROMOTE_DEFAULT` + `CORE_PARAM` Default Updates)",
        "",
        "| Field | Line | Current Default | Proposed Default | Origin | Legacy Fixture / Opt-Out Note |",
        "| --- | ---: | --- | --- | --- | --- |",
    ]
    for f in fields:
        if f["classification"] == "PROMOTE_DEFAULT" or (
            f["classification"] == "CORE_PARAM" and f["current_default"] != f["proposed_default"]
        ):
            lines.append(
                f"| `{f['name']}` | L{f['wcsph_line']} | `{f['current_default']}` | `{f['proposed_default']}` | {f['origin']} | {f['migration_note'] or f['rationale']} |"
            )

    lines.extend(
        [
            "",
            "### 2.2 Collapsed Duplicate Fast-Path Switches (`MERGE_DUPLICATE`)",
            "",
            "| Field | Line | Current Default | Folded Into | `src`/`tests`/`kernels` Files |",
            "| --- | ---: | --- | --- | --- |",
        ]
    )
    for f in fields:
        if f["classification"] == "MERGE_DUPLICATE":
            fc = f["file_counts"]
            lines.append(
                f"| `{f['name']}` | L{f['wcsph_line']} | `{f['current_default']}` | {f['proposed_default']} | `{fc['src']}` / `{fc['tests']}` / `{fc['kernels']}` |"
            )

    lines.extend(
        [
            "",
            "### 2.3 Retired Dead / Superseded Flags (`RETIRE_DEAD`)",
            "",
            "| Field | Line | Origin | `src`/`tests`/`kernels`/`cases` Files | Exact Key References to Clean Up |",
            "| --- | ---: | --- | --- | --- |",
        ]
    )
    for f in fields:
        if f["classification"] == "RETIRE_DEAD":
            fc = f["file_counts"]
            key_refs: list[str] = []
            for b in ("src", "kernels", "cases", "tests"):
                key_refs.extend(f["refs"].get(b, [])[:3])
            ref_str = "; ".join(f"`{r}`" for r in key_refs[:5])
            if len(key_refs) > 5:
                ref_str += f" (+{len(key_refs) - 5} more in `flag_audit.json`)"
            lines.append(
                f"| `{f['name']}` | L{f['wcsph_line']} | {f['origin']} | `{fc['src']}` / `{fc['tests']}` / `{fc['kernels']}` / `{fc['cases']}` | {ref_str or 'see `flag_audit.json`'} |"
            )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 3. Complete 71-Field Inventory",
            "",
            "| # | Field | Type | Current Default | Class | Proposed Default | Files (`src`/`tst`/`cu`/`case`/`ss`/`run`) | Rationale |",
            "| ---: | --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for idx, f in enumerate(fields, 1):
        fc = f["file_counts"]
        cnt = f"{fc['src']}/{fc['tests']}/{fc['kernels']}/{fc['cases']}/{fc['small_set']}/{fc['active_runs']}"
        lines.append(
            f"| {idx} | `{f['name']}` | `{f['rust_type']}` | `{f['current_default']}` | `{f['classification']}` | `{f['proposed_default']}` | `{cnt}` | {f['rationale']} |"
        )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Precision Boundary Summary (Cross-Ref `ARCHITECTURE_PLAN.md`)",
            "",
            "- **FP64 (`double`) — Mandatory Canonical & Conservation Boundaries:** particle positions `(x, y, z)`, velocities `(vx, vy, vz)`, density `rho`, `MassLedger` accounting, rigid-body kinematics/poses (`RotatingBody`), wall-load/torque reductions (`BodyLoads`, `WallLoad`), guard impulse totals (`GuardTotals`), and `wall_map_guard` pushback (`ps_wall_map_guard_pushback_f64`).",
            "- **FP32 (`float`) — Validated Hot Compute & Working Arrays:** dyadic-cell packed working arrays (`pos_drho_s`, `vel_s`), fluid-fluid pair loops (`listless_slim.cu`, `listless.cu`), multi-body wall-map rates/sums/shift projection (`wall_map_fast.cu`), and fluid shift pair sums (`precision == Precision::F32`).",
            "- **FP16 (`__half` / `u16`) — Validated Storage Compression:** narrow-band block-sparse `4×4×4` wall-map node tables (`wall_map_fast_sparse_half.ptx`, `wall_map_sparse_half.ptx`) decoded to FP32 in registers before trilinear interpolation (`max |ΔS| <= 2.5e-4`, `0` ULP dense vs sparse).",
            "",
        ]
    )
    return "\n".join(lines)


def check_audit(
    audit_json_path: pathlib.Path = DEFAULT_AUDIT_JSON,
    wcsph_path: pathlib.Path = WCSPH_RS,
) -> tuple[bool, list[str], dict[str, int]]:
    """Verify `flag_audit.json` against live `crates/particlesimulation/src/wcsph.rs`."""
    errors: list[str] = []
    parsed = parse_wcsph_params(wcsph_path)
    parsed_by_name = {f.name: f for f in parsed}

    if not audit_json_path.is_file():
        return False, [f"Missing audit file: {audit_json_path}"], {}

    data = json.loads(audit_json_path.read_text(encoding="utf-8"))
    records = data.get("fields")
    if not isinstance(records, list):
        return False, ["flag_audit.json missing `fields` list"], {}

    seen: set[str] = set()
    by_class: dict[str, int] = {c: 0 for c in VALID_CLASSES}

    for rec in records:
        name = rec.get("name")
        if not isinstance(name, str):
            errors.append(f"Field record missing string `name`: {rec}")
            continue
        if name in seen:
            errors.append(f"Duplicate field in flag_audit.json: `{name}`")
            continue
        seen.add(name)
        if name not in parsed_by_name:
            errors.append(f"Stale field in flag_audit.json not found in WcsphParams: `{name}`")
            continue
        live = parsed_by_name[name]
        if rec.get("rust_type") != live.rust_type:
            errors.append(
                f"Stale rust_type for `{name}`: audit={rec.get('rust_type')!r}, live={live.rust_type!r}"
            )
        if rec.get("current_default") != live.current_default:
            errors.append(
                f"Stale current_default for `{name}`: audit={rec.get('current_default')!r}, live={live.current_default!r}"
            )
        if rec.get("wcsph_line") != live.wcsph_line:
            errors.append(
                f"Stale wcsph_line for `{name}`: audit={rec.get('wcsph_line')!r}, live={live.wcsph_line!r}"
            )
        cls = rec.get("classification")
        if cls not in VALID_CLASSES:
            errors.append(f"Invalid classification for `{name}`: {cls!r}")
        else:
            by_class[cls] += 1
        if not rec.get("rationale"):
            errors.append(f"Missing rationale for `{name}`")
        if not rec.get("proposed_default"):
            errors.append(f"Missing proposed_default for `{name}`")

    missing = sorted(set(parsed_by_name) - seen)
    for name in missing:
        errors.append(f"WcsphParams field missing from flag_audit.json: `{name}`")

    if data.get("total_fields") != len(parsed):
        errors.append(
            f"total_fields mismatch: audit={data.get('total_fields')}, live={len(parsed)}"
        )
    if data.get("summary_by_classification") != by_class:
        errors.append(
            f"summary_by_classification mismatch: audit={data.get('summary_by_classification')}, computed={by_class}"
        )

    return len(errors) == 0, errors, by_class


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="M1-123 WcsphParams flag audit tool.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true", help="Generate flag_audit.json and AUDIT.md")
    mode.add_argument("--check", action="store_true", help="Verify flag_audit.json against live wcsph.rs")
    ap.add_argument("--wcsph", type=pathlib.Path, default=WCSPH_RS, help="Path to wcsph.rs")
    ap.add_argument("--json", type=pathlib.Path, default=DEFAULT_AUDIT_JSON, help="Path to flag_audit.json")
    ap.add_argument("--md", type=pathlib.Path, default=DEFAULT_AUDIT_MD, help="Path to AUDIT.md")
    args = ap.parse_args(argv)

    if args.generate:
        payload = build_audit_payload(args.wcsph, REPO_ROOT)
        args.json.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
        args.md.write_text(render_audit_markdown(payload), encoding="utf-8")
        print(
            f"Generated {args.json.name} ({args.json.stat().st_size} B) and "
            f"{args.md.name} ({args.md.stat().st_size} B) for {payload['total_fields']} fields: "
            f"{payload['summary_by_classification']}"
        )
        return 0

    ok, errors, by_class = check_audit(args.json, args.wcsph)
    if not ok:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        return 1
    total = sum(by_class.values())
    print(f"OK: {total}/{total} WcsphParams fields audited and verified: {by_class}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
