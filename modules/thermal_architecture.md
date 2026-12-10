# thermal — Architecture

| | |
|---|---|
| Layer | Physics core |
| Origin | Borrowed (SPH heat conduction, SPHinXsys thermal coupling) + new (viscous heating, gearbox heat sources, thermal-network link) |
| Depends on | core_runtime, fluid_solver, materials, geometry |
| Used by | materials (viscosity feedback), bearings, mesh_zone, network_coupling, measurement |

## Purpose

Track oil temperature so viscosity responds to heating and cooling, close the energy balance of the oil, and exchange heat with walls and with an external thermal network.

## Scope

**In scope:** particle temperature transport, SPH heat conduction, viscous dissipation heating, wall heat transfer, volumetric heat sources (mesh, bearing, churning losses), viscosity feedback, sub-cycling, energy ledger, thermal-network interface.

**Non-goals:** solid conduction inside housing walls (handled by the external thermal network or fixed wall temperatures).

## Prior art

- Cleary & Monaghan SPH heat conduction formulation.
- SPHinXsys fully coupled fluid–solid–thermal gearbox study (no viscous heating — added here).
- Lumped thermal networks for gearboxes (coupled to MPS in published work).

## Design

### Energy equation
- Per-particle temperature with SPH conduction term (harmonic-mean conductivity between pairs).
- Viscous dissipation source from the velocity-gradient field (consistent with the active viscosity model).
- Advection is implicit in the Lagrangian particle motion.

### Wall heat transfer
- Per body: fixed wall temperature, or heat transfer coefficient with ambient, or temperature supplied by the thermal network.
- Exchange evaluated with geometry contacts; heat flux accumulated per body for measurement.

### Heat sources
- Volumetric sources attached to regions or particles: mesh losses (mesh_zone), bearing losses (bearings), user-defined.

### Viscosity feedback
- After each thermal update, materials property tables give ν(T) and μ(T) for the next fluid step.

### Time scales
- Thermal processes are slower than the flow; sub-cycling or larger thermal steps with synchronisation.
- Optional **accelerated thermal mode**: frozen flow statistics drive an accelerated temperature evolution toward thermal steady state; flagged clearly in outputs.

### Energy ledger
- f64 accounting of heat in (sources, viscous heating), heat out (walls, network), and stored energy.

## Interfaces

- `ThermalStage` (implements `Stage`).
- `HeatSource` trait for mesh_zone and bearings.
- Thermal-network exchange through network_coupling (wall temperatures in, heat flows out).

## Configuration (case keys)

```toml
[thermal]
enabled = true
viscous_heating = true
substeps = 1
accelerated = false

[[thermal.wall]]
body = "housing"; mode = "htc"; htc = 15.0; T_ambient = 298.15
```

## Verification and acceptance

- 1D transient conduction between two slabs: error below 2% vs analytic.
- Plane Couette with viscous heating: temperature profile within 3% of analytic.
- Energy ledger closure within 1% over a full run.
- Viscosity feedback: steady churning case shows expected torque drop with temperature rise.

## Risks and open questions

- SPH conduction accuracy near free surfaces and walls.
- Validity of accelerated thermal mode for strongly coupled cases.
- Thermal boundary data from CAD-based housing models may be coarse.
