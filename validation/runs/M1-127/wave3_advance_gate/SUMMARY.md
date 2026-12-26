# M1-127 Step 2 Wave 3A — `1.5 mm` Full FZG Step 3 Advance Gate, `diag_disk_film_short` (`1.5/1.0 mm`) & Official 18-Case `small_set full`

> **Provenance:** LLM-built (`R26/A149`), not expert-reviewed. Executed on clean `main` (`664c6a2d8c00d2723c4cfe76d94bee3a9451dd45`, ledger `base_sha` `7030c945a9627d6b35ba60d44467d86b9af45413`) with **zero edits to `crates/` or `kernels/`** (release binary SHA-256 `3774aeca6c8aaca612f753913c6d4d4be304270817da1f42b679af3e5d56427f`; `cargo test --workspace` PASS; `cargo deny --locked check licenses` OK). All GPU runs executed on RTX A2000 12 GB (`GPU 2` & `GPU 4` via `gq`; zero RTX 3090 usage, zero paused GPU 3 usage). Machine-readable metrics + SHA-256 manifest of all raw outputs `> 100 kB` under `/work/particlesimulation-data/validation/runs/M1-127/wave3_advance_gate/`: [result.json](result.json).

---

## Executive Verdicts (Frozen `RULES.md` §1, §3, §4)

1. **`RULES.md` §3 Step 3 Advance Gate (`1.5 mm` FZG C-PT `OP-10 / OP-11 / OP-12`):** **`HOLD` (`advance_to_step3 = false`)** — do **not** launch full `1.0 mm` FZG Step 3 on `C1_shift=0.75 + C3a`:
   - `C1_shift=0.75 + C3a` passes **`9/9` health gates** on all 7 `1.5 mm` FZG runs (`260.0 MiB` peak VRAM) and **restores strictly monotonic wheel power `P_2`** (`38.21 < 40.00 < 43.70 W`, `P_2(OP-12)/P_2(OP-11) = 1.093` vs `0.761` `M1-036` baseline, `0.948` `C3a` standalone, `0.939` `C1_shift=0.50 + C3a`), lifting `OP-12` `P_total` by **`+34.9%`** (`55.69 -> 75.14 W`).
   - However, only `OP-11` lands within `±35%` of Liu 2018 Exp/CFD (`-24.6% / -27.0%`, `z = -1.13`), while `OP-10` overshoots (`+153.4%` vs Exp, `+117.0%` vs CFD) and `OP-12` remains **`-62.6%` / `-61.3%`** (`z = -4.01`) below Liu Exp/CFD. Pinion power share remains **`f_1 = 0.464` (`OP-11`) and `0.418` (`OP-12`)** (`> 0.28`), and `P_2(OP-12)/P_2(OP-11) = 1.093` (`< 2.2`).
2. **`RULES.md` §1 #3 Hard Veto (Official 18-Case `small_set full` on `C1_shift=0.75 + C3a`):** **`FAIL (VETOED)`** — critical finding missed by Wave 2 `small_set quick`:
   - **`36` passing checks (`< 39`)**, **`1` new stop** (`film_roll` stopped at step `26750`, `t = 0.8144 s`, `max |u| = 3.0063 m/s > 0.3 c_0 = 3.0 m/s`), **`3` new fails** (`film_thin`: `lost = 72` particles & `torque_error_pct = 63.67%`; `mixed_2mm`: `torque_nm = 0.12394 N·m`, `+3.84%` vs accepted `0.11936 N·m`), **`1` known-and-worse** (`couette_050`: `37.772%` vs `37.707%`), and **`jet_032`** unjudged (`clamped force not steady`). (`dam_5mm` exited `0` cleanly but was unjudged due to absent untracked `fig20_curves.csv` in this fresh checkout.)
   - **Root cause:** Lowering `shift_wall_tangent_within_spacings` from `3.0` to `0.75` unlocks inward wall-normal shifting inside `1–3 dp` thin rotating films (`film_roll`, `film_thin`), driving particles into the wall. **`C1_shift=0.75` must NOT be promoted globally** without free-surface / thin-film gating.
