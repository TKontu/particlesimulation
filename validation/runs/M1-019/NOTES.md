# M1-019 dam-break sensor-1 probe audit (R24/A4)

All analysis here is LLM-built (R24/A4 executor, Claude); no expert has reviewed it. Metric and band are unchanged:
`validation/data/dam_break/README.md` (LLM-built proposal, operator-accepted 2026-12-11; Lobovský et al. 2014 Table 2,
sensor 1 first-peak 2.5–97.5 % band 75.06–130.98 mb, median 91.44 mb, 100 runs). Whether the accepted metric
should change is the operator's decision; this item only reports both probes.

## 1. How sensor 1 is measured today (line probe, M1-012..M1-017)

- Code: `kernels/probes.cu` `ps_dam_break_probes`, host `DeviceProbes::read` / `reading_from` (`dam_break.rs`).
- Definition: Shepard mean of fluid pressure p = c0² (ρ − ρ0) with weight W(r_xy) V_j, Wendland C2, about the point
  (x, y) = (1.61, 0.003) m, with r_xy the in-plane distance. In the z-periodic slab this is the average over the
  gauge *line* along z. Only fluid particles contribute; the wall (dummy) particles are ignored.
- Sample support: radius 2h = 15 mm (h = 1.5 dp, dp = 5 mm). The gauge sits on the wall face x = 1.61 m, so it only
  sees fluid on one side. The nearest fluid row is at x ≈ 1.6075 m and y = 2.5 mm; in effect the probe averages
  fluid within 15 mm of the corner.
- Output rate: every step (probe_interval_steps = 1): 29.3 kHz at c0 = 50, 46.9 kHz at c0 = 80, ≥ 20 kHz as required.

## 2. New area probe (additive; default output unchanged)

- Case field `probes[].sensor_diameter_m` (default absent, which means no change). When it is set, the CSV gains a
  column `pa_<name>_pa` and the run record gains `max_area_probe_pressure_pa` and `area_probe_model`.
- Definition: the mean over 13 equal-area quadrature points (square grid of pitch r/2 inside the disk) on the sensing
  disk. The disk lies on the wall plane x = x_m, centred at y_m and the slab mid-plane. Each point is a 3-D Shepard
  interpolation of fluid p (z periodic). A point with no fluid within 2h reads 0 Pa gauge (air); a sensor with no wet
  point reads empty. Kernel `ps_dam_break_area_probes`, host `DeviceAreaProbes`, `area_average`, `disk_quadrature`.
- Source of the geometry: Lobovský et al. (2014), J. Fluids Struct. 48, 407–434, §2.5.2 (arXiv:1308.0115):
  KULITE XTL-190 series, **4.2 mm sensing diameter**, sensor 1 centre 3 mm above the bed, sampled at **20 kHz**.
- Time treatments in `rescore.py`, all reported:
  - **raw**: the accepted rule.
  - **20kHz**: per-step samples averaged in 50 µs bins, which models the experiment's sampling.
  - **1ms**: moving mean, information only, as in M1-012..017.
- **Published SPH filtering: not located.** Lobovský 2014 states no filter. Searches did not turn up an SPH comparison
  of this case that states its probe filter; the candidate papers were not readable (ResearchGate 403), or did not
  state one (Jandaghian et al., arXiv:2110.10076, extracts every 0.02 s with no filter). So no low-pass filter is
  applied here. The residual is to pin a published filter if the operator wants one, e.g. from the DualSPHysics
  reference in M1-020.
- Tests:
  - host: `disk_quadrature_is_symmetric_and_inside`, `area_average_means_point_ratios_and_dry_points_read_zero`,
    `sensor_diameter_is_additive`.
  - GPU: `tests/gpu_dam_break_probes.rs`, device against host oracle on in-column, partly wet and dry sensors, plus
    a hydrostatic check within 2 %.

## 3. Re-score (sensor 1 first peak, mb; band 75.06–130.98)

The reruns cover every scheme in the M1-012/015/016/017 records that reached sensor-1 impact. They are case copies in
`cases/` (`make_cases.py`) that only add `sensor_diameter_m` = 4.2 mm, with end time 0.5 s and no frames. Records with
no impact (M1-012 without limiter, `_limiter`, `_c80`, `_limiter_delta_c80`; M1-016 `adami`, `pairnn`,
`shift_adami`) have no peak to re-score. Full numbers: `probe_rescore.json`. Plot: `probe_rescore.png`.

| scheme (lobovsky_h300_…) | recorded line raw | rerun end | rerun line raw / 20 kHz / 1 ms | rerun area raw / 20 kHz / 1 ms |
| --- | --- | --- | --- | --- |
| limiter_delta | 476 (M1-012) | 0.500 | 388 / 388 / 336 | 390 / 390 / 338 |
| limiter_delta_shift | 1055 (M1-015) | 0.500 | 1079 / 1079 / 885 | 1064 / 1064 / 856 |
| limiter_delta_adami_nn | 816 (M1-016) | 0.492 stop | 1053 / 1053 / 890 | 1053 / 1053 / 891 |
| limiter_delta_shift_adami_nn | 1034 (M1-016) | 0.500 | 1133 / 1132 / 1083 | 1166 / 1166 / 1049 |
| limiter_delta_shift_pairnn | 1080 (M1-016) | 0.500 | 864 / 864 / 811 | 953 / 953 / 887 |
| …_pairnn_tc0 | 1208 (M1-017) | 0.447 stop | 1336 / 1336 / 1268 † | 1048 / 1048 / 1011 † |
| …_pairnn_tc10k | 1111 (M1-017) | 0.500 | 1199 / 1199 / 1111 | 807 / 807 / 782 |
| …_pairnn_c80 | 792 (M1-017) | 0.363 stop | no impact before stop | no impact before stop |
| …_pairnn_tc0_c80 | 2120 (M1-017) | 0.500 | 2239 / 2238 / 1977 | 1983 / 1981 / 1775 |
| …_shift_adami_nn_tc0 | 1286 (M1-017) | 0.451 stop | 1489 / 1489 / 1365 † | 1458 / 1458 / 1332 † |

