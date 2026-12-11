# M1-007: performance on the 1 mm gear_sump collector case (run notes)

LLM-built (R8/A3 executor): the code, the runs and this analysis. No expert has reviewed them. Every run below used
code revision 2f27072 (clean) unless marked base, and ran on an NVIDIA RTX A2000 12GB, GPU 3 (CUDA_DEVICE_ORDER=PCI_BUS_ID,
PCI 00000000:06:1c.0) under gq leases. GPU 3 is shared with the tei/infinity services, so wall times carry device-sharing noise
(see Residuals). The tolerances were declared in `TOLERANCES.md` (commit 078ccdf) before any comparison ran.

## What changed
- `wcsph.precision` (`"f64"` default | `"f32"`), in the general solver block that every case uses, with CLI override `--precision`.
  In f32 mode the rates kernel (`ps_wcsph_rates_f32`) evaluates the Wendland gradient, Riemann flux, viscous term and per-particle
  sums in FP32. The neighbour traversal (`ps_neighbours_f32`) does its distance test in FP32. Kept in FP64: stored positions, velocities and
  density, pair separations (subtracted in double, then cast), density offsets ρ − ρ0 behind the pressures, the integrator, and
  the wall-load force and moment sums. The kernels are templates, so the f64 path does the same arithmetic as before. The
  FP64 head runs reproduce the base captured counts and CSV curves exactly.
