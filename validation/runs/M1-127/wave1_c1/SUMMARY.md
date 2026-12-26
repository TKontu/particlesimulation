# M1-127 Step 2 Wave 1B — Candidate `C1_shear_clean_riemann` + `C1_shift` Screen

> **Provenance:** LLM-built (`R26/A145`), not expert-reviewed. Machine-readable record + SHA-256 manifest of all 99 raw outputs `> 100 kB`: [result.json](result.json).
> **Verdict (`RULES.md` §1–§2):** **`REJECT`** (both `C1a` Balsara and `C1b` MUSCL; `C1a + C1_shift` shows a real positive signal on FZG wheel power `+38.1%` and `1.5 mm` collector flow `+33.3%`, but fails the `fill_0 >= 0.70` / `< 0.50` reject trigger, `delta_1 <= ±20%` convergence gate, and `mixed_2mm <= 0.240 GPU-h/s` individual speed veto).

---

## 1. Implementation & Verification Summary

- **Opt-in controls (`0 ULP` when off, omitted from JSON at defaults, backward-compatible with `base_2mm_3s.bin`):**
  - `wcsph.riemann_shear_limiter` (`none` default | `balsara` **`C1a`**): computes `div v` and `curl v` inside Pass-2 (`ps_listless_density_rate_slim_f32_*_balsara`, `0` extra neighbor passes) and multiplies approaching fluid-fluid Riemann `beta` in Pass-1 (`ps_listless_rates_nodrho_slim_f32_*_balsara`) by symmetric `0.5 * (f_Bi + f_Bj)` while preserving the ultra-low-speed hydrostatic `beta_low` gate. Lifecycle: promote or remove under `M1-127` Step 2/3.
  - `wcsph.shift_wall_tangent_within_spacings` (`None` default | `Some(0.75)` **`C1_shift`**): restricts `shift_wall_tangent_exact_normal` wall-normal projection strictly to `d < 0.75 dp` in `ps_wall_map_project_shift_and_apply_multi_f32` (`0` kernel edits, `0%` overhead).
- **Unit & GPU oracle checks (`21/21` GPU tests PASS, `0` warnings CPU+GPU, `cargo deny` OK):**
  - `gpu_m1_127_c1` (`5/5` PASS): proves `C1a` eliminates `>= 99%` of wall-normal Bagnold repulsion `a_y` on 3D Couette shear `v = (gamma * y, 0, 0)`, preserves `>= 90%` of 1D compression damping `v = (-alpha * x, 0, 0)`, conserves exact pairwise momentum (`|sum a| / sum |a| < 1e-5`), maintains `0 ULP` off-path parity, and verifies `C1_shift` preserves wall-normal shifting for `d > 0.75 dp`.
  - `gpu_listless_slim` (`6/6`), `gpu_wall_map_fast` (`7/7`), `gpu_saved_state` (`3/3`) ALL PASS.
  - `small_set quick` default off-path: `18/18` non-known checks PASS (`0` new fails, `0` stops); `C1a` on `rest_4mm`, `splash_4mm`, `mixed_2mm`: all `acceptance_pass = true`, `ledger_closes = true`, `runaways = 0 / 1` (`ring_2mm` cleanly refused by validation because it uses legacy `density_rate_from_new_velocity = false`).

---

## 2. Hard Veto Measurements (`RULES.md` §1): `ptxas` `sm_86` & Paired `mixed_2mm`

| Variant | `ptxas` `sm_86` regs (max) | `sm_86` stack / spill | Paired `mixed_2mm` GPU-h/s (GPU 4, `reorder_every=1000`) | Delta vs Paired Default | `RULES.md` §1 (`<= 0.240`) |
| --- | ---: | --- | ---: | ---: | --- |
| **Default (off-path)** | 48 (`rates`), 40 (`drho`) | `0 B` / `0 B` | `0.25648` (`33.34 M psps`, `388 MiB`) | `0.00%` | reference |
| **`C1a` (`Balsara`)** | 58 (`rates`), 48 (`drho`) | **`0 B` / `0 B`** | **`0.28138`** (`30.39 M psps`, `388 MiB`) | **`+9.71%`** | **FAIL (`> 0.240`)** |
| **`C1b` (`MUSCL`, 6-comp `S_ij` probe)** | 56 (`rates`, `7392 B` smem) | **`0 B` / `0 B`** | Disqualified (`+24 B/particle` = `6×` `C1a` extra BW) | projected `>+15%` | **FAIL (disqualified)** |

- **All `170/170` compiled PTX kernels report `0 B` spill stores and `0 B` spill loads** (`0 B` stack/spill across 100% of promoted-stack & `C1a` kernels; 6 untouched legacy `neighbours.ptx` / `wcsph.ptx` kernels retain their pre-existing stack frames with `0 B` spill).
- **Speed bottleneck of `C1a`:** Pass-1 `fluid_rates` added `~0%` (`4.51–4.93 ms` default vs `4.28–4.75 ms` `C1a`), whereas Pass-2 `second_density_rate` rose from `2.81 ms` to `3.62 ms` (`+0.81 ms/step`, `+29%`) due to occupancy dropping from 12 blocks/SM (40 regs) to 8 blocks/SM (48 regs) plus 6 curl FMAs. Even scaled to cooler GPU 2 (`0.24248 × 1.097 = 0.266 GPU-h/s`), `C1a` exceeds `0.240 GPU-h/s`.

