# M1-118 `wall_density_prescribed_velocity = true` Check — Results Table (R26/A90)

- **Overall verdict (per `RULES.md`):** `stage1_failed`
- **Code revision:** `f0e76b60a8a92b908f87c43163d44db81db1d791`
- **Raw output directory:** `/work/particlesimulation-data/validation/runs/M1-118/jet_vdens_check/run1`

## Stage 1 — `jet_032` Confirmation (`0.15–0.30 s`)

| Run | Judge `F/flux` (clamped) | Signed `F/flux` | `std_t(F)` | Neg. frac. | Lost mom. | `F_p` | `phi_G` | 1st-layer `S_tot` | Clumps [%] | Behind plate | Guard uses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Archived `jet_locked` (`false`) | 1.5997 | 1.3232 | 0.8116 | 29.1 % | 0.9995 | 0.9970 | 0.7545 | 0.8812 | 0.002 | 0 | 7046 |
| `jet_vdens_locked` | 1.1583 | 0.9997 | 0.4536 | 27.9 % | 1.0002 | 0.9598 | 0.9930 | 0.9971 | 0.000 | 0 | 927847 |
| `jet_vdens_reset_off` | 1.0194 | 1.0186 | 0.0035 | 18.4 % | 1.0010 | 0.9516 | 0.9664 | 0.9846 | 0.000 | 0 | 1024706 |
| `jet_vdens_listless` | 1.1518 | 0.9993 | 0.4379 | 27.7 % | 1.0004 | 0.9603 | 0.9938 | 0.9975 | 0.000 | 0 | 899861 |

## Stage 2 — Small-Set Regression & Diagnostics (`wall_density_prescribed_velocity = true`)

### Regression Cases

| Case | Status | Check | Locked (`false`) | `wall_vdens = true` | Limit | Result |
| --- | --- | --- | ---: | ---: | --- | --- |
| `rest_4mm` | `done` | `housing_guard_uses` | 0 | 25 | at most 0 | **FAIL** |
| `rest_4mm` | `done` | `program_checks` | True | True | yes | **PASS** |
| `rest_4mm` | `done` | `sump_scatter_pa` | 69.26 | 50.97 | below 100 | **PASS** |
| `ring_2mm` | `done` | `deepest_oil_in_wall_spacings` | -0.321462 | 0.000719 | at most 0.5 | **PASS** |
| `ring_2mm` | `done` | `drag_D_14ms` | 0.9075 | 0.9374 | 0.75 to 1.25 | **PASS** |
| `ring_2mm` | `done` | `oil_inside_gap` | True | True | yes | **PASS** |
| `splash_4mm` | `done` | `late_bath_spread_pct` | 0.005 | 0.0037 | below 0.5 | **PASS** |
| `splash_4mm` | `done` | `ledger_closes` | True | True | yes | **PASS** |
| `splash_4mm` | `done` | `parity_put_back_pp` | 0.0843 | 2.1079 | -0.1 to 0.1 | **FAIL** |
| `splash_4mm` | `done` | `parity_torque_pct` | 0.1447 | 69.8 | -5 to 5 | **FAIL** |
| `splash_4mm` | `done` | `program_checks` | True | True | yes | **PASS** |
| `splash_4mm` | `done` | `put_back_pct` | 0.0843 | 2.1922 | below 0.161 | **FAIL** |
| `splash_4mm` | `done` | `runaways` | 0 | 0 | at most 0 | **PASS** |
| `splash_4mm` | `done` | `sump_scatter_pa` | 93.19 | 96.75 | below 124 | **PASS** |
| `splash_4mm` | `done` | `torque_nm` | 0.1447 | 0.2457 | 0.1 to 0.2 | **FAIL** |
| `mixed_2mm` | `refused_saved_state` | — | — | — | — | error: /work/particlesimulation-data/validation/metrics/small_set/states/base_2mm_3s.bin belongs to another case; different: wcsph.wall_density_prescribed_velocity |
| `fall_4mm` | `done` | `clumps_pct` | — | 0 | below 5 | **PASS** |
| `fall_4mm` | `done` | `deepest_oil_in_wall_spacings` | — | 2.98e-06 | at most 0.5 | **PASS** |
| `fall_4mm` | `done` | `folded_excess_points` | — | 1.318 | below 3 | **PASS** |

### Diagnostic Cases (`dam_5mm`, `tank_h40` order 0)

| Case | Metric | Locked (`false`) | `wall_vdens = true` | `cases.json` limit |
| --- | --- | ---: | ---: | --- |
| `dam_5mm` | `front_speed` | 1.7871 | 1.7568 | 1.4 to 1.72 |
| `dam_5mm` | `area_peak_mb` | 360.39 | 297.31 | 75.06 to 130.98 |
| `dam_5mm` | `later_over_measured` | 1.8887 | 1.7042 | 0.9166 to 1.1348 |
| `dam_5mm` | `impulse_88ms_mb_s` | 8.138 | 7.1246 | 2.124 to 7.672 |
| `tank_h40` | `worst_pressure_error_pct` | 1.74 | 2.0274 | at most 2 |
| `tank_h40` | `fastest_mm_s` | 295.44671 | 106.7646 | at most 9.9 |
| `tank_h40` | `none_lost` | True | True | yes |
