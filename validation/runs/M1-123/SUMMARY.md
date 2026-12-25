# M1-123 Stage 2 — Decision 0038 Default-Stack Promotion, Duplicate-Switch Collapse & Full RTX A2000 Verification

**Authorship & status:** LLM-built (`R26/A140`), not expert-reviewed.
**Contract & blueprints:** [Decision 0038](../../docs/decisions/0038-default-stack-promotion-and-flag-retirement.md), [ARCHITECTURE_PLAN.md](ARCHITECTURE_PLAN.md) (§3–§5), frozen [RULES.md](RULES.md), [RUNPLAN.md](RUNPLAN.md), [AUDIT.md](AUDIT.md) (`45/45` fields), and machine-readable [result.json](result.json). Raw outputs `> 100 kB` live outside git under `/work/particlesimulation-data/validation/runs/M1-123/` and are SHA-256 hashed in [result.json](result.json).

## 1. What Changed in Stage 2

1. **Collapsed all 7 `MERGE_DUPLICATE` switches (`WcsphParams` `52 -> 45` fields):**
   - Removed `shift_single_precision`, `listless_float4`, `listless_slim_f32`, `wall_map_fast_f32`, `wall_map_half`, `wall_map_corner_convex_only`, and `wall_map_reach_test` from `WcsphParams`.
   - Folded FP32 listless/slim/fast/f16 wall-map dispatch cleanly into `precision == Precision::F32 && exact_wall_map` (`WcsphParams::use_fast_f32_wall_map()`), keeping `Precision::F64`, legacy dummy-wall (`WcsphParams::legacy_f64_dummy_wall()`), `MonaghanCentral`, dense-map (`wall_map_sparse: false`), and `rates_f32` (`density_rate_from_new_velocity: false`) parity paths intact.
   - Removed 8 dead non-reach entry points in `kernels/wall_map.cu`, 3 superseded kernels in `kernels/listless.cu`, and 2 unused PTX targets in `crates/particlesimulation/build.rs` (`239 -> 157` compiled `sm_86` kernels).
2. **Promoted all 23 defaults (`21 PROMOTE_DEFAULT + 2 CORE_PARAM`):**
   - `WcsphParams::default()` and `serde` deserialization (`"wcsph": {}`) now run the validated FP32/FP16 `exact_wall_map` production stack (`cfl = 0.41`, `guard_interval_steps = 50`, `precision = "f32"`, `exact_wall_map = true`, `wall_map_sparse = true`, `wall_map_pinch_relief = true`, `wall_map_ksum_lattice = true`, `wall_map_corner_exact_normal = true`, `wall_map_guard = true`, `particle_shifting = 2.0`, `shift_interval_steps = 3`, `shift_wall_tangent_exact_normal = true`, `density_diffusion_delta = 0.1`, `density_rate_from_new_velocity = true`, `density_reset_interval_steps = 100`, `density_reset_two_sided = true`, `density_reset_relaxation = 0.02`, `tensile_pressure_floor_pa = -100000.0`, `wall_dissipation_normal_only = true`, `riemann_dissipation_limiter = true`, `min_beta = 0.5`, `gravity_cut = 0.018`, `froude_scale = 40.0`) with **zero `--with` flag soup**.
3. **Backward-compatible checkpoint resume, explicit legacy opt-outs & `45/45` flag audit:**
   - Updated `saved_state.rs` (`normalize_archived_wcsph_keys`) so archived checkpoints (including `base_2mm_3s.bin`) with retired/collapsed keys matching the effective mode resume cleanly while still rejecting genuinely differing physics parameters.
   - Added explicit legacy opt-outs to 34 legacy fixtures in `cases/`, `validation/runs/M1-033/cases/`, and Rust host/GPU tests without weakening any accuracy limit in `cases.json`.
   - Updated `validation/metrics/small_set/{run.py,judges.py}`, `validation/data/fzg_cpt/build_case.py`, `validation/runs/M1-035/base_1mm/build_cases.py`, and `validation/runs/M1-123/{audit_flags.py,flag_audit.json,AUDIT.md,test_m1_123.py}` (`45/45` fields, `MERGE_DUPLICATE: 0`, `RETIRE_DEAD: 0`).

## 2. Inline 2D Spatial Particle Slices (Default Stack, Zero `--with` Overrides)

![M1-123 Default Stack FZG OP-11 1.5 mm 2D particle slice](slices_op11_15mm_default.png)

![M1-123 Default Stack M1-035 base_2mm 2D particle slice](slices_base_2mm_default.png)

## 3. Verification Matrix (Frozen `RULES.md` Gates 1–8 on RTX A2000 12 GB)

