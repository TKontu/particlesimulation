# M1-118 `listless_thin_suction` Metrics Table (R26/A106)

## FZG-Width Single-Wheel (`260×171×56 mm`, `thin_suction_075` vs PR #360 Baselines)

| Case | `thin_075` `|T|` [N·m] | `nws` `|T|` [N·m] | `base` `|T|` [N·m] | `ΔT` vs `nws` | `ΔT` vs `base` | `Δoil` vs `nws` | `Δoil` vs `base` | `P` [W] | `guard` (`base/thin`) | `nws` gate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `op11_2mm` | 0.00740 | 0.01033 | 0.03516 | -28.43% | -78.96% | +26.43% | -12.17% | 2.12 | 8,005 (2.89x) | **FAIL** |
| `op11_1mm` | 0.00392 | 0.00552 | 0.01423 | -29.00% | -72.49% | +20.15% | +1.08% | 1.12 | 169,020 (2.65x) | **FAIL** |
| `op03_2mm` | 0.01706 | 0.01648 | 0.02538 | +3.47% | -32.80% | +44.70% | -22.55% | 0.64 | 10,111 (5.43x) | **FAIL** |
| `op03_1mm` | 0.02104 | 0.02075 | 0.02434 | +1.37% | -13.59% | +17.92% | -16.04% | 0.79 | 614,080 (2.24x) | **FAIL** |

## Small-Set Regressions (`no_suction_below_kernel_sum = 0.75`, `wall_map_corner_convex_only = true`)

| Case | Key Metric | Limit | Guard / Runaways | Status |
| --- | --- | --- | --- | --- |
| `splash_4mm` (`listless_float4`) | 7/9 checks, `T=0.1063 N·m` (-26.54%), `put_back=0.1470%`, `scatter=253.88 Pa` | 9/9, ±5.0%, ≤0.161%, <100 Pa | runaways=0 | **FAIL** |
| `ring_2mm` (`listless_float4`) | `drag_D_14ms=0.9228` (+1.69%) | ±2.0% of 0.9075, 0 guard | guard=0 | **PASS** |
| `rest_4mm` (`listless_float4`) | `sump_scatter_pa=75.98 Pa` | <100.0 Pa, 0 guard | guard=0 | **PASS** |
| `mixed_2mm (std)` | `T=0.10880 N·m` (-8.85%) | ±2.0%, parity ≤0.5%, ≤1 runaway | runaways=1, ledger=True | **FAIL** |
| `mixed_2mm (`listless_float4`)` | `T=0.10880 N·m` (-8.85%), parity=+0.0000% | ±2.0%, parity ≤0.5%, ≤1 runaway | runaways=1, ledger=True | **FAIL** |
