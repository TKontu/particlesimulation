# M1-118 Decision 0033 §7 FZG-Width Single-Wheel Check — Summary (R26/A101)

LLM-built (R26/A101), not expert-reviewed. Executed on `NVIDIA RTX A2000 12GB` at code revision `f3c921d5d9a336388115a690ba579f2c5021c9cf` (total GPU wall time `109.3 min`, zero edits under `crates/`, `kernels/`, or `validation/metrics/`). Exact FZG C-PT housing `260×171×56 mm` (`~776 mL` bath = `3.01x` compact `258 mL`) from `validation/data/fzg_cpt/rig.csv`. Pre-committed rules: [RULES.md](RULES.md). Raw outputs: `/work/particlesimulation-data/validation/runs/M1-118/fzg_width_wheel_check/run1` (full `raw_sha256` manifest in [result.json](result.json)).

## Pre-Committed Verdict: `fail_op11_suction_sensitive`

- **Primary Decision 0033 §7 Toothed-Gear Gate (`OP-11`, `494.64 g`, `no_wall_suction` vs `locked_baseline`):** **FAIL** — `2 mm`: `Δtorque = -70.61%`, `Δoil_carried = -30.53%`; `1 mm`: `Δtorque = -61.25%`, `Δoil_carried = -15.88%` (limits: `< 5.0%` torque, `< 10.0%` `oil_carried`).
- **Secondary Decision 0033 §7 Item 3 Gate (`OP-03`, `8.58 g`, `no_wall_suction` vs `locked_baseline`):** **SENSITIVE AT 9 g** — `2 mm`: `Δtorque = -35.05%`, `Δoil_carried = -46.47%`; `1 mm`: `Δtorque = -14.75%`, `Δoil_carried = -28.80%`.
- **`monaghan_central` vs `locked_baseline` (`2 mm -> 1 mm`):** `OP-11`: `Δtorque = +2.88% -> +0.99%`, `Δoil_carried = +2.14% -> -6.15%` (vs PR #347 compact box `+6.88% -> +62.50%`); `OP-03`: `Δtorque = +2.77% -> +2.28%`, `Δoil_carried = +0.97% -> +2.03%`.
- **Run health:** `all_healthy = True` (`0` early stops, `0` runaways, all `12/12` runs reached `end_time_s` with `>= 11` steady-window saved states and non-trivial `oil_carried > 0.5%`).

## Physical Diagnostics vs PR #347 Compact Box (`180×160×30 mm`, `258 mL`)

- **Sump evacuation check (`OP-11 1 mm` `locked_baseline`):** `n_near_gear` moves `22,961 -> 3,101` (**`-86.49%`** vs PR #349 compact `-87.9%`), with ramp-to-steady torque ratio **`32.55x`** (vs PR #349 compact `29.7x`). At `OP-03 1 mm`, `n_near_gear` drops `-32.94%` with ramp-to-steady ratio `1.96x` (vs compact `-47.9%`, `3.1x`).
- **Single-wheel churning power (`P = |T| * omega_2`) at `OP-11` (`1 mm`):** `locked_baseline` = **`4.08 W`**, `no_wall_suction` = **`1.58 W`**, `monaghan_central` = **`4.12 W`** (vs PR #347 compact-box `4.95 W` / `3.62 W` / `8.05 W` and Liu et al. 2018 full-rig 2-gear CFD `88.7 W`).
- **`wall_map_guard` uses & impulse at `1 mm`:** `OP-11`: `locked_baseline` = `447,508` uses (`|J| = 0.00470 N·s`), `no_wall_suction` = `122,542` uses (`|J| = 0.00327 N·s`, `3.65x` ratio), `monaghan_central` = `592,248` uses (`|J| = 0.00454 N·s`, `1.32x` vs baseline). `OP-03`: `locked_baseline` = `1,375,752` uses (`|J| = 0.00087 N·s`), `no_wall_suction` = `595,576` uses (`|J| = 0.00083 N·s`, `2.31x` ratio), `monaghan_central` = `1,508,742` uses (`|J| = 0.00084 N·s`).

![2D spatial mid-z particle slices and torque/oil_carried time series](slices_fzg_width_wheel.png)

## Full Metrics Table

See [table.md](table.md) and machine-readable [result.json](result.json).

## Reproducibility

```sh
python3 validation/runs/M1-118/fzg_width_wheel_check/test_analyse.py
python3 validation/runs/M1-118/fzg_width_wheel_check/analyse.py judge --out /work/particlesimulation-data/validation/runs/M1-118/fzg_width_wheel_check/run1 --report-dir validation/runs/M1-118/fzg_width_wheel_check --render-slices
```
