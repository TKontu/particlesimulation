# M1-118 Zero-Edit RTX A2000 Sweep of A103 Rank #1 `jet_032` Cures `T1` & `T2` (`below_ksum = 0.90`) — Summary (R26/A104)

**Authorship & status:** LLM-built (R26/A104), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md) (committed before any GPU run). Complete machine-readable results and raw SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs (`> 100 kB`) live outside git at `/work/particlesimulation-data/validation/runs/M1-118/jet_c2c_tune/run1`.

**Zero solver/metrics edits:** `crates/`, `kernels/`, `validation/metrics/`, and `validation/runs/M1-035/SCHEME.json` are completely untouched. All tested parameters use existing opt-in flags merged in PR #356 (`default = 0.0`).

## Executive Verdict

- **Pre-committed `RULES.md` verdict:** **`stage1_no_operating_point`**
- **Stage 1 (`T1` — `ramp=0.50, vnear=0.75, mach=0.0015, below_ksum=0.90`):** `1/4` cases passed (`stage1_passed = False`).
- **Stage 1 (`T2` — `ramp=0.55, vnear=0.0, mach=0.0, below_ksum=0.90`):** `2/4` cases passed (`stage1_passed = False`).
- **Stage 2:** Skipped cleanly (`stage1_no_operating_point`).

## Required Diagnostics (a / b / c)

- **(a) `293 Hz` sawtooth under `below_ksum = 0.90` (vs PR #356 `std_t = 0.1537`):** `T1` `std_t = 0.0148` (silenced < 0.05, `10.35x` drop vs PR #356); `T2` `std_t = 0.0083` (silenced < 0.05, `18.46x` drop vs PR #356).
- **(b) `fall_4mm` under `below_ksum = 0.90` (vs PR #356 `0.423 pp`, limit `< 3.0 pp`):** `T1` = `0.746 pp` (PASS < 3.0), `T2` = `0.708 pp` (PASS < 3.0). A103 Stage 2 1-line wall-excluded reset (`d >= 2.0 dp`): **NOT required for fall_4mm** (both held < 3.0 pp).
- **(c) Guard uses & `splash_4mm` torque shift under `ramp = 0.50/0.55 dp` (vs PR #356 `jet` guard `219,827`, `splash` guard `26,716`, `splash` `T = 0.1906 N m`):** `jet_032` guard: `T1 = 126,804` (`1.73x` drop), `T2 = 153,356` (`1.43x` drop); `splash_4mm` guard: `T1 = 5,648` (`4.73x` drop), `T2 = 21,760` (`1.23x` drop); `splash_4mm` torque: `T1 = 0.1706 N m` (`+17.90%` vs locked `0.1447`), `T2 = 0.2131 N m` (`+47.27%` vs locked `0.1447`). Rank #3 continuity/momentum decoupling: **RECOMMENDED** (needed to restore splash_4mm within ±5% of locked or close remaining Stage 1 gap).

![M1-118 jet_c2c_tune 2D particle slices (jet_032 pressure, splash_4mm speed), plate-force history, and fall_4mm/ring_2mm comparison](slices_jet_c2c_tune.png)

## Full Results Table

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

## Reproducibility & Raw SHA-256 Manifest

```sh
python3 validation/runs/M1-118/jet_c2c_tune/test_analyse.py
python3 validation/runs/M1-118/jet_c2c_tune/analyse.py judge --out /work/particlesimulation-data/validation/runs/M1-118/jet_c2c_tune/run1 --report-dir validation/runs/M1-118/jet_c2c_tune --render-slices
```

All `21` raw-output SHA-256 digests (`program`, `*/record.json`, `*/record_probes.csv`, `cases/*.json`) are recorded in [result.json](result.json) (`raw_sha256`).
