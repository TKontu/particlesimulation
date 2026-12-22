# M1-118 `monaghan_central` Resolution Scaling (`splash_2mm` vs `splash_4mm`) — Full Metrics Table

## 1. Per-Run Summary

| Run | `dp` | Form | `N` | `dt` (µs) | Steps | Wall (s) | `M ps/s` | VRAM (MiB) | `[0.10,0.15]` raw / spike-free (N m) | `[0.20,0.30]` raw / spike-free (N m) | Oil (mL) | Runaways | Solid wall (`dp`) | Clumps max (%) | Bath spread (%) | Guard uses/step (%) | Guard ever (%) | Guard imp (%) | Guard growth | Health |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `splash_4mm_morris` | 4 mm | `morris` | 41,510 | 13.636 | 11,000 | 43.6 | 10.48 | 194 | 0.14066 / 0.14078 (1 spk) | — | 0.000 | 0.000% | 0.0000 | 2.582% | 0.006% | 0.00015% | 0.0626% | 0.0291% | — | PASS |
| `splash_4mm_central` | 4 mm | `monaghan_central` | 41,510 | 13.636 | 11,000 | 45.8 | 9.97 | 258 | 0.16193 / 0.16203 (1 spk) | — | 0.000 | 0.000% | 0.0000 | 2.761% | 0.007% | 0.00015% | 0.0602% | 0.0192% | — | PASS |
| `splash_2mm_morris` | 2 mm | `morris` | 344,068 | 6.818 | 44,000 | 1076.9 | 14.06 | 1058 | 0.13371 / 0.13348 (2 spk) | 0.13791 / 0.13782 (4 spk) | 17.488 | 0.000% | 0.0000 | 1.567% | 0.015% | 0.00234% | 0.1776% | 0.0595% | 0.682x | PASS |
| `splash_2mm_central` | 2 mm | `monaghan_central` | 344,068 | 6.818 | 44,000 | 1074.6 | 14.09 | 1442 | 0.14848 / 0.14848 (0 spk) | 0.14704 / 0.14687 (2 spk) | 19.808 | 0.000% | 0.0488 | 1.359% | 0.014% | 0.00339% | 0.2040% | 0.0669% | 0.770x | PASS |

## 2. `monaghan_central` vs `morris_locked` Comparisons

| Comparison | Window | `morris` raw (N m) | `central` raw (N m) | `ΔT` raw | `morris` spike-free (N m) | `central` spike-free (N m) | `ΔT` spike-free | `morris` oil (mL) | `central` oil (mL) | `Δoil` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `splash_4mm` | `[0.10, 0.15] s` | 0.14066 | 0.16193 | +15.12% | 0.14078 | 0.16203 | **+15.10%** | 0.000 | 0.000 | — |
| `splash_2mm` (4 mm parity) | `[0.10, 0.15] s` | 0.13371 | 0.14848 | +11.05% | 0.13348 | 0.14848 | **+11.24%** | 17.488 | 19.808 | +13.27% |
| `splash_2mm` (developed) | `[0.20, 0.30] s` | 0.13791 | 0.14704 | +6.62% | 0.13782 | 0.14687 | **+6.57%** | 17.488 | 19.808 | +13.27% |

## 3. Exact CPU Torque Decomposition (`4 mm` vs `2 mm`)

| Component (relative to `T_morris(state_morris)`) | `4 mm` (`t = 0.15 s`) | `2 mm` (`t = 0.14 s`) | `2 mm` (`t = 0.30 s`) |
| --- | ---: | ---: | ---: |
| 1. Missing angular momentum (`-4 mu omega x G / rho`) | +5.66% | +3.31% | +3.30% |
| 2. Moment arm (`r_n` vs `r_surf`) | +1.75% | +0.99% | +1.02% |
| 3. Exact-ray first-layer `5 K_tt / L` excess | +13.43% | +8.15% | +8.53% |
| 4. `dp/2` trilinear grid interpolation convexity bias | +5.11% | +5.51% | +5.66% |
| **Direct formula shift total** | +25.95% | +17.96% | +18.51% |
| 5. Flow-field feedback (`state_central` vs `state_morris`) | -7.92% | -8.75% | -6.89% |
| **Net viscous torque shift** | +18.03% | +9.21% | +11.62% |
