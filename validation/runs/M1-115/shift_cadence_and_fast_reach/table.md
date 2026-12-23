# M1-115 R26/A110 Tables — Verdict: `failed`

*LLM-built (R26/A110), not expert-reviewed.*

## Stage 1a — Lever `2C` Isolated (`mixed_2mm`, `cfl = 0.25, M = 1`, `1996` steps)

| Run | Steps | Loop [s] | M ps/s | GPU-h/s | VRAM [MiB] | Torque [N m] | `fluid_rates` | `2nd_drho` | `map_rates` | `map_guard` | `shift` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `A1` | 1996 | 41.096 | 16.7112 | 0.8388 | 610.0 | 0.11809 | 4.599 | 3.962 | 2.552 | 1.139 | 3.486 |
| `B1` | 1996 | 41.591 | 16.5121 | 0.8489 | 610.0 | 0.11809 | 4.217 | 3.647 | 3.030 | 1.290 | 3.402 |
| `A2` | 1996 | 42.131 | 16.3006 | 0.8599 | 610.0 | 0.11809 | 4.692 | 4.042 | 2.611 | 1.171 | 3.561 |
| `B2` | 1996 | 42.111 | 16.3082 | 0.8595 | 610.0 | 0.11809 | 4.232 | 3.661 | 3.043 | 1.291 | 3.417 |

- **Mean A (`809ca27`):** `0.84938 GPU-h/s` (`16.5059 M ps/s`, noise `2.49%`)
- **Mean B (`2C`):** `0.85423 GPU-h/s` (`16.4101 M ps/s`, noise `1.24%`)
- **Speedup:** `0.9943x` (`Δtorque = +0.0000%`, max VRAM `610.0 MiB`, passed = `False`)

## Stage 1b — Lever `2A + 2C` Throughput Sweep (`mixed_2mm`, 2 Warm Repeats Each)

| Candidate | `cfl` | `M` | Steps | Mean GPU-h/s | Speedup vs `A` | Noise [%] | `Δtorque` vs `A` [%] | VRAM [MiB] | `<= 0.550` & Gates |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `C_025_M3` | 0.25 | 3 | 1996 | **0.6781** | 1.253x | 0.08% | +0.009% | 610.0 | FAIL |
| `C_034_M1` | 0.34 | 1 | 1468 | **0.6430** | 1.321x | 0.12% | -0.042% | 610.0 | FAIL |
| `C_034_M3` | 0.34 | 3 | 1468 | **0.5056** | 1.680x | 0.01% | -0.110% | 610.0 | PASS |
| `C_034_M2` | 0.34 | 2 | 1468 | **0.5410** | 1.570x | 0.03% | -0.119% | 610.0 | PASS |

## Stage 2 — Equal-Accuracy Gate (7 Cases on Fast Stack)

| Candidate | `splash_4mm` | `ring_2mm` | `jet_032` | `fall_4mm` | `blob_flight` | `tank_h40` (5 ord) | `rest_edges` (4 ord) | Stage 2 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `C_025_M3` | PASS (-2.695%) | PASS (D=0.9075) | PASS (F=1.610395) | PASS | PASS | PASS | PASS | PASS (7/7) |
| `C_034_M1` | PASS (-3.248%) | PASS (D=0.9081) | FAIL (F=1.536763) | PASS | PASS | FAIL | PASS | FAIL (5/7) |
| `C_034_M3` | PASS (-2.903%) | PASS (D=0.9081) | FAIL (F=NA) | PASS | PASS | FAIL | PASS | FAIL (5/7) |
| `C_034_M2` | PASS (-2.833%) | PASS (D=0.9081) | FAIL (F=NA) | PASS | PASS | FAIL | PASS | FAIL (5/7) |
