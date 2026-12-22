# M1-118 Confirmatory RTX A2000 Check of `wall_density_prescribed_velocity = true` (R26/A90)

**LLM-built (R26/A90), not expert-reviewed.** Zero solver edits (`crates/` and `kernels/` completely untouched; release binary built from `f0e76b60a8a92b908f87c43163d44db81db1d791`). Pre-committed pass/fail and regression rules were committed in [RULES.md](RULES.md) (`f0e76b6`) **before** any GPU runs. All runs executed on one leased RTX A2000 12 GB (GPU 4; paused GPU 3 and RTX 3090s never touched) via `gq`. Raw outputs live at `/work/particlesimulation-data/validation/runs/M1-118/jet_vdens_check/run1` (all SHA-256 digests recorded in [result.json](result.json) and §5 below).

## Executive Verdict

- **Pre-committed `RULES.md` verdict:** **`stage1_failed`** (zero limits loosened).
- **What Stage 1 confirmed (exact match to R26/A87's two-defect diagnosis):**
  1. Enabling `wcsph.wall_density_prescribed_velocity = true` on `jet_032` with locked `density_reset_two_sided@100` (`jet_vdens_locked`) **completely closes the wall gap** (`phi_G: 0.7545 -> 0.9930`, 1st-layer `S_tot: 0.8812 -> 0.9971`) and cuts **signed `force_over_momentum_flux` from `1.3232` to `0.9997`** (exact `1.000`, lost momentum `1.0002`, `0` particles behind plate, `0.000%` clumps).
  2. However, closing the stagnation-core wall gap does **not** eliminate the `293.34 Hz` `density_reset_two_sided@100` (`pfloor = -100 kPa`) sawtooth in the thin outer wings: `std_t(F) = 0.4536`, `27.9%` negative probes, and **clamped `F/flux = 1.1583`** (`|clamped - 1| = 0.1583`, just above the pre-committed `<= 0.15` Stage 2 gate, and `judges.jet` refuses it as `clamped force not steady`).
  3. Turning off density reset (`jet_vdens_reset_off`, `density_reset_interval_steps = 0`) eliminates the wing sawtooth (`std_t(F): 0.4536 -> 0.0035`, `130×` drop) and **passes `[0.95, 1.05]` cleanly at `1.0194` clamped / `1.0186` signed** (`0` behind plate, `0.000%` clumps).
  4. `listless_float4 = true` parity (`jet_vdens_listless`) matches `jet_vdens_locked` (`0.9993` signed / `1.1518` clamped, `0` behind plate, `0.000%` clumps) at **2.36× speedup** (`80 s` vs `189 s`).
- **Critical Stage 2 discovery (why running Stage 2 in diagnostic mode was essential):**
  - Enabling `wall_density_prescribed_velocity = true` globally causes a **`132×` surge in `wall_map_guard` uses on `jet_032`** (`7 046 -> 927 847`) and triggers **major regressions on `splash_4mm` and `rest_4mm`**:
    - **`splash_4mm` FAILS 4 checks:** `put_back_pct` jumps **`26.0×`** (`0.0843% -> 2.1922%`, `910` particles put back, `201 646` guard uses including `188 508` on the disk; limit `< 0.161%`, parity `±0.1 pp`), and `torque_nm` jumps **`+69.8%`** (`0.1447 -> 0.2457 N m`, limit `[0.1, 0.2]`, parity `±5%`) driven by `36.6×` larger disk guard torque impulse (`0.009542 N m s` vs `0.000261 N m s` locked) and tighter rim contact. (`runaways = 0`, `sump_scatter_pa = 96.75 Pa`, `late_bath_spread_pct = 0.0037%`, `ledger_closes = true` all pass.)
    - **`rest_4mm` FAILS `housing_guard_uses`:** `0 -> 25` (limit `<= 0`), although `sump_scatter_pa` improves (`69.26 -> 50.97 Pa`).
    - **`ring_2mm` and `fall_4mm` PASS** all `cases.json` limits (`ring_2mm`: `drag_D_14ms = 0.9374`, `deepest_oil_in_wall_spacings = +0.00072 dp`; `fall_4mm`: `folded_excess_points = 1.318 < 3.0`, `clumps_pct = 0%`, `deepest_oil_in_wall_spacings = 2.98e-6 dp`).
    - **`mixed_2mm`:** refused by `SavedState::check` (`base_2mm_3s.bin` was saved with `wall_density_prescribed_velocity = false`; reported honestly with zero solver edits).
    - **`dam_5mm` (diagnostic, `fig20_curves.csv` read from `/work/particlesimulation/validation/runs/M1-027/fig20_curves.csv`):** all 4 Lobovsky scores improve (`front_speed: 1.7871 -> 1.7568`, `area_peak_mb: 360.39 -> 297.31`, `later_over_measured: 1.8887 -> 1.7042`, `impulse_88ms_mb_s: 8.1380 -> 7.1246` — **now inside** `[2.124, 7.672]`).
    - **`tank_h40` (diagnostic, order 0):** `fastest_mm_s` drops `-63.9%` (`295.45 -> 106.76 mm/s`, still `> 9.9 mm/s`), while `worst_pressure_error_pct` edges slightly over the `2.0%` limit (`1.74% -> 2.0274%`).

**Recommendation:** Do **not** enable `wall_density_prescribed_velocity = true` globally in `SCHEME.json`. Halving the wall-normal compression rate cures `jet_032`'s `+32%` signed excess (`1.3232 -> 0.9997`) and improves `dam_5mm`, but it weakens the hydrodynamic wall cushion enough to cause massive wall-map guard engagement on high-shear/splash walls (`splash_4mm` `put_back_pct` `26×`, torque `+69.8%`; `rest_4mm` `25` housing guard uses; `jet_032` `132×` guard uses), AND leaves the `293.3 Hz` outer-wing two-sided density-reset sawtooth active. The next solver-design step should test the existing near-wall hybrid (`wall_density_ghost_within_spacings` — keeping ghost velocity only inside the innermost cushion `< d_c`, or a distance-blended wall density rate) paired with gating negative two-sided density reset away from thin/sparse wall films.

![M1-118 jet_032 confirmatory check: locked wall_vdens=false vs wall_vdens=true 2D particle slices, radial plate pressure profile, and plate force time series](slices_jet_vdens_check.png)

## 1. Stage 1 — `jet_032` Confirmatory Results (`0.15–0.30 s`)

Basis: 80 wall probes `w-40..w39` (`10 mm` spacing, `|y - y_axis| <= 0.40 m`) over `0.15–0.30 s`, `p_stag = 3 908.24 Pa`, momentum flux `781.648 N/m`. Reference: exact `1.0000`, `cases.json` limits `[0.95, 1.05]`, `clumps_pct < 5%`, `most_behind_plate <= 4`.

| Run | Clamped `F/flux` | Signed `F/flux` | `std_t(F)` | Neg. frac. | Dom. freq. [Hz] | Lost mom. | `F_p` | `phi_G` | 1st-layer `S_tot` | Clumps [%] | Behind plate | Guard uses | Wall time [s] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Archived `jet_locked` (`false`) | `1.5997` | `1.3232` | `0.8116` | `29.1 %` | `293.34` | `0.9995` | `0.9970` | `0.7545` | `0.8812` | `0.002` | `0` | `7 046` | — |
| `jet_vdens_locked` (`true`, reset@100) | `1.1583`\* | **`0.9997`** | `0.4536` | `27.9 %` | `293.34` | `1.0002` | `0.9598` | `0.9930` | `0.9971` | `0.000` | `0` | `927 847` | `189` |
| `jet_vdens_reset_off` (`true`, reset=0) | **`1.0194`** | **`1.0186`** | **`0.0035`** | `18.4 %` | `6.67` | `1.0010` | `0.9516` | `0.9664` | `0.9846` | `0.000` | `0` | `1 024 706` | `195` |
| `jet_vdens_listless` (`true`, `listless_float4`) | `1.1518`\* | **`0.9993`** | `0.4379` | `27.7 %` | `293.34` | `1.0004` | `0.9603` | `0.9938` | `0.9975` | `0.000` | `0` | `899 861` | `80` |

\* `judges.jet` refuses to judge `jet_vdens_locked` and `jet_vdens_listless` (`clamped force not steady`) due to the `293.34 Hz` wing density-reset sawtooth.

## 2. Stage 2 — Small-Set Regression & Diagnostics (`wall_density_prescribed_velocity = true`)

Run in diagnostic mode (`--force-stage2`) after Stage 1 to expose downstream regression and `dam_5mm` / `splash_4mm` guard impacts while preserving the pre-committed `RULES.md` verdict (`stage1_failed`).

### Regression Cases

| Case | Check | Locked (`false`) | `wall_vdens = true` | Limit (`cases.json` / `RULES.md`) | Verdict |
| --- | --- | ---: | ---: | --- | --- |
| `rest_4mm` | `sump_scatter_pa` | `69.26` | `50.97` | `< 100` | **PASS** |
| `rest_4mm` | `housing_guard_uses` | `0` | **`25`** | `<= 0` | **FAIL** |
| `rest_4mm` | `program_checks` | `true` | `true` | `true` | **PASS** |
| `ring_2mm` | `drag_D_14ms` | `0.9075` | `0.9374` | `[0.75, 1.25]` | **PASS** |
| `ring_2mm` | `deepest_oil_in_wall_spacings` | `-0.3215` | `+0.00072` | `<= 0.5` | **PASS** |
| `ring_2mm` | `oil_inside_gap` | `true` | `true` | `true` | **PASS** |
| `splash_4mm` | `sump_scatter_pa` | `93.19` | `96.75` | `< 124` | **PASS** |
| `splash_4mm` | `runaways` | `0` | `0` | `<= 0` | **PASS** |
| `splash_4mm` | `torque_nm` | `0.1447` | **`0.2457`** (`+69.8%`) | `[0.1, 0.2]` & `±5%` | **FAIL** |
| `splash_4mm` | `late_bath_spread_pct` | `0.005` | `0.0037` | `< 0.5` | **PASS** |
| `splash_4mm` | `put_back_pct` | `0.0843` | **`2.1922`** (`+2.11 pp`) | `< 0.161` & `±0.1 pp` | **FAIL** |
| `splash_4mm` | `ledger_closes` / `program_checks` | `true` / `true` | `true` / `true` | `true` / `true` | **PASS** |
| `mixed_2mm` | resume `base_2mm_3s.bin` | `0.11936 N m` | `refused_saved_state` | `SavedState::check` | **SKIPPED (refused)** |
| `fall_4mm` | `folded_excess_points` | `1.63` | `1.318` | `< 3.0` | **PASS** |
| `fall_4mm` | `clumps_pct` | `0.0` | `0.0` | `< 5.0` | **PASS** |
| `fall_4mm` | `deepest_oil_in_wall_spacings` | `0.0` | `2.98e-6` | `<= 0.5` | **PASS** |

- `splash_4mm` wall-map guard breakdown: `201 646` total uses (`housing: 8 640`, `disk: 188 508`, `collector_tank: 4 498`), `910` particles ever put back (`2.1922%`), max uses on one particle `3 144`, disk guard `moment_origin_nm_s[2] = +0.009542 N m s`.

### Diagnostic Cases (`dam_5mm`, `tank_h40` order 0)

| Case | Metric | Locked (`false`) | `wall_vdens = true` | `cases.json` limit |
| --- | --- | ---: | ---: | --- |
| `dam_5mm` | `front_speed` | `1.7871` | `1.7568` | `[1.40, 1.72]` |
| `dam_5mm` | `area_peak_mb` | `360.39` | `297.31` (`-17.5%`) | `[75.06, 130.98]` |
| `dam_5mm` | `later_over_measured` | `1.8887` | `1.7042` (`-9.8%`) | `[0.9166, 1.1348]` |
| `dam_5mm` | `impulse_88ms_mb_s` | `8.1380` | **`7.1246`** (`-12.5%`, inside!) | `[2.124, 7.672]` |
| `tank_h40` | `worst_pressure_error_pct` | `1.74 %` | `2.0274 %` | `<= 2.0 %` |
| `tank_h40` | `fastest_mm_s` | `295.45` | `106.76` (`-63.9%`) | `<= 9.9` |
| `tank_h40` | `none_lost` | `true` | `true` | `true` |

## 3. Raw Outputs & SHA-256 Digests

All raw outputs (`> 100 kB`) are stored outside git at `/work/particlesimulation-data/validation/runs/M1-118/jet_vdens_check/run1`. Full SHA-256 manifest is recorded in `result.json` (`raw_sha256`), including `program`, all 10 `cases/*.json`, and every `*/record.json` and `*/record_probes.csv`.

## 4. Reproduce

```sh
bash validation/runs/M1-118/jet_vdens_check/run_check.sh /work/particlesimulation-data/validation/runs/M1-118/jet_vdens_check/run1
python3 validation/runs/M1-118/jet_vdens_check/test_analyse.py
```
