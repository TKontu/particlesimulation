# M1-107: rules, fixed before any GPU validation run

LLM-built (R26/A37 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one. Main path (clear the final 1.0 s [M1-035](../../../backlog/items/M1-035.md) blocker by eliminating the `0.5 dp` trilinear interpolation convexity error on `S_lat` algebraically isolated in [M1-106](../M1-106/NOTES.md)).

## Questions

1. **Direct GPU evaluation of wall-fixed `S_lat(p)` in `ps_wall_map_sums` (when `use_lat != 0`, behind existing opt-in `wcsph.wall_map_ksum_lattice: true`, default `false`):** Does replacing the trilinear `w.s_lat` read with direct GPU evaluation of the fixed half-integer lattice sum `S_lat(p)` (using `map.anchor`, `h`, `alpha`, and `map_distance_only(q) < 0.0`, on density-reset steps only) eliminate 100 % of the `+115.4 kPa` `0.5 dp` trilinear convexity error (`still_4mm_direct_lat_20`: `642.2 Pa -> < 100 Pa` with `0` housing guard uses; `splash_4mm_cure_*`: `616.9–1 049.4 Pa -> < 150 Pa`, `0` runaways, torque in `[0.10, 0.20] N m`, late bath spread `< 2.0 %`) while keeping 2 mm ring `D_14ms >= 0.80`?
2. **Combined 1.0 s 2 mm splash (`splash_2mm_cure_1s`):** Does the complete cure stack (`exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal + wall_map_ksum_lattice + density_reset_two_sided`) clear **all** 1.0 s M1-035 acceptance limits simultaneously?
3. **Cure 2 + Cure 2b isolation (`splash_2mm_exact_corner_030s`):** How do `shift_wall_tangent_exact_normal + wall_map_corner_exact_normal` (without density reset) compare against M1-100 `splash_2mm_sym` over `0.30 s`?

## Known when this was written (not blind)

- **M1-101 (PR #229, merged `dc65489`):** `splash_2mm_sym_1s` reached `1.0 s` cleanly (`0` runaways, `0.174 dp` solid walls, `0.1162 N m` torque, `62.65 mL` window oil, `-7.5 / 45.6 Pa` bath false pressure), missing only bath spread (`3.01 % > 2.0 %`) and late-window guard growth (`1.294x > 1.2x`, `ever_put_back = 0.989 %`).
- **M1-106 (PR #241, merged `2fc32f0`):** Proved Cure 2 + Cure 2b (`shift_wall_tangent_exact_normal + wall_map_corner_exact_normal`) passes decisively (`replay_high_095s_corner`: `-93.52 %` tank guard uses `15 342 -> 994`, `10` particles, `0.00 %` shift; `jet_guard_corner`: bit-identical `1.0151 +- 0.0013`; `ring_2mm_cure`: `D_14ms = 1.1185`), while wall-fixed `S_lat` cut `still_4mm` scatter 4.2x (`2 666.8 -> 642.2 Pa`) and eliminated housing guard uses (`72 627 -> 0`), isolating `WallMap`'s `0.5 dp` trilinear interpolation convexity error (`+0.01304` = `+115.4 kPa` at `d = 0.75 dp`) as the sole remaining Stage 1 mechanism.

## Premises, checked before any GPU validation run

1. **Gate 0 (code & tests):** `wall_map_ksum_lattice` stays default `false`, omitted from JSON when `false`, with zero change to `use_lat == 0`, `ps_wall_map_rates`, `ps_particle_shift_map`, or `wall_map_corner_exact_normal`. `cargo test --workspace`, `cargo deny --locked check licenses`, and `cargo test --workspace --features gpu` (on leased RTX A2000, both `f64` and `f32`) all pass, including direct GPU `S_lat` matching host `wall_lattice_sum` to `<= 1e-5` on flat walls, 2-wall edges, 3-wall corners, AND curved cylinders (`Cylinder` / `OutsideCylinder`) at both on-node (`0.5, 1.5 dp`) and off-node (`0.35, 0.60, 0.65, 0.75, 1.25 dp`) distances. No code edits under `crates/` or `kernels/` after the Gate 0 GPU suite passes.
2. **GPU parallelism & device-time cap (operator ruling `gpu-parallelism` & decision 0019):**
   - Lease RTX A2000 cards #2 and #4 only (`gq run -c gpu.a2000 ...`; GPU 3 is paused and never used).
   - Strictly 1 simulation per A2000 card, running Stage 1 cards concurrently and (if gated pass) Stage 2 cards concurrently, pre-queueing follow-up `gq` runs upfront.
   - Hard device-time cap: **`5.0 h`** total across both cards (~2.6 h wall clock).
   - Raw outputs live in `/work/particlesimulation/.agent-runs/R26/M1-107-out`; every raw file's SHA-256 is recorded in `validation/runs/M1-107/raw_sha256.txt`.

## Stage 1 — Fast Parallel Sanity (~0.10 h total device time / ~6 min wall clock across A2000 #2 & #4)

`jet_guard_corner` (`1.0151 +- 0.0013`) and `replay_high_095s_corner` (`-93.52 %`, `994` events) already passed in M1-106 and do not use `wall_map_ksum_lattice`.

- **Card 1:**
  1. `still_4mm_direct_lat_20`: 0.05 s housing-only still box at `c0 = 100 m/s` with `exact_wall_map + wall_map_guard + wall_map_ksum_lattice + density_reset_two_sided@20`.
  2. `ring_2mm_cure`: 2 mm turning ring with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal + wall_map_ksum_lattice + density_reset_two_sided@20`.
- **Card 2 (concurrent):**
  1. `splash_4mm_cure_20`: 0.15 s 4 mm splash with all cures + `density_reset_two_sided@20`.
  2. `splash_4mm_cure_50`: same at `interval = 50`.

### Hard Stage 1 -> Stage 2 Gate

Proceed to Stage 2 **ONLY** if **all three** gates pass:
1. `still_4mm_direct_lat_20`: `10–50 ms` sump scatter `< 100 Pa` **and** `0` housing guard uses.
2. `ring_2mm_cure`: `D_14ms >= 0.80`.
3. At least one `splash_4mm_cure_*`: `10–50 ms` sump scatter `< 150 Pa`, `0` runaways, torque in `[0.10, 0.20] N m`, **and** late bath spread `< 2.0 %`.

If Stage 1 fails ANY gate, stop before Stage 2 (saving ~4.5 h GPU), diagnose the exact residual mechanism, and report cleanly.

### Interval selection rule for Stage 2

- Use `@20` if both `splash_4mm_cure_20` and `splash_4mm_cure_50` pass cleanly; use `@50` if `@50` has significantly lower early sump scatter while keeping bath spread `< 2.0 %` (or if only `@50` passes).

## Stage 2 — 2 mm Splash Validation (Gated on Stage 1; ~4.5 h total across A2000 #2 & #4)

- **Card 1:** **`splash_2mm_cure_1s`** (`1.0 s` 2 mm splash with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal + wall_map_ksum_lattice + density_reset_two_sided` at the winning Stage 1 interval) — decisive `1.0 s` check against ALL M1-035 limits:
  - Excluded runaways: `0` (hard limit `<= 1 %`).
  - Max solid-wall depth: `<= 0.50 dp` (housing, disk, solid tank walls; report exact value).
  - Bath spread (worst and last over `0.15–1.0 s`): `<= 2.0 %`.
  - Guard backstop (all 4 limits): `<= 0.10 %/step`, `ever_put_back <= 1.0 %`, impulse `<= 1.0 %`, late-window growth (`0.80–1.00 s` vs `0.40–0.60 s`) `<= 1.20x`.
  - Clumps: `<= 5.0 %`.
  - Report torque, window oil, dipped rim cover (info, decision 0020), and bath false pressure.
- **Card 2 (concurrent):** **`splash_2mm_exact_corner_030s`** (`0.30 s` 2 mm splash with `exact_wall_map + wall_map_guard + shift_wall_tangent_exact_normal + wall_map_corner_exact_normal`, no density reset) — isolates Cure 2 + Cure 2b vs M1-100 `splash_2mm_sym`.

## Forecast (written before any GPU validation run)

- `still_4mm_direct_lat_20` will drop from M1-106's `642.2 Pa` to `< 30 Pa` scatter with `0` housing guard uses.
- `ring_2mm_cure` will pass `D_14ms >= 0.80`.
- `splash_4mm_cure_20` and `splash_4mm_cure_50` will drop from M1-106's `616.9 / 1 049.4 Pa` to `< 150 Pa` scatter with `0` runaways, torque in `[0.10, 0.20] N m`, and late bath spread `< 2.0 %`.
- `splash_2mm_cure_1s` will clear all 1.0 s M1-035 limits.

## Notes added later

(none)
