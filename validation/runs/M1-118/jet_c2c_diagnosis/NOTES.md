# M1-118 Offline Root-Cause Diagnosis of PR #356 `jet_c2c_cure` Failure & Ranked Next `jet_032` Cure (R26/A103)

**Authorship & status:** LLM-built (R26/A103), not expert-reviewed. **Zero GPU runs; zero edits under `crates/`, `kernels/`, `validation/metrics/`, or `SCHEME.json`.** All figures, decompositions, and 12 raw-input SHA-256 spot-checks are deterministically reproduced from archived raw runs under `/work/particlesimulation-data/validation/runs/M1-118/{jet_c2c_cure,jet_and_convex_cure,jet_vdens_check,option_switches}` by [analyse.py](analyse.py) (`summary.json` byte-identical across consecutive runs, `sha256=0efd8b9d26faf556d40eefd72522af5609a009caf547d016375fa9a92ccf7b45`).

![M1-118 PR #356 jet_c2c_cure 4-panel offline diagnosis: Puzzle 1 ksum_lat wing triggers, Puzzle 2 splash compressed first layer and (d/dp, u_in/c0) slip-past overlap, and Puzzle 3 ring_2mm startup torque](slices_jet_c2c_diagnosis.png)

---

## Executive Summary

1. **Puzzle 1 — Why `jet_032`'s `293.34 Hz` sawtooth persisted under `below_ksum = 0.95` (`std_t = 0.1537`, `clamped = 1.0930` vs `signed = 1.0351`):**
   - **Two compounding causes:** (i) `SCHEME.json` runs **`wall_map_ksum_lattice = true`**, whose discrete wall-lattice sum `s_lat(d)` (wall nodes at `x_w = x_wall + (k + 0.5) dp`) sits **`-0.01484` (`d = 0.50 dp`) to `-0.01703` (`d = 0.75 dp`) LOWER** than the continuum half-space integral `S_wall(d)` used in PR #349's offline estimate; (ii) `C2c`'s `ramp = 0.30 dp` slightly dilates the outer wing relative to `vfac = 1` (`L1` wing continuum `ksum`: `0.9882 -> 0.9663`).
   - Together, they push **`c1_jet_032` `L1` wing `ksum_lat` median to `0.9524` (`min = 0.9299, p10 = 0.9428`)**, placing **`42.46%` of `L1` wing (`d < 0.85 dp`)** and **`9.54%` of `L2` wing (`0.85 <= d < 2.0 dp`)** below `0.95` (vs only `0.25%` under continuum `S_wall`!).
   - **Exact single-step probe verification (`record_probes.csv` step `7300 -> 7301`):** Core probes (`w+00..w+11`, `2.65% < 0.95`) drop by exact `-2.0%` (`relaxation = 0.02` toward `target = rho0`: `-80.6 / 3975.5 Pa` at `w+00`, mean `-76.87 Pa` vs CPU `-83.99 Pa`), while wing probes (`w+14..w+39`) suffer a **`-528.67 Pa` mean single-step drop** (min `-899.21 Pa`; CPU `s_lat` predicts **`-645.09 Pa`**).
   - **Cleanest reset gates:** (a) **Wall-excluded two-sided reset (`d >= 2.0 dp` / `s_wall == 0` with `below_ksum = 0.95` in bulk)** gives **`0.00%` jet triggers** (`106x` kick drop `-645.09 -> -6.07 Pa`, independent of `ramp` width) AND **`100%` preservation of `fall_4mm`** (`85.35% / 98.90%` active, all interior folded voids sit at `d_w > 3 dp`); (b) **Zero-solver-edit `below_ksum = 0.90`** gives **`0.00%` jet triggers** (`min ksum_lat = 0.9299`, `-6.07 Pa`) while keeping `28.58% / 20.49%` of `fall_4mm` active (`below_ksum = 0.93`: `0.07%` jet triggers `-7.50 Pa`, `60.60% / 72.24%` `fall_4mm` active).

2. **Puzzle 2 — Why `C2c` caused `47.7x` more `splash_4mm` guard uses (`560 -> 26,716`), `+31.72%` torque (`0.1447 -> 0.1906 N·m`), and `16.6x` more `jet_032` guard uses (`13,203 -> 219,827`):**
   - **Slow-approacher slip-past:** In `c1_splash_4mm` (`t = 0.1451 s`), **`85.11%` (`160 / 188`)** of inward approachers in `[0.30, 0.75) dp` — including **`95%` of disk-face approachers** (`N = 126`, `q50 = 1.402e-3, q90 = 2.494e-3`) and `75%` of rim approachers (`N = 62`, `q75 = 2.578e-3`) — have `0 < u_in/c0 <= 0.0025` and **slip past the Mach gate at `vfac = 1.0`**. Inside `d < 0.30 dp`, `N(< 0.30 dp)` explodes **`4.77x`** (`56 -> 267`, `98.2%` slow `<= 0.0025 c0`) where the narrow `0.30 dp` ramp (`mean vfac = 1.497`) cannot arrest them before `d = 0`. Identically in `c1_jet_032`, **`100.0%` (`434 / 434`)** slip past `0.0025 c0`, inflating `N(< 0.30 dp)` **`2.71x`** (`180 -> 487`, `100%` slow) and driving `219,827` guard uses.
   - **Direct guard impulse is NOT the torque cause:** `c1_splash_4mm`'s disk guard angular impulse is only `M_axis_z = -0.000035 N·m·s` (`mean_guard_T = -0.00023 N·m`), accounting for just **`0.50%`** of the `+0.0459 N·m` (`+31.72%`) torque jump.
   - **First-layer Morris viscous shear drives `99.5%` of the jump:** Compressing `4.77x` more oil into `d < 0.30 dp` (where `L(d)` rises `2.5–3.5x`) amplifies first-layer Morris viscous torque by **`+33.0%`** (`-0.17003 -> -0.22616 N·m` flat-wall proxy, with `100%+` of the rise from `d < 0.30 dp`: `-0.02138 -> -0.08452 N·m`, **`3.95x`**).
   - **Pareto overlap:** `jet_032` core (`[0.30, 0.75) dp`, `q50 = 1.075e-3, max = 2.499e-3`) and `splash_4mm` disk faces (`q50 = 1.402e-3, q90 = 2.494e-3`) overlap directly in `(d/dp, u_in/c0)` space, so no pure `(d/dp, u_in/c0)` gate on `vfac` can simultaneously keep `jet_032` at `vfac = 1.0` AND `splash_4mm` at `vfac = 2.0`'s artificially gapped `0.1447 N·m`.

3. **Puzzle 3 — Why `ring_2mm` read `drag_D_14ms = 0.9398` (`+3.56%` vs `0.9075`) despite zero density ratchet (`rho = [889.24, 891.97] < 892 kg/m³`):**
   - **Physical improvement, NOT a defect:** `C2c` eliminates PR #345's `+3.474%` density ratchet (`rho_max = 891.97 < 892 kg/m³`, `outer_T = 0.0494` vs `1.3320 N/m`, `guard = 0`). During `0..10 ms` startup, `ring_2mm` sits below `0.0025 c0` and outside `0.30 dp`, so `C2c` matches PR #338's symmetric `vfac = 1` **identically** (`T_in` at `2/5/10 ms`: `32.36 / 31.30 / 28.81` vs `32.36 / 31.30 / 29.06 N/m`; `D_14ms = 0.9398` vs `0.9374`, `+0.26%` apart).
   - Closing the artificial `vfac = 2` wall gap (`deepest: -0.3215 -> -0.0857 dp`) moves `D_14ms` **`34.9%` CLOSER to the exact analytic Taylor-Couette startup impulse `D = 1.0000`** (`-6.02%` error vs `-9.25%` locked, well inside `cases.json` `[0.75, 1.25]`). It only failed PR #356's self-imposed `±2%` parity band against the gapped `vfac = 2` baseline (`0.9075`).

---

## 1. Puzzle 1 — Exact `s_lat` Offset, Probe Step Jump & Reset-Gate Comparison

### 1.1 Discrete `s_lat` (`wall_map_ksum_lattice = true`) vs Continuum `S_wall` (`sigma0 = 1.003141`)

| `d / dp` | Discrete `s_lat` | Continuum `S_wall` | `s_lat - S_wall` | `Δksum` (`(s_lat - S_wall)/sigma0`) |
| ---: | ---: | ---: | ---: | ---: |
| `0.00` | `0.50018` | `0.50000` | `+0.00018` | `+0.00018` |
| `0.20` | `0.39379` | `0.40102` | `-0.00724` | `-0.00721` |
| `0.30` | `0.34309` | `0.35341` | `-0.01032` | `-0.01029` |
| **`0.50`** | **`0.25028`** | **`0.26513`** | **`-0.01484`** | **`-0.01480`** |
| **`0.75`** | **`0.15539`** | **`0.17242`** | **`-0.01703`** | **`-0.01698`** |
| **`1.00`** | **`0.08656`** | **`0.10242`** | **`-0.01586`** | **`-0.01581`** |
| `1.50` | `0.01631` | `0.02539` | `-0.00908` | `-0.00905` |
| `2.00` | `0.00067` | `0.00297` | `-0.00230` | `-0.00229` |

### 1.2 Near-Plate `ksum_lat` vs `ksum_cont` Across Archived `jet_032` Runs

| Run & State | Zone | `N` | `ksum_cont` med (`<0.95`) | `ksum_lat` `min / p10 / p50` | `ksum_lat < 0.95 / 0.93 / 0.90` | `p_mean` [Pa] (`% < 0`) |
| --- | --- | ---: | --- | --- | --- | --- |
| `c1_jet_032` (`state_0248`, pre-reset) | `L1_core` | `491` | `0.9787` (`0.00%`) | `0.9440 / 0.9550 / 0.9644` | `2.65% / 0.00% / 0.00%` | `+2583.0` (`0.0%`) |
| `c1_jet_032` (`state_0248`, pre-reset) | **`L1_wing`** | `796` | `0.9663` (`0.25%`) | **`0.9299 / 0.9428 / 0.9524`** | **`42.46% / 0.13% / 0.00%`** | `+314.3` (`0.0%`) |
| `c1_jet_032` (`state_0248`, pre-reset) | `L2_wing` | `1,143` | `0.9741` (`0.00%`) | `0.9360 / 0.9502 / 0.9646` | `9.54% / 0.00% / 0.00%` | `+282.9` (`0.0%`) |
| `c1_jet_032` (`state_0248`, pre-reset) | `bulk_wing (2–4dp)` | `1,942` | `0.9792` (`0.00%`) | `0.9697 / 0.9753 / 0.9791` | **`0.00% / 0.00% / 0.00%`** | `+259.8` (`0.0%`) |
| `c1_jet_032` (`state_0249`, 4 steps post) | `L1_wing` | `795` | `0.9662` (`0.25%`) | `0.9299 / 0.9427 / 0.9525` | `42.89% / 0.13% / 0.00%` | **`-180.6` (`82.1%`)** |
| `jet_vdens_locked` (`state_0250`) | `L1_wing` | `839` | `0.9882` (`0.00%`) | `0.9556 / 0.9643 / 0.9736` | `0.00% / 0.00% / 0.00%` | `-290.5` (`92.0%`) |
| `pr345_vnear075` (`state_0250`) | `L1_wing` | `771` | `0.9265` (`99.74%`) | `0.8879 / 0.8995 / 0.9121` | `100.0% / 95.07% / 11.41%` | `-208.3` (`85.3%`) |

- **Exact step `7300 -> 7301` (`record_probes.csv`):** `F_signed: 1.0872 -> 0.7195`, `F_clamped: 1.0875 -> 0.9804`; `core_mean: 2582.67 -> 2505.79 Pa` (`-76.87 Pa`, `w+00` ratio `-0.02026 = -relaxation`); `wing_mean: +150.03 -> -378.63 Pa` (**`-528.67 Pa`**, min `-899.21 Pa`).

### 1.3 Candidate Reset Gates on `c1_jet_032` (`state_0248`) vs `c1_fall_4mm` (`state_0044`, `state_0100`)

| Candidate Reset Gate | `jet_032` Wing Trig [%] | `jet_032` Wing 1-Step `Δp` [Pa] | `jet_032` Core 1-Step `Δp` [Pa] | `fall_4mm` `t=0.22s` Active [%] | `fall_4mm` `t=0.50s` Active [%] | Assessment |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| PR #356 `below_ksum = 0.95` | `31.95%` | `-645.09` | `-83.99` | `85.35%` | `98.90%` | Fails (`293 Hz` sawtooth) |
| **`wall_excluded (d >= 2 dp) & ksum < 0.95`** | **`0.00%`** | **`-6.07`** (`106x` drop) | **`-51.62`** | **`85.35%`** | **`98.90%`** | **#1 Cleanest (1-line kernel)** |
| `below_ksum = 0.93` (zero edits) | `0.07%` | `-7.50` (`86x` drop) | `-51.62` | `60.60%` | `72.24%` | Strong if `ksum_lat` stays `>= 0.93` |
| **`below_ksum = 0.90` (zero edits)** | **`0.00%`** | **`-6.07`** (`106x` drop) | **`-51.62`** | `28.58%` | `20.49%` | **#1 Zero-edit immediate test** |
| `below_ksum = 0.85` | `0.00%` | `-6.07` | `-51.62` | `11.88%` | `8.94%` | Weakens `fall_4mm` void collapse |
| `below_ksum = 0.80` | `0.00%` | `-6.07` | `-51.62` | `4.57%` | `3.31%` | Too weak for `fall_4mm` |
| `p < 0`-only & `ksum < 0.95` | `0.00%` | `-6.07` | `-51.62` | `3.20%` | `5.02%` | Rejected (disables `95%` of `fall_4mm`) |
| `S_fluid < 0.95` | `99.21%` | `-1852.04` | `-1642.28` | `85.35%` | `98.90%` | Rejected (fires `3x` harder at walls) |

---

## 2. Puzzle 2 — `splash_4mm` Torque/Guard Decomposition, `jet_032` Slip-Past & Pareto Frontier

### 2.1 `splash_4mm` Across All 5 Archived Runs (`t = 0.1451 s`, `watch/state_028.bin`)

| Run | Steady `|T|` [N·m] | Disk Guard Uses | Disk Guard Mean `T_z` [N·m] | `N(<0.3dp)` (in / slow) | `[0.3,0.75)` Slip Frac (`<=2.5e-3`) | Morris Proxy Total [N·m] | Morris `<0.3dp` [N·m] | Morris `[0.3,0.75)` [N·m] |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| `stage_a_locked` (`vfac=2`) | `0.14037` | `671` | `-0.00007` | `63` (`33 / 32`) | `94.98%` | `-0.17003` | `-0.02138` | `-0.09827` |
| `pr345_vnear075` | `0.14822` | `560` | `-0.00010` | `56` (`27 / 24`) | `94.31%` | `-0.18152` | `-0.02066` | `-0.09946` |
| `pr345_vnear050` | `0.17729` | `2,149` | `-0.00012` | `97` (`51 / 50`) | `88.67%` | `-0.20140` | `-0.03617` | `-0.10899` |
| **`pr356_c2c`** | **`0.19063`** | **`26,716`** | **`-0.00023` (`0.50%`)** | **`267` (`114 / 112`)** | **`85.11%`** | **`-0.22616` (`+33.0%`)** | **`-0.08452` (`3.95x`)** | `-0.08437` |
| `pr338_vdens` (`vfac=1`) | `0.24566` | `188,508` | `-0.00105` | `411` (`156 / 133`) | `73.58%` | `-0.29761` | `-0.13495` | `-0.10082` |

### 2.2 `(d/dp, u_in/c0)` Overlap in `[0.30, 0.75) dp` & Pareto Frontier

- **Direct overlap (`u_in/c0 × 10^-3`, `q10 / q25 / q50 / q75 / q90 / q95 / max`):**
  - `c1_jet_032` core (`N = 204`): `0.242 / 0.659 / 1.075 / 1.526 / 1.942 / 2.154 / 2.499` (`100% <= 2.5e-3`).
  - `c1_jet_032` wing (`N = 230`): `0.107 / 0.340 / 0.714 / 1.077 / 1.355 / 1.554 / 1.997` (`100% <= 2.5e-3`).
  - `c1_splash_4mm` disk face (`N = 126`): **`0.325 / 0.770 / 1.402 / 2.416 / 2.494 / 2.509 / 12.468`** (**`95% <= 2.5e-3`** — overlaps `jet_032` core directly!).
  - `c1_splash_4mm` disk rim (`N = 62`): `0.119 / 0.619 / 1.612 / 2.578 / 5.211 / 5.870 / 6.834`.

| Candidate Law | `jet_eq` (`0.35..0.75`) mean `vfac` | `jet_deep` (`<0.30`) mean `vfac` | `splash_in` (`<0.75`) mean `vfac` | `splash_slow` (`0.30..0.75`) mean `vfac` | `splash_deep` (`<0.30`) mean `vfac` | `ring` Ratchet Asym (`0.50dp`) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `vfac = 1` (PR #338) | `1.0000` | `1.0000` | `1.0000` | `1.0000` | `1.0000` | `0.0000` |
| `C2c`: `ramp=0.30 + mach=2.5e-3` (PR #356) | `1.0000` | `1.4753` | `1.2804` | `1.0000` | `1.4972` | `0.0000` |
| `sym_ramp = 0.50 dp` (no gate) | `1.0353` | `1.6852` | `1.3131` | `1.0952` | `1.6916` | `0.0000` |
| `sym_ramp = 0.55 dp` (no gate) | `1.0707` | `1.7138` | `1.3460` | `1.1345` | `1.7197` | `0.0000` |
| `sym_ramp = 0.60 dp` (no gate) | `1.1146` | `1.7376` | `1.3795` | `1.1774` | `1.7430` | `0.0000` |
| **`ramp=0.50 + vnear=0.75 + mach=1.5e-3`** | **`1.2244`** | **`1.6918`** | **`1.6152`** | **`1.4630`** | **`1.7342`** | **`0.0000`** |
| `ramp=0.50 + vnear=0.75 + mach=1.0e-3` | `1.4424` | `1.6995` | `1.7159` | `1.6144` | `1.7887` | `0.0000` |
| `PR #345 vnear = 0.50` (asym) | `1.2762` | `2.0000` | `1.6490` | `1.4875` | `2.0000` | `0.0000` |
| `PR #345 vnear = 0.75` (asym) | `1.7992` | `2.0000` | `2.0000` | `2.0000` | `2.0000` | `1.0000` |
| `vfac = 2` (locked) | `2.0000` | `2.0000` | `2.0000` | `2.0000` | `2.0000` | `0.0000` |

---

## 3. Puzzle 3 — `ring_2mm` Startup Torque, Wall-Gap Closure & Analytic Taylor-Couette Accuracy

| Run | `D_14ms` | Error vs Exact `1.000` | `Δ` vs Locked `0.9075` | `deepest` [dp] | `rho` Range [kg/m³] (`Δ%`) | `outer_T` [N/m] | Guard Uses | `|T_in|` at `2 / 5 / 10 / 14 ms` [N/m] |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| `stage_a_locked` (`vfac=2`) | `0.9075` | `-9.25%` | `0.00%` | `-0.3215` | `[885.70, 885.84]` (`+0.087%`) | `0.02540` | `0` | `33.37 / 30.32 / 26.78 / 24.69` |
| `pr338_vdens` (`vfac=1`) | `0.9374` | `-6.26%` | `+3.29%` | `+0.0007` | `[884.51, 890.24]` (`+0.268%`) | `0.07762` | `1,680` | `32.36 / 31.30 / 29.06 / 22.99` |
| `pr345_vnear075` (asym) | `0.8680` | `-13.20%` | `-4.35%` | `-0.1101` | `[913.92, 917.56]` (`+3.474%`) | `1.33199` | `0` | `33.25 / 29.10 / 25.07 / 23.01` |
| **`pr356_c2c`** | **`0.9398`** | **`-6.02%`** | `+3.56%` | **`-0.0857`** | **`[889.24, 891.97]` (`+0.633%`)** | **`0.04943`** | **`0`** | **`32.36 / 31.30 / 28.81 / 25.31`** |

- **`D_14ms = 0.9398` reduces the error against the exact analytic Taylor-Couette startup solution (`1.0000`) by `34.9%`** (`-9.25% -> -6.02%`), while completely eliminating PR #345's density ratchet and PR #338's `1,680` guard uses. Future `RULES.md` gates for `wall_vdens`-based cures should judge `ring_2mm` against its analytic `cases.json` band `[0.75, 1.25]` plus zero ratchet (`rho_max < 892 kg/m³`, `guard == 0`), rather than penalizing `vfac = 1` gap closure against the gapped `vfac = 2` baseline (`0.9075`).

---

## 4. Ranked Next Cure Specification & Bounded RTX A2000 Test Plan

All candidates strictly respect Decision 0033 §1 & §2 (**zero probe hacks, zero loosened `cases.json` limits**):

1. **Rank #1 — Wider Ramp / Tuned Mach + `below_ksum = 0.90` (Stage 1: ZERO solver edits) -> Wall-Excluded Reset `d >= 2 dp` (Stage 2: 1-line kernel upgrade):**
   - **Stage 1 (immediate bounded RTX A2000 sweep, ~15 min total, zero solver edits using existing PR #356 flags):**
     - `T1`: `ramp = 0.50 dp, vnear = 0.75 dp, impact_mach = 0.0015, below_ksum = 0.90`
     - `T2`: `ramp = 0.55 dp, vnear = 0.0, impact_mach = 0.0, below_ksum = 0.90` (pure symmetric ramp, zero velocity-sign discontinuity)
     - Run `jet_032` + `splash_4mm` + `ring_2mm` + `fall_4mm`.
     - **Quantitative prediction:** `below_ksum = 0.90` cuts `jet_032` 1-step wing kick `106x` (`std_t < 0.02`, `clamped ~ signed` in `[1.02, 1.05]`), `ramp = 0.50–0.55 dp` cuts `jet_032` guard `4–7x` (`~30,000–60,000`) and `splash_4mm` guard `10–15x` (`put_back` toward `< 0.161%`, `torque ~ 0.160–0.178 N·m` inside `cases.json` `[0.1, 0.2]`), `ring_2mm` `D_14ms ~ 0.92–0.94` (`0` guard, `0` ratchet), `fall_4mm < 2.0 pp`.
   - **Stage 2 (1-line kernel fix if `below_ksum = 0.90` weakens `fall_4mm` or wider ramp drops `L1` `ksum_lat < 0.90`):** Exclude wall-adjacent particles (`wall_sums[i] > 0` or `d < 2.0 dp`) from negative two-sided reset in `ps_density_reset_two_sided` while keeping `below_ksum = 0.95` in bulk -> `0.00%` jet wing triggers at ANY ramp width AND `100%` `fall_4mm` preservation (`0.423 pp`).
2. **Rank #2 — Pure Symmetric `ramp = 0.55–0.60 dp` (`vnear = 0`) + Wall-Excluded Reset (`d >= 2.0 dp`):** Zero velocity-sign discontinuity, `0.0000` `ring_2mm` ratchet for all `u_in`, `0 B` spill, `jet_032` `signed ~ 1.04–1.06` (upper edge of `[0.95, 1.05]`).
3. **Rank #3 — Continuity/Momentum Decoupling (`vfac = 1` in `drho/dt` + Conservative Short-Range Normal Barrier in Momentum Only for `d < 0.35–0.45 dp`):** If `splash_4mm` must simultaneously match `vfac = 2`'s `0.1447 ± 5%` AND `jet_032` must sit at `signed ~ 1.00–1.02`, decoupling continuity (`vfac = 1` everywhere -> zero wall gap, `signed = 1.000`, `ksum_lat >= 0.955`) from wall-penetration prevention via a symmetric momentum-only inner barrier avoids both the `(d/dp, u_in/c0)` Pareto overlap and `ring_2mm` density ratcheting.

---

## Reproducibility & Raw SHA-256 Manifest

```sh
python3 validation/runs/M1-118/jet_c2c_diagnosis/test_analyse.py
python3 validation/runs/M1-118/jet_c2c_diagnosis/analyse.py --render-slices
```

All `12` raw-input SHA-256 spot-checks (`c1_jet_032/{record.json,record_probes.csv,state_0248.bin,state_0250.bin}`, `c1_fall_4mm/{state_0044.bin,state_0100.bin}`, `c1_splash_4mm/{record.json,watch/state_028.bin}`, `c1_ring_2mm/record.json`, `pr345_stage_b_{splash_vnear075,ring_2mm}/record.json`, `pr338_vdens_ring_2mm/record.json`) are recorded in [summary.json](summary.json) (`raw_sha256_spot_checks`).
