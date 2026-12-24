# M1-122 — Cure High-Speed Wheel Tooth-Flank `wall_map_guard` Suction Pinning inside Opt-In `wall_map_pinch_relief`

**Authorship & basis:** LLM-built (R26/A126), not expert-reviewed.
**Code revision:** `c6dd2365bd52575a3f4cbf0365091c9f7e759742` (implementation commit on `task/m1-122-pinch-relief-suction-cure`).
**Frozen validation rules:** [validation/runs/M1-036/RULES.md](../M1-036/RULES.md) (unmodified).
**Raw data & SHA-256 manifest:** `/work/particlesimulation-data/validation/runs/M1-122/` (`171` files verified in [result.json](result.json)).

---

## 1. Mechanism & Fix (Inside Existing Opt-In `wcsph.wall_map_pinch_relief`, Zero New JSON Flags)

Implemented with FP32/FP64 parity across `kernels/wall_map_fast.cu`, `kernels/wall_map.cu`, and the host oracle in `crates/particlesimulation/src/wall_map.rs` (`0 ULP` change when `wall_map_pinch_relief == false`; exact `0.0` change for `w.d >= 0.45 * dp`, preserving equilibrium `w.d = 0.50 * dp` and bulk tensile adhesion):

1. **Contact-layer non-tensile ramp (`w.d < 0.45 * dp`, gated by `(1 - w_pinch)`):** Computes `s_c = clamp((w.d / dp - 0.15) / 0.30, 0, 1)` and `s_eff = 1 - (1 - w_pinch) * (1 - s_c)`, scaling negative `a_p < 0` and `b_p < 0` by `s_eff`. On single-body walls (`w_pinch = 0`, including all trailing tooth flanks and housing), negative pressure ramps smoothly to `0` at `w.d <= 0.15 * dp` so the solid cannot pull oil through the surface. Gating by `(1 - w_pinch)` preserves opposing-flank symmetry inside 2-body tooth-mesh pinch zones (`w_pinch -> 1`), avoiding asymmetric tensile slingshot (`c0 = 532 m/s` peak speed dropped from `38.18 m/s` ungated to `31.70 m/s` gated).
2. **Single-body close-range steric & inward-damping barrier (`w.d < 0.35 * dp`, gated by `(1 - w_pinch)`):** Adds `dp_contact = (1 - w_pinch) * (k_c * rho0 * c0^2 * s_bar^2 + d_c * ri * c0 * max(u_in, 0) * s_bar)` into `dp_bar` (entering exact Newton's 3rd-law SPH wall `loads`), with `s_bar = 1 - max(w.d, 0) / (0.35 * dp)`. One bounded tuning pass reduced `(k_c = 0.002, d_c = 0.50)` to **`(k_c = 0.001, d_c = 0.35)`**, keeping `guard_impulse_ratio` at `1.84–2.80%` across all operating points while lowering steric rebound speed and improving `op10_2mm`/`op11_2mm` Fig. 7 agreement.

---

## 2. Hardware & Device Telemetry (RTX A2000 12 GB via `gq`)

| Case | GPU Index & Model | PCI Bus ID | Clock Before -> After | Temp Before -> After | Peak VRAM |
| --- | --- | --- | --- | --- | ---: |
| `op03_2mm` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1882 MHz` | `60 -> 72 °C` | `164 MiB` |
| `op10_2mm` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `1890 -> 1882 MHz` | `68 -> 73 °C` | `164 MiB` |
| `op11_2mm` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1807 MHz` | `52 -> 78 °C` | `164 MiB` |
| `op11_2mm_c0_30` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `307 -> 1807 MHz` | `77 -> 78 °C` | `164 MiB` |
| `op11_15mm` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1477 MHz` | `66 -> 76 °C` | `356 MiB` |

---

## 3. `ptxas sm_86` Register & Spill Audit (`kernels/wall_map_fast.cu`)

**`0 B` stack frame, `0 B` spill stores, `0 B` spill loads** across all 15 entry points in both FP32 and `-DPS_MAP_HALF` builds (`ps_wall_map_rates_multi_f32_101` uses `__launch_bounds__(256, 3)` matching `011`/`111`):

| Kernel Entry Point | Regs (FP32) | Stack / Spill Stores / Spill Loads | `cmem[0]` |
| --- | ---: | --- | ---: |
| `ps_wall_map_rates_multi_f32_000` / `100` | `63` / `64` | `0 B / 0 B / 0 B` | `2064 B` |
| `ps_wall_map_rates_multi_f32_010` / `110` | `70` / `78` | `0 B / 0 B / 0 B` | `2064 B` |
| `ps_wall_map_rates_multi_f32_001` / `101` | `64` / `80` | `0 B / 0 B / 0 B` | `2064 B` |
| `ps_wall_map_rates_multi_f32_011` / `111` | `78` / `80` | `0 B / 0 B / 0 B` | `2064 B` |
| `ps_wall_map_drho_multi_f32_noclamp` / `clamp` | `39` / `64` | `0 B / 0 B / 0 B` | `1904 B` |
| `ps_wall_map_sums_multi_f32` / `sums_lat_f32` | `39` / `54` | `0 B / 0 B / 0 B` | `1840 B` / `648 B` |
| `ps_wall_map_project_shift_and_apply_multi_f32` | `40` | `0 B / 0 B / 0 B` | `1888 B` |
| `ps_wall_map_guard_multi_f32` / `guard_pushback_f64` | `30` / `138` | `0 B / 0 B / 0 B` | `1856 B` / `1960 B` |

---

## 4. RED -> GREEN GPU Tests, Zero-Regression & Local Gates

- **Intended RED (pre-fix, `gpu_wall_map_pinch::moving_wall_negative_pressure_suction_pinning_cured`):** Single FZG C-PT 24-tooth wheel spinning at OP-11 speed (`-286.3 rad/s`, `dp = 2.0 mm`, `T = 0.025 s`, `wall_pressure_non_negative = false`, `tensile_pressure_floor_pa = -100 kPa`, `wall_map_pinch_relief = true`) produced **`wheel_uses = 35,292`**, `most_uses = 5,798` (58% of all 9,905 steps on one particle), `wheel_Lz = 0.000286 N·m·s`, `wheel_dE = 0.0711 J`.
- **GREEN (`c6dd236`, `gpu_wall_map_pinch` 3/3 PASS):**
  - `moving_wall_negative_pressure_suction_pinning_cured`: **`uses = 0, wheel_uses = 0, most_uses = 0, wheel_dE = 0.000000 J, wheel_Lz = 0.000000 N·m·s`** (**`-100.0%`** guard uses & impulse); 10 ms FP32/FP64 parity `wheel_uses = (0, 0)`.
  - `pinch_relief_fast_f32_matches_fp64_reference`: `max |u| = 22.048` vs `22.040 m/s` (`0.04%`), `guard_uses = 7,570` vs `7,570` (`0` difference).
  - `sub_dp_dual_gear_pinch_bounded_and_c0_invariant`: `c0 = 355/532/710 m/s` `max |u| = 31.44 / 31.70 / 32.64 m/s`, `Ma(710) = 0.0460 < 0.05`, **`max_u(710)/max_u(355) = 1.038`** (improved from `1.132` in M1-121), `ever = 326–350` (down from `750–774`), `deep = 0`.
- **GPU regression suites (`50/50 PASS` on RTX A2000):** `gpu_elementwise_fusions` (5/5), `gpu_listless_slim` (6/6), `gpu_wall_map` (12/12), `gpu_wall_map_fast` (7/7), `gpu_wall_map_half` (8/8), `gpu_wall_map_pinch` (3/3), `gpu_wall_map_start_angle` (4/4), `wall_map_cure` (5/5).
- **`small_set/run.py quick` (`wall_map_pinch_relief = false` default, clean commit `c6dd236`):** **0 regressions, 0 ULP change** vs last accepted (`152f13dd`): `rest_4mm` `69.26 Pa / 0`, `ring_2mm` `0.9075 / -0.32146`, `splash_4mm` `93.19 Pa / 0.1447 N·m / 0.005% / 0.0843%`, `mixed_2mm` `1` runaway / `0.11936 N·m`.
- **CPU workspace, licence & Python gates:** `cargo test --workspace` (169 unit + all integration tests), `cargo deny --locked check licenses` (`licenses ok`), `validation/data/fzg_cpt/test_data.py` (`OK`), and `validation/runs/M1-036/test_analyse.py` (`6/6 OK`) all passed.

---

## 5. Live FZG C-PT Proof (`--profile cuda-floor-030 --pinch-relief`, Baseline `wall_pressure_non_negative = false`)

### Frozen `RULES.md` Health & Performance Table (**5/5 Cases `9/9` PASS**)

| Case | `T_sim` (s) | `c0_mult` | `max |u|` (m/s) | `max |u| / v_tip1` | Peak `Ma` | `accept` / `deep` / `housing` / `runaways` | `ever_put_back` (`<=15%`) | `guard_impulse_ratio` (`<=5%`) | `health_pass` | `GPU-h/s` |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- | ---: |
| `op03_2mm`\* | `1.00` | `3.0` | `6.30` | `2.70x` | `0.0901` | `true` / `0` / `0` / `0` | `3.49%` (`3,194`) | **`1.84%`** | **`true` (9/9)** | `0.058` |
| `op10_2mm` | `0.50` | `2.5` | `24.57` | `2.08x` | `0.0832` | `true` / `0` / `0` / `0` | `3.02%` (`2,765`) | **`2.59%`** | **`true` (9/9)** | `0.223` |
| `op11_2mm` | `0.50` | `2.5` | `36.50` | `2.06x` | `0.0824` | `true` / `0` / `0` / `0` | `1.92%` (`1,754`) | **`2.64%`** | **`true` (9/9)** | `0.344` |
| `op11_2mm_c0_30` | `0.50` | `3.0` | `38.57` | `2.18x` | `0.0726` | `true` / `0` / `0` / `0` | `1.82%` (`1,664`) | **`2.80%`** | **`true` (9/9)** | `0.401` |
| **`op11_15mm`** | `0.50` | `2.5` | `35.92` | `2.03x` | `0.0811` | `true` / `0` / `0` / `0` | `2.02%` (`4,361`) | **`2.14%`** | **`true` (9/9)** | `1.067` |

\*At `OP-03` (`540 rpm`, `v_tip1 = 2.33 m/s`), `c0_mult = 2.5` (`0.1 c0 = 5.83 m/s`) was clipped by `0.15 m/s` (`5.99 m/s` at `t = 0.44 s`) from gravity free-fall + splash; `c0_mult = 3.0` (`0.1 c0 = 7.00 m/s`) completed `100%` of `1.00 s` cleanly at `0.058 GPU-h/s`.

### Per-Body `wall_map_guard` & Fig. 7 Churning Comparison vs `M1-121` and `stage2a_churning_v3`

| Case | Total Guard Uses | `most_uses` | Housing Uses | Pinion `T_guard` / `dE` | Wheel `T_guard` / `dE` | `guard_impulse_ratio` | Steady `P_total` (W) | `f_1` | Fig. 7 `z` / Band |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: | --- |
| `op03_2mm` (M1-121 -> **M1-122**) | `~1.9M` -> **`373,215`** | **`652`** | **`0`** | `-4.7e-5 N·m` / `+0.0022 J` | `+1.0e-4 N·m` / `+0.0029 J` | `4.40%` -> **`1.84%`** (`-58%`) | `2.00` -> **`1.98`** | `38.7%` | `qualitative_only` |
| `op10_2mm` (M1-121 -> **M1-122**) | `~3.8M` -> **`277,186`** | **`693`** | **`0`** | `-2.6e-4 N·m` / `+0.0291 J` | `+2.7e-4 N·m` / `+0.0120 J` | `14.25%` -> **`2.59%`** (`-82%`) | `41.13` -> **`40.77`** | `41.2%` | `+1.20` (`within_2sd`) |
| `op11_2mm` (M1-121 -> **M1-122**) | `~4.9M` -> **`195,226`** | **`889`** | **`0`** | `-2.1e-4 N·m` / `+0.0340 J` | `+1.6e-4 N·m` / `+0.0033 J` | `17.32%` -> **`2.64%`** (`-85%`) | `60.13` -> **`52.22`** | `46.2%` | `-2.17` (`outside_2sd`) |
| `op11_2mm_c0_30` (M1-121 -> **M1-122**) | `~5.1M` -> **`225,343`** | **`823`** | **`0`** | `-2.0e-4 N·m` / `+0.0340 J` | `+2.4e-4 N·m` / `+0.0164 J` | `18.21%` -> **`2.80%`** (`-85%`) | `55.47` -> **`50.17`** | `46.2%` | `-2.27` (`outside_2sd`) |
| **`op11_15mm`** (`stage2a_v3` -> **M1-122**) | `>6.5M` -> **`759,422`** | `95,819` -> **`1,062`** (`-98.9%`) | **`0`** | `+2.4e-3 -> -8.1e-5 N·m` (`-0.53 -> +0.0104 J`) | `-2.53e-2 -> -3.15e-4 N·m` (`-3.70 -> -0.0607 J`) | `12.82%` -> **`2.14%`** (`-83.3%`) | `69.46` -> **`68.89`** | **`37.2%`** | **`-1.40` (`within_2sd`)** |

- **`c0`-invariance (`op11_2mm` `2.5x` vs `3.0x`, `+20% c0`, `+44% c0^2`):** `P_total` shifted **`-3.9%`** (`52.22 -> 50.17 W`), `max |u|` shifted `+5.7%` (`36.50 -> 38.57 m/s`), `guard_impulse_ratio` stayed flat (`2.64% -> 2.80%`), `0` aborts.
- **Grid refinement (`op11_2mm` -> `op11_15mm`):** `P_total` rose **`52.22 -> 68.89 W`** (`+31.9%`, moving cleanly into `within_2sd` of Liu Fig. 7 `98.9 ± 21.5 W`), `f_1` tightened **`46.2% -> 37.2%`** toward Liu's CFD `13.3%`, and wheel guard power dropped from `7.25 W` (`stage2a_v3`) to **`0.09 W`** (`0.13%` of `P_total`, `-98.8%`).

### 2D Spatial Oil-Distribution Slices (6-Panel XY/XZ)
- `OP-03` (`2.0 mm`, `1.0 s`): [op03_2mm_slices.png](op03_2mm_slices.png)
- `OP-10` (`2.0 mm`, `0.5 s`): [op10_2mm_slices.png](op10_2mm_slices.png)
- `OP-11` (`2.0 mm`, `0.5 s`): [op11_2mm_slices.png](op11_2mm_slices.png)
- `OP-11` (`1.5 mm`, `0.5 s`): [op11_15mm_slices.png](op11_15mm_slices.png)

---

## 6. Explicit Verdict for `M1-036` Stage 2a / 2b

**`GO` for `M1-036` Stage 2a/2b (`OP-10`/`OP-11` `1.5 mm` and `1.0 mm` churning validation on baseline `wall_pressure_non_negative = false`, `--profile cuda-floor-030 --pinch-relief --c0-mult 2.5`).**
All 5 proof cases (`op03_2mm`, `op10_2mm`, `op11_2mm`, `op11_2mm_c0_30`, and `op11_15mm`) passed **9/9** frozen `RULES.md` health gates (`guard_impulse_ratio = 1.84–2.80% <= 5.0%`, `housing_uses = 0`, `deep = 0`, `runaways = 0`, `0` aborts), with `op11_15mm` achieving **`verdict = pass_primary_within_2sd`** (`68.89 W`, `z = -1.40`) and `-98.8%` wheel guard torque reduction (`7.25 W -> 0.09 W`).
