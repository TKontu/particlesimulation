# M1-115 Tier-1 Step 1 (`wcsph.fused_rates_maps`): Card-Check Summary

LLM-built (R26/A82), not expert-reviewed. Rules: [RULES.md](RULES.md). Raw outputs (outside git):
- `/work/particlesimulation-data/validation/runs/M1-115/fused_rates_maps/run1` (head `d9e5cb0e7c38d5f22cf00c114d3a2233ce84898e`)
- `/work/particlesimulation-data/validation/runs/M1-115/fused_rates_maps/run1_attempt1` (head `1ec9fb74e6f2f73998075814e2405ed0d72a4c94`)

## Verdict

- **`run1` (`d9e5cb0`):** **`rejected`** (exit `1`) — `mixed_2mm` gained `0.996x` / `0.999x` (target `>= 1.10x`), triggering early stop per `RULES.md`.
- **`run1_attempt1` (`1ec9fb7`, prior to `__noinline__` cold-helper experiment):** **`cannot be told`** (exit `3`) because `mixed_2mm` A1/A2 differed by `2.1 %` (limit `2 %`); all 5 cases completed with **100% bit-exact parity**:
  - `mixed_2mm`: `6.413 -> 6.705 M ps/s` (`~1.046x`), `final_state_fnv1a64 = 6349a3de4bba0979` (identical A vs B, both pairs)
  - `fresh_2mm`: `6.530 -> 6.956 M ps/s` (`1.062x` / `1.068x`), `final_state_fnv1a64 = 2c388f1c6aca35cf` (identical A vs B, both pairs)
  - `splash_4mm`: `6.034 -> 6.475 M ps/s` (`1.074x` / `1.072x`), `final_state_fnv1a64 = f54da7a9c77f2afd` (identical A vs B, both pairs)
  - `rest_4mm`: `final_state_fnv1a64 = 56a3a454a2d87b07` (identical A vs B)
  - `ring_2mm`: identical A vs B (`0` differences)

## Verification

- **`ptxas -v --gpu-name=sm_86` (`ps_wcsph_rates_f32_fast`):** `0` bytes stack frame, `0` spill stores/loads, `56` registers (down from `96` bytes stack frame, `86` registers in `ps_wcsph_rates_f32`).
- **`ptxas -v --gpu-name=sm_86` (`ps_wcsph_density_rate_f32_fast`):** `0` bytes stack frame, `0` spill stores/loads, `56` registers.
- **GPU test suite (`cargo test --workspace --features gpu --no-fail-fast` on RTX A2000):** `340 passed, 0 failed, 3 ignored` (`129` GPU-named tests passed, including all 4 bit-exact `gpu_fused_rates_maps_*` tests across `ring`, `splash`, `tank`, and `tilted_bodies`).

## Stage-Level Diagnosis (Why `< 1.10x` on RTX A2000)

1. **`fluid_rates` (`ps_wcsph_rates_f32_fast`) delivered a strong isolated win:**
   - `mixed_2mm`: `5.270 s -> 4.173 s` (`-20.8 %` in `run1_attempt1`; `5.792 s -> 4.196 s`, `-27.5 %` in `run1`)
   - `fresh_2mm`: `13.865 s -> 8.819 s` (`-36.4 %`)
   - `splash_4mm`: `17.521 s -> 13.808 s` (`-21.2 %`)
2. **70 W RTX A2000 power-cap clock throttling:** doubling occupancy in `fluid_rates` increased power draw and lowered mean SM boost clocks on `mixed_2mm` by `5.3 %`–`7.6 %` (`A1: 1242 MHz -> B1: 1176 MHz`, `A2: 1235 MHz -> B2: 1142 MHz` in `run1_attempt1`; `A1: 1247 MHz -> B1: 1157 MHz` in `run1`), which slowed untouched kernels (`neighbour_list`: `4.56 s -> 4.97 s`, `+0.41 s`).
3. **Multi-body wall-map register pressure vs `__noinline__` ABI overhead:**
   - In `run1_attempt1` (`1ec9fb7`), inlining `BodyMapDesc` reads bloated `ps_particle_shift_map_multi_f32` (`92` regs vs `66`), `ps_wall_map_rates_multi_f32` (`148` regs vs `72`), and `ps_finish_shift_and_guard_multi` (`122` regs vs `48`/`64`), offsetting most of the `map_sums` / `shift_projection` launch savings on `mixed_2mm` (`maps + shift`: `5.35 s -> 5.59 s` on `mixed_2mm`, `13.74 s -> 14.97 s` on `fresh_2mm`, `25.28 s -> 23.76 s` on `splash_4mm`).
   - In `run1` (`d9e5cb0`), moving cold hit paths into `__noinline__` helpers reduced register counts to `80` regs, but CUDA's non-inlined function-call ABI overhead regressed `shift` from `3.030 s` to `3.855 s` (`+0.825 s`).
4. **Implication for M1-115 roadmap:** On `mixed_2mm` (already at `6.4 M ps/s` after `shift_f32`), the Pass-1 `ps_wcsph_rates_f32_fast` kernel alone is a clear `-21%` to `-36%` win on `fluid_rates` (worth keeping independently if decoupled from the multi-body map fusion), while reaching `<= 1.15 GPU-h/s` requires attacking the remaining dominant stages (`neighbour_list` `4.6 s`, `second_density_rate` `4.1 s`, `fluid_rates` `4.2 s`, `shift` `2.5 s`) via Tier-1 Step 2 (listless / `float4` pair-array traversal).
