# M1-118 Foundation: `jet_032` Cure `C2c` + `below_ksum` on `exact_wall_map` — RTX A2000 Validation Summary (R26/A99)

**Authorship & status:** LLM-built (R26/A99), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md) (committed before any GPU run). Complete machine-readable results and raw SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs (`> 100 kB`) live outside git at `/work/particlesimulation-data/validation/runs/M1-118/jet_c2c_cure/run1`.

**Defaults & kernel budget:** Both new opt-in fields (`wall_density_ghost_ramp_spacings`, `wall_density_ghost_impact_mach`) default to `0.0` (omitted from JSON, bit-identical to prior behavior when off). `kernels/listless.cu`, `kernels/wcsph.cu`, `validation/metrics/`, and `validation/runs/M1-035/SCHEME.json` are untouched; `kernels/wall_map.cu` keeps `0 B` stack frame and `0 B` spill across all `ps_wall_map_rates*` kernels.

## Executive Verdict

- **Pre-committed `RULES.md` verdict:** **`failed`** (`3/8` required checks passed on active candidate `c1`).
- **Active candidate (`c1`):** `wall_density_prescribed_velocity = true`, `wall_density_ghost_ramp_spacings = 0.3`, `wall_density_ghost_within_spacings = 0.75`, `wall_density_ghost_impact_mach = 0.0025`, `density_reset_two_sided_below_ksum = 0.95`.
- **Bounded fallback:** Not triggered.
- **`jet_032` (std & `listless_float4`):** `clamped = 1.0930`, `signed = 1.0351`, `std_t = 0.1537`, `behind = 0`, `clumps = 0.000%`, `guard = 219,827` (vs `927,847` in PR #338); `listless_float4` parity `0.040%` clamped / `0.009%` signed -> **FAIL**.
- **`splash_4mm`:** `torque = 0.1906 N m` (`+31.72%`), `put_back = 0.4649%` (`+0.3806 pp`), `scatter = 80.83 Pa`, `runaways = 0`, `guard = 26,716` -> **FAIL**.
- **`ring_2mm`:** `drag_D_14ms = 0.9398` (`+3.56%` vs `0.9075`), `rho = [889.24, 891.97] kg/m³` (vs PR #345 ratchet `[913.92, 917.56] kg/m³`), `guard = 0` -> **FAIL**.
- **`rest_4mm` & `fall_4mm`:** `rest_4mm` `scatter = 65.35 Pa`, `housing_guard = 0` (**PASS**); `fall_4mm` `folded_excess = 0.423 pp < 3.0`, `clumps = 0.000%` (**PASS**).
- **`mixed_2mm` (std & `listless_float4`):** std `torque = 0.12031 N m` (`+0.80%`), `psps = 1.285 M/s` (`-3.24%` vs same-card base `1.328 M/s`); `listless_float4` `torque = 0.12031 N m` (`+0.0000%` parity), `psps = 11.885 M/s` (`-1.96%` vs same-card base `12.123 M/s`) -> **FAIL**.
- **`dam_5mm` (1 draw, diagnostic):** `front = 1.7572`, `area_peak = 307.37 mb`, `later = 1.8725`, `impulse_88ms = 7.9661 mb s`, `guard = 2,781` (vs locked `1.7871 / 360.39 / 1.8887 / 8.1380` and PR #338 `1.7717 / 297.10 / 1.6621 / 7.1246`).

![M1-118 jet_c2c_cure 2D particle slices, jet plate-force history, splash mid-plane, and ring density ratchet check](slices_jet_c2c_cure.png)

## Full Results Table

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

## Reproducibility & Raw SHA-256 Manifest

```sh
python3 validation/runs/M1-118/jet_c2c_cure/test_analyse.py
python3 validation/runs/M1-118/jet_c2c_cure/analyse.py judge --out /work/particlesimulation-data/validation/runs/M1-118/jet_c2c_cure/run1 --report-dir validation/runs/M1-118/jet_c2c_cure --render-slices
```

All `27` raw-output SHA-256 digests (`program`, `*/record.json`, `*/record_probes.csv`, `cases/*.json`) are recorded in [result.json](result.json) (`raw_sha256`).
