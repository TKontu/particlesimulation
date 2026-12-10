# network_coupling — Architecture

| | |
|---|---|
| Layer | Measurement & coupling |
| Origin | New. Co-simulation practice borrowed (preCICE-style explicit/implicit coupling, relaxation, quasi-Newton) |
| Depends on | core_runtime, scene (regions), measurement, bearings, thermal |
| Used by | learning, end-to-end lubrication system studies |

## Purpose

Connect the particle simulation of the gearbox interior to the existing hydraulic/lubrication network solver, so troughs, drains, pipes, orifices, pumps, nozzles and bearing feeds form one conserved system — and likewise exchange heat with a lumped thermal network.

## Scope

**In scope:** coupling points (outlets and inlets), data exchange (flows, pressures, temperatures, heat flows), coupling schemes (explicit staggered, implicit with relaxation/quasi-Newton), flux filtering, combined mass and energy ledgers, in-process Python coupling and optional preCICE adapter.

**Non-goals:** the network solver itself (external, existing codebase).

## Prior art

- preCICE: explicit and implicit coupling schemes, constant/Aitken under-relaxation, IQN-ILS quasi-Newton.
- Splash–thermal-network coupling in published MPS gearbox work.

## Design

### Coupling points
- **Outlets (particles → network):** sink regions at trough outlets, drain openings, collector exits. Measured mass flux (filtered) becomes a network inflow boundary condition.
- **Inlets (network → particles):** emitters at nozzles, spray bars, bearing feed ports. Network flow (and temperature) defines emission rate, velocity profile and particle temperature.
- **Bearing feeds:** pressure-fed bearings exchange directly with bearings module hold-up.
- **Thermal:** wall temperatures from the thermal network to thermal module; heat flows from particles to network.

### Coupling schemes
1. **Explicit staggered (default):** coupling interval Δt_c ≫ Δt_sph; particle side advances Δt_c with frozen network data; filtered fluxes passed; network advances; data returned.
2. **Implicit (stiff cases):** iterate within each coupling interval with Aitken relaxation or IQN-ILS until interface residuals converge; requires checkpointing particle state within the interval (lightweight state copy).

### Flux filtering
- Particle fluxes are discrete and noisy: exponential moving average or window average over the coupling interval; optional low-pass with phase correction for periodic signals.

### Conservation
- Combined ledger across both solvers: mass in particles + film + bearing hold-up + network volumes is constant (closed systems).
- Energy ledger combined similarly with thermal network.

### Interface
- In-process: the network solver called through a Python API at coupling points (default; fits the existing tooling).
- Optional preCICE adapter for running the network solver as a separate process.
- Unit and time mapping handled in the adapter layer.

## Interfaces

- `CouplingPoint` (outlet, inlet, bearing_feed, thermal_wall).
- `CouplingScheme` (explicit, implicit_aitken, implicit_iqn).
- `NetworkAdapter` trait (advance, set_boundary, get_boundary, checkpoint, restore).

## Configuration (case keys)

```toml
[coupling]
enabled = true
adapter = "python:lubnet.adapter"
scheme = "explicit"
interval = 5.0e-3
filter = { type = "ema", tau = 2.0e-2 }

[[coupling.outlet]]
name = "trough_A_out"; region = "trough_A_outlet"; network_node = "N12"

[[coupling.inlet]]
name = "spray_bar_1"; region = "spray_bar_1_nozzles"; network_node = "N03"
```

## Verification and acceptance

- Closed loop (trough → pipe → orifice → sump) converges to the analytic steady state within 2%.
- Combined mass ledger conserved within 0.1% over long runs.
- Stability map: coupling interval and filter sweep documented; default settings stable on reference cases.
- Implicit scheme converges within a bounded number of iterations on a stiff test case.
- Thermal coupling: combined energy ledger closes within 1%.

## Risks and open questions

- Noisy fluxes vs network responsiveness: filtering introduces lag.
- Implicit coupling cost (repeated particle sub-intervals).
- Mapping between network node definitions and CAD regions must stay maintainable.
