# M1-109: rules, fixed before any GPU validation run

LLM-built (R26/A39 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one. Main path (clear the sole remaining `+0.055 %` / `189`-particle margin on `guard_ever_put_back` from [M1-108](../M1-108/NOTES.md) to achieve **8 / 8** [M1-035](../../../backlog/items/M1-035.md) `1.0 s` 2 mm splash gate clearance, with **zero solver code changes**).

## Questions

1. **Gentler density-reset cadence/relaxation (`@50`/`@100`, `beta = 0.02–0.10`) on 4 mm splash (Stage 1):** With the exact M1-108 cure stack (`exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal + wall_map_ksum_lattice + density_reset_two_sided`) and zero solver changes, do gentler `(density_reset_interval_steps, density_reset_relaxation)` pairs (`tau = 3.4–34 ms`, still 20–200x faster than the `~0.67 s` bath-spread drift) strictly improve BOTH `10–50 ms` sump scatter (`< 124 Pa` vs M1-108's `124.24 Pa`) AND `guard_ever_put_back_pct` (`< 0.161 %` vs M1-108's `0.161 %`) while maintaining `0` excluded runaways, torque in `[0.10, 0.20] N m`, and late bath spread `< 0.5 %`?
2. **1.0 s 2 mm splash 8/8 M1-035 gate clearance (Stage 2):** Do the top 2 passing Stage 1 configurations clear **ALL 8** M1-035 `1.0 s` 2 mm splash gates simultaneously (`guard_ever_put_back <= 1.0 %` alongside `bath_spread_worst <= 2.0 %`, `guard_growth <= 1.20x`, `guard_uses_per_step <= 0.10 %`, `guard_impulse <= 1.0 %`, `solid_wall_max <= 0.50 dp`, `clumps_near_disk <= 5.0 %`, `excluded_runaways <= 1.0 %`), pass the [M1-084](../../../backlog/items/M1-084.md) removal regression check, and cut 2 mm `1.0 s` runtime vs M1-108's `5.75 h`?
3. **2 mm turning ring sanity (`ring_2mm_win`):** Does the winning Stage 2 `(interval, relaxation)` configuration confirm `D_14ms >= 0.80` and `0` guard uses on the 2 mm turning ring?

## Known when this was written (not blind)

- **M1-108 (PR #245, merged `640f2cc`):** With `@20, beta = 0.10`, `splash_4mm_cure_rel010_20` achieved `10–50 ms` sump scatter `124.24 Pa`, `0` runaways, torque `0.1534 N m`, late bath spread `0.005 %`, and `guard_ever_put_back = 0.161 %`. In Stage 2, `splash_2mm_cure_1s` cured BOTH M1-101 `1.0 s` blockers (`bath_spread_worst_pct`: `3.01 % -> 0.622 % <= 2.0 %`; `guard_growth_ratio`: `1.294x -> 1.068x <= 1.20x`) and cleared **7 / 8** M1-035 `1.0 s` gates (`0` runaways, `0.1637 dp` solid walls, `1.098 %` clumps, `0.003995 %/step` guard, `0.1344 %` impulse, `0.1363 N m` torque, `92.21 mL` window oil). The sole marginal miss was `guard_ever_put_back = 1.055 %` (`3 629 / 344 068`, `+0.055 %` / `+189` particles above `<= 1.0 %`), with `83.3 %` of guard uses on the rotating disk and `8.9x` higher `0.05–0.10 s` spin-up disk guard uses than unreset M1-101, while `@20` over-damped bath spread (`tau = 1.36 ms`) and slowed 2 mm `1.0 s` runs `2.1x` (`5.75 h`).
- **M1-101 (PR #229, merged `dc65489`):** Without density reset, `splash_2mm_sym_1s` had `guard_ever_put_back = 0.989 %` (`<= 1.0 %`), failing only `bath_spread_worst = 3.01 %` and `guard_growth = 1.294x`.

## Premises, checked before any GPU validation run

1. **Zero solver code changes:** ZERO edits under `crates/`, `kernels/`, `Cargo.toml`, or `Cargo.lock` from base revision `a4b1eb3`. Release binary `target/release/particlesimulation` is built once on CPU (`gq run -c cpu:8`) before any GPU lease is taken.
2. **GPU parallelism & device-time cap (operator ruling `gpu-parallelism` & decision 0019):**
   - Lease ONLY RTX A2000 12 GB cards (`gq run -c gpu.a2000 ...`; cards #2 and #4). GPU 3 is PAUSED — never use it.
   - Strictly 1 simulation per A2000 card, running Stage 1 cards concurrently and (if gated pass) Stage 2 cards concurrently, pre-queueing follow-up `gq` runs upfront.
   - `PATH="/usr/local/cuda/bin:$PATH"` and `CUDA_DEVICE_ORDER=PCI_BUS_ID` set for all CUDA builds and runs (enforced by `on_gpu.sh`).
   - Hard active GPU device-time cap: **`8.0 h`** total across both cards (~4.1 h wall clock).
   - Raw outputs live outside git in `/work/particlesimulation/.agent-runs/R26/M1-109-out`; every raw file's SHA-256 is recorded in `validation/runs/M1-109/raw_sha256.txt`.

## Stage 1 — Fast Parallel 4 mm Splash Sweep (~0.10 h active GPU / ~4 min wall clock across A2000 #2 & #4)

All 4 candidates use the exact M1-108 cure stack (`exact_wall_map: true`, `wall_map_guard: true`, `shift_wall_tangent_exact_normal: true`, `wall_map_corner_exact_normal: true`, `wall_map_ksum_lattice: true`, `density_reset_two_sided: true`, `end_time_s = 0.15`), varying ONLY `(density_reset_interval_steps, density_reset_relaxation)`:

- **Card 1:**
  1. `splash_4mm_rel005_50`: `@50, beta = 0.05` (`tau = 6.8 ms` at 2 mm `dt = 6.82 us`).
  2. `splash_4mm_rel005_100`: `@100, beta = 0.05` (`tau = 13.6 ms` at 2 mm).
- **Card 2 (concurrent):**
  1. `splash_4mm_rel010_50`: `@50, beta = 0.10` (`tau = 3.4 ms` at 2 mm).
  2. `splash_4mm_rel002_100`: `@100, beta = 0.02` (`tau = 34.1 ms` at 2 mm).

### Hard Stage 1 -> Stage 2 Gate

Proceed to Stage 2 **ONLY** if at least one candidate passes **ALL FIVE** criteria:
1. `10–50 ms` sump scatter `< 124 Pa` (strictly quieter than M1-108's `124.24 Pa`),
2. `0` excluded runaways,
3. torque in `[0.10, 0.20] N m`,
4. late bath spread (`t >= 0.10 s`, last snapshot) `< 0.5 %`, **AND**
5. `guard_ever_put_back_pct < 0.161 %` (strictly lower than M1-108's `0.161 %` at 4 mm).

If Stage 1 fails all 4 candidates, stop before Stage 2 (saving ~7 h GPU), diagnose why, and report cleanly.

### Candidate Ranking Rule for Stage 2

- Rank passing Stage 1 candidates by **lowest `guard_ever_put_back_pct`**, breaking ties within `0.01 %` by **lowest `10–50 ms` sump scatter**.
- Select the **top 2** passing candidates for Stage 2 (`cand1` and `cand2`), or top 1 if only 1 passes.

## Stage 2 — Concurrent 1.0 s 2 mm Splash Validation + Winning Ring Check (~7.0 h active GPU / ~3.8 h wall clock across A2000 #2 & #4)

- **Card 1:** **`splash_2mm_1s_cand1`** (top passing Stage 1 candidate, `1.0 s` 2 mm splash) — evaluate ALL 8 M1-035 `1.0 s` gates + M1-084 removal check.
- **Card 2 (concurrent):** **`splash_2mm_1s_cand2`** (2nd passing Stage 1 candidate, `1.0 s` 2 mm splash) — evaluate ALL 8 M1-035 `1.0 s` gates + M1-084 removal check.
- **Post-Stage 2 ring sanity (~30 s):** **`ring_2mm_win`** on the winning Stage 2 `(interval, relaxation)` configuration, confirming `D_14ms >= 0.80` and `0` guard uses.

### Stage 2 M1-035 `1.0 s` Acceptance Criteria (All 8 Required for Go)

1. Bath spread (worst over `0.15–1.0 s`): `<= 2.0 %`.
2. Guard late-window growth (`0.80–1.00 s` vs `0.40–0.60 s`): `<= 1.20x` (or `< 0.001 %/step` negligible).
3. Guard ever put back: `<= 1.0 %`.
4. Guard uses / step: `<= 0.10 %`.
5. Guard impulse share: `<= 1.0 %`.
6. Max solid-wall depth (housing, disk, solid tank walls excluding window mouth): `<= 0.50 dp`.
7. Clumps near disk (mean and last): `<= 5.0 %`.
8. Excluded runaways: `<= 1.0 %` (target `0`).
- Plus: M1-084 removal regression check (report removed oil, collected oil, ratio, and 0.30 s regression verdict vs M1-081 reference), torque, window oil, dipped rim cover (info, decision 0020), and bath false pressure.
- If both Stage 2 candidates clear 8/8 gates, pick the winner by lowest `guard_ever_put_back_pct` (with healthy margin on `bath_spread_worst_pct <= 2.0 %` and `guard_growth_ratio <= 1.20x`).

## Forecast (written before any GPU validation run)

- All 4 Stage 1 candidates (`@50` / `@100`, `beta = 0.02–0.10`) will cut `10–50 ms` sump scatter below `100 Pa` (from M1-108's `124.24 Pa`) and lower `guard_ever_put_back_pct` below `0.15 %` (from `0.161 %`), with `0` runaways, torque `~0.14–0.16 N m`, and late bath spread `< 0.10 %`.
- In Stage 2, at least one (and likely both) top candidates will achieve **8 / 8 M1-035 `1.0 s` gate clearance** with `guard_ever_put_back` in `0.70–0.95 %` (`<= 1.0 %`), `bath_spread_worst` in `0.65–1.10 %` (`<= 2.0 %`), `guard_growth` in `1.00–1.12x` (`<= 1.20x`), `0` runaways, and `1.0 s` runtime reduced from M1-108's `5.75 h` to `~3.2–3.8 h` per run.
- `ring_2mm_win` will pass with `D_14ms >= 0.85` and `0` guard uses.

## Notes added later

- **2026-12-16 (Stage 1 gate & device-time note):** Stage 1 took `0.138 h` (`497.57 s`) across RTX A2000 #2 & #4. Exactly one candidate — `splash_4mm_rel002_100` (`@100, beta = 0.02`) — passed all 5 Stage 1 criteria (`65.34 Pa < 124 Pa`, `0.0843 % < 0.161 %` ever put back, `0` runaways, `0.1447 N m` torque, `0.0049 %` late bath spread); the other three (`rel005_50`, `rel005_100`, `rel010_50`) cleared 4/5 criteria and missed only the `< 124 Pa` scatter gate (`129.83–180.25 Pa`). Per the pre-committed candidate ranking rule ("select the top 2 passing candidates, or top 1 if only 1 passes"), Stage 2 ran `splash_2mm_1s_cand1` (`@100, beta = 0.02`, `5.083 h` on RTX A2000 #2) and `ring_2mm_win` (`@100, beta = 0.02`, `30.48 s` on RTX A2000 #4) concurrently. Total active GPU time was **`5.230 h`** (well below the `8.0 h` hard cap).