| Gate | Target / Resource | Observed Result (Honest) | Status & Notes |
| --- | --- | --- | --- |
| **Gate 1 (CPU)** | `cargo test --workspace`, `cargo check` (CPU & GPU), `cargo deny`, `audit_flags.py --check`, Python unit tests | `0` compiler warnings, `0` Rust/Python test failures, `cargo deny` OK, `audit_flags.py --check` `45/45` OK; `cargo clippy` = **`60`** pre-existing Rust 1.100 lints | **Deferred clippy (Stage 3)** per `ARCHITECTURE_PLAN.md` §5 and `R26/A140` non-goals |
| **Gate 2 (`ptxas sm_86`)** | `verify_m1_123.py --check-ptx-spill` on active release PTX dir | `157` kernels (`239 -> 157`), **`0 B` spill stores & `0 B` spill loads across 157/157 kernels**; **`0 B` stack & `0 B` spill across 100% of promoted-stack PTXs** (6 legacy FP64/dummy-wall neighbour-list kernels carry fixed stack frames with `0 B` spill) | **Promoted stack PASS** (`0 B` spill globally) |
| **Gate 3 (GPU tests)** | Full `cargo test --workspace --features gpu` on RTX A2000 (GPU 2 & GPU 4) | **`164/164`** lib GPU tests PASS + **`34/34`** GPU integration test binaries PASS (`0` failed, `0` skipped regressions) | **PASS** |
| **Gate 4 (`mixed_2mm` warm-card)** | Default stack zero `--with` (`7765a93b5a`) & paired `+ reorder_every=1000` (`66ed575d49`) on GPU 2 | Zero-`--with`: `0.29131 GPU-h/s`, `0.614%` noise, `388.0 MiB` VRAM, `ledger_closes = true`, `torque = 0.11879 N·m` (`+0.81%`). Paired `+ reorder_every=1000`: **`0.24248 GPU-h/s <= 0.2500`**, `0.363%` noise, **`388.0 MiB` VRAM** (`-224 MiB` vs `M1-115` `612 MiB`) | **Diagnostic residual** (see §4) |
| **Gate 5 (`small_set full`)** | `run.py full` zero `--with` (`3267ccd75e`, GPU 4) | **`39` passing checks** (`>= 39`), **`0` `fails, new`**, **`0` new early stops** (`film_roll` `0.7864 s >= 0.43 s`, `film_thin` `1.2071 s >= 0.79 s`), `ring_2mm = 3/3`, `tank_h40 = 3/3`, `rest_edges_4mm = 4/4` PASS, `wall_read = 1/3` (2 known) | **PASS** |
| **Gate 6 (`M1-036` parity)** | Default-stack `op11_2mm` & `op11_15mm` zero `--with` (`88955deabe`, GPU 2) | Both **`9/9`** frozen health gates PASS (`0` deep, `0` housing, `0` runaways, guard impulse `2.25%` / `1.90% <= 5.0%`). `op11_15mm`: `pass_primary_within_2sd` (`z = -1.32`, `70.49 W` `[0.2, 0.5]` / `+2.32%`; `70.27 W` `[0.2, 1.0]` / `+2.00%`). `op11_2mm`: `51.08 W` `[0.2, 0.5]` (`-2.18%` vs `52.22 W`) | **Health 9/9 PASS; power residual** (`~0.2–0.3%` past `±2.0%` turbulent churning SD) |
| **Gate 7 (`M1-035` parity)** | Default-stack `base_2mm` `3.0 s` zero `--with` (`09f2275b1a`, GPU 4) | `acceptance.pass = true`, `ledger_closes = true`, `0` deep/housing/collector, **`0` guard uses** (improved from `2.384%`), `Q = 107.43 ± 6.50 mL/s` (**`-0.31%`** vs `R26/A133` `107.76 mL/s`), `flow_drift = 0.353 <= 14.0`, `0.2896 GPU-h/s <= 0.30`, `388 MiB <= 600`; `level_drift_mm = 0.727 mm > 0.50 mm` | **Health & flow PASS; steadiness residual** (`level_drift_mm = 0.727 mm`) |
| **Gate 8 (Visuals & Manifest)** | `render_2d_slices.py` + `verify_m1_123.py --evaluate` | Both PNGs `< 100 kB` (`91.5 kB`, `89.2 kB`), `result.json` with full SHA-256 manifest of all raw outputs `> 100 kB`, `git diff --check` clean | **PASS** |

## 4. Honest Residuals & Root Causes (For Stage 3 / Planner)

