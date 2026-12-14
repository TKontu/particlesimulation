# M1-095: rules, fixed before any GPU run

LLM-built (R26/A25 executor), not expert-reviewed. A later change needs a dated note at the end.

**Question.** Does `density_follows_shift = first_term` (`-rho div(s)` alone) pass the closed 4 mm box to `0.50 s` when wall-shift protection (`no_shift_at_walls = true`) is on, and does it pass the 2 mm ring drag band (`0.75-1.25`) with `exact_wall_map = true` (and with wall particles + `no_shift_at_walls = true`)?

## Known when this was written

- Stored M1-083 runs (`box_noshift`, `box_none`, `box_first_term`, `box_both_terms`, still water, wall-particle 2 mm ring), M1-087 (`ring_2mm` with `exact_wall_map`), M1-092 (`ring_2mm` with `exact_wall_map` and `no_shift_at_walls`), and decisions 0012, 0013, 0016, 0017, 0019.
- **Premise 1 (root cause of the M1-083 top-wall leak, host-only from stored states `state_010.bin`..`state_019.bin` of `watch_box_first_term`, compared against `premise/noshift` and `premise/none`):**
  - **No bug in `ps_density_follows_shift`:** its discrete first-term formula matches the host oracle `density_change_by_shift` (uniform-lattice test `-3.0019e-4` vs `-3.0000e-4`).
  - **Mechanism:** inward wall-normal shifting into the low-pressure top wall (`y = 0.24`, wall-particle layers at `y = 0.242, 0.246, 0.250`), followed by a positive feedback loop between shifting (`D = coef * h * |u| * dt`) and `first_term` suction once a particle passes `> 1 dp` into the wall layers:
    1. In `box_noshift`, zero particles ever crossed `y = 0.24` (`max_pen <= -0.01 dp` through `0.50 s`). In `box_none`, two particles poked `+0.03 dp` at `0.10-0.11 s`, then `none`'s false bulk overpressure (`+8` to `+32 kPa`) pushed all oil away from the top wall (`max_pen = -0.34 dp`).
    2. In `box_first_term`, removing the false bulk overpressure restored near-zero hydrostatic pressure at the top wall. With `no_shift_at_walls = false`, inward wall-normal shifting pushed particles (`61322`, `25170`, `72110`, `14358`) across `y = 0.24`: e.g. `61322` shifted `sy = +1.12` to `+2.40 um/step` into the top wall at `0.14-0.17 s` even when `vy <= 0`, reaching `+0.85 dp` at `0.17 s` while pressure was still normal (`-1.8 kPa`).
    3. By `0.18 s`, `61322` (`+1.10 dp`) and its z-mirror twin `25170` (`+1.14 dp`) were between the first and second wall-particle layers (`y = 0.242` and `0.246`). Wall repulsion raised `|u|`, scaling up `D` so shifting pushed `61322` back into the wall (`sy = +17.95 um/step`) while `first_term` dropped its pressure by `-15.4 kPa/step` to `-358.7 kPa` (and `25170` to `-295.9 kPa`). Because `tensile_pressure_floor_pa = -100 kPa` clamps momentum pressure but not carried density, this suction pocket pulled corner particle `79201` (`y = 0.2385 -> 0.2476`, `+1.89 dp`, `z = 0.1003`) past the second wall layer (`y = 0.246`), where even the wall kernel gradient flipped sign (`gc_y(wall) = -54.8`). At `0.19 s`, `79201` shifted `sy = +52.42 um/step` deeper into the wall (exceeding `vy*dt = -46.91 um/step`) with `first_term` dropping pressure by `-31.2 kPa/step` (`-13.3` oil, `-17.8` wall) to `-1.012 MPa`, triggering the `10 m/s` stop at step 14 504 (`0.198 s`).
- **Premise 2 (solver support and tests):** `validate_run_controls` (`crates/particlesimulation/src/wcsph.rs:893-894`) and `wall_map::check_settings` (`crates/particlesimulation/src/wall_map.rs:366-380`) already accept both `no_shift_at_walls = true` + `density_follows_shift = first_term` and `exact_wall_map = true` + `density_follows_shift = first_term`. `crates/particlesimulation/tests/density_follows_shift.rs` already GPU-tests both combinations in `F32` and `F64`. No changes under `crates/` or `kernels/` are needed.
- **Not seen:** any GPU run of `box_first_term_noshift_walls`, `ring_2mm_map_first_term`, `ring_2mm_map_none`, or `ring_2mm_wp_first_term_noshift_walls`.

## Cases and limits

One run per setting, nothing tuned. `first_term` only (`both_terms` is dropped). Stored M1-083 `box_noshift`, `box_none`, and `box_first_term` are reused as closed-box baselines without rerunning them.

