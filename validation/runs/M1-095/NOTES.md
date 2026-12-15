# M1-095: density following shifting (`first_term`) with wall-shift protection and exact-wall-map ring

LLM-built (R26/A25 executor), not expert-reviewed. Rules: [RULES.md](RULES.md), committed before any GPU run (`cf38afe`). No solver code under `crates/` or `kernels/` was changed; one run per setting, nothing tuned, nothing compared with a measurement.

## Answer

**All required checks pass. `first_term` is ready for a 2 mm splash check once wall shifting is settled (M1-094) and a planner decision approves departing from Sun et al. 2019.**

- **Closed 4 mm box (`box_first_term_noshift_walls`, 0.50 s):** **PASS.** Finishes all 36 667 steps cleanly without stopping (M1-083 without wall-shift protection stopped at 0.198 s). Bulk `inner` gap drift is **`-0.225` percentage points** (**6.95 %** of `none`'s `+3.239 pp`; limit `< 0.324 pp` = 10 %). Removes `none`'s `+32.07 kPa` false overpressure (mean **`+0.84 +- 1.71 kPa`**, matching shifting-off's `+1.07 kPa`). Deepest oil in any wall is **`0.194` spacings** (limit `<= 0.5`; M1-083 `first_term` reached `2.535`). Clumping stays below the 5 % limit (**`3.17 %`** end, **`3.83 %`** max), though it rose from `1.43 %` max because `no_shift_at_walls` turns off shifting within `2h` of walls.
- **2 mm ring with `exact_wall_map = true` (`ring_2mm_map_first_term`, 0.028 s):** **PASS.** Drag `D` (first 14 ms) is **`0.8676`** (`-1.7 %` vs same-binary `ring_2mm_map_none`'s `0.8827`, which matches M1-087 identically), comfortably inside **`0.75-1.25`**. Deepest oil in wall is **`0.0064` spacings** (limit `<= 0.5`; 6 particles poked up to `13 um` past the nominal cylinder radius, so Couette's strict zero-penetration flag is false while the 0.5-spacing wall limit is easily met). Mass balance is exact (`0` particle delta), clumps `0.00 %`, mean false pressure drops from `+17.70` to **`+12.14 +- 0.77 kPa`**, and `inner` gap is **`-0.149 %`** (vs `+0.207 %`).
- **2 mm ring with wall particles + `no_shift_at_walls` (`ring_2mm_wp_first_term_noshift_walls`, 0.028 s):** **PASS.** Drag `D` rises from M1-083's `0.7453` to **`0.7624`** (inside **`0.75-1.25`**), deepest oil in wall is **`0.000` spacings**, mass balance is exact, clumps `0.00 %`, mean false pressure is **`+1.65 +- 0.37 kPa`** (vs `wp_none`'s `+4.81 kPa`).
- **Still water (`tank_h40`):** skipped — already passed all M1-080 limits identically for `none` and `first_term` in M1-083 (worst pressure error `0.558 %`, fastest `0.028 mm/s`, 0 behind wall, 0 mass delta).

seen: [summary.json](summary.json), [records/](records), [results.png](results.png), [raw_sha256.txt](raw_sha256.txt).

![Left: closed 4 mm box inner gap vs time; first_term with no_shift_at_walls finishes to 0.50 s inside the 10% drift band while none drifts to +3.31% and unprotected first_term stops at 0.198 s. Middle: closed box mean pressure; first_term with no_shift_at_walls stays near +0.84 kPa on shifting-off instead of none's +32.1 kPa. Right: 2 mm ring drag D (all M1-095 runs inside 0.75-1.25) and mean pressure](results.png)

## 1. Root cause of the M1-083 top-wall leak

Diagnosed on the host from the stored M1-083 states (`state_010.bin`..`state_019.bin` of `watch_box_first_term`, compared against `premise/noshift` and `premise/none`):

- **No bug in `ps_density_follows_shift`:** its discrete first-term formula matches the host oracle `density_change_by_shift` (uniform-lattice divergence test `-3.0019e-4` vs `-3.0000e-4`).
- **Cause: inward wall-normal shifting into the low-pressure top wall, followed by a positive feedback loop once a particle passes >1 spacing into the wall layers.**
  1. In `box_noshift`, zero oil particles ever crossed the top wall (`y = 0.24`, deepest penetration `-0.01 dp` through `0.50 s`). In `box_none`, false bulk overpressure climbed to `+8..+32 kPa`, pushing oil away from the top wall (`-0.34 dp`).
  2. In `box_first_term`, removing the false bulk overpressure restored physical near-zero hydrostatic pressure at the top wall. With `no_shift_at_walls = false`, inward wall-normal shifting pushed particles (`61322`, `25170`, `72110`, `14358`) across `y = 0.24` (`sy = +1.12` to `+2.40 um/step` into the wall even when `vy <= 0`), reaching `+0.85 dp` at `0.17 s` while pressure was still normal (`-1.8 kPa`).
  3. By `0.18 s`, `61322` (`+1.10 dp`) and its z-mirror twin `25170` (`+1.14 dp`) sat between the first two wall-particle layers (`y = 0.242` and `0.246`). Wall repulsion raised `|u|`, scaling up the shifting diffusivity `D = coef * h * |u| * dt` so shifting pushed `61322` back into the wall (`sy = +17.95 um/step`) while `first_term` dropped its pressure by `-15.4 kPa/step` to `-358.7 kPa` (`25170` to `-295.9 kPa`). Because `tensile_pressure_floor_pa = -100 kPa` clamps momentum pressure but not carried density, this suction pocket pulled nearby corner particle `79201` (`y = 0.2385 -> 0.2476`, `+1.89 dp`) past the second wall layer (`y = 0.246`), where even the wall kernel gradient flipped sign (`gc_y(wall) = -54.8`). At `0.19 s`, `79201` shifted `sy = +52.42 um/step` deeper into the wall (exceeding `vy*dt = -46.91 um/step`) while `first_term` dropped pressure by `-31.2 kPa/step` (`-13.3` oil, `-17.8` wall) to `-1.012 MPa`, triggering the `10 m/s` stop at step 14 504 (`0.198 s`).

Turning off wall-normal shifting (`no_shift_at_walls = true`) broke this chain completely: deepest penetration dropped from `2.535 dp` to `0.194 dp`, and the closed box finished `0.50 s` cleanly.

## 2. Results by case and metric

### Closed full box (4 mm, 0.50 s, 82 952 oil + 53 472 wall)

| metric | shifting off (M1-083) | `none` (M1-083) | `first_term` (M1-083) | `first_term` + `no_shift_at_walls` (M1-095) | limit |
| --- | --- | --- | --- | --- | --- |
| finished to 0.50 s | yes | yes | **no (0.198 s)** | **yes** | yes |
| `inner` gap start -> end [%] | 0.068 -> 0.320 | 0.068 -> 3.307 | 0.068 -> -0.041 (0.19 s) | **0.068 -> -0.157** | — |
| `inner` drift [pp] (% of `none`) | +0.252 (7.8 %) | +3.239 (100 %) | -0.110 (3.4 %) | **-0.225 (6.95 %)** | < 0.324 pp (10 %) |
| `all` gap start -> end [%] | 1.014 -> 0.373 | 1.014 -> 3.274 | 1.014 -> 0.348 | **1.014 -> 0.066** | — |
| mean pressure +- scatter [kPa] | 1.07 +- 1.01 | 32.07 +- 1.18 | 0.72 +- 3.96 | **0.84 +- 1.71** | — |
| lowest / highest pressure [kPa] | -20.6 / +24.2 | +13.2 / +55.3 | -1012 / +21.0 | **-101.1 / +77.9** | — |
| deepest oil in wall [spacings] | 0.178 | 0.146 | **2.535** | **0.194** | <= 0.5 |
| volume change [%] | -0.012 | -0.361 | -0.008 | **-0.010** | — |
| mass balance (count delta) | 0 | 0 | 0 | **0** | 0 |
| clumps end / max [%] | 5.74 / 6.89 | 0.00 / 0.32 | 0.09 / 1.43 | **3.17 / 3.83** | < 5 % |
| cost [ms/step] (shared card) | 43.45 | 69.40 | 78.77 | **55.26** | — |
| **check passed** | (premise) | **no** | **no** | **yes** | — |

### 2 mm ring (0.028 s, `particle_shifting = 2.0`, 26 688 oil)

| metric | wp `none` (M1-083) | wp `first_term` (M1-083) | wp `first_term` + `no_shift_at_walls` | `exact_wall_map` `none` | `exact_wall_map` `first_term` | limit |
| --- | --- | --- | --- | --- | --- | --- |
| drag `D` (first 14 ms) | 0.7532 | **0.7453** | **0.7624** | 0.8827 | **0.8676** | 0.75-1.25 |
| drag `D` (28 ms) | 0.9398 | 0.9300 | 0.9507 | 1.083 | 1.067 | — |
| deepest oil in wall [spacings] | 0.000 | 0.000 | **0.000** | 0.000 | **0.0064** | <= 0.5 |
| mass balance (count delta) | 0 | 0 | **0** | 0 | **0** | 0 |
| false pressure mean +- scatter [kPa] | +4.81 +- 0.36 | -0.06 +- 0.77 | **+1.65 +- 0.37** | +17.70 +- 0.27 | **+12.14 +- 0.77** | — |
| `inner` gap end [%] | +0.027 | -0.396 | **-0.381** | +0.207 | **-0.149** | — |
| volume change [%] | -0.054 | +0.001 | **-0.019** | -0.200 | **-0.137** | — |
| clumps end / max [%] | 0.00 / 0.00 | 0.00 / 0.00 | **0.00 / 0.00** | 0.00 / 0.00 | **0.00 / 0.00** | — |
| cost cli / watch [ms/step] (shared) | 36.52 / 10.09 | 12.47 / 12.23 | 29.09 / 28.97 | 21.15 / 20.93 | 28.11 / 28.33 | — |
| **check passed** | **yes** | **no (D)** | **yes** | **yes** | **yes** | — |

## 3. Recommendation

**Proceed with `first_term` to a 2 mm splash check once wall shifting is settled (M1-094) and a planner decision records the departure from Sun et al. 2019.**

- `first_term` passes every closed-box and 2 mm ring limit once inward wall-normal shifting is prevented, while removing the `+32 kPa` false overpressure and cutting bulk thinning drift by 93 %.
- **Caveat for the splash run:** `no_shift_at_walls` already raised closed-box clumping from `1.43 %` to `3.83 %` max (and M1-092 showed `18 %` clumping in a zero-pressure jet film). For the 2 mm splash run, pair `first_term` with whatever wall-normal-projected shifting M1-094 settles on rather than full `no_shift_at_walls`, so tangential particle order is preserved near walls while inward wall-normal shifting stays blocked.

## Premises, forecast, cost and reproducibility

- **Premise 1 & 2:** verified on the host before any GPU run; no solver code changes needed.
- **Forecast vs observed:** all three forecasts held (`box_first_term_noshift_walls` finished cleanly with `|Delta g| = 0.225 pp < 0.324 pp`, `0.194 dp` wall penetration, and `3.83 %` max clumping inside the `2-5 %` predicted range; `ring_2mm_map_first_term` gave `D = 0.8676` vs `0.87-0.88` forecast; `ring_2mm_wp_first_term_noshift_walls` gave `D = 0.7624` vs `0.75-0.78` forecast).
- **Device time:** 0.75 device hours for completed runs on RTX A2000 cards #2 and #4 (`0.57 h` for `box_first_term_noshift_walls`, `0.18 h` for the six 2 mm ring runs; plus `0.18 h` on an interrupted first box attempt before clean relaunch; total `0.93 h`, well within the 2.5 h cap).
- **Raw outputs:** kept outside git; all files and SHA-256 digests are in [raw_sha256.txt](raw_sha256.txt) ([RAW_OUTPUTS.md](../../RAW_OUTPUTS.md)).
- **Reproducibility:** `analyse.py` was run twice from raw outputs with byte-identical `summary.json`, `results.png`, `raw_sha256.txt`, and `records/*.json`.
