# M1-118 `tank_h40` Galilean-Invariant Low-Mach Quartic Gate — RTX A2000 Validation Summary (R26/A96)

**Authorship & status:** LLM-built (R26/A96), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md) (committed at `327eb1d` / `bdb9bc2` before any GPU run). Complete machine-readable results & per-file raw SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs (`> 100 kB`) live outside git at `/work/particlesimulation-data/validation/runs/M1-118/tank_h40_low_mach_gate/run1`.

**Card & leases:** One NVIDIA RTX A2000 12 GB via `gq` (never paused GPU 3, never RTX 3090):
- Release build: `30623bb0b3` (`cpu:4`, 2m).
- Targeted GPU tests (`19/19` passed): `80c6fca646` (GPU 4, `gpu.a2000:1GB cpu:4`, 11m).
- Full RTX A2000 validation suite (`primary` + pre-committed `fallback_2` + same-card `baseline_mixed_2mm_listless`): `3e38fca28d` (GPU 2, `gpu.a2000 cpu:2`, 50m).

The new opt-in scalar `wcsph.riemann_dissipation_low_mach_cut` remains **off by default (`0.0`)**; `WcsphParams` defaults, `kernels/wall_map.cu`, `validation/runs/M1-035/SCHEME.json`, and `validation/metrics/small_set/cases.json` limits are untouched.

## Overall Pre-Committed Verdict: `failed` (11/12 checks PASS in both `#1` and `#2`; `splash_4mm` bath-entrainment torque drop `-32.8%` / `-27.0%`)

Per [RULES.md](RULES.md), both Candidate `#1` (`primary`: `beta_min = 1.0, low_mach_cut = 2e-4`) and the pre-committed bounded fallback `#2` (`fallback_2`: `beta_min = 0.5, low_mach_cut = 2e-4`) are **honestly recorded as `failed`** (no limit loosened, no further tuning beyond the pre-committed fallback):

### 1. Candidate `#1` Primary (`wall_map_corner_convex_only = true`, `beta_min = 1.0`, `low_mach_cut = 2e-4`)

- **`tank_h40` (5/5 memory orders — PASS with 7.9x margin):**
  - `end_fastest_mm_s = 1.2439–1.2464 mm/s` across orders `0..4` (limit `<= 9.9 mm/s`, virtually zero order scatter `0.0025 mm/s`), `late_mean = 2.51–2.70 mm/s`, `late_max = 7.60–7.68 mm/s`, `end_rms = 0.276 mm/s`, `worst_pressure_error_pct = 1.641–1.643%` (`<= 2.0%`), `16,000/16,000` inside, `0` guard uses.
- **`rest_edges_4mm` — PASS (cures locked `100.95 Pa` miss by 6.6x):**
  - `sump_scatter_pa = 15.37 Pa` (`< 100.0 Pa`, `-85.58 Pa` vs locked), `housing_guard_uses = 0`, `box_guard_uses = 0`, `program_checks = true`.
