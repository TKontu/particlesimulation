# M1-020 DualSPHysics reference run, Lobovský H = 300 mm (R24/A5)

All analysis here is LLM-built (R24/A5 executor). No expert has reviewed it. The bands and rules are those of
M1-012 (`validation/data/dam_break/README.md`: an LLM-built proposal that the operator accepted on 2026-12-11;
Lobovský et al. 2014 Tables 1-2, 100 repetitions), applied by `score.py` through the unchanged
`validation/runs/M1-012/compare.py` functions. There is one recorded deviation, the far-wall reach threshold
(see below).

## Outcome

DualSPHysics v5.4.0 ran with its standard 2-D validation settings on our geometry, dp and probe heights. Its
front speed is **in band**, and its sensor 1 first peak **overshoots by 2.3-6.6x the band midpoint (~103 mb; 1.8-5.1x the band top 131 mb) at every probe offset**. Our
best scheme (M1-012, limiter + δ) shows the same pattern. **The established reference code fails the same metric
in the same way, so the probe/metric is the suspect, not only our scheme.**

| quantity | DualSPHysics 5.4 | band | ours, M1-012 limiter + δ, c0 = 50 |
| --- | --- | --- | --- |
| front v/√gH | **1.695 (+8.7 %), pass** (fit t* 1.01-2.44, 126 samples, rms 6 mm) | 1.40-1.72 | 1.520 (−2.6 %), pass |
| far-wall arrival t* (ours: sensor-impact arrival) | 2.45 | (experiment ≈ 2.6) | 2.65 |
| sensor 1 first peak, offset 10 mm ≈ 1.5 h (DualSPHysics practice) | **530 mb, fail** | 75.06-130.98 mb | — |
| sensor 1 first peak, offset 5 mm | 501 mb, fail | | 476 mb at the wall, fail |
| sensor 1, range over offsets 2.5-20 mm | 233-664 mb, all fail | | |
| sensor 1, 1 ms moving mean (information only) | 155-407 mb | | 354 mb |
| sensor 3 first peak, offset 10 mm | 484 mb, fail | 39.79-49.62 mb | 239 mb, fail |

![front x/H and sensor 1 pressure against t*](front_and_pressure.png)

The sensor 1 trace rings between about −900 and +650 mb for about 0.15 t* (about 25 ms) after arrival. After that
it settles at 0-150 mb, inside or near the band. This is the same acoustic ringing at the weakly compressible c0
that M1-012 found in ours (water-hammer scale ρ·c0·u). Here c0 = 34 m/s, below our 50 m/s, and the raw first peak is
still about 5x the band. A raw per-step peak at the weakly compressible c0 is not comparable with a transducer in
real water, whichever code produces it. M1-019 (probe definition) can re-score `probes_raw.csv.gz`, which has every
sensor, every offset and every step.

The order of the dimensionless numbers is plausible. DualSPHysics' front is faster (1.70 against 1.52) and arrives
earlier (t* 2.45). It has much less dissipation than our β = 1 baseline, which reaches only 0.29.

## Settings that differ from ours, item by item

The front passes in both codes, so this list is for the front. For the impact both codes fail, so no setting
here is shown to be the cause.

| item | DualSPHysics run | ours (`cases/dam_break/lobovsky_h300*.json`) |
| --- | --- | --- |
| dimension | true 2-D x-z | quasi-2-D slab, 10 periodic z layers |
| kernel, h | quintic Wendland, h = √2 dp = 7.07 mm | Wendland C2, h = 1.5 dp = 7.5 mm |
| equation of state | Tait γ = 7, B = 164 873 Pa | linear p = c0² (ρ − ρ0) |
| c0 | 34.0 m/s (coefsound 20 × √(gH)) | 50 m/s (80 in the c80 variants) |
| momentum dissipation | artificial viscosity α = 0.02 | acoustic Riemann p*/u*, β = 1 or low-dissipation limiter |
| physical viscosity | none (artificial only) | Morris laminar, μ = 0.00089 Pa·s |
| density diffusion | Fourtakas DDT, δ = 0.1 | none, or δ-SPH δ = 0.1 in the `_delta` cases |
| shifting | none | none, or shifting in the `_shift` cases |
| walls | dynamic boundary (DBC), one particle line | 3 wall layers |
| fluid–wall gap | about 1.8 dp at rest against the far wall (DBC repulsion) | wall face at x = 0 / Lx |
| time integration | Verlet (Euler every 40 steps), CFL 0.2 | symplectic Euler, CFL 0.25 |
| precision | FP32 | FP64 |
| initial state | hydrostatic density | hydrostatic (`hydrostatic_init`) |
| steps to 1.2 s | 30 929 | 35 200 (baseline, c0 = 50) |
| probe | Shepard mean of fluid density at a point, kclimit 0.05, 2.5-20 mm off the wall particle line | Shepard mean of fluid p at the wall point |

