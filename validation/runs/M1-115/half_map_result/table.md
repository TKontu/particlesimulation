# Half-precision wall map: kept

LLM-built, not expert-reviewed. Rules: validation/runs/M1-115/half_map/RULES.md. A: old program. B: new program with `wcsph.wall_map_half`.


## Device memory

| case | maps A, MB | maps B, MB | peak A, MiB | peak B, MiB |
| --- | ---: | ---: | ---: | ---: |
| `ring_2mm` | 4.2 | 2.1 | 34 | 34 |
| `splash_4mm` | 152.9 | 76.5 | 194 | 130 |
| `mixed_2mm` | 955.9 | 478.0 | 1218 | 770 |
| `fresh_2mm` | 955.9 | 478.0 | 1218 | 770 |
| `rest_4mm` | 118.1 | 59.0 | 162 | 98 |
| `base_1.5mm` | 2162.6 | 1081.3 | 2754 | 1730 |

## Speed

| case | A, million | B, million | B1/A1 / B2/A2 | word |
| --- | ---: | ---: | ---: | ---: |
| `ring_2mm` | 3.521 | 3.358 | 0.976 / 0.930 | not judged |
| `splash_4mm` | 3.715 | 3.741 | 1.003 / 1.011 | told |
| `mixed_2mm` | 1.208 | 1.215 | 1.004 / 1.007 | told |
| `fresh_2mm` | 3.684 | 3.726 | 1.016 / 1.007 | told |

Million fluid-particle-steps per second. Stages: speed/table.md; its own parity words do not apply, the option changes numbers.

## Answers against the tolerances in force

| runs | figure | A | B | rule | word |
| --- | --- | ---: | ---: | ---: | ---: |
| `splash_4mm B1 against A1` | torque_nm | 0.1447 | 0.1406 | within 5 % | inside |
| `splash_4mm B1 against A1` | put_back_pct | 0.0843 | 0.0747 | within 0.1 points | inside |
| `splash_4mm B2 against A2` | torque_nm | 0.1447 | 0.1406 | within 5 % | inside |
| `splash_4mm B2 against A2` | put_back_pct | 0.0843 | 0.0747 | within 0.1 points | inside |
| `mixed_2mm B1 against A1` | torque_nm | 0.11936 | 0.11936 | within 2 % | inside |
| `mixed_2mm B2 against A2` | torque_nm | 0.11936 | 0.11936 | within 2 % | inside |
| `splash_4mm in the quick subset` | torque_nm | 0.1447 | 0.1406 | within 5 % | inside |
| `splash_4mm in the quick subset` | put_back_pct | 0.0843 | 0.0747 | within 0.1 points | inside |
| `mixed_2mm in the quick subset` | torque_nm | 0.11936 | 0.11936 | within 2 % | inside |

## Quick subset

| case | figure | A | B | limit | word of B |
| --- | --- | ---: | ---: | ---: | ---: |
| `rest_4mm` | sump_scatter_pa | 69.26 | 69.13 | below 100 | passes |
| `rest_4mm` | housing_guard_uses | 0 | 0 | at most 0 | passes |
| `rest_4mm` | program_checks | yes | yes | yes | passes |
| `ring_2mm` | drag_D_14ms | 0.9075 | 0.9075 | 0.75 to 1.25 | passes |
| `ring_2mm` | deepest_oil_in_wall_spacings | -0.32146 | -0.32163 | at most 0.5 | passes |
| `ring_2mm` | oil_inside_gap | yes | yes | yes | passes |
| `splash_4mm` | sump_scatter_pa | 93.19 | 93.16 | below 124 | passes |
| `splash_4mm` | runaways | 0 | 0 | at most 0 | passes |
| `splash_4mm` | torque_nm | 0.1447 | 0.1406 | 0.1 to 0.2 | passes |
| `splash_4mm` | late_bath_spread_pct | 0.005 | 0.0049 | below 0.5 | passes |
| `splash_4mm` | put_back_pct | 0.0843 | 0.0747 | below 0.161 | passes |
| `splash_4mm` | ledger_closes | yes | yes | yes | passes |
| `splash_4mm` | program_checks | yes | yes | yes | passes |
| `mixed_2mm` | ledger_closes | yes | yes | yes | passes |
| `mixed_2mm` | runaways | 1 | 1 | at most 1 | passes |
| `mixed_2mm` | torque_nm | 0.11936 | 0.11936 | within 2 % of accepted | passes |
| `mixed_2mm` | program_checks | yes | yes | yes | passes |

## New program without the option against the old one

| case | word |
| --- | ---: |
| `ring_2mm` | identical |
| `splash_4mm` | identical |

Not byte for byte, but equal within 1e-12 of the largest component of the vector in that sample (energy_j and moved_m: of the number itself):

- `wall_map_guard.totals[]: impulse_n_s, moment_origin_nm_s, energy_j, moved_m`
- `scene.body_loads.bodies[].series[]: force_n, torque_about_axis_nm, moment_about_global_origin_nm`
- `scene.body_loads.moving_bodies_moment_about_global_origin_nm[]`
- `scene.history[]: moving_bodies_force_n, housing_force_n`

Reason: the card adds what the wall guard does with atomicAdd in no fixed order (kernels/wall_map.cu), in these sums and in the wall loads that contain the guard's force; one program run twice from one state, with the same last state bit for bit, differed in them by at most 3.9e-15 relative (order test of M1-115). The largest component sets the scale, because one that nearly cancels carries the rounding of the large terms. Decided by: planner, 2026-12-19, before any run of the cell-order check.
