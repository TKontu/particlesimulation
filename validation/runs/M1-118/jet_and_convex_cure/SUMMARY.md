# M1-118 Foundation: `wall_map_corner_convex_only` Isolation & `jet_032` Hybrid Cure — RTX A2000 Validation Summary (R26/A92)

**Authorship & status:** LLM-built (R26/A92), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md) (committed at `38eba43` before any GPU run). Complete machine-readable results and raw SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs (`> 100 kB`) live outside git at `/work/particlesimulation-data/validation/runs/M1-118/jet_and_convex_cure/run1`.

**Card & leases:** One NVIDIA RTX A2000 12 GB (GPU 2; paused GPU 3 and RTX 3090s never touched) via `gq` (`2c4be2fdce` for Stage A + Stage B1, `3306fb5b51` for Stage B2, `6d54ad5db8` and `e7d4581c51` for GPU tests). Both wired options (`wall_density_ghost_within_spacings` on `exact_wall_map`, and opt-in `density_reset_two_sided_below_ksum`) remain **off by default**; `WcsphParams` defaults, `validation/runs/M1-035/SCHEME.json`, and `cases.json` limits are untouched.

## Executive Verdict

- **Pre-committed `RULES.md` verdict:** **`failed`** (`stage_a = failed`, `stage_b = failed`; zero limits loosened).
- **Stage A (`wall_map_corner_convex_only = true` alone, `riemann_dissipation_min_beta = 0.0`):** **4/5 PASS, `rest_edges_4mm` FAIL (`108.80 Pa` vs `< 100 Pa`).**
  - Proves **`wall_map_corner_convex_only` alone has zero dynamic regression**: `ring_2mm` `drag_D_14ms = 0.9075` (`+0.00%`), `splash_4mm` passes all 9/9 checks (`torque = 0.1404 N m` `-2.97%`, `put_back_pct = 0.0675%` improved vs `0.0843%`, `sump_scatter = 95.67 Pa`, `runaways = 0`), `mixed_2mm` `0.11936 N m` (`+0.00%`) with `+0.0000%` `listless_float4` parity.
  - Isolates PR #337's `rest_edges_4mm` cure (`100.95 -> 68.66 Pa`) to `riemann_dissipation_min_beta = 0.05`, not `wall_map_corner_convex_only` alone (`108.80 Pa`, `0/0` guard uses).
- **Stage B (`wall_vdens = true` + `wall_density_ghost_within_spacings = 0.75 dp` + `density_reset_two_sided_below_ksum = 0.97`):** **5/8 regression cases PASS (`splash_4mm`, `rest_4mm`, `fall_4mm`, `mixed_2mm`, `mixed_2mm_listless`), `jet_032` & `ring_2mm` FAIL.**
  - **Cures PR #338's `splash_4mm` and `rest_4mm` regressions:** `splash_4mm` passes 9/9 checks (`torque = 0.1482 N m` `+2.42%` vs `+69.8%` in PR #338; `put_back = 0.0699%` vs `2.1922%`; `sump_scatter = 61.73 Pa` improved `-31.5 Pa`; guard uses cut **360x** from `201,646` to `560` with `0` housing and `0` collector-tank uses); `rest_4mm` passes with `0` housing guard uses (vs `25` in PR #338) and `sump_scatter = 30.63 Pa` (`2.26x` quieter than locked `69.26 Pa`).
  - **Preserves `fall_4mm` (`below_ksum = 0.97` works as designed):** `folded_excess_points = 1.562 pp < 3.0` (better than locked `1.63 pp`), `clumps = 0.000%`, `deepest = 0.0000 dp`.
  - **Passes `mixed_2mm` standard & `listless_float4` (`0.11785 N m`, `-1.27%` vs locked, `+0.0000%` listless parity).**
  - **Reveals a fundamental `wall_vnear` tradeoff on `jet_032`:** `wall_vnear = 0.75 dp` cuts `jet_032` guard uses **70x** (`927,847 -> 13,203`, `0` behind plate, `0.000%` clumps; `listless_float4` parity `0.213%`), but because `jet_032`'s first layer sits at `d ~ 0.5 dp`, re-enabling `2 * rho * into` inside `0.50–0.75 dp` partially re-opens the stagnation wall gap (`signed: 0.9997 -> 1.0848` at `0.50 dp` -> `1.1557` at `0.75 dp`; `clamped: 1.2184` / `1.2911`), pushing first-layer `ksum` back below `0.97` and re-exciting the `293.34 Hz` sawtooth (`std_t = 0.43–0.46`). `ring_2mm` stays inside `[0.75, 1.25]` (`0.8680`) but shifts `-4.35%` vs locked `0.9075` (beyond `±2%`).

