# M1-036 Stage 2a — `--no-wall-suction` Ablation & `RULES.md` §4 Sensitivity (`OP-10` / `OP-11`)

**Authorship & basis:** LLM-built (R26/A125), not expert-reviewed.
**Code revision:** `2d78d7cf7d672faf5f6645cb484846b2b8c02084` (`main` after PR #408; zero code edits).
**Frozen validation rules:** [validation/runs/M1-036/RULES.md](../RULES.md) (unmodified; §4 paired `--no-wall-suction` sensitivity).
**Solver configuration:** `--profile cuda-floor-030 --pinch-relief --c0-mult 2.5 --no-wall-suction` (`wall_pressure_non_negative = true`), `T_sim = 0.50 s`, `ramp_s = 0.05 s`, 3 resumable legs (`0.10, 0.30, 0.50 s`), `--save-every 0.05`.
**Raw data & SHA-256 manifest:** `/work/particlesimulation-data/validation/runs/M1-036/stage2a_no_suction/` (`48` files verified in [result.json](result.json)).

---

## 1. Executive Summary & Conditional Gate Outcome

- **Suction hypothesis confirmed quantitatively:** Enabling `--no-wall-suction` (`wall_pressure_non_negative = true`) collapsed `wall_map_guard` activity across all three executed cases:
  - **`op11_15mm_no_suction` vs `op11_15mm` (`stage2a_churning_v3`):** total guard uses dropped **-89.04%** (`7.87M -> 863k`; housing `-99.47%`, pinion `-92.66%`, wheel `-87.07%`), `most_uses_of_one_particle` dropped **-94.92%** (`95,819 -> 4,867`), wheel axial guard torque `|T_guard|` dropped **-93.74%** (`0.0253 -> 0.00159 N·m`, `7.25 W -> 0.45 W`), wheel `|dE|` dropped **-92.84%** (`3.70 J -> 0.27 J`), and the **actual axial guard torque ratio** collapsed from **`12.96% -> 1.93%`** (`-85.1%`, well under `5.0%`).
  - **`op11_2mm_no_suction` vs `op11_2mm` (`M1-121`):** total guard uses **-90.17%** (`4.26M -> 419k`, housing `-99.91%`), `most_uses_of_one_particle` **-95.0%** (`67,029 -> 3,364`), actual axial guard torque ratio **`15.30% -> 0.83%`** (`-94.6%`).
  - **`op10_2mm_no_suction` vs `op10_2mm` (`M1-121`):** total guard uses **-84.95%** (`4.21M -> 633k`, housing `-99.72%`), `most_uses_of_one_particle` **-78.0%** (`27,952 -> 6,159`), actual axial guard torque ratio **`7.88% -> 2.18%`** (`-72.4%`).
- **Conditional Case 4 gate (`op10_15mm_no_suction` skipped):** `op11_15mm_no_suction` completed `100%` of `T_sim = 0.50 s` (`264,050` steps, `0` aborts) and passed **8/9** frozen `RULES.md` health gates, missing `guard_healthy` by **`+0.08 pp`** (`guard_impulse_ratio = 5.081% > 5.00%` conservative upper bound, solely because the torque-impulse denominator shrank by `-58.9%` when `P_total` dropped). Per the pre-committed conditional rule (`health_pass == true` and `guard_impulse_ratio <= 5.0%`), **`op10_15mm_no_suction` was cleanly skipped** to conserve RTX A2000 GPU time.
- **Key Fig. 7 physics conclusion (why global `--no-wall-suction` is NOT the production fix):**
  - Globally clamping `p_wall >= 0` across the entire `2h` wall kernel slashed `OP-11` churning power by **`-57.81%`** at `1.5 mm` (`69.46 W -> 29.31 W`, `z = -3.24`, `outside_2sd`) and **`-42.60%`** at `2.0 mm` (`60.13 W -> 34.52 W`, `z = -2.99`, `outside_2sd`), while inflating `f_1` at `1.5 mm` from `36.8%` to `43.3%` (`+6.56 pp`).
  - At `OP-10 2.0 mm`, the `-44.39%` drop (`41.13 W -> 22.87 W`) landed at `z = -0.07` (`within_1sd` of `23.9 ± 14.0 W`), but at `OP-11` (`15.7 m/s`) the severe underprediction confirms that global `wall_pressure_non_negative` removes physical trailing-flank low-pressure wake drag alongside the unphysical contact-layer suction pinning. A **contact-layer-localized** cure (M1-122) is required to eliminate guard pinning without destroying hydrodynamic form drag.

---

## 2. Hardware & Device Telemetry (RTX A2000 12 GB via `gq`)

| Case | `gq` Lease | GPU Index & Model | PCI Bus ID | Clock Before -> After | Temp Before -> After | Peak VRAM | Wall Time | `GPU-h/s` (wall / solver) |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: |
| `op11_2mm_no_suction` | `e9a038d17e` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `360 -> 1882 MHz` | `50 -> 72 °C` | `164 MiB` | `572.4 s` (`9.5 min`) | `0.318 / 0.305` |
| `op10_2mm_no_suction` | `e9a038d17e` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `382 -> 1882 MHz` | `69 -> 73 °C` | `164 MiB` | `400.6 s` (`6.7 min`) | `0.223 / 0.208` |
| `op11_15mm_no_suction` | `ac4c672adb` | `2`, NVIDIA RTX A2000 12GB | `00000000:06:1B.0` | `210 -> 1882 MHz` | `63 -> 72 °C` | `356 MiB` | `1,743.5 s` (`29.1 min`) | `0.969 / 0.950` |
| `op10_15mm_no_suction` | — | — | — | — | — | — | skipped | — |

---

## 3. Frozen `RULES.md` Health Gates (Baseline vs `--no-wall-suction`)

| Case | `dp` (mm) | `c0_mult` | `N_fluid` | `max \|u\|` (m/s) | Peak `Ma` | `accept` / `deep` / `housing` / `runaways` | `ever_put_back` (`<=15%`) | `guard_impulse_ratio` (`<=5%`) | Actual Axis Torque Ratio | `steady_samples` (`>=10`) | `health_pass` |
| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | --- |
| `op10_2mm` (M1-121 base) | `2.0` | `2.0` | `91,440` | — | — | `true` / `0` / `0` / `0` | `5.41%` (`4,947`) | `14.25%` | `7.88%` | `>=10` | `false` (`guard_healthy`) |
| `op10_2mm_no_suction` | `2.0` | `2.5` | `91,440` | `27.12` | `0.0918` | `true` / `0` / `0` / `0` | `3.17%` (`2,903`) | `8.11%` | **`2.18%`** | `397` | `false` (`guard_healthy`) |
| `op11_2mm` (M1-121 base) | `2.0` | `2.0` | `91,440` | `33.09` | `0.0934` | `true` / `0` / `0` / `0` | `3.96%` (`3,624`) | `17.32%` | `15.30%` | `528` | `false` (`guard_healthy`) |
| `op11_2mm_no_suction` | `2.0` | `2.5` | `91,440` | `33.86` | `0.0764` | `true` / `0` / `0` / `0` | `2.37%` (`2,167`) | `6.48%` | **`0.83%`** | `595` | `false` (`guard_healthy`) |
| `op11_15mm` (v3 base) | `1.5` | `2.5` | `216,300` | `35.39` | `0.0799` | `true` / `0` / `0` / `0` | `3.80%` (`8,229`) | `12.82%` | `12.96%` | `793` | `false` (`guard_healthy`) |
| `op11_15mm_no_suction` | `1.5` | `2.5` | `216,300` | `32.70` | `0.0738` | `true` / `0` / `0` / `0` | **`1.57%`** (`3,404`) | **`5.08%`** | **`1.93%`** | `793` | `false` (`guard_healthy`) |

---

## 4. Fig. 7 Quantitative Comparison & `RULES.md` §4 Sensitivity Deltas

Basis: Liu et al. 2018 Fig. 7 (`OP-10`: `23.9 ± 14.0 W`, FVM `27.9 W`, `f_1 = 23.4%`; `OP-11`: `98.9 ± 21.5 W`, FVM `102.2 W`, `f_1 = 13.3%`; steady window `[0.20, 0.50] s`).

| Case | `P_1` (W) | `P_2` (W) | `P_total` (W) | `ΔP_total` vs Base | `f_1` (`10–30%`) | `Δf_1` | Fig. 7 `z`-score / Band | Guard Uses Ratio | `GPU-h/s` (wall) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| `op10_2mm` (M1-121 base) | `17.12` | `24.01` | `41.13` | — | `41.6%` | — | `+1.23` (`within_2sd`) | `1.000x` | `0.190` |
| `op10_2mm_no_suction` | `10.01` | `12.86` | **`22.87`** | **`-44.39%`** | `43.8%` | `+2.14 pp` | **`-0.07`** (`within_1sd`) | **`0.151x`** (`-84.9%`) | `0.223` |
| `op11_2mm` (M1-121 base) | `28.46` | `31.68` | `60.13` | — | `47.3%` | — | `-1.80` (`within_2sd`) | `1.000x` | `0.283` |
| `op11_2mm_no_suction` | `14.11` | `20.41` | **`34.52`** | **`-42.60%`** | `40.9%` | `-6.44 pp` | **`-2.99`** (`outside_2sd`) | **`0.098x`** (`-90.2%`) | `0.318` |
| `op11_15mm` (v3 base) | `25.54` | `43.92` | `69.46` | — | `36.8%` | — | `-1.37` (`within_2sd`) | `1.000x` | `1.060` |
| `op11_15mm_no_suction` | `12.70` | `16.61` | **`29.31`** | **`-57.81%`** | `43.3%` | `+6.56 pp` | **`-3.24`** (`outside_2sd`) | **`0.110x`** (`-89.0%`) | `0.969` |

---

## 5. Per-Body `wall_map_guard` Forensics (Baseline vs `--no-wall-suction`)

| Case / Body | `uses` (Base -> No-Suction, `Δ%`) | `\|J\|` (N·s, Base -> No-Suction) | `L_axis_z` (N·m·s, Base -> No-Suction) | `T_guard` mean (N·m, Base -> No-Suction) | `dE` (J, Base -> No-Suction) |
| --- | --- | --- | --- | --- | --- |
| `op10_2mm` / `housing` | `247,195 -> 684` (`-99.7%`) | `0.00185 -> 0.00001` | — | — | `-4.68e-5 -> -2.17e-8` |
| `op10_2mm` / `pinion` | `1,164,622 -> 122,972` (`-89.4%`) | `0.05091 -> 0.01604` | `+0.000336 -> -0.000402` | `+0.00067 -> -0.00080` | `-0.152 -> +0.094` |
| `op10_2mm` / `wheel` | `2,795,489 -> 509,631` (`-81.8%`) | `0.17062 -> 0.05408` | `-0.006975 -> -0.000712` | `-0.01395 -> -0.00142` | `-1.414 -> -0.166` |
| `op11_2mm` / `housing` | `234,324 -> 221` (`-99.9%`) | `0.00103 -> 0.00001` | — | — | `-4.15e-5 -> -1.81e-8` |
| `op11_2mm` / `pinion` | `946,362 -> 93,977` (`-90.1%`) | `0.04462 -> 0.01363` | `+0.000498 -> -0.000361` | `+0.00100 -> -0.00072` | `-0.333 -> +0.115` |
| `op11_2mm` / `wheel` | `3,080,867 -> 324,818` (`-89.5%`) | `0.21316 -> 0.04333` | `-0.013038 -> -0.000069` | `-0.02608 -> -0.00014` | `-3.898 -> -0.082` |
| `op11_15mm` / `housing` | `635,407 -> 3,342` (`-99.5%`) | `0.00404 -> 0.00001` | — | — | `-7.62e-5 -> -8.43e-8` |
| `op11_15mm` / `pinion` | `1,367,469 -> 100,339` (`-92.7%`) | `0.03219 -> 0.00554` | `+0.001129 -> -0.000051` | `+0.00226 -> -0.00010` | `-0.525 -> +0.011` |
| `op11_15mm` / `wheel` | `5,869,173 -> 759,125` (`-87.1%`) | `0.19434 -> 0.03203` | **`-0.012663 -> -0.000793`** | **`-0.02533 -> -0.00159`** | **`-3.702 -> -0.265`** |

- **`most_uses_of_one_particle` & `ever_put_back`:**
  - `op10_2mm`: `27,952 -> 6,159` (`-78.0%`), `ever_put_back`: `4,947 -> 2,903` (`-41.3%`).
  - `op11_2mm`: `67,029 -> 3,364` (`-95.0%`), `ever_put_back`: `3,624 -> 2,167` (`-40.2%`).
  - `op11_15mm`: `95,819 -> 4,867` (`-94.9%`), `ever_put_back`: `8,229 -> 3,404` (`-58.6%`).
- **Pinion `dE` & `L_axis_z` sign flip:** Across all three cases, removing wall suction flipped pinion guard `dE` from negative (`-0.15` to `-0.53 J`) to positive (`+0.01` to `+0.11 J`) and flipped pinion `L_axis_z` sign, exactly matching the `op03_15mm_no_suction` signature observed in Stage 1 v3 (PR #407).

---

## 6. 2D Spatial Oil-Distribution Slices (`t = 0.10, 0.30, 0.50 s`)

### `op11_2mm_no_suction`
![M1-036 OP-11 2.0 mm --no-wall-suction 2D XY/XZ oil distribution slices](op11_2mm_no_suction_slices.png)

### `op10_2mm_no_suction`
![M1-036 OP-10 2.0 mm --no-wall-suction 2D XY/XZ oil distribution slices](op10_2mm_no_suction_slices.png)

### `op11_15mm_no_suction`
![M1-036 OP-11 1.5 mm --no-wall-suction 2D XY/XZ oil distribution slices](op11_15mm_no_suction_slices.png)
