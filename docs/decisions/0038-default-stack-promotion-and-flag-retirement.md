# Decision 0038: Promote validated `0.226 GPU-h/s` solver stack to default, collapse duplicate switches, and retire dead `WcsphParams` flags (`M1-123`)

- **Date:** 2026-12-25
- **Status:** Proposed by R26 planner (supervised round 68; LLM-built, not expert-reviewed — awaiting operator merge; carrying on with `M1-123` execution under `no-halt-for-operator-rulings` and [Decision 0037](0037-downstream-plan-post-fzg.md))
- **Builds on:** [Decision 0011](0011-pooled-neighbour-lists-default.md), [Decision 0017](0017-exact-wall-map.md), [Decision 0033](0033-cost-of-a-trusted-second.md), [Decision 0035](0035-sub-dp-multibody-pinch-relief.md), [Decision 0036](0036-burn-down-mode.md), [Decision 0037](0037-downstream-plan-post-fzg.md)
- **Backlog item & audit basis:** [M1-123](../../backlog/items/M1-123.md), [AUDIT.md](../../validation/runs/M1-123/AUDIT.md) (`flag_audit.json`), [ARCHITECTURE_PLAN.md](../../validation/runs/M1-123/ARCHITECTURE_PLAN.md), frozen [RULES.md](../../validation/runs/M1-123/RULES.md)

## Context

Across `M1-015`–`M1-122`, `WcsphParams` accumulated `71` configuration fields as experimental and production solver improvements were added behind opt-in flags. Every production validation run (`M1-115`, `M1-116`, `M1-122`, `M1-036`, `M1-035`) now runs the same validated fast stack (`cuda-floor-030` + `wall_map_pinch_relief` + `wall_map_sparse`), while `WcsphParams::default()` still points to the legacy `~11.65 GPU-h/s` FP64 dummy-wall configuration and `19` rejected or superseded opt-in flags plus `11` dead stack-frame CUDA kernels remain compiled into the solver.

