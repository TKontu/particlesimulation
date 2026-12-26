# M1-127 Step 2 Wave 2A — Candidates `C2_ksum_splash_gate`, `C3_sps_les_wallfn` (`C3a` / `C3b`) & Combined Stacks

> **Provenance:** LLM-built (`R26/A146`), not expert-reviewed. Clean code commit `b3f91d14dd35`, release binary SHA-256 `60b9b50a4aa49275...`. Machine-readable record + SHA-256 manifest of all 163 raw outputs `> 100 kB` under `/work/particlesimulation-data/validation/runs/M1-127/wave2_c2_c3/`: [result.json](result.json).
> **Verdicts (`RULES.md` §1–§2):**
> - **`C2_ksum_splash_gate` (`wall_map_ksum_splash_gate`):** **`REJECT`** (passes `0 B` spill and `+1.09%` speed, but collapses `diag_wheel_only` `OP-11` wheel power `-74.5%` to `7.97 W`, leaves `f_1` flat at `0.4536` / `0.4494`, and drops `diag_fzg_2mm_pair` health to `8/9` via `guard_impulse_ratio = 6.05%–6.65% > 5.0%`).
> - **`C3b` (`sps_les_smagorinsky`):** **`REJECT`** (passes `0 B` spill, but disqualified by `RULES.md` §1 speed veto: `+7.11%` on paired `mixed_2mm` while adding only `+2.3% / +5.3%` over `C3a`).
> - **`C3a` (`wall_map_turbulent_wall_stress`):** **Strong positive candidate (`+1.26%` speed, `0 B` spill, `0 ULP` laminar, `9/9` health)** — standalone `P_2(OP-12)/P_2(OP-11) = 1.16` reverses the `0.97` baseline inversion (`+47.6%` at `OP-12`, clearing the `>= +20%` non-reject floor, though below the `>= 2.0` standalone keep threshold).
> - **`C1_shift + C3a` (`shift_wall_tangent_within_spacings = 0.75` + `wall_map_turbulent_wall_stress = true`):** **Breakthrough zero/low-cost synergy (`~+1.3%` total cost, `9/9` health across all 4 runs)** — lifts `diag_wheel_only` `OP-11` `P_2` **`+129.5%`** (`31.21 -> 71.62 W`, **`80.7%` of Liu CFD `88.7 W`**, closing `70.3%` of the wheel gap!) and `diag_fzg_2mm_pair` `OP-11` `P_total` **`+48.7%`** (`51.12 -> 76.00 W`).

---

## 1. Implementation & Verification Summary (Gates A & B)

- **Opt-in `WcsphParams` controls (`default = false`, omitted from JSON at default, `0 ULP` off-path, backward-compatible with `base_2mm_3s.bin`; lifecycle: promote or remove under `M1-127` Step 2/3):**
  - `wall_map_ksum_splash_gate: bool` (`C2`): reuses `self.ksum` (refreshed every 10 steps, `0` extra neighbor passes) in `kernels/wall_map_fast.cu` to gate negative wall pressure by `smoothstep(0.65, 0.85, ksum)` and blend sparse approaching wall Riemann pressure (`ksum < 0.75`, `u_in > 0`) toward stagnation `0.5 * rho * u_in^2`.
  - `wall_map_turbulent_wall_stress: bool` (`C3a`): `0` extra buffers, `0` extra passes in `kernels/wall_map_fast.cu`; leaves `mu_eff = mu` (`0 ULP`) for `Re_d = u_t * max(d, 0.5 dp) * rho / mu <= 130`, and solves Reichardt's smooth wall law via 4 Newton iterations (normalized continuously at `Re_d = 130`, capped at `20 * mu`) for `Re_d > 130`.
  - `sps_les_smagorinsky: bool` (`C3b`): zero-extra-pass Pass-1 pairwise Smagorinsky eddy viscosity (`C_s = 0.12`, gated to `0` for `Re_pair <= 130`, capped at `20 * mu`) in `kernels/listless_slim.cu`.
- **Gate A & Gate B checks:**
  - `cargo clippy --workspace --all-targets -- -D warnings` (CPU & `--features gpu`): **`0` warnings**.
  - `cargo test --workspace` & `cargo deny --locked check licenses`: **PASS**.
  - Targeted GPU test suites (`22/22` PASS): `gpu_m1_127_c2_c3` (`6/6`, covering `C2` sparse/dense oracles + Newton 3rd law, `C3a` laminar `0 ULP` + turbulent Reichardt `< 1%` oracle + Newton 3rd law, `C3b` momentum conservation, and 10-step `0 ULP` off-path parity), `gpu_wall_map_fast` (`7/7`), `gpu_listless_slim` (`6/6`), `gpu_saved_state` (`3/3`).
  - `small_set quick` default off-path: **`18/18` non-known checks PASS** (`0` new fails, `0` stops; `2` pre-existing known `wall_read` failures unchanged). `c3a`, `c2_c3a`, `c1s_c3a` scene checks (`rest_4mm`, `splash_4mm`, `mixed_2mm`): **`9/9` `acceptance_pass = true`**, with exact `rest_4mm` laminar parity for `C3a`.

