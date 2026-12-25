# M1-127 Parallel A2000 Experiment Blueprint (`RUNPLAN.md` — Draft)

> **Status:** `DRAFT — READY TO FREEZE` (paired with `RULES.md` and `DESIGN_PLAN.md`; executes immediately after `M1-123` Stage 2 closes).
> **GPU Policy:** Strictly RTX A2000 12 GB (`gq run -c gpu.a2000`, parallel across usable A2000 GPU 2 & GPU 4; zero 3090 usage). All diagnostic cases are sized to finish in `1.5–13 min` per run (`~3.0 wall-h` total across Waves 1–4).

---

## 1. Four Compact Fast-Running Diagnostic Small Cases

Instead of burning multi-hour `1.0 mm` full-gearbox runs on every idea, all candidates (`C1`–`C5`) are screened on 4 targeted, fast-running diagnostic cases:

1. **`diag_shear_bl` (`1.5–2.5 min` per run on A2000):**
   - **Geometry:** Narrow `M1-035` smooth-disk submerged sector / compact box (`2.0 / 1.5 / 1.0 mm`, `t_end = 0.40 s`, `omega = 104.72 rad/s`, `nu = 117 mm²/s`).
   - **Purpose:** Directly tests **Root Cause #1 (`C1`)** — measures `Layer-0` fill fraction `fill_0`, `u_theta(d)/v_disk` vs physical `d [mm]` and `d/dp`, and displacement thickness `delta_1` across `2.0 -> 1.5 -> 1.0 mm`.
2. **`diag_wheel_only` (`2.5–4.5 min` at `1.5 mm`; `~7 min` narrow-width `0.5 mm` probe):**
   - **Geometry:** Single FZG C-PT wheel (`z = 24`, `d_a = 118.4 mm`, `b = 14 mm`) in a compact half-width housing (`150 × 171 × 56 mm`, `h_oil = 53.3 mm`, `FVA3 40 °C`, `t_end = 0.25 s`, `ramp = 0.03 s`) at `OP-11` (`15.7 m/s`) and `OP-12` (`20.0 m/s`), plus an optional narrow `0.5 mm` slice probe (`z = 28 mm` periodic/narrow `24 mm` box) to isolate pure spatial resolution from physics.
   - **Purpose:** Directly tests **Root Causes #1 & #3 (`C1`, `C3`)** on wheel side-face `fill_0`, submerged tooth-trough refill, and `P_2(OP-12) / P_2(OP-11)` turbulent scaling with zero pinion-mesh contamination.
3. **`diag_fzg_2mm_pair` (`2.6–5.0 min` at `2.0 mm`; `11–13 min` at `1.5 mm`):**
   - **Geometry:** Full FZG C-PT pinion + wheel pair (`t_end = 0.35 s`, steady window `0.15–0.35 s`) at `OP-10 / OP-11 / OP-12`.
   - **Purpose:** Directly tests **Root Cause #2 (`C2`)** (`P_1`, `f_1` reduction), **Root Cause #4 (`C4`)** (2×2 housing `260×171×56` vs `210×175×56` × shaftless vs hubs/shafts sensitivity), and the **Step 3 Advance Gate** at `1.5 mm`.
4. **`diag_disk_film_short` (`3–5 min` per run on A2000):**
   - **Geometry:** Compact `M1-035` smooth disk + collector window (`1.0 mm`, `t_end = 0.80 s`, `ramp = 0.10 s`, steady rising-flux & early collector window `0.40–0.80 s`).
   - **Purpose:** Directly tests **Root Causes #1 & #5 (`C1`, `C5`)** on `1.0 mm` meniscus emergence, `face_film` rising flux (`0.8 mL/s` baseline), and collector capture rate (`34.4 mL/s` baseline).

---

## 2. Four-Wave Parallel A2000 Execution Plan (`~3.0 wall-h` Total)

All runs submit via `gq run -c gpu.a2000` so GPU 2 and GPU 4 execute two independent lanes simultaneously.

### Wave 1 — Baseline Calibration & `C1` (`C1a` Balsara vs `C1b` MUSCL) + `C4` Geometry (~45 wall-min)
- **GPU A (`C1` shear-clean Riemann screen):**
  1. `diag_shear_bl` baseline vs `C1a_balsara` vs `C1b_muscl` (`2.0 / 1.5 / 1.0 mm`, `~15 min` total) + `diag_disk_film_short` `1.0 mm` (`C1a`, `C1b`, `~10 min`).
  2. `diag_wheel_only` `OP-11 1.5 mm` (`baseline`, `C1a`, `C1b`, `~12 min`) + `mixed_2mm` throughput & `ptxas` `0 B` spill check (`~5 min`).
