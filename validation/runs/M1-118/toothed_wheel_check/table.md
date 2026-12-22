# Decision 0033 §7 Single Toothed FZG-Wheel Sensitivity Check — Summary Table (M1-118, R26/A95)

## Per-Run Metrics

| Case | Op (`a_c/g`) | `dp` | Variant | `N` | Steady `|T|` (N·m) | Power `P` (W) | `ΔT` vs base | `oil_carried` | `Δoil` vs base | `max |u|` (m/s) | Guard uses | Guard `|J|` (N·s) | Map (GiB) | Wall (s) | Healthy |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `toothed_wheel_op11_2mm_locked_baseline` | OP-11 (495 g) | 2 mm | `locked_baseline` | 26,502 | 0.07504 | 21.48 | baseline | 9.31% | baseline | 28.53 | 54,497 | 0.00450 | 0.108 | 39.5 | YES |
| `toothed_wheel_op11_2mm_no_wall_suction` | OP-11 (495 g) | 2 mm | `no_wall_suction` | 26,502 | 0.03139 | 8.99 | -58.17% | 8.25% | -11.43% | 27.41 | 25,963 | 0.00235 | 0.108 | 44.0 | YES |
| `toothed_wheel_op11_2mm_monaghan_central` | OP-11 (495 g) | 2 mm | `monaghan_central` | 26,502 | 0.08020 | 22.96 | +6.88% | 8.55% | -8.17% | 29.28 | 70,075 | 0.00486 | 0.108 | 51.8 | YES |
| `toothed_wheel_op03_2mm_locked_baseline` | OP-03 (8.6 g) | 2 mm | `locked_baseline` | 26,502 | 0.01210 | 0.46 | baseline | 6.12% | baseline | 3.51 | 166,566 | 0.00167 | 0.108 | 28.5 | YES |
| `toothed_wheel_op03_2mm_no_wall_suction` | OP-03 (8.6 g) | 2 mm | `no_wall_suction` | 26,502 | 0.00979 | 0.37 | -19.13% | 3.72% | -39.13% | 3.18 | 17,875 | 0.00042 | 0.108 | 25.0 | YES |
| `toothed_wheel_op03_2mm_monaghan_central` | OP-03 (8.6 g) | 2 mm | `monaghan_central` | 26,502 | 0.01202 | 0.45 | -0.63% | 5.82% | -4.93% | 3.27 | 186,410 | 0.00136 | 0.108 | 25.8 | YES |
| `toothed_wheel_op11_1mm_locked_baseline` | OP-11 (495 g) | 1 mm | `locked_baseline` | 223,336 | 0.01729 | 4.95 | baseline | 6.51% | baseline | 27.85 | 352,148 | 0.00195 | 0.635 | 382.3 | YES |
| `toothed_wheel_op11_1mm_no_wall_suction` | OP-11 (495 g) | 1 mm | `no_wall_suction` | 223,336 | 0.01266 | 3.62 | -26.82% | 6.26% | -3.84% | 30.97 | 50,320 | 0.00105 | 0.635 | 375.8 | YES |
| `toothed_wheel_op11_1mm_monaghan_central` | OP-11 (495 g) | 1 mm | `monaghan_central` | 223,336 | 0.02810 | 8.05 | +62.50% | 5.87% | -9.83% | 30.39 | 366,346 | 0.00182 | 0.635 | 381.2 | YES |
| `toothed_wheel_op03_1mm_locked_baseline` | OP-03 (8.6 g) | 1 mm | `locked_baseline` | 223,336 | 0.01470 | 0.55 | baseline | 4.69% | baseline | 3.33 | 628,300 | 0.00016 | 0.635 | 218.5 | YES |
| `toothed_wheel_op03_1mm_no_wall_suction` | OP-03 (8.6 g) | 1 mm | `no_wall_suction` | 223,336 | 0.01258 | 0.47 | -14.44% | 3.73% | -20.45% | 3.57 | 100,687 | 0.00018 | 0.635 | 216.7 | YES |
| `toothed_wheel_op03_1mm_monaghan_central` | OP-03 (8.6 g) | 1 mm | `monaghan_central` | 223,336 | 0.01487 | 0.56 | +1.15% | 4.68% | -0.18% | 3.38 | 772,540 | 0.00019 | 0.635 | 217.0 | YES |

## Pre-Committed Decision 0033 §7 Gate Verdicts

| Gate | Condition | `2 mm` (`ΔT` / `Δoil`) | `1 mm` (`ΔT` / `Δoil`) | Limit | Verdict |
| --- | --- | --- | --- | --- | :---: |
| Primary (§7 toothed) | OP-11 (494.6 g): `no_wall_suction` vs `locked_baseline` | -58.17% / -11.43% | -26.82% / -3.84% | `< 5%` / `< 10%` | **FAIL** |
| Secondary (§7 item 3) | OP-03 (8.58 g): `no_wall_suction` vs `locked_baseline` | -19.13% / -39.13% | -14.44% / -20.45% | `< 5%` / `< 10%` | **FAIL** |
| Coarse-BL check | OP-11 (494.6 g): `monaghan_central` vs `locked_baseline` | +6.88% / -8.17% | +62.50% / -9.83% | `|ΔT(1mm)| < |ΔT(2mm)|` | does not shrink |
| Coarse-BL check | OP-03 (8.58 g): `monaghan_central` vs `locked_baseline` | -0.63% / -4.93% | +1.15% / -0.18% | `|ΔT(1mm)| < |ΔT(2mm)|` | does not shrink |

## Side-by-Side Comparison: Toothed FZG Wheel (R26/A95) vs Smooth Cylinder (PR #344)

| Operating Point & Spacing | Smooth Cylinder `ΔT` / `Δoil` (PR #344) | Toothed FZG Wheel `ΔT` / `Δoil` (R26/A95) |
| --- | --- | --- |
| OP-11 `2 mm` (`no_wall_suction` vs `locked_baseline`) | -58.42% / -55.29% | -58.17% / -11.43% |
| OP-11 `1 mm` (`no_wall_suction` vs `locked_baseline`) | -64.65% / -45.50% | -26.82% / -3.84% |
| OP-03 `2 mm` (`no_wall_suction` vs `locked_baseline`) | -31.18% / -61.33% | -19.13% / -39.13% |
| OP-03 `1 mm` (`no_wall_suction` vs `locked_baseline`) | -4.38% / -60.67% | -14.44% / -20.45% |

**Overall pre-committed verdict:** `fail_op11_suction_sensitive`
