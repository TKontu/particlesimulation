# M1-118 Results Table — `jet_032` Cure `C2c` + `below_ksum` on `exact_wall_map` (R26/A99)

- **Pre-committed verdict:** `failed`
- **Active candidate:** `c1` — Candidate #1 (C2c + below_ksum=0.95) (`ramp=0.3`, `vnear=0.75`, `vmach=0.0025`, `below_ksum=0.95`)

| Case | Key metrics | Limit / baseline | Verdict |
| --- | --- | --- | --- |
| `jet_032` (std) | `clamped = 1.0930`, `signed = 1.0351`, `std_t = 0.1537`, `clumps = 0.000%`, `behind = 0`, `guard = 219,827` | `[0.95, 1.05]`, `std_t < 0.05`, `0` behind/clumps, `< 50,000` guard | **FAIL** |
| `jet_032` (`listless_float4`) | `clamped = 1.0926` (`0.040%` parity), `signed = 1.0350` (`0.009%`), `std_t = 0.1534`, `behind = 0`, `guard = 225,494` | `[0.95, 1.05]`, `<= 1.0%` parity | **FAIL** |
| `splash_4mm` | `torque = 0.1906 N m` (`+31.72%`), `put_back = 0.4649%` (`+0.3806 pp`), `scatter = 80.83 Pa`, `runaways = 0`, `guard = 26,716` | `0.1447 ±5%`, `pb <= 0.161%`, `< 100 Pa`, `0` runaways | **FAIL** |
| `ring_2mm` | `drag_D_14ms = 0.9398` (`+3.56%`), `rho = [889.24, 891.97] kg/m³`, `deepest = -0.0857 dp`, `guard = 0` | `[0.75, 1.25]`, `±2%` of `0.9075`, `rho_max < 892` | **FAIL** |
| `rest_4mm` | `sump_scatter = 65.35 Pa`, `housing_guard = 0` | `< 100 Pa`, `0` guard | **PASS** |
| `fall_4mm` | `folded_excess = 0.423 pp`, `clumps = 0.000%`, `deepest = 0.0000 dp` | `< 3.0 pp`, `< 5%`, `<= 0.5 dp` | **PASS** |
| `mixed_2mm` (std) | `torque = 0.12031 N m` (`+0.80%`), `runaways = 1`, `psps = 1.285 M/s` (`-3.24%`) | `±2%` of `0.11936`, `<= 1` runaway, `±3%` speed | **FAIL** |
| `mixed_2mm` (`listless_float4`) | `torque = 0.12031 N m` (`+0.80%` base, `+0.0000%` parity), `runaways = 1`, `psps = 11.885 M/s` (`-1.96%`) | `±2%` base, `±0.5%` parity, `±3%` speed | **PASS** |
| `dam_5mm` (diagnostic) | `front = 1.7572`, `peak = 307.37 mb`, `later = 1.8725`, `imp88 = 7.9661 mb s`, `guard = 2,781` | locked: `1.7871 / 360.39 / 1.8887 / 8.1380`; PR#338: `1.7717 / 297.10 / 1.6621 / 7.1246` | Diagnostic |
