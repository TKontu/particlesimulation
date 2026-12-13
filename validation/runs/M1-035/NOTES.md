# M1-035: the verdict program, before any long run

LLM-built (R25/A43 executor, item M1-066), not expert-reviewed. No simulation was run. No flow of the splash case was computed.

## Answer

- `verdict.py` turns the run records into flow, steadiness, uncertainties and one of the three words of the [rules](../M1-050/RULES.md). [RUNPLAN.md](RUNPLAN.md) says how to run M1-035.
- **The other housing size cannot run at 3 mm:** the solver refuses the case. The planner decided that this test runs at 2 mm ([rules](../M1-050/RULES.md), Changes, 2026-12-13).
- Nine stored 4 mm records: each "does not count", with its reasons. Read again on 2026-12-13 (M1-067): still so, now also because they do not say how much oil is inside the housing walls. seen: [stored_4mm.json](stored_4mm.json). The killed and resumed run and the continued run read the same as the one that never stopped.
- 42 tests on made-up records. `broken_versions.py` breaks the program in 76 places, one at a time; the tests catch all 76.

```sh
python3 validation/runs/M1-035/test_verdict.py
python3 validation/runs/M1-035/broken_versions.py
python3 validation/runs/M1-035/made_up.py OUT && python3 -I validation/runs/M1-035/verdict.py OUT/*.json   # a full set, made up, "agrees"
```

## Where each rule finds its number

Fields of the record under `scene`; `c` is `scene.circulation`, `case` is at the top.

| rule | field |
| --- | --- |
| flow, blocks | `c.series` (time, counted), `case.spacing_m` |
| level at the near wall | `c.levels`, gauge `near_wall` |
| ledger on every step | `c.ledger_closes_every_step`, `c.ledger` (`max_abs_residual`, `steps_not_closing`, `steps_checked`), `c.ids_unique` |
| pool never empty | `c.ledger.emit_deficit`; in practice the solver ends with an error and writes no record, so the run is missing |
| liquid inside the tank or its walls at the end | `fluid_inside_bodies_end`, the tank: everything inside its outline |
| no particle leaves the housing | `c.ledger.max_escaped`: beyond the outer edge of the wall particles, three spacings outside the housing |
| liquid inside the housing walls at the end | `fluid_inside_housing_walls_end.inside`, since [M1-067](../M1-067/NOTES.md); a record without it does not count |
| a run that stops | `c.stopped`, `steps_done` |
| same geometry, scheme, sound speed | `case` |

No field is missing any more.

Saving, resuming and a later end work together as the README says, by the code and the M1-063 records. A run writes its record only at its end. So the plan ends the first leg at 0.3 s to have something to look at.

## Points the rules left open

Points 1, 2 and 4 are decided by the planner (LLM, supervised round 43) and noted in the rules. The other readings are accepted as they are.

The program names its reading of each point in its output. Unless stated, the reading is also the proposal.

1. **Housing test at 3 mm: decided 2026-12-13.** The window must stay 9 mm below the ceiling; in the 260 mm housing it has 6.6 mm. The solver refuses the case. Lowering the axis by the 2 mm the rules allow does not help,
   because the level must be whole layers. The test runs at 2 mm, against Q(2).
2. **A flow of zero: decided 2026-12-13.** Q(1.5) = 0 gives U_in = 0, and the tests are not needed.
3. **The test without return** has no rule for U_stat, for steadiness, or for a run where 192 mL take longer than 3 s. Reading: 8 equal blocks of its own time; no steady test; go on to a later end.
4. **The 3 mm run is missing or does not count.** It is not required, but the spacing of the tests depends on it. Decided 2026-12-13: the tests run at 2 mm.
5. **The level test.** Reading: the drop is the near_wall level at t = 0 minus its mean in the steady window, and the test must match it to 0.1 mm.
6. **30 %** is taken of Q(2). The combined U_stat is the root sum of squares of the two runs.
7. **One run steady over 1-3 s, another only over 3-5 s.** Reading: both count, each with its window named.
8. **Two records of one case** give "cannot be told", so that no run is dropped silently.
9. **Different code revisions** are named, not refused.

Smaller readings (interpolation between rows, holes in the series) are in the output only.

## Checked at rest, without a device

Every case of `make_cases.py` at 3 and 2 mm with `--init-only`: no liquid inside a wall and the stated level. The only one refused was the housing test at 3 mm, which is no longer written. The scheme settings were not part of this check.
