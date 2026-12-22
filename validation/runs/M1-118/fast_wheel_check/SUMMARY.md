# M1-118 Decision 0033 §7 Small Fast-Wheel Sensitivity Check — Summary (R26/A94)

LLM-built (R26/A94), not expert-reviewed. Executed on `NVIDIA RTX A2000 12GB` at code revision `290636a17039b976d918370e64e32ccfe679d378` (total GPU wall time `26.3 min`, zero edits under `crates/`, `kernels/`, or `validation/metrics/`). Pre-committed rules: [RULES.md](RULES.md). Raw outputs: `/work/particlesimulation-data/validation/runs/M1-118/fast_wheel_check/run1` (SHA-256 digests in [result.json](result.json)).

## Pre-Committed Verdict: `fail_op11_suction_sensitive`

- **Primary Decision 0033 §7 Gate (`OP-11`, `624.4 g`, `no_wall_suction` vs `locked_baseline`):** **FAIL** — `2 mm`: `Δtorque = -58.42%`, `Δoil_carried = -55.29%`; `1 mm`: `Δtorque = -64.65%`, `Δoil_carried = -45.50%` (limits: `< 5.0%` torque, `< 10.0%` `oil_carried`).
- **Secondary Decision 0033 §7 Item 3 Gate (`OP-03`, `11.0 g`, `no_wall_suction` vs `locked_baseline`):** **SENSITIVE AT 11 g** — `2 mm`: `Δtorque = -31.18%`, `Δoil_carried = -61.33%`; `1 mm`: `Δtorque = -4.38%`, `Δoil_carried = -60.67%`.
- **Film-Holding & Coarse-BL Resolution Check (`monaghan_central` vs `locked_baseline`):** `OP-11`: `2 mm -> 1 mm` `Δtorque = +10.11% -> +16.56%`, `Δoil_carried = -1.31% -> +2.80%`; `OP-03`: `2 mm -> 1 mm` `Δtorque = +1.05% -> +2.39%`, `Δoil_carried = -8.11% -> -1.35%`.
- **Run health:** `all_healthy = True` (`0` early stops, `0` runaways, all `12/12` runs reached `end_time_s` with `>= 11` steady-window saved states).

## Physical Findings

- **Wall suction dominates smooth-cylinder churning even at `624.4 g` (`OP-11`):** Removing wall suction (`wall_pressure_non_negative = true`) shifts `OP-11` steady torque by **`-58.42%` (`2 mm`) / `-64.65%` (`1 mm`)** and `oil_carried` by **`-55.29%` (`2 mm`) / `-45.50%` (`1 mm`)**, while cutting `1 mm` `wall_map_guard` uses **`46.3x`** (`115,301 -> 2,491`). With `tensile_pressure_floor_pa = -100 kPa`, artificial wall suction glues an unphysical oil film onto the spinning smooth cylinder against `624 g` centrifugal acceleration (visible around the top rim in `slices_fast_wheel.png`).
- **`OP-03` (`11.0 g`) oil-distribution speed is also suction-sensitive:** `no_wall_suction` shifts `oil_carried` by **`-61.33%` (`2 mm`) / `-60.67%` (`1 mm`)** and cuts `1 mm` `wall_map_guard` uses **`15.0x`** (`461,796 -> 30,793`), while `1 mm` steady torque shifts `-4.38%` (`-31.18%` at `2 mm`).
- **`monaghan_central` torque offset across `2 mm -> 1 mm`:** `OP-11` `Δtorque` moves from **`+10.11%` (`2 mm`) to `+16.56%` (`1 mm`)** (`1.83x` `1 mm` guard uses: `210,638` vs `115,301`); `OP-03` moves `+1.05% -> +2.39%`. Both `OP-11` and `OP-03` `oil_carried` remain close to `locked_baseline` (`+2.80%` and `-1.35%` at `1 mm`).
- **Implication for Decision 0033 §7:** On a smooth cylinder, the "explained" path fails because `locked_baseline`'s `-100 kPa` wall suction actively alters both torque and carried oil by ~45–65% even at `624 g`. Separating smooth-wall suction pickup from toothed-gear pumping (FZG involute teeth) and deciding whether `wall_pressure_non_negative = true` (or a physical wall-suction cutoff) should govern FZG churning is the key next decision.

![2D spatial mid-z particle slices and torque/oil_carried time series](slices_fast_wheel.png)

## Full Metrics Table

See [table.md](table.md) and machine-readable [result.json](result.json).

## Reproducibility

```sh
python3 validation/runs/M1-118/fast_wheel_check/test_analyse.py
python3 validation/runs/M1-118/fast_wheel_check/analyse.py judge --out /work/particlesimulation-data/validation/runs/M1-118/fast_wheel_check/run1 --report-dir validation/runs/M1-118/fast_wheel_check --render-slices
```
