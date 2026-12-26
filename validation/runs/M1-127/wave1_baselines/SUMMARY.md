# M1-127 Step 2 Wave 1A — Default-Stack Diagnostic Baselines, `C4` Housing Sensitivity & `0.5 mm` Resolution Probe

**Authorship & provenance:** LLM-built (`R26/A144`), not expert-reviewed. Executed on the clean post-`M1-123` promoted Decision 0038 default stack at git revision `2b53172106d7` with **zero edits to `crates/` or `kernels/`** (release binary SHA-256 `531fd66fcd65631f4b46f23475ecb183af10e05c2257a4e681a0d225b935fa49`). All 11 runs executed on RTX A2000 12 GB GPUs (`GPU 2` & `GPU 4` via `gq run -c gpu.a2000:4GB/6GB`; zero RTX 3090 usage, zero paused GPU 3 usage). Machine-readable summary & full SHA-256 manifest of all raw outputs `> 100 kB` under `/work/particlesimulation-data/validation/runs/M1-127/wave1_baselines/`: [result.json](result.json).

> **Execution notes:**
> 1. `diag_shear_bl_2mm` at default `speed_guard_fraction = 0.1` aborted at step 5,483 (`max |u| = 10.83 m/s > 0.1 c_0 = 10.0 m/s`) because `diag_shear_bl` has no circulation runaway-exclusion pool. All three `diag_shear_bl` baseline runs were executed with `--with speed_guard_fraction=0.3` (matching `small_set` `film_roll` / `couette`, zero code edits).
> 2. `gq` co-scheduled 2–3 fractional-VRAM (`4GB`/`6GB`) leases per A2000 card simultaneously, so reported `wall_time_s` and `GPU-h/s` in [result.json](result.json) include shared-card time-slicing rather than isolated single-job throughput.

---

## 1. `diag_shear_bl` Baseline Sweep (`2.0 / 1.5 / 1.0 mm`, `t_end = 0.40 s`) — Reference for `C1`

Basis: compact smooth-disk box (`166×166×26 mm`, `R = 75 mm`, `omega = 104.72 rad/s`, `nu = 117 mm²/s`), `PSSTATE` snapshot at `t = 0.40 s`, evaluated with `analyse_waves.py --mode diag_shear_bl` (`gq` lease `ea9bb9cde4`, GPU 2).

| Case | `dp` (mm) | Fluid `N` | `fill_0` | `fill_1` | `fill_2` | `delta_1` (mm) | `delta_2` (mm) | Peak VRAM (MiB) | Acceptance |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `diag_shear_bl_2mm` | 2.0 | 14,378 | **0.0589** | 0.1755 | 0.2022 | **1.571** | 1.125 | 68.0 | PASS |
| `diag_shear_bl_1p5mm` | 1.5 | 36,441 | **0.0450** | 0.1018 | 0.1575 | **1.533** | 0.993 | 132.0 | PASS |
| `diag_shear_bl_1mm` | 1.0 | 121,452 | **0.0183** | 0.0939 | 0.1386 | **0.770** | 0.512 | 260.0 | PASS |

- **Convergence check (`RULES.md` §2):** `delta_1` mean = `1.291 mm`, max deviation from mean = **`40.37%`** (spread `62.03%`, **fails** `<= 20%` convergence). `fill_0` collapses `3.2×` (`0.0589 -> 0.0183`) from `2.0` to `1.0 mm`, directly quantifying Root Cause #1 (`d/dp` grid-locking & Layer-0 evacuation) on the promoted default stack.

![diag_shear_bl 2.0 mm vs 1.0 mm xy mid-plane](slices_diag_shear_bl.png)

---

## 2. `diag_wheel_only` `1.5 mm` Baseline & `0.5 mm` Narrow Pure-Resolution Probe (`OP-11` / `OP-12`) — Reference for `C1`, `C2`, `C3`

Basis: single FZG C-PT wheel (`z = 24`, `d_a = 118.4 mm`, `b = 14 mm`, `FVA3 40 °C`), `150×171×56 mm` box at `1.5 mm` (`t_end = 0.25 s`, steady window `[0.10, 0.25] s`, lease `d7ce5f14ca`, GPU 2) and `150×171×24 mm` narrow box at `0.5 mm` (`t_end = 0.05 s`, post-ramp window `[0.03, 0.05] s`, lease `a9a8bb8f41`, GPU 4). Reference: Liu et al. (2018) CFD wheel power `P_2 = 88.7 W` (`OP-11`) and `165.1 W` (`OP-12`), ratio `1.861×`.

| Case | `dp` (mm) | Window (s) | Fluid `N` | `P_2` (W) | `T_2` (N·m) | Health | Side-face `fill_0` | Trough fill | Dense frac (`ksum >= 0.85`) | Peak VRAM (MiB) |
| --- | ---: | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| `diag_wheel_only_op11_1p5mm` | 1.5 | `[0.10, 0.25]` | 122,426 | **31.21** | 0.10902 | `9/9` | **0.0882** | **0.00833** | 0.4438 | 1,299.1 |
| `diag_wheel_only_op12_1p5mm` | 1.5 | `[0.10, 0.25]` | 122,426 | **30.26** | 0.08296 | `9/9` | **0.0366** | **0.00648** | 0.2691 | 431.1 |
| `diag_wheel_only_op11_1p5mm` *(early window)* | 1.5 | `[0.03, 0.05]` | 122,426 | **16.96** | 0.05923 | `9/9` | — | — | — | 1,299.1 |
| `diag_wheel_only_op11_narrow_0p5mm` | 0.5 | `[0.03, 0.05]` | 1,364,684 | **4.33** | 0.01513 | `9/9` | **0.0000** | **0.00286** | 0.4654 | 1,188.0 |

