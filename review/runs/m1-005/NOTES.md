# M1-005: does the fill-height result survive refinement? (run notes)

The executor (R7/A1) produced these records with LLM-built analysis. No expert has reviewed them. The figures are a simulation baseline,
not an engineering margin (decision 0002). There are no code changes: the runs use code revision 20a1ae5 (clean), and the 1 mm figures
are the committed M1-004 records (revision 81788d7, with the same collector code path).

Device: NVIDIA RTX A2000 12GB, CUDA_DEVICE_ORDER=PCI_BUS_ID, CUDA_VISIBLE_DEVICES=2. Each run was a separate process (standalone peak memory).

Cases (sha256). Each is identical to its M1-004 counterpart except `spacing_m` 0.001 → 0.00075:
- `cases/gear_sump/gear_sump_collector_dp075.json` 0b8ca32b…27fb7b (FNV 88cd529620c3dd7b)
- `cases/gear_sump/gear_sump_collector_dry_dp075.json` bc7de036…69b2 (FNV f5b69438a6acb346)

## Choices (routine, executor)
- Spacing 0.75 mm. The longest run took 36 min, under the 60 min limit.
- c0 stays at 15 m/s. The guard never tripped: max |u| was 1.08 m/s at 19 mm and 1.22 m/s at 27 mm, against a guard of 1.5 m/s. The runs are c0-consistent with the 1 mm runs, so no 1 mm rerun was needed.
- max_neighbours 192 and max_particles 400 000 are unchanged. There was no overflow, and the largest case has 212 046 particles.
- "Comparable to the effect" (todo.md rule) is defined in `compare.py` as |shift in difference| ≥ 0.5 × the 1 mm difference.

## Commands

```sh
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=2 target/release/particlesimulation run cases/gear_sump/gear_sump_collector_dry_dp075.json --out validation/runs/M1-005/dp075/run_record_dry.json --csv validation/runs/M1-005/dp075/collected_dry.csv
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=2 target/release/particlesimulation run cases/gear_sump/gear_sump_collector_dp075.json --fill-height 0.019 --out validation/runs/M1-005/dp075/run_record_fill19.json --csv validation/runs/M1-005/dp075/collected_fill19.csv
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=2 target/release/particlesimulation run cases/gear_sump/gear_sump_collector_dp075.json --fill-height 0.027 --out validation/runs/M1-005/dp075/run_record_fill27.json --csv validation/runs/M1-005/dp075/collected_fill27.csv
python3 -I validation/runs/M1-005/compare.py
```

Logs are in `dp075/log_*.txt`.

## Results
| spacing | fill | fluid particles | mass/particle [kg] | captured | captured [kg] | fraction of initial | balance error | wall | peak dev. mem |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 mm | dry 27 | 38 248 | 9.0e-7 | 0 | 0 | 0 % | 0 / 0 kg | 510 s | 130 MiB |
| 1 mm | 19 | 29 000 | 9.0e-7 | 242 | 2.178e-4 | 0.83 % | 0 / 0 kg | 440 s | 98 MiB (shared context) |
| 1 mm | 27 | 38 248 | 9.0e-7 | 4 486 | 4.0374e-3 | 11.73 % | 0 / 0 kg | 596 s | 32 MiB (shared context) |
| 0.75 mm | dry 27 | 88 972 | 3.797e-7 | 0 | 0 | 0 % | 0 / 0 kg | 1 329 s | 226 MiB |
| 0.75 mm | 19 | 66 460 | 3.797e-7 | 646 | 2.4528e-4 | 0.97 % | 0 / 3.5e-18 kg | 1 123 s | 194 MiB |
| 0.75 mm | 27 | 88 972 | 3.797e-7 | 13 542 | 5.1417e-3 | 15.22 % | 0 / 0 kg | 2 176 s | 226 MiB |

At 0.75 mm, every run took 35 359 steps at dt = 1.705e-5 s, with 2.00 revolutions in the window. No run produced a NaN. Each CSV has 102 rows. Acceptance passed in all three runs
(strict inside-solid is false, as in M1-004: fluid inside the gear predicate is always within 1 dp, with 0 deeper than the spacing). Total GPU time was 77 min.

## Comparison (`comparison.json`, plot `curves_spacing.png`)
- The 27 − 19 mm endpoint difference was 3.820e-3 kg at 1 mm and 4.896e-3 kg at 0.75 mm. It shifted by +1.077e-3 kg (+28 %).
- As a fraction of the initial liquid, the difference was 10.9 points at 1 mm and 14.2 points at 0.75 mm.
- **Outcome: survives.** The ranking holds (27 mm captures far more), and the shift is smaller than the effect (28 % < 50 %).
- The magnitude is not converged. The 27 mm capture rose from 11.7 % to 15.2 % of the liquid, and the 19 mm capture from 0.83 % to 0.97 %. A third
  spacing would be needed to quote a converged value (that was a non-goal here).
- The realised initial mass also differs between spacings (fill 27: 0.03442 kg at 1 mm, 0.03378 kg at 0.75 mm; the clearance and lattice effect is
  −3.2 % vs −5.0 % from nominal). That is why fractions of the initial liquid are given alongside kg.

## Residuals
- Two spacings only. The magnitude moves by about 30 %, so only the direction is supported.
- The 1 mm pair memory figures come from a shared context (the M1-004 residual). The 0.75 mm figures are standalone.
