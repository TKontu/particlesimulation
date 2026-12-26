# Decision 0040: Parametric Mn12 helical round-root gear STL generator & VG 320 3D visualization (`M1-128`)

- **Date:** 2026-12-26
- **Status:** Accepted by operator ruling `mn12-helical-gear` (`2026-12-26T10:21Z`, supervised round 87) and amended by operator ruling `mn12-round-root` (`2026-12-26T13:18Z`, supervised round 89; `.agent-runs/loop-manager/ruling-mn12-helical-gear.md`)
- **Written down by:** R26 planner (LLM-built, not expert-reviewed)
- **Builds on:** [Decision 0036](0036-burn-down-mode.md) (`burn-down-mode`), [Decision 0037](0037-downstream-plan-post-fzg.md) (Bounded post-FZG downstream plan), and [Decision 0039](0039-review-3d-viewer.md) (`review-3d-viewer`)

## Context

Following the interactive 3D browser viewer launch (`Decision 0039`, `review/viewer3d.html`) and active `M1-127` Wave 3 churning physics screening, the operator requested a reusable in-project parametric 3D gear model generator and an overlubricated `ISO VG 320` helical gear showcase visualized in 3D (`viewer3d.html`), without interrupting active `M1-127` Wave 3 GPU work or reordering `M1-124`–`M1-126`. Following review of the initial offline preflight (`R26/A151`), the operator issued correction `mn12-round-root` (`2026-12-26T13:18Z`): *"The protuberance is not good, needs to be round root"*.

## Ruling

Operator instruction via `loop-manager-particlesimulation` (refs `mn12-helical-gear`, `2026-12-26T10:21Z`, and addendum `mn12-round-root`, `2026-12-26T13:18Z`):

1. **Queue one bounded follow-on item ([M1-128](../../backlog/items/M1-128.md)) directly after [M1-126](../../backlog/items/M1-126.md):**
   - Do **not** interrupt `M1-127` Wave 3 or reorder `M1-124`–`M1-126`.
   - Builds directly on `M1-127` (churning physics), `M1-125` (ISO VG 320 oil library), `M1-126` (watertight STL intake → `WallMap` SDF & provenance), and `review/viewer3d.html`.
2. **Deliverable — reusable parametric 3D helical round-root gear STL generator + overlubricated VG 320 showcase:**
   - **Generator (clean Rust/Python module + unit tests):** generates closed, watertight 2-manifold 3D STLs for meshing helical involute gears with configurable `(m_n, z, alpha_n=20°, beta_deg, x, face_width_m, root_fillet_type="round")` plus matching housing STL, passing `M1-126` watertightness, unit, and inter-body clearance checks.
   - **Root geometry (`mn12-round-root` addendum, 2026-12-26T13:18Z):** **full-radius / round root fillet, zero protuberance undercut** — smooth circular arc tangent to both adjacent flanks and the root circle (`ρ_f1 = 7.347 mm` on `z_1 = 18` pinion, `ρ_f2 = 6.218 mm` on `z_2 = 68` wheel, zero grinding-relief recess) so each tooth space forms a clean, continuous round root channel for sideways oil flow.
   - **Default Mn12 target spec (editable if operator refines):**
     - Normal module `m_n = 12.0 mm`, helix angle `beta = 6.5°` (opposite hands on pinion & wheel), normal pressure angle `alpha_n = 20°`, full-radius round root fillet (zero protuberance undercut).
     - Pinion tip diameter `d_a1 ≈ 240 mm` (`z_1 = 18`, `d_1 = 217.4 mm`, `d_a1 ≈ 241.4 mm`; or `z_1 = 17` with positive profile shift `x_1`), ratio `≈ 3.8` (`z_2 = 68`, `i = 3.778`, `d_2 = 821.3 mm`, `d_a2 ≈ 845.3 mm`, centre distance `a ≈ 519.3 mm`).
     - Face width `b = 280 mm` (parameterized cleanly so any refinement of `D280mm` is a 1-line config change).
     - Lubricant: **ISO VG 320** (`40 °C` / `60 °C`, from `M1-125`), **overlubricated** deep-immersion sump showing heavy churning & sideways helical oil ejection through the `~3 mm` root gap.
   - **Simulation & 3D visualization:** run a bounded GPU case (sizing `dp = 1.5–2.0 mm` on RTX A2000 12 GB, or `1.0–1.5 mm` on RTX 3090 only if `> 12 GB` VRAM is required per GPU policy) and export frames + rotated helical gear STLs into `review/viewer3d.html` (binary payloads `> 100 kB` in `/work/particlesimulation-data/review/viewer3d/`, gitignored) plus a concise review entry with inline 2D slices.
3. **Guardrails:** keep `burn-down-mode` ([Decision 0036](0036-burn-down-mode.md)) and `no-halt-for-operator-rulings` in force; do not widen beyond this single bounded item `M1-128`.