---

## 2. Hard Veto Measurements (`RULES.md` §1): `ptxas` `sm_86` & Paired `mixed_2mm`

| Variant | `ptxas` `sm_86` regs (max) | `sm_86` stack / spill | Paired `mixed_2mm` GPU-h/s (GPU 4, `reorder_every=1000`) | Delta vs Paired Default | Scaled to `0.226` baseline | `RULES.md` §1 Speed Veto |
| --- | ---: | --- | ---: | ---: | ---: | --- |
| **Default (off-path)** | 95 (`wall_map_fast`), 48 (`rates`) | **`0 B` / `0 B`** | `0.26145` (`32.80 M psps`) | `0.00%` | `0.22600` | reference |
| **`C2` (`ksum_splash_gate`)** | 95 (`wall_map_fast`) | **`0 B` / `0 B`** | `0.26430` (`32.16 M psps`) | **`+1.09%`** | `0.22846` | **PASS (`<= 0.240`)** |
| **`C3a` (`turb_wall_stress`)** | 95 (`wall_map_fast`) | **`0 B` / `0 B`** | `0.26474` (`32.17 M psps`) | **`+1.26%`** | `0.22884` | **PASS (`<= 0.240`)** |
| **`C3b` (`sps_les_smag`)** | 56 (`rates_smag`) | **`0 B` / `0 B`** | **`0.28005`** (`30.70 M psps`) | **`+7.11%`** | `0.24208` | **FAIL (`> 0.240` / `+4%`)** |
| **`C2 + C3a`** | 95 (`wall_map_fast`) | **`0 B` / `0 B`** | `0.26193` (`32.82 M psps`) | **`+0.18%`** | `0.22641` | **PASS (`<= 0.250`)** |
| **`C2 + C3a + C3b`** | 95 / 56 | **`0 B` / `0 B`** | `0.27780` (`30.83 M psps`) | **`+6.25%`** | `0.24013` | `C3b` rejected |

- **All `176/176` compiled PTX kernels report `0 B` spill stores and `0 B` spill loads** (`0 B` stack & `0 B` spill on 100% of promoted-stack & Wave 2 kernels; 6 untouched legacy `neighbours.ptx` / `wcsph.ptx` kernels retain their pre-existing stack frames with `0 B` spill).

---

## 3. Wave 2 Diagnostic Matrix (`RULES.md` §2)

### A. `diag_wheel_only` (`1.5 mm`, `OP-11` & `OP-12`, `t_end = 0.25 s`, steady `0.10–0.25 s`)

Reference: Liu et al. (2018) CFD `P_2 = 88.7 W` (`OP-11`) and `165.1 W` (`OP-12`), ratio `1.861`.

| Variant | `P_2` `OP-11` [W] | `P_2` `OP-12` [W] | `P_2(12) / P_2(11)` | Trough fill `OP-11 / OP-12` | Dense near-wheel `OP-11 / OP-12` | Health | Verdict (`RULES.md` §2) |
| --- | ---: | ---: | ---: | --- | --- | --- | --- |
| **Baseline** (`wave1_baselines`) | `31.21` | `30.26` | `0.970` | `0.83% / 0.65%` | `44.4% / 26.9%` | `9/9` | baseline |
| **`C2`** (`ksum_splash_gate`) | **`7.97`** (`-74.5%`) | — | — | `0.00%` | `73.3%` | `9/9` | **REJECT** (`-74.5%` collapse) |
| **`C3a`** (`turb_wall_stress`) | `38.56` (`+23.6%`) | **`44.65`** (`+47.6%`) | **`1.158`** | `1.39% / 0.88%` | `43.7% / 20.2%` | `9/9` | positive (`< 2.0` standalone) |
| **`C3a + C3b`** (`+ smag`) | `39.44` (`+26.4%`) | `47.03` (`+55.4%`) | `1.192` | `1.16% / 0.88%` | `48.0% / 24.8%` | `9/9` | **REJECT** (`C3b` speed veto) |
| **`C2 + C3a`** | `9.63` (`-69.1%`) | `13.80` (`-54.4%`) | `1.433` | `0.00% / 0.00%` | `69.3% / 65.6%` | `9/9` | **REJECT** (`C2` collapse) |
| **`C1_shift + C2 + C3a`** | `12.89` (`-58.7%`) | `14.88` (`-50.8%`) | `1.154` | `0.00% / 0.00%` | `57.4% / 45.2%` | `9/9` | **REJECT** (`C2` collapse) |
| **`C1_shift + C3a`** *(no `C2`)* | **`71.62`** (**`+129.5%`**) | **`56.57`** (**`+86.9%`**) | `0.790` | **`2.04% / 0.79%`** | `23.3% / 32.9%` | **`9/9`** | **Strong Wave 3 candidate** |

