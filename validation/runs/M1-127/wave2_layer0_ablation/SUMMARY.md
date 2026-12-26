# M1-127 Step 2 Wave 2B — Standalone `C1_shift` Screen & Zero-Code Layer-0 Evacuation Root-Cause Ablation

> **Provenance:** LLM-built (`R26/A147`), not expert-reviewed. Executed on clean `main` (`67e9a5e2a8194d4ed0c32a26ac3b8c09b1a88bb4`) with **zero edits to `crates/` or `kernels/`** (release binary SHA-256 `a988aff24df13f5ad0c17c10982a818dc70fe6d503f8aa9a0c37789665694caf`, `cargo test --workspace` PASS, `cargo deny --locked check licenses` OK). All GPU runs executed on RTX A2000 12 GB GPUs (`GPU 2` & `GPU 4` via `gq`; zero RTX 3090 usage, zero paused GPU 3 usage). Machine-readable summary & SHA-256 manifest of all 62 raw outputs `> 100 kB` under `/work/particlesimulation-data/validation/runs/M1-127/wave2_layer0_ablation/`: [result.json](result.json). Near-wall `0 < d < 3 dp` diagnostic tool: [diag_layer0.py](diag_layer0.py).

---

## Executive Verdicts

1. **Part A — Standalone `C1_shift` (`shift_wall_tangent_within_spacings = 0.75`, `riemann_shear_limiter = none`):** **KEEP for Wave 3 combined stack** (with `0.50` as a Wave 3 sensitivity).
   - **Zero runtime overhead:** Paired warm-card `mixed_2mm` (`reorder_every = 1000`, isolated GPU 4) measures **`0.25931`** vs `0.25847 GPU-h/s` paired default (**`+0.325%`**, equivalent to **`0.2267 GPU-h/s`** on the locked `0.226 GPU-h/s` GPU 2 baseline — well below the `<= 0.240` individual limit).
   - **Strong FZG torque/trough gains with `9/9` health everywhere:** Lifts `diag_wheel_only OP-11 1.5 mm` `P_2` by **`+83.1%`** (`31.21 -> 57.14 W`, trough fill **`2.33×`**; and **`+110.3%`** to `65.65 W` / `2.94×` trough fill at `0.50`), `OP-12 1.5 mm` `P_2` by **`+26.1%`** (`30.26 -> 38.16 W`), and full `diag_fzg_2mm_pair` `P_total` by **`+20.0%`** (`OP-11`) and **`+26.9%`** (`OP-12`), while passing all 4 `small_set quick` cases with `0` new fails and `0` new stops.
   - **Boundary:** Standalone `C1_shift` does NOT lower `f_1` (`0.43–0.49`, needs `C2`) nor restore `P_2(OP-12)/P_2(OP-11) >= 2.0` (needs `C3`), and leaves `diag_disk_film_short 1.5 mm` collector `Q` essentially flat (`+1.13%`, `57.46 -> 58.11 mL/s`) even though rising `face_film` flux increases `+34.8%` (`11.48 -> 15.48 mL/s`).

