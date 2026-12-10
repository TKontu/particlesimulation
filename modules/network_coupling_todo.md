# network_coupling — TODO

Acceptance criteria: see [network_coupling_architecture.md](network_coupling_architecture.md#verification-and-acceptance).

## Cluster A — Adapter
- [ ] `NetworkAdapter` trait
- [ ] In-process Python adapter for the existing network solver
- [ ] Unit and time mapping
- [ ] Optional preCICE adapter

## Cluster B — Coupling points
- [ ] Outlets: sink regions with filtered flux export
- [ ] Inlets: network-driven emitters (rate, velocity profile, temperature)
- [ ] Bearing feed exchange with bearings module
- [ ] Thermal wall exchange with thermal module

## Cluster C — Coupling schemes
- [ ] Explicit staggered scheme
- [ ] Lightweight particle-state checkpoint within an interval
- [ ] Implicit with Aitken relaxation
- [ ] Implicit with IQN-ILS

## Cluster D — Filtering
- [ ] EMA and window filters
- [ ] Periodic-signal filtering with phase correction
- [ ] Lag vs noise characterisation

## Cluster E — Conservation
- [ ] Combined mass ledger across solvers
- [ ] Combined energy ledger

## Cluster F — Verification
- [ ] Closed-loop analytic steady-state case
- [ ] Coupling interval and filter stability map
- [ ] Stiff case for implicit scheme

## Done when
- One-way and two-way coupling pass acceptance on the closed-loop case and a reference gearbox.