- **High-speed scaling (`1.5 mm`):** `P_2(OP-12) / P_2(OP-11) = 0.9695` (vs Liu CFD `1.861×` and `RULES.md` `>= 2.0×`). Going from `15.7` to `20.0 m/s` halves wheel side-face `fill_0` (`0.0882 -> 0.0366`) and cuts dense-submerged fraction (`0.444 -> 0.269`).
- **Pure-resolution asymptote (`0.5 mm` vs `1.5 mm` on identical `[0.03, 0.05] s` window):** Refining `3×` to `0.5 mm` (`1.36 M` particles, `1,188 MiB` VRAM) **reduces** `P_2` from `16.96 W` to `4.33 W` (`0.256×`), leaves submerged tooth troughs **`99.7%` empty** (`trough_fill = 0.00286`), and completely evacuates wheel web side-face Layer-0 (`fill_0 = 0.0000`, `0 / 5,411` expected particles; `fill_1 = 0.0000`; `fill_2 = 0.0009`). This proves the drag deficit is a **physics/solver defect (`C1`–`C3` + aeration)** rather than spatial under-resolution.

![diag_wheel_only OP-11 1.5 mm vs 0.5 mm xy mid-plane](slices_wheel_1p5_vs_0p5.png)

---

## 3. `C4` Housing Geometry Sensitivity (`diag_fzg_2mm_pair`, `2.0 mm`, `OP-11` & `OP-12`)

Basis: full FZG C-PT pinion + wheel pair (`dp = 2.0 mm`, `t_end = 0.35 s`, steady window `[0.15, 0.35] s`, lease `b28fc48001`, GPU 4), comparing `baseline` (`260×171×56 mm`, Hildebrand 2022) vs `compact` (`210×175×56 mm`, Murthy et al. 2025 Sec. 3.1). Strictly diagnostic per frozen `RULES.md` §2. Reference: Liu et al. (2018) Exp / CFD `P_total` = `98.9 / 102.2 W` (`OP-11`, CFD `f_1 = 0.133`) and `201.1 / 194.2 W` (`OP-12`, CFD `f_1 = 0.150`).

| Case | Housing (mm) | Fluid `N` | `P_1` (W) | `P_2` (W) | `P_total` (W) | `f_1` | Health | Trough fill | Peak VRAM (MiB) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| `OP-11` `baseline` | `260×171×56` | 91,440 | 23.77 | 27.34 | **51.12** | 0.4651 | `9/9` | 0.00768 | 1,423.2 |
| `OP-11` `compact` | `210×175×56` | 76,180 | 27.93 | 32.86 | **60.80** | 0.4595 | `9/9` | 0.00877 | 132.0 |
| *`OP-11` `baseline -> compact` delta* | — | `-16.7%` | **`+17.5%`** | **`+20.2%`** | **`+18.9%`** | `-0.56 pp` | — | `+0.0011` | — |
| `OP-12` `baseline` | `260×171×56` | 91,440 | 20.06 | 26.56 | **46.62** | 0.4303 | `9/9` | 0.00000 | 132.0 |
| `OP-12` `compact` | `210×175×56` | 76,180 | 21.87 | 27.33 | **49.20** | 0.4445 | `9/9` | 0.00110 | 132.1 |
| *`OP-12` `baseline -> compact` delta* | — | `-16.7%` | **`+9.0%`** | **`+2.9%`** | **`+5.5%`** | `+1.42 pp` | — | `+0.0011` | — |

- **Diagnostic conclusion:** Compacting the housing adds `+18.9%` (`+9.68 W`) at `OP-11` and `+5.5%` (`+2.58 W`) at `OP-12`, but leaves `f_1` (`0.43–0.47` vs CFD `0.13–0.15`), inverted speed scaling (`P_total(OP-12) < P_total(OP-11)`), and `< 1%` submerged trough fill unchanged. Housing width is a secondary geometric sensitivity, not the primary cause of the FZG deficit.

![C4 housing sensitivity OP-11 2.0 mm baseline vs compact xy mid-plane](slices_c4_housing_op11_2mm.png)

---

## 4. `diag_disk_film_short` `1.5 mm` Baseline (`t_end = 0.80 s`) — Reference for `C1` & `C5`

Basis: `M1-035` smooth disk + collector (`394×266×104 mm`, `dp = 1.5 mm`, `807,514` fluid particles, `t_end = 0.80 s`, steady collector window `[0.40, 0.80] s`, lease `bc396570e5`, GPU 2). Reference: Leprince et al. (2012) F047 `177.5 ± 14.2 mL/s`; archived `M1-035` `1.0 mm` baseline `34.68 mL/s`.

| Case | `dp` (mm) | Fluid `N` | Collector `Q` `[0.40, 0.80 s]` (mL/s) | Rising `face_film` flux (mL/s) | Total rising flux (mL/s) | `face_sub delta_1` (mm) | Health | Peak VRAM (MiB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| `diag_disk_film_short_1p5mm` | 1.5 | 807,514 | **57.46** | **11.48** | 295.98 | 1.441 | `9/9` | 1,380.0 |
| *Archived `M1-035` `1.0 mm` reference* | 1.0 | 2,757,248 | *34.68* | *0.8* | — | — | — | — |

- Collector capture rate drops from `57.46 mL/s` at `1.5 mm` to `34.68 mL/s` at `1.0 mm` (both far below `177.5 mL/s`), matching the same Layer-0 evacuation seen in `diag_shear_bl` and `diag_wheel_only`.

![diag_disk_film_short 1.5 mm t=0.40s and t=0.80s xy mid-plane](slices_disk_film_1p5mm.png)
