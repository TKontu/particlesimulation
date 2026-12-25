# M1-127 Rules — `FROZEN` (Post-`M1-123`)

> **Status:** **`FROZEN`** (authored in `R26/A141` Step 1, frozen in supervised round 77 at `main` `0c427849893dc227b959e1494766d0c2985fc983` after `M1-123` closed and before any `M1-127` GPU run launched; zero threshold edits).
> **Authority:** Operator ruling `fzg-physics-precision` (`2026-12-25T11:51Z`), Decision 0032 (small-cases & speed first), Decision 0033 (cost of a trusted second), Decision 0036 (burn-down mode), Decision 0037 (engineering quality bar).

---

## 1. Hard Performance & Stability Veto (Non-Negotiable for Every Candidate)

Any candidate (`C1`–`C5` or combination) is **immediately rejected** (or must be re-engineered before promotion) if it violates ANY of the following:

1. **Zero `sm_86` register spill:** `ptxas` compilation of every modified CUDA kernel reports **`0 bytes` spill stores / `0 bytes` spill loads** on `sm_86` (RTX A2000).
2. **North Star speed budget (`mixed_2mm` on RTX A2000):**
   - Individual candidate: **`<= 0.240 GPU-h/s`** (max `+6.2%` vs `0.226 GPU-h/s` locked baseline).
   - Combined promoted stack: **`<= 0.250 GPU-h/s`** (max `+10.6%` vs `0.226 GPU-h/s` baseline).
3. **Small-case regression suite (`small_set`):** **`>= 39` passing checks**, **`0` new failures**, **`0` new stops** (strictly non-regressing vs `M1-123` locked baseline).
4. **Health gates (`M1-036/RULES.md`):** **`9/9` health gates pass** on every FZG run (`acceptance_pass`, `finite`, `deep_inside_zero`, `ledger_or_mass_ok`, `housing_inside_zero`, `runaways <= 1%`, `guard_healthy`, `vram <= 12 GiB`, `steady_samples >= 10`).
5. **Opt-in & bit-exact off-path:** Every solver change is gated behind an explicit `wcsph.*` flag (`default = false`, `0 ULP` change when off) with a documented removal/promotion condition.

---

## 2. Per-Candidate Keep / Reject Thresholds (Wave 1–3 Diagnostic Cases)

All 4 compact diagnostic cases run on RTX A2000 (`gq run -c gpu.a2000`, `<= 5 min` each at `2.0 mm` / `1.0 mm` compact domain; see `RUNPLAN.md`).

| Candidate | Primary Diagnostic Case(s) | Keep Threshold (Must Meet ALL) | Reject Trigger |
|---|---|---|---|
| **`C1_shear_clean_riemann`** (`C1a` Balsara vs `C1b` MUSCL + `C1_shift`) | `diag_shear_bl` (`2.0/1.5/1.0 mm`), `diag_disk_film_short` (`1.0 mm`), `diag_wheel_only` (`1.5 mm`) | 1. Submerged `Layer-0` fill fraction `fill_0` rises from `0.12 -> >= 0.70` at `1.0 mm` on `diag_shear_bl`.<br>2. Physical BL displacement thickness `delta_1` converges within `±20%` across `2.0 -> 1.0 mm` (breaking `d/dp` grid-locking).<br>3. `diag_disk_film_short` `1.0 mm` rising flux / collector rate improves `>= +40%` vs baseline.<br>4. Pick winner between `C1a` and `C1b` by better `(fill_0, delta_1 convergence, GPU-h/s)`. | `fill_0 < 0.50` at `1.0 mm`, OR `small_set` instability/regression, OR `mixed_2mm > 0.240 GPU-h/s`. |
| **`C2_ksum_splash_gate`** | `diag_fzg_2mm_pair` (`OP-11 2.0 mm`), `diag_wheel_only` (`1.5 mm`) | 1. Pinion power `P_1` drops `>= 25%` toward Liu CFD (`13.6 W`) and `f_1` drops `>= 8` percentage points.<br>2. Dense submerged wheel torque (`ksum >= 0.85`) changes by `< 15%` on `diag_wheel_only`. | `f_1` improves `< 5` pp, OR dense submerged wheel drag collapses `> 20%`. |
| **`C3_sps_les_wallfn`** | `diag_wheel_only` (`OP-11` & `OP-12` `1.5 mm`), `diag_fzg_2mm_pair` (`OP-11/12 1.5 mm`) | 1. `P_2(OP-12) / P_2(OP-11) >= 2.0` (restoring turbulent `v_t^2.7–3.0` scaling, vs `1.54` baseline).<br>2. `P_2` at `OP-11/12 1.5 mm` moves `>= +30%` closer to Liu CFD (`88.7 / 165.1 W`).<br>3. `0 ULP` change on laminar `Re_d <= 130` `small_set` checks. | Fails to raise `P_2` by `>= +20%` at `OP-12`, OR breaks laminar `small_set` checks, OR `mixed_2mm > 0.240 GPU-h/s`. |
| **`C4_fzg_housing_hubs`** | `diag_fzg_2mm_pair` (`OP-11 2.0 mm` 2×2 geometry matrix) | Strictly **diagnostic / sensitivity** (never masks solver defects). Keep hub/shaft geometry in `M1-036` case spec ONLY if independently verified against FZG rig drawings (`liu-2019-fzg-sph.pdf` Fig. 1 / `rig.csv`) AND documented in a separate geometry note. | Never used to substitute for `C1`–`C3` physics fixes. |
| **`C5_capillary_film_cohesion`** | `diag_disk_film_short` (`1.0 mm`), `diag_shear_bl` (`1.0 mm`) | Run ONLY if `C1` alone leaves `M1-035` `1.0 mm` collector rate `< 130 mL/s`. Keep if it adds `>= +20%` collector flow without inflating FZG splash noise (`< 5%` change in `f_1`) or violating `<= 0.250 GPU-h/s`. | Adds `< +15%` on `M1-035`, OR degrades FZG `f_1` by `> 5` pp, OR pushes `mixed_2mm > 0.250 GPU-h/s`. |

