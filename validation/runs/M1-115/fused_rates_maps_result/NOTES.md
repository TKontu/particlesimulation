# M1-115 Tier-1 Step 1 (`wcsph.fused_rates_maps`): Negative Result Record (R26/A82)

LLM-built (R26/A82 executor + supervised round 4 planner reconciliation), not expert-reviewed.
Item: [M1-115](../../../backlog/items/M1-115.md) (Tier-1 Step 1 of post-`shift_f32` speed roadmap toward `<= 1.15 GPU-h/s`).
Candidate PR: [PR #329](https://github.com/TKontu/particlesimulation/pull/329) (`task/m1-115-fused-rates-maps`, head `26fcb55f8b65e7f0ae66a02996ad96bc9ec27652`, solver `d9e5cb0e7c38d5f22cf00c114d3a2233ce84898e`) — **closed unmerged (`rejected`, exit 1)**.

## Verdict

- **`run1` (`d9e5cb0`, tuned with `__noinline__` cold hit helpers + `ps_wcsph_density_rate_f32_fast`):** **`rejected`** (exit `1` per pre-committed `RULES.md`) — `mixed_2mm` gained **`0.996x` / `0.999x`** (`6.272 -> 6.258 M ps/s`, repeat noise `1.84 %` / `1.50 %`), below the required `>= 1.10x`, triggering early stop before `fresh_2mm` and `splash_4mm`.
- **`run1_attempt1` (`1ec9fb7`, before `__noinline__` experiment):** **`cannot be told`** (exit `3` because `mixed_2mm` A1/A2 differed by `2.08 %` > `2 %`), with **100 % bit-exact parity** across all 5 cases (`mixed_2mm` `~1.046x`, `fresh_2mm` `1.062x` / `1.068x`, `splash_4mm` `1.074x` / `1.072x`, `rest_4mm` exact, `ring_2mm` exact).

![2D xy particle slices of mixed_2mm (3.0 s + 400 steps) coloured by speed: baseline A1 (left, 6.27 M/s) vs fused_rates_maps B1 (right, 6.26 M/s, bit-exact final_state_fnv1a64 = 6349a3de4bba0979)](slices_mixed.png)

## Measured Verification & Stage Breakdown (RTX A2000 12 GB, `mixed_2mm`)

- **`ptxas -v --gpu-name=sm_86`:** `ps_wcsph_rates_f32_fast` confirmed `0` B stack frame, `0` spill, `56` registers (down from `96` B stack, `86` registers in `ps_wcsph_rates_f32`); `ps_wcsph_density_rate_f32_fast` confirmed `0` B stack, `56` registers.
- **Full GPU test suite (`cargo test --workspace --features gpu --no-fail-fast`):** `340 passed, 0 failed, 3 ignored` (`129` GPU-named tests, including all 4 bit-exact `gpu_fused_rates_maps_*` tests across `ring`, `splash`, `tank`, `tilted_bodies`).
- **Bit-exact particle state parity:** `final_state_fnv1a64 = 6349a3de4bba0979` identical A vs B on both `mixed_2mm` pairs (and identical across `fresh_2mm` `2c388f1c6aca35cf`, `splash_4mm` `f54da7a9c77f2afd`, `rest_4mm` `56a3a454a2d87b07`, `ring_2mm` in `run1_attempt1`).

| Stage (`mixed_2mm`, 400 steps) | `attempt1` A1 [s] | `attempt1` B1 [s] | `run1` A1 [s] | `run1` B1 [s] | Finding |
| --- | ---: | ---: | ---: | ---: | --- |
| `fluid_rates` | `5.270` | **`4.173` (-20.8 %)** | `5.791` | **`4.196` (-27.5 %)** | Strong isolated win from skipping dead Pass-1 `drho` + `L[12]` stack (`56` regs, `0` B stack); also `-36.4 %` on `fresh_2mm`, `-21.2 %` on `splash_4mm` |
| `map_rates + sums + proj + guard` | `2.885` | `2.558` (-11.3 %) | `2.911` | `2.668` (-8.4 %) | Saved `0.24–0.33 s` |
| `shift` | `2.465` | `3.030` (+22.9 %) | `2.46` | **`3.855` (+56.6 %)** | Inlining `BodyMapDesc` bloated regs (`92–148`); `__noinline__` cut regs to `80` but added `+0.825 s` CUDA ABI call penalty |
| `neighbour_list` (untouched) | `4.563` | `4.97` (+8.9 %) | — | `5.132` | 70 W RTX A2000 boost clock dropped `1247 -> 1157 MHz` (`-7.2 %`) under higher `fluid_rates` occupancy |
| **Overall (`M ps/s`, ratio)** | `6.413` | `6.705` (`~1.046x`, noisy) | `6.272` | `6.258` (`0.996x/0.999x`) | **Rejected** (`< 1.10x` required) |

## Planner Decision & Carry-Forward

- **Do not merge PR #329:** per [M1-115](../../../backlog/items/M1-115.md) acceptance and `RULES.md`, a step that misses its speed gate is reverted/closed unmerged and recorded as a negative result.
- **Carry the proven `-27.5 %` Pass-1 dead-`drho` elimination into Tier-1 Step 2 (`R26/A86`, `wcsph.listless_float4` CUDA):** build the new listless Pass-1 kernel with `SKIP_DENSITY=true` (`<= 64` regs, `0` B stack) while leaving the existing `wall_map.cu` kernels completely untouched so `shift` and wall-map occupancy stay clean.

## Raw Outputs (Outside Git)

- `/work/particlesimulation-data/validation/runs/M1-115/fused_rates_maps/run1` (`result.json` SHA-256: `b0814219376ec362d278b504a4f3bb1d0a1dd74f33105a43a5a7e2f7bf8a1987`)
- `/work/particlesimulation-data/validation/runs/M1-115/fused_rates_maps/run1_attempt1` (`result.json` SHA-256: `4207eeadcd35288f7b9c03f94fc9973f493c9d1e44973691c156e86f41b04903`)
- Local copies in git: [result.json](result.json), [table.md](table.md), [slices_mixed.png](slices_mixed.png).
