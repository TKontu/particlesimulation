# mesh_zone — Architecture

| | |
|---|---|
| Layer | Gearbox models |
| Origin | **New (research).** Physics from gear pocketing-loss models (Seetharaman & Kahraman; Diab, Ville & Velex); coupling to particles is new |
| Depends on | core_runtime, scene (gear data, kinematics), geometry, fluid_solver, adaptive_resolution (optional), thermal (optional) |
| Used by | measurement (pocketing torque, jets), thermal (heat source) |

## Purpose

Capture what happens where gear teeth engage — oil squeezed out of closing tooth spaces, jets ejected axially and radially, refilling of opening spaces, pocketing losses — in the region where gaps are smaller than the particle resolution and neither particle nor mesh methods resolve the flow directly.

## Scope

**In scope:** mesh-zone geometry per gear pair, tooth-space volume history, sub-grid sink/jet source model, pocketing torque and heat, activation criteria, calibration from resolved references, spur and helical gears (internal and external meshes).

**Later scope:** bevel and hypoid gears.

**Non-goals:** elastohydrodynamic film in the contact itself; tooth contact mechanics.

## Prior art

- Seetharaman & Kahraman: load-independent spin power losses including pocketing.
- Diab, Ville & Velex: power losses in high-speed gears, air/oil pocketing.
- Concli & Mastrone (OpenFOAM global remeshing): resolved squeeze flows in gear meshes — used as an independent reference.

## Design

### Mesh-zone geometry
- From scene gear data (z, module, pressure angle, helix, face width, centre distance, backlash) and current mesh phase angle.
- Precomputed per gear pair, per mesh cycle: volume of each tooth space intersection V_k(θ) and the exit areas (axial ends, radial clearance) A_k(θ). Computed from analytic involute geometry or by SDF intersection.
- Helical gears: axial progression of the contact line; expulsion has an axial pumping component.

### Activation
- Sub-model active where the local gap is below k × particle spacing (threshold from geometry spike S1).
- Particles inside the active zone are handled by the model; outside it the solver resolves the flow normally.

### Sub-grid model
1. **Fill fraction:** oil fraction f_k in each closing tooth space from particles in its control volume (and inflow history).
2. **Expulsion:** volumetric flux Q_k = −f_k · dV_k/dθ · ω for closing spaces.
3. **Sinks:** particles in closing spaces removed at rate Q_k (ledger entry).
4. **Jets:** equal mass emitted from exit areas with velocity u_k = Q_k / (C_d · A_k), direction from exit geometry (axial for helical / narrow face, radial at tip clearance); emission accumulators match particle mass.
5. **Refill:** opening spaces absorb nearby particles or remain partially empty (air) according to inflow availability.
6. **Pocketing pressure and torque:** pressure from orifice relation p ≈ ½ ρ (Q / C_d A)², torque on each gear from pressure on tooth flanks; heat = power loss → thermal source.

### Calibration from resolved references (spike S3)
- Resolved simulations of a single tooth pair (2D, then 3D slice) at 10–20× finer resolution using fluid_solver with fine SDFs, and independently with OpenFOAM global remeshing.
- Parameter sweep: immersion depth, speed, viscosity, backlash, face width, helix angle.
- Fit discharge coefficients C_d, jet direction corrections and refill model parameters; store as tables keyed by dimensionless groups (Reynolds, Weber, gap ratios).

## Interfaces

- `MeshZoneStage` (implements `Stage`, `MassExchange`, `HeatSource`).
- Outputs per gear pair: expelled flux, jet mass by exit, pocketing torque, heat.
- Jets carry provenance tag of the gear pair.

## Configuration (case keys)

```toml
[[mesh_zone]]
pair = ["pinion", "wheel"]
activation_gap_factor = 2.0
calibration = "tables/spur_default.toml"
emit_jets = true
pocketing_torque = true
```

## Verification and acceptance

- Geometric volume history V_k(θ) matches SDF-based numerical integration within 1%.
- Mass ledger closes to round-off (sinks = jets + refill balance).
- Coarse resolution + sub-model vs resolved reference:
  - jet mass flux within ±15%;
  - jet direction within ±10°;
  - oil flux into nearby collectors within ±10%;
  - resolution independence: key outputs vary less than 10% when spacing changes by 2×.
- Pocketing torque trend vs published pocketing-loss models over the speed range.

## Risks and open questions

- Fill fraction estimation from sparse particles in small control volumes.
- Generalisation of calibration tables beyond the swept parameter space.
- Helical axial pumping and internal (ring–planet) meshes need separate reference sets.
- Validation experiment (E5: high-speed video of mesh-zone jets) needed for confidence.
