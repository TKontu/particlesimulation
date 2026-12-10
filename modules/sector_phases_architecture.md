# sector_phases — Architecture

| | |
|---|---|
| Layer | Gearbox models |
| Origin | New (periodic SPH boundaries and steady-state statistics are established techniques; the gearbox run framework is new) |
| Depends on | core_runtime, scene, fluid_solver, measurement |
| Used by | all run-level workflows, learning |

## Purpose

Make runs efficient and meaningful: exploit symmetry where it is genuinely valid, script realistic operating sequences (settle → ramp → operate → shutdown → drain), detect when a run has reached a statistically steady state, and checkpoint/restart between phases.

## Scope

**In scope:** rotational and translational periodicity, symmetry validity checks, run-phase scripting, per-phase configuration, scheme handoff orchestration, steady-state and periodic-steady-state detection, stopping criteria, checkpoint/restart.

**Non-goals:** neighbour-search internals (core_runtime), statistics storage (measurement).

## Prior art

- Periodic boundaries in SPH; rotated-halo variants for turbomachinery-like sectors.
- MSER (marginal standard error rule) truncation for initialisation bias; batch-means confidence intervals.

## Design

### Symmetry
- **Rotational sector:** sector angle 2π/N; particles crossing a periodic face are rotated (position and velocity) into the partner face; halos provided as rotated copies to the neighbour search.
- **Translational periodicity:** axial slices for wide spur gears.
- **Mirror planes:** free-slip symmetry where geometry and flow allow.
- **Validity checks (automatic):**
  - gravity must be parallel to the rotation axis for rotational sectors (typical for vertical-axis planetary units; invalid for horizontal-axis gearboxes);
  - geometry must repeat within tolerance across the sector (SDF comparison);
  - helical gears break mirror symmetry;
  - warnings or hard errors when violated.

### Run phases
- A run is an ordered list of phases; each phase sets:
  - motion profiles (scene), solver scheme and parameters (fluid_solver),
  - active modules, gauge sets and output cadence (measurement),
  - end condition: physical duration, steady-state reached, or event (e.g. sump level recovered).
- Standard templates: `settle`, `ramp_up`, `operate`, `shutdown`, `drain`.
- Phase transitions write a checkpoint; scheme handoff uses the fluid_solver handoff procedure.

### Steady-state detection
- Monitored signals: selected gauges (collector fill, bearing flows, torque).
- **Rotation-locked sampling** for periodic steady state (sample at the same carrier or gear angle).
- MSER-5 truncation to discard the initial transient.
- Batch-means confidence intervals; steady state declared when CI half-width falls below tolerance for all monitored signals.
- Optional ensemble mode: several runs with jittered initial particle positions to estimate run-to-run variability.

### Checkpoint/restart
- Full state: particle store, film state, bearing hold-ups, ledgers, RNG states, gauge accumulators, phase pointer.
- Restart from any phase boundary with modified downstream phases (e.g. explore several shutdown profiles from one operating state).

## Interfaces

- `HaloProvider` implementations for periodic and rotated halos.
- `RunScript` / `Phase` objects (Python and case file).
- `SteadyStateMonitor` consuming gauge streams.
- `Checkpoint` read/write.

## Configuration (case keys)

```toml
[symmetry]
type = "rotational"
n_sectors = 3
axis = [0, 0, 1]

[[phase]]
name = "operate"
template = "operate"
scheme = "riemann_wcsph"
end = { steady_state = ["collector_A.mass", "B3_output_TRB.outflow"], ci_rel = 0.05, max_time = 20.0 }

[[phase]]
name = "drain"
template = "drain"
scheme = "dfsph"
end = { event = "sump_level_recovered", tolerance = 0.002 }
```

## Verification and acceptance

- Sector vs full 360° model (vertical-axis planetary test case): the interval on each gauge difference fits within the predeclared equivalence margin.
- Validity checks trigger on deliberately invalid configurations (horizontal axis with gravity, asymmetric housing).
- Steady-state detector: correct truncation and CI coverage on synthetic signals with known statistics.
- Deterministic restart reproduces uninterrupted run bitwise.
- Branching restart: several downstream phase variants from one checkpoint run correctly.

## Risks and open questions

- Sector models for planetary stages inside asymmetric housings may only be approximately valid.
- Long drain phases can dominate run cost; depends on DFSPH efficiency and film model.
- Choice of monitored signals affects declared steady state; needs defaults per gauge type.
