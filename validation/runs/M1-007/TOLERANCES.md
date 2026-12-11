# M1-007 declared tolerances (written before any FP32 vs FP64 comparison was run)

LLM-built (R8/A3 executor). No expert has reviewed these. They are declared before the comparison runs, from the
records at base 2b12989.

Compared: FP32 particle maths (`wcsph.precision = "f32"`) with guard readback interval N = 50, against the FP64
path (`"f64"`, N = 1). Both run on the same device (RTX A2000, GPU 3) under the same conditions.

| check | criterion (pass if) | basis |
| --- | --- | --- |
| hydrostatic (cases/hydrostatic/tank_h40.json) | the record's existing acceptance block passes (pressure within 2 % of ρ0 g d at each depth, residual-velocity criterion) | unchanged M1-001 criterion |
| Couette (cases/couette) | the record's existing acceptance block passes (3 % criterion) | unchanged M1-002 criterion |
| collector crossing | `tests/gpu_collector.rs` passes (bit-exact against the host mirror; the precision mode does not touch the collector kernel) | unchanged M1-004 test |
| collector 1 mm, 19 mm fill | \|m_cap(FP32) − m_cap(FP64)\| / m_cap(FP64) ≤ 6.3 % | half of the 1 mm → 0.75 mm shift at 19 mm (2.178e-4 → 2.4528e-4 kg = +12.6 %, M1-005) |
| collector 1 mm, 27 mm fill | \|Δ\| / m_cap(FP64) ≤ 13.7 % | half of the 1 mm → 0.75 mm shift at 27 mm (4.0374e-3 → 5.1417e-3 kg = +27.4 %, M1-005) |
| collector 27 − 19 mm difference | \|Δ\| / diff(FP64) ≤ 14 % | half of the +28 % spacing shift of the difference (M1-005) |
| collector mass balance | exact in particles, ≤ 1e-12 kg (unchanged) | M1-004 |
| end-state checks, guard | M1-003/M1-004 end checks pass; max \|u\| ≤ 0.1·c0 throughout | unchanged |

Principle: the error from precision must stay below half of the known discretisation shift at the same fill, so it
cannot change any conclusion drawn at 1 mm. The FP64 path is deterministic (no floating-point atomics on state), so
reruns give no noise estimate. FP32 rounding acts as a perturbation of a splashing free surface, and the 19 mm capture
is a few small events (242 particles), so 19 mm is the most likely miss. A miss is reported and diagnosed, not
re-declared.

FP64 path vs base: with `precision = "f64"` and N = 1 the head is expected to reproduce the base records' captured
counts exactly (same arithmetic; only timers were added). Any difference is reported.
