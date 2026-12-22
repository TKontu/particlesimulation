# M1-118 `no_suction_below_kernel_sum = 0.75` on `listless_float4` — Summary (R26/A106)

LLM-built (R26/A106), not expert-reviewed. Executed on `NVIDIA RTX A2000 12GB` against pre-committed [RULES.md](RULES.md). Archived PR #360 FZG-width single-wheel baselines (`locked_baseline`, `no_wall_suction`) verified by SHA-256 against `validation/runs/M1-118/fzg_width_wheel_check/result.json`. Raw outputs: `/work/particlesimulation-data/validation/runs/M1-118/listless_thin_suction/run1` (full `raw_sha256` manifest in [result.json](result.json)).

## Pre-Committed Verdict: `partial_or_sensitive`

- **Primary Decision 0033 §7 Gate (`OP-11 1 mm`, `thin_suction_075` vs `no_wall_suction`):** **FAIL** — `Δtorque = -29.00%` (limit `< 5.0%`), `Δoil_carried = +20.15%` (limit `< 10.0%`). Vs `locked_baseline`: `Δtorque = -72.49%`, `Δoil_carried = +1.08%`, `P = 1.12 W` (vs `4.08 W` baseline, `1.58 W` `no_wall_suction`), `wall_map_guard` = `169,020` (`2.65x` cut vs `447,508`).
- **`OP-11 2 mm` (`thin_suction_075` vs `no_wall_suction` / `locked_baseline`):** vs `nws` `Δtorque = -28.43%`, `Δoil = +26.43%`; vs `base` `Δtorque = -78.96%`, `Δoil = -12.17%`.
- **`OP-03 1 mm` (`thin_suction_075` vs `no_wall_suction` / `locked_baseline`):** vs `nws` `Δtorque = +1.37%`, `Δoil = +17.92%`; vs `base` `Δtorque = -13.59%`, `Δoil = -16.04%`, `wall_map_guard` = `614,080` (`2.24x` cut vs `1,375,752`).
- **`OP-03 2 mm` (`thin_suction_075` vs `no_wall_suction` / `locked_baseline`):** vs `nws` `Δtorque = +3.47%`, `Δoil = +44.70%`; vs `base` `Δtorque = -32.80%`, `Δoil = -22.55%`.
- **Small-Set Non-Regression (`splash_4mm`, `ring_2mm`, `rest_4mm`, `mixed_2mm` std & `listless_float4`):** **FAIL** (`all_healthy = True`).

![2D spatial mid-z particle slices and torque time series](slices_listless_thin_suction.png)

## Full Metrics Table

See [table.md](table.md) and machine-readable [result.json](result.json).

## Reproducibility

```sh
python3 validation/runs/M1-118/listless_thin_suction/test_analyse.py
python3 validation/runs/M1-118/listless_thin_suction/analyse.py judge --out /work/particlesimulation-data/validation/runs/M1-118/listless_thin_suction/run1 --report-dir validation/runs/M1-118/listless_thin_suction --render-slices
```
