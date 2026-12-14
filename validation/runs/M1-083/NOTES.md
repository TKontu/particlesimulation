# M1-083: density following the particle shifting

LLM-built (R26/A22 executor), not expert-reviewed. Rules: [RULES.md](RULES.md), committed before any candidate run (commit `42c57c8`). One run per setting, nothing tuned, nothing compared with a measurement.

## Answer

**Neither form passes all three checks. Do not run the 2 mm splash case with either form as-is.**

- **`first_term` (`-rho div(s)` alone):** removes the bulk thinning drift in the closed box up to 0.19 s (`inner` gap `-0.041 %`, drift `-0.110` percentage points = **3.4 %** of `none`'s `+3.239` pp) and removes `none`'s `+32.1 kPa` false overpressure, **but stops at 0.198 s** (step 14 504) when one particle penetrates 1.9 spacings into the top wall with `-1.01 MPa` suction and shoots past `10 m/s`. Passes still water identically; misses the 2 mm ring drag band by 0.0047 (`D = 0.7453`, limit `0.75-1.25`, `-1.0 %` below `none`'s `0.7532`).
- **`both_terms` (`-rho div(s) + div(rho s)`, as published):** fails the closed box immediately — **stops at 0.024 s** (step 1754) as pressure scatter explodes to `+-14.1 kPa` (min `-381 kPa`) `2.1-2.7` spacings from both disk faces. Passes still water; misses the 2 mm ring drag band by 0.0006 (`D = 0.7494`) while raising ring mean false pressure to `+22.5 kPa` (4.7x `none`).
- **Still water (`tank_h40`, `particle_shifting = 2.0`):** all three forms (`none`, `first_term`, `both_terms`) pass all three M1-080 limits identically (worst pressure error `0.558-0.559 %`, fastest `0.028-0.029 mm/s`, all 16 000 particles inside the tank).

seen: [summary.json](summary.json), [records/](records), [results.png](results.png), [raw_sha256.txt](raw_sha256.txt).

![Left: in the closed 4 mm box, first_term keeps the inner gap inside the 10% drift band up to 0.19 s (before stopping at 0.198 s), while none drifts to +3.31% and both_terms stops at 0.024 s. Middle: first_term removes none's +32 kPa false overpressure in the closed box, staying on shifting-off (~1 kPa). Right: still water pressure error (all 0.56%, limit 2%) and 2 mm ring drag D (0.753, 0.745, 0.749; band 0.75-1.25) and inner gap](results.png)

## Did a pressure appear that the thinning had hidden?

**Yes — both in the bulk (false overpressure removed) and at walls (severe local suction).**

- **Bulk overpressure removed by `first_term`:** in the closed box, `none` built up **`+32.1 +- 1.2 kPa`** of false overpressure (`+0.362 %` carried density while kernel sum dropped to `-2.945 %`). With `first_term`, mean pressure stayed at **`0.72 kPa`** (matching shifting-off's `1.07 kPa`). In the 2 mm ring, `first_term` likewise removed `none`'s `+4.81 kPa` false overpressure (mean `-62 Pa`).
- **Local wall suction in `first_term`:** near the closed-box walls, pressure dropped to `-55.7 kPa` at 0.17 s and **`-1.01 MPa`** at 0.19 s on particle 79 201 after it penetrated 1.9 spacings into the top wall (`y = 0.2476` vs `0.24`, `z = 0.1003`), where the `-100 kPa` tensile floor clamps momentum pressure but not carried density. Eight milliseconds later it exceeded `10 m/s` (`19.81 m/s` at step 14 550).
- **Wall boundary mismatch in `both_terms`:** because the second term sums over oil only (wall density has no meaning) while the first term includes walls, near a wall the `rho_i s_i` contribution leaves an uncancelled boundary truncation term (`-rho_i s_i . G_w`). In the closed box this drove pressure to **`-381 kPa`** within `2.1-2.7` spacings of both disk faces in 20 ms; in the 2 mm ring it created **`+22.5 +- 0.78 kPa`** false overpressure.

## Results by case and form

### 1. Closed full box (4 mm, 0.50 s, 82 952 oil + 53 472 wall)

| metric | shifting off | `none` | `first_term` | `both_terms` |
| --- | --- | --- | --- | --- |
| finished to 0.50 s | yes | yes | **no (0.198 s)** | **no (0.024 s)** |
| `inner` gap start -> end [%] | 0.068 -> 0.320 | 0.068 -> 3.307 | 0.068 -> -0.041 (at 0.19 s) | 0.068 -> 0.307 (at 0.02 s) |
| `inner` drift [pp] (% of `none`) | +0.252 (7.8 %) | +3.239 (100 %) | -0.110 (3.4 %) | +0.238 (7.4 %) |
| `all` gap start -> end [%] | 1.014 -> 0.373 | 1.014 -> 3.274 | 1.014 -> 0.348 | 1.014 -> 1.035 |
| mean pressure +- scatter [kPa] | 1.07 +- 1.01 | 32.07 +- 1.18 | 0.72 +- 3.96 | -3.48 +- 14.07 |
| lowest / highest pressure [kPa] | -20.6 / +24.2 | +13.2 / +55.3 | -1012 / +21.0 | -381 / +48.1 |
| total volume change [%] | -0.012 | -0.361 | -0.008 | +0.040 |
| mass balance (count delta) | 0 | 0 | 0 | 0 |
| clumps end / max [%] | 5.74 / 6.89 | 0.00 / 0.32 | 0.09 / 1.43 | 0.14 / 0.14 |
| cost [ms/step] (shared card) | 43.45 | 69.40 | 78.77 | 78.50 |
| **check passed** | (premise) | **no** | **no (stopped)** | **no (stopped)** |

### 2. Still water (`tank_h40`, 2.5 mm, 1.5 s, `particle_shifting = 2.0`, 16 000 oil + 15 276 wall)

| metric | `none` | `first_term` | `both_terms` | limit |
| --- | --- | --- | --- | --- |
| worst pressure error (3 depths) [%] | 0.559 | 0.558 | 0.558 | <= 2.0 |
| fastest liquid at end [mm/s] | 0.029 | 0.028 | 0.028 | <= 9.9 |
| liquid behind wall / mass delta | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| false pressure mean +- scatter [Pa] | 2.57 +- 1.71 | 2.56 +- 1.72 | 2.56 +- 1.71 | — |
| total volume change [%] | -0.251 | -0.251 | -0.251 | — |
| clumps end / max [%] | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | — |
| `inner` gap end [%] | 0.771 | 0.769 | 0.769 | — |
| cost [ms/step] (watch; #2 / #4) | 20.17 (shared) | 11.81 | 14.23 | — |
| **check passed** | **yes** | **yes** | **yes** | — |

### 3. Ring at 2 mm (M1-056 "new", 0.028 s, `particle_shifting = 2.0`, 26 688 oil + 20 016 wall)

| metric | `none` | `first_term` | `both_terms` | limit |
| --- | --- | --- | --- | --- |
| drag D (first 14 ms) | 0.7532 | **0.7453** | **0.7494** | 0.75-1.25 |
| drag D (28 ms) | 0.9398 | 0.9300 | 0.9354 | — |
| deepest oil in wall [spacings] | 0.0 | 0.0 | 0.0 | <= 0.5 |
| mass balance (inside gap / delta) | all / 0 | all / 0 | all / 0 | all / 0 |
| false pressure mean +- scatter [kPa] | +4.81 +- 0.36 | -0.06 +- 0.77 | +22.54 +- 0.78 | — |
| total volume change [%] | -0.054 | +0.001 | -0.254 | — |
| clumps end / max [%] | 0.00 / 0.00 | 0.00 / 0.00 | 0.00 / 0.00 | — |
| `inner` gap end [%] | +0.027 | -0.396 | +0.226 | — |
| cost [ms/step] (watch, #4) | 10.09 | 12.23 | 13.37 | — |
| **check passed** | **yes** | **no (D)** | **no (D)** | — |

On the unshared ring runs (`watch`, A2000 #4), `first_term` added `+21 %` and `both_terms` added `+33 %` ms/step over `none` (extra FP64 neighbour pass). When `density_follows_shift` is `none` (default), no extra kernel launches.

## Recommendation

1. **Form:** keep `first_term` as the sole candidate to carry forward; drop `both_terms` in this wall-excluded form (it blows up at walls in 20 ms and adds +22.5 kPa false pressure in the ring).
2. **Before the first 2 mm splash run with `first_term`:**
   - First test `first_term` in the closed 4 mm box with `no_shift_at_walls = true` (already supported and tested) or fix the wall-particle leak / `-1 MPa` suction so the closed box finishes 0.50 s cleanly.
   - Record a planner decision approving `first_term` alone (a departure from Sun et al. 2019) and deciding whether `D = 0.7453` (`-1.0 %` from `0.7532`, just under `0.75`) is acceptable for the 2 mm ring.

## Premises, connections and limits

- **Premise 1 (equations):** Sun et al. 2019 (*CMAME* 348, 912-934) could not be read; verified from Huang et al. 2025 (arXiv:2505.10215, eqs. 5, 11, 18) and Wu et al. 2025 (arXiv:2511.08700, eqs. 12, 29). See [RULES.md](RULES.md).
- **Premise 2 (closed box drift):** confirmed (`inner` gap `+3.24 pp` with shifting on vs `+0.25 pp` with shifting off).
- **Connections:** `DensityFollowsShift` and `WcsphParams::density_follows_shift` are called from `Solver::step` (`launch_density_follows_shift`) and serialized in run records (`serde`); refused when `particle_shifting == 0.0`; supported and GPU-tested with `exact_wall_map`, `no_shift_at_walls`, `density_reset_interval_steps`, pooled/unpooled neighbours, F32/F64, and `SavedState` resume. Removal condition is documented on `WcsphParams::density_follows_shift`.
- **Forecast vs observed:** forecast was right that `first_term` closes the bulk drift (< 10 % of `none`) and that still water passes, and wrong on stability (`both_terms` stopped at 0.024 s, `first_term` stopped at 0.198 s at a wall leak) and on ring drag `D` (both dipped 0.0006-0.0047 below 0.75).
- **Device time:** 2.52 device hours on RTX A2000 cards #2 and #4 (premise 1.17 h, candidate runs 1.35 h; cap 6 h).
- **Raw outputs:** outside git; all files and SHA-256 digests are in [raw_sha256.txt](raw_sha256.txt) ([RAW_OUTPUTS.md](../../RAW_OUTPUTS.md)).
- **Reproducibility:** `analyse.py` was run twice from raw outputs with byte-identical `summary.json`, `results.png`, and `records/*.json`.
