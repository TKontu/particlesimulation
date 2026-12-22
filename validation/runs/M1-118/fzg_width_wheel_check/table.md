# Decision 0033 §7 FZG-Width Single-Wheel Check — Summary Table (M1-118, R26/A101)

## Per-Run Metrics

| Case | Op (`a_c/g`) | `dp` | Variant | `N` | Ramp `|T|` (N·m) | Steady `|T|` (N·m) | Ramp/Steady | Power `P` (W) | `ΔT` vs base | `oil_carried` | `Δoil` vs base | `n_near_gear` (start -> end) | Guard uses | Guard `|J|` (N·s) | Map (GiB) | Wall (s) | Healthy |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | :---: |
| `fzg_width_wheel_op11_2mm_locked_baseline` | OP-11 (495 g) | 2 mm | `locked_baseline` | 91,744 | 0.63031 | 0.03516 | 17.93x | 10.07 | baseline | 1.69% | baseline | 5,202 -> 1,908 (-63.3%) | 23,099 | 0.00348 | 0.216 | 90.0 | YES |
| `fzg_width_wheel_op11_2mm_no_wall_suction` | OP-11 (495 g) | 2 mm | `no_wall_suction` | 91,744 | 0.29335 | 0.01033 | 28.39x | 2.96 | -70.61% | 1.17% | -30.53% | 5,022 -> 1,350 (-73.1%) | 7,013 | 0.00203 | 0.216 | 88.3 | YES |
| `fzg_width_wheel_op11_2mm_monaghan_central` | OP-11 (495 g) | 2 mm | `monaghan_central` | 91,744 | 0.61646 | 0.03617 | 17.04x | 10.36 | +2.88% | 1.72% | +2.14% | 5,214 -> 2,170 (-58.4%) | 27,925 | 0.00295 | 0.216 | 92.0 | YES |
| `fzg_width_wheel_op03_2mm_locked_baseline` | OP-03 (8.6 g) | 2 mm | `locked_baseline` | 91,744 | 0.04539 | 0.02538 | 1.79x | 0.96 | baseline | 1.75% | baseline | 5,696 -> 3,952 (-30.6%) | 54,906 | 0.00112 | 0.216 | 53.5 | YES |
| `fzg_width_wheel_op03_2mm_no_wall_suction` | OP-03 (8.6 g) | 2 mm | `no_wall_suction` | 91,744 | 0.04058 | 0.01648 | 2.46x | 0.62 | -35.05% | 0.94% | -46.47% | 5,598 -> 3,750 (-33.0%) | 6,830 | 0.00036 | 0.216 | 52.3 | YES |
| `fzg_width_wheel_op03_2mm_monaghan_central` | OP-03 (8.6 g) | 2 mm | `monaghan_central` | 91,744 | 0.04647 | 0.02608 | 1.78x | 0.98 | +2.77% | 1.77% | +0.97% | 5,694 -> 3,954 (-30.6%) | 55,852 | 0.00101 | 0.216 | 54.1 | YES |
| `fzg_width_wheel_op11_1mm_locked_baseline` | OP-11 (495 g) | 1 mm | `locked_baseline` | 750,236 | 0.46324 | 0.01423 | 32.55x | 4.08 | baseline | 1.39% | baseline | 22,961 -> 3,101 (-86.5%) | 447,508 | 0.00470 | 1.409 | 1322.2 | YES |
| `fzg_width_wheel_op11_1mm_no_wall_suction` | OP-11 (495 g) | 1 mm | `no_wall_suction` | 750,236 | 0.26233 | 0.00552 | 47.56x | 1.58 | -61.25% | 1.17% | -15.88% | 22,797 -> 5,064 (-77.8%) | 122,542 | 0.00327 | 1.409 | 1288.6 | YES |
| `fzg_width_wheel_op11_1mm_monaghan_central` | OP-11 (495 g) | 1 mm | `monaghan_central` | 750,236 | 0.46386 | 0.01437 | 32.27x | 4.12 | +0.99% | 1.31% | -6.15% | 22,970 -> 3,784 (-83.5%) | 592,248 | 0.00454 | 1.409 | 1315.7 | YES |
| `fzg_width_wheel_op03_1mm_locked_baseline` | OP-03 (8.6 g) | 1 mm | `locked_baseline` | 750,236 | 0.04776 | 0.02434 | 1.96x | 0.92 | baseline | 1.64% | baseline | 23,091 -> 15,485 (-32.9%) | 1,375,752 | 0.00087 | 1.409 | 729.2 | YES |
| `fzg_width_wheel_op03_1mm_no_wall_suction` | OP-03 (8.6 g) | 1 mm | `no_wall_suction` | 750,236 | 0.04281 | 0.02075 | 2.06x | 0.78 | -14.75% | 1.17% | -28.80% | 23,056 -> 14,390 (-37.6%) | 595,576 | 0.00083 | 1.409 | 740.6 | YES |
| `fzg_width_wheel_op03_1mm_monaghan_central` | OP-03 (8.6 g) | 1 mm | `monaghan_central` | 750,236 | 0.04864 | 0.02490 | 1.95x | 0.94 | +2.28% | 1.68% | +2.03% | 23,095 -> 16,305 (-29.4%) | 1,508,742 | 0.00084 | 1.409 | 729.6 | YES |

