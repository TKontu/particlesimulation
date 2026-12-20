# One option at a time: still water, the thin film, the jet on a plate

Written before any run of the series. LLM-built (R26/A69), not expert-reviewed. Assignment M1-118-option-switches.

## Question

The locked scheme misses three things. Which single option causes each?

1. Still water (`tank_h40`) keeps moving: 295 mm/s at the end, limit 9.9.
2. The thin film (`film_thin`) comes off the underside of the turning wall from 0.79 s on.
3. The pressure read at the plate (`jet_032`) is too high: 1.323 times the exact force.

This names causes. It is no cure and changes no limit, no scheme and no solver.

## The 25 runs

Every run is the case of the small set with the whole locked scheme. At most one option is switched.

| switch | what is set | film | jet | still water |
| --- | --- | --- | --- | --- |
| none (locked) | - | 1 run | 1 run | 5 runs |
| corner push | `wall_map_corner_exact_normal` off | 1 | 1 | 5 |
| shift at walls | `shift_wall_tangent_symmetric` instead of `shift_wall_tangent_exact_normal` | 1 | 1 | - |
| density reset | off, with its relaxation, its two-sided form and `wall_map_ksum_lattice`, which act only in it | 1 | 1 | - |
| density diffusion | `density_diffusion_delta` 0 | 1 | 1 | - |
| inward damping | `wall_map_inward_damping` on | 1 | 1 | - |
| dissipation along the normal | `wall_dissipation_normal_only` off | - | 1 | - |
| negative wall pressure | `wall_pressure_non_negative` on: the wall does not pull | - | 1 | - |
| tension floor | `tensile_pressure_floor_pa` 0 instead of -100 000 | - | 1 | - |

- The last three are the differences to the jet of M1-106 that [its notes](../jet_fall_cases_first_run/NOTES.md) name and the first five do not cover.
- **The wall map does not read `wall_dissipation_normal_only`,** and the jet has no wall particles. So that run should repeat the locked one. It then shows how far two equal
  runs differ.
- The jet of M1-106 also differed in `density_rate_from_new_velocity`, `precision`, `wall_density_prescribed_velocity`, its length and its duration. These get no run.
- Still water: each of five new orders of the particles in memory (3 to 7; the first series used 0 to 2) is run with and without the corner push.
- Order of the runs: film, jet, still water in pairs. A stop then loses least.

## How each part is read

| part | figure | an option is named when, with it alone switched, |
| --- | --- | --- |
| film | particles thrown off, at any time up to the end or the stop | none is thrown off |
| jet | force from the pressure at the plate over the momentum flux, all readings, 0.15 to 0.30 s ([plate_force.py](../jet_fall_cases_first_run/plate_force.py)) | it lies in 0.95 to 1.05 |
| still water | mean speed of the fastest particle after 1.0 s | the largest of the five runs without the corner push is below the smallest of the five with it |

By chance the still-water rule is met once in 252 orderings. The first series raised the suspicion and does not count as evidence. Also told, not judged: the time of the first
oil thrown off; how many still-water runs end at or below 9.9 mm/s; the force from the momentum the jet loses.

**The words**

- **One option:** exactly one is named, and every run of the part counts.
- **More than one:** two or more are named. Each alone is enough to remove the fault. A missing run does not take this back.
- **Cannot be told:** everything else. That is: none is named; a run is missing, stopped or not the one asked for (unless two are named already); or the locked run itself does not
  show the fault. For still water it is every case in which the two groups of five overlap or a run is lost. With only one option tested, that part cannot say "more than one".

**Which runs count**

- A missing, stopped or refused run never counts for an answer.
- Exception: a film run that the program stops after oil was thrown off. Oil that has left is an answer.
- A film run without oil thrown off counts only if it went to its end and lost no oil. Oil that went into the wall is no film that holds.

## What a single switch cannot show

- **Combinations.** If two options must be changed together, no run here shows the fault gone, and the answer is "cannot be told". If one option hides the effect of another, it is
  missed too.
- **Chance in the film and the jet.** Each switch has one run there. The release program has one order in memory, so the scatter between orders is not known. A named option of the
  film or the jet should be repeated before anything is changed.
- **The mechanism.** "Without it the fault is gone" does not say why, nor that the scheme is better without it. The corner push was made for sharp outer corners (M1-106) and is
  needed there.
- **A pressure that reads right for a wrong reason.** A switch can let liquid through the plate. The force from the lost momentum stands beside the figure and should stay near 1.
- `film_thin` is thinner than one spacing. What holds for it need not hold for `film_roll`.
