# Cell-sorted float4 listless traversal: kept

LLM-built, not expert-reviewed. Rules: validation/runs/M1-115/listless_float4/RULES.md. One program. A: locked scheme + wall_map_reach_test + shift_single_precision. B: A + listless_float4. mixed_2mm, fresh_2mm, splash_4mm in cell order.


GPU tests: {'passed': 342, 'failed': 0, 'ignored': 3, 'gpu_named_tests_passed': 129, 'pass': True, 'exit': '0'}

## Speed

| case | A, million | B, million | B1/A1 | B2/A2 | GPU-h/s A1 | GPU-h/s B1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `mixed_2mm` | 6.532 | 16.432 | 2.510 | 2.521 | 2.1356 | 0.85071 |
| `fresh_2mm` | 6.713 | 15.182 | 2.254 | 2.269 | 2.0785 | 0.92226 |
| `splash_4mm` | 6.146 | 10.689 | 1.738 | 1.741 | 0.1375 | 0.079135 |

Million fluid-particle-steps per second.

## Memory (`mixed_2mm`)

| pair | A peak MiB | B peak MiB | drop MiB | B layout | B entries |
| --- | ---: | ---: | ---: | ---: | ---: |
| pair1 | 1218 | 1058 | 160 | listless_float4 | 0 |
| pair2 | 1218 | 1058 | 160 | listless_float4 | 0 |

## Tolerances

| runs | figure | A | B | rule | word |
| --- | --- | ---: | ---: | ---: | ---: |
| mixed_2mm B1 against A1 | torque_nm | 0.11936 | 0.11936 | within 2 % | inside |
| mixed_2mm B2 against A2 | torque_nm | 0.11936 | 0.11936 | within 2 % | inside |
| splash_4mm B1 against A1 | torque_nm | 0.1446 | 0.1414 | within 5 % | inside |
| splash_4mm B1 against A1 | put_back_pct | 0.0771 | 0.0747 | within 0.1 points | inside |
| splash_4mm B2 against A2 | torque_nm | 0.1446 | 0.1414 | within 5 % | inside |
| splash_4mm B2 against A2 | put_back_pct | 0.0771 | 0.0747 | within 0.1 points | inside |
| splash_4mm with the saved states of the quick part | torque_nm | 0.1446 | 0.1414 | within 5 % | inside |
| splash_4mm with the saved states of the quick part | put_back_pct | 0.0771 | 0.0747 | within 0.1 points | inside |

## Limits

| case | figure | A | B | limit | word of B |
| --- | --- | ---: | ---: | ---: | ---: |
| `mixed_2mm` | ledger_closes | yes | yes | yes | passes |
| `mixed_2mm` | runaways | 1 | 1 | at most 1 | passes |
| `mixed_2mm` | torque_nm | 0.11936 | 0.11936 | within 2 % of accepted | passes |
| `mixed_2mm` | program_checks | yes | yes | yes | passes |
| `rest_4mm` | sump_scatter_pa | 69.25 | 69.14 | below 100 | passes |
| `rest_4mm` | housing_guard_uses | 0 | 0 | at most 0 | passes |
| `rest_4mm` | program_checks | yes | yes | yes | passes |
| `ring_2mm` | drag_D_14ms | 0.9075 | 0.9075 | 0.75 to 1.25 | passes |
| `ring_2mm` | deepest_oil_in_wall_spacings | -0.32146 | -0.32146 | at most 0.5 | passes |
| `ring_2mm` | oil_inside_gap | yes | yes | yes | passes |
| `splash_4mm` | sump_scatter_pa | 93.19 | 93.22 | below 124 | passes |
| `splash_4mm` | runaways | 0 | 0 | at most 0 | passes |
| `splash_4mm` | torque_nm | 0.1446 | 0.1414 | 0.1 to 0.2 | passes |
| `splash_4mm` | late_bath_spread_pct | 0.0049 | 0.005 | below 0.5 | passes |
| `splash_4mm` | put_back_pct | 0.0771 | 0.0747 | below 0.161 | passes |
| `splash_4mm` | ledger_closes | yes | yes | yes | passes |
| `splash_4mm` | program_checks | yes | yes | yes | passes |
| `blob_flight` | centre_off_parabola_spacings | 0.065729 | 0.065455 | at most 0.1 | passes |
| `blob_flight` | worst_place_off_spacings | 1.2355 | 1.522 | at most 1 | fails, new |

## Still water, tank_h40 (5 orders)

| run | mean fastest >1s, mm/s | largest, mm/s | worst pressure error, % | inside |
| --- | ---: | ---: | ---: | ---: |
| A_order_0 | 143.46 | 767.71 | 1.6381 | 16000 |
| B_order_0 | 277.6 | 564.9 | 1.8888 | 16000 |
| A_order_1 | 350.48 | 607.16 | 1.7313 | 16000 |
| B_order_1 | 195.27 | 679.96 | 1.7493 | 16000 |
| A_order_2 | 58.053 | 148.94 | 1.6682 | 16000 |
| B_order_2 | 200.81 | 546.73 | 1.8174 | 16000 |
| A_order_3 | 164.09 | 570.82 | 1.766 | 16000 |
| B_order_3 | 105.88 | 635.47 | 1.7072 | 16000 |
| A_order_4 | 208.99 | 578.45 | 1.7165 | 16000 |
| B_order_4 | 232.23 | 614.8 | 1.7152 | 16000 |
