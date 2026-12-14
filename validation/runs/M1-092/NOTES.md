# M1-092: the jet with the wall map and no shifting at walls

LLM-built (R26/A21 executor), not expert-reviewed. Rules: [RULES.md](RULES.md), committed before the full runs (`53572dc`). Solver unchanged from M1-087 (`cfd6e7f`); one run per setting on an RTX A2000, nothing tuned.

## Answer

**The jet does not pass with `no_shift_at_walls`, with or without the guard.** Turning shifting off within 2h of the wall makes both the leak behind the plate and the particle order near it much worse:

- **Without the guard:** up to **1606 particles** behind the plate at once (M1-087: 550; limit 4 -> **not kept**), up to **0.86 spacings** deep (M1-087: 0.55). **18.0 %** of the liquid within two spacings of the plate is clumped (M1-087: 0.007 %; limit 5 % -> **not kept**).
- **With the guard:** 0 behind the plate (by construction), but **17.7 %** clumped (limit 5 % -> **not kept**), and the guard is **not a backstop** (2 of 4 limits missed): uses per step drop 6.7x to **0.014 %** (limit 0.1 %, met), impulse is **0.048 %** (limit 1 %, met), **but** **2.53 %** of the liquid is ever put back (2933 particles, 4.3x M1-087's 689; limit 1 % -> **missed**) and the last 0.1 s is **2.13 times** the whole-run share (0.030 % vs 0.014 %; limit 1.2x -> **missed**).
- **One thing improved:** the wall gap in the standard 0.15 to 0.30 s window drops from `0.029 +- 0.005` (cannot be told) to **`0.0099 +- 0.0012` (kept)**. Pressure layer (`-0.017 +- 0.003`) and force (`1.022 +- 0.001`) stay kept.
- **Ring at 2 mm:** passes (`D = 0.909`, limit 0.75 to 1.25; no oil in a wall, closest stays 0.37 spacings in front). **Still water:** skipped (no shifting in that case; the case check refuses `no_shift_at_walls` there).

By the outcome table in [RULES.md](RULES.md): **not passed; shifting is not the only cause.** Even at a stationary plate with suction cut off, turning shifting off at the wall causes severe clumping (18 %; M1-072 had 38 % at the moving disk in suction). This is not a go for the splash case.

| check | limit | map (M1-087) | map & guard (M1-087) | map, no shift | map & guard, no shift |
| --- | --- | --- | --- | --- | --- |
| jet, behind plate at once | <= 4 | 550 (not kept) | 0 (kept) | **1606 (not kept)** | 0 (kept) |
| jet, wall gap (0.15-0.30 s) | < 0.0265 | 0.029 +- 0.005 (cannot be told) | 0.029 +- 0.005 (cannot be told) | **0.0099 +- 0.0012 (kept)** | **0.0099 +- 0.0012 (kept)** |
| jet, pressure layer | < 0.065 | 0.024 +- 0.013 (kept) | 0.023 +- 0.015 (kept) | -0.017 +- 0.003 (kept) | -0.017 +- 0.003 (kept) |
| jet, force on plate | 1 +- 0.05 | 1.029 +- 0.003 (kept) | 1.029 +- 0.003 (kept) | 1.022 +- 0.001 (kept) | 1.022 +- 0.001 (kept) |
| jet, clumps at plate | < 5 % | 0.007 % (kept) | 0.0 % (kept) | **18.0 % (not kept)** | **17.7 % (not kept)** |
| guard, uses / step | <= 0.1 % | - | 0.095 % (met) | - | 0.014 % (met) |
| guard, ever put back | <= 1 % | - | 0.59 % (689, met) | - | **2.53 % (2933, missed)** |
| guard, impulse / jet | <= 1 % | - | 0.005 % (met) | - | 0.048 % (met) |
| guard, growth (last 0.1 s / whole) | <= 1.2x | - | 2.06x (0.195 %, missed) | - | **2.13x (0.030 %, missed)** |
| ring 2 mm, drag D (14 ms) | 0.75-1.25 | 0.883 (kept) | 0.883 (kept) | 0.909 (kept) | - |
| ring 2 mm, oil in wall | <= 0.5 dp | none (-0.24 dp, kept) | none (-0.24 dp, kept) | none (-0.37 dp, kept) | - |

![Particles behind the plate without the guard, share of liquid the guard acts on per step, and clumped liquid at the plate, for M1-087 and M1-092](checks.png)

seen: [summary.json](summary.json), [records/](records), [histories/](histories).

## What happened in the film

- **Clumping is in the zero-pressure film, not at the stagnation zone.** Within 0.1 m of the jet axis (where pressure is high) clumps are only **0.036 %**. Across the whole plate within two spacings, **18.0 %** (17.7 % with guard) have another liquid particle closer than half a spacing, and the median nearest-neighbour distance drops from 1.00 to 0.74 spacings (10th percentile from 0.92 to 0.41).
- **Disorder feeds velocity-driven entry into the plate.** Without shifting at the wall, 100 % of the net motion behind the plate is accounted for by velocity (`way_into_the_plate_by_velocity = 1.001`; M1-087 was 0.744). Particles cross closer to the jet axis (median 1.76 m from axis vs 3.22 m in M1-087, 10th percentile 0.73 m vs 3.00 m) and at lower speed (median 2.51 vs 3.57 m/s); 75 % are at or below rest density.
- **The guard acts far fewer times per particle, but on four times as many particles.** Total uses fall from 3.09 million (110/step, max 20 670 on one particle) to 459 127 (16.3/step, max 944), confirming that shifting had been repeatedly pushing the same particles back into the plate. Yet 2933 distinct particles hit the guard instead of 689, and the per-step rate still grows linearly with the growing film (2.13x in the last 0.1 s, virtually the same ratio as M1-087's 2.06x).
- **The wall gap was caused by shifting at the plate.** Removing shifting at the plate cut the wall gap in thirds (0.029 to 0.0099) and shrank its half-range fourfold (0.0047 to 0.0012).

## What would settle the M1-087 wall gap

Limit (0.0265) and window (0.15 to 0.30 s) are not changed. In the stored M1-087 runs, the first 50 ms block (0.15 to 0.20 s) is `0.0348`, while the remaining 15 blocks from 0.20 to 0.95 s sit steadily around **`0.0252 +- 0.0017`** half-range (std `0.00091`, range `0.0234` to `0.0268`; with guard `0.0255 +- 0.0015`, std `0.00091`).

- A longer run cannot settle a fixed 0.15 to 0.30 s window that already ends at 0.30 s.
- Because the 0.15 to 0.20 s transient sits 0.009 above the steady level, settling the M1-087 wall gap requires **starting the reading at 0.20 s or later**. Under the M1-055 three-block half-range rule, 0.20 to 0.35 s still straddles 0.0265 (`0.0263 +- 0.0007`), whereas a later three-block window (e.g. 0.35 to 0.50 s: `0.0254 +- 0.0004`) or a standard-error reading over 6 to 10 blocks from 0.20 s (run to 0.50-0.70 s, SE ~ 0.0003-0.0004) would settle it below 0.0265.
- With shifting suppressed into the plate (as here), the gap drops to `0.0099 +- 0.0012` and passes the existing 0.15 to 0.30 s window cleanly without changing the reading.

## Forecast vs actual

- **Wrong on the leak count and the guard's ever-put-back:** I expected fewer particles behind the plate (50 to 400, below 550); there were 1606 (almost 3x M1-087). I expected fewer uses per step and continued growth for the guard (right: 0.014 % and 2.13x), and that it would miss (right), though I did not expect 2.53 % ever put back.
- **Wrong on clumps:** I expected 1 to 10 %; it was 18 %, well above the 5 % limit.
- **Right on the ring** (`D = 0.909`, forecast 0.80 to 0.95, no oil in a wall), and on force (`1.022`); the wall gap improved much more than expected (by 0.019 instead of <= 0.005).

## Premises and tests

All three premises held before the runs (details in [RULES.md](RULES.md)):

1. `Solver::launch_shift` (`crates/particlesimulation/src/wcsph.rs:2031`) samples the map after drift; the shifting kernel (`kernels/wcsph.cu:615`) zeroes the shift where the map's `S > 0`. Two device tests added in `crates/particlesimulation/tests/no_shift_at_walls.rs` (`gpu_with_the_map_no_shift_within_two_h_and_the_rest_as_before`, `gpu_with_the_map_a_step_moves_oil_at_walls_as_without_shifting`) verify in `f64` and `f32` that oil within 2h of a map wall gets zero shift and all other oil keeps its exact shift. No solver code under `crates/*/src` or `kernels/` was changed.
2. `wall_map::check_settings` and `validate_run_controls` accept `exact_wall_map` with `no_shift_at_walls` (and with `wall_map_guard`).
3. Built from this branch, `jet_on_map` reproduced the stored M1-087 run byte for byte through 0.07 s (8 states and 2200 steps of gauges).

## Recommendation for the next step on walls (LLM-built; the planner decides)

**Do not go on with `no_shift_at_walls`. Instead, test normal-projected shifting near walls: keep the tangential shift along the wall and remove only the component pointing into the wall** (no unread literature source is cited here).

- **Why:** keeping tangential shifting in M1-087 kept clumps at 0.007 % and kept distinct particles reaching the plate 4x lower (689 vs 2933). Removing the wall-normal shift in M1-092 cut guard uses per step by 6.7x (0.095 % to 0.014 %) and cured the wall gap (0.029 to 0.0099). The exact-wall map already stores the wall normal (`G / |G|`) at every node within 2h, so projecting out the inward normal component of the shift needs no new map field.
- **What remains open:** because velocity-driven drift in the zero-pressure film still pushed particles into the plate even with shifting off, normal-projected shifting alone may not close the leak without the guard. Test it on the jet without and with the guard under the same limits (including clumps, ever-put-back, and growth) before any splash run.

## Cost and limits

- **Device time:** 2.36 h on RTX A2000 (1.06 h jet without guard, 1.29 h jet with guard, 0.02 h ring; plus ~4 min for premise checks). Peak device memory 438 MB for each jet (unchanged from M1-087).
- **Limits:** one run per setting, no spread known; nothing compared with a measurement; the ring ran at `cfd6e7f` with uncommitted test/case files (`-dirty` in its record), identical solver code to M1-087.

## Raw data and repeat

Raw outputs above 100 kB stay outside git; every file with its SHA-256 is listed in [raw_sha256.txt](raw_sha256.txt). See [RAW_OUTPUTS.md](../../RAW_OUTPUTS.md).

```sh
python3 make_cases.py                                       # cases/
# watch binary from M1-087/make_tools.py; run under a gq lease on RTX A2000:
gq run -c gpu.a2000#4:2GB -e 1h15m -- ./on_gpu.sh ./run_jobs.sh <bin dir> <runs dir> watch:jet_map_noshift
gq run -c gpu.a2000#2:2GB -e 1h15m -- ./on_gpu.sh ./run_jobs.sh <bin dir> <runs dir> watch:jet_guard_noshift
gq run -c gpu.a2000#4:2GB -e 5m    -- ./on_gpu.sh ./run_jobs.sh <bin dir> <runs dir> run:ring_2mm_noshift
python3 analyse.py <runs dir> <M1-087 runs dir> <M1-047 walldens dir>
```

Running `analyse.py` twice gave byte-identical outputs (`summary.json`, `checks.png`, `raw_sha256.txt`, `records/*`, `histories/*`).
