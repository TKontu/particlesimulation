# M1-094: normal-projected shifting at exact-wall maps

LLM-built (R26/A24 executor), not expert-reviewed. Rules: [RULES.md](RULES.md), committed before the full runs (`cb848c0`). Runs at revision `cb848c0` on RTX A2000 cards, one per setting, nothing tuned.

## Answer

**The jet does not pass with `shift_tangent_at_walls`, with or without the guard.** Keeping tangential shifting and removing only the inward wall-normal component keeps the film almost completely free of clumps (`0.001 %`), cures the wall gap (`0.0229 +- 0.0014`, kept), and cuts guard uses per step 18.7x (`0.0051 %`), **but**:

- **Wall force on the plate newly misses its limit:** **`1.069 +- 0.002`** (M1-087: `1.029 +- 0.003`; M1-092: `1.022 +- 0.001`; limit `1 +- 0.05` -> **not kept**). Blocking inward normal shifting while keeping outward normal shifting acts as a one-sided outward ratchet near the plate and raises the measured wall force by +4 %.
- **Without the guard:** up to **745 particles** behind the plate at once (744 at end, deepest `0.62` spacings; M1-087: 550; M1-092: 1606; limit 4 -> **not kept**). Clumps stay near zero (`0.00095 %`, limit 5 % -> **kept**).
- **With the guard:** 0 behind the plate (by construction) and `0.00093 %` clumps (kept), **but the guard is not a backstop** (2 of 4 limits missed): uses per step drop 18.7x to **`0.0051 %`** (165 552 total uses, 5.9/step; limit 0.1 % -> **met**) and impulse is **`0.0096 %`** (limit 1 % -> **met**), **but** **`1.005 %`** of the liquid is ever put back (1166 distinct particles, vs 689 in M1-087 and 2933 in M1-092; limit 1 % -> **missed**) and the last 0.1 s is **`2.26 times`** the whole-run share (`0.0114 %` vs `0.0051 %`; limit 1.2x -> **missed**).
- **Ring at 2 mm:** passes (`D = 0.858`, limit 0.75 to 1.25; no oil in a wall, closest stays `0.315` spacings in front).
- **Still water:** skipped (no shifting in that case; the case check refuses `shift_tangent_at_walls` there).

By the outcome table in [RULES.md](RULES.md), **two failure rows are triggered**: **the option harms the flow at the plate; not a pass** (wall force newly missed), and **not passed; inward shifting is not the only cause** (745 particles still cross behind the plate and the guard misses ever-put-back and growth).

| check | limit | map (M1-087) | map & guard (M1-087) | map, no shift (M1-092) | map & guard, no shift (M1-092) | map, tangent shift | map & guard, tangent shift |
| --- | --- | --- | --- | --- | --- | --- | --- |
| jet, behind plate at once | <= 4 | 550 (not kept) | 0 (kept) | 1606 (not kept) | 0 (kept) | **745 (not kept)** | 0 (kept) |
| jet, wall gap (0.15-0.30 s) | < 0.0265 | 0.029 +- 0.005 (cannot be told) | 0.029 +- 0.005 (cannot be told) | 0.0099 +- 0.0012 (kept) | 0.0099 +- 0.0012 (kept) | **0.0229 +- 0.0014 (kept)** | **0.0229 +- 0.0014 (kept)** |
| jet, pressure layer | < 0.065 | 0.024 +- 0.013 (kept) | 0.023 +- 0.015 (kept) | -0.017 +- 0.003 (kept) | -0.017 +- 0.003 (kept) | 0.015 +- 0.007 (kept) | 0.015 +- 0.007 (kept) |
| jet, force on plate | 1 +- 0.05 | 1.029 +- 0.003 (kept) | 1.029 +- 0.003 (kept) | 1.022 +- 0.001 (kept) | 1.022 +- 0.001 (kept) | **1.069 +- 0.002 (not kept)** | **1.069 +- 0.002 (not kept)** |
| jet, clumps at plate | < 5 % | 0.007 % (kept) | 0.0 % (kept) | 18.0 % (not kept) | 17.7 % (not kept) | **0.001 % (kept)** | **0.001 % (kept)** |
| guard, uses / step | <= 0.1 % | - | 0.095 % (met) | - | 0.014 % (met) | - | **0.0051 % (met)** |
| guard, ever put back | <= 1 % | - | 0.59 % (689, met) | - | 2.53 % (2933, missed) | - | **1.005 % (1166, missed)** |
| guard, impulse / jet | <= 1 % | - | 0.005 % (met) | - | 0.048 % (met) | - | **0.0096 % (met)** |
| guard, growth (last 0.1 s / whole) | <= 1.2x | - | 2.06x (0.195 %, missed) | - | 2.13x (0.030 %, missed) | - | **2.26x (0.0114 %, missed)** |
| ring 2 mm, drag D (14 ms) | 0.75-1.25 | 0.883 (kept) | 0.883 (kept) | 0.909 (kept) | - | **0.858 (kept)** | - |
| ring 2 mm, oil in wall | <= 0.5 dp | none (-0.24 dp, kept) | none (-0.24 dp, kept) | none (-0.37 dp, kept) | - | **none (-0.31 dp, kept)** | - |

![Particles behind the plate without the guard, share of liquid the guard acts on per step, and clumped liquid at the plate, for M1-087 and M1-094](checks.png)

seen: [summary.json](summary.json), [records/](records), [histories/](histories).

## What happened at the plate

