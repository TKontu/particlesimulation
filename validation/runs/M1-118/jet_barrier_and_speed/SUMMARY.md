# M1-118 Foundation Close-Out (`B3_B1` Wall-Jet Barrier + `listless.cu` `__fdividef` Speed Recovery + Step-Averaged `body_loads`) — R26/A108

**Authorship & status:** LLM-built (R26/A108), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-118/jet_barrier_and_speed/run1`.

## Overall Pre-Committed Verdict: `pass_speed_only`

![M1-118 R26/A108 2D spatial particle slices and timing summary](slices_jet_barrier_and_speed.png)

- **Stage 1 (`B3_B1` screen):** winner = `none` (`passed = False`)
- **Stage 2a (combined foundation verification):** `passed = False` (`ran = False`)
- **Stage 2b (`mixed_2mm` warm-card `A-B-A-B`):** `passed = True` — `mean(B) = 0.8804 GPU-h/s` (`<= 1.15`), `Δpsps = -1.52%` (`ratio = 0.9848`), `fluid_rates` `4.7849 -> 5.4699 ms/step` (`+0.6849 ms/step`), `Δtorque = +0.0000%`, repeat noise `A=1.38% / B=0.31%`.

See [table.md](table.md) for full per-case and per-stage numbers and [result.json](result.json) for the complete `raw_sha256` manifest.