† The speed guard stopped the run about 5 ms or less after arrival, so the value is a lower bound. No rerun covers the rule's full
window: it ends at arrival + 0.087 s = 0.53–0.55 s, after the 0.5 s end time. In the other runs the peak falls 2–5 ms
after arrival with at least 30 ms recorded after it, so a later, higher maximum is unlikely but not excluded.
Re-scoring the recorded
line-probe CSVs reproduces every recorded raw peak exactly (`<scheme>@M1-0xx` rows in `probe_rescore.json`).

## Findings (LLM-built)

- **No probe definition tried here brings a scheme into the band.** The area probe moves the peak by −33 % to +10 % against
  the line probe in the same run. The lowest value with either probe and any time treatment is limiter_delta at 336 mb
  (line, 1 ms), 2.6x the band top (131 mb). The −33 % to +10 % is not a measured sensor-area effect: the disk (±2.1 mm)
  is small against the 15 mm kernel support, so the area probe acts as a point probe at the slab mid-plane, while the line
  probe averages the whole z period. This run set cannot separate sensor area from z sampling.
- **The DualSPHysics reference fails the same way under these time treatments** (`rescore_m1020.py`,
  `rescore_m1020.json`; sensor 1, 15 gauge offsets of 2.5–20 mm): raw 233–664 mb, 20 kHz 233–661 mb, 1 ms 168–567 mb,
  none in band. The area probe cannot be applied to it, because M1-020 stored point gauges only.
- **The 20 kHz sampling is not the issue.** The solver step is 21–34 µs, so 50 µs bins hold one to three samples and
  change the peak by < 0.2 %. A 1 ms mean lowers it by 3–20 %: the pulse is wider than a sample (full width at half
  maximum about 1–4 ms in most runs, about 7 ms for limiter_delta; reviewer's measurement). 10–30 ms after the peak the
  line-probe mean is 56–137 mb, around the band, with excursions up to 367 mb in five runs.
- **The probe cannot resolve the sensor.** The 2h = 15 mm kernel support is 3.6× the 4.2 mm sensor, so any
  kernel-interpolated probe at dp = 5 mm averages over the whole corner. A probe that matches the sensor's area needs
  2h ≲ 4 mm (dp ≲ 1.4 mm), which is a resolution study (not in scope).
- **Single runs do not give a stable peak.** The line peak of the reruns differs from the recorded runs by −20 % to +29 %
  (e.g. shift_pairnn 1080 → 864 mb, adami_nn 816 → 1053 mb), and the stops move: tc0 reached 1.2 s in M1-017 but stopped
  at 0.447 s here, and c80 stopped at 0.363 s here against 0.527 s before. **The cause is not isolated.** The reruns are
  not exact repeats: dt = end_time / steps, so the shorter end time changed dt by 2e-5 relative (c0 = 50: 3.4090909e-5 →
  3.4090134e-5 s); the code revision differs too, and in some cases the device. So this shows neither sensitivity to dt
  alone nor run-to-run nondeterminism (the only floating-point atomics are in the probe readout). Until it is isolated,
  one run per scheme should not be used to rank schemes by peak or to claim stability to 1.2 s.
- Proposal for the operator (not a decision): keep the accepted metric. The failure is a ~10× acoustic first-contact
  pulse that the DualSPHysics reference shows too. If the operator rules that a filter may be used, add a published filter first
  (residual above). The next informative item is a first-impact resolution / c0 study, after an exact-repeat and perturbed-dt check of one scheme.

## Run facts

- Binary: release, built from the tree committed as 99173d7. The records say `code_revision`
  `ac131c7…-dirty` because the build ran before that commit; the source is identical to 99173d7.
- Devices: RTX A2000 12 GB #4 (lease 799445fd24: limiter_delta, limiter_delta_shift, limiter_delta_adami_nn,
  pairnn_c80, shift_adami_nn_tc0) and #3 (lease a8bebcdde9, 4 GB share: the other five). CUDA_DEVICE_ORDER=PCI_BUS_ID,
  FP64. Five runs per GPU in parallel, about 78 min each. Commands: `run_batch.sh`; logs: `logs/`.
- Four runs stopped on the speed guard (logs/*.err); they wrote probe CSVs but no run record.
- GPU gate: `cargo test --workspace --features gpu` passed (all suites, including gpu_dam_break_probes). **The gq
  broker was unreachable when it started, so it ran without a lease** on the default device; the stale lease
  52239971b7 was released afterwards.
- Merged head 3f24557 (main with M1-014 and M1-020): GPU gate rerun under a gq lease; result in PR #62.
- Test limit: the area-probe GPU test does not reach the periodic z wrap (sensors sit at mid-slab, 25 mm from the
  boundary, reach 17 mm). No current case reaches it either; a thinner slab would need that test first.