## Pre-Committed Decision 0033 §7 Gate Verdicts

| Gate | Condition | `2 mm` (`ΔT` / `Δoil`) | `1 mm` (`ΔT` / `Δoil`) | Limit | Verdict |
| --- | --- | --- | --- | --- | :---: |
| Primary (§7 toothed) | OP-11 (494.6 g): `no_wall_suction` vs `locked_baseline` | -70.61% / -30.53% | -61.25% / -15.88% | `< 5%` / `< 10%` | **FAIL** |
| Secondary (§7 item 3) | OP-03 (8.58 g): `no_wall_suction` vs `locked_baseline` | -35.05% / -46.47% | -14.75% / -28.80% | `< 5%` / `< 10%` | **FAIL** |
| Coarse-BL check | OP-11 (494.6 g): `monaghan_central` vs `locked_baseline` | +2.88% / +2.14% | +0.99% / -6.15% | `|ΔT(1mm)| < |ΔT(2mm)|` | shrinks |
| Coarse-BL check | OP-03 (8.58 g): `monaghan_central` vs `locked_baseline` | +2.77% / +0.97% | +2.28% / +2.03% | `|ΔT(1mm)| < |ΔT(2mm)|` | shrinks |

## Direct Quantitative Comparison: FZG-Width `260×171×56 mm` (R26/A101) vs Compact `180×160×30 mm` (PR #347 / #349)

| Operating Point & Spacing | Metric | Compact Box `258 mL` (PR #347 / #349) | FZG-Width `776 mL` (R26/A101) |
| --- | --- | --- | --- |
| OP-11 `2 mm` | Baseline ramp/steady ratio & `n_near_gear` drop | `10.2x` / `-67.6%` | `17.93x` / `-63.3%` |
| OP-11 `2 mm` | `no_wall_suction` `ΔT` / `Δoil` | `-58.17%` / `-11.43%` | `-70.61% / -30.53%` |
| OP-11 `2 mm` | `monaghan_central` `ΔT` / `Δoil` | `+6.88%` / `-8.17%` | `+2.88% / +2.14%` |
| OP-11 `1 mm` | Baseline ramp/steady ratio & `n_near_gear` drop | `29.7x` / `-87.9%` | `32.55x` / `-86.5%` |
| OP-11 `1 mm` | `no_wall_suction` `ΔT` / `Δoil` | `-26.82%` / `-3.84%` | `-61.25% / -15.88%` |
| OP-11 `1 mm` | `monaghan_central` `ΔT` / `Δoil` | `+62.50%` / `-9.83%` | `+0.99% / -6.15%` |
| OP-03 `2 mm` | Baseline ramp/steady ratio & `n_near_gear` drop | `4.2x` / `-46.8%` | `1.79x` / `-30.6%` |
| OP-03 `2 mm` | `no_wall_suction` `ΔT` / `Δoil` | `-19.13%` / `-39.13%` | `-35.05% / -46.47%` |
| OP-03 `2 mm` | `monaghan_central` `ΔT` / `Δoil` | `-0.63%` / `-4.93%` | `+2.77% / +0.97%` |
| OP-03 `1 mm` | Baseline ramp/steady ratio & `n_near_gear` drop | `3.1x` / `-47.9%` | `1.96x` / `-32.9%` |
| OP-03 `1 mm` | `no_wall_suction` `ΔT` / `Δoil` | `-14.44%` / `-20.45%` | `-14.75% / -28.80%` |
| OP-03 `1 mm` | `monaghan_central` `ΔT` / `Δoil` | `+1.15%` / `-0.18%` | `+2.28% / +2.03%` |

**Overall pre-committed verdict:** `fail_op11_suction_sensitive`
