# Decision 0033 §7 Small Fast-Wheel Sensitivity Check — Summary Table (M1-118, R26/A94)

## Per-Run Metrics

| Case | Op (`a_c/g`) | `dp` | Variant | `N` | Steady `|T|` (N·m) | `ΔT` vs base | `oil_carried` | `Δoil` vs base | `max |u|` (m/s) | Guard uses | Map (GiB) | Wall (s) | Healthy |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `fast_wheel_op11_2mm_locked_baseline` | OP-11 (624 g) | 2 mm | `locked_baseline` | 17,752 | 0.05580 | baseline | 7.06% | baseline | 15.06 | 14,949 | 0.084 | 29.3 | YES |
| `fast_wheel_op11_2mm_no_wall_suction` | OP-11 (624 g) | 2 mm | `no_wall_suction` | 17,752 | 0.02320 | -58.42% | 3.16% | -55.29% | 15.08 | 43,488 | 0.084 | 30.2 | YES |
| `fast_wheel_op11_2mm_monaghan_central` | OP-11 (624 g) | 2 mm | `monaghan_central` | 17,752 | 0.06144 | +10.11% | 6.97% | -1.31% | 17.37 | 19,747 | 0.084 | 31.8 | YES |
| `fast_wheel_op03_2mm_locked_baseline` | OP-03 (11 g) | 2 mm | `locked_baseline` | 17,752 | 0.00598 | baseline | 5.73% | baseline | 2.89 | 126,355 | 0.084 | 20.9 | YES |
| `fast_wheel_op03_2mm_no_wall_suction` | OP-03 (11 g) | 2 mm | `no_wall_suction` | 17,752 | 0.00412 | -31.18% | 2.22% | -61.33% | 2.46 | 11,519 | 0.084 | 20.6 | YES |
| `fast_wheel_op03_2mm_monaghan_central` | OP-03 (11 g) | 2 mm | `monaghan_central` | 17,752 | 0.00605 | +1.05% | 5.27% | -8.11% | 2.99 | 188,769 | 0.084 | 20.8 | YES |
| `fast_wheel_op11_1mm_locked_baseline` | OP-11 (624 g) | 1 mm | `locked_baseline` | 150,056 | 0.06270 | baseline | 3.19% | baseline | 20.09 | 115,301 | 0.490 | 279.4 | YES |
| `fast_wheel_op11_1mm_no_wall_suction` | OP-11 (624 g) | 1 mm | `no_wall_suction` | 150,056 | 0.02216 | -64.65% | 1.74% | -45.50% | 16.96 | 2,491 | 0.490 | 276.6 | YES |
| `fast_wheel_op11_1mm_monaghan_central` | OP-11 (624 g) | 1 mm | `monaghan_central` | 150,056 | 0.07308 | +16.56% | 3.28% | +2.80% | 20.54 | 210,638 | 0.490 | 284.8 | YES |
| `fast_wheel_op03_1mm_locked_baseline` | OP-03 (11 g) | 1 mm | `locked_baseline` | 150,056 | 0.00489 | baseline | 3.15% | baseline | 3.22 | 461,796 | 0.490 | 198.4 | YES |
| `fast_wheel_op03_1mm_no_wall_suction` | OP-03 (11 g) | 1 mm | `no_wall_suction` | 150,056 | 0.00467 | -4.38% | 1.24% | -60.67% | 2.96 | 30,793 | 0.490 | 195.3 | YES |
| `fast_wheel_op03_1mm_monaghan_central` | OP-03 (11 g) | 1 mm | `monaghan_central` | 150,056 | 0.00500 | +2.39% | 3.11% | -1.35% | 3.07 | 717,041 | 0.490 | 191.7 | YES |

## Pre-Committed Decision 0033 §7 Gate Verdicts

| Gate | Condition | `2 mm` (`ΔT` / `Δoil`) | `1 mm` (`ΔT` / `Δoil`) | Limit | Verdict |
| --- | --- | --- | --- | --- | :---: |
| Primary (§7 item 2) | OP-11 (624.4 g): `no_wall_suction` vs `locked_baseline` | -58.42% / -55.29% | -64.65% / -45.50% | `< 5%` / `< 10%` | **FAIL** |
| Secondary (§7 item 3) | OP-03 (11.0 g): `no_wall_suction` vs `locked_baseline` | -31.18% / -61.33% | -4.38% / -60.67% | `< 5%` / `< 10%` | **FAIL** |
| Coarse-BL check | OP-11 (624.4 g): `monaghan_central` vs `locked_baseline` | +10.11% / -1.31% | +16.56% / +2.80% | `|ΔT(1mm)| < |ΔT(2mm)|` | does not shrink |
| Coarse-BL check | OP-03 (11.0 g): `monaghan_central` vs `locked_baseline` | +1.05% / -8.11% | +2.39% / -1.35% | `|ΔT(1mm)| < |ΔT(2mm)|` | does not shrink |

**Overall pre-committed verdict:** `fail_op11_suction_sensitive`
