# M1-052: rules, fixed before any run (R25/A29)

LLM-built (R25/A29 executor, Claude); no expert has reviewed it. Question: does `wall_density_prescribed_velocity` ("the option", M1-047) let liquid into walls over a longer time, in the jet and in the gear case?
No default is changed here. Solver unchanged.

## Known when this was written

- All results of M1-047 and M1-038. Jet, most beyond a wall at once: 1 of 48000 without and 11 with the option, rising at 0.32 s. Gear, 19 mm, 12 revolutions: 188 inside the housing in `base`, 0 in `wallnn`.
- Read from the old jet tracks: the tail of the 1.2 m column is at x = 1.288 m at 0.32 s and moves at 2.8 m/s. It comes within 0.2 m of the plate at 0.36 s and reaches it at 0.43 s. The splash reaches the far tank ends at about 0.43 s.
  So the old case cannot run much longer as a jet. No run of this item has been made, not even a smoke run.

## Jet

Cases `jet_off` and `jet_on`: the M1-047 cases with a 2.9 m column in a 3.31 x 12 m tank, 0.96 s, three times as long. Column end 20 mm from the plate, width, speed, spacing and solver options as there. (`wall_pressure_non_negative` is on in both, as in M1-047.)

- **Still a jet** at a saved state (every 10 ms): the tail is 0.2 m or more from the plate, and the liquid within 40 mm of the axis, 100-200 mm from the plate, moves at 0.9 or more of its 0.15-0.30 s mean. Counts after the last such state are not used.
- **Same jet as before**: over 0.15-0.30 s the centre gauge differs from the old run by at most 0.05 of stagnation, and the sum of the clamped line gauges by at most 3 %. The counts of the first 0.32 s are shown side by side; they are few and chaotic, so they decide nothing.
  If it is not the same, that is reported first and the words are given for the new jet only.
- **Count**: liquid beyond any wall plane, every 1 ms, as M1-047. The limits are numbers of particles, not shares, although the new column holds 116000: the wall under the jet is the same.

| word | rule |
| --- | --- |
| kept | at most 4 at every saved time |
| not kept | 48 or more at any saved time |
| cannot be told | everything else, and a run that stops before 0.64 s without reaching 48 |

- **Levels off**: the mean count of the last quarter of 0.32 s to the end is at most 10 % or 2 particles (the larger) above the mean of the quarter before. This is stated beside the word and does not change it.
- If `jet_off` is also "not kept", the option is not the only source; both numbers are then given, and the ratio.

## Gear

1 mm, 19 mm fill, 3.065929 s = 12 revolutions: `gear_on` (the option alone) and `gear_on+wallnn` (with `wall_pressure_non_negative`). The runs without the option are `base` and `wallnn` of M1-038.

- **Passes**: the solver's own end check, unchanged (nothing in the housing solid, nothing deeper than one spacing in the gear).
- **Entry against the run without the option at the same time**, words of M1-038: none inside (0), reduces (at most half), worse (at least double), otherwise no clear effect.
- **Word**: *kept* if it passes at 12 and at 24 revolutions at 19 mm. *Not kept* if it fails at either. *Cannot be told* if a run stops, or if it passes at 12 and the longer run is not made.
  A failed or stopped run at 27 mm makes it "kept at 19 mm only".
- **Old runs still valid**: `gear_base`, 1.5329645 s (exactly half the steps at the same time step), must repeat every particle row of the middle frame of the M1-038 `base` run. If not, `base` and `wallnn` are run again before any comparison.

## Not only the total

For every gear frame and for the last jet state: how many are in a film (no liquid 1 to 3 spacings further out within 1.5 spacings sideways, as M1-038), how deep, at which wall, where, how many are deeper than half a spacing.
In the gear also the closest liquid to a housing wall. Equal totals are not called "the same" unless film share and place agree too. In the jet, with ids: how many different particles, how many come back out, and how long they stay.

## Order and cut

One run at a time on the leased A2000: `gear_base` piece, 0.03 s smoke of both jets, `jet_on`, `jet_off`, `gear_on`, `gear_on+wallnn`; then 24 revolutions at 19 mm for each setting that passed (option alone first); then 27 mm, 24 revolutions, for the passing setting with the fewest options.

- **Limit 8 h of device time in all.** The piece gives the time per gear revolution, the smoke the time per jet step. A run starts only if time used plus its forecast stays under 8 h (27 mm: 3.6 times a 19 mm run, as M1-038).
  If not, it is cut and named, and the next one in the order is tried.
- If the forecast says that both jets and both 12-revolution runs do not fit, the jets are shortened to 0.64 s.
- A run stopped by the solver is a result. It is not repeated with another setting.

## Captured mass

Given as a ratio to the run without the option. There is no reference, so no ratio counts for or against the option.

## Proposal

The option may be proposed for the M1-032 stack only if the jet word is "kept" and a gear setting is "kept"; then with the wall pressure setting that was kept. Otherwise the proposal names what must be fixed first.

These rules are not changed after this commit; a departure is logged in NOTES.md.
