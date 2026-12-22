# M1-118 `tank_h40` Gravity-Scaled Gate — Warm-Card Interleaved `mixed_2mm` Timing Table (R26/A105)

LLM-built (R26/A105), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Verdict: **`fail_gravity_gate_speed`**.

## Part 1 — Official Decision 0033 §2 2000-Step `mixed_2mm` (`listless_float4`, `wall_map_half`, `reorder_every=1000`)

| run | config | steps | loop [s] | wall [s] | GPU sum [s] | M ps/s | GPU-h/s | VRAM [MiB] | torque [N m] | runaways | sm clock / temp (before->after) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `A1` | `locked_speed` | 1996 | 41.806 | 44.105 | 40.703 | 16.4273 | **0.8533** | 610.0 | 0.11809 | 1 | 1920->1200 MHz, 50->59°C |
| `B1` | `gravity_gate` | 1996 | 43.981 | 45.920 | 45.571 | 15.6150 | **0.8977** | 610.0 | 0.11809 | 1 | 1200->1200 MHz, 59->61°C |
| `A2` | `locked_speed` | 1996 | 42.598 | 44.029 | 41.966 | 16.1220 | **0.8695** | 610.0 | 0.11809 | 1 | 1200->1897 MHz, 61->64°C |
| `B2` | `gravity_gate` | 1996 | 43.648 | 44.895 | 43.123 | 15.7340 | **0.8909** | 610.0 | 0.11809 | 1 | 1897->1777 MHz, 64->64°C |

- **Part 1 Summary:** `mean(A) = 16.2746 M ps/s` (`0.8614 GPU-h/s`, repeat noise `1.88%`), `mean(B) = 15.6745 M ps/s` (**`0.8943 GPU-h/s`** <= `1.15`, repeat noise `0.76%`), **`Δpsps = -3.69%`** (ratio `0.9631 >= 0.97`), `Δtorque = +0.0000%`.

## Part 1 — Per-Stage CUDA Event Timings (`mean(A1, A2)` vs `mean(B1, B2)`)

| stage | `locked_speed` [ms/step] | `gravity_gate` [ms/step] | Δ [ms/step] | `locked_speed` [s] | `gravity_gate` [s] | B / A |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `fluid_rates` | 5.3044 | 6.9711 | +1.6667 | 10.588 | 13.914 | 1.3142x |
| `second_density_rate` | 3.9614 | 4.0085 | +0.0472 | 7.907 | 8.001 | 1.0119x |
| `shift` | 3.4852 | 3.5166 | +0.0314 | 6.957 | 7.019 | 1.0090x |
| `map_rates` | 2.5504 | 2.2904 | -0.2600 | 5.090 | 4.572 | 0.8981x |
| `map_sums` | 1.3765 | 1.3902 | +0.0137 | 2.748 | 2.775 | 1.0099x |
| `shift_projection` | 1.1888 | 1.1953 | +0.0065 | 2.373 | 2.386 | 1.0055x |
| `map_guard` | 1.1438 | 1.1499 | +0.0060 | 2.283 | 2.295 | 1.0053x |
| `density_reset` | 0.3941 | 0.3961 | +0.0019 | 0.787 | 0.790 | 1.0049x |
| `integrate` | 0.3247 | 0.3276 | +0.0029 | 0.648 | 0.654 | 1.0088x |
| `collector` | 0.3006 | 0.3023 | +0.0017 | 0.600 | 0.603 | 1.0055x |
| `io` | 1.5108 | 1.5242 | +0.0135 | 3.015 | 3.042 | 1.0089x |
| **`gpu_stage_sum`** | - | - | - | 41.335 | 44.347 | **1.0729x** |
| **`loop_s`** | - | - | - | 42.202 | 43.814 | **1.0382x** |
| **`wall_time_s`** | - | - | - | 44.067 | 45.408 | **1.0304x** |

## Part 2 — Direct Apples-to-Apples 500-Step `mixed_2mm` (PR #361 Stage 2 Config: `wall_map_half=false`, no `reorder_every`)

| run | config | steps | loop [s] | wall [s] | GPU sum [s] | M ps/s | VRAM [MiB] | torque [N m] | runaways | sm clock / temp (before->after) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `A_500` | `locked_speed` | 500 | 14.200 | 15.573 | 13.770 | 12.1154 | 1058.0 | 0.11913 | 1 | 1200->1897 MHz, 64->62°C |
| `B_500` | `gravity_gate` | 500 | 14.211 | 15.569 | 14.040 | 12.1054 | 1058.0 | 0.11913 | 1 | 1200->1897 MHz, 61->61°C |

- **Part 2 Summary:** `A_500 = 12.1154 M ps/s`, `B_500 = 12.1054 M ps/s`, **`Δpsps = -0.08%`** (ratio `0.9992 >= 0.97`), `Δtorque = +0.0000%`.
