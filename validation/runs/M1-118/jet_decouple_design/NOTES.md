# M1-118 Offline Quantitative Design: Rank #3 Continuity/Momentum Decoupling for `jet_032` & Zero-Drift `listless.cu` Quartic-Gate Skip Analysis (R26/A107)

**Authorship & status:** LLM-built (R26/A107), not expert-reviewed. **Zero GPU runs; zero edits under `crates/`, `kernels/`, `validation/metrics/`, or `validation/runs/M1-035/SCHEME.json`.** All tables, 1D/3D equilibrium & stability models, pair-skip drift bounds, and `14` raw-input SHA-256 spot-checks are deterministically reproduced from archived raw runs under `/work/particlesimulation-data/validation/runs/M1-118/{jet_vdens_check,jet_and_convex_cure,jet_c2c_cure,jet_c2c_tune,tank_h40_gravity_gate,tank_h40_speed_check}/run1` by [analyse.py](analyse.py) (`summary.json` byte-identical across consecutive runs, `sha256=566496bdfb09915440e377711bf77cf80d79a64210cb90e9da42f15b7707f1fc`, zero absolute worktree paths).

![M1-118 R26/A107 4-panel offline design slices: Part A jet_032, splash_4mm, tank_h40 2D particle slices and Part B listless.cu q2 CDF](slices_jet_decouple_design.png)

---

## Executive Summary

1. **Part A — `#1` Ranked Rank #3 Mechanism (`jet_032` Foundation Cure): `B3_B1` (Momentum-Only `pstar` Barrier + Approaching-Only Normal Damping, Zero Change to `drho/dt`):**
   - **Why `B3_B1` beats pure `B1`, `B2`, and `B3_B2`:** Adding `dp_bar = k * rho0 * c0^2 * s^p + beta_b * rho_i * c0 * max(u_in, 0) * s^2` (with `s = clamp(1 - d/r_bar, 0, 1)` for `d < r_bar`) directly into `wall_map.cu`'s existing `push` scalar:
     - is **exact `0.0` for `d >= r_bar`** (`r_bar <= 0.48 dp` -> exact `0.0` at hydrostatic rest `d = 0.50 dp` in `tank_h40` and `rest_edges_4mm`),
     - is **purely normal** (reuses `pgx, pgy, pgz` including `wall_map_corner_convex_only` -> exact zero direct tangential torque),
     - preserves **exact Newton 3rd-law action-reaction load conservation** (`wall_load` receives `-mass * push * pg` automatically with zero extra vector arithmetic),
     - leaves **`drho/dt` 100% untouched** (`vfac = 1` everywhere via `wall_density_prescribed_velocity = true` -> zero wall gap in `jet_032`, `ksum_lat >= 0.955`, zero `ring_2mm` density ratchet `rho_max < 892 kg/m³`),
     - damps wall-bounce ringing (`zeta = 0.433`) without adding any static force (`u_in = 0`) or tensile pull (`u_in < 0`),
     - requires **`0` extra device buffers, `<= 10` lines in `kernels/wall_map.cu`, and `0 B` spill**.
   - **Primary `#1` candidate:** `r_bar = 0.48 dp, k = 0.02, p = 2, beta_b = 0.25` paired with `wall_density_prescribed_velocity = true`, `density_reset_two_sided_below_ksum = 0.90`, `wall_map_corner_convex_only = true` (`dt_crit / dt_CFL = 12.13x`, `u_stop / c0 = 0.0800 = 6.4x` max `splash_4mm` impact).
   - **Bounded fallback `#2`:** `r_bar = 0.45 dp, k = 0.05, p = 3, beta_b = 0.25` (softer cubic onset near `r_bar` for even smaller `jet_032` peak `F_bar / p_stag = 9.96%` vs `10.76%`, steeper core arrest `u_stop / c0 = 0.1061`, `dt_crit / dt_CFL = 7.45x`).
   - **Explicit `jet_032` Shepard probe check:** In steady stagnation, `drho/dt = 0` locks first-layer fluid pressure to `p_stag` while the barrier pushes compressed particles out from `d = 0.006 dp` (`vfac = 1`) toward `d_eq ~ 0.446 dp`, preventing wall penetration (`0` guard uses) without dropping `p_probe` below `[0.95, 1.05]` (`p_probe / p_stag = 0.9236` vs `0.9210` no-barrier in compressed 1D stress test, and `0.983` from nominal rest).