![M1-118 jet_and_convex_cure 2D particle slices and jet plate force time series](slices_jet_and_convex_cure.png)

## 1. Track 1 — Offline Diagnosis of PR #338 Archived Raw Runs

Computed offline from `/work/particlesimulation-data/validation/runs/M1-118/jet_vdens_check/run1/{jet_vdens_locked,splash_4mm,fall_4mm}` (zero GPU):

- **(1a) Why `ps_density_reset_two_sided@100` still kicked `jet_vdens_locked` outer wings negative:**
  - At `state_0250` (`t = 0.25 s`, `dp = 5 mm`, `h = 7.5 mm`, `c0 = 50 m/s`, `sigma0 = 1.003141`), **100.0%** of near-plate particles (`d < 4 dp`) sit outside the Marrone `2h` free-surface band (`in_band = 0.0%`), and **93.0–94.1%** of wing particles (`0.15 <= |y - y_axis| < 0.40 m`) have a normal disordered-lattice kernel-sum deficit `ksum in [0.9789, 0.996]` (`min = 0.9718`, `p10 = 0.9850`, `p50 = 0.9906`, **`0.00% < 0.97`**).
  - With `rho0 * c0^2 = 2.49 MPa` and `relaxation = 0.02`, a `-1%` deficit (`ksum = 0.990`) injects a `-500 Pa` (`mean -531 Pa` in the wing) kick every 100 steps (`293.34 Hz`).
  - By contrast, genuine folded surface oil in `fall_4mm` has **`84.4%` (`t = 0.22 s`) to `99.5%` (`t = 0.50 s`)** of interior particles at `ksum < 0.97` (`median 0.922–0.932`), motivating opt-in `wcsph.density_reset_two_sided_below_ksum = 0.97`.
- **(1b) Where PR #338's guard events occurred:**
  - `jet_vdens_locked`: `478` particles compressed into `d/dp < 0.25` (`57.3%` moving into the plate), `288` in `[0.25, 0.50)` (`66.0%` into plate), driving `927,847` guard uses (`98.8/step`).
  - `splash_4mm`: `28` particles at `d/dp < 0` in `frame_4.csv` (`96.4%` on the spinning disk rim, median speed `4.38 m/s`) and `572` particles in `[0.0, 0.50)` (`56.5%` rim in `[0, 0.25)`), driving `188,508` disk guard uses.

## 2. Stage A — `wall_map_corner_convex_only = true` Alone (`beta_min = 0.0`)

| Case | Key metrics | Locked baseline | Verdict |
| --- | --- | --- | --- |
| `rest_edges_4mm` | `sump_scatter = 108.80 Pa`, `guard = 0/0` | `100.95 Pa` (FAIL) | **FAIL** |
| `ring_2mm` | `drag_D_14ms = 0.9075` (`+0.00%`), `deepest = -0.3215 dp` | `0.9075` | **PASS** |
| `splash_4mm` | `torque = 0.1404 N m` (`-2.97%`), `put_back = 0.0675%` (`-0.0168 pp`), `scatter = 95.67 Pa`, `guard = 671` | `0.1447 N m`, `0.0843%` | **PASS** |
| `mixed_2mm` | `torque = 0.11936 N m` (`+0.00%`), `runaways = 1` | `0.11936 N m` | **PASS** |
| `mixed_2mm` (`listless_float4`) | `torque = 0.11936 N m` (`+0.00%` base, `+0.0000%` parity), `runaways = 1` | `0.11936 N m` | **PASS** |

## 3. Stage B — `jet_032` Hybrid Cure Sweep & Full Regression (`below_ksum = 0.97`)

### Stage B1 Sweep (`wall_density_ghost_within_spacings` in `{0.50, 0.75}` dp)

| `wall_vnear` [dp] | `jet_032` Clamped | `jet_032` Signed | `std_t` | `jet` Guard | `splash` Torque [N m] | `splash` Put-back [%] | `splash` Guard | Sweep status |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `0.50` | `1.2184` | `1.0848` | `0.4299` | `35,921` | `0.1773 (+22.5%)` | `0.1397 (+0.055 pp)` | `2,149` | FAIL |
| `0.75` (selected) | `1.2911` | `1.1557` | `0.4607` | `13,203` | **`0.1482 (+2.4%)`** | **`0.0699 (-0.014 pp)`** | **`560`** | FAIL (`splash` 9/9 PASS) |

### Stage B2 Full Regression & Parity at Selected `wall_vnear = 0.75` dp

