# M1-115 Time-Step Sprint Lane 2 (`shift_interval_steps` [2A] + Fast Reach & SFU [2C] + `--allow-other-cfl` Resume) — R26/A110

**Authorship & status:** LLM-built (R26/A110), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/shift_cadence_and_fast_reach/run1`.

## Overall Pre-Committed Verdict: `failed`

![M1-115 R26/A110 2D spatial particle slices and timing summary](slices_shift_cadence_and_fast_reach.png)

- **Stage 1a (`2C` isolated, `cfl = 0.25, M = 1`):** `passed = False` — `0.8494 -> 0.8542 GPU-h/s` (`0.994x` speedup, `Δtorque = +0.0000%`, repeat noise `A=2.49% / B=1.24%`).
- **Qualifying `<= 0.550 GPU-h/s` equal-accuracy winners:** none.

See [table.md](table.md) for per-stage timings and per-case gates, and [result.json](result.json) for the full `raw_sha256` manifest.