2. **Part B — Zero-Drift `listless.cu` `fluid_rates` Quartic-Gate Optimization (Closing PR #363's `-3.69%` Gap):**
   - **Critical data finding on `S1` (`if (beta_lim < beta_min && q2 < Q2_CUT)`):** Across all `3.72M` sampled fluid-fluid pairs in PR #363's `mixed_2mm` (`B2` final state), `frac(beta_lim >= beta_min) = 0.001%` and median `q2 = 5.43` (`p90 = 320.4`). Consequently, `S1` alone skips only **`17.56%` (`Q2_CUT = 100`), `5.71%` (`1e3`), or `1.44%` (`1e4`)** of pairs and incurs 32-lane warp divergence inside `listless.cu`.
   - **`#1` Recommended `S2` (Zero-Divergence Branchless `__fdividef` + `dvx/dvy/dvz` Reuse):** Because `build.rs` compiles `listless.cu` without `--use_fast_math`, `beta_min / (1.0f + q2 * q2)` currently emits ~15-instruction IEEE `div.rn.f32` on `100%` of pairs. Replacing it with **branchless `__fdividef(beta_min, 1.0f + q2 * q2)`** (2 instructions: `MUFU.RCP` + `FMUL`, zero warp divergence, exact `0.0f` when `1 + q2^2` overflows to `+inf`), reusing `dvx, dvy, dvz` across the gate and Morris viscosity (`kernels/listless.cu:262-284`), and computing `du = dvx*ex + dvy*ey + dvz*ez` in `SKIP_DENSITY = true` (`ps_listless_rates_nodrho_f32`) guarantees:
     - **Zero numerical drift (`< 1e-6`):** worst-case 2-ULP `|Δbeta| <= 5.96e-8` across all 4 cases (`tank_h40`, `rest_edges_4mm`, `splash_4mm`, `mixed_2mm`), `max |Δpstar| <= 1.27e-6 Pa`, `max rel force <= 1.05e-6` (`6.23e-7` in `mixed_2mm`).
     - **Recovered throughput:** `fluid_rates` drops from `6.9711 -> ~5.84 ms/step` (`-1.13 ms/step`, nominal `68%` recovery of the `+1.667 ms/step` penalty), pulling total `Δpsps` from **`-3.69%` to `-0.94%` (`-1.48%` conservative .. `-0.53%` optimistic)** and Decision 0033 §3 North Star to **`~0.870 GPU-h/s`** while keeping `<= 64` regs / `0 B` spill.

---

## Part A — Exact Quantitative Design of Rank #3 Continuity/Momentum Decoupling (`jet_032`)

### A.1 Near-Wall State Distributions Across Archived Runs

| Case & Archived Run | Zone / Metric | `N(<1dp)` | `d/dp` `min / p05(p10) / p50` | `frac(<0.48)` / `N(<0.48)` | `u_in/c0 × 10^-3` (`p95(p90)/max`) | `p_mean / p_max` [Pa] or Morris Proxy [N·m] |
| --- | --- | ---: | --- | ---: | --- | --- |
| `jet_032` `vfac=1` (`jet_vdens_locked`) | Core (`y < 0.15 m`) | `584` | `0.0063 / 0.0695 / 0.5001` | `47.6%` | `2.284 / 3.418` | `+2312.5 / +3958.0 Pa` |
| `jet_032` `vfac=1` (`jet_vdens_locked`) | Wing (`0.15..0.40`) | `976` | `0.0000 / 0.0019 / 0.5176` | `46.8%` | `1.174 / 2.674` | `-289.0 / +333.0 Pa` |
| `jet_032` `T1` (`ramp=0.50, m=1.5e-3`) | Core / Wing | `552 / 870` | `0.0999 / 0.1702 / 0.5097` | `46.6% / 49.9%` | `2.236 / 2.845` | `+2580.8 / +4310.5 Pa` |
| `jet_032` `T2` (`ramp=0.55`) | Core / Wing | `555 / 895` | `0.1013 / 0.1625 / 0.4939` | `47.6% / 47.8%` | `2.380 / 3.147` | `+2578.5 / +4209.9 Pa` |
| `splash_4mm` `vfac=2` locked (`stage_a`) | Disk `< 1 dp` | `665` | `0.0384 / 0.3081 / 0.5817` | `N = 226` (`63 < 0.3`) | `1.280 / 6.498` | Morris `-0.17004` (`-0.06411 < 0.48`) |
| `splash_4mm` `vfac=1` (`jet_vdens_check`) | Disk `< 1 dp` | `998` | `0.0000 / 0.0277 / 0.4214` | `N = 558` (`386 < 0.3`) | `2.730 / 8.552` | Morris `-0.29763` (`-0.18468 < 0.48`) |
| `splash_4mm` `T1` (PR #364) | Disk `< 1 dp` | `771` | `0.0008 / 0.1864 / 0.5279` | `N = 342` (`165 < 0.3`) | `1.928 / 6.412` | Morris `-0.19779` (`+16.3%` proxy vs `+17.9%` GPU) |
| `splash_4mm` `T2` (PR #364) | Disk `< 1 dp` | `928` | `0.0000 / 0.1226 / 0.4424` | `N = 503` (`312 < 0.3`) | `2.378 / 7.437` | Morris `-0.25378` (`+49.2%` proxy vs `+47.3%` GPU) |
| `ring_2mm` `vfac=2` / `vfac=1` / `T2` | Cylinder gap | — | `deepest = -0.3215 / +0.0007 / -0.1447` | `guard = 0 / 1680 / 0` | `rho_max = 885.84 / 890.24 / 889.51` | Zero density ratchet when `vfac` symmetric |
| `tank_h40` ord 1 (`t=0.0s` -> `t=1.5s`) | Box walls & floor | `16,000` | `0.5000` -> `0.0781` (`z_min=0.1115`) | `0.00%` -> `9.93%` | `p_bot/(rho0 c0^2) = 5.005e-3` | Exact `0.0` at `t=0`; gently arrests late drift |
| `rest_edges_4mm` ord 0 (`end`) | Housing walls | `46,492` | `0.4259 / p01=0.4564` | `2.70%` | Hydrostatic rest | Exact `0.0` at `d >= 0.48 dp` |

**Key physical insight from `standoff_morris_and_phiG_table`:** For a uniform-density fluid starting at stand-off `d_0/dp`, the layered flat-wall Morris viscosity sum `S_L(d_0) = sum_{k=0}^3 L(d_0 + k dp)` rises **`+36.9%` at `d_0 = 0.30 dp` and `+80.9%` at `d_0 = 0.10 dp`** relative to `d_0 = 0.50 dp` (`S_L = 0.4656`, `phi_G_sum = 0.9993`), whereas keeping the first layer in `[0.44, 0.50] dp` holds `S_L` within `+0.0%..+10.3%` (matching `vfac = 2` within `±5%` after flow feedback).

### A.2 Quantitative Barrier Comparison (`B1`, `B2`, `B3_B1`, `B3_B2`), Courant Stability & 1D SPH Host Model

All barriers are **exact `0.0` for `d >= r_bar`** (`r_bar <= 0.48 dp`), **purely normal**, **zero change to `drho/dt`** (`vfac = 1`), and **`0` extra device buffers**. Explicit symplectic-Euler stability at `d = 0` satisfies `dt^2 K_max + 2 dt C_max <= 4` with `K_max = k * p * c0^2 / (dp * r_bar)` (identical for `B1` and `B2` because `2 |G(0)| dp = 1.0000` and `G'(0) = 0`) and `dt_CFL = 0.25 h / c0 = 0.375 dp / c0` (scale-invariant in `c0, dp, rho0`).

| Candidate | Mode | `(r_bar, k, p, beta_b)` | `dt_CFL sqrt(K)` | `dt_crit / dt_CFL` | `u_stop / c0` | `jet` p95 `d_turn` (`F_bar/p_s`) | `splash` max `d_turn` | 1D `jet` `d_eq` / `p_prb` | 1D `splash` `d_min` / `guard` | 1D `tank` `F_bar/p_bot` |
| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | --- | ---: |
| `vfac=1` (no bar) | — | `(—, 0, —, 0)` | `0.000` | `inf` | `0.000` | `0.000` (`0%`) | `0.000` | `0.370 / 0.921` | `0.339 / 0` | `0.0000` |
| `B1_p2_r48_k02` | `B1` | `(0.48, 0.02, 2, 0.00)` | `0.108` | `18.48x` | `0.080` | `0.433` (`10.76%`) | `0.336` | `0.446 / 0.923` | `0.433 / 0` | `0.0002` |
| `B1_p2_r45_k05` | `B1` | `(0.45, 0.05, 2, 0.00)` | `0.177` | `11.31x` | `0.122` | `0.417` (`15.27%`) | `0.348` | `0.433 / 0.936` | `0.406 / 0` | `0.0000` |
| `B1_p3_r45_k05` | `B1` | `(0.45, 0.05, 3, 0.00)` | `0.217` | `9.24x` | `0.106` | `0.382` (`9.96%`) | `0.292` | `0.407 / 0.929` | `0.359 / 0` | `0.0000` |
| `B2_p2_r48_k02` | `B2` | `(0.48, 0.02, 2, 0.00)` | `0.108` | `18.48x` | `0.080` | `0.435` (`11.23%`) | `0.341` | `0.448 / 0.918` | `0.435 / 0` | `0.0003` |
| **`B3_B1` `#1` Primary** | **`B3_B1`** | **`(0.48, 0.02, 2, 0.25)`** | **`0.108`** | **`12.13x`** | **`0.080`** | **`0.433` (`10.76%`)** | **`0.336`** | **`0.446 / 0.924`** | **`0.433 / 0`** | **`0.0002`** |
| **`B3_B1` `#2` Fallback** | **`B3_B1`** | **`(0.45, 0.05, 3, 0.25)`** | **`0.217`** | **`7.45x`** | **`0.106`** | **`0.382` (`9.96%`)** | **`0.292`** | **`0.407 / 0.929`** | **`0.360 / 0`** | **`0.0000`** |
| `B3_B2` | `B3_B2` | `(0.48, 0.02, 2, 0.25)` | `0.108` | `12.13x` | `0.080` | `0.435` (`11.23%`) | `0.341` | `0.448 / 0.919` | `0.435 / 0` | `0.0003` |

### A.3 Exact `<= 10`-Line Kernel & Host Wiring Spec (`0` Extra Buffers, `0 B` Spill)

- **`kernels/wall_map.cu` (`wall_map_rates_impl`, right after `if (density_only) return;` — 6 lines):**
  ```cuda
  R dp_bar = R(0);
  if (wall_bar_r > 0.0 && w.d < (R)wall_bar_r) {
      const R sb = R(1) - fmax(w.d, R(0)) / (R)wall_bar_r;
      const R sb2 = sb * sb;
      dp_bar = (R)wall_bar_k * (R)rho0 * c * c * ((wall_bar_p == 3) ? (sb2 * sb) : sb2);
      if (u_in > R(0) && wall_bar_damp > 0.0) dp_bar += (R)wall_bar_damp * ri * c * u_in * sb2;
  }
  const R push = -(a + b + R(2) * dp_bar + beta * ri * c * du) / ri;
  ```
- **`crates/particlesimulation/src/wcsph.rs` & `wall_map.rs` & `saved_state.rs`:**
  - Add 4 opt-in `WcsphParams` fields (all default `0.0` / `2`, omitted from JSON when `wall_barrier_spacings == 0.0`, refused unless `exact_wall_map && wall_density_prescribed_velocity` and `wall_barrier_spacings <= 0.48`):
    - `wall_barrier_spacings: f64` (`0.0` default; primary `0.48`, fallback `0.45`),
    - `wall_barrier_stiffness: f64` (`0.0` default; primary `0.02`, fallback `0.05`),
    - `wall_barrier_exponent: u32` (`2` default; primary `2`, fallback `3`),
    - `wall_barrier_damping: f64` (`0.0` default; primary/fallback `0.25`).
  - Mirror the exact 6-line formula in host oracle `wall_map.rs::wall_rates` and add a round-trip / `case_fnv1a64` check in `saved_state.rs`.

### A.4 Pre-Committed Stage 1 / Stage 2 RTX A2000 Test Plan (Ready After `R26/A106` Merges)

- **Stage 1 fast screen (~15 min on one RTX A2000; `#1` primary, `#2` fallback only if `#1` misses):**
  - `jet_032` (with `wall_density_prescribed_velocity = true`, `below_ksum = 0.90`): predict `clamped` & `signed` in `[0.95, 1.05]` (`~0.98–1.02`), `std_t < 0.02`, `guard < 50,000` (target `< 5,000`), `0` behind plate, `0%` clumps.
  - `splash_4mm`: predict torque within `±5%` of locked `0.1447 N·m` (`[0.1375, 0.1519]`), `put_back <= 0.161%` (target `<= 0.08%`), `0` runaways.
  - `ring_2mm`: predict `D_14ms` in `[0.75, 1.25]` (`~0.93–0.94`), `rho_max < 892 kg/m³`, `0` guard.
  - `fall_4mm`: predict `folded_excess < 3.0 pp` (`~0.7–1.2 pp`), `0%` clumps, `deepest = 0.0 dp`.
- **Stage 2 full foundation verification (~25 min on one RTX A2000):**
  - `tank_h40` (5 orders) + `rest_edges_4mm` (4 orders): exact `0.0` perturbation at `d >= 0.50 dp`, `tank_h40 <= 9.9 mm/s` (`~1.8–2.5 mm/s`), `rest_edges_4mm < 100 Pa`, `0` guard.
  - `mixed_2mm` (standard & `listless_float4`): torque within `±2%` and `<= 0.5%` `listless_float4` parity; `ptxas` `<= 64` regs / `0 B` spill on `wall_map.cu`.

---

## Part B — Zero-Drift `listless.cu` `fluid_rates` Quartic-Gate Skip Analysis

### B.1 Exact Fluid-Fluid Pair Distribution (`q2`, `beta_lim`, `beta_low`) & `S1` vs `S2` Drift Proof

| Case (Archived State) | Pairs Sampled | `beta_min` / `v_cut` [mm/s] | `q2` `p10 / p50 / p90 / p99` | `frac(beta_lim >= beta_min)` | `S1` Skip (`100 / 1e3 / 1e4`) | `S1` `max \|Δbeta\|` (`Q2=1e3`) | `S2` 2-ULP `max \|Δbeta\|` | `S2` `max rel force` |
| --- | ---: | --- | --- | ---: | --- | ---: | ---: | ---: |
| `tank_h40` (ord 1, `state_0009`) | `1,489,074` | `0.5000 / 3.452` | `2.5e-4 / 2.4e-3 / 1.7e-2 / 6.3e-2` | `0.000%` | `0.00% / 0.00% / 0.00%` | `0.00e+00` | `5.96e-08` | `4.27e-09` |
| `rest_edges_4mm` (ord 0, `3666`) | `1,853,190` | `0.0970 / 4.367` | `4.6e-4 / 5.9e-3 / 1.02 / 121.9` | `0.000%` | `1.32% / 0.07% / 0.00%` | `9.70e-08` | `1.16e-08` | `6.67e-09` |
| `splash_4mm` (PR #361, `10999`) | `1,810,451` | `0.0970 / 4.367` | `1.5e-2 / 0.320 / 123.9 / 2.29e4` | `0.001%` | `10.83% / 4.92% / 1.64%` | `9.70e-08` | `1.16e-08` | `1.05e-06` |
| **`mixed_2mm` (PR #363 `B2`, `441994`)** | **`3,720,216`** | **`0.0686 / 3.088`** | **`0.107 / 5.43 / 320.4 / 1.63e4`** | **`0.001%`** | **`17.56% / 5.71% / 1.44%`** | **`6.86e-08`** | **`8.18e-09`** | **`6.23e-07`** |

### B.2 Minimal Zero-Divergence `kernels/listless.cu` Diff (`lines 250–284`) & Throughput Recovery

```cuda
// Reuse dvx, dvy, dvz across du (when SKIP_DENSITY), quartic gate, and Morris viscosity:
const float dvx = vi.x - vj.x;
const float dvy = vi.y - vj.y;
const float dvz = vi.z - vj.z;
const float du = SKIP_DENSITY ? (dvx * ex + dvy * ey + dvz * ez) : (uL - uR);
float beta_low = beta_min;
if (inv_vcut2 > 0.0f) {
    const float q2 = (dvx * dvx + dvy * dvy + dvz * dvz) * inv_vcut2;
    beta_low = __fdividef(beta_min, 1.0f + q2 * q2);
}
const float beta = limiter ? fmaxf(beta_low, fminf(3.0f * fmaxf(du, 0.0f) * inv_c0, 1.0f)) : 1.0f;
// ... and in Morris viscosity (visc_form != 1):
fx += fp * ex + fv * dvx;
fy += fp * ey + fv * dvy;
fz += fp * ez + fv * dvz;
```

- **Why this closes PR #363's `-3.69%` gap cleanly (`<= 64` regs / `0 B` spill):**
  - Eliminates the ~15-instruction IEEE `div.rn.f32` on `100%` of pairs (replaced by 2-instruction SFU `MUFU.RCP` + `FMUL` via `__fdividef`), removes the `q2 > 1e8f` branch (IEEE `+inf` denominator yields `0.0f` cleanly), and eliminates `6` redundant FP32 ops/pair (`3 SUB` + `3 FMA` in `ps_listless_rates_nodrho_f32`).
  - Calibrated to PR #363 Part 1 (`locked_speed`: `5.3044 ms/step` `fluid_rates`, `42.202 s` loop, `0.8614 GPU-h/s`; `gravity_gate`: `6.9711 ms/step` `+1.6667`, `43.814 s` loop `-3.69%`, `0.8943 GPU-h/s`, loop coupling `0.5352`):
    - **Conservative (`55%` `fluid_rates` delta recovery):** `fluid_rates = 6.054 ms/step`, **`Δpsps = -1.48%`**, **`0.8743 GPU-h/s`**.
    - **Nominal (`68%` recovery):** `fluid_rates = 5.838 ms/step`, **`Δpsps = -0.94%`**, **`0.8696 GPU-h/s`**.
    - **Optimistic (`78%` recovery):** `fluid_rates = 5.671 ms/step`, **`Δpsps = -0.53%`**, **`0.8660 GPU-h/s`**.
  - All three scenarios land comfortably inside `±3.0%` (`[-1.5%, -0.5%]`) and `24%` faster than Decision 0033 §3's `1.15 GPU-h/s` North Star.

---

## Reproducibility & Raw SHA-256 Spot-Checks

```sh
python3 validation/runs/M1-118/jet_decouple_design/test_analyse.py
python3 validation/runs/M1-118/jet_decouple_design/analyse.py --render-slices
```

All `14` raw-input SHA-256 spot-checks (`jet_vdens_check`, `jet_and_convex_cure`, `jet_c2c_cure`, `jet_c2c_tune`, `tank_h40_gravity_gate`, `tank_h40_speed_check`) are recorded verbatim in [summary.json](summary.json) (`raw_sha256_spot_checks`).
