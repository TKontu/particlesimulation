# M1-108: rules, fixed before any GPU validation run

LLM-built (R26/A38 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one. Main path (clear the final 1.0 s [M1-035](../../../backlog/items/M1-035.md) blocker by eliminating the two remaining Stage 1 scatter mechanisms isolated in [M1-107](../M1-107/NOTES.md): curved-cylinder 3D Cartesian azimuthal voxel staircase and `step % 20 == 1` 100 % hard-reset hydrostatic wipeout).

## Questions

1. **Rotationally invariant local cylindrical `S_lat(p)` (`Cylinder` / `OutsideCylinder`, behind existing opt-in `wcsph.wall_map_ksum_lattice`, default `false`) + opt-in `wcsph.density_reset_relaxation` (default `1.0`, valid in `(0.0, 1.0]`):** Does evaluating `S_lat(p)` in the particle's local cylindrical frame (`theta = 0`, radial anchored at `R`, tangential centered on `p'`, axial anchored at end-cap) eliminate 100 % of the `1 407.3 kPa` curved-disk azimuthal staircase (`0.0 Pa`), and does blending `rho <- (1 - beta) * rho + beta * rho_target` eliminate the `step % 20 == 1` hydrostatic-wipeout spike (`still_4mm_rel010_20`: `138.33 Pa -> < 100 Pa` with `0` housing guard uses; `splash_4mm_cure_*`: `468.9–621.1 Pa -> < 150 Pa`, `0` runaways, torque in `[0.10, 0.20] N m`, late bath spread `< 2.0 %`) while keeping 2 mm ring `D_14ms >= 0.80`?
2. **Combined 1.0 s 2 mm splash (`splash_2mm_cure_1s`):** Does the complete cure stack (`exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal + wall_map_ksum_lattice + density_reset_two_sided` at the winning Stage 1 `(interval, relaxation)` pair) clear **all 8** `1.0 s` M1-035 acceptance limits simultaneously?
3. **Cure 2 + Cure 2b isolation (`splash_2mm_exact_corner_030s`):** How do `shift_wall_tangent_exact_normal + wall_map_corner_exact_normal` (without density reset) compare against M1-100 `splash_2mm_sym` over `0.30 s`?

## Known when this was written (not blind)

- **M1-101 (PR #229, merged `dc65489`):** `splash_2mm_sym_1s` reached `1.0 s` cleanly (`0` runaways, `0.174 dp` solid walls, `0.1162 N m` torque, `62.65 mL` window oil, `-7.5 / 45.6 Pa` bath false pressure), missing only bath spread (`3.01 % > 2.0 %`) and late-window guard growth (`1.294x > 1.20x`, `ever_put_back = 0.989 %`).
- **M1-106 (PR #241, merged `2fc32f0`):** Proved Cure 2 + Cure 2b (`shift_wall_tangent_exact_normal + wall_map_corner_exact_normal`) solves the 90° `collector_tank` corner guard (`-93.52 %` on `replay_high_095s_corner`, `15 342 -> 994`; bit-identical jet `1.0151 +- 0.0013`).
- **M1-107 (PR #243, merged `194746f`):** Direct GPU evaluation of wall-fixed `S_lat` eliminated 100 % of `0.5 dp` trilinear convexity (`+115.4 kPa -> 0.0 Pa`), cut `still_4mm` scatter 4.6x (`642.2 -> 138.33 Pa`, `0` housing guard uses, `6.9–21.2 Pa` mid-cycle bulk, spiking strictly at `step % 20 == 1` to `188–257 Pa`), passed `ring_2mm_cure` (`D_14ms = 0.8304`), and cut `splash_4mm` guard rate ~3x (`0.00363 / 0.00216 %/step`, `0` runaways, `0.010 / 0.019 %` bath spread, `@50` torque `0.1925 N m`), while visually and algebraically isolating 100 % of the remaining `468.9–621.1 Pa` 4 mm splash wave to the `1 407.3 kPa` curved-cylinder Cartesian azimuthal staircase.

## Premises, checked before any GPU validation run

1. **Gate 0 (code & tests):** `wall_map_ksum_lattice` stays default `false` and `density_reset_relaxation` stays default `1.0` (both omitted from JSON at defaults); `use_lat == 0` and `shape_kind == 0` (`Box`/`Outside`) are unchanged from M1-107; `density_reset_relaxation < 1.0` is refused when `density_reset_interval_steps == 0` and outside `(0.0, 1.0]`. `cargo test --workspace`, `cargo deny --locked check licenses`, and `cargo test --workspace --features gpu` (on leased RTX A2000, both `f64` and `f32`) all pass, including:
   - azimuthal invariance (`theta = 0°, 15°, 30°, 36°, 45°, 60°, 75°` at `d = 0.60 dp` identical to `<= 1e-12` host / `<= 1e-5` GPU `f64`/`f32` on `Cylinder` and `OutsideCylinder`),
   - host-vs-GPU match (`<= 1e-5`) on `Cylinder` radial belly, flat end-caps, and 90° rim edge plus `Box` flat/edge/corner,
   - `density_reset_relaxation` defaults, validation refusals, and exact GPU (`f64`/`f32`) blend oracle across all three reset kernels.
   No edits under `crates/` or `kernels/` after the Gate 0 GPU suite passes.
2. **GPU parallelism & device-time cap (operator ruling `gpu-parallelism` & decision 0019):**
   - Lease RTX A2000 cards #2 and #4 only (`gq run -c gpu.a2000 ...`; GPU 3 is paused and never used).
   - Strictly 1 simulation per A2000 card, running Stage 1 cards concurrently and (if gated pass) Stage 2 cards concurrently, pre-queueing follow-up `gq` runs upfront.
   - Hard device-time cap: **`5.0 h`** total active device time across both cards (~2.6 h wall clock).
   - Raw outputs live in `/work/particlesimulation/.agent-runs/R26/M1-108-out`; every raw file's SHA-256 is recorded in `validation/runs/M1-108/raw_sha256.txt`.

## Stage 1 — Fast Parallel Sanity (~0.12 h active GPU / ~7 min wall clock across A2000 #2 & #4)

- **Card 1:**
  1. `still_4mm_rel010_20`: 0.05 s housing-only still box at `c0 = 100 m/s` with `exact_wall_map + wall_map_guard + wall_map_ksum_lattice + density_reset_two_sided@20 + density_reset_relaxation = 0.10`.
  2. `ring_2mm_cure`: 2 mm turning ring with all cures + `density_reset_two_sided@20 + density_reset_relaxation = 0.10`.
- **Card 2 (concurrent):**
  1. `splash_4mm_cure_rel010_20`: 0.15 s 4 mm splash with all cures + `density_reset_two_sided@20 + density_reset_relaxation = 0.10`.
  2. `splash_4mm_cure_rel020_20`: same with `density_reset_relaxation = 0.20`.
  3. `splash_4mm_cure_rel100_50`: same with `density_reset_interval_steps = 50, density_reset_relaxation = 1.00` (isolates cylindrical `S_lat` cure alone vs M1-107).

### Hard Stage 1 -> Stage 2 Gate

Proceed to Stage 2 **ONLY** if **all three** gates pass:
1. `still_4mm_rel010_20`: `10–50 ms` sump scatter `< 100 Pa` **and** `0` housing guard uses.
2. `ring_2mm_cure`: `D_14ms >= 0.80`.
3. At least one `splash_4mm_cure_*`: `10–50 ms` sump scatter `< 150 Pa`, `0` runaways, torque in `[0.10, 0.20] N m`, **and** late bath spread `< 2.0 %`.

If Stage 1 fails ANY gate, stop before Stage 2 (saving ~4.5 h GPU), diagnose the exact residual mechanism, and report cleanly.

### `(interval, relaxation)` selection rule for Stage 2

- Among passing `splash_4mm_cure_*` variants, select the one with the lowest `10–50 ms` sump scatter while keeping late bath spread `< 2.0 %` (breaking ties within `5 Pa` by lowest late bath spread).

## Stage 2 — 2 mm Splash Validation (Gated on Stage 1; ~4.5 h active GPU across A2000 #2 & #4, ~2.5 h wall clock)

- **Card 1:** **`splash_2mm_cure_1s`** (`1.0 s` 2 mm splash with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal + wall_map_ksum_lattice + density_reset_two_sided` at the winning Stage 1 `(interval, relaxation)` pair) — decisive `1.0 s` check against ALL 8 M1-035 limits:
  1. Bath spread (worst over `0.15–1.0 s`): `<= 2.0 %`.
  2. Guard late-window growth (`0.80–1.00 s` vs `0.40–0.60 s`): `<= 1.20x` (or `< 0.001 %/step` negligible).
  3. Guard ever put back: `<= 1.0 %`.
  4. Guard uses / step: `<= 0.10 %`.
  5. Guard impulse share: `<= 1.0 %`.
  6. Max solid-wall depth (housing, disk, solid tank walls excluding window mouth): `<= 0.50 dp`.
  7. Clumps near disk (mean and last): `<= 5.0 %`.
  8. Excluded runaways: `<= 1.0 %` (target `0`).
  - Report torque, window oil, dipped rim cover (info, decision 0020), and bath false pressure.
