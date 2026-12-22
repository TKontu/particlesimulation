# Official Decision 0033 §2 2000-Step `mixed_2mm` & Full Small-Set Verification (`listless_float4`)

LLM-built (R26/A91), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Verdict: **`fail_accuracy`**.

## 1. Official Decision 0033 §2 Speed Measure (`mixed_2mm`, 2000 steps from `base_2mm_3s.bin`)

| repeat | steps | sim time [ms] | loop [s] | M ps/s | GPU-h/s | VRAM [MiB] | clock [MHz] | torque [N m] | diff vs 0.11936 | runaways | listless |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `R1` | 1996 | 13.609 | 42.62 | 16.115 | **0.8698** | 610.0 | 1483.2 | 0.11809 | -1.06% | 1 | `listless_float4 (0)` |
| `R2` | 1996 | 13.609 | 43.38 | 15.831 | **0.8855** | 610.0 | 1464.9 | 0.11809 | -1.06% | 1 | `listless_float4 (0)` |

- **Mean:** **0.8776 GPU-h/s** (target `<= 1.15 GPU-h/s`), **15.973 M ps/s**, repeat difference **1.77%** (limit `<= 2.0%`).

## 2. Full Small Set (`run.py full --with ...`)

| case | status | check | value | limit | accepted | word | M ps/s | speed vs accepted |
| --- | --- | --- | ---: | --- | ---: | --- | ---: | ---: |
| `rest_4mm` | done | `sump_scatter_pa` | 69.12 Pa | below 100 | 69.26 | passes | 14.162 | 3.24x |
|  |  | `housing_guard_uses` | 0 | at most 0 | 0 | passes |  |  |
|  |  | `program_checks` | yes | yes | yes | passes |  |  |
| `ring_2mm` | done | `drag_D_14ms` | 0.9075 of exact | 0.75 to 1.25 | 0.9075 | passes | 12.017 | 3.32x |
|  |  | `deepest_oil_in_wall_spacings` | -0.32164 spacings | at most 0.5 | -0.32146 | passes |  |  |
|  |  | `oil_inside_gap` | yes | yes | yes | passes |  |  |
| `splash_4mm` | done | `sump_scatter_pa` | 93.18 Pa | below 124 | 93.19 | passes | 10.631 | 2.80x |
|  |  | `runaways` | 0 particles | at most 0 | 0 | passes |  |  |
|  |  | `torque_nm` | 0.141 N m | 0.1 to 0.2 | 0.1447 | passes |  |  |
|  |  | `late_bath_spread_pct` | 0.0049 % | below 0.5 | 0.005 | passes |  |  |
|  |  | `put_back_pct` | 0.0675 % of liquid | below 0.161 | 0.0843 | passes |  |  |
|  |  | `ledger_closes` | yes | yes | yes | passes |  |  |
|  |  | `program_checks` | yes | yes | yes | passes |  |  |
| `mixed_2mm` | done | `ledger_closes` | yes | yes | yes | passes | 15.586 | 12.63x |
|  |  | `runaways` | 1 particles | at most 1 | 1 | passes |  |  |
|  |  | `torque_nm` | 0.11936 N m | within 2 % of accepted | 0.11936 | passes |  |  |
|  |  | `program_checks` | yes | yes | yes | passes |  |  |
| `tank_h40` | done | `worst_pressure_error_pct` | 1.5618 % | at most 2 | - | passes | 10.733 | - |
|  |  | `fastest_mm_s` | 45.82 mm/s | at most 9.9 | - | fails, known |  |  |
|  |  | `none_lost` | yes | yes | - | passes |  |  |
| `rest_edges_4mm` | done | `sump_scatter_pa` | 101.02 Pa | below 100 | - | fails, known and worse | 12.260 | - |
|  |  | `housing_guard_uses` | 0 | at most 0 | - | passes |  |  |
|  |  | `box_guard_uses` | 0 | at most 0 | - | passes |  |  |
|  |  | `program_checks` | yes | yes | - | passes |  |  |
| `couette_050` | done | `profile_error_pct` | 0.74415 % of wall speed | at most 3 | - | passes | 12.008 | - |
|  |  | `torque_error_pct` | 37.708 % | at most 3 | - | fails, known and worse |  |  |
| `blob_flight` | done | `centre_off_parabola_spacings` | 0.065455 spacings | at most 0.1 | - | passes | 7.795 | - |
|  |  | `worst_place_off_spacings` | 1.522 spacings | at most 1 | - | fails, known |  |  |
| `two_rollers` | done | `torque_difference_pct` | 0.047445 % | at most 2 | - | passes | 10.677 | - |
|  |  | `bodies_add_up` | yes | yes | - | passes |  |  |
|  |  | `program_checks` | yes | yes | - | passes |  |  |
| `film_roll` | stopped | - | - | - | - | **stopped**: step 41700, t = 0.7741 s: max |u| = 3.002661935113925 m/s exceeds 0.3 c0 = 3 m/s at step 41700; first exceeding particle 43155 at step 41686: sound speed assumption broken | - | - |
| `film_thin` | stopped | - | - | - | - | **stopped**: step 7449, t = 1.1062 s: max |u| = 3.0036129046159057 m/s exceeds 0.3 c0 = 3 m/s at step 7449; first exceeding particle 744 at step 7447: sound speed assumption broken | - | - |
| `dam_5mm` | done | `front_speed` | 1.7858 of sqrt(g H) | 1.4 to 1.72 | - | fails, known | 11.806 | - |
|  |  | `area_peak_mb` | 314.75 mb | 75.06 to 130.98 | - | fails, known |  |  |
|  |  | `later_over_measured` | 1.9041 of measured | 0.916579 to 1.13478 | - | fails, known and worse |  |  |
|  |  | `impulse_88ms_mb_s` | 8.1593 mb s | 2.124 to 7.672 | - | fails, known and worse |  |  |
| `drain_n10` | done | `cd` | 0.71855 | 0.6 to 0.63 | - | fails, known | 5.563 | - |
|  |  | `cd_spread_pct` | 1.024 % of Cd | at most 5 | - | passes |  |  |
| `emitter_n10` | done | `plane_20mm_error_pct` | 0.048537 % | at most 1 | - | passes | 2.902 | - |
|  |  | `plane_floor_error_pct` | 0.028528 % | at most 1 | - | passes |  |  |
|  |  | `sink_error_pct` | 0.0085178 % | at most 1 | - | passes |  |  |
| `jet_032` | done | `force_over_momentum_flux` | 1.6048 | 0.95 to 1.05 | - | fails, known and worse | 7.897 | - |
|  |  | `clumps_pct` | 0.002947 % | below 5 | - | passes |  |  |
|  |  | `most_behind_plate_at_a_saved_time` | 0 particles | at most 4 | - | passes |  |  |
| `fall_4mm` | done | `folded_excess_points` | 1.284 percentage points | below 3 | - | passes | 9.964 | - |
|  |  | `clumps_pct` | 0 % | below 5 | - | passes |  |  |
|  |  | `deepest_oil_in_wall_spacings` | 2.98e-06 spacings | at most 0.5 | - | passes |  |  |
| `wall_read` | done | `S_error` | 0.02364 | below 0.02 | 0.02364 | fails, known | - | - |
|  |  | `G_error_of_full_push` | 0.04089 of a full push | below 0.1 | 0.04089 | passes |  |  |
|  |  | `distance_error_spacings` | 0.2311 spacings | below 0.2 | 0.2311 | fails, known |  |  |
