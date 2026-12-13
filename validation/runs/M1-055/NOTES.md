# M1-055: keep the right wall pressure, let less liquid into the wall

Executor R25/A33 (Claude). Runs, analysis and text are LLM-built; no expert has reviewed them. One run per setting. Rules, cases and code were committed (b939b5f) before any run; all runs use that binary.
"The distance" is the new option `wall_density_ghost_within_spacings`: a wall pair closer than it and still closing uses the old ghost velocity in the density rate, every other wall pair the wall's real velocity (M1-047).

## Answer

**The change works in part, and neither distance passes every rule.** With 1 spacing the right wall pressure stays and the leak falls from 93 to 40 particles, about what the old rule has. With 1.25 spacings almost nothing gets in, but the wall force is 5.4 % too high (limit 5 %).

| jet, 0.96 s | old rule | M1-047 rule | within 1 spacing | within 1.25 spacings | limit |
| --- | --- | --- | --- | --- | --- |
| liquid inside the plate, most / at the end | 34 / 26 | 93 / 89 | **40 / 40** | **6 / 2** | kept up to 4, not kept from 48 |
| has it levelled off? | no | no | **no, still rising** | yes, by the rule | |
| word for the count | cannot be told | not kept | **cannot be told** | **cannot be told** | |
| against the old rule, by quarter | | | **not clear** | **lower in each** | |
| wall gap | 0.053 +-0.010 | 0.003 +-0.002 | **0.008 +-0.003**, kept | **0.021 +-0.003**, kept | 0.0265 |
| pressure layer over stagnation | 0.131 +-0.023 | 0.004 +-0.006 | **0.018 +-0.011**, kept | **0.049 +-0.014**, kept, just | 0.065 |
| wall force over momentum flux | 1.024 +-0.003 | 0.966 +-0.006 | **0.989 +-0.001**, kept | **1.054 +-0.004**, not kept, just | 1 +-0.05 |
| regressions (hydrostatic, Couette, two tanks) | | pass | **pass** | **pass** | |
| gear, 19 mm, 24 revolutions, no negative wall pressure | | passes | **passes** | **passes** | |

![liquid inside the plate, wall gap and pressure layer for the four settings](near.png)

## Premises (`premise.json`, saved states, before any code)

1. `uRd` is the only place where the M1-047 option acts.
2. The rule reaches the particles in time: all 25 that entered the short jet were touched for at least 9 ms before they crossed, and 99 % of the 273 of the long jet in the last state before. They cross at rest density (+-0.06 %), so without pressure.
   In its normal place (0.4-0.6 spacings from the plate) 8 to 12 % of the liquid is touched.
3. A pair closes when (u_i - v_w).e > 0, with e from the liquid to the wall particle.

## The option

`wcsph.wall_density_ghost_within_spacings`, default 0 = off, refused without `wall_density_prescribed_velocity`. No extra buffer or pass. Caller: `Solver::step` through all four variants of the rates kernel.
Remove it together with the M1-047 option, or earlier if a recorded decision adds a wall model that stops liquid at the wall plane.

- **Failing test first:** with the rule taken out of the kernel the new device test fails (0 where the host rule gives 645 kg/m3/s more) and the others pass. It covers resting and turning walls, three wall velocity rules, FP64 and FP32, plain and per-body kernel, and two distances.
- **The M1-047 device test never tested a turning wall.** A body started at once still rests at t = 0, and the test made its one step from there, so host and device both had v_w = 0. The test now starts just after 0 and checks that the walls turn.
  The M1-047 rule passes it, so its result stands; with the wall speed left out of the kernel the test now fails.
- **Option off is the old solver** (`identity.json`): both M1-052 jets to 0.03 s and six revolutions of the gear, every state, frame and CSV byte for byte. The four regression flows with the distance at 0 also equal the raw M1-047 set in every physical field (`regressions/touched_old_code.json`).

## Where the liquid is

| at 0.96 s | old rule | M1-047 rule | within 1 | within 1.25 |
| --- | --- | --- | --- | --- |
| different particles inside over the run, back out at the end | 82, 56 | 273, 184 | 121, 81 | 30, 28 |
| depth over the run in mm, median / largest | 0.7 / 2.8 | 0.7 / 5.8 | 0.6 / 2.3 | 0.3 / 1.7 |
| distance from the axis over the run, mm | 231-337 | 106-347 | 166-349 | 197-317 |
| particles per site in the first spacing, 100-350 mm from the axis | 0.70 | 0.59 | 0.60 | **0.45** |
| the same in the second spacing | 0.98 | 1.02 | 0.96 | **0.82** |

- **All are beyond the plate beside the jet**, in the slow liquid under the fast sheet, none in a film. This is the same place as before for all settings.
- **With 1 spacing the total is like that of the old rule, but not its history or place:** the liquid enters earlier (12 at 0.5 s, old rule 2) and over a wider strip. The total is still rising at the end, at 40 its highest.
- **With 1.25 spacings fewer are inside partly because fewer are near.** The rule pushes liquid off the plate: the first two spacings are thinner than with any other setting. So the low count is not proof of a tight wall.

