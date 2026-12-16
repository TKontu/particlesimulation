# Inline 2D particle figures in `review/index.html`

The operator (TKontu) decided this on 2026-12-15, through the loop manager (ruling `review-2d-particle-figures`). Written down by the planner (LLM-built, supervised round 19 after the `agy` switch).

## Ruling

Include inline 2D particle figures (spatial slices of oil + geometry) in `review/index.html` simulation entries, not only charts.

## How it is carried out

- Every simulation entry in `review/index.html` embeds inline 2D spatial particle slice figures (`<img>`) showing oil particles together with the case geometry (housing walls, rotating disk, collector tank and window opening, rest bath line) alongside any metric charts.
- A reusable CPU-only renderer (`scripts/render_2d_slices.py`, added in PR #233 / M1-104) generates reproducible xy mid-plane and xz horizontal slices directly from saved `state_*.bin` and `record.json` outputs.
- Recent simulation entries (M1-100, M1-101, M1-102) were backfilled in PR #233 (`validation/runs/M1-10{0,1,2}/slices.png`), and the requirement is codified in `AGENTS.md`.
- Carried and future simulation lanes (starting with M1-103 and M1-035) must include inline 2D particle figures before merge.
