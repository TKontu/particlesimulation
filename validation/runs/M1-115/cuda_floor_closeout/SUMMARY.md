# M1-115 CUDA Kernel-Floor Sprint Lane 3 & Official `<= 0.300 GPU-h/s` Close-Out — R26/A115

**Authorship & status:** LLM-built (R26/A115), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/cuda_floor_closeout/run1`.

## Overall Pre-Committed Verdict: `pass_full_set_sub_105`

![M1-115 R26/A115 2D spatial particle slices and CUDA kernel-floor close-out](slices_cuda_floor_closeout.png)

- **PTX register & spill gate (`sm_86`):** `passed = True` (`all_p3_zero_spill = True`, `listless_pair_le_64_and_zero_spill = True`).
- **Stage 1 Primary (`C_041_M3` + cures + `wall_map_fast_f32` + `listless_slim_f32`, `base_7ee2564` vs Lane 3 `HEAD`):** `0.23417 -> 0.22601 GPU-h/s` (**`1.0361x`** incremental warm-card speedup, **`~51.5x`** vs `11.65` default, elementwise+IO `1.7830 -> 1.3587 ms/step`, `Δtorque = +0.00000%`, VRAM `612.0 MiB`, `passed = False`).
- **Stage 1 Secondary (`C_041_M2` plain + `wall_map_fast_f32` + `listless_slim_f32`):** `0.24565 -> 0.23368 GPU-h/s` (**`1.0512x`**, `Δtorque = +0.00000%`).
- **Stage 2a Official `run.py full` (Primary CUDA Kernel-Floor Stack):** **`39` passing checks** (`>= 38`), **`0` `fails, new`**, **`0` new early stops**, `ring_2mm = 3/3`, `tank_h40 = 3/3`, `rest_edges_4mm = True`, `film_roll = 0.8418 s`, `film_thin = 1.2054 s` (`passed = True`).
- **Stage 2b Official `run.py full` (Informational Plain-Locked `C_041_M2` Stack):** `37` passing checks, `1` `fails, new`, `ring_2mm = 3/3`, `film_roll = 0.7794 s`, `film_thin = 1.1049 s`.

See [table.md](table.md) for full `ptxas` register/spill tables, per-stage timings, and official small-set results, and [result.json](result.json) for the full `raw_sha256` manifest.
