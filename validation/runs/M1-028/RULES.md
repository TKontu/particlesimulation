# M1-028: rules, fixed before any pressure level of the reference run was compared (R25/A11)

LLM-built (R25/A11 executor, Claude); no expert has reviewed it. Question: does the stored DualSPHysics run of M1-020 lie inside, above or below the measured
sensor-1 band (Lobovský et al. 2014, Fig. 20, H = 300 mm, 100 tests) from 10 to 88 ms after arrival, beside our 5 mm ensembles of M1-021?

It is one run at one resolution (5 mm), without spread, 2-D, against our thin periodic slab. **The accepted peak metric has failed for both codes.**
Agreement of the later part would not be a pass of it.

## What was known when this was written

- M1-020 NOTES.md: the sensor-1 trace rings between about -900 and +650 mb for about 25 ms after arrival and then "settles at 0-150 mb, inside or near the band";
  first peaks of 233-664 mb over offsets 2.5-20 mm. So the reference is **expected** near the band late on. Its figure was not opened.
- M1-020 scores.json: only the arrival times per offset were printed (426.6-427.8 ms after release for 7.5-20 mm, 428.3-443.2 ms for 6.25-2.5 mm).
- M1-027: our later part is 1.67 (c0 = 50) and 1.79 (c0 = 80) times the measured median on the line probe, almost never inside the band, and the gap closes with time.
- From `probes_raw.csv.gz`: the header, the time column and the share of empty samples (`coverage.py`, same commit). No pressure value was printed or plotted.

## Which offsets count

Coverage (`coverage.py`, times after the front reaches the far wall at 428.0 ms): empty samples from 10 to 88 ms are 100 % at 0 and 1.25 mm, 92 % at 2.5, 62 % at 3.75, 26 % at 5,
3.8 % at 6.25, 0.3 % at 7.5 and none from 8.75 to 20 mm.

**Counted: 7.5, 8.75, 10, 11.25, 12.5, 13.75 and 15 mm** (7 of 17).

- Lower limit, coverage: at most 1 % empty samples from 10 to 88 ms.
- Upper limit, distance: 15 mm (3 dp) is the support radius 2h of our own wall probe. A point further out lies outside the fluid that our probe averages.
- For orientation: the last fluid particles stay about 1.8 dp = 9 mm off the wall line, ours about 0.5 dp = 2.5 mm off the wall face. The point that sits at the same distance from
  the fluid as our wall probe is therefore near 6.5 mm, at the lower end of the counted range. No single offset is called the right one.

All 17 offsets are reported. The range over offsets is a dependence on probe position, not an uncertainty of the run.

## Arrival and alignment

- M1-027's rule: the first sample above 500 Pa is the arrival, and it is put on the measured median's 500 Pa crossing, 427.75 ms after the gate signal.
- Arrival is taken **once for all offsets**: the median of the arrivals of the 7 counted offsets. It is one impact, and a late arrival at a sparse offset is a gap in coverage, not a later impact.
- Sensitivity: arrival per offset; M1-027's shifts to the earliest and latest 2.5 % of the tests; no alignment (release = gate signal).

## Empty samples and negative pressure

- Main: empty samples count as zero, as in M1-027. Beside it: empty samples as missing, that is the mean over the samples with fluid divided by the mean of the measured median
  at the same samples, and shares over the samples with fluid. If the two differ by more than 0.05 in the mean ratio, the offset is marked as not readable as a level.
- Negative pressure keeps its sign and counts as below the band. Its share is reported.

## Windows

- M1-027's, unchanged: 0-5, 5-10, 0-10 and **10-88 ms** (the question), and its bins for the ratio against time.
- The ringing lasts about 25 ms by M1-020. So 10-88 ms is also split at the next bin edge: **10-30 ms (ringing)** and **30-88 ms (settled)**. The same split is applied to our runs.
- M1-027's 5 ms running mean stands beside the raw result, to separate the level from the oscillation.
- Sensitivity: later part from 5 or 15 ms.

## Words

- Agreement, from the share of time inside (raw, M1-027): **agrees** at 95 % or more, **partly** from 50 to 95 %, **disagrees** below 50 %, always with "one run".
- Position of one offset in one window: **inside**, **above** or **below**, whichever holds for at least 50 % of the time; **mixed** if none does.
- Position of the run in one window: the position that all 7 counted offsets share, in the raw and in the smoothed signal.
- **Undecided by ringing**: raw and smoothed positions differ, or the raw one is mixed. **Undecided by offset**: the counted offsets do not share one position.
  **Undecided by alignment**: a sensitivity alignment changes the position at a counted offset.
- Against our runs: the reference mean at every counted offset below the lowest, or above the highest, of our 10 full-window 5 mm runs (3 at c0 = 50, 7 at c0 = 80; both probes) in the same
  window is "lower" or "higher than ours". Anything else is "not separated from ours". This is one run against ensembles, so no interval is given.

## Which result supports which reading

| result | reading |
| --- | --- |
| above in 10-88 and 30-88 ms, not lower than ours | The excess is shared. Strengthens M1-027's "common to this kind of SPH model" and equally every cause both setups share (instant release, no side walls, no air, incoming flow). Does not show which |
| above in both, but lower than ours | Partly shared: a common part and a part of ours |
| inside in 10-88 and 30-88 ms, and lower than ours | The excess is ours (solver or setup). Name one difference to test first |
| inside in 30-88 ms only, 10-88 ms undecided, and lower than ours in 30-88 ms | The settled excess is ours; before 30 ms no statement |
| below in 30-88 ms | The reference disagrees too, on the other side. Our excess is not shared, but the reference is no support for the band either |
| undecided in 30-88 ms by offset, ringing or alignment | Undecided. No cause is strengthened or weakened |

An inside position with the share between 50 and 95 % is "partly" and is written so.

**Dependence on offset (DBC gap).** The mean of each window is shown against offset. If it changes over the counted offsets by more than the half width of the measured band (as a ratio to the
median), the wall value cannot be read from these probes, and the difference to our wall probe may come from position alone. If it changes by less, position within 7.5-15 mm does not explain the
difference; the gap itself, where there is no fluid, stays unmeasured. No value is extrapolated to the wall.

Nothing here is a pass or fail. These rules are not changed after this commit; a departure is logged in NOTES.md.
