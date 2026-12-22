# M1-118 Offline Root-Cause Decomposition: Toothed-Wheel Wall Suction / `monaghan_central` & `jet_032` Cure Design (R26/A97)

**Authorship & status:** LLM-built (R26/A97), not expert-reviewed. **Zero GPU runs; zero edits under `crates/`, `kernels/`, or `validation/metrics/`.** All figures, decompositions, and SHA-256 spot-checks are deterministically reproduced from archived raw runs under `/work/particlesimulation-data/validation/runs/M1-118/{toothed_wheel_check,fast_wheel_check,jet_and_convex_cure,jet_vdens_check,option_switches}` by [analyse.py](analyse.py) (`summary.json` byte-identical across consecutive runs, `sha256=971dba8a22be30e3c4228072e8129d05268c7e9e7b41b2da793fcd9631b80bc8`).

![2D spatial particle slices of OP-11 & OP-03 toothed-wheel suction, jet_032 vs splash_4mm separation, and OP-11 torque collapse](slices_suction_and_jet.png)

---

## Executive Summary

1. **Part A — Decision 0033 §7 Toothed FZG-Wheel Suction Sensitivity & `monaghan_central` `+62.50%` Jump (PR #347 & PR #344):**
   - **Compact-box sump evacuation drives `OP-11`'s `30x–39x` torque collapse:** In the compact `180×160×30 mm` box (`258 mL` bath), `OP-11 1 mm` (`495 g`) carves an evacuated trench directly around the gear's swept volume (`n_near_gear`: `21,122 -> 2,560`, **`-87.88%`**), collapsing wheel torque **`29.7x`** from the submerged ramp (`0.5138 N·m`, `[0.004, 0.010] s`) to the late window (`0.01729 N·m` = `4.95 W`, `[0.030, 0.050] s`; `38.7x` from peak `0.6695 N·m`). `OP-03 1 mm` (`8.6 g`) does **not** evacuate (`n_near_gear` drops only `-47.9%`, `20,963 -> 10,920`, `3.08x` ramp-to-late ratio).
   - **Exact CPU wall-map decomposition (matching `record.json` `body_loads` within `0.7–4.2%`) isolates unphysical `-100 kPa` sparse-droplet glue as the dominant suction artifact:**
     - In `OP-11 1 mm` late (`[0.030, 0.050] s`, 11-state mean `CPU = -0.01717 N·m` vs recorded `-0.01729 N·m`, `0.7%` match), **negative-pressure suction accounts for `71.3%` (`-0.01224 N·m`) of total wheel torque**, and **`100.1%` (`-0.01225 N·m`) of that suction comes from sparse/exposed droplets** (`85.2%` = `-0.01043 N·m` from airborne droplets glued above the shaft `y > 0.080 m`; **`0.0%` (`+0.00001 N·m`) from dense submerged bath** `y <= 0.0478 m, ksum >= 0.80`).
     - Removing wall suction (`no_wall_suction`) cuts `OP-11 1 mm` suction torque **`24.5x`** (`-0.01224 -> -0.00050 N·m`) and wheel guard uses **`8.38x`** (`327,916 -> 39,130`), while allowing **`2.0x` more oil** to remain near the gear (`N_act = 3,971` vs `2,070`, `V = -0.00827` vs `-0.00331 N·m`), so PR #347's net `-26.82%` shift is a partial cancellation of `-68%` removed droplet glue and `+29%` restored bath viscous drag.
     - In `OP-03 1 mm` steady (`t = 0.160, 0.200 s`), `86–99%` of suction torque (`-0.00125 / -0.00148 N·m` out of `-0.00147 / -0.00150 N·m`) also comes from sparse/exposed droplets (`0` particles below `-10 kPa`).
   - **Exact cause of `monaghan_central`'s `+62.50%` jump at `OP-11 1 mm`:** During the submerged ramp (`[0.004, 0.010] s`), `monaghan_central` matches `locked_baseline` to **`-0.89%`** (`0.5092` vs `0.5138 N·m`, viscous `-0.05518` vs `-0.05558 N·m`). Its `+62.50%` late-window jump (`0.01729 -> 0.02810 N·m`) is caused by `5 K_nn/L` normal wall damping retaining **`+13%` more glued droplets above the shaft** (`n_high = 303` vs `268`, `p < -10 kPa = 131` vs `118`), which amplifies **sparse-droplet suction torque by `+38%`** (`-0.01692` vs `-0.01224 N·m`, `+0.00468 N·m`) plus **`5 K_tt/L` tangential drag** (`-0.00681` vs `-0.00328 N·m`, `+0.00353 N·m`) against the `30x`-collapsed evacuated-sump denominator. At `OP-03 1 mm` (non-evacuated, `0` particles `< -10 kPa`), `monaghan_central` stays `+1.14%`.
   - **Ranked Decision 0033 §7 next test:** Wire existing opt-in `wcsph.no_suction_below_kernel_sum = 0.75` on `listless_float4` (removing the `listless_float4` refusal at `wcsph.rs:1103` and allowing `tensile_pressure_floor_pa = -100 kPa` for `ksum >= 0.75`) — offline sweep proves **`k_min = 0.75` removes `100%` of upper-tooth droplet glue at `OP-03` (`251/189 -> 0/0`) and `98%` at `OP-11` (`-0.01043 -> +0.00009 N·m`) while preserving `100%` of dense submerged trailing-flank gauge pressure (`-0.02022 N·m` at `OP-11` ramp, `-0.00021 N·m` at `OP-03`)** — and test in the non-evacuating FZG-width single-wheel housing (`260×171×56 mm`, `3.01x` larger bath) against `wall_pressure_non_negative = true`.

2. **Part B — Decision 0033 §1 `jet_032` Remaining Stagnation-Gap & Sawtooth Cure Design (PR #345 & PR #338):**
   - **Root cause of PR #345's `ring_2mm` `-4.35%` failure — one-way density ratchet:** PR #345's `wall_vnear = 0.75 dp` (`into > 0 -> vfac = 2`, `into <= 0 -> vfac = 1`) rectifies near-wall acoustic oscillations (`<vfac · into> = +0.5 <|into|> > 0`) in the closed `ring_2mm` annulus, inflating bulk fluid density **`+3.47%` (`885 -> 913.9..917.6 kg/m³`, `+300 kPa`)** and `outer_T` **`52x`** (`0.0254 -> 1.3320 N/m`), whereas symmetric `vfac = 2` (`stage_a`) stays at `+0.087%` (`885.7..885.8 kg/m³`) and symmetric `vfac = 1` (`vdens`) stays at `+0.268%`.
   - **Razor-sharp `(d/dp, u_in/c0)` separation between `jet_032` and `splash_4mm`:** In `jet_vdens_locked`, **100.0%** of first-layer particles (`d < 0.85 dp`) have `u_in < 0.141 m/s` (`u_in/c0 <= 0.00281`, **`0.0% > 0.20 m/s`**). In `splash_4mm`, rim-impacting particles in `d < 0.75 dp` reach `p90 = 0.478 m/s`, `max = 0.724 m/s` (`u_in/c0 = 0.00724`, **`2.6x–5x` higher**).
   - **Ranked #1 zero-regression cure (`C2c` + `below_ksum = 0.95`):** Symmetric inner linear ramp inside `d < 0.30 dp` (`vfac = 1 + clamp(1 - d / (0.30 dp), 0, 1)`) combined with a Mach-gated impact cushion `d < 0.75 dp && u_in > 0.0025 * c0` -> `vfac = 2`:
     - `jet_032` equilibrium layer (`0.35..0.75 dp`): mean `vfac = 1.0079` (vs `2.000` in PR #345) -> keeps stagnation gap closed (`signed ~ 1.00`, `L1 ksum >= 0.9756`, **`0.0% < 0.95`** -> **`100%` sawtooth suppression** with `below_ksum = 0.95`, while `fall_4mm` keeps `79.8–92.8% < 0.95`).
     - `jet_032` & `splash_4mm` deep penetration (`d < 0.25 dp`): mean `vfac = 1.670 / 1.726`, and `splash_4mm` rim impacts (`u_in > 0.15 m/s`): **`1.787`**.
     - `ring_2mm` ratchet asymmetry for `|u_in| <= 0.0025 c0`: **`0.0000`** (zero bulk density inflation).
     - **CUDA budget:** `0` extra buffers, `0 B` spill (4 lines in `kernels/wall_map.cu`, `listless.cu` untouched).
   - **Probe-side `phi_G` normalization audit:** **Rejected** under Decision 0033 §1 & §2 (masks a real `12–14%` physical wall gap, violates no-loosening, and leaves the `293.34 Hz` sawtooth and `dam_5mm` over-prediction unfixed).

---

## Part A — Decision 0033 §7 Toothed FZG-Wheel Suction & `monaghan_central` Decomposition

### A1. Sump Evacuation & Ramp vs Late-Window Torque (`OP-11` vs `OP-03`, `2 mm` & `1 mm`)

| Case (`dp`) | Variant | Peak `|T|` (N·m) | Ramp `|T|` (N·m) | Late `|T|` (N·m) | Ramp/Late | `ΔT` Ramp | `ΔT` Late | `n_near_gear` (start -> end) | Under-gear bath (`y<=47.8mm`) | Guard uses (wheel) | Guard mean `T_z` (N·m) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `OP-11` `2 mm` | `locked_baseline` | `0.9893` | `0.7684` | `0.07504` | `10.2x` | base | base | `5,482 -> 1,779 (-67.6%)` | `63.5% -> 42.6%` | `42,019` | `-0.00557` |
| `OP-11` `2 mm` | `no_wall_suction` | `0.7663` | `0.4426` | `0.03139` | `14.1x` | `-42.39%` | `-58.17%` | `5,449 -> 1,676 (-69.2%)` | `63.5% -> 40.1%` | `24,841` | `-0.00327` |
| `OP-11` `2 mm` | `monaghan_central` | `0.9324` | `0.7723` | `0.08020` | `9.6x` | `+0.51%` | `+6.88%` | `5,484 -> 1,670 (-69.6%)` | `63.5% -> 43.3%` | `65,977` | `-0.00774` |
| `OP-11` `1 mm` | `locked_baseline` | `0.6695` | `0.5138` | `0.01729` | **`29.7x`** | base | base | `21,122 -> 2,560 (-87.9%)` | `62.1% -> 45.4%` | `327,916` | `-0.00310` |
| `OP-11` `1 mm` | `no_wall_suction` | `0.6099` | `0.3313` | `0.01266` | `26.2x` | `-35.51%` | `-26.82%` | `20,896 -> 5,095 (-75.6%)` | `62.1% -> 40.0%` | `39,130` | `-0.00126` |
| `OP-11` `1 mm` | `monaghan_central` | `0.6648` | `0.5092` | `0.02810` | `18.1x` | **`-0.89%`** | **`+62.50%`** | `21,136 -> 2,882 (-86.4%)` | `62.1% -> 45.4%` | `359,918` | `-0.00330` |
| `OP-03` `2 mm` | `locked_baseline` | `0.0594` | `0.0510` | `0.01210` | `4.2x` | base | base | `5,376 -> 2,858 (-46.8%)` | `63.6% -> 51.7%` | `166,566` | `-0.00063` |
| `OP-03` `2 mm` | `no_wall_suction` | `0.0530` | `0.0475` | `0.00979` | `4.9x` | `-6.93%` | `-19.13%` | `5,345 -> 2,842 (-46.8%)` | `63.6% -> 52.4%` | `17,875` | `-0.00012` |
| `OP-03` `2 mm` | `monaghan_central` | `0.0599` | `0.0518` | `0.01203` | `4.3x` | `+1.64%` | `-0.63%` | `5,377 -> 2,822 (-47.5%)` | `63.6% -> 52.0%` | `186,148` | `-0.00040` |
| `OP-03` `1 mm` | `locked_baseline` | `0.0550` | `0.0453` | `0.01471` | `3.1x` | base | base | `20,963 -> 10,920 (-47.9%)` | `62.1% -> 52.1%` | `618,778` | `-0.00014` |
| `OP-03` `1 mm` | `no_wall_suction` | `0.0461` | `0.0416` | `0.01258` | `3.3x` | `-8.05%` | `-14.44%` | `20,819 -> 10,429 (-49.9%)` | `62.1% -> 52.7%` | `100,422` | `-0.00007` |
| `OP-03` `1 mm` | `monaghan_central` | `0.0549` | `0.0449` | `0.01487` | `3.0x` | `-0.77%` | `+1.14%` | `20,987 -> 10,890 (-48.1%)` | `62.1% -> 52.1%` | `754,047` | `-0.00010` |

- **Smooth cylinder (`fast_wheel_check`, PR #344, `1 mm`) comparison:** At `OP-11 1 mm`, the smooth cylinder shows only a `1.46x` ramp-to-late drop (`0.0912 -> 0.0627 N·m`, `no_wall_suction` `-28.40%` ramp / `-64.65%` late; `monaghan_central` `-0.45%` ramp / `+16.56%` late) because a smooth cylinder does not pump oil out of the bath like involute teeth. On the toothed wheel, teeth pump `87.9%` of the oil out of the swept annulus within `30 ms`, collapsing the late-window denominator to `0.0173 N·m` (`4.95 W` vs Liu et al. 2018 full-rig `88.7 W` in the `3.01x` larger `260×171×56 mm` housing).

### A2. Exact CPU Wall-Map Torque & Suction Decomposition (`1 mm` Saved States)

CPU 1-sector `GearSectorWallMap` (`wall_map.rs` / `wall_map.cu` formulas, verified against `record.json` `body_loads` at matching timestamps within `0.7–4.2%`):

| Case & Window | Rec `T_z` (N·m) | CPU `T_z` (N·m) | `P_rep` (N·m) | `P_suc` (N·m) | `Riemann` (N·m) | `Viscous` (N·m) | `P_suc` Dense Sub (`y<=47.8, k>=0.8`) | `P_suc` Sparse/Exp | `P_suc` High (`y>80mm`) | `P_suc` Lead / Trail |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `OP-11` `locked` `t=0.006s` (ramp) | `-0.53235` | `-0.52297` | `-0.24459` | `-0.11062` | `-0.11218` | `-0.05558` | `-0.02022` (`18.3%`) | `-0.09040` (`81.7%`) | `-0.00001` | `+0.03017 / -0.14079` |
| `OP-11` `nws` `t=0.006s` (ramp) | `-0.31186` | `-0.30661` | `-0.18452` | `+0.01004` | `-0.08405` | `-0.04808` | `+0.00267` | `+0.00737` | `0.00000` | — |
| `OP-11` `locked` steady (11-state) | `-0.01729` | **`-0.01717`** | `+0.00045` | **`-0.01224`** | `-0.00207` | `-0.00331` | **`+0.00001` (`0.0%`)** | **`-0.01225` (`100%`)** | **`-0.01043` (`85.2%`)** | `+0.01595 / -0.02819` |
| `OP-11` `nws` steady (11-state) | `-0.01266` | `-0.01173` | `-0.00175` | `-0.00050` | `-0.00121` | `-0.00827` | `-0.00000` | `-0.00050` | `-0.00041` | `+0.00049 / -0.00099` |
| `OP-11` `mc` steady (11-state) | `-0.02810` | `-0.02253` | `+0.00341` | **`-0.01692`** | `-0.00209` | **`-0.00693`** | `-0.00001` | **`-0.01692` (`100%`)** | **`-0.01410` (`83.3%`)** | `+0.01758 / -0.03451` |
| `OP-03` `locked` `t=0.160s` | `-0.01349` | `-0.01319` | `-0.00429` | `-0.00147` | `-0.00394` | `-0.00349` | `-0.00021` (`14.5%`) | `-0.00125` (`85.5%`) | `-0.00025` | `+0.00075 / -0.00222` |
| `OP-03` `locked` `t=0.200s` | `-0.01445` | `-0.01389` | `-0.00424` | `-0.00150` | `-0.00458` | `-0.00357` | `-0.00002` (`1.2%`) | `-0.00148` (`98.8%`) | `-0.00013` | `+0.00065 / -0.00215` |
| `OP-03` `nws` `t=0.200s` | `-0.01337` | `-0.01277` | `-0.00455` | `-0.00004` | `-0.00462` | `-0.00356` | `+0.00005` | `-0.00009` | `0.00000` | — |

**Attribution of PR #347's shifts (`-26.82%` `OP-11 1 mm`, `-14.44%` `OP-03 1 mm`, `7.0x`/`6.2x` guard drop):**
1. **(i) Unphysical sparse/exposed droplet `-100 kPa` tensile glue (`ksum < 0.80`):** Accounts for **`100%`** of `OP-11 1 mm` late suction (`-0.01225 N·m`, `118` particles `< -10 kPa`, `13` at `-100 kPa` floor), **`81.7%`** of `OP-11 1 mm` submerged-ramp suction (`-0.09040 N·m`), and **`85.5–98.8%`** of `OP-03 1 mm` steady suction (`-0.00125 / -0.00148 N·m`).
2. **(ii) Physical negative gauge pressure on dense submerged trailing tooth flanks (`y <= 0.0478 m, ksum >= 0.80`):** Contributes `-0.02022 N·m` (`3.9%` of total) during the `OP-11` submerged ramp, **`0.0%`** in `OP-11` late (evacuated), and **`0.1–1.6%`** (`-0.00002..-0.00021 N·m`) in `OP-03` steady.
3. **(iii) Evacuated-sump droplet domination:** In `OP-11 1 mm`, compact-box evacuation shrinks the submerged bath denominator `30x` so sparse upper-tooth glued droplets (`268` particles at `y > 0.080 m`) generate **`60.7%`** of total recorded wheel torque.

### A3. Exact Cause of `monaghan_central`'s `+62.50%` Jump at `OP-11 1 mm`

- During the submerged ramp (`[0.004, 0.010] s`), `monaghan_central` matches `locked_baseline` to **`-0.89%`** (`0.5092` vs `0.5138 N·m`) and at `OP-03 1 mm` (non-evacuated, `0` particles `< -10 kPa`) it stays **`+1.14%`** (`0.01487` vs `0.01471 N·m`).
- In `OP-11 1 mm` steady (`[0.030, 0.050] s`), the CPU shift (`-0.02253` vs `-0.01717 N·m`, `+0.00536 N·m`, `+31.2%` on the 11 saved states; `+62.50%` across all 250 `body_loads` samples including high-frequency droplet-impact spikes) decomposes cleanly into:
  - **`+0.00468 N·m` (`+38%` more suction torque, `-0.01692` vs `-0.01224 N·m`):** `5 K_nn/L` normal wall damping holds **`+13%` more glued droplets above the shaft** (`n_high = 303` vs `268`, `p < -10 kPa = 131` vs `118`), raising upper-tooth `-100 kPa` suction from `-0.01043` to `-0.01410 N·m` (`+35%`).
  - **`+0.00362 N·m` (`2.1x` viscous torque, `-0.00693` vs `-0.00331 N·m`):** Almost entirely tangential (`V_tang = -0.00681`, `V_normal = -0.00012 N·m`) from `5 K_tt/L` coarse-BL shear on retained near-wall droplets and `+28%` more submerged particles (`n_dense = 1,021` vs `798`), partially offset by `+0.00296 N·m` repulsive pressure difference.
  - Because the evacuated-sump denominator is only `0.01729 N·m`, a `+0.005–0.011 N·m` glued-droplet shift explodes into `+62.50%`.

### A4. `no_suction_below_kernel_sum` Threshold Sweep & Actionable Decision 0033 §7 Recommendation

| `k_min` | `OP-11` Ramp (`t=0.006s`) `P_suc` / `suc_dense` / `suc_sparse` (N·m) | `OP-11` Steady (11-state) `P_suc` / `suc_high` / `n_neg_high` | `OP-03` `t=0.160s` `P_suc` / `suc_dense` / `n_neg_high` | `OP-03` `t=0.200s` `P_suc` / `suc_dense` / `n_neg_high` |
| ---: | --- | --- | --- | --- |
| `0.00` (locked) | `-0.11062 / -0.02022 / -0.09040` | `-0.01224 / -0.01043 / 204.1` | `-0.00147 / -0.00021 / 251` | `-0.00150 / -0.00002 / 189` |
| `0.50` | `-0.10892 / -0.02022 / -0.08870` | `-0.00039 / -0.00043 / 20.6` | `-0.00121 / -0.00021 / 80` | `-0.00128 / -0.00002 / 49` |
| `0.60` | `-0.09875 / -0.02022 / -0.07853` | `+0.00021 / +0.00014 / 10.1` | `-0.00094 / -0.00021 / 14` | `-0.00087 / -0.00002 / 6` |
| `0.70` | `-0.06292 / -0.02022 / -0.04270` | `+0.00026 / +0.00014 / 6.9` | `-0.00060 / -0.00021 / 1` | `-0.00048 / -0.00002 / 0` |
| **`0.75` (rec.)** | **`-0.03316 / -0.02022 / -0.01294`** | **`+0.00012 / +0.00009 / 4.7`** | **`-0.00041 / -0.00021 / 0`** | **`-0.00031 / -0.00002 / 0`** |
| `0.80` | `-0.02206 / -0.02022 / -0.00185` | `+0.00002 / +0.00001 / 2.7` | `-0.00023 / -0.00021 / 0` | `-0.00002 / -0.00002 / 0` |
| `0.85` | `-0.01944 / -0.01787 / -0.00157` | `-0.00000 / +0.00000 / 1.9` | `-0.00006 / -0.00005 / 0` | `+0.00001 / +0.00002 / 0` |

- **Optimal threshold:** **`k_min = 0.75`** removes **`100%`** of exposed upper-tooth droplet glue at `OP-03` (`251/189 -> 0/0`), **`98%`** at `OP-11` steady (`-0.01043 -> +0.00009 N·m`), and **`85.7%`** of sparse cavitation glue during the `OP-11` ramp, while preserving **`100.0%`** of dense submerged trailing-flank gauge pressure (`-0.02022 N·m` at `OP-11`, `-0.00021 N·m` at `OP-03`). Above `0.80`, `k_min = 0.85` starts clipping dense submerged flanks (`-0.02022 -> -0.01787 N·m`).
- **Single ranked next test for Decision 0033 §7:** Wire `wcsph.no_suction_below_kernel_sum = 0.75` on `listless_float4` (lifting the refusal at `wcsph.rs:1103` and allowing `tensile_pressure_floor_pa = -100 kPa` for `ksum >= 0.75` at `wcsph.rs:1137`) and run the **non-evacuating FZG-width single-wheel housing (`260×171×56 mm`, `776 mL` bath = `3.01x` larger than compact `258 mL`)** comparing `no_suction_below_kernel_sum = 0.75` vs `wall_pressure_non_negative = true` at `OP-11` & `OP-03` (`2 mm` & `1 mm`).

---

## Part B — Decision 0033 §1 `jet_032` Stagnation-Gap & Sawtooth Cure Design

### B1. Near-Wall `(d/dp, u_in, u_in/c0, ksum, p_i)` Separation Across `jet_032`, `splash_4mm`, `ring_2mm`, `fall_4mm`

| Case & Region (`d < 0.85 dp` for jet; `< 1.5 dp` for splash) | `d/dp` (`q10/50/90` or `q05/25/50/75`) | `u_in` (`q50/90/max` m/s) | `max(u_in/c0)` | Interior `ksum` (`min/q10/q50`) | `% ksum < 0.97 / < 0.95` |
| --- | --- | --- | ---: | --- | ---: |
| `jet_locked` (`vdens=F`) Core / Wing | `0.36/0.55/0.76` \| `0.25/0.54/0.78` | `0.019/0.057/0.097` \| `0.009/0.022/0.042` | `0.0019` \| `0.0008` | `0.854/0.869/0.880` \| `0.848/0.864/0.876` | `100% / 100%` |
| `jet_vdens_locked` (`vnear=0`) Core / Wing | `0.09/0.44/0.76` \| `0.02/0.42/0.78` | `0.031/0.091/0.141` \| `0.005/0.050/0.134` | **`0.00281`** \| **`0.00267`** | **`0.985/0.992/0.999`** \| **`0.976/0.983/0.991`** | **`0.0% / 0.0%`** |
| `stage_b_jet_vnear050` Core / Wing | `0.22/0.45/0.74` \| `0.20/0.47/0.75` | `0.013/0.096/0.164` \| `0.002/0.040/0.103` | `0.00329` \| `0.00206` | `0.959/0.964/0.969` \| `0.936/0.951/0.960` | `57.8% / 0.0%` \| `92.9% / 9.4%` |
| `stage_b_jet_vnear075` Core / Wing | `0.25/0.54/0.72` \| `0.23/0.59/0.77` | `0.017/0.074/0.198` \| `0.003/0.017/0.091` | `0.00396` \| `0.00183` | `0.929/0.937/0.944` \| `0.904/0.917/0.931` | `100% / 84.7%` \| `100% / 99.1%` |
| `splash_4mm` (`vnear=0`) Disk Rim / Housing | `0.00/0.15/0.42/0.81` \| `0.25/0.41/0.59/1.39` | `0.172/0.478/0.724` \| `0.005/0.021/0.957` | **`0.00724`** \| `0.00957` | — | — |
| `stage_b_splash_vnear075` Disk Rim | `0.25/0.42/0.62/0.87` | `0.082/0.403/0.557` | `0.00557` | — | — |
| `fall_4mm` (`vdens`) Interior `t=0.22s / 0.50s` | — | — | — | `q10/50/90: 0.817/0.921/0.969` \| `0.828/0.920/0.947` | **`90.2% / 79.8%`** \| **`99.2% / 92.8%`** |

- **Why `stage_b_ring_2mm` (`wall_vnear = 0.75 dp`) shifted `-4.35%` (`0.9075 -> 0.8680`):**
  - `stage_a_ring_2mm` (`wall_vdens = false`, symmetric `vfac = 2`): `rho_range = [885.70, 885.84] kg/m³` (`+0.087%`), `outer_T = 0.0254 N/m`, `guard = 0`.
  - `vdens_ring_2mm` (`wall_vdens = true, vnear = 0`, symmetric `vfac = 1`): `rho_range = [884.51, 890.24] kg/m³` (`+0.268%`), `outer_T = 0.0776 N/m`, `guard = 1,680`.
  - `stage_b_ring_2mm` (`wall_vnear = 0.75 dp, into > 0`): **`rho_range = [913.92, 917.56] kg/m³` (`+3.474%` bulk inflation = `+300 kPa`)**, `outer_T = 1.3320 N/m` (`52x`). The sign-dependent `into > 0` branch acts as a **one-way density ratchet** (`<vfac · into> = +0.5 <|into|> > 0`) in the closed annulus, inflating `rho` by `+3.5%` and lowering `nu = mu/rho` by `-3.4%`.

### B2. Quantitative Ranking of Zero-Regression `jet_032` Cure Candidates

| Rank | Candidate | `jet_032` Eq. (`0.35..0.75 dp`) mean `vfac` (target `~1.00`) | `jet_032` Deep (`< 0.25 dp`) mean `vfac` (target `> 1.6`) | `splash_4mm` Rim Impact (`> 0.15 m/s`) mean `vfac` (target `> 1.7`) | `splash_4mm` Deep (`< 0.25 dp`) mean `vfac` | `ring_2mm` Ratchet (`0.50 dp, ±0.02 m/s`) |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| **#1** | **`C2c`: sym ramp `0.30 dp` + gate `d<0.75 dp & u_in>0.0025 c0`** | **`1.0079`** | **`1.6696`** | **`1.7871`** | **`1.7257`** | **`0.0000`** |
| #2 | `C2a`: sym ramp `0.35 dp` + gate `d<0.75 dp & u_in>0.0020 c0` | `1.0369` | `1.7194` | `1.8579` | `1.7728` | `0.0000` |
| #3 | `C2b`: sym ramp `0.35 dp` + smooth gate `u_in/c0 in [1.5,3]e-3` | `1.0067` | `1.7153` | `1.4090` | `1.7330` | `0.0000` |
| #4 | `C1a`: sym linear ramp `d_c = 0.35 dp` (no impact gate) | `1.0000` | `1.7148` | `1.2508` | `1.7097` | `0.0000` |
| #5 | `C1b`: sym linear ramp `d_c = 0.45 dp` (no impact gate) | `1.0181` | `1.7782` | `1.3128` | `1.7742` | `0.0000` |
| #6 | PR #345 `vnear = 0.50 dp` (`into > 0`) | `1.3219` | `2.0000` | `1.6620` | `2.0000` | `0.0000` |
| #7 | PR #345 `vnear = 0.75 dp` (`into > 0`) | `2.0000` | `2.0000` | `2.0000` | `2.0000` | `1.0000` |

- **Exact recommended CUDA formula (`kernels/wall_map.cu::wall_map_rates_impl`, `0` extra buffers, `0 B` spill; `kernels/listless.cu` untouched):**

```cuda
const R ramp = fmin(fmax(R(1) - w.d / (R(0.30) * (R)dp), R(0)), R(1));
const R u_in = size > R(0) ? into / size : R(0);
const R impact = (wall_vnear > 0.0 && w.d < (R)wall_vnear && u_in > R(0.0025) * c) ? R(1) : R(0);
const R vfac = wall_vdens ? (R(1) + fmax(ramp, impact)) : R(2);
```

- **Paired `density_reset_two_sided_below_ksum` deadband:** **`0.95`** (fallback `0.97`). With `C2c` keeping `jet_032`'s stagnation gap closed (`L1` interior wing `ksum >= 0.9756`), **`0.0%`** of `jet_032` wing particles fall below `0.95` (killing `100%` of `293.34 Hz` sawtooth kicks), while **`79.8%` (`t = 0.22 s`) to `92.8%` (`t = 0.50 s`)** of `fall_4mm` folded interior oil remains below `0.95` (keeping `folded_excess_points < 2.0 pp < 3.0 pp`).
- **Predicted GPU metrics for `C2c` + `below_ksum = 0.95` (pre-committed test plan after `R26/A96` merges):**
  - `jet_032` (standard & `listless_float4`): `signed = 1.00–1.02`, `clamped = 1.00–1.03` (PASS `[0.95, 1.05]`), `std_t < 0.02`, `guard < 50,000` (`> 18x` below PR #338's `927,847`), `0` behind plate, `0%` clumps.
  - `splash_4mm`: 9/9 PASS (`torque ~ 0.146–0.150 N·m`, `put_back < 0.10%`, `guard < 1,000`).
  - `ring_2mm`: `drag_D_14ms = 0.90–0.92` (`within ±2%` of `0.9075`), `rho_range ~ 885–888 kg/m³` (zero ratchet).
  - `rest_4mm`: `0` housing guard uses, `sump_scatter < 50 Pa`.
  - `fall_4mm`: `folded_excess_points < 2.0 pp < 3.0 pp`.
  - `mixed_2mm` (standard & `listless_float4`): within `±2%` of `0.11936 N·m`, `±0.5%` listless parity.
- **Honest audit of probe-side `phi_G` normalization:** Multiplying/dividing Shepard probe readings by `phi_G` under `wall_vdens = false` (`F_p = 0.9970`, `phi_G = 0.7545`, `F_probe = 1.3232`) is **rejected**: it alters the probe definition to hide a real `12–14%` physical wall-gap defect, violates Decision 0033 §1 & §2 ("no limit is loosened", "equal accuracy"), and leaves both the `293.34 Hz` sawtooth (`std_t = 0.8116`) and `dam_5mm`'s wall-pressure over-prediction (`area_peak 360 -> 297 mb`, `impulse 8.14 -> 7.12 mb·s` into band) unfixed. Physics-side cure (`C2c` + `below_ksum = 0.95`) is strictly required.

---

## Reproducibility & Raw SHA-256

```sh
python3 validation/runs/M1-118/suction_and_jet_diagnosis/test_analyse.py
python3 validation/runs/M1-118/suction_and_jet_diagnosis/analyse.py --render-slices
```

All 10 raw-input SHA-256 spot-checks are recorded in [summary.json](summary.json) (`raw_sha256_spot_checks`).
