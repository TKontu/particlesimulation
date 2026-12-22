# M1-118 `tank_h40` Host-Computed Gravity-Scaled Gate — Results Table (R26/A102)

Overall verdict: **stage2_failed**

Same-card baseline `mixed_2mm` (`listless_float4=true`, gate off): `torque=0.11936 N m`, `psps=11470642.5`.

## Stage 1 Fast Screen

| Candidate | `tank_h40` ord 0 [mm/s] | `rest_edges_4mm` ord 0 [Pa] | `splash_4mm` T [N m] (ΔT) | `put_back` [%] | Stage 1 |
| --- | ---: | ---: | ---: | ---: | :---: |
| `primary` | 1.84 (PASS) | 96.69 (PASS) | 0.1399 (-3.32%) | 0.0530 | PASS |

## Stage 2 Full Foundation Verification — `primary` (FAIL)

### 1. `tank_h40` 5 Memory Orders

| Order | End fastest [mm/s] | Late mean [mm/s] | Late max [mm/s] | End RMS [mm/s] | Worst p err [%] | Inside | Guard | Verdict |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `order_0` | 1.84 | 2.66 | 5.31 | 0.370 | 1.522 | 16000/16000 | 0 | PASS |
| `order_1` | 1.87 | 2.63 | 5.30 | 0.370 | 1.521 | 16000/16000 | 0 | PASS |
| `order_2` | 1.84 | 2.62 | 5.31 | 0.370 | 1.521 | 16000/16000 | 0 | PASS |
| `order_3` | 1.82 | 2.62 | 5.31 | 0.369 | 1.522 | 16000/16000 | 0 | PASS |
| `order_4` | 1.84 | 2.61 | 5.31 | 0.370 | 1.521 | 16000/16000 | 0 | PASS |

### 2. `rest_edges_4mm` 4 Memory Orders

| Order | `sump_scatter_pa` [Pa] | Housing/Box guard | Program checks | Verdict |
| ---: | ---: | ---: | :---: | :---: |
| `order_0` | 96.69 | 0/0 | True | PASS |
| `order_1` | 96.69 | 0/0 | True | PASS |
| `order_2` | 96.69 | 0/0 | True | PASS |
| `order_3` | 96.69 | 0/0 | True | PASS |

### 3. Dynamic & Drift Regression Suite

| Case | Key metrics | Baseline / Limit | Delta | Verdict |
| --- | --- | --- | --- | :---: |
| `ring_2mm` | D_14ms=0.9075, deepest=-0.3215 dp, inside=True | 0.9075 (±2.0%) | +0.000% | PASS |
| `couette_050` (locked Morris) | torque_err=-37.7075%, profile=0.7441% | -37.7075% (±0.2 pp) | -0.0000 pp | PASS |
| `couette_050` (`monaghan_central`) | torque_err=-0.9068%, profile=1.9685% | -0.9068% (±0.2 pp) | +0.0000 pp | PASS |
| `mixed_2mm` (standard) | torque=0.11936 N m, runaways=1, ledger=True | ±2.0% of baseline | +0.000% | PASS |
| `mixed_2mm` (`listless_float4=true`) | torque=0.11936 N m, parity=+0.0000%, speed=-9.97% | ±0.5% parity, ±3% speed | +0.000% | FAIL |
| `fall_4mm` | folded_excess=1.111 pp, clumps=0.0%, deepest=0.0 dp | <3.0 pp / <5% / <=0.5 dp | - | PASS |
