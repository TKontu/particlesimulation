# M1-052: does the new wall density rule let liquid into the walls?

Executor R25/A29 (Claude). Runs, analysis and text are LLM-built; no expert has reviewed them. One run per setting. Rules, cases and the counting tool were committed (0e53ca1) before any run. Solver unchanged, revision a4e712f.
"The option" is `wall_density_prescribed_velocity` (M1-047).

## Answer

**Yes in the jet. In the gear case it does so alone, but not together with `wall_pressure_non_negative`.** So by the rules the option may not join the M1-032 stack yet.

| case | setting | liquid inside walls | word |
| --- | --- | --- | --- |
| jet, 0.96 s | option on | 93 at most, 89 at the end, rising | **not kept** (48 or more) |
| jet, 0.96 s | option off | 34 at most, 26 at the end, rising | cannot be told |
| gear, 19 mm, 12 revolutions | option alone | 540 in the housing, 4 deep in the gear; without the option 188 and 0 | **not kept** |
| gear, 19 mm, 24 revolutions | option and no negative wall pressure | none | **kept** |
| gear, 27 mm, 24 revolutions | the same | none | passes as well |

- **No negative wall pressure does not save the jet:** it is already on in both jet runs. The gear result therefore does not carry over to a steady fast flow along a wall.
- **The old rule leaks in the jet too**, only later and about a third as much. M1-047 could not see this, because its run ended at 0.32 s.

![liquid beyond the wall in the jet and in the gear case](leak.png)

## Premises

1. **The old jet is too short.** Its tail comes within 0.2 m of the plate at 0.36 s. The new case has a 2.9 m column (before 1.2 m) and a tank large enough that the splash never reaches the ends. It is still a jet at the end, 0.96 s: tail 0.23 m away, speed ahead of the plate within 1 %.
   It is the same jet: over 0.15-0.30 s the centre gauge reads 1.161 and 1.029 of stagnation (option off and on; old runs 1.161 and 1.026), and the summed line gauges differ by 0.1 and 0.7 %.
2. **The M1-038 runs are valid.** Six revolutions of `base` with the new binary (pooled neighbour lists) give the same frame file byte for byte. The capture curve is identical up to its last row, which is written at the end time.
3. **The gear case accepts the option.** The run record names it.

## Jet (5 mm, 116 000 particles)

| | option off | option on |
| --- | --- | --- |
| most at once, 0.24-0.32 s (M1-047: 1 and 11) | 0 | 12 |
| most at once, 0.40-0.48 / 0.56-0.64 / 0.72-0.80 / 0.88-0.96 s | 2 / 19 / 25 / 29 | 37 / 55 / 57 / 93 |
| first at 48 | never | 0.590 s |
| mean over the last quarter, and the quarter before | 26.8, 21.3: not level | 73.1, 45.1: not level |
| different particles, and how many are back out at the end | 82, 56 | 273, 184 |
| time beyond the wall, median / longest | 66 / 377 ms | 45 / 692 ms |
| depth in spacings at the end, median / largest | 0.18 / 0.52 | 0.17 / 0.79 |
| deepest at any time | 2.8 mm | 5.8 mm, just over one spacing |
| distance from the axis | 231-337 mm | 106-347 mm |

- **Where:** all beyond the plate, beside the jet, in the slow liquid under the fast sheet. At 0.96 s none of them is in a film: there is always liquid in front of them.
- The zone does not move outwards with the sheet, which is 2 m or more long by then. The number grows there because more stay than leave.

How they enter (`posthoc.json`, chosen after the counts were read; it changes no word): they drift to the wall at 0.14 m/s (median; option off 0.05), and at the crossing their density is at rest density within 0.14 %. 59 % are at or below it (off 81 %).
In this scheme that means no pressure, so nothing pushes back. The first spacing at the wall holds only 0.59 particles per lattice site (off 0.70).
This fits the reading of M1-047: density now rises half as fast when a particle nears the wall, so the push comes later. It was not tested separately.

## Gear (1 mm, 19 mm fill unless stated)

