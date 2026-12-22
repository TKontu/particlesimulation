# M1-118 `tank_h40` Tighter Low-Mach Operating-Point Sweep — Results Table (R26/A100)

Overall pre-committed verdict: **stage1_no_operating_point**

## 1. 5-Point `(beta_min, Ma_cut)` Response Surface (PR #350 `#1/#2` + Stage 1 `P1..P3`)

| Point | `beta_min` | `Ma_cut` | `v_cut` splash [mm/s] | `nu_art/nu_oil` | `tank_h40` ord 0 [mm/s] | `rest_edges` [Pa] | `splash_4mm` T [N m] | `splash` ΔT [%] | `put_back` [%] | Stage 1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `PR350_#1` | 1.00 | 2.0e-04 | 16.0 | 505.3x | 1.25 | 15.37 | 0.0973 | -32.76% | 0.1686 | FAIL |
| `PR350_#2` | 0.50 | 2.0e-04 | 16.0 | 252.6x | 1.93 | 23.09 | 0.1057 | -26.95% | 0.1373 | FAIL |
| `P1` | 0.20 | 1.0e-04 | 8.0 | 101.0x | 21.13 | 53.98 | 0.1321 | -8.71% | 0.0747 | FAIL |
| `P2` | 0.15 | 7.5e-05 | 6.0 | 75.8x | 12.00 | 72.22 | 0.1355 | -6.36% | 0.0867 | FAIL |
| `P3` | 0.10 | 5.0e-05 | 4.0 | 50.5x | 16.58 | 91.98 | 0.1390 | -3.94% | 0.0964 | FAIL |
