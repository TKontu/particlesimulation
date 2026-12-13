# M1-038: liquid inside the walls in long gear runs

Executor R25/A21. Runs, analysis and text are LLM-built; no expert has reviewed them. Rules: `RULES.md`, committed before the full runs; one departure in `DEPARTURES.md`.
Solver unchanged, revision b9210c9. 1 mm spacing, c0 = 20 m/s, RTX A2000. All options were accepted by the case.

## Answer

- **What enters:** a film one particle thick, left on the side walls as the pool falls. It sinks in slowly, and the count rises from frame to frame.
- **A setting that passes:** `wall_pressure_non_negative: true`. Over 24 revolutions nothing is inside the housing or the gear at the end, at both fills (M1-009: 300 and 520 in the housing).
- **It changes the captured mass a lot:** 2.24 times the baseline at 19 mm and 1.21 times at 27 mm. Nothing here shows which is right, so this is a proposal and not a new default.
- **Cause: negative pressure where liquid meets a pair wall.** Not settled: whether the pull in the force or the density rule at the wall matters most. The committed test for the pull gave a misleading count (below).

![count, captured mass and the film at the wall](wall_entry.png)

## Premises

1. The M1-009 frames are there and give the committed counts, 300 and 520 at 1 mm.
2. Every listed option is accepted.
3. Entry starts early enough: 0 at 0.1 s, 10 at 1.6 s, 188 at 3.07 s (19 mm). Half length was used.

**The baseline repeats M1-009 exactly**: all 27 521 particle rows of the mid frame and all 709 curve rows are identical, on an A2000 against an RTX 3090. The committed M1-009 runs are therefore the full-length baseline.

## What the saved frames show (`offline.json`)

At 1 mm, 19 mm fill unless stated:

- **Where:** at the end 135 in each flat side wall (z) and 30 in the wall x = 0; none in the floor or the wall x = 81 mm. Height 10-22 mm, mostly 11-16 mm, while the pool has fallen from 19 to about 9 mm.
- **Film:** 250 of 300 have no liquid further out from the wall (487 of 520 at 27 mm). Median 15 liquid neighbours; none is alone.
- **Growth:** 10, 188, 230, 300 at 6, 12, 18 and 24 revolutions. It grows in every run but not at a steady rate. Median depth goes from 0.03 to 0.27 spacings, largest 0.62. Speed is a fraction of a mm/s.
- **Not known:** the frames have no particle id, velocity direction, density or pressure. No particle can be followed, so entry speed and whether a given particle comes back out are not known.

## Half length, 12 revolutions, 19 mm fill (`summary.json`)

| case | inside housing | of these in a film | inside gear (deeper than one spacing) | captured / base | end check | word by the rules |
| --- | --- | --- | --- | --- | --- | --- |
| base | 188 | 174 | 36 (0) | 1 | fails | |
| **wallnn** | **0** | 0 | **0** | 0.99 | **passes** | none inside |
| f64 | 188 | 174 | 36 (0) | 1.00 | fails | no clear effect |
| adami | 264 | 238 | 48 (22) | 1.27 | fails | no clear effect |
| shift | 162 | 143 | 132 (0) | 3.87 | fails | no clear effect |
| shepard | 142 | 124 | 74 (9) | 1.09 | fails | no clear effect |
| floor0 | | | | | stopped: 193 neighbours, list holds 192 | stopped |
| floor0_nb384 (departure 1) | 187 | **0** | 0 | 1.75 | fails | no clear effect |

The combinations were not run: by the rules they follow only if no single option passes.

## Full length, 24 revolutions

| case | inside housing | inside gear | captured, g | M1-009 captured, g | ratio | closest liquid to a housing wall, spacings |
| --- | --- | --- | --- | --- | --- | --- |
| wallnn, 19 mm | 0 | 0 | 3.34 | 1.49 | 2.24 | 0.26 |
| wallnn, 27 mm | 0 | 0 | 11.23 | 9.28 | 1.21 | 0.14 |

- **The 0.99 at 12 revolutions is a crossing of two different curves, not agreement.** At 19 mm the baseline catches 1 324 particles in the first two revolutions and then almost nothing; wallnn catches 178 there and the rest later, steadily.
- **The margin shrinks.** At 27 mm the closest liquid goes from 0.35 to 0.26, 0.17 and 0.14 spacings at 6, 12, 18 and 24 revolutions. Runs longer than 24 revolutions are not covered.
- One run per fill at one spacing. 0.75 mm was not run.

