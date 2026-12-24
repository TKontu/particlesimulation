# M1-036 Stage 2a v3 — `OP-11` `1.5 mm` Gate-First Shakedown & Guard-Impulse Forensics

**Authorship & basis:** LLM-built (R26/A124), not expert-reviewed.
**Code revision:** `9d959d116f442f9ac982c96fe2dfbcb6456b3ac8` (`main` after M1-121 PR #404).
**Frozen validation rules:** [validation/runs/M1-036/RULES.md](../RULES.md) (unmodified).
**Solver configuration:** `--profile cuda-floor-030 --pinch-relief --c0-mult 2.5 --dp-mm 1.5 --end-time-s 0.5 --ramp-s 0.05` (3 resumable legs: `0.10, 0.30, 0.50 s`; `--save-every 0.05`).
**Raw data & SHA-256 manifest:** `/work/particlesimulation-data/validation/runs/M1-036/stage2a_churning_v3/` (`16` files verified in [result.json](result.json)).

---

## 1. Decision Gate Outcome & Verdict

- **Gate outcome: Branch C (`fail_health`) — STOP GPU runs immediately.**
  - `op11_15mm` completed `100%` of `T_sim = 0.50 s` (`264,050` steps) with `0` aborts and passed **8/9** frozen `RULES.md` health gates, but failed `guard_healthy` with **`guard_impulse_ratio = 12.82% > 10.0%`** (frozen limit `<= 5.0%`).
  - Per the pre-committed Stage 2a v3 decision gate (`guard_impulse_ratio > 10.0%`), `op10_15mm`, `op11_15mm_no_suction`, and `op11_15mm_monaghan_central` were **skipped** to conserve RTX A2000 GPU time.
- **Recommendation: NO-GO for Stage 2b `1.0 mm`; implement a targeted pinch-relief residual-separation tune first.**
  - `guard_impulse_ratio` improved from `17.32%` (`2.0 mm`) to `12.82%` (`1.5 mm`), scaling only as `dp^1.05` (`0.740x`). Extrapolating to `1.0 mm` predicts `~8.4%`, still violating the frozen `5.0%` limit while costing `~2–3 GPU-h`.
  - Crucially, the wheel's **actual** axial guard torque (`-0.0253 N·m` full-run mean; `-0.0295 N·m` in `[0.30, 0.50] s`, `91.8%` of total axial guard torque) yields an actual axis-torque ratio of **`12.96%`** (slightly *larger* than the `12.82%` conservative upper bound because vector `|J|` cancels opposite-side linear impulses while `r × J` adds coherently). Adding a small non-locking residual normal separation when `w_pinch -> 1` so particles do not ride the guard for `95k+` steps on advancing wheel tooth flanks is the required next step before `1.0 mm`.

---

## 2. Hardware & Device Telemetry (RTX A2000 12 GB via `gq`)

| Case | `gq` Lease | GPU Index & Model | PCI Bus ID | Clock Before -> After | Temp Before -> After | Peak VRAM | Wall Time | `GPU-h/s` (wall / solver) |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: |
| `op11_15mm` | `9ddc716a5d` | `4`, NVIDIA RTX A2000 12GB | `00000000:09:0D.0` | `210 -> 1807 MHz` | `71 -> 76 °C` | `356 MiB` | `1,907.5 s` (`31.8 min`) | `1.060 / 1.033` |

---

## 3. Frozen `RULES.md` Health Gates (`2.0 mm` M1-121 vs `1.5 mm` Stage 2a v3)

| Case | `dp` (mm) | `c0_mult` | `N_fluid` | `max |u|` (m/s) | `max |u| / v_tip1` | Peak `Ma` | `accept` / `deep` / `housing` / `runaways` | `ever_put_back` (`<=15%`) | `guard_impulse_ratio` (`<=5%`) | `steady_samples` (`>=10`) | `health_pass` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |
| `op11_2mm` (M1-121 ref) | `2.0` | `2.0` | `91,440` | `33.09` | `1.87x` | `0.0934` | `true` / `0` / `0` / `0` | `3.96%` (`3,624`) | `17.32%` | `528` | `false` (`guard_healthy`) |
| `op11_15mm` (v3) | `1.5` | `2.5` | `216,300` | `35.39` | `2.00x` | `0.0799` | `true` / `0` / `0` / `0` | `3.80%` (`8,229`) | **`12.82%`** | `793` | **`false`** (`guard_healthy`) |

- Raising `c0_mult` from `2.0` to `2.5` (`c0 = 442.88 m/s`, `0.1 c0 = 44.29 m/s = 2.50 * v_tip1`) kept peak `Ma = 0.0799` with `20%` Mach headroom despite `max |u| = 2.00 * v_tip1`.

---

## 4. Fig. 7 Quantitative Comparison & `2.0 -> 1.5 mm` Convergence (`OP-11`)

Basis: Liu et al. 2018 Fig. 7 (`OP-11`: `98.9 ± 21.5 W`, `±1 SD = [77.4, 120.4 W]`, `±2 SD = [55.9, 141.9 W]`, FVM CFD `102.2 W`, `f_1 = 13.3%`; steady window `[0.20, 0.50] s`).

| Case | Steady `T_1` (N·m) | Steady `T_2` (N·m) | `P_1` (W) | `P_2` (W) | `P_total` (W) | `f_1` (`10–30%`) | `z`-score / Band | `GPU-h/s` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| `op11_2mm` (M1-121) | `-0.0663 ± 0.0464` | `+0.1106 ± 0.0633` | `28.46` | `31.68` | `60.13` | `47.3%` | `-1.80` (`within_2sd`) | `0.283` |
| `op11_15mm` (v3) | `-0.0595 ± 0.0312` | `+0.1534 ± 0.0507` | `25.54` | `43.92` | **`69.46`** | **`36.8%`** | **`-1.37`** (`within_2sd`) | `1.060` |
| `2.0 -> 1.5 mm` shift | `-10.2%` | `+38.7%` | `-10.2%` | `+38.7%` | **`+15.5%`** | **`-10.5 pp`** | `+0.43 σ` toward exp | `3.74x` |

---

## 5. Per-Body `wall_map_guard` & `f_1` Forensics (`2.0 mm` vs `1.5 mm`)

### Per-Body Impulse & Axial Torque Breakdown (`[0, 0.50] s` totals from `record.json`)

| Case / Body | `uses` | `impulse_n_s` `[Jx, Jy, Jz]` (N·s) | `|J|` (N·s) | `moment_origin_z` (N·m·s) | `L_axis_z` (N·m·s) | `|J| * r_a2` bound (N·m·s) | `T_guard` mean (N·m) | `|P_guard|` (W) |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `op11_2mm` / `housing` | `234,324` | `[+0.00032, -0.00092, +0.00033]` | `0.00103` | `-0.000245` | — | `0.000061` | — | — |
| `op11_2mm` / `pinion` | `946,362` | `[-0.03555, -0.02690, -0.00211]` | `0.04462` | `+0.001271` | `+0.000498` | `0.002642` | `+0.000996` | `0.43` |
| `op11_2mm` / `wheel` | `3,080,867` | `[+0.21264, -0.01457, -0.00312]` | `0.21316` | `-0.033780` | `-0.013038` | `0.012619` | `-0.026075` | `7.47` |
| `op11_15mm` / `housing` | `635,407` | `[+0.00080, -0.00395, -0.00011]` | `0.00404` | `-0.000899` | — | `0.000239` | — | — |
| `op11_15mm` / `pinion` | `1,367,469` | `[-0.03216, +0.00149, +0.00018]` | `0.03219` | `+0.004004` | `+0.001129` | `0.001906` | `+0.002259` | `0.97` |
| `op11_15mm` / `wheel` | **`5,869,173`** | `[+0.18452, +0.06094, +0.00285]` | **`0.19434`** | `-0.017729` | **`-0.012663`** | `0.011505` | **`-0.025327`** | **`7.25`** |

### Key Forensic Findings

1. **Wheel tooth flanks dominate (`74.6%` of uses, `91.8%` of axial guard torque):**
   - `most_uses_of_one_particle` **increased** from `67,029` (`42.3%` of steps at `2.0 mm`) to **`95,819`** (`36.3%` of `264,050` steps at `1.5 mm`), while `liquid_particles_ever_put_back` scaled roughly with `N_fluid` (`3,624` / `3.96%` -> `8,229` / `3.80%`).
   - Per-leg increments on `op11_15mm` prove this is **steady-state, not a startup transient**: wheel guard uses were `1.46M` (`0..0.10 s`), `2.16M` (`0.10..0.30 s`, `T_guard = -0.0273 N·m`, `7.82 W`), and `2.26M` (`0.30..0.50 s`, `T_guard = -0.0295 N·m`, `8.46 W`).
2. **Conservative upper bound vs actual axial guard torque (`12.82%` vs `12.96%`):**
   - On `op11_15mm`, `sum(|L_axis_z|) = 0.013793 N·m·s` against `torque_impulse_ref = (|T_1| + |T_2|) * 0.5 s = 0.106442 N·m·s`, giving an **actual axis-torque ratio of `12.96%`** (vs `15.30%` at `2.0 mm`). The frozen `RULES.md` `|J| * r_a2` metric (`12.82%`) is therefore NOT artificially conservative here — the guard genuinely injects ~`13%` axial torque contamination.
3. **SPH `body_loads` vs guard-impulse decomposition of `P_total` and `f_1`:**
   - Because `body_loads` includes the guard force/moment, and `T_guard_wheel < 0` has the **opposite sign** to hydrodynamic wheel drag (`T_2 > 0`), the guard *subtracts* `7.25 W` (`[0, 0.50]` mean; `8.46 W` in `[0.30, 0.50] s`) from `P_2`, artificially suppressing `P_total` and inflating `f_1`:
     - **Reported total (`body_loads`):** `P_1 = 25.54 W`, `P_2 = 43.92 W`, `P_total = 69.46 W` (`z = -1.37`, `within_2sd`), `f_1 = 36.8%`.
     - **SPH-only estimate (removing `[0, 0.50]` mean guard torque):** `P_1_sph = 26.51 W`, `P_2_sph = 51.17 W`, **`P_sph_total = 77.68 W` (`z = -0.99`, inside `±1 SD` `[77.4, 120.4 W]`!)**, `f_1_sph = 34.1%`.
     - **SPH-only estimate (removing `[0.30, 0.50]` steady-leg guard torque):** `P_1_sph = 26.61 W`, `P_2_sph = 52.38 W`, **`P_sph_total = 78.99 W` (`z = -0.93`, inside `±1 SD`)**, `f_1_sph = 33.7%`.
   - Eliminating the wheel guard-torque contamination via a small non-locking residual normal separation at `w_pinch -> 1` should simultaneously bring `guard_impulse_ratio` under `5%`, push `P_total` into `±1 SD` of Liu Fig. 7, and drop `f_1` closer to the `10–30%` band.

---

## 6. 2D Spatial Oil-Distribution Slices (`op11_15mm`)

![M1-036 OP-11 1.5 mm 2D XY/XZ oil distribution slices](op11_15mm_slices.png)