3. **`RULES.md` §4 Dead-End & Residual Rule:** **`NOT FORMALLY TRIGGERED` (`triggered = false`)**, because `OP-11/12` gap closure is `18.9% / 13.4%` (mean `16.1%`, below the `65%–80%` band) and `f_1 = 0.418–0.464 > 0.28` — **yet** the `PSSTATE` evacuation predicate IS confirmed: submerged wheel tooth troughs at `OP-12` are **`99.7%` evacuated (`0.28%` fill)** and side-face `fill_0 = 0.067`, confirming the single-phase vacuum-void centrifugal evacuation ceiling at `20.0 m/s` (deferred to `M2`).
4. **`diag_disk_film_short` (`1.5 mm` & `1.0 mm`, `M1-035` Baseline for Parallel Lane `R26/A150` `C5`):**
   - `C1_shift=0.75 + C3a` nearly **doubles `1.0 mm` collector rate** (`34.4 -> 66.35 mL/s`, **`+92.9%`**, `9/9` health) and lifts rising `face_film` flux **`8.94×`** (`0.8 -> 7.15 mL/s`), reversing the baseline `1.5 -> 1.0 mm` collapse (`62.30 -> 66.35 mL/s`). Because `66.35 mL/s < 130 mL/s`, the `RULES.md` §2 `C5` trigger is empirically confirmed.

---

## 1. Full `1.5 mm` FZG C-PT Step 3 Advance Gate (`t_end = 0.50 s`, Steady `[0.25, 0.50] s`)

References: Liu et al. (2018) Fig. 7 Exp / CFD — `OP-10`: `23.9 ± 14.0 / 27.9 W` (`f_1 = 0.233`), `OP-11`: `98.9 ± 21.5 / 102.2 W` (`f_1 = 0.133`), `OP-12`: `201.1 ± 31.4 / 194.2 W` (`f_1 = 0.150`). `M1-036` `1.5 mm` baselines: `OP-10 = 49.30 W`, `OP-11 = 68.89 W`, `OP-12 = 55.69 W`.

| OP | Variant | `P_1` [W] | `P_2` [W] | `P_total` [W] | `f_1` | vs `M1-036` Base | vs Liu Exp / CFD | `z`-score | Trough Fill | Side `fill_0` | Pinion Contact Share | Health | `GPU-h/s` | VRAM [MiB] |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| `OP-10` | `M1-036` Baseline | `19.55` | `29.75` | `49.30` | `0.397` | `0.0%` | `+106.3% / +76.7%` | `+1.81` | — | — | — | `9/9` | `0.661` | `356` |
| `OP-10` | **`C1_shift=0.75 + C3a`** | `22.35` | `38.21` | **`60.55`** | `0.369` | `+22.8%` | `+153.4% / +117.0%` | `+2.62` | `2.04%` | `0.090` | `41.4%` | **`9/9`** | `0.697` | `260` |
| `OP-11` | `M1-036` Baseline | `25.60` | `43.29` | `68.89` | `0.372` | `0.0%` | `-30.3% / -32.6%` | `-1.40` | — | — | — | `9/9` | `1.067` | `356` |
| `OP-11` | **`C1_shift=0.75 + C3a`** | `34.56` | `40.00` | **`74.56`** | `0.464` | `+8.2%` | **`-24.6% / -27.0%`** | `-1.13` | `0.56%` | `0.050` | `36.7%` | **`9/9`** | `1.062` | `260` |
| `OP-11` | `C3a` standalone (`shift=3.0`) | `28.69` | `41.63` | `70.32` | `0.408` | `+2.1%` | `-28.9% / -31.2%` | `-1.33` | `0.74%` | `0.062` | `43.9%` | **`9/9`** | `1.027` | `260` |
| `OP-11` | `C1_shift=0.50 + C3a` | `37.19` | `40.93` | `78.11` | `0.476` | `+13.4%` | `-21.0% / -23.6%` | `-0.97` | `1.20%` | `0.111` | `26.8%` | **`9/9`** | `1.030` | `260` |
| `OP-12` | `M1-036` Baseline | `22.76` | `32.93` | `55.69` | `0.409` | `0.0%` | `-72.3% / -71.3%` | `-4.63` | — | — | — | `9/9` | `1.281` | `356` |
| `OP-12` | **`C1_shift=0.75 + C3a`** | `31.43` | `43.70` | **`75.14`** | `0.418` | **`+34.9%`** | `-62.6% / -61.3%` | `-4.01` | `0.28%` | `0.067` | `24.5%` | **`9/9`** | `1.328` | `260` |
| `OP-12` | `C3a` standalone (`shift=3.0`) | `26.31` | `39.48` | `65.80` | `0.400` | `+18.2%` | `-67.3% / -66.1%` | `-4.31` | `0.46%` | `0.038` | `34.7%` | **`9/9`** | `1.303` | `260` |
| `OP-12` | `C1_shift=0.50 + C3a` | `28.49` | `38.44` | `66.93` | `0.426` | `+20.2%` | `-66.7% / -65.5%` | `-4.27` | `0.60%` | `0.106` | `22.8%` | **`9/9`** | `1.282` | `260` |

