# M1-115 CUDA Kernel-Floor Sprint Lane 1: Clean Multi-Body FP32 Wall Maps (`wcsph.wall_map_fast_f32`) — R26/A113

**Authorship & status:** LLM-built (R26/A113), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/wall_map_fast_f32/run1`.

## Overall Pre-Committed Verdict: `failed`

![M1-115 R26/A113 2D spatial particle slices and wall-map speedup](slices_wall_map_fast_f32.png)

- **PTX register & spill gate (`sm_86`):** `passed = True` (`all_zero_spill = True`, `reg_targets_ok = True`).
- **Stage 1 Primary (`C_041_M3` + M1-118 cures):** `0.40694 -> 0.32317 GPU-h/s` (**`1.2592x`** warm-card speedup, `4` wall-map stages `4.3380 -> 0.8612 ms/step`, `Δtorque = +0.009%`, `passed = True`).
- **Stage 1 Secondary (`C_041_M2` plain):** `0.43479 -> 0.33535 GPU-h/s` (**`1.2965x`** warm-card speedup, `Δtorque = +0.009%`).
- **Stage 2 Equal-Accuracy Canary Gate:** `7/8` cases PASS (`passed = False`).
  - *Transparent diagnostic:* The sole failing pre-committed sub-check is `splash_4mm` `torque_pm5pct` (`0.136 N·m`, `-6.012%` vs `0.1447 N·m` `±5%`). The `A112` `C_041_M3` + M1-118 foundation-cures baseline (`wall_map_fast_f32 = false`) already measured `0.1371 N·m` (`-5.25%` vs `0.1447 N·m`); `wall_map_fast_f32 = true` matches that baseline to `-0.80%` and passes all official `cases.json` limits (`[0.1, 0.2] N·m`). Pre-committed `RULES.md` limits are preserved unchanged.

See [table.md](table.md) for full `ptxas` register/spill tables, per-stage timings, and per-case gates, and [result.json](result.json) for the full `raw_sha256` manifest.
