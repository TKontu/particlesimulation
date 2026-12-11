# Cap scheme tweaking; diagnose the dam break with references; run foundations in parallel

The operator (TKontu) ruled on 2026-12-11, through the loop manager.

## Basis

Three consecutive items tuned the WCSPH scheme against the Lobovský dam break without passing it:

- M1-015: particle shifting;
- M1-016: wall pressure treatments;
- M1-017: tensile control, in progress.

The front speed passes. No variant reaches 1.2 s, and the sensor-1 first peak is 816–1080 mb against the measured 75–131 mb band. Meanwhile M1-013 (general case schema) and M1-014 (performance round 2) have not started, though they do not depend on the dam break.

## Decision

1. **After M1-017, start no further scheme-tweak items** until items 2 and 3 have reported.
2. **Pressure-probe audit.** Check how the sensor-1 peak is measured: kernel-interpolated pressure over a sensor-sized area rather than a single particle, position relative to the wall, output rate against the experiment's 20 kHz, and the filtering used in published SPH comparisons. Re-evaluate existing dam-break runs with the corrected probe before new physics work.
3. **External reference run.** Run the same Lobovský H = 300 mm case in DualSPHysics, the project's external reference solver (architecture policy), with its standard settings and the same probe definition. If DualSPHysics passes, the defect is in our scheme; compare settings item by item. If it also overshoots, revisit the probe or the metric. Record the version and licence notes; use it as a reference only.
4. **Run M1-013 and M1-014 now, in parallel lanes** on free GPUs (M1-013 needs none), alongside the dam-break diagnosis. Decision 0006 and 0007 constraints apply.
