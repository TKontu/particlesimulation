# M1-006 records (closed R13 as not converged, start-up dominated; decision 0007)

M1-006 was closed in R13 by operator ruling (decision 0007, PR #27). The 27 mm rerun at c0 = 16.5 m/s below finished afterwards in lane m1-006 and is an **addendum, not an acceptance input**. Do not quote capture magnitudes or ratios from the gear-sump case (decision 0007; M1-009). The executor's notes follow unchanged.

# M1-006: the fill-height pair at a third spacing (0.5 mm) (run notes)

The executor (R8/A1) produced these records with LLM-built analysis. No expert has reviewed them. The figures are a simulation baseline,
not an engineering margin (decision 0002). There are no code changes: the runs use code revision 2b12989 (clean). The 1 mm and 0.75 mm
figures are the committed M1-004 and M1-005 records.

Device: NVIDIA RTX A2000 12GB, CUDA_DEVICE_ORDER=PCI_BUS_ID. The 19 mm run used GPU 2 (gq lease aa2fa1c69e). The first 27 mm run used GPU 4 (lease 5a52d388c2) and
tripped the guard; the 27 mm rerun used GPU 4 (lease ab3b99e0d2). Each run was a separate process, so the peak memory figures are standalone.

Cases (sha256 / FNV):
- `cases/gear_sump/gear_sump_collector_dp05.json` 8261fa6a…8c70 (FNV 67a1de09bfed66c0): `gear_sump_collector_dp075.json` with `spacing_m` 0.00075 → 0.0005 and `max_particles` 400 000 → 600 000.
- `cases/gear_sump/gear_sump_collector_dp05_c165.json` fbb1864b…006e (FNV 492be6814b97b312): the same as dp05 plus `sound_speed_m_s` 15 → 16.5 (used for 27 mm only).

## Choices (routine, executor)
- **max_particles 600 000.** At 400 000, init-only failed: "gear_sump needs 513 076 particles, above max_particles = 400000". At 27 mm the case has 312 660 fluid + 278 512 wall = 591 172 particles. max_neighbours stays at 192 with no overflow.
- **c0 16.5 m/s at 27 mm.** At c0 = 15, the 27 mm run stopped at step 32 939 of 53 038: max |u| = 1.50003 m/s > 0.1·c0 = 1.5 m/s (log `dp05/log_fill27_c0_15_guard_trip.txt`, after ~1.7 h).
  The guard (0.1·c0) is unchanged; only c0 was raised. 16.5 rather than 18 was chosen to fit the GPU budget (steps ×1.1 instead of ×1.2).
  The 19 mm run stayed at c0 = 15 (no trip). So the 0.5 mm pair is **not c0-consistent**: 27 mm at 16.5, 19 mm at 15. This confound is a residual.
- **The dry control was skipped.** Capture was 0 at both earlier spacings, and the GPU time had already run past the budget (below).
- **Converging rule** (`compare.py`, LLM-built): with equal 0.25 mm refinement steps, a quantity is "converging" if the change over the second step has the same sign as the change over the first and is smaller in magnitude.
  A Richardson-style order fit (f = f0 + C·h^p over 1, 0.75 and 0.5 mm) is also reported. It assumes monotone asymptotic behaviour, one run per spacing and no run-to-run variance.

## Commands

```sh
cargo build --release
target/release/particlesimulation run cases/gear_sump/gear_sump_collector_dp05.json --init-only --out validation/runs/M1-006/dp05/init_only_record.json
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=2 target/release/particlesimulation run cases/gear_sump/gear_sump_collector_dp05.json --fill-height 0.019 --out validation/runs/M1-006/dp05/run_record_fill19.json --csv validation/runs/M1-006/dp05/collected_fill19.csv
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=4 target/release/particlesimulation run cases/gear_sump/gear_sump_collector_dp05_c165.json --fill-height 0.027 --out validation/runs/M1-006/dp05/run_record_fill27.json --csv validation/runs/M1-006/dp05/collected_fill27.csv
python3 -I validation/runs/M1-006/compare.py
```

## Results (0.5 mm; earlier spacings in M1-005/NOTES.md)
| fill | fluid particles | c0 | dt | steps | captured | captured [kg] | fraction of initial | balance error | wall | peak dev. mem |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 19 | 234 564 | 15 | 1.136e-5 | 53 038 | 9 944 | 1.1187e-3 | 4.24 % | 0 / 0 kg | 6 226 s (1.73 h) | 514 MiB |
| 27 | 312 660 | 16.5 | 1.033e-5 | 58 342 | 59 050 | 6.6431e-3 | 18.89 % | 0 / 0 kg | 15 941 s (4.43 h) | 578 MiB |

Both runs: 2.00 revolutions in the window, no NaN, CSV 102 rows, acceptance pass (strict inside-solid false, as in M1-004/005).

## Three-spacing comparison (`comparison.json`, plot `curves_three_spacings.png`)

![captured mass at three spacings](curves_three_spacings.png)

| quantity | 1 mm | 0.75 mm | 0.5 mm | converging (rule) |
| --- | --- | --- | --- | --- |
| 27 mm capture, % of initial | 11.73 | 15.22 | 18.89 | no (+3.5 then +3.7 points) |
| 19 mm capture, % of initial | 0.83 | 0.97 | 4.24 | no (+0.14 then +3.27 points) |
| 27 − 19 difference [kg] | 3.820e-3 | 4.896e-3 | 5.524e-3 | yes (+1.08e-3 then +0.63e-3; p ≈ 2.6) |
| 27 − 19 difference, points | 10.9 | 14.2 | 14.6 | yes (p ≈ 7.7, not credible from three points) |

- **Direction survives:** 27 mm captures far more than 19 mm at all three spacings.
- **Magnitude is not converging:** the 27 mm capture rose by the same amount again (11.7 → 15.2 → 18.9 %), with no contraction.
  The 19 mm capture jumped ×4.4 at 0.5 mm: in the first ~0.05 s of the window it captures at almost the same rate as 27 mm (plot).
  At 1 mm and 0.75 mm, the liquid could not reach the opening at the low fill; at 0.5 mm, the gear-tip film is resolved and some of it can.
  The apparent convergence of the difference comes from both captures rising together. It is not evidence of a converged quantity.
- The 27 mm rerun used a higher c0 (16.5 vs 15), so part of its 0.75 → 0.5 change may come from c0, not from spacing. This is unresolved.

## Budget overruns (honest record)
- The 27 mm rerun took 4.43 h wall, over the 4 h per-run limit. The forecast from the tripped run (2.7 h at c0 = 15, ×1.1) was 3.0 h; the actual time per step was higher in the late, high-capture phase.
- Lane GPU time was 1.73 h (19) + ~1.74 h (tripped 27) + 4.43 h (27 rerun) + ~0.01 h (gate) ≈ 7.9 h, over the 7 h lane limit.
  The rerun was launched with a forecast inside the budget. The 0.55 mm fallback was not taken: the init-only and first-run forecasts were under 4 h.

## Residuals
- Magnitude unconverged at 0.5 mm; a converged capture value cannot be quoted. Only the ranking is supported.
- The 0.5 mm pair has a c0 inconsistency (27 at 16.5, 19 at 15); the 1 and 0.75 mm runs were at 15.
- No dry control at 0.5 mm.
- One run per spacing; no run-to-run variance.
