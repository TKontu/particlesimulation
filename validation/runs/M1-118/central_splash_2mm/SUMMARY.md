# M1-118 `monaghan_central` Resolution Scaling (`splash_2mm` vs `splash_4mm`) — Summary (R26/A98)

LLM-built (R26/A98), not expert-reviewed. Executed on `NVIDIA RTX A2000 12GB` at code revision `99e97f4d75e5c8a25eaff585c79125a33d68a66b` (total GPU wall time `37.3 min`, zero edits under `crates/`, `kernels/`, or `validation/metrics/`). Pre-committed rules: [RULES.md](RULES.md). Raw outputs: `/work/particlesimulation-data/validation/runs/M1-118/central_splash_2mm/run1` (SHA-256 digests in [result.json](result.json)).

## Pre-Committed Verdict: `shrinks_to_missing_moment_band`

- **Outcome:** 2 mm spike-free ΔT (+6.57%) drops below 4 mm (+15.10%), lands in [0%, +8.0%], and 2 mm window oil differs by +13.27% (< 15%).
- **`splash_4mm` (`[0.10, 0.15] s`, `N = 41,510`):** spike-free `ΔT = +15.10%` (raw `+15.12%`; `morris` `0.14078` vs `central` `0.16203 N m`); `dt` equal: `True` (`13.636` vs `13.636 µs`).
- **`splash_2mm` (`[0.10, 0.15] s` 4 mm-window parity, `N = 344,068`):** spike-free `ΔT = +11.24%` (raw `+11.05%`; `morris` `0.13348` vs `central` `0.14848 N m`).
- **`splash_2mm` (`[0.20, 0.30] s` developed splash):** spike-free `ΔT = +6.57%` (raw `+6.62%`; `morris` `0.13782` vs `central` `0.14687 N m`); window oil `17.488` -> `19.808 mL` (`+13.27%`); `dt` equal: `True` (`6.818` vs `6.818 µs`).
- **Health gates (all 4 runs):** `all_healthy = True` (`0` early stops, `acceptance.pass = True`, all M1-109 guard backstop limits checked).

## Exact CPU Torque Decomposition (`4 mm` vs `2 mm`)

- Grid wall-map evaluator matches GPU solver recorded torque to within `-0.37%` / `-0.93%` at `4 mm` (`0.15 s`) and `-0.42%` / `+0.24%` at `2 mm` (`0.30 s`).
- **First-layer `5 K_tt / L` excess:** `+13.43%` at `4 mm` -> `+8.53%` at `2 mm`.
- **`dp/2` trilinear grid interpolation convexity bias:** `+5.11%` at `4 mm` -> `+5.66%` at `2 mm`.
- **Restored missing angular momentum (`-4 mu omega x G / rho`):** `+5.66%` at `4 mm` -> `+3.30%` at `2 mm`.
- **Flow-field feedback:** `-7.92%` at `4 mm` -> `-6.89%` at `2 mm`.

![2D mid-z particle slices at t = 0.30 s (2 mm) and torque / decomposition comparison](slices_central_splash_2mm.png)

## Full Metrics Table

See [table.md](table.md) and machine-readable [result.json](result.json).

## Reproducibility

```sh
python3 validation/runs/M1-118/central_splash_2mm/test_analyse.py
python3 validation/runs/M1-118/central_splash_2mm/analyse.py judge --out /work/particlesimulation-data/validation/runs/M1-118/central_splash_2mm/run1 --report-dir validation/runs/M1-118/central_splash_2mm --render-slices
```
