# M1-065: rules, fixed before the runs

LLM-built (R25/A42 executor), not expert-reviewed. A later change needs a dated note at the end. No flow is compared with the measured one.

## Known when this was written: the test is not blind

- **Old order, M1-062:** with both no-suction settings off the run stopped at 33 ms (2 mm) and 60 ms (4 mm) of the 100 ms start-up. Until then the rim was 79 % (2 mm) and 36 % (4 mm) filled, against 36 % and 0 with both on,
  and the torque was 1.0 to 1.3 times the formula for a wetted disk. With both on, 13 % of the first layer is filled at full speed at 2 mm, torque 0.028 N m.
- The old rules failed on one point: "1.5 times the filled share of the base" could not be reached by a run that stops while the base is still 75 % filled.
- **New order:** a host model of a jet and a pressure wave in a block no longer grow. The nine checks of M1-060 are still running; I have not looked at their output. No splash run with the new order has been seen.
- **Expectation:** the new order calms the pressure waves, so the run lives longer. Whether it lives through a film in tension is open: the new order does not touch that.

## Premises, checked

1. The option goes on in the case file alone and stands in the run record: **true**.
2. With the option off this revision (f1254b25) repeats the stored M1-062 run `both_off_4mm`: **true**, all 29 frames and states byte for byte; the record differs in revision, run time and the new key only.
   So the stored M1-062 and M1-056 runs serve as the old order.
3. `host_pressure_wave_grows_only_with_the_old_order` passes: **true**.

The solver is the unmerged branch of M1-060. It has not been reviewed by the designated reviewer, only read by the planner.

## Runs, new order, one per setting, RTX A2000

1. 4 mm, 0.15 s: `base` (both settings on), `both_off`, `tensile_off`.
2. 2 mm, 0.30 s: `both_off`, always.
3. 2 mm, 0.30 s: `base`, **only if the order alone moves something at 4 mm**: filled share (all) or torque at full speed differs from the old base by a factor of 1.25 or more, up or down, or the rim is at least 10 % filled, or the run
   stops. (Two nearly equal runs of M1-062, `base` and `wall_off`, differ by 5 and 2 %.) If it is not run, the old 2 mm base stands in for it.

No change of speed limit, sound speed, time step, pressure floor or anything else. A stopped run counts and is not repeated.

## Measures

Those of M1-062, with its code: filled share of a full first layer (all, rim, sides), torque, oil at the window, oil above the axis, oil in walls (leak: more than half a spacing deep), clumps, pressure next to the disk.

- **Full speed** is from 0.10 s. Filled share: mean of the frames at 0.1125 and 0.15 s (4 mm), at 0.15, 0.225 and 0.30 s (2 mm). Torque: mean from 0.10 s to the end.
- **New, can be reached at any time: torque over formula.** Mean torque over the mean of 0.277 N m x min(t / 0.1 s, 1)^1.5 in the same 10 ms ([M1-062 estimate](../M1-062/estimate.json)). And the **rim share beside the base at the same time.**
- **Pressure scatter** in the rim layer and in the bath, old against new order at the same time. Reported, not judged.

## What the results mean

- **Enough oil stays** (full speed only): filled share at least 50 %, also in the last frame, and torque at least 0.10 N m. The limits of M1-062 are kept: 0.10 is half of what the formula gives with the drag of 0.75 measured at 2 mm, and a
  disk with a dry rim could just reach it, so the rim is given beside it.
- **"The disk stays wet until the stop"** (a run that stops after 0.02 s): over its last 10 ms torque over formula at least 0.75, and at its last state the rim at least 50 % filled and at least 1.5 times the base at that time.
  Before 0.02 s every run is wet: "cannot be told". At 4 mm the drag is 0.42 of the exact value, so 4 mm is a direction only.
- **A stop is a stop.** A run that stops before its end time cannot show that enough oil stays at full speed, also if it stops after 0.10 s; then the full-speed figures up to the stop are given and marked.
- **The order or the settings:** the order is `base` new against `base` old; the settings are `both_off` new against `base` new.

| `both_off` at 2 mm, new order | M1-035 |
| --- | --- |
| reaches 0.30 s, enough oil stays, at least 1 mL at the window, no leak, less than 5 % clumps | **can start** with this set, once M1-060 is merged with the same solver code |
| reaches 0.30 s, enough oil stays, one of the last three fails | does not start; that one comes first |
| reaches 0.30 s, not enough oil | does not start; the two settings are not what keeps the disk dry |
| stops | does not start; the stop comes first: its place, and how the reference codes treat negative pressure (read at source, one proposal, nothing implemented) |

The same table holds for `base` at 2 mm if it is run. More oil at the window is no reason to choose a setting: 1 mL is only a floor. 4 mm alone never lets M1-035 start.

## Notes added later

- 2026-12-13, after all runs. No rule above is changed.
  - **The filled share is kinder than its name.** It counts oil carried over the top of the disk, divided by the part that dips in. That was said in M1-062, but nobody had oil on the dry part of the rim then. Now there is, and the share for the
    dipped part alone is given beside it in `added_after_the_runs`. It has no role in the verdict.
  - The 2 mm run stopped at 0.16 s, where no base state exists. The answer to "stays wet until the stop" is no without it, because the torque is below 0.75 of the formula.
