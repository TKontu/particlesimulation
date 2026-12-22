# M1-118 `tank_h40` Still-Water Cure — Results Table (R26/A89)

Overall verdict: **failed** (`wall_map_corner_convex_only = true`, `riemann_dissipation_min_beta = 0.05`).

## Stage 1 (Confirmatory) & Stage 3 (5-order `tank_h40` Foundation Gate)

| Run | Order | End fastest [mm/s] | Late mean [mm/s] | Late max [mm/s] | Worst p err [%] | Inside | Limit | Verdict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | :---: |
| `confirm_no_corner_no_lim` | 0 | 2.85 | 3.17 | 3.66 | 1.486 | 16000/16000 | <=9.9, <=2.0% | PASS |
| `sweep_beta_002` (`beta_min=0.02`) | 0 | 7.45 | 11.19 | 20.59 | 1.798 | 16000/16000 | <=9.9, <=2.0% | PASS |
| `sweep_beta_005` (`beta_min=0.05`) | 0 | 6.77 | 9.11 | 14.91 | 1.794 | 16000/16000 | <=9.9, <=2.0% | PASS |
| `tank_order_0` (`beta_min=0.05`) | 0 | 6.77 | 9.11 | 14.91 | 1.794 | 16000/16000 | <=9.9, <=2.0% | PASS |
| `tank_order_1` (`beta_min=0.05`) | 1 | 5.55 | 8.39 | 12.85 | 1.806 | 16000/16000 | <=9.9, <=2.0% | PASS |
| `tank_order_2` (`beta_min=0.05`) | 2 | 10.56 | 8.27 | 13.49 | 1.793 | 16000/16000 | <=9.9, <=2.0% | FAIL |
| `tank_order_3` (`beta_min=0.05`) | 3 | 10.62 | 7.91 | 10.62 | 1.780 | 16000/16000 | <=9.9, <=2.0% | FAIL |
| `tank_order_4` (`beta_min=0.05`) | 4 | 5.43 | 8.71 | 16.76 | 1.780 | 16000/16000 | <=9.9, <=2.0% | PASS |

## Stage 4 (Zero-Regression on Dynamic & Convex-Corner Cases)

| Case | Key metrics | Baseline | Delta | Verdict |
| --- | --- | --- | --- | :---: |
| `rest_edges_4mm` | scatter=68.66 Pa, housing_guard=0, box_guard=0 | 100.95 Pa (fail) | -32.29 Pa | PASS |
| `ring_2mm` | D_14ms=0.9744, deepest=-0.3987 dp, inside=True | 0.9075 | +7.37% | FAIL |
| `splash_4mm` | torque=0.1670 N m, put_back=0.1831%, scatter=74.71 Pa, runaways=0 | 0.1447 N m / 0.0843% | +15.41% / +0.0988 pp | FAIL |
| `mixed_2mm` (standard) | torque=0.12134 N m, runaways=1, ledger=True | 0.11936 N m | +1.66% | PASS |
| `mixed_2mm` (`listless_float4=true`) | torque=0.12134 N m, runaways=1, ledger=True | 0.11936 N m | +1.66%, parity=+0.000% | PASS |