Per [Decision 0037](0037-downstream-plan-post-fzg.md) (Phase B item #1, `M1-123`) and `AGENTS.md` ("No silent design changes" and "Flags have a lifecycle"), this decision records the exact default-stack promotion, duplicate-switch collapse, dead-flag retirement, and precision boundary contract.

## Validation Basis

All promoted options have completed their removal/promotion conditions on RTX A2000 12 GB:

1. **Speed & small-case foundation (`M1-115` `cuda-floor-sprint-030`, PR #387 `42423b4`):** `0.22601 GPU-h/s` on warm-card `mixed_2mm` (`~51.5×` faster than legacy default, `24.7%` below Decision 0033's `<= 0.300` stretch target), `612 MiB` peak VRAM, `0.00000%` torque drift, and `39` passing `validation/metrics/small_set/run.py full` checks (`0` new fails, `0` new early stops, `ring_2mm 3/3`, `tank_h40 3/3`, `rest_edges_4mm` PASS).
2. **Block-sparse exact wall maps (`M1-116` Phase 1, PR #425 `96de2c2`):** `4×4×4` block-sparse `wall_map_sparse` achieves `0 ULP` parity with dense wall maps on `cuda-floor-030`, `2.42×–9.15×` memory compression, and `0 B` CUDA register spill across `70/70` `sm_86` kernels, unblocking `1.0 mm` housings within `12 GB` VRAM.
3. **Sub-`dp` multi-body contacts (`M1-121`/`M1-122`/`M1-036`, PR #404, PR #411, PR #415, PR #420, PR #423; [Decision 0035](0035-sub-dp-multibody-pinch-relief.md)):** `wall_map_pinch_relief` has `0 ULP` effect on single walls `>= 0.45 dp` and passes `9/9` frozen `M1-036/RULES.md` health gates across `OP-03`, `OP-10`, `OP-11`, and `OP-12` (`2.0/1.5/1.0 mm`), including primary `op11_1mm` (`58.99 W`, `pass_primary_within_2sd`, `z = -1.86`).
4. **Splash-collector 3-spacing study (`M1-035`, PR #432, PR #437 `0992ec7`):** `base_2mm` (`107.76 ± 5.81 mL/s`, `0.2487 GPU-h/s`, `388 MiB`) and `base_1mm` (`2.76 M` fluid particles, `1,988 MiB` VRAM, `0` housing leaks, `0.0051%` guard impulse) pass all health and `1–3 s` steadiness gates.

## Decision

Reduce `WcsphParams` from **`71`** fields to **`45`** fields (`-26` removed/collapsed) in two bounded implementation stages (`M1-123` Stage 1 & Stage 2), followed by structural module decomposition (`Stage 3`):

### 1. Retire `19` Dead / Superseded Flags (`RETIRE_DEAD`, Stage 1)

Remove the following rejected or superseded fields along with their dead host code, dead CUDA kernels (`11/17` stack-frame PTX kernels), and dedicated dead tests:

- `riemann_dissipation_low_mach_cut` (superseded by zero-gravity-safe `riemann_dissipation_gravity_cut` + `riemann_dissipation_froude_scale`)
- `no_shift_at_walls`, `shift_tangent_at_walls`, `shift_wall_tangent_symmetric` (superseded by `shift_wall_tangent_exact_normal`)
- `wall_density_prescribed_velocity`, `wall_density_ghost_within_spacings`, `wall_density_ghost_ramp_spacings`, `wall_density_ghost_impact_mach` (rejected `M1-047`/`M1-055`/`M1-118` wall-continuity velocity experiments)
- `density_reset_two_sided_below_ksum` (rejected `M1-118` threshold experiment)
- `no_suction_below_kernel_sum` (superseded by `tensile_pressure_floor_pa` + `density_reset_two_sided` + `wall_map_pinch_relief`)
- `wall_barrier_spacings`, `wall_barrier_stiffness`, `wall_barrier_exponent`, `wall_barrier_damping` (rejected `M1-118` `B3_B1` barrier; superseded by `M1-122` steric contact barrier inside `wall_map_pinch_relief`)
- `wall_no_penetration` (superseded by `wall_map_guard`)
- `wall_map_inward_damping` (rejected `M1-099` experiment)
- `scheme_profile` (completed `M1-074` DualSPHysics-like comparison profile; also removes `SchemeProfile`, `WallVelocity::MirrorPoint`, `WallPressure::MirrorPoint`, and `ps_wall_mirror_point*` / `*_profile*` kernels)
- `tension_control` (rejected `M1-078` non-conservative delta-plus tension switch and `tests/tension_control.rs`)
- `density_follows_shift` (rejected `M1-083` experiment; incompatible with `shift_interval_steps > 1` and FP32 listless path)

**Checkpoint backward compatibility:** `saved_state.rs` preserves clean loading/resuming of archived `.bin` checkpoints (such as `base_2mm_3s.bin`) whose historical JSON headers include retired fields strictly at their retired default-off values (`false` / `0.0` / `"none"` / `null`), while continuing to reject any genuinely mismatched active physics parameter.

### 2. Collapse `7` Duplicate Fast-Path Switches (`MERGE_DUPLICATE`, Stage 2)

Fold overlapping fast-path booleans into the single promoted FP32/FP16 `exact_wall_map` execution path:

| Collapsed Switch | Folded Into |
| --- | --- |
| `shift_single_precision` | `precision == Precision::F32` (FP32 pair sums with FP64 cap & surface test) |
| `listless_float4` | Default FP32 `exact_wall_map` path |
| `listless_slim_f32` | Default FP32 `exact_wall_map` path (`kernels/listless_slim.cu`, `0 B` spill) |
| `wall_map_fast_f32` | Default FP32 `exact_wall_map` path (`kernels/wall_map_fast.cu`, multi-body FP32) |
| `wall_map_half` | Default FP32 `exact_wall_map` path (IEEE f16 storage decoded to FP32 in registers) |
| `wall_map_corner_convex_only` | Always-on inside `wall_map_corner_exact_normal` |
| `wall_map_reach_test` | Always-on inside `exact_wall_map` (`0 ULP` bit-identical block-reach skip) |

### 3. Promote `23` Defaults (`21` `PROMOTE_DEFAULT` + `2` `CORE_PARAM` Updates, Stage 2)

Update `WcsphParams::default()` to the validated production stack so new cases require zero opt-in flag soup:

| Field | Previous Default | New Default | Origin |
| --- | --- | --- | --- |
| `cfl` | `0.25` | `0.41` | `M1-115` |
| `guard_interval_steps` | `1` | `50` | `M1-115` |
| `precision` | `Precision::F64` | `Precision::F32` | `M1-115` |
| `riemann_dissipation_limiter` | `false` | `true` | `M1-001` / `M1-109` |
| `riemann_dissipation_min_beta` | `0.0` | `0.5` | `M1-118` / `M1-115` |
| `riemann_dissipation_gravity_cut` | `0.0` | `0.018` | `M1-118` / `M1-115` |
| `riemann_dissipation_froude_scale` | `0.0` | `40.0` | `M1-118` / `M1-115` |
| `density_diffusion_delta` | `0.0` | `0.1` | `M1-012` / `M1-109` |
| `particle_shifting` | `0.0` | `2.0` | `M1-015` / `M1-109` |
| `shift_interval_steps` | `1` | `3` | `M1-115` |
| `shift_wall_tangent_exact_normal` | `false` | `true` | `M1-103` |
| `tensile_pressure_floor_pa` | `None` | `Some(-100_000.0)` | `M1-017` / `M1-035` |
| `density_rate_from_new_velocity` | `false` | `true` | `M1-060` |
| `density_reset_interval_steps` | `0` | `100` | `M1-108` / `M1-109` |
| `density_reset_two_sided` | `false` | `true` | `M1-096` |
| `density_reset_relaxation` | `1.0` | `0.02` | `M1-108` / `M1-109` |
| `wall_dissipation_normal_only` | `false` | `true` | `M1-056` |
| `exact_wall_map` | `false` | `true` | `M1-080` / Decision 0017 |
| `wall_map_guard` | `false` | `true` | `M1-087` |
| `wall_map_sparse` | `false` | `true` | `M1-116` Phase 1 |
| `wall_map_ksum_lattice` | `false` | `true` | `M1-103` |
| `wall_map_corner_exact_normal` | `false` | `true` | `M1-106` / `M1-118` |
| `wall_map_pinch_relief` | `false` | `true` | `M1-121` / `M1-122` / Decision 0035 |

### 4. Retain Explicit Opt-Ins & Legacy Opt-Outs (`7` `KEEP_OPT_IN` + `15` Unchanged `CORE_PARAM`)

Retain explicit opt-out/ablation controls without silent fallbacks:

- `precision: "f64"` for FP64 reference/parity tests and legacy dummy-wall fixtures.
- `exact_wall_map: false` (plus `wall_velocity`, `wall_pressure`, `wall_acceleration_pressure`, `neighbour_pool_entries`) for legacy dummy-wall and `tank_drain` regression fixtures.
- `wall_map_sparse: false` for dense-vs-sparse parity checks; `wall_map_pinch_relief: false` for single-wall parity checks.
- `viscosity_form: "monaghan_central"` and `wall_pressure_non_negative: true` (required by `M1-036/RULES.md` §4 diagnostics and `ring_2mm`).
- `reorder_every` (opt-in periodic cell-order reorder for circulation-pool cases; refused on closed-housing cases).

Legacy regression fixtures in `cases/` and `tests/` that intentionally test FP64, dummy walls, unshifted motion, or zero density reset must declare those opt-outs explicitly in JSON/struct literals rather than relying on legacy defaults.

### 5. Explicit Precision Boundary Contract

Per [ARCHITECTURE_PLAN.md](../../validation/runs/M1-123/ARCHITECTURE_PLAN.md) §4:

- **FP64 (`f64`):** canonical particle state (`x, y, z, vx, vy, vz, rho`), `MassLedger` & emitter/drain counts, rigid-body kinematics & poses, wall loads/torques, guard impulses, and `wall_map_guard` pushback / 2-body wedge projection.
- **FP32 (`f32`):** dyadic-cell working arrays (`pos_drho_s`, `vel_s`), fluid-fluid pair loops (`listless_slim.cu`, `listless.cu`), multi-body wall-map rates/sums/shift projection (`wall_map_fast.cu`), and fluid shift pair sums.
- **FP16 (`__half` / `u16`):** narrow-band `4×4×4` sparse wall-map node tables decoded to FP32 in registers before trilinear interpolation (`max |ΔS| <= 2.5e-4`, `0 ULP` dense-vs-sparse parity).

## Verification Gate & Reversibility

Promotion takes effect on `main` only after passing all 8 pre-committed gates in frozen [validation/runs/M1-123/RULES.md](../../validation/runs/M1-123/RULES.md) on RTX A2000 12 GB (`cargo test --workspace`, `cargo clippy --workspace --all-targets -- -D warnings`, `cargo deny`, `0 B` `sm_86` spill across all active PTX kernels, full GPU test suite, `mixed_2mm <= 0.2500 GPU-h/s`, `small_set/run.py full >= 39` passing checks with `0` new fails/stops, `M1-036` `op11_2mm`/`op11_15mm` `<= 2%` parity & `9/9` health gates, and `M1-035` `base_2mm` `3.0 s` parity). Every promoted default retains explicit opt-out knobs (`precision: "f64"`, `exact_wall_map: false`, `wall_map_sparse: false`, `wall_map_pinch_relief: false`) so no reference or regression path is lost.
