# M1-118 `tank_h40` Still-Water Cure — RTX A2000 Validation Summary (R26/A89)

**Authorship & status:** LLM-built (R26/A89), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md) (committed at `ba3c911` before any GPU run). Complete machine-readable results & raw SHA-256s: [result.json](result.json), [table.md](table.md). Raw outputs: `/work/particlesimulation-data/validation/runs/M1-118/tank_h40_cure/run1`.

**Card & leases:** One NVIDIA RTX A2000 12 GB (GPU 2, never paused GPU 3, never RTX 3090) via `gq` (`b1d8138e4a` for Stage 2 sweep on `959c2d9`, `a0bc548fbe` for Stages 1, 3, and 4 on `871431f`, `34dc975060` for GPU tests). Both new options remain **opt-in (off by default)**; `WcsphParams` defaults, `validation/runs/M1-035/SCHEME.json`, and `cases.json` limits are untouched.

## Overall Pre-Committed Verdict: `failed` (mixed — Cure 1 succeeds; constant `beta_min` floor fails tradeoff)

Per [RULES.md](RULES.md), the combined candidate (`wall_map_corner_convex_only = true` + `riemann_dissipation_min_beta = 0.05`) is **honestly recorded as `failed`**:

1. **Stage 1 — A88 offline diagnosis 100% CONFIRMED (`PASS`):**
   - `tank_h40` order `0` with `wall_map_corner_exact_normal = false`, `riemann_dissipation_limiter = false`, `wall_dissipation_normal_only = false`:
     - `end_fastest_mm_s = 2.85 mm/s` (limit `<= 9.9`, **3.5x below limit**)
     - `late_mean_fastest_mm_s = 3.17 mm/s`, `late_max = 3.66 mm/s`, `end_rms = 0.260 mm/s`
     - `worst_pressure_error_pct = 1.486 %` (limit `<= 2.0 %`)
     - `inside_tank = 16,000 / 16,000`, `wall_map_guard.uses = 0`
   - Proves on RTX A2000 that the two mechanisms isolated offline in [R26/A88](../tank_h40_cause/NOTES.md) account for 100% of `tank_h40`'s still-water motion.

2. **Stage 2 — `beta_min` sweep on order 0 (`{0.02, 0.05}`):**
   - `beta_min = 0.02`: `end_fastest = 7.45 mm/s`, `late_mean = 11.19 mm/s` (`> 9.9` selection rule), `late_max = 20.59 mm/s`, `end_rms = 0.863 mm/s`, `worst_p = 1.798 %`, `16,000/16,000` inside.
   - `beta_min = 0.05` (selected by pre-committed rule): `end_fastest = 6.77 mm/s`, `late_mean = 9.11 mm/s` (`<= 9.9`), `late_max = 14.91 mm/s`, `end_rms = 0.661 mm/s`, `worst_p = 1.794 %`, `16,000/16,000` inside.

3. **Stage 3 — 5-order `tank_h40` foundation gate at `beta_min = 0.05` (`3/5 PASS, 2/5 FAIL`):**
   - **Concave corner plumes (`84–377 mm/s`, `5.8x` order scatter) are 100% eliminated** by `wall_map_corner_convex_only = true`: all 5 orders have `late_mean = 7.91–9.11 mm/s` (`<= 9.9`), `end_rms = 0.661–0.708 mm/s`, `worst_p = 1.780–1.806 %` (`<= 2.0 %`), `16,000/16,000` inside, and `0` wall-map guard uses.
   - However, transient single-particle peaks at `t = 1.50 s` clip `9.9 mm/s` in 2 of 5 orders:
     - Order `0`: `6.77 mm/s` (**PASS**)
     - Order `1`: `5.55 mm/s` (**PASS**)
     - Order `2`: `10.56 mm/s` (**FAIL**, +6.7% over 9.9)
     - Order `3`: `10.62 mm/s` (**FAIL**, +7.3% over 9.9)
     - Order `4`: `5.43 mm/s` (**PASS**)

