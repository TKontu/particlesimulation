# Sort, reach test and half maps together: does an answer of the small set change? cannot be told

LLM-built, not expert-reviewed. Rules: validation/runs/M1-118/full_set_options/RULES.md. Program `e54c535b23d745929c07ec6c581497616d3ac74a`, built by the launcher from this revision.

All three options are on together in `splash_4mm` and `mixed_2mm` only. Times the sort moved the particles there: `splash_4mm` 0, `mixed_2mm` 1.

**Another card of this project was at work** at the end: `448d515b13` (gpu.a2000:1GB; M1-118 central viscosity form, rest of the small set, part 2 of 4: 12 runs; no time judged, may share the card). Also a lease without a card at the start: `d6311fbfe3` (cpu:4; M1-118 central set: host tests (A79)), a lease without a card at the start: `4554316c52` (cpu:2; M1-118 records: small-set host tests on the combined state), a lease without a card at the start: `3fc122197c` (cpu:4; M1-115 shift f32: host study, release program). Speed decides nothing in this check.

**Proposed next:** the open cases run again by name. Nothing becomes the only way until they are told. The planner decides.

| case | options on | changed? | why |
| --- | --- | --- | --- |
| `rest_4mm` | reach, half | no | - |
| `ring_2mm` | reach, half | no | - |
| `splash_4mm` | sort, reach, half | no | - |
| `mixed_2mm` | sort, reach, half | no | - |
| `tank_h40` | reach, half | no | fastest_mm_s: inside the 30.91 to 315.8 of eight orders in memory; one run cannot show less |
| `rest_edges_4mm` | reach, half | no | - |
| `couette_050` | reach, half | no | - |
| `blob_flight` | reach, half | **cannot be told** | worst_place_off_spacings: outside its limit in the reference, and the rules give no scatter for it |
| `two_rollers` | reach, half | no | - |
| `film_roll` | reach, half | no | never a pass; stopped by the same guard at 0.7723 s, reference 0.7713 s (+0.1 %) |
| `film_thin` | reach, half | no | never a pass; stopped by the same guard at 1.1062 s, reference 1.1062 s (+0.0 %) |
| `dam_5mm` | reach, half | no | - |
| `drain_n10` | sort | no | - |
| `emitter_n10` | sort | no | - |
| `jet_032` | reach, half | no | - |
| `fall_4mm` | reach, half | no | - |

## Figures

| case | figure | reference | with options | limit | changed? |
| --- | --- | ---: | ---: | ---: | ---: |
| `rest_4mm` | sump_scatter_pa | 69.26 | 69.13 | below 100 | no |
| `rest_4mm` | housing_guard_uses | 0 | 0 | at most 0 | no |
| `rest_4mm` | program_checks | yes | yes | yes | no |
| `ring_2mm` | drag_D_14ms | 0.9075 | 0.9075 | 0.75 to 1.25 | no |
| `ring_2mm` | deepest_oil_in_wall_spacings | -0.32146 | -0.32163 | at most 0.5 | no |
| `ring_2mm` | oil_inside_gap | yes | yes | yes | no |
| `splash_4mm` | sump_scatter_pa | 93.19 | 93.16 | below 124 | no |
| `splash_4mm` | runaways | 0 | 0 | at most 0 | no |
| `splash_4mm` | torque_nm | 0.1447 | 0.1406 | 0.1 to 0.2 | no |
| `splash_4mm` | late_bath_spread_pct | 0.005 | 0.0049 | below 0.5 | no |
| `splash_4mm` | put_back_pct | 0.0843 | 0.0747 | below 0.161 | no |
| `splash_4mm` | ledger_closes | yes | yes | yes | no |
| `splash_4mm` | program_checks | yes | yes | yes | no |
| `mixed_2mm` | ledger_closes | yes | yes | yes | no |
| `mixed_2mm` | runaways | 1 | 1 | at most 1 | no |
| `mixed_2mm` | torque_nm | 0.11936 | 0.11936 | within 2 % of accepted | no |
| `mixed_2mm` | program_checks | yes | yes | yes | no |
| `tank_h40` | worst_pressure_error_pct | 1.7352 | 1.5751 | at most 2 | no |
| `tank_h40` | fastest_mm_s | 295.45 | 84.787 | at most 9.9 | no |
| `tank_h40` | none_lost | yes | yes | yes | no |
| `rest_edges_4mm` | sump_scatter_pa | 100.95 | 101.04 | below 100 | no |
| `rest_edges_4mm` | housing_guard_uses | 0 | 0 | at most 0 | no |
| `rest_edges_4mm` | box_guard_uses | 0 | 0 | at most 0 | no |
| `rest_edges_4mm` | program_checks | yes | yes | yes | no |
| `couette_050` | profile_error_pct | 0.74414 | 0.74415 | at most 3 | no |
| `couette_050` | torque_error_pct | 37.707 | 37.708 | at most 3 | no |
| `blob_flight` | centre_off_parabola_spacings | 0.064873 | 0.064873 | at most 0.1 | no |
| `blob_flight` | worst_place_off_spacings | 1.6846 | 1.6846 | at most 1 | cannot be told |
| `two_rollers` | torque_difference_pct | 0.0069399 | 0.014525 | at most 2 | no |
| `two_rollers` | bodies_add_up | yes | yes | yes | no |
| `two_rollers` | program_checks | yes | yes | yes | no |
| `dam_5mm` | front_speed | 1.7871 | 1.7855 | 1.4 to 1.72 | no |
| `dam_5mm` | area_peak_mb | 360.39 | 339.55 | 75.06 to 130.98 | no |
| `dam_5mm` | later_over_measured | 1.8887 | 1.8714 | 0.916579 to 1.13478 | no |
| `dam_5mm` | impulse_88ms_mb_s | 8.138 | 8.0342 | 2.124 to 7.672 | no |
| `drain_n10` | cd | 0.71879 | 0.71889 | 0.6 to 0.63 | no |
| `drain_n10` | cd_spread_pct | 1.0235 | 1.0825 | at most 5 | no |
| `emitter_n10` | plane_20mm_error_pct | 0.028528 | 0.028528 | at most 1 | no |
| `emitter_n10` | plane_floor_error_pct | 0.028528 | 0.01252 | at most 1 | no |
| `emitter_n10` | sink_error_pct | 0.0085178 | 0.0085178 | at most 1 | no |
| `jet_032` | force_over_momentum_flux | 1.5988 | 1.604 | 0.95 to 1.05 | no |
| `jet_032` | clumps_pct | 0.002206 | 0.002939 | below 5 | no |
| `jet_032` | most_behind_plate_at_a_saved_time | 0 | 0 | at most 4 | no |
| `fall_4mm` | folded_excess_points | 1.631 | 1.558 | below 3 | no |
| `fall_4mm` | clumps_pct | 0 | 0 | below 5 | no |
| `fall_4mm` | deepest_oil_in_wall_spacings | 0 | 2.98e-06 | at most 0.5 | no |