![M1-127 Wave 2A diag_wheel_only OP-11 1.5 mm 2D spatial particle slices](slices_wave2_c2_c3.png)

### B. `diag_fzg_2mm_pair` (`2.0 mm`, `OP-11` & `OP-12`, `t_end = 0.35 s`, steady `0.15–0.35 s`)

Reference: Liu et al. (2018) Exp / CFD `P_total = 98.9 / 102.2 W` (`OP-11`, CFD `f_1 = 0.133`) and `201.1 / 194.2 W` (`OP-12`, CFD `f_1 = 0.150`).

| Variant | `OP-11` `P_1 / P_2 / P_tot` [W] | `OP-11` `f_1` | `OP-12` `P_1 / P_2 / P_tot` [W] | `OP-12` `f_1` | Trough fill `11 / 12` | Guard impulse `11 / 12` | Health |
| --- | --- | ---: | --- | ---: | --- | --- | --- |
| **Baseline** (`wave1_baselines`) | `23.77 / 27.34 / 51.12` | `0.4651` | `20.06 / 26.56 / 46.62` | `0.4303` | `0.77% / 0.00%` | `< 5%` | `9/9` |
| **`C2`** | `35.28 / 42.50 / 77.79` | `0.4536` | `47.72 / 58.46 / 106.18` | `0.4494` | `0.00% / 0.00%` | `6.65% / 6.05%` | **`8/9` FAIL** |
| **`C2 + C3a`** | `42.29 / 48.12 / 90.41` | `0.4678` | `45.88 / 55.13 / 101.01` | `0.4542` | `0.00% / 0.00%` | `6.60% / 5.60%` | **`8/9` FAIL** |
| **`C1_shift + C2 + C3a`** | `43.06 / 49.27 / 92.32` | `0.4664` | `30.77 / 35.56 / 66.32` | `0.4639` | `0.00% / 0.00%` | `5.21% / 6.13%` | **`8/9` FAIL** |
| **`C1_shift + C3a`** *(no `C2`)* | **`35.24 / 40.75 / 76.00`** | `0.4638` | **`29.92 / 37.21 / 67.12`** | `0.4457` | **`1.75% / 0.11%`** | **`2.84% / 2.44%`** | **`9/9` PASS** |

---

## 4. Key Scientific Takeaways for Wave 3

1. **Why `C2_ksum_splash_gate` failed:** Because `Layer-0` is already depleted (`ksum < 0.75`) on BOTH the submerged wheel and the upper pinion, gating suction and Riemann pressure by `ksum` stripped wall-tooth contact on the wheel (`-74.5%` on `diag_wheel_only`, `0.00%` trough fill) while letting fast splash droplets penetrate into `wall_map_guard` on the gear pair (`guard_impulse_ratio = 5.2%–6.7% > 5%`).
2. **Why `C1_shift + C3a` is a major win:** Unfreezing inward shifting for `d > 0.75 dp` (`C1_shift`, `0%` cost) feeds oil back into the wheel boundary layer and tooth troughs (`2.04%` vs `0.83%`), where Reichardt's high-`Re_d` turbulent wall stress (`C3a`, `+1.26%` cost, `0 ULP` laminar) converts that contact into physical turbulent shear — jumping `OP-11` wheel power **`+129.5%`** (`31.21 -> 71.62 W`, `80.7%` of Liu CFD) with **`9/9` health** (`guard_impulse = 0.0000`).
3. **Remaining gaps for Wave 3 / `A147`:** (a) High-speed `OP-12` (`20.0 m/s`) still evacuates `Layer-0` & tooth troughs (`0.79%` / `0.11%`), keeping `OP-12 < OP-11` when `C1_shift` is active; (b) `f_1` remains `0.45–0.46` (vs `<= 0.28` Step 3 Advance Gate) because upper pinion splash drag scales alongside wheel drag until `Layer-0` / `pinch_relief` / `C4` geometry & pinion-splash separation are resolved in `A147` / Wave 3.