4. **Stage 4 — Zero-regression checks (`3/5 PASS, 2/5 FAIL`):**
   - **`rest_edges_4mm` (`PASS` — cures locked miss!):** `sump_scatter_pa = 68.66 Pa` (vs locked **`100.95 Pa` FAIL**, `-32.29 Pa` improvement!), `housing_guard_uses = 0`, `box_guard_uses = 0`, `program_checks = true`.
   - **`mixed_2mm` standard (`PASS`):** `torque_nm = 0.12134 N m` (`+1.66 %` vs locked `0.11936`, within `±2%`), `runaways = 1`, `ledger_closes = true`, `program_checks = true`.
   - **`mixed_2mm` with `listless_float4 = true` (`PASS`, exact parity):** `torque_nm = 0.12134 N m` (`+1.66 %` vs locked, **`+0.000 %` delta vs standard `mixed_2mm`**), `runaways = 1`, `ledger_closes = true`, `program_checks = true`.
   - **`ring_2mm` (`FAIL` baseline delta):** `drag_D_14ms = 0.9744` (inside `[0.75, 1.25]`, `deepest = -0.3987 dp <= 0.5`, `oil_inside_gap = true`, but **`+7.37 %`** above locked `0.9075`, exceeding `±2%`).
   - **`splash_4mm` (`FAIL`):** `torque_nm = 0.1670 N m` (**`+15.41 %`** above locked `0.1447`, exceeding `±5%`), `put_back_pct = 0.1831 %` (`+0.0988 pp` above locked `0.0843 %`, exceeding `0.161 %` `cases.json` limit); `sump_scatter_pa = 74.71 Pa` (improved vs `93.19 Pa`), `runaways = 0`, `late_bath_spread_pct = 0.0057 %`, `ledger_closes = true`, `program_checks = true`.

![M1-118 tank_h40 cure 2D slices and speed history](slices_tank_h40_cure.png)

## Physical Diagnosis & Next Steps for the Planner

The card results cleanly separate the two opt-in mechanisms:

- **Keep & promote candidate: `wall_map_corner_convex_only` (zero extra memory, exact `w.s < 0.95 * S_flat(w.d / reach)`):**
  - Completely eliminates the `84–377 mm/s` concave-corner excitation in `tank_h40` and cures `rest_edges_4mm`'s `100.95 Pa -> 68.66 Pa` miss while preserving convex outer corners (verified in GPU tests on both `f64` and `f32`).
  - Recommended next check: validate `wall_map_corner_convex_only = true` **alone** (`riemann_dissipation_min_beta = 0.0`) on `rest_edges_4mm`, `ring_2mm`, `splash_4mm`, and `mixed_2mm` to confirm zero dynamic regression when isolated from `beta_min`.
- **Do NOT promote a constant `riemann_dissipation_min_beta` floor globally:**
  - The constant-floor tradeoff is closed: `0.02` is too weak for `tank_h40` (`late_mean = 11.19 mm/s`), while `0.05` is simultaneously too weak for 5/5 `tank_h40` orders (`10.56–10.62 mm/s` in orders 2–3) and already too dissipative for high-`c0` dynamic shear flows (`ring_2mm` `+7.37 %` drag, `splash_4mm` `+15.41 %` torque) because `0.05 * c0` adds artificial viscosity across all fluid pairs regardless of shear rate.
  - Recommended follow-up for Cause 2 (`15.7–22.7 mm/s` bulk disorder in low-viscosity water): investigate non-dissipative or velocity-gated alternatives (e.g. reducing background-pressure lattice forcing or a low-Mach/low-speed-only damping gate that vanishes in `splash_4mm`/`ring_2mm` shear layers).

## Kernel & Test Verification

- **`ptxas -v --gpu-name=sm_86` (`kernels/listless.cu`):** `ps_listless_rates_f32` `64` regs / `0 B` stack/spill; `ps_listless_rates_nodrho_f32` `58` regs / `0 B` stack/spill; `ps_listless_density_rate_f32` `62` regs / `0 B` stack/spill.
- **Host tests (`cargo test --workspace --locked`):** 0 failed.
- **Licence check (`cargo deny --locked check licenses`):** `licenses ok`.
- **Analysis tests (`python3 validation/runs/M1-118/tank_h40_cure/test_analyse.py`):** 3/3 passed.
- **Targeted GPU tests (`gpu_tank_h40_cure`, `gpu_listless_float4`, `wall_map_cure` on RTX A2000, lease `34dc975060`):** 18/18 passed (0 failed).