2. **Part B — Empirical Root-Cause Verdict on Near-Wall `Layer-0` Evacuation:**
   - **Primary bulk evacuation driver:** **Centrifugal radial pumping under single-phase vacuum-void WCSPH (zero atmospheric refill pressure).** In `diag_shear_bl 1.5 mm` at `t = 0.40 s`, `44.8%` of all fluid is slung above `y = h_oil` and only `6.7%` remains inside the submerged disk radius `r < R`; none of the 5 single-factor solver ablations raises `diag_shear_bl` `fill_0` above `0.057` or `diag_wheel_only` side-face `fill_0` above `0.113`.
   - **Secondary sub-`dp` steric barrier (`wall_map_pinch_relief` `dp_bar` at `d < 0.35 dp`):** Disabling `wall_map_pinch_relief` boosts the inner half-spacing `[0–0.5 dp]` by **`7.0×`** on `diag_shear_bl` (`0.0013 -> 0.0088`) and **`2.33×`** on `diag_wheel_only` (`0.0100 -> 0.0233`, trough fill `1.89×`), confirming `dp_bar` actively suppresses sub-`dp` occupation — but it is secondary (`fill_0` remains `< 0.09`).
   - **Protective mechanisms confirmed (do NOT disable):**
     - **Wall tensile suction (`wall_pressure_non_negative = false`, default):** Turning it off cuts `diag_shear_bl` `fill_0` **`3.0×`** (`0.0450 -> 0.0150`) and **collapses `diag_wheel_only OP-11` `P_2` by `-74.1%` (`31.21 -> 8.09 W`)** with tooth troughs dropping to **`0.00000`**.
     - **Particle shifting (`particle_shifting = 2.0`):** On the thin-gap `diag_shear_bl`, turning shifting off collapses `fill_0 / fill_1 / fill_2` to `0.0056 / 0.0013 / 0.0006` (`u_r0 = +1.12 m/s`); on `diag_wheel_only`, restricting tangent-only projection to `d < 0.75 dp` (`C1_shift`) outperforms both `default` and `no_shifting` (`57.14 W` vs `31.21 W` / `41.26 W`) by unlocking wall-normal refill for `d >= 0.75 dp` (`p_0` rises from `-0.121` to `+0.589 kPa`).
   - **Falsified hypotheses:** Neither `density_reset_two_sided` (`fill_0`: `0.0450 -> 0.0412`) nor `riemann_dissipation_limiter` (full `beta = 1` worsens `fill_0` to `0.0369` and halves `fill_2` to `0.0812`) drives `Layer-0` evacuation.

---

## 1. Part A — Standalone `C1_shift` Across All 4 Diagnostic Cases, `mixed_2mm` & `small_set quick`

### A. Throughput & Regression (`RULES.md` §1)

| Check | Paired Default | Standalone `C1_shift = 0.75` | Delta / Status |
| --- | ---: | ---: | --- |
| Paired warm-card `mixed_2mm` (GPU 4 isolated, `reorder_every=1000`) | `0.25847 GPU-h/s` (`33.07 M psps`) | **`0.25931 GPU-h/s`** (`32.97 M psps`) | **`+0.325%`** (`0.2267` scaled on GPU 2 `<= 0.240`, **PASS**) |
| `small_set quick` (`rest_4mm`, `ring_2mm`, `splash_4mm`, `mixed_2mm`) | `0` new fails, `0` stops | **`0` new fails, `0` stops** | `rest` guard `0`; `ring` `D_14ms=0.9247`, `oil_inside_gap=true`; `splash` `runaways=0`, `put_back=0%`; `mixed` `ledger=true`, `runaways=4` |

### B. `diag_wheel_only` (`1.5 mm`, `t_end = 0.25 s`, steady `0.10–0.25 s`) & `diag_fzg_2mm_pair` (`2.0 mm`, `t_end = 0.35 s`, steady `0.15–0.35 s`)

