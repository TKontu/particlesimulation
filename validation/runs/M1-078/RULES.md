# M1-078: rules, fixed before the runs

LLM-built (R26/A7 executor, Claude), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.
Question: with the tension control of delta-plus SPH on the M1-073 settings, does the 2 mm splash case reach 0.30 s, does enough oil stay on the disk, and does oil stay out of the walls?

## The term

A liquid particle under suction (p_i < 0) that is **not** in the free-surface region feels p_j - p_i from every pair, oil and wall. Every other particle feels p_j + p_i as before. Option `tension_control`, default off.

| part | where it was read | state |
| --- | --- | --- |
| the switch, per particle i, for all its pairs | [arXiv 2505.10215](https://arxiv.org/abs/2505.10215), eq. 9 and text (Huang, Sun, Lyu, Colagrossi, Zhang); it names Sun et al. 2018 as its source | confirmed there |
| region = surface particles and particles with one of them in reach | [Krimi et al. 2020](https://www.mdpi.com/2073-4441/12/11/3189) (for shifting); for the switch itself only an extract of a CNR paper shown by a search engine | confirmed in part |
| surface particle: smallest eigenvalue below 0.2; above an upper value: no; between: a scan along the normal | [arXiv 2611.41376](https://arxiv.org/abs/2611.41376), eqs. 19 to 22, after Marrone et al. 2010 | confirmed there, with all constants |
| upper value 0.75 | [arXiv 2608.22269](https://arxiv.org/abs/2608.22269), citing Marrone et al. 2010; 2611.41376 has 0.8 | the two differ. At most 30 of 343 000 particles change with 0.8 |
| walls | in 2505.10215 the sums run over all neighbours, fixed ghost particles of the wall included | confirmed there |

- **Not read:** Sun et al. 2018 itself (Comput. Phys. Commun. 224, 63-80), Sun et al. 2017 and 2019, Marrone et al. 2010. No open copy could be opened; the one at CNR refuses automated reading. The rule is second-hand, though from two of the same authors.
- **Not confirmed:** whether wall particles count in the surface test. Here they do. Without them more oil would count as surface and the switch would reach less.
- **Ours:** the wall has no pressure of its own, it takes that of the oil particle plus the hydrostatic step. So for a switched particle the pull of the wall goes away, except for that step. In the reference the wall pressure is interpolated from the liquid.

## Premises, checked before the code ([premises.json](premises.json), host only)

1. **Does the switch reach the twelve fast particles of M1-073? No, not one.** All twelve are in the surface region in both stored states where they were found (0.145 and 0.150 s). In the steps between, oil with as many oil and wall neighbours was always in the region (for five of them some steps have too few such neighbours to say).
   On the same path the switch would change **0 of the 132 J/kg** of suction from oil and **0 of the 75 J/kg** from the wall.
2. **Why:** the region is three layers deep. On the rest lattice every oil layer of up to three spacings on a wall belongs to it. Above the level, all oil within 3 spacings of the disk was in the region from 0.10 s on.
3. **Where it can act:** deeper in the bath. 18 to 39 % of all suction from 0.10 s on, and 35 to 61 % of that on the dipped rim.
4. **Momentum.** The oil pairs no longer cancel. The net force they leave on the liquid is the whole error; it is summed on the device at every load sample, with its moment. The wall loads stay the reaction to the force each wall pair really gave, and their change by the switch is reported beside them. The particle ledger counts particles and is not touched.

## Known when this was written: not blind

All of M1-062 to M1-077. Stored 2 mm runs stopped between 0.139 and 0.168 s; two that differ by 2 % in the time-step factor are 0.024 s apart (M1-076, not reviewed). No run with the option had been made, only the tests. All 26 earlier kernels compile to the same code ([same_kernels.json](same_kernels.json)).

## Runs, one per setting, RTX A2000, at most 8 h

| # | run | limit |
| --- | --- | --- |
| 1 | option off: `both_4mm` of M1-073 with this code | every frame and state byte for byte the same |
| 2 | still water, `cases/hydrostatic/tank_h40.json` plus the option, 1.5 s | that of the case: pressure within 2 % at three depths, fastest at most 9.90 mm/s, none lost |
| 3 | disk at rest, 4 mm, 0.15 s, without and with the option | M1-056: force on the walls within 2 % of the weight, oil at most 0.5 spacings in a wall, fastest at most 1.25 times that without |
| 4 | ring of M1-056, 4 and 2 mm, without and with the option | drag in the first 14 ms 0.75 to 1.25 of the exact value |
| 5 | **splash 4 mm to 0.15 s and 2 mm to 0.30 s** with the option, both always | below |

- The ring runs on the settings of the splash case. The stored ones have both floors at 0, so no suction and nothing to switch; that is why it is run without the option too.
- Nothing is tuned. No run is repeated, except for a lost lease or a fault in these tools, logged in NOTES.md. A failed small check does not stop the splash runs; it is named.

## Limits of the splash runs (M1-064; clumps near the disk as in M1-072 and M1-077)

| measure | limit |
| --- | --- |
| reaches the end | 0.15 s at 4 mm, 0.30 s at 2 mm |
| filled share of the first layer, mean from 0.10 s and last state | at least 50 % |
| dipped rim, mean from 0.10 s and last state | at least 50 % |
| torque on the disk, mean from 0.10 s | at least 0.10 N m |
| oil at the window | at least 1 mL |
| deepest oil in a wall | at most 0.5 spacings |
| clumps, all oil; near the disk, mean from 0.10 s and last state | below 5 % |
| false pressure in the bath, mean / scatter | at most 200 Pa either way / at most 881 Pa |
| spread of the bath | at most 2 % |

Reported without a limit: the momentum error as a force against the weight of the oil and as a moment against the disk torque, and how many particles are switched.

## What the results mean (2 mm decides, 4 mm is a direction)

| 2 mm | then |
| --- | --- |
| stops between 0.139 and 0.168 s | **no evidence for or against the term.** M1-035 stays blocked by the stop |
| stops earlier | speaks against the term on these settings. M1-035 stays blocked |
| stops later | speaks for a delay, not a cure. M1-035 stays blocked |
| reaches 0.30 s, all limits and the 2 mm ring met | M1-035 can start with this set |
| reaches 0.30 s, a limit missed | that limit comes first |
| momentum error above 5 % of the weight, or its moment above 5 % of the disk torque (mean size from 0.10 s) | torque and loads of this run are not used as results, whatever else is met |

"Enough oil stays": filled share, dipped rim and torque met and the end reached. If it stops: "not shown", with the figures to the stop.

## If a run stops: diagnosis, not a verdict

The particle named by the solver and all others above 9 m/s in the last state (at most 40), replayed from a saved state. Work per mass of each force term. The eight terms are those of p_j + p_i; two more hold what the switch takes away from oil and from wall pairs. The sum must be the change of velocity the device made.

## Forecast

- **The 2 mm run stops again, between 0.139 and 0.168 s.** The particles that stop it are out of reach of the switch.
- 4 mm reaches the end. The oil below the level is held less by suction, so the dipped rim may be covered less.
- Ring: no free surface, so the switch acts everywhere there is suction. Drag little changed.
- Still water: no change that matters; there is no suction in it.
- Time per step 10 to 20 % longer, 8 bytes more per liquid particle. 4 mm 5 to 10 min, 2 mm 0.7 h to a stop and up to 2 h to the end, longer beside other jobs.

## Notes added later
