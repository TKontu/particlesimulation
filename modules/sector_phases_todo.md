# sector_phases — TODO

Acceptance criteria: see [sector_phases_architecture.md](sector_phases_architecture.md#verification-and-acceptance).

## Cluster A — Periodicity
- [ ] Translational periodic boundaries and halos
- [ ] Rotational sector boundaries (position and velocity rotation)
- [ ] Rotated halos for neighbour search
- [ ] Mirror (free-slip) symmetry planes

## Cluster B — Symmetry validity checks
- [ ] Gravity-axis check
- [ ] Geometric repetition check via SDF comparison
- [ ] Helical/mirror check
- [ ] Warning vs hard-error policy

## Cluster C — Run phases
- [ ] Phase object model and case syntax
- [ ] Standard templates (settle, ramp_up, operate, shutdown, drain)
- [ ] End conditions: duration, steady state, events
- [ ] Scheme handoff orchestration

## Cluster D — Steady-state detection
- [ ] Rotation-locked sampling
- [ ] MSER-5 truncation
- [ ] Batch-means confidence intervals
- [ ] Synthetic-signal tests
- [ ] Ensemble mode with jittered initial conditions

## Cluster E — Checkpoint/restart
- [ ] Full-state checkpoint (particles, film, bearings, ledgers, RNG, gauges)
- [ ] Restart at phase boundaries
- [ ] Branching restarts with modified downstream phases
- [ ] Bitwise restart test

## Cluster F — Validation
- [ ] Sector vs full model on vertical-axis planetary case

## Done when
- All acceptance checks pass; a full operate → shutdown → drain run completes with steady-state detection and branching restarts.
