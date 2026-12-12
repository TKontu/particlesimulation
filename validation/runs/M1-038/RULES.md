# M1-038: rules, fixed before any full run (R25/A21)

LLM-built (R25/A21 executor, Claude); no expert has reviewed it. Question: what lets liquid into the housing side walls in long gear runs, and does an existing setting prevent it?

## Known when this was written

- **Saved frames of M1-009** (`offline.json`, seven per run, no particle id, so no particle can be followed and entry speed is not known):
  counts 300 and 520 at the end (1 mm), as committed. Nothing inside at 0.1 s, 10 and 6 at 1.6 s, 188 and 276 at 3.07 s (12 revolutions).
  They sit in the two flat side walls (equal numbers) and the wall x = 0, none in the floor. 83-93 % belong to a film one layer thick, mostly above the pool:
  the pool falls from 19 to about 9 mm while the film stays up to about 15 mm. None is alone. Median depth grows from 0.03 to 0.27 spacings (19 mm fill).
- **Smoke runs of 0.35 s**, 19 mm fill: base, wallnn, floor0, adami, shift and shepard are accepted by the case and were not stopped; f64 was accepted and still running.
  None had liquid in the housing. Captured: base 92, wallnn 166, floor0 494, shepard 1466, adami 1602, shift 3111. adami and shepard failed the end check on the gear (2 and 58 deep).
  The base costs 45 s of run time per revolution on the A2000.

## Working explanation, to be tested

As the pool falls, the film left on the wall is stretched. The density equation then gives negative pressure, and pair walls answer with negative pressure, which pulls the film into the wall.
Nothing marks the wall surface itself, so the pull does not stop there. If so, options that remove the pull must remove most of the entry.

## Runs

`make_cases.py`: the M1-009 1 mm case with only the named options changed. Code unchanged.

| case | change | what it does (read in kernels/wcsph.cu) |
| --- | --- | --- |
| base | none | pair walls, negative wall pressure allowed |
| wallnn | wall_pressure_non_negative true | wall side at 0 or above. The force uses the mean of both sides, so a film at negative pressure still feels about half the pull; its density also relaxes back |
| floor0 | tensile_pressure_floor_pa 0 | no negative pressure in the force, walls and liquid. The density keeps its negative pressure |
| adami | wall_pressure adami | one pressure per wall particle, may be negative |
| shift | particle_shifting 2.0 | as the dam break |
| shepard | wall_velocity shepard | wall velocity from the mean of the liquid nearby |
| f64 | precision f64 | pair sums in FP64 |
| wallnn+floor0 | both | the wall and tension settings of the dam break |
| wallnn+floor0+shift | all three | the dam break's, without its limiter and density diffusion |

1. **Half length**, 3.065929 s = 12 revolutions, 19 mm fill: the first seven. This is the first saved time with a clear count (188); at 1.6 s there were only 10.
   It has exactly half the steps at the same time step, so base must repeat the M1-009 mid frame. `analyse.py` compares every particle row.
   A difference is reported; the runs go on if the base count is within 10 % of 188.
2. wallnn+floor0 follows only if no single option passes; the triple only if wallnn+floor0 fails too.
3. **Full length**, 6.131858 s, at 19 and 27 mm: the best setting. If base repeats M1-009 exactly, the committed runs are the full baseline; if not, base is run again at 19 mm.

## Words

- **Passes**: the solver's own end check, unchanged (nothing in the housing solid, nothing deeper than one spacing in the gear). Only a full-length pass at both fills answers the item.
- **Entry against base at the same time**: none inside (0), reduces (at most half), worse (at least double), otherwise no clear effect. Two M1-009 repeats differ by at most 2 particles, but one run each is made here.
- **Best setting**: passes at half length; then fewest options; then captured mass nearest to base. If it fails at full length the next one is tried, at most two in all. If none passes at half length, no full run is made.
- **Suction is the cause** if floor0 (no pull in the force at all) gives none inside or reduces. If floor0 has no clear effect, it is ruled out.
- **FP32 is ruled out** if f64 has no clear effect.
- **Captured mass** is always stated as a ratio to base. There is no reference, so a setting that passes is not thereby more correct.

## Limits

At most 12 GPU hours on the A2000. Forecast: 2.5 h at half length, 2.5 h at full length. If the sum would pass 12 h, f64 is cut first, then shepard, and this is stated.
A run stopped by the solver is listed as stopped and is not repeated. These rules are not changed after this commit; departures are logged in NOTES.md.