- **GPU B (`C4` geometry sensitivity + `0.5 mm` resolution probe):**
  1. `diag_fzg_2mm_pair` `OP-11 2.0 mm` 2×2 geometry matrix (`260×171×56` vs `210×175×56` × shaftless vs hubs/shafts, `4 × 4 min = 16 min`).
  2. `diag_wheel_only` narrow `0.5 mm` baseline probe (`OP-11`, `~7 min`) to establish the pure-resolution asymptote.
  3. `diag_fzg_2mm_pair` `OP-11 2.0 mm` `C2_ksum_splash_gate` standalone (`~4 min`) + `diag_wheel_only` `C2` (`~4 min`).
- **Wave 1 Decision Gate:** Pick `C1` winner (`C1a` vs `C1b` per `RULES.md` §2) and verify `C2` passes pinion `f_1` drop without hurting dense wheel drag.

### Wave 2 — `C3` (`SPS-LES` + High-`Re_d` Wall Stress) & `C1+C2+C3` Pairwise Combination (~45 wall-min)
- **GPU A:** `diag_wheel_only` `OP-11` & `OP-12` `1.5 mm` with `C1_win`, `C1_win + C3`, and `C1_win + C2 + C3` (`6 × 4 min = 24 min`) + `mixed_2mm` throughput check (`~5 min`).
- **GPU B:** `diag_fzg_2mm_pair` `OP-11` & `OP-12` `2.0 mm` with `C1_win + C2` and `C1_win + C2 + C3` (`4 × 4 min = 16 min`) + `small_set` full 40-case regression check (`~15 min`).
- **Wave 2 Decision Gate:** Confirm `C1_win + C2 + C3` passes `small_set >= 39`, `mixed_2mm <= 0.250 GPU-h/s`, and `P_2(OP-12) / P_2(OP-11) >= 2.0`.

### Wave 3 — Conditional `C5` (`M1-035` Capillary Cohesion) & `1.5 mm` Full FZG Advance Gate (~50 wall-min)
- **GPU A:** Full `1.5 mm` FZG `OP-10 / OP-11 / OP-12` (`t_end = 0.50 s`, `3 × 13 min = 39 min`) with the winning `C1_win + C2 + C3` stack (and `C4` sensitivity if warranted).
- **GPU B:**
  - If `C1_win` left `diag_disk_film_short` `1.0 mm` `< 130 mL/s`: test `C1_win + C5` on `diag_disk_film_short` (`~5 min`), `diag_shear_bl` (`~4 min`), `diag_fzg_2mm_pair` `OP-11` (`~4 min`), and `mixed_2mm` (`~5 min`).
  - Run full `small_set` (`~15 min`) on the final combined stack.
- **Wave 3 Decision Gate (Step 3 Advance Gate — `RULES.md` §3):**
  - `1.5 mm` `OP-10/11/12` within `±35%` of Liu 2018 Fig. 7 / CFD, `f_1 <= 0.28` at `OP-11/12`, `P_2(OP-12) >= 2.2 × P_2(OP-11)`, `small_set >= 39`, `mixed_2mm <= 0.250 GPU-h/s`.
  - If triggered, apply `RULES.md` §4 Dead-End / Residual Rule before committing Step 3 GPU budget.

### Wave 4 — Step 3 Full `1.0 mm` Validation (Only After Wave 3 Advance Gate Passes)
- **GPU A & GPU B in parallel (`gq run -c gpu.a2000`):**
  1. FZG C-PT `1.0 mm`: `OP-10`, `OP-11`, `OP-12` (`t_end = 0.50 s`, `3 legs` each) + `OP-03` (`t_end = 1.00 s`) — full Liu 2018 Fig. 7 + `9/9` health-gate verification.
  2. `M1-035` smooth disk `1.0 mm` (`t_end = 3.00 s`) + `1.5 mm` / `2.0 mm` convergence check against Leprince et al. (2012) F047 (`177.5 ± 14.2 mL/s`).
  3. Final locked `small_set` + `mixed_2mm` North Star measurement (`<= 0.250 GPU-h/s`) and `review/index.html` update with 2D particle slices.
