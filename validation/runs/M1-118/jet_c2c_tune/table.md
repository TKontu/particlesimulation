# M1-118 Results Table — Zero-Edit RTX A2000 Sweep of `T1` & `T2` (`below_ksum = 0.90`) (R26/A104)

- **Pre-committed verdict:** `stage1_no_operating_point`
- **Stage 2 selected candidate:** `none (Stage 2 skipped cleanly)`

## Stage 1 — Fast RTX A2000 Screen (`T1` & `T2`)

| Candidate | Case | Key metrics | Limit / reference | Verdict |
| --- | --- | --- | --- | --- |
| `T1` | `jet_032` (std) | `clamped = 1.0661`, `signed = 1.0644`, `std_t = 0.0148`, `clumps = 0.000%`, `behind = 0`, `guard = 126,804` | `[0.95, 1.05]`, `std_t < 0.05`, `0` behind, `< 5%` clumps, `< 50k` guard | **FAIL** |
| `T1` | `splash_4mm` | `torque = 0.1706 N m` (`+17.90%` vs `0.1447`, `|ΔT|<=5%`: no), `put_back = 0.2168%`, `scatter = 55.65 Pa`, `runaways = 0`, `guard = 5,648` | `T in [0.1, 0.2]`, `pb <= 0.161%`, `< 100 Pa`, `0` runaways | **FAIL** |
| `T1` | `ring_2mm` | `drag_D_14ms = 0.9310` (`-6.90%` vs `1.0000`, `+2.59%` vs `0.9075`), `rho = [890.57, 892.11] kg/m³`, `deepest = -0.1200 dp`, `guard = 0` | `D in [0.75, 1.25]`, `rho_max < 892`, `0` guard | **FAIL** |
| `T1` | `fall_4mm` | `folded_excess = 0.746 pp`, `clumps = 0.000%`, `deepest = 0.0000 dp` | `< 3.0 pp`, `< 5%`, `<= 0.5 dp` | **PASS** |
| `T2` | `jet_032` (std) | `clamped = 1.0511`, `signed = 1.0508`, `std_t = 0.0083`, `clumps = 0.000%`, `behind = 0`, `guard = 153,356` | `[0.95, 1.05]`, `std_t < 0.05`, `0` behind, `< 5%` clumps, `< 50k` guard | **FAIL** |
| `T2` | `splash_4mm` | `torque = 0.2131 N m` (`+47.27%` vs `0.1447`, `|ΔT|<=5%`: no), `put_back = 0.5107%`, `scatter = 53.05 Pa`, `runaways = 0`, `guard = 21,760` | `T in [0.1, 0.2]`, `pb <= 0.161%`, `< 100 Pa`, `0` runaways | **FAIL** |
| `T2` | `ring_2mm` | `drag_D_14ms = 0.9306` (`-6.94%` vs `1.0000`, `+2.55%` vs `0.9075`), `rho = [888.52, 889.51] kg/m³`, `deepest = -0.1447 dp`, `guard = 0` | `D in [0.75, 1.25]`, `rho_max < 892`, `0` guard | **PASS** |
| `T2` | `fall_4mm` | `folded_excess = 0.708 pp`, `clumps = 0.000%`, `deepest = 0.0000 dp` | `< 3.0 pp`, `< 5%`, `<= 0.5 dp` | **PASS** |
