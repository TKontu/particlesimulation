# M1-115 Time-Step Sprint Lane 1: Zero-Solver-Edit `cfl in {0.34, 0.41, 0.50}` Screen — R26/A109

**Authorship & status:** LLM-built (R26/A109), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/cfl_screen/run1`.

## Overall Pre-Committed Verdict: `failed` (winning `cfl* = None`)

![M1-115 R26/A109 2D spatial particle slices and GPU-h/s summary](slices_cfl_screen.png)

- **Baseline (`cfl = 0.25`, `locked_speed`, `1996` steps):** `0.8554 GPU-h/s` (`16.3890 M ps/s`, `20.996 ms/step`, noise `2.13%`, torque `0.11809 N m`, VRAM `610.0 MiB`).
- **`cfl = 0.34`:** Stage 1 `FAIL` (`4/6` core, `fall_4mm=True`); `0.6418 GPU-h/s` (`1.333×`, `Δtorque=-0.110%`, noise `1.22%`, Stage 2 `FAIL`).
- **`cfl = 0.41`:** Stage 1 `FAIL` (`5/6` core, `fall_4mm=True`); `0.5417 GPU-h/s` (`1.579×`, `Δtorque=-0.203%`, noise `0.59%`, Stage 2 `FAIL`).
- **`cfl = 0.50`:** Stage 1 `FAIL` (`3/6` core, `fall_4mm=False`); Stage 2 not run.
- **With `gravity_gate` (`cfl = 0.34`):** `0.6485 GPU-h/s` (`1.319×` vs `0.25 locked`, `Δtorque=-0.110%`, noise `0.24%`, Stage 2 `FAIL`).

See [table.md](table.md) for full per-case and per-stage numbers and [result.json](result.json) for the complete `raw_sha256` manifest.
