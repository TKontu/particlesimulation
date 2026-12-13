# M1-063: a splash run can be stopped and resumed, bit for bit

LLM-built (R25/A41 executor), not expert-reviewed. Rules: [RULES.md](RULES.md), committed before the live runs. Runs at revision c8af721 on one RTX A2000.

## Answer

**A run that is stopped and resumed is the same run.** Record, frames and final state agree in every bit, after a SIGKILL and after going on to a later end.

| 4 mm splash case to 0.15 s | recorded values compared | different | frames equal | final state |
| --- | --- | --- | --- | --- |
| killed after the second state, resumed at 0.060 s | 8325 | 0 | 5 of 5 | equal |
| ended at 0.1 s, continued to 0.15 s | 8325 | 0 | 2 of 2 | equal |
| saving against not saving | 8325 | 0 | 5 of 5 | not hashed without the option |
| option off, program before and after the change | 8288 | 0 | 5 of 5 | not hashed without the option |

The ledger closed on every step of all seven runs. A state with one changed byte, a state of another case, and a run started again over its own saved states were refused.

seen: [summary.json](summary.json).

**What this run did not show:** at 4 mm no oil reaches the window within 0.15 s, so count and return did nothing here. The device test covers them: a small
tank with a turning roller, where oil is counted and returned before and after the stop, in f32 and f64.

## Use

`--save-every 0.05` writes a state beside the record every 0.05 s of simulated time and keeps the last two. `--resume FILE` goes on from one. See the [README](../../../README.md).

- Refused with a plain message: another case or option (the message names the setting), an earlier end, another format, damage, another code revision. `--allow-other-revision` lifts only the last;
  the record then names both revisions. A build with uncommitted changes counts as another revision.
- A run started again by mistake does not overwrite its saved states; it stops and says so.
- If a state cannot be written (disk full), the run goes on. The log warns and the record lists the error.
- The record lists every resume: step, time, revision, card and clock time of the save it started from, and of the resume. When a killed run stopped is not known, only its last save.
- A run to a later end keeps its step size and may end up to one step late.
- Frames are written at quarters of the whole run. With a later end the quarters move, so use a new folder.

## Size and time

| spacing | liquid | file | time per save |
| --- | --- | --- | --- |
| 4 mm | 41 510 | 3.1 MB | 0.2 s (largest 0.5 s) |
| 2 mm | 344 068 | 24.8 MB | 0.75 s (largest 1.2 s) |
| **1.5 mm, forecast** | 807 514 | **61 MB** | about 2 s |

- 72 bytes per liquid particle, so 72 MB per million, plus the rows of the record (about 3 MB for 3 s at 1.5 mm). Walls are not stored.
- The 2 mm figures come from 5 saves in a run of 147 steps. The time includes waiting until the file is on disk and depends on the disk.
- The 1.5 mm time is scaled from 2 mm by size. No 1.5 mm run was made.
- **Proposal for M1-035: every 0.05 s.** That is 60 saves, about 2 minutes of a run of 43 to 72 h. A crash then costs at most about an hour.

Speed cannot be read from these runs: the card needed 136 to 213 s for the same 11 000 steps, with and without saving.

## Limits

- Bit for bit on the same card and revision. Another card was not tried.
- With several bodies that share oil particles (a particle within reach of two bodies at once) the loads of each body are summed in an order that may vary between runs. It did not occur
  in these cases; the splash case keeps its bodies further apart. Motion does not depend on it.
- Scene cases only. What the others would need:

| flow | extra state |
| --- | --- |
| draining tank | the pool is covered; its samples, first flooding time and frame marks |
| gear sump with collector | captured count and capture positions, the rows of the capture curve; its CSV |
| dam break | probe rows (written to a CSV during the run: cut it back to the saved step), peaks, time the front reached the wall, next frame |
| Couette | its history and the running sums of the averages (speed profile, torque) |

## Tests

`tests/gpu_saved_state.rs` (device) and the tests in `saved_state.rs` (host). The program before the change answers `unknown argument --save-every`. The device tests were also run against three broken
versions, and each was caught: return schedule not restored, speed maximum since the last guard readback lost, state saved after the last step instead of before it.

## Repeat

```sh
python3 -I validation/runs/M1-063/make_cases.py . CASES
# under a gq lease; BEFORE is the program built at b488c5e
validation/runs/M1-063/run.sh BEFORE target/release/particlesimulation CASES RAW
python3 -I validation/runs/M1-063/compare.py RAW REVISION summary.json
```