---

## 3. Step 3 Advance Gate (Before Launching Full `1.0 mm` FZG `OP-10/11/12` + `M1-035`)

The combined winning stack from Waves 1–3 advances to full `1.0 mm` validation (Step 3) **if and only if** ALL of the following pass at `1.5 mm` (`OP-10 / OP-11 / OP-12`):

1. **Liu 2018 Fig. 7 / CFD accuracy at `1.5 mm`:** `P_total` within **`±35%`** of Liu Exp / CFD across `OP-10` (`23.9 / 27.9 W`), `OP-11` (`98.9 / 102.2 W`), and `OP-12` (`201.1 / 194.2 W`).
2. **Pinion/wheel power split:** **`f_1 <= 0.28`** at both `OP-11` and `OP-12` (vs `0.37–0.44` baseline and `0.13–0.15` Liu CFD).
3. **High-speed wheel scaling:** Monotonic `P_2` with **`P_2(OP-12) >= 2.2 × P_2(OP-11)`** (vs `1.54×` baseline and `1.86×` Liu CFD; note `OP-12 / OP-11` velocity ratio `(20.0/15.7)^3 = 2.07×`).
4. **Full regression & speed:** **`>= 39` `small_set` checks green** (`0` new fails, `0` new stops), `9/9` health gates green, and **`mixed_2mm <= 0.250 GPU-h/s`**.

---

## 4. Pre-Committed Dead-End & Residual Rule (Stopping Criterion)

Single-phase vacuum-void WCSPH has a known physical boundary at `v_t >= 15–20 m/s` (confirmed by Liu et al. 2018/2019 even for 2-phase SPH without turbulence):

- **If** `C1 + C2 + C3 (+ C4/C5)` closes **`65%–80%`** of the FZG `OP-11`/`OP-12` gap (e.g., `P_total` reaches `~70%–85%` of Liu Exp/CFD with `f_1 <= 0.28`) **AND** the remaining `20%–30%` deficit at `20.0 m/s` traces strictly (by Track 2 + Track 3 `PSSTATE` forensics) to **two-phase aerated oil-air foam expansion keeping single-phase submerged tooth troughs `< 10%` filled**:
  1. **STOP single-phase tuning immediately** (no ad-hoc multipliers or unphysical suction/viscosity hacks).
  2. **Promote** the verified `<= 0.250 GPU-h/s` single-phase stack (`C1 + C2 + C3` winners) into the locked solver scheme.
  3. **Record** the remaining `20%–30%` high-speed aerated-trough-refill residual cleanly and defer true two-phase aeration / atmospheric refill modelling to **M2**.
