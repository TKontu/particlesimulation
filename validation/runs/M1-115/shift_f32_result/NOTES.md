# Particle shift in single precision (M1-115 milestone 2): kept

LLM-built (R26/A78, PR #319 merged at `233ed4a`; card check lane `m1-115-shift-f32`, write-up by the R26 planner), not expert-reviewed. Rules, fixed before any card run: [RULES.md](../shift_f32/RULES.md). Host rounding study: [HOST_STUDY.md](../shift_f32/HOST_STUDY.md). All figures: [summary.json](summary.json), [table.md](table.md), made by [analyse.py](analyse.py). Raw output: data folder, `validation/runs/M1-115/shift_f32/run1`.

One program built from reviewed head `196be302b9d0a71d1b3209dd1d13c72bbb06a35d` on one RTX A2000 12 GB (GPU 2, alone for timed and limit runs; 2026-12-21, `gq` leases `10bc96987b` [54 m GPU tests] and `5e2d7940cb` [34 m timed + limits]). **A:** locked scheme with `wall_map_reach_test` and `--reorder-every 1000`. **B:** the same with `wcsph.shift_single_precision: true`.

## Result: kept (exit 0) — 1.56x–1.57x faster on mixed oil (**2.18 GPU-h/s**, beats Milestone 2's 2.3)

| case | A, million/s | B, million/s | B1/A1, B2/A2 | shift stage A1 -> B1 | limit | word |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| `mixed_2mm` (3.0 s + 400 steps) | 4.102 | **6.425** | **1.560x, 1.573x** | 17.90 s -> **2.46 s** (7.3x) | both >= 1.3x | **kept** |
| `fresh_2mm` | 4.116 | **6.609** | **1.601x, 1.611x** | 45.01 s -> **5.25 s** (8.6x) | mean >= 0.98x | **kept** |
| `splash_4mm` | 3.986 | **6.103** | **1.530x, 1.532x** | 51.24 s -> **6.67 s** (7.7x) | mean >= 0.98x | **kept** |

Million fluid-particle-steps per second; repeats within 1.8 % (A) and 1.0 % (B).

- **Cost of mixed oil (decision 0033):** drops from **3.42** to **2.18 GPU-hours per simulated second** on one RTX A2000 (**5.34x** faster than the 11.65 default baseline; beats Milestone 2's 2.3 GPU-h/s; target <= 1.15 GPU-h/s).
- **GPU tests:** 333 passed, 0 failed, 3 ignored (`125` GPU-named tests passed, exit 0).
- **Tolerances and limits:** every parity tolerance holds (`mixed_2mm` torque 0.11936 vs 0.11936 N m [0.00 %]; `splash_4mm` torque 0.1447 vs 0.1446 N m [-0.07 %], put-back 0.0843 vs 0.0771 % [-0.0072 pp]). Every limit passes on B wherever it passes on A (`rest_4mm` 69.25 Pa, `ring_2mm` D = 0.9075, `blob_flight` centre 0.0657 dp [worst 1.6846 -> 1.2355 dp, reported], `tank_h40` 3/3 orders inside 2 % pressure error with all 16,000 particles inside). Peak device memory unchanged (`1218 MiB` on `mixed_2mm`, `194 MiB` on `splash_4mm`).
- **Where the time goes now (`mixed_2mm` B1, 20.15 s GPU stage sum vs 33.44 s in A1):** `shift` dropped from 53.5 % to **12.2 %** (`2.46 s`). The remaining time sits in `fluid_rates` (**26.5 %**, `5.34 s`), `neighbour_list` (**23.1 %**, `4.65 s`), `second_density_rate` (**20.2 %**, `4.07 s`), and the four wall-map stages (**14.3 %**, `2.88 s`). See [post-shift strategy](../post_shift_strategy/NOTES.md) for the Tier-1 steps (`R26/A82`, `R26/A84`) targeting `0.60–0.85 GPU-h/s`.

![2D xy slice of mixed oil (3.0 s + 400 steps), speed in colour: double-precision shift (left) vs single-precision shift (right)](slices_mixed_2mm.png)

![2D xy slice of 4 mm splash at 0.15 s, speed in colour: double-precision shift (left) vs single-precision shift (right)](slices_splash_4mm.png)

## Planner decision & what this does not show

- **Merged as an opt-in (`wcsph.shift_single_precision`, default `false`)** via `merge_guard.py` (PR #319, merge `233ed4a`). Combined `main` host gate (`cargo test --workspace`, `cargo deny --locked check licenses`, `test_shift_check.py` 26/26) passed after merge; zero solver files changed on `main` between `196be30` and `233ed4a`.
- **Not covered:** a long run (> 400 steps of `mixed_2mm`), combination with `wall_map_half`, or other GPU models.
- **Raw SHA-256s** (`/work/particlesimulation-data/validation/runs/M1-115/shift_f32/run1`): `result.json` `61604986...`, `table.md` `5623499c...`, `card.log` `7fc3de22...`, `gpu_tests.log` `88093f03...` (full table in [summary.json](summary.json)).
