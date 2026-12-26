# Decision 0039: Interactive 3D simulation viewer on the project review page (`review-3d-viewer`)

- **Date:** 2026-12-26
- **Status:** Accepted by operator ruling `review-3d-viewer` (`2026-12-26T06:21Z`, supervised rounds 83–84)
- **Written down by:** R26 planner (LLM-built, not expert-reviewed)

## Context

The project review page (`https://particlesimulation.review.lan.tuomovendelin.fi/`) previously showed only 2D spatial oil slices and charts. Following the `1.0 mm` FZG C-PT (`M1-036`) and `M1-035` (`base_1mm`) simulation milestones, the operator requested an interactive 3D browser viewer directly on the review page without interrupting active `M1-127` GPU work or widening the numbered backlog under [Decision 0036](0036-burn-down-mode.md).

## Ruling

Operator instruction via `loop-manager-particlesimulation` (ref `review-3d-viewer`, `2026-12-26T06:21Z`):

1. Build an interactive 3D browser viewer at `https://particlesimulation.review.lan.tuomovendelin.fi/viewer3d.html`, linked prominently from `review/index.html`, following the shared `/work/reviewserver/templates/model-review-a/` layout verbatim (Settings left, Results right, light/dark themes, link back to `index.html`).
2. Run as a single bounded offline CPU lane in parallel with `M1-127` (`0 GPU`, zero edits to `crates/` or `kernels/`, keeping `burn-down-mode` intact with zero new numbered backlog items).
3. Provide a reusable Python exporter (`scripts/export_3d_viewer.py` + unit tests) converting archived `1.0 mm` `PSSTATE` / `state_*.bin` snapshots (`OP-11` primary, `OP-10`, `OP-12`, `OP-03`, and `M1-035 base_1mm`) into compact `Float32` frames (`<= 150k` points/frame) plus exact rigid-body gear/rotor geometry and KPIs from tracked run records.
4. Keep all generated binary frame payloads (`> 100 kB`) outside git in `/work/particlesimulation-data/review/viewer3d/`, served via gitignored `review/viewer3d_data` symlink, and verify live `HTTP 200`.

## Outcome

- Delivered in bounded offline lane `R26/A148` ([PR #458](https://github.com/TKontu/particlesimulation/pull/458), merged at `f5821a77628ac1fc16a621243a8542913b6e8d4b`) and reconciled in [PR #459](https://github.com/TKontu/particlesimulation/pull/459) (`a3f58e88ddf25afe568b19cf9ef3c91e9ab6f6bf`).
- Exported 5 archived `1.0 mm` cases (32 frames, `150,000` rendered particles/frame, `0` NaN/Inf, `33/33` SHA-256 verified) to `/work/particlesimulation-data/review/viewer3d/` linked via gitignored `review/viewer3d_data`.
- Verified live `38/38 HTTP 200` on `https://particlesimulation.review.lan.tuomovendelin.fi/viewer3d.html`, `viewer3d_data/manifest.json`, and all 32 `.f32` frame binaries, plus `5/5` exporter unit tests and combined-state `cargo test --workspace` + `cargo deny --locked check licenses` on `main`.