| case | settings (beyond M1-083 base) | runner | pass/fail limits |
| --- | --- | --- | --- |
| `box_first_term_noshift_walls` | closed 4 mm box (`0.50 s`), `density_follows_shift = first_term`, `no_shift_at_walls = true` | `m1083-watch` (50 states) | finishes to `0.50 s` without stopping; `\|Delta g\| < 0.10 * 3.239 pp = 0.324 pp` in `inner` oil; max clumps `< 5 %`; deepest oil in wall `<= 0.5` spacings |
| `ring_2mm_map_first_term` | 2 mm ring (`0.028 s`), `exact_wall_map = true`, `density_follows_shift = first_term` | `particlesimulation run` + `m1083-watch` (28 states) | drag `D` (first 14 ms) in `0.75-1.25`; deepest oil in wall `<= 0.5` spacings; mass balance exact |
| `ring_2mm_map_none` | 2 mm ring (`0.028 s`), `exact_wall_map = true`, `density_follows_shift = none` | `particlesimulation run` + `m1083-watch` (28 states) | same-binary baseline for `ring_2mm_map_first_term` (also cross-checked against M1-087 `ring_2mm`) |
| `ring_2mm_wp_first_term_noshift_walls` | 2 mm ring (`0.028 s`), wall particles, `no_shift_at_walls = true`, `density_follows_shift = first_term` | `particlesimulation run` + `m1083-watch` (28 states) | drag `D` (first 14 ms) in `0.75-1.25`; deepest oil in wall `<= 0.5` spacings; mass balance exact |

- **Still water (`tank_h40`):** skipped — already passed all three M1-080 limits identically for `none` and `first_term` in M1-083 (worst pressure error `0.558 %`, fastest `0.028 mm/s`, 0 behind wall, 0 mass delta).
- **`inner` set for `exact_wall_map` rings:** when `exact_wall_map = true` there are no wall particles in `state_*.bin`, so `inner` is defined geometrically as `r_in + 3*dp < r < r_out - 3*dp` (farther than `2h = 3*dp` from both cylinder walls, so no wall enters the kernel sum).
- **Reported beside pass/fail limits for every case:** mean/scatter/min/max pressure (and false pressure in rings), `inner` and `all` gap, volume change, mass balance, clumps (end and max), deepest oil in wall, and cost (`ms/step`).

## Outcomes

| outcome | what follows |
| --- | --- |
| `box_first_term_noshift_walls` passes all closed-box limits AND `ring_2mm_map_first_term` passes all ring limits | recommend `first_term` as ready for a 2 mm splash check once wall shifting is settled (M1-094) and a planner decision approves departing from Sun et al. 2019 |
| `box_first_term_noshift_walls` finishes `0.50 s` and closes bulk drift, but clumps `>= 5 %` or penetrates `> 0.5 dp`, OR `ring_2mm_map_first_term` fails drag/wall | report the exact failure; do not recommend `first_term` for a splash run until that failure is resolved (e.g. normal-projected wall shifting from M1-094) |
| `box_first_term_noshift_walls` still stops before `0.50 s` | `no_shift_at_walls` does not cure the wall leak; diagnose the stop and do not recommend a splash run |

## Forecast

- **`box_first_term_noshift_walls`:** finishes cleanly to `0.50 s` without stopping, keeps `|Delta g| < 0.324 pp` (similar to M1-083 `first_term`'s `-0.11 pp` at `0.19 s`), keeps mean pressure near `~1 kPa` (vs `none`'s `+32 kPa`), and keeps deepest wall penetration `<= 0.5 dp`. Main risk: clumping near walls may rise above `first_term`'s `1.43 %` (because `no_shift_at_walls` turns off shifting within `2h` of walls, as seen in M1-092's jet film), potentially approaching `2-5 %`.
- **`ring_2mm_map_first_term`:** passes cleanly with `D ~ 0.87-0.88` (slightly below `ring_2mm_map_none`'s `0.883` by `~1 %`, well inside `0.75-1.25`), zero wall penetration, and false pressure near `0 Pa`.
- **`ring_2mm_wp_first_term_noshift_walls`:** passes with `D ~ 0.75-0.78` (slightly above M1-083's `0.7453`, since M1-092 showed `no_shift_at_walls` raises ring drag by `+0.026`), zero wall penetration, and false pressure near `0 Pa`.

## Device time

Estimated ~0.85 device hours on leased RTX A2000 cards #2 and #4 (~0.75 h for `box_first_term_noshift_walls`, ~0.10 h total for the three 2 mm ring `cli` + `watch` pairs), well within the 2.5 device hour cap.