**High-speed `P_2` scaling (`P_2(OP-12) / P_2(OP-11)`):**
- `M1-036` baseline: `0.761` (inverted) · `C3a` standalone: `0.948` (inverted) · `C1_shift=0.50 + C3a`: `0.939` (inverted) · **`C1_shift=0.75 + C3a`: `1.093` (strictly monotonic `38.21 < 40.00 < 43.70 W`, but `< 2.2` Step 3 Advance Gate)**.

![M1-127 Wave 3A FZG C-PT 1.5 mm XY mid-plane slices at t = 0.50 s](slices_wave3_1p5mm.png)

---

## 2. `diag_disk_film_short` (`1.5 mm` & `1.0 mm`, `t_end = 0.80 s`, Steady `[0.40, 0.80] s`)

Reference: Leprince et al. (2012) F047 `177.5 ± 14.2 mL/s`; Wave 1 baselines `57.46 mL/s` (`1.5 mm`) and `34.4 mL/s` (`1.0 mm`).

| Spacing | Variant | Fluid `N` | Collector `Q` [mL/s] | vs Baseline | Rising `face_film` [mL/s] | Total Rising Flux [mL/s] | `delta_1` [mm] | `fill_0 / fill_1 / fill_2` | Health | `GPU-h/s` | VRAM [MiB] |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: |
| `1.5 mm` | Wave 1 Baseline | `807,514` | `57.46` | `0.0%` | `11.48` | `295.98` | `1.441` | `0.235 / 0.473 / 0.772` | `9/9` | — | `1,380` |
| `1.5 mm` | **`C1_shift=0.75 + C3a`** | `807,514` | **`62.30`** | **`+8.4%`** | **`22.71`** (`+97.8%`) | `246.57` | `1.489` | `0.226 / 0.325 / 0.617` | **`9/9`** | `0.841` | `772` |
| `1.0 mm` | Archived Baseline | `2,757,248` | `34.4` | `0.0%` | `0.8` | — | — | — | `9/9` | — | — |
| `1.0 mm` | **`C1_shift=0.75 + C3a`** | `2,757,248` | **`66.35`** | **`+92.9%`** | **`7.15`** (`+793.8%`) | `211.83` | `0.937` | `0.186 / 0.566 / 0.708` | **`9/9`** | `4.494` | `2,020` |

---

## 3. Official 18-Case `small_set full` Verdict (`C1_shift=0.75 + C3a`)

Executed via `run.py full` wrapper (`gq` lease `67cbfc0911`, exclusive GPU 4, plus CPU `wall-read` lease `0dc3433d14`), applying `shift_wall_tangent_within_spacings=0.75` and `wall_map_turbulent_wall_stress=true` to all 14 locked-scheme cases (`drain_n10` and `emitter_n10` keep their committed legacy options).

