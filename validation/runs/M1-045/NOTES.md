# M1-045: box-tank outlets with particle shifting, results

LLM-built (R25/A26 executor), not expert-reviewed.

## Answer

Confirmed and fixed. With particle shifting on, the box tank lost particles past the outlet plane; now it loses none, and the ledger
closes on every step. Without shifting the results are identical to before.

## With shifting on

| case | steps | before: below the plane | before: run | after: below the plane | after: run |
| --- | --- | --- | --- | --- | --- |
| shift_q70_f32 (shifting only) | 17600 | 1 | finished, integrity check failed | 0 | passed |
| opt_q70_f32 (opt-in scheme) | 17600 | 2 | stopped at step 2000 by the speed guard | 0 | passed |
| opt_q85_fill80 (opt-in scheme) | 13200 | 4 | stopped at step 1950 by the speed guard | 0 | passed |

Particles below the plane: active ones in the last saved frame. After the fix the escape count is also 0 over all steps, and the ledger was
checked on every step with a residual of 0 particles. A missed particle falls freely, gets too fast and stops the run.
One run per case, 0.6 or 0.8 s of simulated time, FP32. These cases test the outlet, not the discharge.
seen: [summary.json](summary.json), [cases/](cases/).

## Without shifting, and the slot tank

`cases/tank_drain` q55 and flood as bundled, and the M1-033 slot case at 5 across (0.2 s): records and frames identical apart from revision, clock,
speed and memory. Both bundled cases end flagged `flooding`, q55 at step 48400, as in M1-011.

## The fix

- With shifting on, the solver stores the positions after emission and before the particles move. The drain test starts from them.
- With shifting off the test keeps x - dt u. That differs from the stored position by rounding: in 1177 of 1 000 000 random samples with z just above
  the plane. Such a difference could change a decision, so the old formula stays.
- The collector stores its own start at the same point and runs before the drain, which skips particles the collector took. Emission runs
  before both. This order is by reading the code; no case uses a collector together with a pool.
- Memory: 24 B per pool slot with shifting on in the box tank, nothing otherwise.

## Tests (tests/gpu_pool.rs)

- `no_particle_passes_a_box_tank_outlet_with_particle_shifting`: before, 2 particles below the plane at step 700; after, 0 in 4400 steps.
- `drain_decision_matches_the_host_mirror_with_and_without_a_stored_start`: 7 named segments (crossing by shift, near misses beside the
  rectangle, shifted back over the plane) and 200 000 random ones; device and host agree on all.

## Proposed, not done

The stored start would also serve the slot tank, so its 50-step look-back could go. That would change when a particle drains there, and so
the M1-033 results in detail; it needs its own item and a rerun.

## Limits

- The "before" binary is ac7f342 with only the new test file changed, hence "-dirty" in its revision.
- A particle that crosses the plane outside the capture rectangle is still not drained, as before.

## Reproduce

```sh
# under a gq lease on an RTX A2000, for the binary before (base) and after (head):
particlesimulation run CASE.json --out RAW_DIR/{base,head}/CASE.json --frames RAW_DIR/{base,head}/CASE > RAW_DIR/{base,head}/CASE.log 2>&1
python3 validation/runs/M1-045/compare.py RAW_DIR
```
