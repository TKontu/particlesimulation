# First run of the steady jet and the falling cubes (M1-118)

LLM-built (R26 planner; cases by R26/A62), not expert-reviewed. All figures: [summary.json](summary.json), with the SHA-256 of the raw records. Raw output: data folder, `validation/runs/M1-118/jet_fall_cases_first_run`. Cases and limits: [CASES](../../../metrics/small_set/CASES.md), sections 12 and 16.

Program `9a6c8d4`, one RTX A2000 12 GB (GPU 4) with nothing else on the card, one lease, one run per case, 2026-12-20.

## Result: 5 of 6 checks pass; the pressure read at the plate is too high

**`fall_4mm` passes** all three: excess of folded oil 1.63 percentage points (limit 3.0), no clumps, no oil in a wall. The margin is smaller than in the run of [M1-096](../M1-096/NOTES.md) that resets the density more strongly (-0.0002).

**`jet_032` misses its force limit:** 1.599 times the momentum flux of the jet, limit 0.95 to 1.05. Clumps and liquid behind the plate pass.

**The force on the liquid is right; the pressure read at the wall is not.** [plate_force.py](plate_force.py) also takes the force from the momentum the liquid loses, from the 321 stored states:

| force over momentum flux, exact 1 | 0.10 to 0.15 s | 0.15 to 0.30 s |
| --- | ---: | ---: |
| from the momentum the liquid loses | 0.994 | **0.9995** |
| from the pressure at the plate, all readings | 1.351 | **1.323** |
| the same, negative readings set to zero (the judge's figure) | 1.513 | **1.600** |

- So about 0.32 of the 0.60 is pressure that reads too high on average. The rest comes from the judge's rule: 29 % of the readings are negative, and it sets those to zero.
- The jet of [M1-106](../M1-106/NOTES.md) read 1.015 the same way. It had no density reset, no lattice correction of the wall map and no dissipation along the wall normal only, and it did not allow negative wall pressure (`wall_pressure_non_negative`, floor 0). **Which of these does it is not known.**
- The pressure limits of `dam_5mm` are read by probes too. Whether the same error is in them was not checked.
- Loads on gears and disks come from the sums over the wall (`body_loads`), not from probes; this run does not test them.

**GPU tests of `gpu_dam_break_states.rs`:** two pass, one fails on the last digit of a probe pressure. The card sums it in no fixed order, so the test asked for too much; corrected in PR #287.

| jet on a plate, 0.32 s | falling cubes, 2.0 s |
| --- | --- |
| ![Jet on a plate, 5 mm, at 0.32 s](slices_jet.png) | ![Falling cubes, 4 mm, at 2.0 s](slices_fall.png) |
