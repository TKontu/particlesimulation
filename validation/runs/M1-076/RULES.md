# M1-076: rules, fixed before the runs

LLM-built (R26/A5 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.
Question: does the stop of the 2 mm splash run depend on the sound speed, the time step or particle shifting by more than chance, and does any of these settings reach 0.30 s?

## Known when this was written: the test is not blind

- The base, M1-065 `both_off_2mm` (c0 100 m/s, cfl 0.25, shifting 2.0, suction everywhere, new update order): first over 10 m/s at step 23698, 0.1616 s. It is stored and not run again.
- Four more settings of the same case stopped too: 0.139 s (M1-068), 0.145 s (M1-072), 0.150 s (M1-073), 0.164 s (M1-064). One run each. **So the range of five earlier stops is 0.139 to 0.164 s**; it mixes chance with the effect of those settings.
- M1-072: without shifting next to walls the oil clumps (38 %), and the run stopped at 0.145 s. DualSPHysics (M1-058) ran this case to the end with c0 168.6 m/s and no shifting, but it differs in much else.
- **Expectation:** clumps at shifting 0, and no cure from any of the three. The order of the stops is open.

## Premises, checked on the host ([premises.json](premises.json))

1. **The sound speed sets the step too: true.** `SceneCase::derive` takes the smallest of cfl h / (1.1 c0), a viscous and a body-force limit; the first one always rules, by a factor of 600 or more.

   | run | changed | step [us] | over the base | speed limit [m/s] |
   | --- | --- | --- | --- | --- |
   | base | - | 6.818 | 1 | 10 |
   | `cfl0245` / `cfl0255` | cfl 0.245 / 0.255 | 6.682 / 6.954 | 0.98 / 1.02 | 10 |
   | `shift0`, `shift1`, `shift4` | shifting 0, 1, 4 | 6.818 | 1 | 10 |
   | `c168` | c0 168.6 m/s | 4.044 | 0.593 | 16.9 |
   | `cfl0125` | cfl 0.125 | 3.409 | 0.5 | 10 |
   | `c240` | c0 240 m/s | 2.841 | 0.417 | 24 |
   | `cfl00625` | cfl 0.0625 | 1.705 | 0.25 | 10 |

   The sound speed also enters the numerical dissipation, its limiter and the density diffusion. "Sound speed" below means all of that together.
2. **Shifting 0 switches it off: true**, the shift kernel is not started (`Solver::step`). One side effect: the window then takes the start of a step from the velocity, not from the stored position.
   **The cap (0.05 spacings in a step) hardly matters:** with the flow of the base it would cut no shift at coefficient 2 and below, and at 4 at most 0.6 % of the first layer on the rim. Half of that layer is shifted by less than 2 % of the cap.
   In the flow of the run itself this may differ.
3. **cfl 0.255 is allowed and stable by the repository's own rules: true.** There is no rule for an upper bound on cfl. The viscous limit is 1400 times the step. The repository's test of a stable step, a pressure wave that must not grow, passes for every cfl used here and up to 0.5.

## Runs

2 mm, to 0.30 s, one value changed at a time, in the order `cfl0245`, `cfl0255`, `shift0`, `shift1`, `shift4`, `c168`, `cfl0125`, `c240`, `cfl00625`. RTX A2000 #2 and #4, one run on a card.

- A stopped run counts and is not repeated. No value is added, no two changes are combined.
- At most 16 h of device time. A run starts only if it fits in what is left when it goes all the way to 0.30 s. Runs not made are named.
- If a run is a **candidate** (below), no new run starts; one already going on the other card ends.

## Two times are read

- **t10: the first time any oil passes 10 m/s.** All comparisons use this one. For the runs with a limit of 10 m/s it is the step named by the solver. For `c168` and `c240` it is the first sample above 10 m/s; a sample holds the largest speed of 50 steps, so it is at most 0.2 ms late.
- **The stop**, at 0.1 c0: 10, 16.9 or 24 m/s. A run that passes 10 m/s and lives on only because its limit is higher **is not a cure**, also if it reaches 0.30 s.

## Chance

- **Chance range:** the smallest and largest t10 of the base, `cfl0245` and `cfl0255`. Its width is W. Three runs are few: the true scatter is probably wider. So the range of the five earlier stops, 0.139 to 0.164 s, stands beside it.
- A chance run that does not pass 10 m/s by 0.30 s makes the range open upwards. Then no setting can be said to delay the stop.

| t10 of a run | word |
| --- | --- |
| more than W outside the chance range **and** outside 0.139 to 0.164 s | **moves the stop**, earlier or later |
| only one of the two | **undecided** |
| neither | **not more than chance** |

- **A factor moves the stop** if at least one of its runs does. Direction and size are given for each run. One run per value: if runs of one factor point in opposite directions, that is said and no trend is claimed.
- **Sound speed or step:** a move of `c168` or `c240` is given to the sound speed only if `cfl0125` does not move the same way. If it does, the two are not told apart. If `cfl0125` is missing: not told apart.
- Beside it, without a role: the first time above 9 m/s, how many particles are above 9 m/s, and the measures below up to the stop.

## Limits: those of M1-064, unchanged, with its code (commit 8f98e28)

| measure | limit |
| --- | --- |
| reaches the end | 0.30 s |
| filled share of the first layer, mean and last state | at least 50 % |
| dipped rim, from 0.10 s, mean and last state | at least 50 % |
| torque, mean from 0.10 s | at least 0.10 N m |
| oil at the window | at least 1 mL |
| deepest oil in a wall | at most 0.5 spacings |
| clumps near the disk, and among all oil | less than 5 % each |
| spread of the bath, worst state from 0.10 s | at most 2 % |
| false pressure in the bath (mean, scatter) | at most 200 Pa and 881 Pa |

Clumps: oil with other oil nearer than half a spacing. Near the disk: within two spacings, as in M1-064. All oil: the same count over all oil, states from 0.10 s.

## What the results mean for M1-035

| outcome | M1-035 |
| --- | --- |
| a run reaches 0.30 s, never passes 10 m/s and meets all limits | **candidate.** The planner decides; one run is not proof |
| reaches 0.30 s without passing 10 m/s, misses a limit | does not start; the missed limit comes first |
| reaches 0.30 s but passed 10 m/s | does not start on it. The fault is there, only the limit is higher |
| all stop, a factor moves the stop | does not start. The factor, direction and size are named as a hint; no tuning |
| all stop, none moves the stop by more than chance | does not start. The stop is not cured by these three numerical settings; the cause has to be sought in how the scheme treats suction and walls, and in M1-074 |

## Notes added later

- 2026-12-14, after the runs. No rule above is changed. `c168` and `c240` reached 0.30 s but passed 10 m/s, so neither is a candidate and the sweep went on. All nine runs were made in the order above, 12.0 h of 16 h.
