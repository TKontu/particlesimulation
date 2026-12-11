# M1-004: collector and fill-height pair (run notes)

The executor (R6/A1) produced these records with LLM-built code and analysis. No expert has reviewed them. All three collector runs
come from code revision 81788d7 (clean). They ran on an NVIDIA RTX A2000 12GB (CUDA_DEVICE_ORDER=PCI_BUS_ID, CUDA_VISIBLE_DEVICES=2,
PCI 00000000:06:1b.0). The figures are a simulation baseline at one resolution, not an engineering margin (decision 0002).

Cases (sha256):
- `cases/gear_sump/gear_sump_collector.json` 21c54ac617d8f8b979f657ba6f5cb0ee5d00d991c09223b7e7f7348b56c9bdc5 (FNV-1a 64 cbb13d13801bf6d2 in the records)
- `cases/gear_sump/gear_sump_collector_dry.json` 292222e9b3999bafbdcd021a8d30d0788eef3eb04ff136cdf7b97ecf4bccd7b2 (FNV 133dfb64f71fea39)
- `cases/gear_sump/gear_sump.json` is unchanged (45f44d39…, the M1-003 hash).

Commands are in cases/gear_sump/README.md ("Collector and fill-height comparison").

## Results
| run | fill | fluid particles | captured | captured mass [kg] | remaining [kg] | balance error | wall time | peak dev. mem |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| dry control (ω = 0) `dry_control/` | 27 mm | 38 248 | 0 | 0 | 0.0344232 | 0 particles, 0 kg | 508 s | 130 MiB |
| exercised `fill_pair/run_record_fill19.json` | 19 mm | 29 000 | 242 | 2.178e-4 | 0.0258822 | 0 particles, 0 kg | 439 s | 98 MiB* |
| exercised `fill_pair/run_record_fill27.json` | 27 mm | 38 248 | 4 486 | 4.0374e-3 | 0.0303858 | 0 particles, 0 kg | 594 s | 32 MiB* |

Mass per particle 9.0e-7 kg (ρ·dp³). Both exercised runs observed 2.00 revolutions at full ω in the window 0.10–0.6027 s
(2.30 revolutions in total). Each run took 26 519 steps at dt = 2.27e-5 s. No run had a NaN, neighbour overflow (still an error)
or fluid in the housing solid. Fluid inside the gear predicate, all within 1 dp (the M1-003 lattice-wall residual): 38 at 19 mm,
60 at 27 mm, 0 in the dry control. Max |u| over the run was 1.40 m/s at 19 mm and 1.36 m/s at 27 mm (guard 0.1·c0 = 1.5 m/s).

**Comparison** (`fill_pair/comparison.json`, curves `fill_pair/collected_fill{19,27}.csv`, plot `curves.png`): raising the fill from
19 to 27 mm, with nothing else changed, increased the endpoint capture from 242 to 4 486 particles (+4 244 particles = +3.82e-3 kg,
18.5 times as much). As a fraction of the initial liquid: 0.83 % at 19 mm and 11.7 % at 27 mm. At 27 mm capture rises steadily
through the window. At 19 mm it comes in a few small steps.

Visual: `frames_fill27/` (start, window start `frame_w0`, quarter points `frame_w1..3`, mid, end). The opening is the red line at
y = 45 mm. Captured particles are drawn red at their position at capture.

## (e) Regressions (revision 9f183e5, the collector code before only the collector cases changed)
- `regression_gear_sump_run_record.json` (gear_sump.json, no collector): history, torque summary, stability and end-state
  geometry are identical to validation/runs/M1-003/run_record.json. Mass is 0.0344232 kg before and after. Only the mass method text changed.
- `regression_couette_run_record.json`, `regression_hydrostatic_run_record.json`: acceptance blocks identical to the M1-003 records.

## Negative result kept
`fill_pair_c0_12_stopped.log`: the first pair at c0 = 12 m/s (revision 9f183e5) stopped at 19 mm, step 7009 (t ≈ 0.199 s), with
max |u| = 1.2010 m/s > 0.1·c0 = 1.2 m/s. The stop happened inside the run, so it wrote no record. Diagnosis: liquid thrown off
the teeth reaches about twice the tip speed (0.625 m/s), so 10 × the M1-003 speed scale was not enough margin. The guard was
not loosened. Instead c0 went to 15 m/s in both collector cases, and the dry control was rerun at 15 m/s too, so the dry control
and the exercised runs differ only in ω.

## Choices (routine, executor)
- Opening: y = 45 mm, x 63.5–80.5 mm, z 0–20 mm, normal +y. It is on the rising side, outside the tip circle (≤ 62.7 mm at that
  height) and 18 mm above the 27 mm fill. There is no catch volume: captured particles are removed at the opening.
- Capture rule: d0 < 0 ≤ d1 (signed distances to the plane along the normal), crossing point by linear interpolation, inclusive
  rectangle. Kernel `kernels/collector.cu`, compiled with -fmad=false. The GPU test checks it against the host mirror on 50 004 segments.
- Removal storage: a u32 flag per fluid particle. A captured particle is parked at x = domain max + 1 m + i · 10 · support (unique,
  far outside the neighbour grid, so it has no neighbours and is nobody's neighbour), with velocity zero. The integrator and later
  capture tests skip flagged particles. The counter is one atomicAdd (order-independent, so deterministic). Removal adds no compaction
  and keeps particle ids stable.
- Settling 0.10 s (0.05 s ramp + 0.05 s), window to 0.6027 s = 2.0 revolutions at ω = 25 rad/s. Pre-window crossings are
  neither removed nor counted: the collector is inactive before the window.
- CSV interval 5 ms: 102 rows per run (window start, every 5 ms, end).
- Mass-balance tolerance: the particle count must balance exactly; the f64 kg tolerance is 1e-12. Observed 0 in every run.
- Dry control: the gear is stopped (ω = 0); the opening is unchanged.
- start_angle_rad is 0 (the M1-003 pose) and is bundled in the case. Nonzero angles are implemented and checked only by init-only use, with no run.

## Residuals
- Peak device memory: each figure is cuMemGetInfo free at the run's start minus the minimum free observed. The fill pair runs both fills in
  one CUDA context, so the 27 mm figure (32 MiB) excludes the context and module overhead already counted in the 19 mm one (98 MiB).
  Standalone runs were 130 MiB (dry control, M1-003 regression); a standalone 27 mm run would be about the same.
- One resolution (1 mm), one opening, one ω. The capture count depends on where the opening sits. The 18.5× ratio is specific to this
  geometry. At 19 mm the capture is small (242 particles), so it is sensitive to discretisation; the refinement study is out of scope.
- Max |u| reached 93 % of the 0.1·c0 guard at 19 mm, so a longer window may need c0 ≥ 18 m/s.
- `nominal_mass_kg` (init report) ignores start_angle_rad (uses angle 0).