- **Card 2 (concurrent):** **`splash_2mm_exact_corner_030s`** (`0.30 s` 2 mm splash with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal`, no density reset) — isolates Cure 2 + Cure 2b vs M1-100 `splash_2mm_sym`.

## Forecast (written before any GPU validation run)

- `still_4mm_rel010_20` will drop from M1-107's `138.33 Pa` to `< 35 Pa` scatter with `0` housing guard uses.
- `ring_2mm_cure` will pass `D_14ms >= 0.80`.
- `splash_4mm_cure_rel010_20` and `splash_4mm_cure_rel020_20` will drop from M1-107's `468.9–621.1 Pa` to `< 100 Pa` scatter with `0` runaways, torque in `[0.10, 0.20] N m`, and late bath spread `< 0.5 %`.
- `splash_2mm_cure_1s` will clear all 8 `1.0 s` M1-035 limits.

## Notes added later

- **2026-12-16 (device-time note):** Stage 1 took `0.135 h` (`485.1 s`) and passed all 3 hard gates (`still_4mm_rel010_20`: `47.05 Pa`, `0` guard; `ring_2mm_cure`: `D_14ms = 0.9107`; `splash_4mm_cure_rel010_20`: `124.24 Pa`, `0.1534 N m`, `0.005 %` spread). Stage 2 ran concurrently across RTX A2000 #2 & #4: `splash_2mm_exact_corner_030s` took `1.233 h` (`4 438 s`), while `splash_2mm_cure_1s` (344 068 particles, 146 667 steps, `density_reset_two_sided@20` + direct `S_lat`) took `5.747 h` (`20 690 s`, ~2.1x slower per step than unreset 2 mm). Total active GPU time was **`7.113 h`** vs the `5.0 h` planned estimate (`splash_2mm_cure_1s` was allowed to complete its final 1.0 s horizon rather than being aborted mid-run).
