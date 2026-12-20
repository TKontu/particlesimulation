# Still water in motion: how the answer is read

Written before any run of the series. LLM-built (R26/A66), not expert-reviewed. Assignment M1-118-still-water.

## Question

`tank_h40` (water at rest, 100 mm deep, 16 000 particles of 2.5 mm) keeps moving under the locked scheme: 295 mm/s at 1.5 s, limit 9.9
(first run, program 2604e59). The options of M1-099 (run `still_both_neworder`) left 23 mm/s at 0.5 s. Which option makes the difference?

## Figures

- **The figure:** the mean, over the samples after 1.0 s, of the speed of the fastest particle. At 1.0 s the damping of the start ends. The
  program samples every 123 steps, about 67 times in that half second. The largest of these and the worst pressure error go beside it and are not
  part of the rule.
- Also told, not judged: where the fastest particle is and how the speed is spread (inside, within 3 spacings of one wall, of two walls = edge,
  of three = corner, and the top three layers).

All runs have the geometry, the liquid and the run controls of `tank_h40` (1.5 s, damped to 1.0 s). M1-099 ran 0.5 s damped to 0.3 s, so its
options are run again here.

## The twelve runs

| run | what it is |
| --- | --- |
| `locked` | the locked scheme |
| `locked_order_1`, `locked_order_2` | the same, particles in another random order in memory: the spread |
| `m1_099` | the options of M1-099, all at once |
| `locked_without_corner_push` | `wall_map_corner_exact_normal` off |
| `locked_with_m1_099_shift` | `shift_wall_tangent_symmetric` instead of `shift_wall_tangent_exact_normal` (the program takes one of the two) |
| `locked_without_density_reset` | no density reset. Its relaxation, its two-sided form and `wall_map_ksum_lattice` act only in the reset: one option |
| `locked_without_density_diffusion` | `density_diffusion_delta` 0 instead of 0.1 |
| `locked_with_inward_damping` | `wall_map_inward_damping` on, as in M1-099 |
| `m1_099_with_corner_push`, `m1_099_with_locked_shift`, `m1_099_with_density_reset` | M1-099's options with that one taken from the locked scheme |

Both directions of every option would take more than the twelve runs allowed. The three that act at walls on every step, or on the density as a
whole, get both. Density diffusion and inward damping get the direction out of the locked scheme only.

No run for these differences:

- `precision` (f32 against f64): the motion is there at the first sample, 0.32 m/s at 7.5 ms. Rounding of one part in 10^7 does not grow to that
  in 123 steps. This is an argument, not a measurement.
- `wall_map_guard`: it acted 0 times in the first run.
- `wall_dissipation_normal_only`: the wall map does not read it.
- `tensile_pressure_floor_pa` (-100 kPa against none): pressures here are of the order of 1 kPa.

## Answer

Low and high are the smallest and largest figure of the three locked runs.

An option **acts out of the locked scheme** when switching it alone to M1-099's value brings the figure below a quarter of low. It **acts into
M1-099's options** when switching it alone to the locked value brings the figure above four times that of `m1_099`.

1. **Cannot be told**, whatever else is seen, when a run is missing, stopped or not the one asked for; when high is more than twice low; when the
   figure of the program's own first run lies more than a factor of two outside low to high; or when `m1_099` is not below a quarter of low.
2. **One option** when exactly one acts and it acts in both directions. That option is named as the cause.
3. **More than one** when two or more act, in whatever direction. They are listed with their directions: two that act only out of the locked scheme
   are needed together, two that act only into M1-099's options are each enough.
4. **Cannot be told** when one acts in one direction only, or when none acts. If the one has no run in the other direction (density diffusion,
   inward damping), it is "likely" and that one run is the next step. If none acts, only a combination does, or precision.

The quarter is far outside what the order in memory may do under rule 1. It is a proposal of the planner, kept as it is.

The evidence tool `watch` repeats the loop of the program and adds the places. Whether `locked` repeats the first run of the program digit for digit is told
beside the answer; rule 1 asks only for the factor of two, because the program has changed since.

## What was known before the runs

The suspicion is `wall_map_corner_exact_normal`. It was made for sharp outer corners (M1-106), but the kernel applies it wherever the wall push and
the direction to the nearest wall differ, which is also so in the inner edges and corners of a tank. NOTES.md shows the fastest particles of other
resting cases there. The rule does not use this suspicion.

This answer names a cause. It is no cure, changes no limit and no option of the locked scheme.