## Deviations and caveats

- **Far-wall reach threshold.** The M1-012 rule ends the fit when the front reaches x ≥ Lx − dp. Under DBC the
  fluid stops about 1.8 dp short of the wall particle line: the maximum fluid x is 1.6007-1.6020 m from 0.45 s on.
  So that rule is never met, and the fit would run through the stagnant phase (it gives 0.265). `score.py` uses
  Lx − 2 dp = 1.600 m instead. The fit window ends at t* 2.44, just before stagnation.
- **Front band.** Our band is y < 10 mm above a wall face at y = 0 (two particle rows). Here it is z < 12.5 mm
  above the wall particle line, which gives the two lowest fluid rows (z = 5 and 10 mm).
- **Sensor 1 at the wall line (offset 0 and 1.25 mm)** gives no value. z = 3 mm lies below the first fluid row and
  next to the boundary line, so the fluid kernel sum stays below kclimit 0.05. Sensor 1 is scored from offset
  2.5 mm on.
- **"Standard settings"** here means the parameter set of the official 2-D validation example
  `examples/main/01_DamBreak/CaseDambreakVal2D_Def.xml`. Changed from it: geometry, dp, rhop0 = 997, TimeMax 1.2,
  TimeOut 2 ms, and the gauges. The 3-D example uses α = 0.1. It was not run.
- **Gauge kclimit.** The first attempt used kclimit "none", which in v5.4 also turns off the Shepard
  normalisation (sum V W ρ is not divided by sum V W). It gave unnormalised values (20-280) and was discarded. The
  rerun (this record) uses kclimit 0.05.
- One run only, at one resolution (dp = 5 mm, the same as ours). No convergence study.

## Run facts

- DualSPHysics v5.4.0 from the official repository https://github.com/DualSPHysics/DualSPHysics, tag v5.4.0
  (commit c00d28bc206f0ac552e6ffa5b69755f78eba00fd; solver \version 5.4.354). Licence LGPL-2.1. It is used as an
  external reference solver (architecture.md, principle 8). It is installed outside the repo at
  /work/tools/DualSPHysics-5.4.0, and no code or binaries are committed. Build: shipped Makefile with
  DIRTOOLKIT=/usr/local/cuda (CUDA 12.8) and `CC=g++ -include cstdint` (GCC 13), with no source change.
  The build took about 50 min under gq cpu leases.
- Run: RTX 3090 GPU 0, gq lease a2901d8005, 225.7 s wall, 30 929 steps, 7200 fluid + 563 boundary particles, exit
  code 0. A first run under lease e6f8f32a90 was discarded because of the gauge kclimit above.
- Files: `make_case.py` (writes the case file), `run.sh` (GenCase → solver → PartVTK → `front.py`), `score.py`,
  `scores.json`, `run_record.json`, `front.csv`, `probes_raw.csv.gz` (t_s and p in Pa for s1-s4 at 17 offsets,
  every step, 25.8 kHz mean), `front_and_pressure.png`.
- Reproduce:
  `gq run -c gpu.3090#0 -e 10m -- validation/runs/M1-020/run.sh /work/tools/m1020_out && python3 validation/runs/M1-020/score.py /work/tools/m1020_out`
- **Input file rewritten on 2026-12-13** (M1-071, LLM-built), values unchanged. `make_case.py` now writes the case from our own settings. The recorded run used the old file,
  which was derived from the LGPL example named above; it is in the git history. How equality was shown: GenCase makes a byte-identical start file from both,
  with the same checksum as in the recorded run. The solver gives byte-identical frames and probe values up to 0.05 s (1218 steps, CPU, one thread). The full run was not repeated.
  Entries whose documented default is our value are no longer written.