The extra force sits there too (`posthoc.json`, chosen after the results were read; it changes no word). Over 0.15-0.30 s the gauges 50-200 mm from the axis read 0.53 of the momentum flux with 1.25 spacings, 0.49 with 1 and with the old rule 0.49, with the M1-047 rule 0.47.

**Likely cause, not tested on its own:** the rule is one-sided. A particle that jitters at the wall gains density twice as fast on the way in and loses it once on the way out, so density creeps up. Within 1 spacing this hardly reaches liquid in its normal place; within 1.25 it does. The risk was written in `RULES.md` before the runs.

## Other flows

- **Regressions:** the rule acts in all four flows, but with 1 spacing the checked values stay the same to three digits (hydrostatic 0.64 %, Couette profile 0.23 and torque 0.52 %). With 1.25 the Couette errors grow to 0.28 and 0.63 % (limit 3 %). These flows are slow and say little about a fast jet.
- **Gear, 24 revolutions:** nothing inside housing or gear at the end. The closest liquid is 0.33 spacings from a housing wall (M1-047 rule 0.32), and not below 0.25 at any of the seven saved times (0.21). Captured mass with 1 spacing: 0.96 times the M1-052 run (3.25 g); there is no reference for it.
  With 1.25 spacings the gear passes too: closest liquid 0.38 spacings, captured mass 1.11 times (3.74 g).

## Proposal (LLM-built; the planner decides)

1. **Add neither distance to the M1-032 sets as a default.** By the rules "use it" needs every word "kept", and no setting has that.
2. **Where the M1-047 option is switched on anyway, 1 spacing is the better choice**: gap, layer, force, regressions and gear are kept and the leak is less than half. It is still a leak that grows, about as large as that of today's default.
3. **No search for a distance in between.** The count and the force move in opposite directions between 1 and 1.25, so a number could be found that fits this one jet, and nothing says that it fits another.
4. **A wall model would have to** act on the position and not only on the rate: stop or push back a particle that reaches the wall plane at rest density, do the same on the way in and out so that no density is pumped up, and leave liquid half a spacing away alone. That is a new wall model and needs a recorded decision.

## Cost and departures

3.4 h of device time on a shared A2000 (limit 7 h), so run times are no benchmark. Device memory of the jet: 237 MB. No run was stopped by the solver or cut.

- The first smoke run was killed by the executor's own time limit for shell commands, not by the solver. It was started again.
- Added to the rules: the regressions once more with the distance at 0 and the same binary, so that a difference is due to the rule and not to solver changes since M1-047.
- M1-052's "same jet" check says no for 1.25 spacings (line gauges 8 % above the M1-047 run). That is the higher force itself, not another jet: speed and tail ahead of the plate are the same.

## Residuals

- One run per setting, one spacing, one speed. The counts are small and chaotic; how far 34, 40 and 6 would move in a repeat is not known.
- The count with 1 spacing has not levelled off, so its final number is not known.
- The wall reading comes from 10 ms states in single precision (`reading.py`). On the old long jets it gives the M1-047 numbers.
- Not run: the option with Adami or Shepard walls in a full flow (only in the device test for the wall velocity), the 27 mm fill, the gear without `wall_pressure_non_negative`, the dam break (a non-goal).

## Reproduce

```
cargo build --release; (cd ../M1-052/watch && cargo build --release --locked)     # both binaries into <bin_dir>
python3 premise.py <raw M1-052 runs/jet_jet_on_full> <raw M1-047 walldens>        # premise.json
python3 make_cases.py
gq run -c gpu.a2000#2:1GB -e 10m -- ./run_jobs.sh 2 <bin_dir> <out>/identity jet:jet_on:0.03 jet:jet_off:0.03 gear:gear_base:19:1.5329645
python3 identity.py <out>/identity <raw M1-052-out>                               # identity.json
gq run -c gpu.a2000#2:1GB -e 1h40m -- ./run_jobs.sh 2 <bin_dir> <out>/runs jet:jet_1.0:full jet:jet_1.25:full
gq run -c gpu.a2000#2:1GB -e 1h -- ./run_jobs.sh 2 <bin_dir> <out>/runs gear:gear+wallnn_1.0:19:6.131858 gear:gear+wallnn_1.25:19:6.131858
gq run -c gpu.a2000#2:1GB -e 45m -- sh -c 'for d in 0 1.0 1.25; do python3 run_regressions.py <bin_dir>/particlesimulation <out>/reg_$d $d; done'
python3 ../../metrics/scheme_change/compare.py <raw M1-047 reg/after>/setting.json <out>/reg_1.0/setting.json --json regressions/comparison_1.0.json --md regressions/comparison_1.0.md   # and 1.25
python3 regressions_touched.py <out>/reg_0 <out>/reg_1.0 1.0                      # and 1.25; <raw M1-047 reg/after> <out>/reg_0 old_code
python3 analyse.py <out> <raw M1-052-out> <raw M1-041 base> <raw M1-047 walldens> # summary.json, histories/
python3 posthoc.py <raw M1-052 runs> <out>/runs                                   # posthoc.json
python3 plot.py                                                                   # near.png
```