---

## 3. Wave 1B Diagnostic Screen Results (`RULES.md` §2)

### A. `diag_shear_bl` (`2.0 / 1.5 / 1.0 mm`, `t_end = 0.40 s`, `speed_guard_fraction = 0.3`)

| Variant | `fill_0` (`2.0 / 1.5 / 1.0 mm`) | `fill_2` (`1.0 mm`) | `delta_1` (`2.0 / 1.5 / 1.0 mm`, mm) | `delta_1` max dev | `RULES.md` §2 (`fill_0 >= 0.70`, `<= ±20%`) |
| --- | --- | ---: | --- | ---: | --- |
| **Baseline** (`wave1_baselines`) | `0.0589 / 0.0450 / 0.0183` | `0.1386` | `1.571 / 1.533 / 0.770` | `40.37%` | baseline |
| **`C1a` (`Balsara`)** | `0.0500 / 0.0450 / 0.0136` | `0.1216` | `1.756 / 1.466 / 0.866` | `36.46%` | **REJECT** (`fill_0 < 0.50`, `> 20%`) |
| **`C1a + C1_shift` (`0.75 dp`)** | `0.0422 / 0.0444 / 0.0192` | `0.1386` | `1.092 / 1.546 / 0.995` | `27.67%` | **REJECT** (`fill_0 < 0.50`, `> 20%`) |

### B. `diag_wheel_only` (`OP-11 1.5 mm`, `t_end = 0.25 s`, steady `0.10–0.25 s`)

| Variant | `P_2` [W] | `T_2` [N·m] | Delta `P_2` vs Baseline | Submerged Trough Fill | Dense Near-Wheel (`ksum >= 0.85`) | Health Gates |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| **Baseline** (`wave1_baselines`) | `31.21` | `0.10902` | `0.0%` | `0.83%` | `1,279 / 2,882` (`44.4%`) | `9/9` PASS |
| **`C1a` (`Balsara`)** | `24.76` | `0.08647` | `-20.7%` | `1.06%` | `301 / 1,750` (`17.2%`) | `9/9` PASS |
| **`C1a + C1_shift` (`0.75 dp`)** | **`43.09`** | **`0.15049`** | **`+38.1%`** | **`1.90%` (`2.28×`)** | `551 / 2,022` (`27.3%`) | `9/9` PASS |

![M1-127 W1B diag_wheel_only OP-11 1.5mm 2D spatial particle slices](slices_wave1_c1.png)

### C. `diag_disk_film_short` (`1.5 mm`, `t_end = 0.80 s`, steady `0.40–0.80 s`)

| Variant | Collector `Q` [mL/s] | Delta `Q` | Rising `face_film` [mL/s] | Total Rising Flux [mL/s] | Full-Sump `fill_0` / `fill_2` | Full-Sump `delta_1` [mm] |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| **Baseline** (`wave1_baselines`) | `57.46` | `0.0%` | `11.48` | `295.98` | `0.2351 / 0.7722` | `1.441` |
| **`C1a + C1_shift`** | **`76.60`** | **`+33.3%`** | `1.86` (`-83.8%`) | `316.35` (`+6.9%`) | **`0.2406 / 0.6453`** | **`1.439`** |

*Gating note:* Per frozen `RULES.md` §2 and the `A145` gating rule, `diag_disk_film_short` `1.0 mm` (`~3 h`) was NOT launched because `C1a` and `C1a + C1_shift` both triggered the `fill_0 < 0.50` reject gate and exceeded the `0.240 GPU-h/s` speed veto.

---

## 4. Scientific Takeaway for Downstream Waves

1. **Fluid-fluid Riemann shear-dilatancy is NOT the primary cause of `Layer-0` wall depletion:** Even though `C1a` was unit-verified to eliminate `>= 99%` of Bagnold repulsion on 3D Couette shear, full-sump `M1-035` `1.5 mm` `fill_0` stayed flat (`0.2351 -> 0.2406`) and `delta_1` stayed unchanged (`1.441 -> 1.439 mm`).
2. **Primary remaining culprits for `Layer-0` depletion:** (a) the `wall_map_pinch_relief` single-wall `d < 0.35 dp` barrier `dp_bar` (`0.001 * rho0 * c0^2 * s_bar^2 = 8.85 kPa` whenever `w_pinch < 1` in `kernels/wall_map_fast.cu:614`), (b) `listless_slim.cu` shifting surface cutoff `gam < 0.90`, and (c) centrifugal radial ejection + one-sided surface-band `density_reset_two_sided`.
3. **Valuable positive signal from `C1_shift` (`shift_wall_tangent_within_spacings = 0.75`):** At `0%` runtime cost, pairing `C1_shift` with `C1a` lifted `diag_wheel_only` `OP-11 1.5 mm` wheel power by **`+38.1%`** (`31.21 -> 43.09 W`) and `1.5 mm` collector flow by **`+33.3%`** (`57.46 -> 76.60 mL/s`). Testing `C1_shift` standalone (without `C1a`'s `+9.7%` Pass-2 overhead) is a zero-cost follow-up option for Wave 2.
