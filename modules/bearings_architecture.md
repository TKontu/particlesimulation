# bearings — Architecture

| | |
|---|---|
| Layer | Gearbox models |
| Origin | New. Concepts from porous-media modelling and published bearing lubricant-flow and pumping studies |
| Depends on | core_runtime, scene, geometry, fluid_solver, materials, thermal (optional) |
| Used by | measurement, network_coupling, thermal |

## Purpose

Treat each rolling or plain bearing as a lumped element that takes oil in, holds some of it, pumps it through and releases it — so "how much oil reaches bearing 3" is a direct, conserved output without resolving rollers and cages.

## Scope

**In scope:** bearing element definition, feed and exit regions, hold-up volume, through-flow model (gravity, pumping, resistance), pressure-fed bearings via network coupling, drag torque estimate, heat source, outputs.

**Non-goals:** resolved roller/cage flow; EHL contact films; bearing life calculations.

## Prior art

- Porous-media representation of complex internals (Darcy/Forchheimer).
- Published CFD and experimental studies of oil flow through tapered and angular-contact bearings showing directional pumping.
- Manufacturer drag-loss models that depend on oil level and viscosity.

## Design

### Element definition
- Type: CRB, TRB, SRB, ACBB, DGBB, plain journal.
- Geometry: bore, outer diameter, width, orientation, mounting body (for speed).
- Feed side region(s) and exit side region(s) derived from geometry, overridable.

### Mass model
- **Absorption:** particles entering the feed annulus are absorbed into the element's hold-up volume V_h (ledger entry).
- **Through-flow:** Q_out = f(V_h, n, ν, type, orientation) combining
  - gravity drainage through the bearing,
  - **pumping** (e.g. TRB from small to large end, ACBB by contact-angle direction), proportional to speed,
  - resistance (from calibration or network solver).
- **Emission:** particles emitted on the exit side(s) with velocity from Q_out / A_exit plus a centrifugal component; accumulators match particle mass.
- **Saturation:** when V_h reaches capacity, absorption reduces (excess stays outside or bypasses).

### Pressure-fed bearings
- Feed flow and pressure supplied by network_coupling as an emitter into the feed region or directly into hold-up.

### Losses and heat
- Drag torque from oil-level/viscosity-dependent models; output only, optionally returned as heat to thermal.

### Calibration
- Through-flow correlations by bearing family from literature, dedicated detailed CFD of one bearing, or rig data (validation E6).

## Interfaces

- `BearingStage` (implements `Stage`, `MassExchange`, `HeatSource`).
- Outputs per bearing: inflow, outflow, hold-up, saturation flag, drag torque, heat.
- Emitted particles carry the bearing as provenance tag.

## Configuration (case keys)

```toml
[[bearing]]
name = "B3_output_TRB"
type = "TRB"; bore = 0.200; od = 0.310; width = 0.070
body = "output_shaft"; axis = [1, 0, 0]; small_end = "-x"
model = "correlation:trb_default"
capacity_factor = 0.3
```

## Verification and acceptance

- Mass conservation to round-off (inflow = outflow + change in hold-up).
- Steady through-flow vs calibration data within ±15% across speed and feed-level range.
- Pumping direction and magnitude trend correct for TRB and ACBB.
- Sensitivity: outflow responds monotonically to feed level and speed.
- Rig comparison (validation E6) within ±20%.

## Risks and open questions

- Limited public data on bearing through-flow vs speed and feed condition.
- Interaction with cage and seal geometry not captured in lumped form.
- Splash-fed bearings with intermittent feed may need dynamic hold-up models.