- **Counts:** **`36` passing** (`34` `passes` + `2` `passes, was failing`: `tank_h40.fastest_mm_s = 2.44 mm/s`, `rest_edges_4mm.sump_scatter_pa = 55.08 Pa`), **`4` `fails, known`** (`blob_flight`, `drain_n10`, `wall_read` ×2), **`3` `fails, new`**, **`1` `fails, known and worse`**, **`1` `stopped`**, **`7` `cannot be told`**.
- **Solver regressions (VETO under `RULES.md` §1 #3 & §3 #4):**
  - `film_roll`: **`stopped`** at step `26750` (`t = 0.8144 s`, `max |u| = 3.0063 m/s > 0.3 c_0 = 3.0 m/s`).
  - `film_thin`: **`2` new fails** — `torque_error_pct = 63.667%` (limit `<= 10%`) and `lost = 72 particles` (limit `0`).
  - `mixed_2mm`: **`1` new fail** — `torque_nm = 0.12394 N·m` (`+3.84%` vs `0.11936 N·m` accepted, limit `±2%`).
  - `jet_032`: **`cannot be told`** (3 figures unjudged: `clamped force not steady`).
  - `couette_050`: **`fails, known and worse`** (`torque_error_pct = 37.772%` vs `37.707%`).
- **Absent untracked reference data (reported as skipped, not a solver regression):**
  - `dam_5mm`: ran cleanly to `t = 0.560 s` (exit `0`, `max |u| = 5.482 m/s`), but `4` figures could not be judged because untracked `fig20_curves.csv` (`M1-075`) is absent in this fresh checkout.

---

## 4. Clause-by-Clause Frozen `RULES.md` §3 & §4 Scorecard & Next Action

| Rule / Clause | Threshold | Measured (`C1_shift=0.75 + C3a`) | Status |
| --- | --- | --- | --- |
| §1 #1 Zero `sm_86` spill | `0 B` | `0 B` (Wave 2A verified, zero kernel edits) | **PASS** |
| §1 #2 `mixed_2mm` speed | `<= 0.250 GPU-h/s` | `0.2296 GPU-h/s` scaled (`+1.6%` vs `0.226`) | **PASS** |
| §1 #3 `small_set full` | `>= 39` pass, `0` new fails, `0` stops | `36` pass, `3` new fails, `1` known-worse, `1` stop (`film_roll`) | **FAIL (VETO)** |
| §1 #4 Health gates | `9/9` on every FZG run | `9/9` on all `7/7` FZG & `2/2` disk-film runs | **PASS** |
| §3 #1 `P_total` `±35%` Liu | All 3 OPs (`1.5 mm`) | `OP-10` `+117%`, `OP-11` `-27%` (PASS), `OP-12` `-61%` | **FAIL** |
| §3 #2 Pinion share `f_1` | `<= 0.28` at `OP-11` & `OP-12` | `0.464` (`OP-11`), `0.418` (`OP-12`) | **FAIL** |
| §3 #3 Monotonic `P_2` & ratio | Monotonic, `P_2(12)/P_2(11) >= 2.2` | Monotonic (`38.21 < 40.00 < 43.70`), ratio `1.093 < 2.2` | **FAIL** |
| §4 Dead-End / Residual Rule | `65–80%` closure, `f_1 <= 0.28`, trough `< 10%` | Closure `16.1%` (NO), `f_1 > 0.28` (NO), trough `0.28%` (YES) | **NOT TRIGGERED** |

**Recommendation:** **HOLD** Step 3 full `1.0 mm` FZG validation. Do **not** promote `C1_shift=0.75` to the global default until thin-film / free-surface shifting is gated so `film_roll`, `film_thin`, and `jet_032` pass `small_set full`. `C3a` (`wall_map_turbulent_wall_stress`, `0 ULP` laminar) remains safe for opt-in/promotion pending a standalone `C3a` `small_set full` check; high-speed `OP-12` submerged trough evacuation (`0.28%` fill at `20.0 m/s`) confirms the single-phase vacuum-void boundary deferred to **M2**.
