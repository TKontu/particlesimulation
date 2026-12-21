# The rest of the small set with the central viscosity form

LLM-built, not expert-reviewed. Program `2ca19a5dcc728768ce3f832c75f10c928419ae7c`. No time is judged.

**Word by RULES.md: cannot be told**
- film_thin: torque_error_pct: misses the limit; there is no value without the form to compare with
- splash_4mm: torque, with over without: a rise larger than the missing moment explains (7.6 %): the cause comes first
- film_roll: torque_error_pct: misses the limit; there is no value without the form to compare with
- film_roll: thrown_off: misses the limit; there is no value without the form to compare with
- film_roll: lost: misses the limit; there is no value without the form to compare with

| case | word | why |
| --- | --- | --- |
| `couette_050` | ready | - |
| `ring_2mm` | ready | - |
| `two_rollers` | ready | - |
| `film_thin` | cannot be told | torque_error_pct: misses the limit; there is no value without the form to compare with |
| `tank_h40` | ready | fastest_mm_s: no worse than eight orders in memory without the form |
| `rest_4mm` | ready | - |
| `blob_flight` | ready | worst_place_off_spacings: misses the limit as before, no worse |
| `rest_edges_4mm` | ready | sump_scatter_pa: 4 of 4 miss the limit without the form, none with it |
| `splash_4mm` | cannot be told | torque, with over without: a rise larger than the missing moment explains (7.6 %): the cause comes first |
| `film_roll` | cannot be told | torque_error_pct: misses the limit; there is no value without the form to compare with; thrown_off: misses the limit; there is no value without the form to compare with; lost: misses the limit; there is no value without the form to compare with |
| `fall_4mm` | ready | - |

| case | figure | limit | without the form | with it | word |
| --- | --- | --- | ---: | ---: | ---: |
| `couette_050` | profile_error_pct | at most 3 % of wall speed | not run here | 1.9685 | ready |
|  | torque_error_pct | at most 3 % | not run here | 0.90683 | ready |
| `ring_2mm` | drag_D_14ms | 0.75 to 1.25 of exact | 0.9075 | 1.0996 | ready |
|  | deepest_oil_in_wall_spacings | at most 0.5 spacings | -0.32146 | -0.054952 | ready |
|  | oil_inside_gap | yes | yes | yes | ready |
| `two_rollers` | torque_difference_pct | at most 2 % | 0.0069399 | 0.022242 | ready |
|  | bodies_add_up | yes | yes | yes | ready |
|  | program_checks | yes | yes | yes | ready |
| `film_thin` | torque_error_pct | at most 10 % | stopped | 130.84 | cannot be told |
|  | lost | at most 0 particles | stopped | 0 | ready |
| `tank_h40` | worst_pressure_error_pct | at most 2 % | 1.7352 | 1.9237 | ready |
|  | fastest_mm_s | at most 9.9 mm/s | 295.45 | 72.838 | ready |
|  | none_lost | yes | yes | yes | ready |
| `rest_4mm` | sump_scatter_pa | below 100 Pa | 69.26 | 69.24 | ready |
|  | housing_guard_uses | at most 0 | 0 | 0 | ready |
|  | program_checks | yes | yes | yes | ready |
| `blob_flight` | centre_off_parabola_spacings | at most 0.1 spacings | 0.064873 | 0.064203 | ready |
|  | worst_place_off_spacings | at most 1 spacings | 1.6846 | 1.5119 | ready |
| `rest_edges_4mm` | sump_scatter_pa | below 100 Pa | 100.95, 101, 100.98, 100.97 | 99.59, 99.59, 99.59, 99.6 | ready |
|  | housing_guard_uses | at most 0 | 0, 0, 0, 0 | 0, 0, 0, 0 | ready |
|  | box_guard_uses | at most 0 | 0, 0, 0, 0 | 0, 0, 0, 0 | ready |
|  | program_checks | yes | yes, yes, yes, yes | yes, yes, yes, yes | ready |
| `splash_4mm` | sump_scatter_pa | below 124 Pa | 93.18, 93.18, 93.18, 93.19, 93.18, 93.18 | 92.96, 92.96, 92.96, 92.96, 92.96, 92.96 | ready |
|  | runaways | at most 0 particles | 0, 0, 0, 0, 0, 0 | 0, 0, 0, 0, 0, 0 | ready |
|  | torque_nm | 0.1 to 0.2 N m | 0.1414, 0.1414, 0.1445, 0.1447, 0.1413, 0.1445 | 0.1618, 0.1619, 0.1618, 0.1617, 0.1617, 0.1618 | ready |
|  | late_bath_spread_pct | below 0.5 % | 0.0049, 0.0049, 0.0049, 0.005, 0.005, 0.0049 | 0.0053, 0.0054, 0.0052, 0.0055, 0.0054, 0.0055 | ready |
|  | put_back_pct | below 0.161 % of liquid | 0.0771, 0.0867, 0.0819, 0.0843, 0.0819, 0.0819 | 0.0747, 0.0699, 0.065, 0.0771, 0.0747, 0.0795 | ready |
|  | ledger_closes | yes | yes, yes, yes, yes, yes, yes | yes, yes, yes, yes, yes, yes | ready |
|  | program_checks | yes | yes, yes, yes, yes, yes, yes | yes, yes, yes, yes, yes, yes | ready |
| `film_roll` | torque_error_pct | at most 10 % | stopped | 11.848 | cannot be told |
|  | rising_over_falling | 1.107 to 1.353 | stopped | 1.2026 | ready |
|  | thrown_off | at most 0 particles | stopped | 795 | cannot be told |
|  | lost | at most 0 particles | stopped | 678 | cannot be told |
| `fall_4mm` | folded_excess_points | below 3 percentage points | 1.631 | 1.204 | ready |
|  | clumps_pct | below 5 % | 0 | 0 | ready |
|  | deepest_oil_in_wall_spacings | at most 0.5 spacings | 0 | 2.98e-06 | ready |

**Torque of `splash_4mm`, six orders in memory each:** +13.2 % with the form, 95 % interval +11.9 to +14.5 %: a rise larger than the missing moment explains (7.6 %): the cause comes first. Scatter of one run: 1.2 % without, 0.0 % with it. The reference is our own run, not an experiment.

The pair of the first check, not counted: 0.1447 and 0.1618 N m, +11.8 %.

Slices: `two_rollers_without`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/two_rollers_without/slices.png, `two_rollers_with`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/two_rollers_with/slices.png, `film_thin_without`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/film_thin_without/slices.png, `film_thin_with`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/film_thin_with/slices.png, `rest_4mm_without`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/rest_4mm_without/slices.png, `rest_4mm_with`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/rest_4mm_with/slices.png, `blob_flight_without`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/blob_flight_without/slices.png, `blob_flight_with`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/blob_flight_with/slices.png, `rest_edges_4mm_without`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/rest_edges_4mm_without/slices.png, `rest_edges_4mm_with`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/rest_edges_4mm_with/slices.png, `splash_4mm_without_1`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/splash_4mm_without_1/slices.png, `splash_4mm_with_1`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/splash_4mm_with_1/slices.png, `film_roll_without`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/film_roll_without/slices.png, `film_roll_with`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/film_roll_with/slices.png, `fall_4mm_without`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/fall_4mm_without/slices.png, `fall_4mm_with`: /work/particlesimulation-data/validation/runs/M1-118/central_set/run1/fall_4mm_with/slices.png

