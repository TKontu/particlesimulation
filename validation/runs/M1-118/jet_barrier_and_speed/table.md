# M1-118 R26/A108 Tables — Verdict: `pass_speed_only`

*LLM-built (R26/A108), not expert-reviewed.*

## Stage 1 — `B3_B1` Wall-Jet Barrier Screen

| Candidate | `jet_032` clamped / signed / `std_t` / guard | `splash_4mm` torque (`Δ%`) / `put_back%` / pass | `ring_2mm` `D_14ms` / `rho_max` / guard | `fall_4mm` folded / clumps / deepest | Stage 1 |
| --- | --- | --- | --- | --- | --- |
| `b1` | 1.005564 / 1.003508 / 0.013566 / 0 | 0.2592 (+79.13%) / 0.0000% / False | 0.8742 / 886.2559 / 0 | 0.710 pp / 0.0% / 0.0 | FAIL (2/4) |
| `b2` | 1.008981 / 1.007032 / 0.013032 / 0 | 0.2527 (+74.64%) / 0.0000% / False | 0.8799 / 890.519 / 0 | 0.585 pp / 0.0% / 0.0 | FAIL (2/4) |

## Stage 2b — Warm-Card Interleaved `A-B-A-B` `mixed_2mm` Throughput (2000-Step Official Decision 0033 §2)

| Run | Steps | Loop [s] | M ps/s | GPU-h/s | VRAM [MiB] | Torque [N m] | `fluid_rates` [ms/step] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `A1` | 1996 | 42.186 | 16.2793 | 0.8611 | 610.0 | 0.11809 | 4.7122 |
| `B1` | 1996 | 43.201 | 15.8970 | 0.8818 | 610.0 | 0.11809 | 5.6440 |
| `A2` | 1996 | 42.773 | 16.0560 | 0.8730 | 610.0 | 0.11809 | 4.8577 |
| `B2` | 1996 | 43.066 | 15.9468 | 0.8790 | 610.0 | 0.11809 | 5.2958 |

- **Mean A:** `16.1677 M ps/s` (`0.8671 GPU-h/s`, noise `1.38%`)
- **Mean B:** `15.9219 M ps/s` (`0.8804 GPU-h/s`, noise `0.31%`)
- **Speed ratio:** `0.98480` (`Δpsps = -1.52%`), `Δtorque = +0.0000%`, max VRAM `610.0 MiB`