| run | revolutions | inside housing | in a film | depth in spacings, median / largest | deeper than half a spacing | inside gear (deeper than one spacing) | end check |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `base` (M1-038) | 12 | 188 | 174 | 0.11 / 0.26 | 0 | 36 (0) | fails |
| **option alone** | 12 | **540** | 510 | 0.29 / 0.85 | 142 | 59 (4) | **fails** |
| `wallnn` (M1-038) | 12 | 0 | 0 | | | 0 | passes |
| **option and `wallnn`** | 12 | **0** | 0 | | | 0 | **passes** |
| `wallnn` (M1-038) | 24 | 0 | 0 | | | 0 | passes |
| **option and `wallnn`** | 24 | **0** | 0 | | | 0 | **passes** |
| **option and `wallnn`, 27 mm** | 24 | **0** | 0 | | | 0 | **passes** |

- **Option alone: worse than without it**, by the M1-038 words (2.9 times as many). It is the same entry: the film left on the side walls, 239 in each and 62 in the wall x = 0, 11-18 mm high. It starts earlier (124 at 3 revolutions, before 0) and goes deeper.
  No 24-revolution run was made, because it failed at 12.
- **With `wallnn` the margin does not shrink steadily.** The closest particle is 0.32 spacings from a housing wall after 24 revolutions at 19 mm and 0.29 at 27 mm (without the option 0.26 and 0.14). At 19 mm it was 0.21 on the way. Only seven saved times per run were looked at.

### Captured mass

There is no reference, so no ratio counts for or against the option.

| against the same setting without the option | 12 revolutions, 19 mm | 24 revolutions, 19 mm | 24 revolutions, 27 mm |
| --- | --- | --- | --- |
| option alone | 1.37 (1.83 g) | not run | not run |
| option and `wallnn` | 1.14 (1.51 g) | 1.01 (3.37 g) | 1.03 (11.59 g) |

With `wallnn` the option hardly changes the mass after 24 revolutions. The 1.14 halfway shows that the curves differ on the way.

## Proposal (LLM-built; the planner decides)

1. **Do not add the option to the M1-032 stack yet.** If it is used for a pressure reading, use it only with `wall_pressure_non_negative`, and only for short jets. In a gear case never use it alone.
2. **Fix first: nothing stops a particle at the wall plane while its density is at rest.** The smallest change, in the wall pair of the density rate (kernels/wcsph.cu, `uRd`): keep the ghost velocity when the pair is closer than one spacing and still closing, and use v_w otherwise.
   A particle in its normal place, half a spacing from the wall, sits at the edge of that range. This is not tested. It may bring part of the M1-047 gap back, and at best it returns to the old count, which also rises (34).
3. So the jet needs a target for the old rule as well. A real stop at the wall plane would be a new wall model and needs a recorded decision.
4. Count liquid beyond walls in each later M1-032 set that has a long steady flow along a wall; 0.3 s is too short to see it.

## Cost and departures

3.7 h of device time on a shared A2000 (limit 8 h), so run times are no benchmark. Device memory of the jet: 237 MB. No departure from `RULES.md`, and no run was cut or stopped.

## Residuals

- One run per setting, one spacing per case. In the jet neither count has levelled off, so the final number is not known for either setting.
- The jet ran only with no negative wall pressure. The option with negative wall pressure in the jet, Adami or Shepard walls, and 0.75 mm in the gear were not run.
- `jet_off` stays "cannot be told": a longer run could pass 48 too.
- Gear frames have no particle id, so it is not known whether single particles went in and came back between the saved times.

## Reproduce

```
cargo build --release; (cd watch && cargo build --release --locked)     # both binaries into <bin_dir>
python3 make_cases.py
gq run -c gpu.a2000#2:1GB -e 20m -- ./run_jobs.sh 2 <bin_dir> <out>/runs gear:gear_base:19:1.5329645
gq run -c gpu.a2000#2:1GB -e 10m -- ./run_jobs.sh 2 <bin_dir> <out>/smoke jet:jet_off:0.03 jet:jet_on:0.03
gq run -c gpu.a2000#2:1GB -e 2h10m -- ./run_jobs.sh 2 <bin_dir> <out>/runs jet:jet_on:full jet:jet_off:full gear:gear_on:19:3.065929 gear:gear_on+wallnn:19:3.065929
gq run -c gpu.a2000#2:1GB -e 1h50m -- ./run_jobs.sh 2 <bin_dir> <out>/runs gear:gear_on+wallnn:19:6.131858 gear:gear_on+wallnn:27:6.131858
python3 analyse.py <out> <raw M1-038> <raw M1-041 base> <raw M1-047 walldens>   # summary.json, histories/
python3 posthoc.py <out>                                                        # posthoc.json
python3 plot.py                                                                 # leak.png
```

A second run of all three scripts gave identical files. Raw states are kept outside the repository.
