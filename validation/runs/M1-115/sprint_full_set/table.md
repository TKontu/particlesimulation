# M1-115 R26/A111 Tables — Verdict: `pass_2c1_only`

*LLM-built (R26/A111), not expert-reviewed.*

## Stage 1a Part 1 — Lever `2C-1` Isolated (`2C-2` Reverted, `mixed_2mm`, `cfl = 0.25, M = 1`, `1996` steps)

| Run | Steps | Loop [s] | M ps/s | GPU-h/s | VRAM [MiB] | Torque [N m] | `fluid_rates` | `2nd_drho` | `map_rates` | `map_guard` | `map_sums` | `shift_proj` | `shift` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `A1` | 1996 | 41.687 | 16.4742 | 0.8509 | 610.0 | 0.11809 | 4.695 | 4.049 | 2.610 | 1.166 | 1.404 | 1.215 | 3.555 |
| `B1` | 1996 | 40.239 | 17.0671 | 0.8213 | 610.0 | 0.11809 | 4.285 | 3.710 | 2.647 | 1.178 | 1.421 | 1.228 | 3.457 |
| `A2` | 1996 | 42.300 | 16.2356 | 0.8634 | 610.0 | 0.11809 | 4.723 | 4.065 | 2.627 | 1.173 | 1.413 | 1.219 | 3.568 |
| `B2` | 1996 | 40.525 | 16.9467 | 0.8272 | 610.0 | 0.11809 | 4.320 | 3.740 | 2.669 | 1.190 | 1.434 | 1.239 | 3.481 |

- **Mean A (`809ca27`):** `0.85713 GPU-h/s` (`16.3549 M ps/s`, noise `1.46%`)
- **Mean B (`2C-1`, `2C-2` reverted):** `0.82424 GPU-h/s` (`17.0069 M ps/s`, noise `0.71%`)
- **Speedup:** `1.0399x` (`Δtorque = +0.0000%`, max VRAM `610.0 MiB`, passed = `True`)

## Stage 1a Part 2 — Sprint Candidates (`mixed_2mm`, 2 Warm Repeats Each)

| Candidate | `cfl` | `M` | Steps | Mean GPU-h/s | Speedup vs `A` | Noise [%] | `Δtorque` vs `A` [%] | VRAM [MiB] | `<= 0.550` & Gates |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `C_041_M3` | 0.41 | 3 | 1217 | **0.4103** | 2.089x | 0.22% | -0.220% | 610.0 | PASS |
| `C_041_M2` | 0.41 | 2 | 1217 | **0.4370** | 1.961x | 0.12% | -0.212% | 610.0 | PASS |
| `C_041_M1` | 0.41 | 1 | 1217 | **0.5193** | 1.651x | 0.00% | -0.212% | 610.0 | PASS |
| `C_031_M3` | 0.31 | 3 | 1610 | **0.5306** | 1.615x | 0.27% | -0.923% | 610.0 | PASS |

## Stage 1b — Quick Equal-Accuracy Candidate Selection (5 Gates)

| Candidate | `jet_032` | `tank_h40` (5 ord) | `rest_edges` (4 ord) | `splash_4mm` | `fall_4mm` | Stage 1b |
| --- | --- | --- | --- | --- | --- | --- |
| `C_041_M3` | PASS | PASS | PASS | PASS | PASS | PASS (5/5) |

## Stage 2 — Official `run.py full` Equal-Accuracy Gate (`C_041_M3`)

| Metric | Value |
| --- | --- |
| Passing checks (`passes` + `passes, was failing`) | `34` |
| `fails, new` | `1` |
| `fails, known and worse` (`scatter = 0` rounding shifts) | `2` |
| New early stops | `2` |
| `film_roll` / `film_thin` stop times [s] | `None` / `None` |
| Stage 2 gate passed | `False` |
