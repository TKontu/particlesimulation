# M1-115 Time-Step Sprint Close-Out: Exact Periodic-z `listless_float4`, 1-Second `apps.csv` Polling, and Official `<= 0.550 GPU-h/s` Full-Set Gate — R26/A112

**Authorship & status:** LLM-built (R26/A112), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/sprint_055_closeout/run1`.

## Overall Pre-Committed Verdict: `pass_sprint_055`

![M1-115 R26/A112 2D spatial particle slices and sprint close-out summary](slices_sprint_055_closeout.png)

- **Stage 1 plain-locked winner:** `C_041_M2`.
- **Warm-card `Base A (809ca27)`:** `0.85325 GPU-h/s` (`16.4294 M ps/s`, noise `1.53%`).
- **Stage 2a (Plain-Locked `C_041_M2`):** `mixed_2mm` `0.43562 GPU-h/s` (`passed = True`), official `run.py full` `passed = True` (`38` passing checks, `0` `fails, new`, `0` new early stops, `ring_2mm = 3/3`).
- **Stage 2b (`C_041_M3` + merged M1-118 foundation cures):** `mixed_2mm` `0.4127 GPU-h/s` (`2.0675x` vs `A`, `passed = True`), official `run.py full` `passed = True` (`39` passing checks, `0` `fails, new`, `0` new early stops, `ring_2mm = 3/3`, `tank_h40 = 3/3`).

See [table.md](table.md) for per-stage timings and per-case gates, and [result.json](result.json) for the full `raw_sha256` manifest.
