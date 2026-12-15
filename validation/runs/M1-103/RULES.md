# M1-103: rules, fixed before any GPU validation run

LLM-built (R26/A33 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one. Main path (clear both remaining 1.0 s [M1-035](../../../backlog/items/M1-035.md) blockers from [M1-101](../M1-101/NOTES.md) using the two micron-level cures diagnosed in [M1-102](../M1-102/NOTES.md)).

## Questions

1. **Cure 1 (`wcsph.wall_map_ksum_lattice: true`, default `false`):** Does replacing the continuous wall-map integral `w.s` with the discrete-lattice-consistent wall kernel sum `S_lat` in `ksum` / `density_reset` (while keeping continuous `w.s` untouched in `ps_wall_map_rates` and `ps_particle_shift_map` `Gamma`) eliminate the `+131..241 kPa` step-0 reset shock on `exact_wall_map` and unblock `density_reset_two_sided` to hold 1.0 s 2 mm bath spread `<= 2.0 %` without sump shock or rim runaway?
2. **Cure 2 (`wcsph.shift_wall_tangent_exact_normal: true`, default `false`):** Does projecting raw particle shifting (`wall_mode = 0` in `ps_particle_shift_map`) per body against each `WallMap`'s exact unit distance gradient `n = R * grad d_map / |grad d_map|` (`d_map < 2h / dp`, `|grad d_map| > 1e-12`) eliminate the 45°-tilted `w.g` corner-shifting leak at `collector_tank`'s four sharp 90° vertical edges, curing the 5.8x late-window guard growth (`1.294x -> <= 1.2x`) while preserving flat-plate jet wall force (`1.00 +- 0.05`), 2 mm ring `D >= 0.80`, and 2 mm splash torque/rim behaviour?
3. **Combined 1.0 s 2 mm splash (`splash_2mm_cure_1s`):** Do Cure 1 + Cure 2 + `density_reset_two_sided` clear **all** 1.0 s M1-035 acceptance limits simultaneously?

## Known when this was written (not blind)

- **M1-101 (PR #229, merged `dc65489`):** `splash_2mm_sym_1s` reached `1.0 s` cleanly (`0` runaways, `0.174 dp` solid walls, `0.1162 N m` torque, `62.65 mL` window oil, `-7.5 / 45.6 Pa` bath false pressure), missing only bath spread (`3.01 % > 2.0 %`, crossing `2 %` at `0.67 s`) and late-window guard growth (`1.294x > 1.2x`, `ever_put_back = 0.989 %`).
- **M1-102 (PR #231, merged `e81c45b`):** Proved (1) `exact_wall_map` rest-lattice `ksum` mismatch (`1.014802` at `0.5 dp` = `+131.0 kPa`, `1.009049` at `1.5 dp` = `+80.1 kPa`, `1.027184` at 3-wall corners = `+240.6 kPa`; housing-only `still_4mm_map_two_sided_20` detonates to `+841 / 3 646 Pa` and `7 654` guard uses), and (2) `100.0 %` of `collector_tank` guard events (`15 342 / 15 342` at `0.950 s`) occur at the four 90° vertical box edges, driven `74.4 %` by tilted-`w.g` inward shifting.

## Premises, checked before any GPU validation run

1. **Gate 0 (code & tests):** Both new opt-in flags default `false`, are omitted from JSON when `false`, pass host unit tests (`cargo test --workspace`), licence gate (`cargo deny --locked check licenses`), and full GPU test suite (`cargo test --workspace --features gpu` on leased RTX A2000, both `f64` and `f32`). No code edits under `crates/` or `kernels/` after the final GPU test suite pass.
2. **GPU parallelism & device-time cap (operator ruling `gpu-parallelism` & decision 0019):**
   - Lease RTX A2000 cards #2 and #4 only (`gq run -c gpu.a2000 ...`; GPU 3 is paused and never used).
   - Strictly 1 simulation per A2000 card, running Stage 1 cards concurrently and (if gated pass) Stage 2 cards concurrently, pre-queueing follow-up `gq` runs upfront.
   - Hard device-time cap: **`5.5 h`** total across both cards (~3.0 h wall clock).
   - Raw outputs live in `/work/particlesimulation/.agent-runs/R26/M1-103-out`; every raw file's SHA-256 is recorded in `validation/runs/M1-103/raw_sha256.txt`.

## Stage 1 — Fast Parallel Sanity & Isolation (~0.5 h total device time across A2000 #2 & #4)

- **Card 1:**
  1. `still_4mm_lat_two_sided_20`: 0.05 s M1-102 housing-only still box at `c0 = 100 m/s` with `exact_wall_map + wall_map_guard + wall_map_ksum_lattice + density_reset_two_sided@20` (compare vs M1-102 `+841 / 3 646 Pa`, `7 654` guard uses).
  2. `jet_guard_exact`: 0.96 s M1-100 flat-plate jet with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal`.
  3. `ring_2mm_cure`: 2 mm turning ring with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_ksum_lattice + density_reset_two_sided@20`.
- **Card 2 (concurrent):**
  1. `replay_high_095s_exact`: 10 ms (`1 470` steps, first `200` detail steps) 2 mm replay from `/work/particlesimulation-data/validation/runs/M1-101/splash_2mm_sym_1s/full.state_0000139346.bin` with `shift_wall_tangent_exact_normal: true`.
  2. `splash_4mm_cure_20`: 0.15 s 4 mm splash with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_ksum_lattice + density_reset_two_sided@20`.
  3. `splash_4mm_cure_50`: same at `interval = 50`.

### Hard Stage 1 -> Stage 2 Gate

Proceed to Stage 2 **ONLY** if **all five** gates pass:
1. `still_4mm_lat_two_sided_20`: `10–50 ms` sump scatter `< 100 Pa` **and** `0` housing guard uses.
2. `jet_guard_exact`: wall force in `1.00 +- 0.05` **and** clumps `<= 5 %`.
3. `ring_2mm_cure`: `D >= 0.80`.
4. `replay_high_095s_exact`: `collector_tank` guard uses cut by `>= 70 %` vs M1-102's `15 342` (i.e. `<= 4 600`).
5. At least one `splash_4mm_cure_*`: `10–50 ms` sump scatter `< 150 Pa`, `0` runaways, torque in `[0.10, 0.20] N m`, **and** late bath spread `< 2.0 %`.

If Stage 1 fails any gate, stop before Stage 2 and report the exact failure mode.

### Interval selection rule for Stage 2

- Use `@20` if both `splash_4mm_cure_20` and `splash_4mm_cure_50` pass cleanly; use `@50` if `@50` has significantly lower early sump scatter while keeping bath spread `< 2.0 %` (or if only `@50` passes).

## Stage 2 — 2 mm Splash Validation (Gated on Stage 1; ~4.5 h total across A2000 #2 & #4)

- **Card 1:** **`splash_2mm_cure_1s`** (`1.0 s` 2 mm splash with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_ksum_lattice + density_reset_two_sided` at the winning Stage 1 interval).
  - **M1-035 acceptance limits checked:**
    - Excluded runaways: `0` (hard limit `<= 1 %`).
    - Max solid-wall depth: `<= 0.30 dp` (housing, disk, solid tank walls).
    - Bath spread (worst and last over `0.15–1.0 s`): `<= 2.0 %`.
    - Guard backstop (all 4 limits): `<= 0.1 %/step`, `ever_put_back <= 1.0 %`, impulse `<= 1.0 %`, late-window growth (`0.80–1.00 s` vs `0.40–0.60 s`) `<= 1.2x`.
    - Clumps: `<= 5.0 %`.
    - Report torque, window oil, dipped rim cover (info, decision 0020), and bath false pressure.
- **Card 2 (concurrent):** **`splash_2mm_exact_only_030s`** (`0.30 s` 2 mm splash with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal` only, no density reset) — isolates Cure 2 vs M1-100 `splash_2mm_sym`.

## Forecast (written before any GPU validation run)

- `still_4mm_lat_two_sided_20` will drop from `+841 / 3 646 Pa` (`7 654` guard uses) to `< 10 Pa` scatter and `0` guard uses.
- `replay_high_095s_exact` will cut `collector_tank` guard uses by `> 75 %` (eliminating the `74.4 %` tilted-`w.g` corner-shifting leak).
- `splash_2mm_cure_1s` will hold bath spread `< 2.0 %` across `0.15–1.0 s` and late-window guard growth `<= 1.2x`, clearing all M1-035 limits.

## Notes added later

(none)
