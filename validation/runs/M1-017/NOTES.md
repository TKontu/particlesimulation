# M1-017 in-fluid tensile control and c0 = 80 m/s, Lobovský H = 300 mm dam-break rerun (R24/A1)

All analysis here is LLM-built (R24/A1 executor); no expert has reviewed it. Metric: `validation/data/dam_break/README.md`
(LLM-built proposal, operator-accepted 2026-12-11; Lobovský et al. 2014 Tables 1-2). `compare.py` is the M1-016 copy,
rules unchanged (adds `tensile_pressure_floor_pa` to the scheme report).

## What was added (defaults off: earlier cases unchanged)

- `wcsph.tensile_pressure_floor_pa` (default `null` = off; must be finite and <= 0): negative-pressure cut-off in the
  momentum flux. Both pair pressures (fluid and wall) are clipped at the floor before the Riemann average
  p* = (rho_j p_i' + rho_i p_j')/(rho_i + rho_j); the continuity equation (Riemann dP), δ-SPH and the EOS keep raw
  pressures. Kernel `wcsph_rates_impl` (kernels/wcsph.cu), host oracles `tensile_cutoff`, `rest_pressure_acceleration`.
  Source: pressure clipping / negative-pressure cut-off, the simplest established tensile control in WCSPH (fluid
  cannot sustain tension below its cavitation limit). Residual: the specific code we mirror is not pinned (not checked
  against SPHinXsys or DualSPHysics source); Monaghan 2000 artificial stress and Sun et al. 2017 TIC were not implemented.
- Speed guard records the first exceeding particle every step on the device (`ps_wcsph_integrate`, id + step;
  arbitrary winner among particles crossing in the same step). The error and `at_stop/stop_box_t*.csv` now centre on
  it (M1-016 residual closed: the stop box names the particle that tripped the guard, though its state is still the
  readback state, up to 19 steps later).
- Cases (from the M1-016 longest-running scheme: limiter + δ 0.1 + shifting A = 2 + wall floor): `…_shift_pairnn_tc0`,
  `_tc10k` (floor −10 kPa), `_c80`, `_tc0_c80`, and `…_shift_adami_nn_tc0`.

## Outcome per scheme (dp = 5 mm, guard 0.1 c0; binary c289b70 release)

| case (cases/dam_break/) | c0 | floor | ran to | front v/√gH (1.40-1.72) | sensor 1 first peak (75.06-130.98 mb) | sensor 3 | stop particle |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `…_shift_pairnn` (M1-016 ref) | 50 | – | 0.740 s | 1.625 pass | 1080 fail | 193 | bulk run-up sheet, −107 kPa |
| `…_shift_pairnn_tc0` | 50 | 0 | **1.2 s (full window)** | 1.641 pass | 1208 fail | 177 | – |
| `…_shift_pairnn_tc10k` | 50 | −10 kPa | **1.2 s (full window)** | 1.625 pass | 1111 fail | 274 | – |
| `…_shift_pairnn_c80` | 80 | – | 0.527 s | 1.598 pass | 792 fail | 541 | id 60478 at (1.575, 0.208) m, 3.5 cm from far wall, +483 kPa |
| `…_shift_pairnn_tc0_c80` | 80 | 0 | **1.2 s (full window)** | 1.613 pass | 2120 fail | 96 | – |
| `…_shift_adami_nn_tc0` | 50 | 0 | 0.450 s | 1.612 pass | 1286 fail | 363 | id 66479 at the far-wall corner (1.603, 0.019) m, 5.6 m/s up |

Max |u| over the full-window runs: 3.96 (tc0), 4.07 (tc10k), 5.66 m/s (tc0_c80; guard 8). Numbers: `comparison.json`;
plot `front_and_pressure.png`; command `cmd.txt`; probe CSVs one row per step; frames one z layer.

## Diagnosis (LLM-built)

- **Bulk tensile instability was the 0.74 s stop.** Clipping negative pressure in the momentum flux (floor 0 or
  −10 kPa) removes it: both reach the full 1.2 s window with max |u| ~4 m/s < 5 m/s guard. Without the floor, c0 = 80
  alone still stops (0.53 s, a particle near the far-wall run-up at high pressure), so the sound speed is not the fix.
- **Adami walls with fluid tensile control still stop at the far-wall corner (0.45 s)**, the same place as M1-016's
  `shift_adami_nn`: the Adami failure there is a wall-corner problem, not a bulk tensile one.
- **The impact peak fails in every scheme and grows with c0** (1208 mb at c0 = 50, 2120 mb at c0 = 80 with the same
  floor; the 1 ms mean follows: 1160 vs 1817 mb). In the floored runs the peak grows with c0 (the unfloored c0 80 run, 792 mb, does not follow; cause untested). A peak that scales with c0 would be the acoustic water-hammer ρ c0 u of
  the first contact (997 × 50 × ~2.4 m/s ≈ 120 kPa), not the physical incompressible impact. Raising c0 makes it worse;
  the metric needs either a much finer resolution/ incompressible treatment of the first contact, or a pressure-noise
  treatment at the probe (e.g. Shepard filter / longer averaging), which would be a metric change (operator-owned).
- Front speed passes everywhere (1.60-1.64).

## Proposed scheme-default decision (for the operator; not recorded in docs/decisions)

> Proposal (LLM-built, R24/A1): adopt `tensile_pressure_floor_pa` = 0 with limiter + δ = 0.1 + shifting A = 2 + pair
> wall pressure floored at 0 as the dam-break scheme for runs that must reach the full window (the first scheme to do
> so; front passes). Do not make it a global default yet: the impact-peak metric still fails (≈ 10× high) and
> tensile control changes physics for any flow with genuine tension. Keep c0 = 50 m/s (80 m/s doubles the peak and costs
> 1.6× steps). Next: an item on the first-impact acoustic peak (resolution study or pressure filtering, with an operator
> ruling on whether the probe metric may average), then the M1-011 Torricelli rerun with this scheme.

## Run facts

- Device RTX A2000 12 GB ×2 (GPUs 3, 4), CUDA_DEVICE_ORDER=PCI_BUS_ID, FP64, binary c289b70 release. Leases: tc0
  7055320e7f, tc10k 4f6720f288, c80 bfbae242f5 (exit 1, stopped), tc0_c80 cdf073b883, adami_nn_tc0 0cf726d578 (exit 1,
  stopped); GPU gate d2c37f584d (GPU 4). c0 = 50 runs ~70 min each with 2-3 runs sharing a GPU.

## Residuals

- Impact metric fails in every scheme. Only one tensile treatment (pressure cut-off) tried; its source code reference is
  not pinned. Stop box state is still up to 19 steps late (only the particle id is exact).
- Intended-failing-test-first was not shown separately: the oracle and GPU parity tests were written with the option.
