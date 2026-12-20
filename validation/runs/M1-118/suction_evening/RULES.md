# Does the film hold, and does anything break, without the evening-out of density under suction? Rules

Written and committed before the script and before any run. LLM-built (R26/A76), not expert-reviewed. Assignment M1-118-suction-evening.

## Question

The outermost row of a hanging film is held by a slight suction alone. Two terms of the density rate even that suction out: the pressure jump and the density diffusion
([film_release](../film_release/NOTES.md), calculated; [film_sound_speed](../film_sound_speed/NOTES.md), seen on the card). The option `wcsph.no_evening_under_suction` leaves both
out between two liquid particles whose pressures add up to less than zero. Two things are asked of one program: does the film let go much later with it, and does a case of the small
set that has suction inside the liquid get worse?

"With" and "without" below mean with and without this option; everything else is the locked scheme.

## Part 1: the film, 12 runs

| runs | what |
| --- | --- |
| nine with the option | the cases `thin_none_*` (4 mm), `roll_2mm_*`, `roll_1mm_*` of [film_causes](../film_causes/RULES.md), starts 0.79, 0.80, 0.81, to 1.25 s |
| three without it | start 0.80 at 4, 2 and 1 mm |

- The times without the option are those recorded in `film_causes/summary.json`. The program is a later one, so the three runs without the option must give the recorded time again,
  within 0.1 ms: the program looks every 6.24 ms, so that means the same look.
- **Time of release:** first oil seen 12 mm beyond the film, as in film_causes. Both times of a ratio come from the same looks and are used as they are; one look is 2 % of 0.3 s.
- A run that the program stops after the first release counts. A run that stops before it, or loses oil without any seen thrown off, has no time.

| part 1 says | when |
| --- | --- |
| **holds much longer** | in all six cases at 2 and 1 mm the first release comes at least **1.5 times** later than without the option, or not by 1.25 s |
| **does not** | in one of the six it comes earlier than that |
| **cannot be told** | one of the three repeats does not give the recorded time again; or a run of the six has no time and none of the others says "does not" |

**4 mm is reported, not judged.** Calculated before the run by the host model (`film_release/summary.json`), first release with the option, starts 0.79, 0.80, 0.81:

| spacing | calculated with the option | calculated without | recorded without |
| --- | --- | --- | --- |
| 4 mm | 0.86 s, holds, 0.89 s | 0.87, 1.04, 0.89 s | 0.730, 0.792, 0.761 s |
| 2 mm | holds, holds, 0.51 s | 0.29, 0.24, 0.27 s | 0.287, 0.293, 0.293 s |
| 1 mm | holds, holds, holds | 0.32, 0.33, 0.37 s | 0.306, 0.312, 0.324 s |

"Holds" at 2 and 1 mm means to 0.6 s, the end of that calculation; at 4 mm to 1.25 s.

## Part 2: harm, 12 runs

`splash_4mm`, `mixed_2mm`, `jet_032`: one run with and one without, as `run.py` of the small set makes and reads them. `tank_h40`: with and without in the memory orders 0, 1 and 2,
with the tool of [still_water](../still_water/RULES.md).

The limits are those of `validation/metrics/small_set/cases.json`, none changed. For each check, in this order:

| without | with | the check says |
| --- | --- | --- |
| outside the limit | anything | nothing; both values are reported |
| inside | inside | no harm |
| inside | outside | **harm** |
| anything else, such as no value | | cannot be told |

- **What already fails without the option** and so can show no harm here: the force of `jet_032` (1.60, limit 0.95 to 1.05) and the fastest particle of `tank_h40`. Whether they get better
  or worse is reported.
- **A run that the program itself stops** (speed guard, or a value that is no number) while the one without is whole is harm. A run that was ended from outside or by its time limit, or that
  could not be read, cannot be told.
- **`mixed_2mm` starts from a saved state made without the option, and the program refuses to go on from it with the option:** the option is part of the case. The run with it starts from
  a copy of that state with the same liquid, bit for bit, and the option written into its case, as in [half_map](../../M1-115/half_map/RULES.md). So its densities were evened out until 3.0 s, and
  2.7 ms with the option is short: this case shows a quick break, not slow harm.

### `tank_h40`: what can carry a word

The order of the particles in memory alone changes the mean speed of the fastest particle from 65 to 377 mm/s without the option, 5.8 times (still_water). So **no comparison of speeds carries a
word**; they are reported for each order.

| figure | how it is judged |
| --- | --- |
| `worst_pressure_error_pct`, at most 2 | by the **middle one of the three orders**, with against without. In eight orders without the option it was 1.58 to 2.003 %, once just above the limit, so one order alone can miss it by chance |
| `none_lost` | by every order: harm if an order with the option loses liquid and that order without it loses none |
| `fastest_mm_s` | reported only |

## The word

| word | when |
| --- | --- |
| **rejected** | part 1 says "does not", or a check or a stop of part 2 says harm |
| **kept** | part 1 says "holds much longer", every check of part 2 says no harm or nothing, and the GPU tests of the option passed |
| **cannot be told** | anything else |

- The three GPU tests of the option (`tests/suction_evening.rs`) run first on the card. If they do not pass, the option on the card is not the one described and the word is "cannot be told", whatever
  the runs say.
- A case that cannot be told is never a pass.
- **If part 1 says "does not", part 2 is not run:** it could not change the word.
- "Kept" means: the option stays as an opt-in and the planner may have the whole small set judge it. It does not put the option into the locked scheme. "Rejected" means: option and kernels are
  taken out again, or the planner names what else is to be tried.
- One run each, except `tank_h40`. A kept option has passed these cases, not been shown harmless.

## Changes

**2026-12-20, after the review of PR #314 and before any run.** No limit, no case and no word above is changed.

- **If the GPU tests of the option do not pass, no film run is made and the second lease is not taken:** the word is "cannot be told" whatever the runs say. Going on (`--go-on`) runs the tests again;
  the log of the failed ones is kept as `gpu_tests.failed_<n>.log`.
- **A record that cannot be read** is read as a run that stopped, and the run is made again when the series goes on. It is never harm.
- **An error nobody foresaw is no word:** script and launcher end with 5, and the result of an earlier judge is taken away first.
- **The option counts both ways:** a record made with the option is not taken for a run without it, nor the other way round.
- **Program, tool and test program must tell the same revision,** also when they are handed over by hand.
- The kernel decides on the two density differences instead of the two pressures. It is the same rule, since the pressure is the difference times the square of the sound speed; without a product in it
  both sides of a pair decide alike also where the sum is within rounding of zero.

## The card

- One RTX A2000 through `gq`, GPU 2 or 4. **No time is judged,** so other work on the card does no harm, and nothing here says what the option costs in speed.
- **Two leases:** 1 GB for the GPU tests and part 1, about 15 min; the whole card for part 2, about 45 min. Part 2 would also be valid on a shared card, but there the jet and the tank took two
  to four times as long, which would pass one hour.
- Estimates from earlier runs: 1 mm to 1.25 s about 80 s, 2 mm about 20 s, 4 mm a few seconds; `splash_4mm` 137 s, `mixed_2mm` 123 s, `jet_032` 358 s, `tank_h40` 192 s.

## What is kept

The record of each film run has its last layer. `splash_4mm`, `mixed_2mm` and `jet_032` keep their states in the form that `scripts/render_2d_slices.py` reads, `tank_h40` the states of the
tool. The judge draws slices of them; a picture that fails changes no word. Raw output stays outside git, with the SHA-256 of each record in `result.json`.
