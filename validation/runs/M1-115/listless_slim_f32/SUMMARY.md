# M1-115 CUDA Kernel-Floor Sprint Lane 2: Warp-AABB Tile Compaction & Algebraic Slimming (`wcsph.listless_slim_f32`) — R26/A114

**Authorship & status:** LLM-built (R26/A114), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/listless_slim_f32/run1`.

## Overall Pre-Committed Verdict: `failed`

![M1-115 R26/A114 2D spatial particle slices and fluid-pair speedup](slices_listless_slim_f32.png)

- **PTX register & spill gate (`sm_86`):** `passed = True` (`all_zero_spill = True`, `density_rate_le_44 = True`, `hot_rates_le_48 = True`, `shift_le_48 = True`).
- **Stage 1 Primary (`C_041_M3` + cures + `wall_map_fast_f32`):** `0.32000 -> 0.23573 GPU-h/s` (**`1.3575x`** warm-card speedup, 3 fluid-pair stages `10.1742 -> 6.7519 ms/step`, `Δtorque = +0.000%`, `passed = True`, `<= 0.3000 GPU-h/s = True`).
- **Stage 1 Secondary (`C_041_M2` plain + `wall_map_fast_f32`):** `0.33347 -> 0.24379 GPU-h/s` (**`1.3679x`** warm-card speedup, `Δtorque = +0.000%`).
- **Stage 2 Equal-Accuracy Canary Gate:** `7/8` cases PASS (`passed = False`).
  - *Transparent diagnostic:* The sole failing pre-committed sub-check is `tank_h40_plain` (`C_041_M2` without `M1-118` `gravity_gate`: `p_err = 2.2535%` vs `<= 2.0%`, `none_lost = True`). With `M1-118` foundation cures (`tank_h40`, 5 orders `0..4`), all 5 orders PASS cleanly (`worst max_u = 3.3059 mm/s <= 9.9`, `worst p_err = 0.6518% <= 2.0%`). Pre-committed `RULES.md` limits are preserved unchanged.

See [table.md](table.md) for full `ptxas` register/spill tables, per-stage timings, and per-case gates, and [result.json](result.json) for the full `raw_sha256` manifest.
