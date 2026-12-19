# Decision 0026: Post-M1-036 target casing with bearing IN/drains, main OUT drain, and real spherical roller bearing geometry

- **Date:** 2026-12-16
- **Status:** Accepted by operator/loop-manager ruling `target-casing-srb` (supervised round 38). The order was changed on 2026-12-19 by [decision 0032](0032-small-cases-and-speed-first.md)
- **Reference schematic:** [docs/reference/CASING.png](../reference/CASING.png) (tracked in PR #256, `d44d676`)
- **Offline readiness spec:** [M1-113](../../backlog/items/M1-113.md) (`validation/data/target_casing_srb/README.md`, R26/A45, PR #256)

## Context
Under ruling `next-main-gate` (proposed [decision 0025](https://github.com/TKontu/particlesimulation/pull/252)), M1-035 (Leprince 2012 `3.0 s` flow verdict) remains the active North Star until it reports, followed by M1-036 (FZG C-PT gearbox, Liu et al. 2018), and then the 3D housing hold-up target ([decision 0006](0006-target-system-design-constraints.md)). In supervised round 38, the operator supplied the concrete post-M1-036 target schematic (`docs/reference/CASING.png`) and ruling `target-casing-srb`.

## Decision
1. **Concrete post-M1-036 target:** The 3D housing hold-up target following M1-036 is the casing shown in [docs/reference/CASING.png](../reference/CASING.png):
   - Two fixed-flow bearing oil inlets (`IN_L`, `IN_R`) feeding above the left and right bearings.
   - Bearing drain passages returning oil from beneath both bearings into the lower sump, alongside inboard splash into the central gear cavity.
   - One bottom-left flanged main sump drain (`OUT`), outflow-driven by liquid head (decision 0006; never forced to match total `IN` flow, with flooding detection and closed per-step mass ledger).
   - **Real spherical roller bearing (SRB) 3D geometry** (double-row barrel rollers in spherical outer-ring raceways, double-grooved inner rings, and compound orbital + tilted-axis roller kinematics) rather than plain cylindrical placeholders.
2. **Resolution boundary and execution order:** M1-035 and M1-036 keep priority until they report. Offline preparation for the target casing (`M1-113`, PR #256) establishes the parametric SRB geometry/kinematics, the 8 bounded codebase extensions required (`MAX_BODIES` + instanced roller `WallMap`s, compound planetary kinematics, general 3D revolved/CSG/mesh `WallShape`, close-contact rolling-element validation, multi-inlet/multi-outlet + pool headroom, multi-inlet provenance tags, narrow-band sparse `WallMap`, and `r-z` axial slice rendering), and a two-tier validation path (Tier A isolated single-SRB rig at `0.5–1.0 mm` on RTX A2000 + Tier B full casing at `1.5–2.0 mm` on RTX A2000) consistent with [decision 0015](0015-sub-particle-component-models.md) for sub-particle clearances (`< 1.2 mm` cage pocket, seal, radial clearance, EHL film).
3. **Dimensions:** Because `CASING.png` is un-dimensioned, implementation uses the explicit ISO 15 `22220` / `420 × 440 × 260 mm` parametric defaults in `validation/data/target_casing_srb/baseline_params.csv` until the operator supplies exact dimensions or CAD.