| Case | Variant | `P_1` (W) | `P_2` (W) | `P_total` (W) | `f_1` | Delta `P_2` / `P_total` vs Baseline | Trough Fill | Health |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `diag_wheel_only` `OP-11 1.5 mm` | Baseline (`wave1`) | — | `31.21` | `31.21` | — | `0.0%` | `0.00833` | `9/9` |
| `diag_wheel_only` `OP-11 1.5 mm` | `C1a + C1_shift` (`wave1_c1`) | — | `43.09` | `43.09` | — | `+38.1%` | `0.01897` | `9/9` |
| `diag_wheel_only` `OP-11 1.5 mm` | **`C1_shift = 0.75`** | — | **`57.14`** | **`57.14`** | — | **`+83.1%`** | **`0.01943` (`2.33×`)** | **`9/9`** |
| `diag_wheel_only` `OP-11 1.5 mm` | **`C1_shift = 0.50`** | — | **`65.65`** | **`65.65`** | — | **`+110.3%`** | **`0.02452` (`2.94×`)** | **`9/9`** |
| `diag_wheel_only` `OP-12 1.5 mm` | Baseline (`wave1`) | — | `30.26` | `30.26` | — | `0.0%` | `0.00648` | `9/9` |
| `diag_wheel_only` `OP-12 1.5 mm` | **`C1_shift = 0.75`** | — | **`38.16`** | **`38.16`** | — | **`+26.1%`** | **`0.01018` (`1.57×`)** | **`9/9`** |
| `diag_fzg_2mm_pair` `OP-11 2.0 mm` | Baseline (`wave1`) | `23.77` | `27.34` | `51.12` | `0.4651` | `0.0%` | `0.00768` | `9/9` |
| `diag_fzg_2mm_pair` `OP-11 2.0 mm` | **`C1_shift = 0.75`** | `30.24` | `31.09` | **`61.33`** | `0.4931` | **`+13.7%` / `+20.0%`** | **`0.01316` (`1.71×`)** | **`9/9`** |
| `diag_fzg_2mm_pair` `OP-12 2.0 mm` | Baseline (`wave1`) | `20.06` | `26.56` | `46.62` | `0.4303` | `0.0%` | `0.00000` | `9/9` |
| `diag_fzg_2mm_pair` `OP-12 2.0 mm` | **`C1_shift = 0.75`** | `25.53` | `33.64` | **`59.17`** | `0.4315` | **`+26.7%` / `+26.9%`** | **`0.00329`** | **`9/9`** |

### C. `diag_shear_bl` (`2.0 / 1.5 / 1.0 mm`, `t_end = 0.40 s`) & `diag_disk_film_short` (`1.5 mm`, `t_end = 0.80 s`)

| Case / Metric | Baseline (`wave1`) | `C1a + C1_shift` (`wave1_c1`) | Standalone `C1_shift = 0.75` |
| --- | ---: | ---: | ---: |
| `diag_shear_bl` `fill_0` (`2.0 / 1.5 / 1.0 mm`) | `0.0589 / 0.0450 / 0.0183` | `0.0422 / 0.0444 / 0.0192` | `0.0211 / 0.0406 / 0.0156` |
| `diag_shear_bl` `delta_1` (`2.0 / 1.5 / 1.0 mm`, mm) | `1.571 / 1.533 / 0.770` (`40.4%` dev) | `1.092 / 1.546 / 0.995` (`27.7%` dev) | `1.039 / 1.433 / 0.905` (`27.3%` dev) |
| `diag_disk_film_short 1.5 mm` Collector `Q` (`0.40–0.80 s`) | `57.46 mL/s` | `76.60 mL/s` (`+33.3%`) | **`58.11 mL/s`** (`+1.13%`, `9/9` health) |
| `diag_disk_film_short 1.5 mm` Rising `face_film` / Total flux | `11.48 / 295.98 mL/s` | `1.86 / 316.35 mL/s` | **`15.48` (`+34.8%`) / `289.71 mL/s`** |
| `diag_disk_film_short 1.5 mm` Full-sump `fill_0 / fill_1 / fill_2` | `0.2351 / 0.4725 / 0.7722` | `0.2406 / 0.4309 / 0.6453` | `0.2155 / 0.3784 / 0.6016` |

---

## 2. Part B — Zero-Code Single-Factor `Layer-0` Evacuation Ablation

### A. 5-Factor Ablation on `diag_shear_bl 1.5 mm` (`t = 0.40 s`, `speed_guard_fraction = 0.3`)

