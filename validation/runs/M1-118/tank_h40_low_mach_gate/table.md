# M1-118 `tank_h40` Low-Mach Quartic Gate — Results Table (R26/A96)

Overall verdict: **failed**

Same-card baseline `mixed_2mm` (`listless_float4=true`, gate off): `torque=0.11936 N m`, `psps=10821648.7`.

## Candidate `primary` — #1 Primary (beta_min=1.0, low_mach_cut=2e-4) (`FAIL`)

### 1. 5-Order `tank_h40` Foundation Gate

| Order | End fastest [mm/s] | Late mean [mm/s] | Late max [mm/s] | End RMS [mm/s] | Worst p err [%] | Inside | Guard | Verdict |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `order_0` | 1.25 | 2.67 | 7.66 | 0.276 | 1.642 | 16000/16000 | 0 | PASS |
| `order_1` | 1.25 | 2.65 | 7.68 | 0.276 | 1.643 | 16000/16000 | 0 | PASS |
| `order_2` | 1.24 | 2.62 | 7.62 | 0.276 | 1.641 | 16000/16000 | 0 | PASS |
| `order_3` | 1.24 | 2.70 | 7.67 | 0.276 | 1.643 | 16000/16000 | 0 | PASS |
| `order_4` | 1.25 | 2.51 | 7.60 | 0.276 | 1.643 | 16000/16000 | 0 | PASS |

### 2. Static & Dynamic Regression Suite

| Case | Key metrics | Baseline / Limit | Delta | Verdict |
| --- | --- | --- | --- | :---: |
| `rest_edges_4mm` | scatter=15.37 Pa, guard=0/0 | < 100 Pa (locked 100.95) | -85.58 Pa | PASS |
| `ring_2mm` | D_14ms=0.9103, deepest=-0.3870 dp, inside=True | 0.9075 (±2.0%) | +0.308% | PASS |
| `splash_4mm` | torque=0.0973 N m, put_back=0.1686%, scatter=36.95 Pa, runaways=0 | 0.1447 N m / 0.0843% / <100 Pa | -32.76% / +0.0843 pp | FAIL |
| `mixed_2mm` (standard) | torque=0.11919 N m, runaways=1, ledger=True | 0.11936 N m (±2.0%) | -0.142% | PASS |
| `mixed_2mm` (`listless_float4=true`) | torque=0.11919 N m, parity=+0.0000%, speed=+1.46% | 0.11936 N m (±0.5% parity, ±3% speed) | -0.142% | PASS |
| `couette_050` (locked Morris) | torque_err=-37.7039%, profile=0.7464% | -37.7075% (±0.2 pp) | +0.0036 pp | PASS |
| `couette_050` (`monaghan_central`) | torque_err=-0.9037%, profile=1.9672% | -0.9068% (±0.2 pp) | +0.0031 pp | PASS |

## Candidate `fallback_2` — #2 Fallback (beta_min=0.5, low_mach_cut=2e-4) (`FAIL`)

### 1. 5-Order `tank_h40` Foundation Gate

| Order | End fastest [mm/s] | Late mean [mm/s] | Late max [mm/s] | End RMS [mm/s] | Worst p err [%] | Inside | Guard | Verdict |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `order_0` | 1.93 | 3.29 | 5.99 | 0.360 | 1.550 | 16000/16000 | 0 | PASS |
| `order_1` | 1.53 | 3.34 | 6.01 | 0.360 | 1.549 | 16000/16000 | 0 | PASS |
| `order_2` | 2.27 | 3.26 | 5.93 | 0.361 | 1.550 | 16000/16000 | 0 | PASS |
| `order_3` | 2.63 | 3.32 | 5.94 | 0.362 | 1.548 | 16000/16000 | 0 | PASS |
| `order_4` | 1.76 | 3.36 | 5.89 | 0.360 | 1.549 | 16000/16000 | 0 | PASS |

### 2. Static & Dynamic Regression Suite

| Case | Key metrics | Baseline / Limit | Delta | Verdict |
| --- | --- | --- | --- | :---: |
| `rest_edges_4mm` | scatter=23.09 Pa, guard=0/0 | < 100 Pa (locked 100.95) | -77.86 Pa | PASS |
| `ring_2mm` | D_14ms=0.9092, deepest=-0.3863 dp, inside=True | 0.9075 (±2.0%) | +0.187% | PASS |
| `splash_4mm` | torque=0.1057 N m, put_back=0.1373%, scatter=43.37 Pa, runaways=0 | 0.1447 N m / 0.0843% / <100 Pa | -26.95% / +0.0530 pp | FAIL |
| `mixed_2mm` (standard) | torque=0.11927 N m, runaways=1, ledger=True | 0.11936 N m (±2.0%) | -0.075% | PASS |
| `mixed_2mm` (`listless_float4=true`) | torque=0.11927 N m, parity=+0.0000%, speed=+1.20% | 0.11936 N m (±0.5% parity, ±3% speed) | -0.075% | PASS |
| `couette_050` (locked Morris) | torque_err=-37.7059%, profile=0.7451% | -37.7075% (±0.2 pp) | +0.0016 pp | PASS |
| `couette_050` (`monaghan_central`) | torque_err=-0.9055%, profile=1.9679% | -0.9068% (±0.2 pp) | +0.0013 pp | PASS |
