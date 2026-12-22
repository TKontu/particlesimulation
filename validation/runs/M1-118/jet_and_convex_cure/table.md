# M1-118 Results Table — `wall_map_corner_convex_only` Isolation & `jet_032` Hybrid Cure (R26/A92)

- **Stage A verdict:** `failed`
- **Stage B verdict:** `failed` (selected `wall_density_ghost_within_spacings = 0.75` dp, `density_reset_two_sided_below_ksum = 0.97`)
- **Overall verdict:** `failed`

## Stage A — `wall_map_corner_convex_only = true` Alone (`beta_min = 0.0`)

| Case | Key metrics | Locked baseline | Verdict |
| --- | --- | --- | --- |
| `rest_edges_4mm` | `sump_scatter = 108.80 Pa`, `guard = 0/0` | `100.95 Pa` (FAIL) | **FAIL** |
| `ring_2mm` | `drag_D_14ms = 0.9075` (`+0.00%`), `deepest = -0.3215 dp` | `0.9075` | **PASS** |
| `splash_4mm` | `torque = 0.1404 N m` (`-2.97%`), `put_back = 0.0675%` (`-0.0168 pp`), `scatter = 95.67 Pa`, `guard = 671` | `0.1447 N m`, `0.0843%` | **PASS** |
| `mixed_2mm` | `torque = 0.11936 N m` (`+0.00%`), `runaways = 1` | `0.11936 N m` | **PASS** |
| `mixed_2mm` (`listless_float4`) | `torque = 0.11936 N m` (`+0.00%` base, `+0.0000%` parity), `runaways = 1` | `0.11936 N m` | **PASS** |

## Stage B1 — `wall_density_ghost_within_spacings` Sweep (`wall_vdens = true`, `below_ksum = 0.97`)

| `wall_vnear` [dp] | `jet_032` Clamped | `jet_032` Signed | `std_t` | `jet` Guard | `splash` Torque [N m] | `splash` Put-back [%] | `splash` Guard | Sweep status |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `0.50` | `1.2184` | `1.0848` | `0.4299` | `35,921` | `0.1773 (+22.5%)` | `0.1397 (+0.055 pp)` | `2,149` | FAIL |
| `0.75` | `1.2911` | `1.1557` | `0.4607` | `13,203` | `0.1482 (+2.4%)` | `0.0699 (-0.014 pp)` | `560` | FAIL |

## Stage B2 — Full Regression & Parity at Selected `wall_vnear = 0.75` dp

| Case | Key metrics | Limit / baseline | Verdict |
| --- | --- | --- | --- |
| `jet_032` (`listless_float4`) | `clamped = 1.2884`, `signed = 1.1551`, `clumps = 0.000%`, `behind = 0`, `guard = 16,389`, `parity = 0.213%` | `[0.95, 1.05]`, `±1%` parity | **FAIL** |
| `rest_4mm` | `sump_scatter = 30.63 Pa`, `housing_guard = 0` | `< 100 Pa`, `<= 0` guard | **PASS** |
| `ring_2mm` | `drag_D_14ms = 0.8680` (`-4.35%`), `deepest = -0.1101 dp` | `[0.75, 1.25]`, `±2%` | **FAIL** |
| `fall_4mm` | `folded_excess = 1.562 pp`, `clumps = 0.000%`, `deepest = 0.0000 dp` | `< 3.0 pp`, `< 5%`, `<= 0.5 dp` | **PASS** |
| `mixed_2mm` | `torque = 0.11785 N m` (`-1.27%`), `runaways = 1` | `±2%` of `0.11936`, `<= 1` | **PASS** |
| `mixed_2mm` (`listless_float4`) | `torque = 0.11785 N m` (`-1.27%` base, `+0.0000%` parity), `runaways = 1` | `±2%` base, `±0.5%` parity | **PASS** |
| `dam_5mm` (diagnostic) | `front = 1.7760`, `peak = 362.59 mb`, `later = 1.9987`, `imp88 = 8.3449 mb s`, `guard = 879` | locked: `1.7871 / 360.39 / 1.8887 / 8.1380` | Diagnostic |
