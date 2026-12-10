# 0001: Generic particle simulation engine; gearbox is the first application

- Date: 2026-12-10
- Decided by: operator (TKontu)
- Status: accepted

## Context
The initial design treated gearbox oil splash as the product boundary.

## Decision
- Project name is **particlesimulation** (matches the workspace); Python package `particlesimulation`.
- The engine is generic: a domain-neutral core for viscous liquids and static/moving rigid bodies.
  Gearbox lubrication is the first reference application and drives early milestones and validation.
- Gearbox-specific concepts (mesh zone, bearings, sector phases, gear-data kinematics, oil presets)
  belong in application-layer modules, not in core interfaces.
- Still out of scope: elastic/deformable solids, general-purpose CFD replacement.

## Consequences
- architecture.md §1–4 reworded accordingly. Module docs and milestones remain gearbox-oriented
  where they describe the reference application; core module docs (core_runtime, scene, geometry,
  materials, fluid_solver, measurement) should be reviewed to remove gear-specific assumptions from
  core interfaces. The neutral-case acceptance check is tracked under M0 in the canonical backlog.