## The candidates

| candidate | result |
| --- | --- |
| (a) suction | **Supported, not isolated.** See below. |
| (b) lone particle without pressure | Ruled out as stated: none of the particles inside is alone. The film has a related weakness: nothing in it pushes back. |
| (c) FP32 | **Ruled out.** FP64 gives the same 188 and one captured particle more. |
| (d) squeezed out by the gear | Not supported: the gear is 5 mm or more from every housing wall, and 200 of 300 lie outside its tip circle. |
| (e) where the end check puts the surface | Not the cause at 1 mm: the film passes the true surface, and 14 particles are past the first layer of wall particles. But see the blind spot below. |

**Suction, by the committed rule: ruled out**, because floor0_nb384 (no negative pressure in the force) has 187 inside against 188. **That rule was badly written: it counts particles and not which ones.** Looked at afterwards (`posthoc.json`, `summary.json`):

- In the baseline 174 of 188 are in the film. With floor0 **none** is, at any saved time. The film entry is gone.
- The 187 are a different group: thick liquid with about 91 neighbours, at x = 53-65 mm near the rising side of the gear. The equal totals are a coincidence.
- floor0 also bunches the liquid: up to 232 neighbours against 128, and density down to 4.6 % below rest against 0.2 %. It removes the pull but keeps the negative density, so nothing pushes particles apart or off the wall.

Both findings fit negative pressure as the cause. `wallnn` does two things at once: it weakens the pull, and it lets the density near the wall return to rest, so the wall pushes again.
floor0 does only the first. Reading the code suggests that the second is needed as well, but no existing option isolates it, so this is an inference.

## Blind spot of the end check at 0.75 mm

20 mm is not a whole number of 0.75 mm spacings, so the wall particles at z = 20 mm start at 19.5 mm, 0.67 spacings in front of the surface the check uses.
M1-009 counted none inside that wall, but 273 (19 mm fill) and 244 (27 mm) were past 19.5 mm, about as many as in the opposite wall (260 and 266 past z = 0). Its 0.75 mm counts are therefore too low. No check was changed.

## Proposals for the planner

1. **Decide on `wall_pressure_non_negative: true` for the long gear cases** (M1-035, M1-040) before they run. It is an existing setting; no code change is needed to pass. The captured mass then needs a new baseline, and M1-009's captured figures should not be mixed with the new ones.
2. **Find out which captured mass is right**, against a reference or a spacing study. This item cannot say.
3. **Housing sizes that are whole multiples of the spacing**, or an end check that uses the wall-particle plane.

## Cost and gaps

About 7 GPU hours on an A2000 shared with other work, so run times are not a benchmark. The smoke runs of f64, the two combinations and 27 mm were cut off by a time limit; f64 then ran in full.
Not run: the combinations, shift, Adami and shepard at full length, any option at 27 mm other than wallnn, and 0.75 mm.

## Commands

```sh
cargo build --release
python3 validation/runs/M1-038/make_cases.py
python3 validation/runs/M1-038/offline.py <M1-009 runs> validation/runs/M1-038/offline.json dp1_fill19_m1 dp1_fill27_m1 dp075_fill19_m1 dp075_fill27_m1
# under a gq lease; the first argument is the leased device
bash validation/runs/M1-038/run_jobs.sh 2 target/release/particlesimulation <out>/half 3.065929 base:19 wallnn:19 floor0:19 adami:19 shift:19 f64:19 shepard:19
bash validation/runs/M1-038/run_jobs.sh 2 target/release/particlesimulation <out>/full 6.131858 wallnn:19 wallnn:27
bash validation/runs/M1-038/run_jobs.sh 2 target/release/particlesimulation <out>/half 3.065929 floor0_nb384:19
python3 validation/runs/M1-038/analyse.py <out> <M1-009 runs> validation/runs/M1-038/summary.json validation/runs/M1-038/histories
python3 validation/runs/M1-038/posthoc.py <out> <M1-009 runs> validation/runs/M1-038/posthoc.json
python3 validation/runs/M1-038/plot.py <out> <M1-009 runs>
```
A second run of `offline.py` and `analyse.py` gave identical files. Raw frames and run records are kept outside the repository.
