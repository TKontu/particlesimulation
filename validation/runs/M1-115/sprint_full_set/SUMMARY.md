# M1-115 Time-Step Sprint Lane 3 (Revert `2C-2` + `run.py --with` + Official `<= 0.550 GPU-h/s` Full-Set Gate) — R26/A111

**Authorship & status:** LLM-built (R26/A111), not expert-reviewed. Pre-committed rules: [RULES.md](RULES.md). Machine-readable results & SHA-256 manifest: [result.json](result.json), [table.md](table.md). Raw outputs live outside git at `/work/particlesimulation-data/validation/runs/M1-115/sprint_full_set/run1`.

## Overall Pre-Committed Verdict: `pass_2c1_only`

![M1-115 R26/A111 2D spatial particle slices and timing summary](slices_sprint_full_set.png)

- **Stage 1a Part 1 (`2C-1` isolated, `2C-2` reverted, `cfl = 0.25, M = 1`):** `passed = True` — `0.8571 -> 0.8242 GPU-h/s` (`1.0399x` speedup, `Δtorque = +0.0000%`, repeat noise `A=1.46% / B=0.71%`).
- **Selected Stage 1b winner:** `C_041_M3` (`cfl = 0.41, M = 3`, `0.4103 GPU-h/s`, `2.089x` vs `A`, 5/5 Stage 1b PASS).
- **Stage 2 official `run.py full`:** `passed = False` — `34` passing checks, `1` `fails, new`, `2` `fails, known and worse`, `2` new early stops (word counts: `{"cannot be told": 3, "fails, known": 9, "fails, known and worse": 2, "fails, new": 1, "passes": 33, "passes, was failing": 1}`).

See [table.md](table.md) for per-stage timings and per-case gates, and [result.json](result.json) for the full `raw_sha256` manifest.