- **`ring_2mm` — PASS:**
  - `drag_D_14ms = 0.9103` (`+0.308%` vs locked `0.9075`, well inside `±2.0%`; vs `+7.37%` with constant `beta_min = 0.05` in PR #337), `deepest = -0.3870 dp <= 0.5`, `oil_inside_gap = true`.
- **`mixed_2mm` (standard & `listless_float4 = true`) — PASS (exact parity, zero speed regression):**
  - Standard: `torque_nm = 0.11919 N m` (`-0.142%` vs locked `0.11936`, within `±2.0%`), `runaways = 1`, `ledger_closes = true`, `program_checks = true`.
  - `listless_float4`: `torque_nm = 0.11919 N m` (`+0.0000%` parity vs standard, within `±0.5%`), throughput `10.979M psps` vs same-card baseline `10.822M psps` (`+1.46%`, within `±3.0%`).
- **`couette_050` (locked Morris & `monaghan_central`) — PASS (zero regression):**
  - Locked Morris: `torque_err = -37.7039%` (`+0.0036 pp` vs `-37.7075%`, limit `±0.2 pp`), `profile = 0.7464%`, `oil_inside_gap = true`.
  - `monaghan_central` (`viscous_cfl = 0.05`): `torque_err = -0.9037%` (`+0.0031 pp` vs `-0.9068%`, limit `±0.2 pp`), `profile = 1.9672% <= 3.0%`, `oil_inside_gap = true`.
- **`splash_4mm` — FAIL (only failing case):**
  - `torque_nm = 0.0973 N m` (**`-32.76%`** vs locked `0.1447 N m`, outside `[0.1, 0.2]` and `±5.0%`), `put_back_pct = 0.1686%` (`+0.0843 pp`, slightly over `0.161%` limit); `sump_scatter_pa = 36.95 Pa` (`< 100 Pa`), `runaways = 0`, `late_bath_spread_pct = 0.0049%`, `ledger_closes = true`, `program_checks = true`.

### 2. Candidate `#2` Pre-Committed Bounded Fallback (`wall_map_corner_convex_only = true`, `beta_min = 0.5`, `low_mach_cut = 2e-4`)

Triggered automatically because `#1` passed all static criteria (`tank_h40` 5/5 + `rest_edges_4mm`) and missed only a dynamic tolerance (`splash_4mm`):

- **`tank_h40` (5/5 orders — PASS with 3.8–6.5x margin):** `end_fastest = 1.53–2.63 mm/s`, `late_mean = 3.26–3.36 mm/s`, `late_max = 5.89–6.01 mm/s`, `end_rms = 0.360–0.362 mm/s`, `worst_p = 1.549–1.550%`, `16,000/16,000` inside, `0` guard uses.
- **`rest_edges_4mm` — PASS:** `sump_scatter_pa = 23.09 Pa` (`-77.86 Pa` vs locked), `0/0` guard uses.
- **`ring_2mm` — PASS:** `drag_D_14ms = 0.9092` (`+0.187%`), `deepest = -0.3863 dp`, `oil_inside_gap = true`.
- **`mixed_2mm` (standard & `listless_float4`) — PASS:** `0.11927 N m` (`-0.075%`), `+0.0000%` `listless_float4` parity, `+1.20%` throughput (`10.951M` vs `10.822M psps`).
- **`couette_050` — PASS:** locked Morris `-37.7059%` (`+0.0016 pp`), `monaghan_central` `-0.9055%` (`+0.0013 pp`).
- **`splash_4mm` — FAIL (torque only; 8/9 checks pass):** `put_back_pct` recovers into band (`0.1373% < 0.161%`, `+0.0530 pp`), `sump_scatter_pa = 43.37 Pa`, `runaways = 0`, `torque_nm = 0.1057 N m` (inside `[0.1, 0.2]` but **`-26.95%`** vs `0.1447 N m`, exceeding `±5.0%`).

![M1-118 tank_h40 low-Mach quartic gate 2D particle slices and 5-order speed history](slices_tank_h40_low_mach_gate.png)

## Physical Diagnosis: Why `splash_4mm` Torque Dropped `-32.8%` / `-27.0%`

Panel (c) of `slices_tank_h40_low_mach_gate.png` exposes the mechanism immediately:

- **Quiescent-bath start-up freezing ("glassy sump" barrier):** Unlike `mixed_2mm` (already-mixed oil at `t = 3.0 s`), `ring_2mm` (8-layer shear gap), and `couette_050` (steady linear shear), `splash_4mm` starts from a **quiescent sump at rest** (`|v_rel| = 0`) with `c0 = 80 m/s` (`v_cut = c0 * 2e-4 = 16 mm/s`).
- For every fluid-fluid pair in the quiescent bath (`|v_rel| < 16 mm/s`), `beta_low = 0.5..1.0` injects artificial Riemann viscosity `nu_art ~ beta * c0 * h / 10 = 0.024–0.048 m²/s` (**`250–505x`** higher than physical FVA3 oil viscosity `nu = 95e-6 m²/s`!).
- As a result, the spinning disk carves a sharp circular cavity into an essentially frozen lattice bath (Panel c) instead of entraining bulk sump oil into a circulating wave, cutting disk torque by `-32.8%` (`beta_min = 1.0`) and `-27.0%` (`beta_min = 0.5`).
- PR #340 Part B's offline dissipation ratio (`+0.33%` projected) missed this because it evaluated `beta_low` on the *already-moving* locked `splash_4mm` snapshot at `t = 0.15 s` rather than simulating start-up entrainment from rest.

## Recommendations for Next Round

1. **Keep `riemann_dissipation_low_mach_cut` opt-in (`0.0` default); do NOT promote `(beta_min=0.5..1.0, Ma_cut=2e-4)` into `SCHEME.json`.**
2. **Next bounded cure options for `tank_h40` Cause 2 + `rest_edges_4mm` without freezing quiescent high-`c0` baths:**
   - **Tighter `Ma_cut` + smaller `beta_min` (zero new kernel code!):** `beta_min = 0.5` still left `tank_h40` `3.8–6.5x` below `9.9 mm/s` (`1.53–2.63 mm/s`) and `rest_edges_4mm` `4.3x` below `100 Pa` (`23.09 Pa`), while `99%` of `tank_h40` pairs sit at `|v_rel|/c0 < 5.7e-5`. Testing `(beta_min = 0.15..0.25, low_mach_cut = 5e-5..1e-4)` drops the quiescent `splash_4mm` cutoff from `16 mm/s` to `4–8 mm/s` and cuts quiescent `nu_art` `4–7x`.
   - **Approaching-only (`du > 0`) or viscosity-capped `beta_low`:** Capping `beta_low` so `nu_art <= k * nu_phys` (or applying `beta_low` only to `du > 0` / only when `Re_cell` is small) prevents `c0 = 80 m/s` oil baths from receiving `500x` artificial viscosity while still damping `c0 = 14 m/s` water (`nu = 1e-6 m²/s`) in `tank_h40`.

## Verification Summary

- **PTX (`nvcc -cubin -arch=sm_86 -Xptxas=-v kernels/listless.cu -o /dev/null`):** `0 B` stack frame, `0 B` spill stores/loads across all kernels; `ps_listless_rates_f32` `64` regs, `ps_listless_rates_nodrho_f32` `59` regs, `ps_listless_density_rate_f32` `62` regs.
- **Host tests (`cargo test --workspace --locked`):** 207 passed, 0 failed across 43 test suites.
- **Licence check (`cargo deny --locked check licenses`):** `licenses ok`.
- **Analysis unit tests (`python3 validation/runs/M1-118/tank_h40_low_mach_gate/test_analyse.py`):** 3/3 passed.
- **Targeted GPU tests (`gpu_tank_h40_cure`, `gpu_listless_float4`, `wall_map_cure` on RTX A2000, lease `80c6fca646`):** 19/19 passed, 0 failed.
- **Determinism:** Re-running `analyse.py judge` reproduces `result.json` and `table.md` byte-for-byte.