## Cost

**3.47 GPU-hours per simulated second of mixed oil**, over 400 steps of `mixed_2mm`, sort included, one run. To compare: without options 11.7, with the sort 4.1, first milestone 5, target 1.15. Decision 0033 asks for 2000 steps twice, so this is an indication.

Million fluid-particle-steps per second. The reference comes from another lease and an older program: an indication too.

| case | reference | with options | ratio |
| --- | ---: | ---: | ---: |
| `rest_4mm` | 4.367 | 4.539 | 1.04 |
| `ring_2mm` | 3.618 | 3.506 | 0.97 |
| `splash_4mm` | 3.791 | 4.030 | 1.06 |
| `mixed_2mm` | 1.234 | 4.039 | 3.27 |
| `tank_h40` | 3.284 | 3.209 | 0.98 |
| `rest_edges_4mm` | 3.987 | 4.229 | 1.06 |
| `couette_050` | 2.859 | 3.029 | 1.06 |
| `blob_flight` | 2.658 | 2.632 | 0.99 |
| `two_rollers` | 3.466 | 3.680 | 1.06 |
| `film_roll` | - | - | - |
| `film_thin` | - | - | - |
| `dam_5mm` | 2.742 | 2.948 | 1.08 |
| `drain_n10` | 2.923 | 3.696 | 1.26 |
| `emitter_n10` | 1.785 | 2.031 | 1.14 |
| `jet_032` | 2.801 | 2.936 | 1.05 |
| `fall_4mm` | 2.565 | 2.663 | 1.04 |

## Early and late

| case | sorts | steps/s, first quarter | steps/s, last quarter | steps covered |
| --- | ---: | ---: | ---: | ---: |
| `splash_4mm` | 0 | 86.8 | 90.1 | 367 to 10999 |
| `mixed_2mm` | 1 | - | - | too few times |
| `drain_n10` | not recorded | 71.2 | 119.2 | 0 to 24640 |
| `emitter_n10` | not recorded | 854.7 | 902.3 | 0 to 53387 |

What is lost between two sorts cannot be read from this: the tanks do not record their sorts and their liquid changes, the splash is short, and the mixed case has 400 steps.

## Pictures of the films that stopped

- `film_roll`: /work/particlesimulation-data/validation/runs/M1-118/full_set_options/full/film_roll/slices.png
- `film_thin`: /work/particlesimulation-data/validation/runs/M1-118/full_set_options/full/film_thin/slices.png
