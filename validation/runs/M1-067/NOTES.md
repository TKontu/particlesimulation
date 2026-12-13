# M1-067: oil inside the housing walls is in the run record

LLM-built (R25/A45 executor), not expert-reviewed. No flow of the splash case was computed.

## Answer

- Every scene record now has `scene.fluid_inside_housing_walls_end`: `inside` (particles), `deeper_than_spacing`, `max_depth_m`. It only reports. The solver's own pass or fail does not change.
- **A short 4 mm splash run shows 0 particles inside the housing walls**, of 41 510. A separate count from the last frame also gives 0. seen: [summary.json](summary.json).
- **Nothing else in the record changed.** The old and the new program ran the case of [M1-063](../M1-063/NOTES.md) to 0.15 s on the same card. Of 8418 recorded values only
  times, memory, revision and names of saved files differ. The five frames and the final state are equal in every bit.
- The [verdict program](../M1-035/NOTES.md) refuses a run with more than 1 % in the housing walls, and a record without the field ([rules](../M1-050/RULES.md), Changes, 2026-12-13).

## What is measured

A particle is inside a wall when its centre lies outside the stated housing size. The depth is its straight distance to the inside of the housing, also behind an edge or corner.

## Limits

- **Thin blind spot where the housing is not a whole number of spacings.** The wall particles on the far side, the ceiling and one side then start a little inside the stated size.
  Oil in that strip is in the wall but is not counted. For the base case, from the geometry:

| spacing | far wall | ceiling | side wall |
| --- | --- | --- | --- |
| 3 mm | 1 mm | 2 mm | 2 mm |
| 2 mm | 0 | 0 | 0 |
| 1.5 mm | 1 mm | 0.5 mm | 0.5 mm |

  Proposal: the planner decides before the 1.5 mm run whether to count from the first wall particles instead. In the 4 mm run that count is 0 too.
- Only the end of the run is looked at, as for the tank. Oil that was in a wall and came out is not seen.
- The live run had no oil in the housing walls, so a count above zero is shown only by the host test (faces, edge, corner, deeper than one spacing), not by a run.

## Repeat

```sh
python3 -I validation/runs/M1-063/make_cases.py . CASES
# under a gq lease; OLD is the program built at ffc5f5d
validation/runs/M1-067/run.sh OLD target/release/particlesimulation CASES RAW
python3 -I validation/runs/M1-067/compare.py RAW validation/runs/M1-067/summary.json
```