| Case | Key metrics | Limit / baseline | Verdict |
| --- | --- | --- | --- |
| `jet_032` (`listless_float4`) | `clamped = 1.2884`, `signed = 1.1551`, `clumps = 0.000%`, `behind = 0`, `guard = 16,389`, `parity = 0.213%` (`80 s` vs `207 s`) | `[0.95, 1.05]`, `±1%` parity | **FAIL** |
| `rest_4mm` | `sump_scatter = 30.63 Pa`, `housing_guard = 0` | `< 100 Pa`, `<= 0` guard | **PASS** |
| `ring_2mm` | `drag_D_14ms = 0.8680` (`-4.35%`), `deepest = -0.1101 dp` | `[0.75, 1.25]`, `±2%` | **FAIL** |
| `fall_4mm` | `folded_excess = 1.562 pp`, `clumps = 0.000%`, `deepest = 0.0000 dp` | `< 3.0 pp`, `< 5%`, `<= 0.5 dp` | **PASS** |
| `mixed_2mm` | `torque = 0.11785 N m` (`-1.27%`), `runaways = 1` | `±2%` of `0.11936`, `<= 1` | **PASS** |
| `mixed_2mm` (`listless_float4`) | `torque = 0.11785 N m` (`-1.27%` base, `+0.0000%` parity), `runaways = 1` | `±2%` base, `±0.5%` parity | **PASS** |
| `dam_5mm` (diagnostic) | `front = 1.7760`, `peak = 362.59 mb`, `later = 1.9987`, `imp88 = 8.3449 mb s`, `guard = 879` | locked: `1.7871 / 360.39 / 1.8887 / 8.1380` | Diagnostic |

## 4. Physical Diagnosis & Next Steps for the Planner

1. **Promote candidate `wall_map_corner_convex_only` (safe for dynamic flows):** Confirmed zero dynamic regression across `ring_2mm`, `splash_4mm`, and `mixed_2mm` (including `listless_float4` exact parity), while eliminating concave-corner plumes in `tank_h40`. Keep `rest_edges_4mm` (`108.80 Pa`) coupled to the low-speed acoustic-damping investigation (`tank_h40` Cause 2).
2. **Keep `wall_density_ghost_within_spacings` on `exact_wall_map` and `density_reset_two_sided_below_ksum` opt-in (off by default):**
   - `density_reset_two_sided_below_ksum = 0.97` is verified safe on `fall_4mm` (`1.562 pp < 3.0`), `splash_4mm` (`late_bath_spread_pct < 0.5%`), and `mixed_2mm`, with exact `wcsph.cu`/`listless.cu` parity and `0 B` spill.
   - However, a step-function `wall_vnear` threshold in `[0.50, 0.75]` dp cannot simultaneously hold `jet_032`'s stagnation gap closed (`d ~ 0.5 dp`) and cushion `splash_4mm`'s `4 m/s` spinning disk rim (`0.75 dp` needed). Next solver-design options to explore: (a) a smooth or smaller-radius cushion (`wall_vnear < 0.35 dp`) or velocity-weighted wall density rate, or (b) revisiting wall-probe normalization (`phi_G`) when `wall_vdens = false` already delivers exact wall-map force (`F_p = 0.9970`) and momentum loss (`0.9995`), paired with a lower `below_ksum` deadband (`~0.85–0.90`) to silence the `293.34 Hz` wing sawtooth even when a `10–12%` wall gap is present.

## 5. Verification & Raw SHA-256

- **`ptxas` (`nvcc -cubin -arch=sm_86 -Xptxas=-v kernels/listless.cu`):** `0 B` stack/spill across all kernels; `ps_listless_rates_f32` `64` regs, `ps_listless_rates_nodrho_f32` `58` regs, `ps_listless_density_rate_f32` `62` regs, `ps_listless_density_reset_two_sided` `44` regs.
- **Host tests (`cargo test --workspace --locked`):** 0 failed.
- **Licence check (`cargo deny --locked check licenses`):** `licenses ok`.
- **Analysis unit tests (`python3 validation/runs/M1-118/jet_and_convex_cure/test_analyse.py`):** 3/3 passed.
- **Targeted GPU tests (`gpu_jet_vdens_hybrid`, `gpu_tank_h40_cure`, `gpu_listless_float4`, `gpu_wall_density`, `wall_map_cure`):** 25/25 passed (0 failed).
- **Raw outputs & SHA-256 manifest:** Full per-file SHA-256 digests (`program`, all 16 `*/record.json`, `*/record_probes.csv`, and `cases/*.json`) are recorded in [result.json](result.json) (`raw_sha256`).