- `wcsph.guard_interval_steps` N (default 1 = the earlier behaviour; `--guard-interval`). The non-finite count, max |u|² and
  the neighbour-overflow maximum accumulate on the device. They are read back and enforced every N steps, on every load-recording
  (history) step and on the last step. Detection latency is at most N − 1 steps: at N = 50 and dt = 2.27e-5 s that is 1.1 ms
  simulated. A run still stops with an error. Until then, a NaN can spread, or truncated neighbour lists can be used, for at most 49 steps.
  The `max_speed` in history samples is the maximum over the steps since the previous readback (with N = 1, the step's own value).
- Timers (`crates/particlesimulation/src/timing.rs`). CUDA events time the GPU stages on readback steps; a wall clock times the guard
  readback and the loop's I/O. Every solver run record (hydrostatic, Couette, gear_sump) gets an additive `performance` block:
  per-stage times, `particle_steps_per_second` (fluid particles × steps / loop wall time) and `all_particle_steps_per_second`.

## Profile (timers; ncu and nsys not available)
`ncu` refused: ERR_NVGPUCTRPERM, no permission for GPU performance counters (`profile_short/ncu_f64_permission_error.txt`). nsys is
not installed. The profile therefore rests on the in-code timers. `profile_short/` has 0.12 s runs of the 19 mm case
(5 280 steps, collector active from 0.1 s) in all four combinations:

| run (0.12 s, 19 mm) | wall [s] | particle-steps/s | neighbour list [ms/step] | rates [ms/step] |
| --- | --- | --- | --- | --- |
| f64, N = 1 | 78.5 | 1.95e6 | 7.04 | 7.28 |
| f64, N = 50 | 79.1 | 1.94e6 | 7.21 | 7.71 |
| f32, N = 1 | 26.6 | 5.75e6 | 2.59 | 1.42 |
| f32, N = 50 | 24.1 | 6.35e6 | 2.72 | 1.99* |

\*The N = 50 sample is about half load-recording steps, and those write wall loads, so the rates mean is biased up.

Findings:
- At FP64 two kernels take 95 % of the step: the neighbour traversal and the fused rates kernel, roughly equal. Hash, sort,
  kinematics, integration and collector together are < 0.3 ms/step. The FP64 units are the bottleneck: FP32 cuts rates 5× and the
  traversal 2.7×.
- The guard interval gains nothing at FP64 (the GPU is the limit). At FP32 it gains about 10 %, because the per-step sync then costs as
  much as a small kernel.
- At FP32 the neighbour traversal is now the largest stage: 61 % at 19 mm, 70 % at 27 mm. It reads 27 cells × ~27 candidates per
  particle for ~110 neighbours, with uncoalesced FP64 position loads (particle data stays in id order). That is the next target (see
  follow-ups).

## Full-length comparison (0.6027 s, 26 519 steps; `full/`, `comparison.json`)

| run | precision, N | captured | captured [kg] | wall [s] | particle-steps/s | neighbour list / rates [ms/step] |
| --- | --- | --- | --- | --- | --- | --- |
| 19 mm | f64, 1 | 242 | 2.178e-4 | 429.8 | 1.79e6 | 7.56 / 7.77 |
| 19 mm | f32, 50 | 242 | 2.178e-4 | 131.7 | 5.84e6 | 3.03 / 1.93 |
| 27 mm | f64, 1 | 4 486 | 4.0374e-3 | 591.4 | 1.71e6 | 12.25 / 9.50 |
| 27 mm | f32, 50 | 4 486 | 4.0374e-3 | 189.4 | 5.36e6 | 5.00 / 2.32 |
| hydrostatic | f64, 1 | — | — | 192.4 | 2.05e6 | 2.89 / 4.60 |
| hydrostatic | f32, 50 | — | — | 50.4 | 7.83e6 | 1.02 / 0.94 |
| Couette | f64, 1 | — | — | 383.8 | 1.26e6 | 18.39 / 14.75 |
| Couette | f32, 50 | — | — | 82.6 | 5.84e6 | 3.80 / 4.10 |

**Speed-up (wall time, same device, same lease, sequential): 3.26× at 19 mm, 3.12× at 27 mm, 3.82× hydrostatic, 4.65× Couette.**
The M1-003 basis was about 2e6 particle-steps/s. The 1 mm collector case now runs at 5.4–5.8e6.

Against the declared tolerances:
- Collector captured mass, FP32 vs FP64: 0 % difference at 19 mm (tolerance 6.3 %) and at 27 mm (13.7 %). The 27 − 19 mm
  difference is identical (14 %). **Pass.** The curves are not identical: at 27 mm they differ by up to 4 particles mid-window
  (CSV row 92: 4 240 vs 4 244) and meet again by the end. At 19 mm they are identical. Mean gear torque agrees to 1.3e-5 relative
  (27 mm) and max |u| to 2e-6 relative.
- Mass balance exact in all four collector runs. M1-003/M1-004 end checks pass (no fluid past the wall layer, none non-finite).
  max |u| ≤ 1.40 m/s < 0.1·c0 = 1.5 m/s.
- Hydrostatic: acceptance passes in both modes. Pressure errors at the three depths are 0.281 %, 0.424 % and 0.558 % in both (identical to 3
  significant figures; criterion 2 %). Residual velocity is 3.2595e-5 vs 3.2593e-5 m/s (threshold 9.9e-3).
- Couette: acceptance passes in both modes. Profile error is 0.229 % of ω R1 in both (criterion 3 %). Torque error is −0.519 % in both (3 %).
- Collector crossing: `tests/gpu_collector.rs` passes at head (the collector kernel is unchanged and FP64).

FP64 path vs base: the head f64/N = 1 runs give 242 and 4 486 captured, the same as the base binary 2b12989 rerun on GPU 3
(`base_fp64_2b12989/`) and the M1-004 records. The CSV curves are identical to the base reruns.

## Memory layout and projection (`memory_model.py`, `memory_model.json`)
Bytes per particle from the allocations at the head:
- every particle (fluid and wall): 820 B. Positions 24, sort keys/values 16, counts 4, **neighbour list 192 × 4 = 768**, CUB temp ≈ 8.
- plus per fluid particle: 196 B (state and rates 64, removal flag 4, wall loads 96, collector previous position and capture x 32).
- plus per wall particle: 156 B.

The neighbour list is 76 % of a fluid particle's 1 016 B. The f32 mode does not change the layout: stored state stays FP64, so
peak device memory is the same in both modes (98 MiB at 19 mm, 130 MiB at 27 mm). The model is 4.7 MB below the measured
allocation at 19 mm and 28.8 MB below it at 27 mm. The difference is module, cell-table and allocation-granularity overhead, and it was not
broken down further. Projection (model only, overhead excluded): **1e6 particles ≈ 0.92–0.94 GiB; 1e7 ≈ 9.2–9.4 GiB** (wall share 70 %
as here, or 30 %). 1e6 fits easily. 1e7 does not fit the 6 GB lane cap, is marginal on a 12 GB A2000 and fits a 24 GB RTX 3090.
This is debt, recorded below.

## Choices (routine, executor)
- f64 stays the default and N = 1 stays the default, so every earlier case and record reproduces unchanged. The f32/N = 50 path is opt-in by
  config or CLI. Making it the default is a decision for the planner/operator (proposed in the PR).
- Per-particle sums are FP32 in f32 mode. FP64 accumulation would cost about 4 DP adds per pair, more than the whole FP32 pair maths on
  these GPUs. The hydrostatic and Couette numbers above show no measurable effect. Wall-load sums stay FP64.
- FP32 neighbour test: positions are cast to float before subtraction. Only pairs within float rounding of r = 2h can flip, where the
  Wendland C2 gradient is ~0. Cell assignment stays FP64, so candidates are unchanged.
- GPU stage timing is sampled on readback steps (no extra synchronisation). Totals are the mean × steps.

## Flag lifecycle
- `wcsph.precision`: remove the f64 option (keep only f32) once f32 has also passed the hydrostatic, Couette and collector comparisons at
  the next resolution in use (0.5 mm, M1-006) and a recorded decision makes f32 the default.
- `wcsph.guard_interval_steps`: a tuning knob, not a temporary flag. The default stays 1 until the same decision sets it (50 proposed).

## Residuals
- ncu/nsys were unavailable (performance-counter permission, not installed). There is no hardware-counter profile and no
  occupancy or memory-throughput figures.
- GPU 3 is shared with tei/infinity. The base binary reruns took 569 s (19 mm) and 671 s (27 mm), while the bit-identical head f64 runs
  took 430 s and 591 s about an hour later. That spread (up to 25 %) is device-sharing noise, not code. The f64 and f32 runs being compared
  ran back to back in one lease. The short runs, taken in a separate lease, give a consistent 3.0–3.3×.
- With N = 50, the collector CSV row readback (every 5 ms) and the history load readbacks become the sync points. Their wait for the
  GPU therefore shows up in `io` (7–10 s) instead of `guard_readback`.
- The model-vs-measured memory residual at 27 mm (28.8 MB) is not explained in detail.
- build.rs re-runs on `.git/HEAD` only, which in a git worktree is a file pointer, so a commit does not refresh `code_revision`. build.rs was
  touched before the release build, and the records carry the correct 2f27072.
- One resolution (1 mm). f32 at 0.5 mm is not run here.