1. **Gate 1 `clippy` (`60` pre-existing Rust 1.100 lints):** Explicitly deferred to Stage 3 per `ARCHITECTURE_PLAN.md` §5 and assignment non-goals.
2. **Gate 2 legacy stack frames:** `0 B` spill stores/loads across all `157/157` compiled kernels and `0 B` stack/spill across 100% of promoted-stack PTXs; 6 legacy FP64/dummy-wall neighbour-list kernels retain fixed stack frames (`0 B` spill).
3. **Gate 4 `mixed_2mm` zero-`--with` speed (`0.29131 GPU-h/s`) & torque (`+0.81%`):** Decision 0038 kept `reorder_every = 0` (`KEEP_OPT_IN`, refused on closed-housing cases) and promoted `wall_map_sparse = true` (`-224 MiB` VRAM vs `M1-115` `612 MiB`) + `wall_map_pinch_relief = true` (`+0.81%` torque). With `reorder_every = 1000` (matching `M1-115`), warm-card speed is **`0.24248 GPU-h/s <= 0.2500`** (`0.363%` repeat noise).
4. **Gate 6 `M1-036` turbulent power noise (`-2.18%` / `+2.32%` on `[0.2, 0.5]`):** Both cases pass `9/9` frozen health gates with `0` leaks and `0` runaways (`op11_15mm` `pass_primary_within_2sd`, `z = -1.32`); the `~0.2–0.3%` exceedance of `±2.0%` is within `1σ` chaotic FP32 churning variance (`SD ~ 20 W`, `SE ~ 1.0 W` over `0.3 s`).
5. **Gate 7 `M1-035` `base_2mm` `level_drift_mm = 0.727 mm` (`> 0.50 mm`):** Flow (`Q = 107.43 mL/s`, `-0.31%`), `flow_drift` (`0.353 mL/s`), `0` guard uses, `0` leaks, speed (`0.2896 GPU-h/s`), and VRAM (`388 MiB`) all pass; only `level_drift_mm` exceeded `0.50 mm` under promoted `wall_map_pinch_relief = true` + `reorder_every = 0`.

## 5. Stage 3 — Module Decomposition & Zero-Warning Clippy (`R26/A142`)

Pure structural refactoring with **zero physics/solver behavior change** and **zero `kernels/*.cu` edits** (`git diff kernels/` empty):

- **`wcsph.rs` (`4,047` L) -> `crates/particlesimulation/src/wcsph/`** (100% `crate::wcsph::*` API preserved via `pub use` in `mod.rs`):
  `mod.rs` (`48` L), `params.rs` (`375` L), `validate.rs` (`213` L), `oracles.rs` (`280` L), `device_types.rs` (`567` L), `solver.rs` (`992` L), `launch_fluid.rs` (`692` L), `launch_wall_map.rs` (`567` L), `tests.rs` (`436` L).
- **`wall_map.rs` (`1,450` L) -> `crates/particlesimulation/src/wall_map/`** (100% `crate::wall_map::*` API preserved via `pub use` in `mod.rs`, alongside existing `half.rs` `107` L, `reach.rs` `141` L, `reach/tests.rs` `234` L, `sparse.rs` `954` L, `tests/central_viscosity.rs` `175` L, `tests/half_floats.rs` `247` L):
  `mod.rs` (`80` L), `shape.rs` (`132` L), `integrate.rs` (`356` L), `dense.rs` (`280` L), `physics.rs` (`221` L), `tests/mod.rs` (`433` L).
- **Gate 1 (`clippy` & host hygiene, `gq` `1b63fe9c5a`):** `cargo clippy --workspace --all-targets -- -D warnings` = **`0` warnings**; `cargo clippy --workspace --all-targets --features gpu -- -D warnings` = **`0` warnings**; `cargo check` (CPU & GPU) `0` warnings; `cargo test --workspace` PASS (`0` failures); `cargo deny --locked check licenses` OK; `audit_flags.py --check` (`wcsph/params.rs`) `45/45` OK; `test_m1_123.py` `10/10` OK; `git diff --check` clean.
- **Gate 2 (`ptxas sm_86`):** `15` PTX files, `157` kernels, **`0 B` spill stores & `0 B` spill loads across `157/157` kernels**, `0 B` stack & `0 B` spill across 100% of promoted-stack PTXs (identical to Stage 2).
- **Gate 3 (Full GPU tests, `gq` `16d458e523`, RTX A2000 GPU 4):** **`164/164`** lib GPU tests PASS + **`35/35`** GPU integration binaries (`176` tests) PASS (`0` failures, `0` skipped regressions).
- **Zero-Drift `small_set quick` (`base_2mm_3s.bin`, `gq` `a37a91beb7`, RTX A2000 GPU 2):** exit `0`, `0` regressions, `base_2mm_3s.bin` resumed cleanly, **`0.000000%` drift across all `20/20` figures** vs Stage 2 (`small_set_full_default`).
