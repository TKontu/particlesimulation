# M1-032 step 1, density diffusion: rules fixed before any full run (R25/A24)

LLM-built (R25/A24 executor, Claude); no expert has reviewed it. Question: does density diffusion (delta 0.1) meet the acceptance of M1-032 as a change of today's defaults, and does
the answer depend on the Riemann dissipation limiter, which decision 0012 does not name? A measurement: no default, case, limit or metric changes, and the planner decides what follows.

## Premises, checked first

1. `run_set.py --check` and `compare.py --check` pass: **true**, at the start revision d8e4130.
2. All four flows run on the device with each setting (`--smoke`, 0.02 s per flow): **true** for A, B and C. All 15 runs wrote a record. The smoke Couette runs exit with 1 because 0.02 s is too short to pass.
3. The "off" values in `run_set.py` are the solver's defaults: **true**, all seven options against `impl Default for WcsphParams` in `wcsph.rs`.

## Sets

One release binary of d8e4130 for all. `run.sh` does the runs one at a time, in this order, under one lease.

| set | options that are on |
| --- | --- |
| A | none (today's defaults) |
| B | `density_diffusion_delta` 0.1 |
| C | `density_diffusion_delta` 0.1, `riemann_dissipation_limiter` |

Each set: still water (hydrostatic), Couette, tank drain at 55 and 160 mL/s, and 3 dam-break draws at 5 mm, c0 = 80 m/s, to 1.2 s.

Then still water only, one run each: limiter alone; shifting (2.0) alone; and the option set of `lobovsky_h300_limiter_delta_shift_pairnn_tc0` (limiter, delta 0.1, shifting 2.0, pair wall with
non-negative pressure, tensile floor 0).

## Limits and scores

Those of `validation/metrics/scheme_change/README.md` and `validation/metrics/dam_break/DEFINITIONS.md`, unchanged. Nine regression checks: pressure, fastest particle and particle count in still water;
profile, torque and particle count in Couette; bookkeeping in both tanks and the flooding verdict at 160 mL/s.

## The answer for a set, against A

Only the regressions decide, as in the item.

- **Kept** (meets the acceptance): all nine checks pass in A and in the set.
- **Not kept**: a check fails in A or in the set, or the solver stopped that run. If A fails the same check, this is said, because then the change is not shown to be the cause.
- **Cannot be told**: none of the above, but a run is missing or refused.
- Dam-break scores and cost are reported in whatever direction. They do not change the answer. A "kept" with stopped dam-break runs says so in the same sentence.
- C changes two things at once, so its answer holds for the pair.

**Does it depend on the limiter?** Yes, if B and C get different answers or differ in the verdict of any regression check. If only the dam break differs (a score verdict, the number of stopped
runs, or ranges of a score that do not overlap), the acceptance does not depend on it but the dam break does. Three draws give a range, not a significance test.

## Stopped runs

- A run that the solver stops (speed guard, overflow, non-finite value) is a result. It is counted as stopped, with its time and reason. It is never repeated, also not with another setting, and never counted as complete.
- A stopped dam-break run enters a score only where `DEFINITIONS.md` allows it.
- A run ended from outside (lease, device, kill, out of memory) is missing, not stopped. It may be repeated once with the same case, and that is logged.

## Still water, speed limit

Fastest particle at the end of the run at most 0.01 sqrt(gH) = 9.90e-3 m/s: **passes** or **does not pass**, one word per setting, six settings. Shown beside it, without a verdict: the largest value in the last
0.25 s. An option is named as enough by itself only if it is on alone, does not pass, and A passes.

This tank (H = 0.1 m, c0 = 14 m/s, 2.5 mm, velocities damped until 1.0 s, end at 1.5 s) is not the one of M1-029 (H = 0.3 m, c0 = 50 and 80 m/s, 5 mm, no damping, limit 17 mm/s). A pass here does not take back the
26-38 mm/s seen there.

## Pressure at the wall

A gauge at a wall in moving flow can read too high while the push is right (M1-041). So a high impulse, peak or later pressure here is not called a scheme error. Front speed does not use the gauge.

## Cost

Wall time, steps, time per step and peak memory per run. A and B run one after the other. The device also holds another project's service (about 5 GB); device load, memory and machine load are logged every minute.

## Known before

Not blind. The limiter alone stopped in the dam break at 0.27-0.45 s, limiter plus delta at 0.41-0.52 s, and today's defaults gave a front speed of 0.29 (M1-012, older binary). The regressions passed with today's defaults
(M1-007). Of the runs here only the 0.02 s smoke runs had been seen. In its smoke run the M1-029 option set
missed the still-water acceptance while the other settings met it; the cause was not looked at.
