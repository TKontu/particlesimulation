# M1-080: rules, fixed before any run

LLM-built (R26/A9 executor), not expert-reviewed. A later change needs a dated note at the end.
Known when this was written: the results of M1-001, M1-052, M1-055, M1-056 and M1-079, the host check of the formulas ([premises.json](premises.json)) and the
device tests. No flow has been computed with the map.

## The wall model under test

`wcsph.exact_wall_map`, off by default: no wall particles; S, G, L, M and the distance to the wall are read from one map per body. Form and settings are those of
M1-079 (nodes half a spacing apart, linear interpolation, sharp wall). Nothing is tuned: no factor, no guard, no weight of the liquid column beside the wall.

## Checks and limits

Every limit is one the project already has. A case is the committed one plus the option; the comparison is the same case with wall particles.

| check | case | limit | from |
| --- | --- | --- | --- |
| still water | `tank_h40`, 1.5 s | pressure at three depths within 2 %; fastest liquid at the end at most 9.9 mm/s; mass kept and all liquid in the tank | M1-001 |
| ring | M1-056 "new", 4 and 2 mm | drag D in the first 14 ms 0.75 to 1.25 **at 2 mm**; no oil more than 0.5 spacings behind a wall, at any of 200 saved times, both spacings. D at 4 mm is reported, not judged | M1-056 |
| jet | M1-052 `jet_on`, 0.96 s | at most 4 particles behind the plate at once (48 or more: not kept; between: cannot be told); wall gap below 0.0265, pressure layer below 0.065, force on the wall 1 +- 0.05, each read as in M1-055 with its half range | M1-052, M1-055 |

- **Which jet decides.** M1-055 ran `jet_on` (density rate of M1-047) plus a rule that goes by the distance to each wall particle. The map refuses that rule, so `jet_on` without
  it is the jet of M1-055 that can be run, and it decides. `jet_off` (full density rate) is run too, **for information only**: it cannot turn a "not kept" into a "kept".
- **Comparison.** Jets: the stored M1-052 runs. Tank and ring: run again with wall particles on the same card and build, which also shows that the option off changes nothing: the
  ring records must equal those of M1-056 in every field that is not a time, a path, a revision or a memory size.
- **A stop** (speed limit, non-finite state) is a result and is not repeated, unless the cause is a bug. Then the bug is described, fixed with a test, and all three checks run again.
- All checks run even if the first fails. One run per setting.

## Cost

Time per step and device memory, map against wall particles, same card and build, one after the other: tank and ring from the runs above, jet with 0.05 s of both. Another
job may share the card; that is written beside the numbers. Size of the maps of these cases and of the 2 mm splash case from `map_size`.

## Forecast

- **Still water passes.** Leaving out the weight beside the wall lets the lowest layer sink by about 0.05 spacings at the floor; that is below 2 % in pressure.
- **Ring at 2 mm: D 0.65 to 0.85, on either side of the limit.** With wall particles it was 0.753, and friction is nearly the same sum. 4 mm: 0.35 to 0.50 (0.42 with wall particles).
  Oil stays out of the walls.
- **Jet: fewer particles in the plate than with wall particles (93 at most), but 4 is not certain.** The smooth wall removes the gaps between wall particles; the half density
  rate that lets them in stays. Wall gap and pressure layer are kept, as with `jet_on`; the force is 0.95 to 1.0.
- `jet_off`: wall gap and layer not kept, as with wall particles (0.053 and 0.131).

## Device time

About 2.5 h: two jets of about 45 minutes, the rest minutes. At most 6 h.

## Notes added later

- 2026-12-14, after the still-water run failed: two additions to find the reason, no limit changed. `posthoc.py` (host only) gives the first acceleration of still water
  on its lattice. `still/` repeats the same still-water case and saves where the water is; it is the same setting, not another try.
- 2026-12-14: main was merged after the runs (tension control, M1-078). The runs belong to revision 077b614.
