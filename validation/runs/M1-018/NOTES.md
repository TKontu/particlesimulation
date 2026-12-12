# M1-018 — Per-body wall loads (R25/A3)

Run revisions: head db30431, base 5c24579 (the packet's comparison base). Device: RTX 3090, `gpu.3090#1`, gq lease 0f8b1c366e,
CUDA_DEVICE_ORDER=PCI_BUS_ID, f64. Analysis LLM-built. Commands: `run_all.sh`, then `analyse.py` (-> `comparison.json`) and `plot.py`.

## What changed
- Runs with one body, and steps that record no loads, launch the same kernels as before: the PTX of every existing
  kernel in `kernels/wcsph.cu` is identical to 5c24579.
- On load steps with two or more bodies, `ps_wcsph_rates_bodies` (or `_f32`) runs instead. It also tags each fluid
  particle with the one body it loads. A particle that loads several bodies walks its list once more per body and
  appends one record per body. If the record list is too short, it grows and the launch repeats before the integrator.
- The host sums in fluid-id order after sorting the records, so the result does not depend on device scheduling.
- `Solver::wall_loads` (couette, gear_sump) is unchanged. `Solver::wall_loads_by_body` and `Solver::shared_contacts` are
  called by `scene::run`. The scene record gains `body_loads`: per body the force, the torque about `torque_axis` (the
  body's own rotation axis: origin and direction in the record) and the moment about the global origin.

![per-body loads](body_loads.png)

## Results (`comparison.json`)
- **Failing check first:** `gpu_scene_record_reports_each_body_load` fails with the 5c24579 sources ("one load series per
  body", `logs/failing_at_base.log`) and passes at head.
- **Single body, tolerance 0:** couette (1015 values) and gear_sump (4226) equal the base reruns. The one difference is
  `wall_time_s`; revision, time, device and performance keys are skipped.
- **two_gears, old fields, tolerance 0:** identical, including the moving-body total, except the text of `loads_note`.
- **Sum of the two bodies against the total:** equal to summation round-off, not exactly (3 of 162 components are exact), because
  the same terms are added in a different order. Largest difference 1.6e-15 N and 8.0e-17 N m, i.e. 4.8e-15 and 4.6e-15 of
  the summed body magnitudes. Tolerance 1e-12 relative; the record reports this as `body_loads.sum_check`.
- **Pooled against stored lists:** two_gears identical at tolerance 0 (only the case option differs).
- **A particle touching two or three bodies:** `tests/gpu_body_loads.rs`. Oracle for body k: the same state with the other bodies
  relabelled stationary, summed by the unsplit kernel. Bit-identical in f64 and f32, with 288 and 7200 fluid particles that
  all touch at least two bodies (the larger case forces the list to grow); also identical pooled, stored and repeated.
- **Live run with shared contacts:** `two_gears_near.json` (same case, cylinder moved to a 3.3 mm gap): up to 308 records in a
  sample, sum check 4.9e-15, pass.

## Memory and cost
- Added device memory, only with two or more bodies: 4 bytes per fluid particle (40 MB at 1e7), plus 56 bytes per
  (particle, body) record for particles touching several bodies (initial list 4096 records, 0.23 MB). It grows with
  real contacts, not with bodies x particles. The existing 96 bytes per particle of `wall_load` are unchanged.
- Measured peak at 1.55M fluid + 0.92M wall particles: 1730 -> 1762 MiB. The buffers account for about 6 MiB of the 32; the
  rest was not traced.

Time per step [ms], median of 3 interleaved runs (min-max); "on" records loads on every step, pooled lists:

| case | steps | loads off, base | off, head | loads on, base | on, head |
| --- | --- | --- | --- | --- | --- |
| 61k fluid | 440 | 7.51 (7.48-7.80) | 7.51 (7.46-8.01) | 8.97 (8.97-10.37) | 7.88 (7.82-8.81) |
| 1.55M fluid | 104 | 137.6 (137.5-138.4) | 138.1 (137.7-138.6) | 229.3 (228.9-269.5) | 234.5 (233.9-332.4) |
| 1.55M fluid, narrow gap | 104 | 137.6 (137.4-137.6) | 137.7 (137.4-137.7) | 231.1 (230.5-245.0) | 231.7 (231.1-233.7) |

Loads off: no measurable change. Loads on: 0.3-2.3 % more per recorded step at 1.55M. The lower head time in the 61k row is
unexplained and is not claimed as a speed-up. Most of a recorded step's extra ~95 ms is there at base too.

## Residuals
- The narrow-gap benchmark had no shared contacts in its 0.8 ms, so the time cost of shared particles at scale is not measured.
- 1e7 particles not run; the 40 MB figure is computed.
- Loads are not validated against a reference for two bodies, and are not split into pressure and viscous parts
  (modules/measurement_architecture.md asks for that split).
- The load readback copies 96 bytes per fluid particle to the host per sample, as before.
