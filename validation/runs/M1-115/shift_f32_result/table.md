# Particle shift in single precision: kept

LLM-built, not expert-reviewed. Rules: validation/runs/M1-115/shift_f32/RULES.md. One program. A: locked scheme. B: with shift_single_precision. Both with wall_map_reach_test; mixed_2mm, fresh_2mm, splash_4mm in cell order.


GPU tests: {'passed': 333, 'failed': 0, 'ignored': 3, 'gpu_named_tests_passed': 125, 'pass': True, 'exit': '0'}

## Speed

| case | A, million | B, million | B1/A1 | B2/A2 | shift A1, s | shift B1, s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `mixed_2mm` | 4.102 | 6.425 | 1.560 | 1.573 | 17.898 | 2.4556 |
| `fresh_2mm` | 4.116 | 6.609 | 1.601 | 1.611 | 45.005 | 5.2486 |
| `splash_4mm` | 3.986 | 6.103 | 1.530 | 1.532 | 51.235 | 6.674 |

Million fluid-particle-steps per second.

## Tolerances

| runs | figure | A | B | rule | word |
| --- | --- | ---: | ---: | ---: | ---: |
| mixed_2mm B1 against A1 | torque_nm | 0.11936 | 0.11936 | within 2 % | inside |
| mixed_2mm B2 against A2 | torque_nm | 0.11936 | 0.11936 | within 2 % | inside |
| splash_4mm B1 against A1 | torque_nm | 0.1447 | 0.1446 | within 5 % | inside |
| splash_4mm B1 against A1 | put_back_pct | 0.0843 | 0.0771 | within 0.1 points | inside |
| splash_4mm B2 against A2 | torque_nm | 0.1447 | 0.1446 | within 5 % | inside |
| splash_4mm B2 against A2 | put_back_pct | 0.0843 | 0.0771 | within 0.1 points | inside |
| splash_4mm with the saved states of the quick part | torque_nm | 0.1447 | 0.1446 | within 5 % | inside |
| splash_4mm with the saved states of the quick part | put_back_pct | 0.0843 | 0.0771 | within 0.1 points | inside |

## Limits

| case | figure | A | B | limit | word of B |
| --- | --- | ---: | ---: | ---: | ---: |
| `mixed_2mm` | ledger_closes | yes | yes | yes | passes |
| `mixed_2mm` | runaways | 1 | 1 | at most 1 | passes |
| `mixed_2mm` | torque_nm | 0.11936 | 0.11936 | within 2 % of accepted | passes |
| `mixed_2mm` | program_checks | yes | yes | yes | passes |
| `rest_4mm` | sump_scatter_pa | 69.26 | 69.25 | below 100 | passes |
| `rest_4mm` | housing_guard_uses | 0 | 0 | at most 0 | passes |
| `rest_4mm` | program_checks | yes | yes | yes | passes |
| `ring_2mm` | drag_D_14ms | 0.9075 | 0.9075 | 0.75 to 1.25 | passes |
| `ring_2mm` | deepest_oil_in_wall_spacings | -0.32146 | -0.32146 | at most 0.5 | passes |
| `ring_2mm` | oil_inside_gap | yes | yes | yes | passes |
| `splash_4mm` | sump_scatter_pa | 93.19 | 93.19 | below 124 | passes |
| `splash_4mm` | runaways | 0 | 0 | at most 0 | passes |
| `splash_4mm` | torque_nm | 0.1447 | 0.1446 | 0.1 to 0.2 | passes |
| `splash_4mm` | late_bath_spread_pct | 0.005 | 0.0049 | below 0.5 | passes |
| `splash_4mm` | put_back_pct | 0.0843 | 0.0771 | below 0.161 | passes |
| `splash_4mm` | ledger_closes | yes | yes | yes | passes |
| `splash_4mm` | program_checks | yes | yes | yes | passes |
| `blob_flight` | centre_off_parabola_spacings | 0.064873 | 0.065729 | at most 0.1 | passes |
| `blob_flight` | worst_place_off_spacings | 1.6846 | 1.2355 | at most 1 | fails, new |

## Still water, tank_h40

The fastest particle carries no word: the order in memory alone moves it 5.8 times with the locked scheme.

| run | mean of the fastest after 1.0 s, mm/s | largest | worst pressure error, % | inside |
| --- | ---: | ---: | ---: | ---: |
| A_order_0 | 376.95 | 594.63 | 1.7352 | 16000 |
| B_order_0 | 143.46 | 767.71 | 1.6381 | 16000 |
| A_order_1 | 339.9 | 754.41 | 1.92 | 16000 |
| B_order_1 | 350.48 | 607.16 | 1.7313 | 16000 |
| A_order_2 | 64.723 | 197.66 | 1.6071 | 16000 |
| B_order_2 | 58.053 | 148.94 | 1.6682 | 16000 |
