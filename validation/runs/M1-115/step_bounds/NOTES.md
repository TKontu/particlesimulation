# How much can each M1-115 step save at most, and how fast is fast enough for FZG?

LLM-built (R26/A56 executor), not expert-reviewed. Counted from stored states and records of one run; **no GPU was used and no solver code changed. A bound is not a gain.** All figures: [summary.json](summary.json).

## Answer

1. **Restoring the memory order is the only step whose bound is large: up to 3.0 times on mixed oil, about nothing on a fresh start.** It rests on a correlation until the queued order test has run.
2. **Skipping wall-map reads out of reach comes next.** 87 % of the reads do nothing. What that is worth depends on a stage share nobody has measured.
3. **List reuse is worth at most 4 to 13 %** at the recorded list shares, and longer lists can eat all of it.
4. **Proposed exit target: 2.8 million fluid-particle-steps per second on mixed oil** (2.2 times today's 1.28 million). It puts half a second of the first churning-loss point at 1.0 mm within one day on one A2000.

## The bounds

"Fresh" is the start of `base_2mm`, "mixed" its state at 3.0 s. A gain of 1.10 means 10 % more steps per second. f, m and p are the shares of the step spent in the list stages, in reading wall maps and in the pair loops.

| step | bound, fresh | bound, mixed | rests on | build it if the A55 profile shows |
| --- | --- | --- | --- | --- |
| 3. Cell-ordered state | none to speak of | **2.97** | measured step times (264 and 783 us per 1000 particles); **assumed** that order is the whole cause | the order test confirms the cause |
| 1. Fewer wall-map passes | 1 / (1 - 0.87 m): 1.10 at m = 10 %, 1.21 at 20 % | the same | reads counted; **assumed** that time follows reads; m not measured | m of at least 5.5 % |
| 2. List reuse, skin 0.2 | 1 / (1 - 0.75 f): 1.11 (M1-096 share), 1.04 (M1-095 share) | the same formula; f not measured | speeds and pairs counted; f from a small ring case | f of at least 6.4 %, **and** p below 3.1 f |
| 4. Half-precision map | 1 / (1 - m / 2): 1.05 at m = 10 %, 1.11 at 20 % | the same | half of the map bytes (956 to 478 MB); **assumed** that time follows bytes | for speed, m of at least 9.5 %; for memory, nothing |
| 5. Adaptive time step | 1.10 | 1.015 | arithmetic on the step formula and the largest speed | drop it |

- "Build it" means: the bound reaches the 1.05 that M1-115 asks of a step it keeps. It is necessary, not sufficient.
- **Recorded shares.** f is 13.2 % (M1-096) and 5.4 % (M1-095), both from the ring case with 26 688 particles, guard read on every step. The same records cannot give m: map reading sits in two stages that also hold the pair loops, together 85 % and 66 % of the step. If all of that were map reading, the reach test would give 3.9 and 2.3. That is a ceiling on paper, not an expectation.
- **Step 5 gives nothing for FZG.** There the step is already set by the tip speed of the gear (bound 1.00 at every point).

## The exit target

**Target: at least 2.8 M fluid-particle-steps/s from the 3.0 s state of `base_2mm`, with the parity checks of M1-115 passed.**

How to measure: 2000 steps on one A2000, nothing else on the card, clock logged, two repeats within 2 %. That takes 4 minutes per run at the target and 9 today. The time includes every sort; if sorts are more than 2000 steps apart, one sort is added in proportion.

Hours on one A2000:

| | today, mixed | looser | **proposed** | stricter | today, fresh |
| --- | ---: | ---: | ---: | ---: | ---: |
| rate [M/s] | 1.28 | 2.0 | **2.8** | 3.6 | 3.59 |
| oil distribution OP-03, 1.0 mm, 1 s | 13.5 | 8.6 | **6.2** | 4.8 | 4.8 |
| churning loss OP-11, 1.0 mm, 0.5 s | 51 | 33 | **23** | 18 | 18 |
| OP-11, 1.0 mm, 1 s | 102 | 65 | **47** | 36 | 36 |
| both points at 2.0, 1.5 and 1.0 mm (OP-11 for 0.5 s) | 79 | 50 | **36** | 28 | 28 |
| the same without 1.0 mm | 14.0 | 8.9 | **6.4** | 5.0 | 5.0 |
| part of the slow-down to win back | 0 | 55 % | **82 %** | 97 % | 97 % |

- **Can it be reached?** Within the bounds, yes, by step 3 alone if memory order is the cause: its bound is 3.79 M. If the order test says no, steps 1 and 4 would have to carry it, and map reading would have to take at least 58 % of the mixed step. Nothing recorded suggests such a share.
- **Stricter, 3.6 M:** saves 5 more hours on the 1.0 mm churning point. It needs an almost perfect cure, or step 3 plus one more step that works.
- **Looser, 2.0 M:** likely to come sooner, but the 1.0 mm churning point takes 33 h instead of 23.
- **If it is missed:** the performance work ends when steps 1 to 4 each have a record (kept, rejected, or not worth building by the table above). No new step is opened. The rate reached goes into the hours above, and the operator chooses between starting FZG without 1.0 mm (14 h even at today's mixed rate) and paying for 1.0 mm.

**Basis of the hours.** Particles and steps come from the M1-111 cost model, which gives 30 to 40 h for OP-11 at 1.0 mm and 1 s because it uses rates of young runs. At 1.0 mm the rate is divided by 1.20, the measured loss from 344 thousand to 808 thousand particles on a fresh start; FZG has 755 thousand. M1-036 names no spacings; 2.0, 1.5 and 1.0 mm and the 0.5 s are those of the M1-111 notes. **Not known:** how fast FZG oil mixes. The hours assume the mixed rate throughout.

## 1. List reuse

A list built with a skin stays valid until something has moved half the skin. The fastest oil (8.4 m/s, at the disc) moves 0.029 spacings per step.

| skin [spacings] | steps per build | leaving out the fastest 1 % | list length | longest list |
| ---: | ---: | ---: | ---: | ---: |
| 0.05 | 1 | 5 | x 1.05 | 129 |
| 0.1 | 2 | 10 | x 1.10 | 135 |
| 0.2 | 4 | 19 | x 1.22 | 148 |
| 0.3 | 6 | 28 | x 1.35 | 163 |
| 0.4 | 7 | 38 | x 1.48 | 178 |
| 0.5 | 9 | 47 | x 1.61 | 196 |

- **A few particles set the pace.** Half of the oil moves slower than 0.03 m/s; 0.3 % is faster than half the top speed. Leaving out the fastest 0.1 % hardly helps (6 steps instead of 4 at 0.2).
- **The rule is cautious.** Fast neighbours travel together. Followed along straight lines, no pair is missed for 18 steps at a skin of 0.2, although the rule allows 4.
- **It changes little.** Four steps per build already save 75 % of the list stages; more steps can only add the last quarter.
- **Longer lists cost more than they save if the pair loops are heavy.** At a skin of 0.2 the saving is gone once the pair loops take 41 % of the step (M1-096 share) or 17 % (M1-095), if their time grows with the list. A skipped neighbour costs less than a used one, so the true limit is higher.
- **Pool.** No list reaches 256. The pool of 128 entries per slot is too small from a skin of 0.4 on.
- The speeds at 0.15 to 2.25 s give the same steps per build within one. At 0.075 s, while the disc still speeds up, it is up to 15.
- The particle shift adds to the movement: 1 % for half of the fast particles, at most 28 %. It is not in the table, which is therefore slightly generous.

## 2. Wall maps

Share of the oil near enough (6 mm) for a wall map to act on it:

| wall | 0.075 s | 0.30 s | 3.0 s |
| --- | ---: | ---: | ---: |
| housing | 23.0 % | 23.8 % | 24.0 % |
| disc | 1.4 % | 1.4 % | 1.3 % |
| collector tank | 5.3 % | 5.9 % | 5.8 % |
| out of reach of every wall | 70.7 % | 69.3 % | 69.3 % |
| reads a reach test skips | 87 % | 87 % | 87 % |
| reads a bounding-box test skips | 63 % | 63 % | 63 % |

- The skipped shares allow one map cell of safety, because a read between two nodes can still give a value there.
- A bounding box cannot skip anything for the housing: all oil lies inside it. The distance to the six walls can.
- **Launches:** 15 per step today (5 passes, 3 walls), 5 with one launch for all walls, 3 if passes at the same place of the particle share one read.
- **Reads of the map per particle and step:** 15 today, 2.0 with the reach test, 1.2 if passes also share reads. Position reads fall from 420 to 140 to 84 bytes.

![Oil at 3.0 s](slice_3s.png)

Left: for half of all particles the typical neighbour lies about 23 000 or more places away in memory; the calm lower bath kept more of its order. Right: only the oil along the walls needs a map.

## 3. Order in memory

Measure as in [STEP34_PREP.md](../../M1-035/STEP34_PREP.md): memory lines touched per particle (2.5 at the start, 39 at 3.0 s, 1.6 in cell order).

We sorted the particles on paper at one moment and let the recorded motion carry them to a later one:

| from | steps | lines after the sort | lines then | without a sort |
| --- | ---: | ---: | ---: | ---: |
| 2.95 s | 7 293 | 1.7 | **2.1** | 39 |
| 0.225 s | 11 000 | 1.6 | 2.0 | 4.3 |
| 0.30 s | 66 000 | 1.6 | 6.4 | 11 |
| 2.25 s | 110 000 | 1.6 | 12 | 39 |

- **Order is lost slowly.** 43 % of the particles are in another cell after 7 293 steps (half after about 9 500, by straight lines), but neighbours move together, so the lines hardly grow.
- **One sort every 1000 steps is plenty.** The loss between sorts is then below 1 % of a step.
- **A sort may be expensive.** At one per 1000 steps it costs 1 % if it takes as long as 10 steps, and still pays on mixed oil below about 1 900 steps.
- The time in cell order (266 us) comes from the line fitted in STEP34_PREP.md. It cannot tell a fresh start from cell order (264 us), hence "none to speak of".

## Checks

- **Premises hold** at `1c380eb`: solver and kernels are those the item was read from, except for a test file. One rebuild per step without a skin (`wcsph.rs:1697`); five map launches per wall and step (`wcsph.rs:1858` twice, `1891`, `1959`, `2319`), plus two on every 100th step for the density reset.
- **Pair counts agree.** First build: 33 750 564 counted, 33 750 564 recorded. At 3.0 s: 31 935 800 counted. The record holds only the largest of all steps, 34 489 396 at 0.006 s; the later count must lie below it and does (longest list 122, largest recorded 126).
- **Memory lines agree** with STEP34_PREP.md (39.3 at 3.0 s, 4.3 at 0.30 s).
- A file with another checksum is refused, and so is a first build whose pairs differ from the record.

## Limits

- One run, one geometry, one spacing. FZG has gears, more wall per oil and higher speeds relative to its size.
- Early states exist only as frames: places and speeds, no directions. So pairs on straight lines are followed at 3.0 s only.
- A frame does not name the slot of a returned particle. We place it after the row before it: right for 99.88 % of the rows at 3.0 s, else at most 14 slots off.
- Straight lines ignore pressure and the shift. The 18 steps are an estimate.

## Repeat

```bash
python3 validation/runs/M1-115/step_bounds/test_step_bounds.py
/work/gpuqueue/bin/gq run -c cpu:8 -e 5m -n "step bounds" -- python3 validation/runs/M1-115/step_bounds/step_bounds.py /work/particlesimulation/.agent-runs/R26
```

About 30 s. It holds one saved state at a time. The states stay outside git; [summary.json](summary.json) lists their SHA-256. Unwired by design: the reader is the decision on the order of the M1-115 steps and on the exit target.
