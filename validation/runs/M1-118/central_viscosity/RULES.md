# Rules of the card check: the central viscosity form with the exact wall map

LLM-built (R26/A73), not expert-reviewed. Written and committed before any run on a card. Design and predictions: [shear_torque/NOTES.md](../shear_torque/NOTES.md), section 5. Item: [M1-118](../../../../backlog/items/M1-118.md), step 3.

## Question

The locked form (`morris`) reads the torque of `couette_050` 37.7 % low. Does `viscosity_form: monaghan_central` with `exact_wall_map` bring it inside the limit of 3 %, and for the reason the desk study gives?

This changes no limit, no default and no locked scheme.

## The runs

One program, built from the head to check. One RTX A2000 through `gq`, in this order, so that a stop loses least.

| run | case | options beside the locked scheme |
| --- | --- | --- |
| `couette_050` | the case of the small set, 0.5 mm | `viscosity_form` `monaghan_central` |
| `couette_100` | the same at 1.0 mm | the same |
| `splash_locked` | `splash_4mm` of the small set | none |
| `splash_central` | the same | `monaghan_central`, `viscous_cfl` 0.05 |
| GPU tests | `cargo test --workspace --features gpu --no-fail-fast` | - |

- **`couette_100`** has four differences to the 0.5 mm case: spacing 1.0 mm; length 10 instead of 5 mm, because the periodic axis must hold three cells of the neighbour search (3 mm each); the speed is read at 13, 14, 15, 16 and 17 mm, because the program
  wants 3 mm to each wall; torque and speed are read every 12 steps instead of 50, because a step is four times as long.
- **`viscous_cfl` 0.05 in the splash** is what the program asks for with this form. It changes no step there: sound sets it. The judge demands the 11 000 steps of the case.
- **Time:** about 50 to 70 minutes, lease 80. Seen before: `couette_050` 4.5 min, splash 2.3 min each, GPU tests 37 min alone on a card and 55 to 61 min on a shared one. `couette_100`: under 1 min by arithmetic. No time is judged. The GPU tests are cut off only after
  150 minutes, because a cut gives no answer.

## Predictions

Calculated by the desk study, not seen in a run. The margins are its own; that of the 1.0 mm torque and of the splash are set here.

| run | figure | prediction | margin |
| --- | --- | ---: | ---: |
| `couette_050` | torque error, inner cylinder | -0.8 % | 1.0 points |
| | inner against outer torque | equal | 0.1 % |
| | largest profile error, at 12 mm | +2.0 % | 0.5 points |
| `couette_100` | torque error, inner cylinder | +2.3 % | 1.0 points |
| splash | torque with the form over torque without | 0 to +7.6 % | 5 points each way |

- **`couette_100`** tests the claim that two errors of opposite sign partly cancel: the coarser spacing must read higher.
- **Splash:** 7.6 % is the torque the locked form misses if the whole rim is wet; 1.75 % if only the part below the level at rest is. The 5 points are how far two runs of one program differ ([drift_draws](../drift_draws/NOTES.md)). So a single pair cannot
  show a rise of this size. It is reported and decides nothing.

## Limits

- `couette_050`: torque error at most 3 %, profile error at most 3 % of the wall speed ([cases.json](../../../metrics/small_set/cases.json), unchanged). The set lists the torque of the locked form as a known failure
  since 2026-12-20. That excuses nothing here: a missed limit rejects.
- `splash_4mm`: every limit of the case, unchanged.
- `couette_100` has no limit, only its prediction.
- A missed limit rejects. A missed prediction alone does not: it leaves the question open (see Changes).

## The words

**Rejected**, if one of these is seen. A missing run does not take it back.

1. `couette_050` misses one of its two limits.
2. The program stops `couette_050` or `couette_100` itself (a speed too high or not finite).
3. A check of `splash_4mm` passes without the form and fails with it, or the program stops only the run with the form.
4. A GPU test fails, and the tests had the card for themselves.

**Kept**, if nothing above is seen and all of this holds:

1. `couette_050` meets both limits and its three predictions.
2. `couette_100` meets its prediction.
3. Both splash runs went to their end, and no check that passes without the form fails with it.
4. Every GPU test passed with nothing else on the card, and the tests of this change ran: `gpu_rates_and_loads_are_those_of_the_host` (kernel against host, corners included) and the four of `gpu_wall_reach.rs`.

**Cannot be told**, in every other case:

- A run is missing, refused, cut off or shared the card, or was made by another revision or from another case.
- `couette_050` lies inside both limits but misses a prediction (torque, inner against outer, profile). The reason is named.
- `couette_100` misses its prediction.
- The GPU tests shared the card, or that is not known. A failed test then counts as open too, not as a rejection.

**What the words do**

- **Kept:** the option stays in the program, still off by default. The next step is the rest of the small set with it (`film_thin`, `ring_2mm`, `two_rollers`, `tank_h40`). Only that can make it part of the scheme.
- **Rejected:** the option and its kernels are taken out, or the named fault is repaired and the check is run again as a new series.
- **Cannot be told:** a missing part is run again. A missed prediction is explained first; the planner then decides.

Who is on the card is logged every five seconds, in the runs and in the GPU tests.

## What this check cannot show

- **That the form is exact.** At 0.25 mm the desk study expects 2.5 % too little torque.
- **Edges and corners.** The ring has none. The GPU tests compare kernel and host there, not with an exact flow.
- **Other flows.** One ring, one Reynolds number, one short splash.

## Changes

**2026-12-20, after a review (planner's decision), before any run on a card.** No limit and no margin was changed.

- **A missed prediction no longer rejects.** Before, `couette_050` inside both limits but off a prediction gave "rejected". Now it gives "cannot be told". The desk study itself calculates +0.83 % torque error and 1.53 % profile error for particles that are moved and
  evened out ([NOTES](../shear_torque/NOTES.md), section 3, central form). The scheme shifts particles. A result between the arrangements of the desk study must not throw the form out.
- This replaces the sentence of shear_torque/NOTES.md, section 5, that drops the form when run 1 misses its prediction.
- **The GPU tests log who is on the card,** as the runs do. On a shared card, or if that is not known, they cannot reject or keep the form.

**2026-12-20, after main with the half-float wall maps was merged, before any run on a card.** The words, limits and margins stay.

- **More GPU tests:** their time limit is 150 minutes instead of 60 and the lease 80 instead of 50. They use 4 threads, and the lease claims them.
- **`wall_map_half` with the central form is refused** by the program, because no GPU test covers the pair. No run here uses it.