- **Tangential shifting keeps the film ordered.** Across all 87 states from 0.10 s, only `0.00095 %` (`0.00093 %` with guard) of liquid within two spacings of the plate has a neighbour closer than half a spacing (median nearest neighbour `0.974` spacings, 10th percentile `0.881`, zero clumps within 0.1 m of the jet axis). This confirms that tangential shifting alone is sufficient to prevent the 18 % clumping seen in M1-092.
- **One-sided normal clipping shifts the stagnation-zone wall force.** Removing inward normal shifts while keeping outward normal shifts pushes particles slightly away from the plate in the high-pressure stagnation zone without a balancing inward shift. The wall gap drops from `0.029 +- 0.005` to `0.0229 +- 0.0014` (kept; steady blocks from 0.20 s average `0.0211 +- 0.0016`), but the wall force rises from `1.029` to `1.069 +- 0.002`, crossing the `1.05` upper limit.
- **Velocity-driven entry in the outer film still dominates after 0.4 s.** Without the guard, zero particles cross the plate through 0.16 s (M1-087 already had ~55), and the count stays below M1-087 through 0.42 s. After that, velocity-driven drift in the growing zero-pressure film overtakes M1-087 and reaches 745 particles at 0.96 s (median 2.35 m from the jet axis, median speed 2.61 m/s, 66 % at or below rest density). With the guard, total uses drop 18.7x (165 552 vs 3.09 million in M1-087; max 823 on one particle vs 20 670), showing that repeated shifting-induced re-entry is largely gone, yet 1166 distinct particles (`1.005 %`) still reach the plate and the per-step rate still grows linearly with film area (`2.26x`).

## Forecast vs actual

- **Right on clumps** (`0.001 %`, forecast `< 0.5 %`), **wall gap** (`0.0229 +- 0.0014`, forecast `0.010 to 0.022`, kept), **guard uses per step** (`0.0051 %`, forecast `0.005 to 0.03 %`), **guard growth** (`2.26x`, forecast likely > 1.2x), and **ring** (`D = 0.858`, forecast `0.85 to 0.95`, no oil in a wall).
- **Wrong on wall force:** I expected force to stay kept near `1.029`; it rose to `1.069 +- 0.002` and missed `1 +- 0.05`.
- **Wrong on leak count without guard and guard ever-put-back:** I expected fewer than 550 particles behind the plate (20 to 300) and ever-put-back below 1 % (0.1 to 0.6 %); there were 745 behind the plate and `1.005 %` (1166) ever put back.

## Premises and tests

Both premises held before the runs (details in [RULES.md](RULES.md)):

1. In `crates/particlesimulation/src/wall_map.rs` (`integrate`), `kernels/wall_map.cu` (`map_read`, `ps_wall_map_sums`), and `kernels/wcsph.cu` (`particle_shift_impl<true>`), `G = grad S` points into the wall and `n = -G / |G|` points from wall into fluid. Where `S > 0` and `|G| > 1e-12 / h`, `shift_tangent_at_walls` removes `dot(delta_r, n) * n` only when `dot(delta_r, n) < 0` (after free-surface projection and before the `max_shift` cap).
2. `shift_tangent_at_walls` defaults to `false`, is omitted from serialized records when `false`, and leaves the `wall_mode == 0` kernel path unchanged bit-for-bit. Validation (`validate_run_controls`, `wall_map::check_settings`) requires `particle_shifting > 0` and `exact_wall_map: true`, and refuses `shift_tangent_at_walls` with `no_shift_at_walls` or without shifting (still water). Host and GPU device tests in `crates/particlesimulation/tests/shift_tangent_at_walls.rs` verify all of these in `f64` and `f32` at a flat wall, a moving cylinder, and bulk oil beyond 2h.

## Recommendation for the next step on walls (LLM-built; the planner decides)

**Do not adopt `shift_tangent_at_walls` and do not tune shifting at walls further.** Across all three shifting regimes on the exact-wall map (full shift in M1-087, no shift in M1-092, inward-clipped shift in M1-094), velocity-driven drift in the zero-pressure outer film still carries oil behind the smooth plate and causes linear guard-use growth (`2.06x` to `2.26x`) as the film expands.

**Recommended next step:** keep the M1-087 exact-wall map with full shifting and the guard (which preserved wall force `1.029`, clumps `0.0 %`, and ever-put-back `0.59 %`, with the remaining open points being the 0.15-0.20 s wall-gap transient and guard growth on an unbounded expanding film) and **test it on the bounded 2 mm splash case** — or, if the planner requires the unbounded jet to pass without a growing guard first, address the zero-pressure film's inward velocity directly at the wall rather than through shifting.

## Cost and limits

- **Device time:** `1.90 h` on RTX A2000 (`1.00 h` jet without guard, `0.89 h` jet with guard, `0.01 h` ring; plus ~3 min for GPU tests). Peak device memory `438 MB` for each jet (unchanged from M1-087).
- **Limits:** one run per setting, no spread known; nothing compared with a measurement; still water skipped (no shifting).

## Raw data and repeat

Raw outputs above 100 kB stay outside git; every file with its SHA-256 is listed in [raw_sha256.txt](raw_sha256.txt). See [RAW_OUTPUTS.md](../../RAW_OUTPUTS.md).

```sh
python3 make_cases.py                                       # cases/
# watch binary from M1-087/make_tools.py; run under a gq lease on RTX A2000:
gq run -c gpu.a2000#2:2GB -e 1h20m -- ./on_gpu.sh ./run_jobs.sh <bin dir> <runs dir> run:ring_2mm_tangent watch:jet_map_tangent
gq run -c gpu.a2000#4:2GB -e 1h20m -- ./on_gpu.sh ./run_jobs.sh <bin dir> <runs dir> watch:jet_guard_tangent
python3 analyse.py <runs dir> <M1-087 runs dir> <M1-047 or M1-087 reference p.csv dir>
```

Running `analyse.py` twice gave byte-identical outputs (`summary.json`, `checks.png`, `raw_sha256.txt`, `records/*`, `histories/*`).