| Ablation Variant | `fill_0` | `[0–0.5 dp]` | `[0.5–1 dp]` | `fill_1` | `fill_2` | `delta_1` (mm) | `u_r0` (m/s) | `p_0` (kPa) | Fluid `r < R` (sub) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Baseline** (`wave1`) | `0.0450` | `0.0013` | `0.0887` | `0.1018` | `0.1575` | `1.533` | `+0.047` | `+0.149` | `6.7%` |
| **`no_pinch_relief`** (`wall_map_pinch_relief=false`) | **`0.0569`** | **`0.0088` (`7.0×`)** | `0.1050` | `0.1431` | `0.1881` | `1.581` | `+0.052` | `+0.352` | `8.0%` |
| **`no_shifting`** (`particle_shifting=0`) | **`0.0056`** | `0.0100` | `0.0013` | **`0.0013`** | **`0.0006`** | `0.724` | **`+1.121`** | `-0.184` | **`1.0%`** |
| **`no_density_reset`** (`density_reset_interval_steps=0`) | `0.0412` | `0.0025` | `0.0800` | `0.1337` | `0.1606` | `1.452` | `-0.067` | `+0.196` | `7.3%` |
| **`wall_p_nonneg`** (`wall_pressure_non_negative=true`) | **`0.0150`** | `0.0013` | `0.0287` | `0.0881` | `0.1037` | `1.309` | **`+0.443`** | `+0.150` | `5.5%` |
| **`no_riemann_limiter`** (`riemann_dissipation_limiter=false`) | `0.0369` | `0.0075` | `0.0662` | `0.0731` | `0.0812` | `0.843` | `-0.002` | `-0.184` | `3.7%` |

### B. Top-3 Follow-Up Ablations on `diag_wheel_only OP-11 1.5 mm` (`t = 0.25 s`, steady `0.10–0.25 s`)

| Variant | `P_2` (W) | Health | Trough Fill | Dense (`ksum>=0.85`) | Side `fill_0` | `[0–0.5 dp]` | Side `fill_1` | Side `fill_2` | `p_0` (kPa) |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Baseline** (`wave1`) | `31.21` | `9/9` | `0.00833` | `0.4438` | `0.0882` | `0.0100` | `0.5788` | `0.6803` | `-0.121` |
| **`C1_shift = 0.75`** | **`57.14`** | `9/9` | **`0.01943`** | `0.3167` | `0.1048` | `0.0266` | `0.5040` | **`0.8615`** | **`+0.589`** |
| **`C1_shift = 0.50`** | **`65.65`** | `9/9` | **`0.02452`** | `0.3215` | `0.0865` | **`0.0798`** | `0.2711` | `0.7418` | `-0.095` |
| **`no_pinch_relief`** | `32.62` | `9/9` | `0.01573` | `0.4639` | `0.0898` | `0.0233` | `0.5888` | `0.7684` | `-0.262` |
| **`no_shifting`** | `41.26` | `9/9` | `0.01990` | **`0.8752`** | `0.1131` | `0.0033` | `0.6603` | `0.5006` | `-0.488` |
| **`wall_p_nonneg`** | **`8.09`** | `9/9` | **`0.00000`** | `0.4346` | `0.0815` | **`0.0000`** | `0.9297` | `0.7218` | `+0.058` |

![M1-127 Wave 2B diag_wheel_only OP-11 1.5 mm 2D spatial particle slices](slices_wave2_layer0.png)

---

## 3. Implications for Wave 3 Combined Stack

1. **Include standalone `C1_shift` (`shift_wall_tangent_within_spacings = 0.75`, test `0.50` sensitivity)** alongside `C2` (`ksum` splash gate) and `C3` (turbulent wall-fn / SPS-LES) in Wave 3: it provides `+20%–+83%` FZG wheel power and `1.6×–2.3×` trough refill at `+0.33%` runtime cost with `9/9` health.
2. **Do NOT spend Wave 3 chasing a single-phase "Layer-0 cure" on `diag_shear_bl`:** Wave 1B + Wave 2B jointly falsify fluid-fluid Riemann shear-dilatancy, `density_reset_two_sided`, `particle_shifting`, and `wall_pressure_non_negative` as causes of bulk `Layer-0` evacuation. The remaining `~90%` evacuation of the fast-spinning disk gap and tooth troughs is centrifugal pumping without atmospheric pressure (`M2` two-phase boundary per `RULES.md` §4), with `wall_map_pinch_relief` `dp_bar` acting only as a secondary sub-`0.5 dp` steric barrier.
