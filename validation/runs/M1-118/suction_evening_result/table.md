# No evening-out of density under suction

LLM-built, not expert-reviewed. Programs of `fb716866816be0bd42d863a765504560fd150424`. No time is judged.

**Word by RULES.md: cannot be told**
- jet_032 clumps_pct cannot be told
- jet_032 most_behind_plate_at_a_saved_time cannot be told

GPU tests of the option: exit 0.

## Part 1, the film: holds much longer

First oil seen 12 mm beyond the film. 4 mm is reported, not judged.

| spacing | start | recorded without | again without | with | ratio |
| --- | --- | ---: | ---: | ---: | ---: |
| 4 mm | 0.8 | 0.792 s | 0.792 s | 0.811 s | 1.02 |
| 4 mm | 0.79 | 0.730 s | - | 0.761 s | 1.04 |
| 4 mm | 0.81 | 0.761 s | - | 0.805 s | 1.06 |
| 2 mm | 0.8 | 0.293 s | 0.293 s | 0.580 s | 1.98 |
| 2 mm | 0.79 | 0.287 s | - | 0.642 s | 2.24 |
| 2 mm | 0.81 | 0.293 s | - | 0.586 s | 2.00 |
| 1 mm | 0.8 | 0.312 s | 0.312 s | 0.649 s | 2.08 |
| 1 mm | 0.79 | 0.306 s | - | 0.674 s | 2.20 |
| 1 mm | 0.81 | 0.324 s | - | 0.736 s | 2.27 |

## Part 2, harm

"Nothing": outside the limit without the option too.


| case | figure | limit | without | with | says |
| --- | --- | --- | ---: | ---: | ---: |
| `splash_4mm` | sump_scatter_pa | below 124 | 93.19 | 117.2 | no harm |
| `splash_4mm` | runaways | at most 0 | 0 | 0 | no harm |
| `splash_4mm` | torque_nm | 0.1 to 0.2 | 0.1447 | 0.1418 | no harm |
| `splash_4mm` | late_bath_spread_pct | below 0.5 | 0.005 | 0.0056 | no harm |
| `splash_4mm` | put_back_pct | below 0.161 | 0.0843 | 0.0747 | no harm |
| `splash_4mm` | ledger_closes | yes | yes | yes | no harm |
| `splash_4mm` | program_checks | yes | yes | yes | no harm |
| `mixed_2mm` | ledger_closes | yes | yes | yes | no harm |
| `mixed_2mm` | runaways | at most 1 | 1 | 1 | no harm |
| `mixed_2mm` | torque_nm | within 2 % of accepted | 0.11936 | 0.11857 | no harm |
| `mixed_2mm` | program_checks | yes | yes | yes | no harm |
| `jet_032` | force_over_momentum_flux | 0.95 to 1.05 | 1.5988 | - | nothing |
| `jet_032` | clumps_pct | below 5 | 0.002206 | - | cannot be told |
| `jet_032` | most_behind_plate_at_a_saved_time | at most 4 | 0 | - | cannot be told |
| `tank_h40` | worst_pressure_error_pct, middle of three orders | at most 2 | 1.7352 | 1.6244 | no harm |
| `tank_h40` | none_lost, order 0 | yes | yes | yes | no harm |
| `tank_h40` | none_lost, order 1 | yes | yes | yes | no harm |
| `tank_h40` | none_lost, order 2 | yes | yes | yes | no harm |

Reported only, `tank_h40` in mm/s: the order in memory alone moves these numbers several times.

| order | fastest at the end, without | with | mean of the fastest after 1 s, without | with |
| --- | ---: | ---: | ---: | ---: |
| 0 | 295.45 | 69.72 | 376.95 | 208.34 |
| 1 | 288.03 | 51.813 | 339.9 | 327.1 |
| 2 | 30.906 | 65.505 | 64.723 | 66.428 |
