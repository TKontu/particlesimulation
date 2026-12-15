# M1-106: rules, fixed before any GPU validation run

LLM-built (R26/A36 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one. Main path (clear both remaining 1.0 s [M1-035](../../../backlog/items/M1-035.md) blockers from [M1-101](../M1-101/NOTES.md) by fixing the two Stage 1 failure modes algebraically isolated in [M1-103](../M1-103/NOTES.md)).

## Questions

1. **Cure 1b (wall-fixed `S_lat` behind `wcsph.wall_map_ksum_lattice: true`, default `false`):** Does replacing the particle-centered virtual wall lattice (`q = p + k*dp` with smoothstep) in `wall_lattice_sum` with a **wall-fixed half-integer rest-frame lattice** (`q = anchor + (k + 0.5)*dp`, `sd(q) < 0`) preserve the exact `0.0 Pa` rest-lattice baseline AND restore the physical off-lattice gradient `dS_lat/dd = dS_wall_particles/dd`, eliminating the M1-103 dynamic acoustic pump (`still_4mm`: `2 666.8 Pa -> < 100 Pa` with `0` guard uses; `splash_4mm`: `1 059–1 114 Pa -> < 150 Pa`) while unblocking `density_reset_two_sided` to hold 1.0 s 2 mm bath spread `<= 2.0 %`?
2. **Cure 2b (`wcsph.wall_map_corner_exact_normal: true`, default `false`, requires `exact_wall_map: true`):** Does aligning the outward wall-pressure push (`push < 0`) along `n_exact = R * grad d_map / |grad d_map|` with magnitude restoration `1 / max(cos_theta, 0.5)` strictly where `cos_theta = (-w.g · n_exact) / |w.g| < 0.98` (sharp convex edges/corners only; zero change on smooth flat walls, jet, or rotating disk rim) eliminate the remaining velocity-driven 90° box-edge crossings (`replay_high_095s`: `9 121 -> <= 4 600`, `>= 70 %` cut vs M1-102's `15 342`), curing late-window guard growth (`<= 1.2x`) while preserving jet force (`1.00 +- 0.05`) and 2 mm ring (`D >= 0.80`)?
3. **Combined 1.0 s 2 mm splash (`splash_2mm_cure_1s`):** Do Cure 1b + Cure 2 + Cure 2b + `density_reset_two_sided` clear **all** 1.0 s M1-035 acceptance limits simultaneously?

## Known when this was written (not blind)

- **M1-101 (PR #229, merged `dc65489`):** `splash_2mm_sym_1s` reached `1.0 s` cleanly (`0` runaways, `0.174 dp` solid walls, `0.1162 N m` torque, `62.65 mL` window oil, `-7.5 / 45.6 Pa` bath false pressure), missing only bath spread (`3.01 % > 2.0 %`) and late-window guard growth (`1.294x > 1.2x`, `ever_put_back = 0.989 %`).
- **M1-103 (PR #236, merged `86eeaa1`):** Passed smooth-wall jet (`1.0151 +- 0.0013`) and 2 mm ring (`D_14ms = 0.9064`), cured `t = 0` to `0.0 Pa`, eliminated `100.00 %` of shifting-driven `collector_tank` crossings, and held 4 mm late bath spread to `0.026–0.275 %` with `0` runaways, but failed Stage 1 due to (1) `p`-centered `dS_lat/dd ≈ 0` acoustic pump (`still_4mm`: `2 666.8 Pa`, `72 627` guard uses; `splash_4mm`: `1 059–1 114 Pa`), and (2) `9 121` velocity-driven 90° box-edge crossings (`-40.55 %` vs M1-102 `15 342`, `100 %` at 90° convex edges).

## Premises, checked before any GPU validation run

1. **Gate 0 (code & tests):** Both flags default `false`, are omitted from JSON when `false`, pass host unit tests (including on-lattice `|s_fluid + s_lat - 1| <= 1e-4` AND off-lattice `|dS_lat/dd - dS_wall_particles/dd| <= 1e-3` at `d = 0.35, 0.50, 0.65, 0.80 dp`), licence gate (`cargo deny --locked check licenses`), and full GPU test suite (`cargo test --workspace --features gpu` on leased RTX A2000, both `f64` and `f32`, proving zero change on smooth flat walls and exact normal push restoration at 90° convex box edges). No code edits under `crates/` or `kernels/` after the final GPU test suite pass.
2. **GPU parallelism & device-time cap (operator ruling `gpu-parallelism` & decision 0019):**
   - Lease RTX A2000 cards #2 and #4 only (`gq run -c gpu.a2000 ...`; GPU 3 is paused and never used).
   - Strictly 1 simulation per A2000 card, running Stage 1 cards concurrently and (if gated pass) Stage 2 cards concurrently, pre-queueing follow-up `gq` runs upfront.
   - Hard device-time cap: **`5.5 h`** total across both cards (~3.0 h wall clock).
   - Raw outputs live in `/work/particlesimulation/.agent-runs/R26/M1-106-out`; every raw file's SHA-256 is recorded in `validation/runs/M1-106/raw_sha256.txt`.

## Stage 1 — Fast Parallel Sanity & Isolation (~0.8 h total device time across A2000 #2 & #4)

- **Card 1:**
  1. `still_4mm_fixed_lat_20`: 0.05 s housing-only still box at `c0 = 100 m/s` with `exact_wall_map + wall_map_guard + wall_map_ksum_lattice + density_reset_two_sided@20`.
  2. `jet_guard_corner`: 0.96 s flat-plate jet with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal`.
  3. `ring_2mm_cure`: 2 mm turning ring with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal + wall_map_ksum_lattice + density_reset_two_sided@20`.
- **Card 2 (concurrent):**
  1. `replay_high_095s_corner`: 10 ms (`1 470` steps, first `200` detail steps) 2 mm replay from `/work/particlesimulation-data/validation/runs/M1-101/splash_2mm_sym_1s/full.state_0000139346.bin` with `shift_wall_tangent_exact_normal + wall_map_corner_exact_normal`.
  2. `splash_4mm_cure_20`: 0.15 s 4 mm splash with all cures + `density_reset_two_sided@20`.
  3. `splash_4mm_cure_50`: same at `interval = 50`.

### Hard Stage 1 -> Stage 2 Gate

Proceed to Stage 2 **ONLY** if **all five** gates pass:
1. `still_4mm_fixed_lat_20`: `10–50 ms` sump scatter `< 100 Pa` **and** `0` housing guard uses.
2. `jet_guard_corner`: wall force in `1.00 +- 0.05`.
3. `ring_2mm_cure`: `D_14ms >= 0.80`.
4. `replay_high_095s_corner`: `collector_tank` guard uses `<= 4 600` (`>= 70 %` cut vs M1-102's `15 342`).
5. At least one `splash_4mm_cure_*`: `10–50 ms` sump scatter `< 150 Pa`, `0` runaways, torque in `[0.10, 0.20] N m`, **and** late bath spread `< 2.0 %`.

If Stage 1 fails ANY gate, stop before Stage 2 (saving ~4.5 h GPU), diagnose the exact residual mechanism, and report cleanly.

### Interval selection rule for Stage 2

- Use `@20` if both `splash_4mm_cure_20` and `splash_4mm_cure_50` pass cleanly; use `@50` if `@50` has significantly lower early sump scatter while keeping bath spread `< 2.0 %` (or if only `@50` passes).

## Stage 2 — 2 mm Splash Validation (Gated on Stage 1; ~4.5 h total across A2000 #2 & #4)

- **Card 1:** **`splash_2mm_cure_1s`** (`1.0 s` 2 mm splash with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal + wall_map_ksum_lattice + density_reset_two_sided` at the winning Stage 1 interval) — decisive `1.0 s` check against ALL M1-035 limits:
  - Excluded runaways: `0` (hard limit `<= 1 %`).
  - Max solid-wall depth: `<= 0.30 dp` (housing, disk, solid tank walls).
  - Bath spread (worst and last over `0.15–1.0 s`): `<= 2.0 %`.
  - Guard backstop (all 4 limits): `<= 0.1 %/step`, `ever_put_back <= 1.0 %`, impulse `<= 1.0 %`, late-window growth (`0.80–1.00 s` vs `0.40–0.60 s`) `<= 1.2x`.
  - Clumps: `<= 5.0 %`.
  - Report torque, window oil, dipped rim cover (info, decision 0020), and bath false pressure.
- **Card 2 (concurrent):** **`splash_2mm_exact_corner_030s`** (`0.30 s` 2 mm splash with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal`, no density reset) — isolates Cure 2 + Cure 2b vs M1-100 `splash_2mm_sym`.

## Forecast (written before any GPU validation run)

- `still_4mm_fixed_lat_20` will drop from M1-103's `2 666.8 Pa` (`72 627` guard uses) to `< 50 Pa` scatter and `0` housing guard uses.
- `replay_high_095s_corner` will cut `collector_tank` guard uses from M1-103's `9 121` to `<= 4 600` (`>= 70 %` cut vs M1-102's `15 342`).
- `splash_2mm_cure_1s` will hold bath spread `<= 2.0 %` across `0.15–1.0 s` and late-window guard growth `<= 1.2x`, clearing all M1-035 limits.

## Notes added later

(none)
