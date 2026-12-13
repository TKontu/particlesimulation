# M1-063: rules for "stopped and resumed is the same run"

LLM-built (R25/A41 executor), not expert-reviewed. Committed before the live runs. A later change needs a dated note here.

## Premises, checked before any code was written

1. **True:** the solver had no save or resume.
2. **True:** two identical runs on one card are bit-identical. Compared by a hash of position, velocity, density, ids and removal flags at four times, and of all loads:
   the 4 mm splash case to 0.03 s (2200 steps), and a small case whose window counts and returns oil (1320 steps), each in f32 and f64.
3. **True with two additions and one correction.** Wall poses, accelerations, normals and neighbour lists are computed in every step from the time and the
   positions; the size of the neighbour pool is fixed and follows from the case; the load buffers are written before they are read.
   - Also carried: the neighbour search reports a list that is too long only at the next guard readback. The state is therefore saved only after that check.
   - Also carried: the largest neighbour-pool demand so far, a figure of the record.
   - Not carried: the step-start positions of the pool. They are stored and used within one step.

## What "the same" means

**Bit for bit**, as premise 2 allows. Two runs are the same when all of these hold:

- every number and text of the `scene` block of the record is equal, except run time, speed and device memory, and the three blocks the option adds (`saved_states`, `resumes`, `final_state_fnv1a64`);
- the hash of the final state is equal (everything the next step would read);
- the CSV frames written by both are equal byte for byte.

One number off in one of them is "not the same". There is no tolerance.

## The end time

The end time sets the step size of a new run: the end is a whole number of steps. A run that goes on to a later end keeps the step size it has. An uninterrupted
run to the later end usually has another step size (here 0.009 % apart), and can then not be compared bit for bit. So the live case uses cfl 0.24984782 instead of 0.25: 0.1 s and 0.15 s
then have the same step size to the last bit. Nothing else differs from the M1-056 case `new_4mm`.

The last step of a run does more than others (it reads loads, count and speed guard, and updates the return). A state is therefore also saved **before** the last step, and
a continued run does that step again as an ordinary one.

## Live runs: 4 mm splash case, scheme of M1-056, f32, one RTX A2000

| run | what | compared with |
| --- | --- | --- |
| `off_before`, `off_after` | the M1-056 case itself to 0.15 s without the option, program before and after the change | each other |
| `whole` | live case to 0.15 s, state saved every 0.03 s | - |
| `plain` | the same without the option | `whole` |
| `killed` | SIGKILL 5 s after the second state is written, then resumed | `whole` |
| `later` | ended at 0.1 s, then continued to 0.15 s | `whole` |

Pass: every comparison is "the same", the ledger closes on every step of every run, and the record of `killed` and `later` names the resume. A state with one changed byte, and a
state of another case, must be refused.

No flow is compared with the measured one.

## Changes

- 2026-12-13, after the runs: the difference in step size above read 0.005 %; it is 0.009 % (0.1 s in 7334 steps against 0.15 s in 11000). No rule changed.
