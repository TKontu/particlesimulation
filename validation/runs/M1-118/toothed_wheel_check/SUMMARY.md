# M1-118 Decision 0033 §7 Single Toothed FZG-Wheel Sensitivity Check — Summary (R26/A95)

LLM-built (R26/A95), not expert-reviewed. Executed on `NVIDIA RTX A2000 12GB` at code revision `35816777c9d900e8e8fca5fa497f508ddb9d2b4f` (total GPU wall time `33.4 min`, zero edits under `crates/`, `kernels/`, or `validation/metrics/`). Pre-committed rules: [RULES.md](RULES.md). Raw outputs: `/work/particlesimulation-data/validation/runs/M1-118/toothed_wheel_check/run1` (SHA-256 digests in [result.json](result.json)).

## Pre-Committed Verdict: `fail_op11_suction_sensitive`

- **Primary Decision 0033 §7 Toothed-Gear Gate (`OP-11`, `494.6 g`, `no_wall_suction` vs `locked_baseline`):** **FAIL** — `2 mm`: `Δtorque = -58.17%`, `Δoil_carried = -11.43%`; `1 mm`: `Δtorque = -26.82%`, `Δoil_carried = -3.84%` (limits: `< 5.0%` torque, `< 10.0%` `oil_carried`).
- **Secondary Decision 0033 §7 Item 3 Gate (`OP-03`, `8.58 g`, `no_wall_suction` vs `locked_baseline`):** **SENSITIVE AT 9 g** — `2 mm`: `Δtorque = -19.13%`, `Δoil_carried = -39.13%`; `1 mm`: `Δtorque = -14.44%`, `Δoil_carried = -20.45%`.
- **Film-Holding & Coarse-BL Check (`monaghan_central` vs `locked_baseline`):** `OP-11`: `2 mm -> 1 mm` `Δtorque = +6.88% -> +62.50%`, `Δoil_carried = -8.17% -> -9.83%`; `OP-03`: `2 mm -> 1 mm` `Δtorque = -0.63% -> +1.15%`, `Δoil_carried = -4.93% -> -0.18%`.
- **Run health:** `all_healthy = True` (`0` early stops, `0` runaways, all `12/12` runs reached `end_time_s` with `>= 11` steady-window saved states and non-trivial `oil_carried > 0.5%`).

## Physical Diagnostics & Comparison vs PR #344 Smooth Cylinder

- **Toothed FZG wheel vs PR #344 smooth cylinder (`no_wall_suction` vs `locked_baseline`):** On the smooth cylinder (PR #344), removing `-100 kPa` wall suction shifted `OP-11` (`624 g`) torque by **`-58.42%` (`2 mm`) / `-64.65%` (`1 mm`)** and `oil_carried` by **`-55.29%` (`2 mm`) / `-45.50%` (`1 mm`)** (`46.3x` guard drop). On the toothed FZG C-PT wheel (`494.6 g`), the corresponding shifts are **`-58.17%` (`2 mm`) / `-26.82%` (`1 mm`)** in torque and **`-11.43%` (`2 mm`) / `-3.84%` (`1 mm`)** in `oil_carried`. At `OP-03` (`8.58 g` toothed vs `11.0 g` smooth), smooth cylinder shifted `-31.18% / -4.38%` torque and `-61.33% / -60.67%` `oil_carried`, whereas toothed wheel shifts **`-19.13%` / `-14.44%`** torque and **`-39.13%` / `-20.45%`** `oil_carried`.
- **Single-wheel churning power (`P = |T| * omega_2`) at `OP-11` (`1 mm`):** `locked_baseline` = **`4.95 W`**, `no_wall_suction` = **`3.62 W`**, `monaghan_central` = **`8.05 W`** (order-of-magnitude context: Liu et al. 2018 full-rig FZG C-PT wheel CFD reference is **`88.7 W`** in the larger `260×171×56 mm` two-gear housing with pinion meshing; this check uses a compact `180×160×30 mm` single-wheel box without pinion).
- **`wall_map_guard` uses & impulse at `1 mm`:** `OP-11`: `locked_baseline` = `352,148` uses (`|J| = 0.00195 N·s`), `no_wall_suction` = `50,320` uses (`|J| = 0.00105 N·s`, `7.00x` ratio), `monaghan_central` = `366,346` uses (`|J| = 0.00182 N·s`, `1.04x` vs baseline). `OP-03`: `locked_baseline` = `628,300` uses (`|J| = 0.00016 N·s`), `no_wall_suction` = `100,687` uses (`|J| = 0.00018 N·s`, `6.24x` ratio), `monaghan_central` = `772,540` uses (`|J| = 0.00019 N·s`).
- **`monaghan_central` across `2 mm -> 1 mm`:** `OP-11` `Δtorque` moves `+6.88% -> +62.50%` (`Δoil` `-8.17% -> -9.83%`); `OP-03` `Δtorque` moves `-0.63% -> +1.15%` (`Δoil` `-4.93% -> -0.18%`).

![2D spatial mid-z particle slices and torque/oil_carried time series](slices_toothed_wheel.png)

## Full Metrics Table

See [table.md](table.md) and machine-readable [result.json](result.json).

## Reproducibility

```sh
python3 validation/runs/M1-118/toothed_wheel_check/test_analyse.py
python3 validation/runs/M1-118/toothed_wheel_check/analyse.py judge --out /work/particlesimulation-data/validation/runs/M1-118/toothed_wheel_check/run1 --report-dir validation/runs/M1-118/toothed_wheel_check --render-slices
```
