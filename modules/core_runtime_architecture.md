# core_runtime — Architecture

| | |
|---|---|
| Layer | Runtime |
| Origin | Borrowed patterns (DualSPHysics cell lists, SPlisHSPlasH CompactNSearch/cuNSearch, NVIDIA Warp hash grids) |
| Depends on | — |
| Used by | All modules |

## Purpose

Provide the host runtime, device memory management, particle storage, neighbour search, pipeline scheduling, multi-GPU execution and the Python API on which every physics module runs.

## Scope

**In scope:** Rust host process, CUDA context and streams, particle store (SoA), Morton reordering, neighbour search, stage scheduler and time-step control, mass ledger, checkpoint I/O primitives, multi-GPU decomposition, Python bindings, deterministic mode.

**Non-goals:** physics formulations (fluid_solver), geometry processing (geometry), output formats (measurement).

## Prior art

- DualSPHysics `JCellDivGpu`: cell-based division with sorted particle ranges per cell.
- SPlisHSPlasH CompactNSearch / cuNSearch: compact hashing, Morton sorting.
- Warp `HashGrid`: GPU hash-grid neighbour queries.
- DualSPHysics v6 and Project Chrono: multi-GPU decomposition patterns.

## Design

### Particle store
- Structure-of-arrays buffers on device; one buffer per field (see architecture §5.2).
- Capacity-managed with headroom for emitters and split operations; compaction pass after deletions.
- Field registry: modules register extra fields (e.g. film flags, DFSPH factors) at `prepare`.
- Double-buffering only where kernels read and write the same field.

### Reordering and neighbour search
- Periodic reorder by Morton (Z-order) code of cell index to keep memory access coherent.
- Uniform cell grid with cell edge = maximum kernel support radius in the region.
- For M0 evaluate cuNSearch’s stored GPU lists first. If list storage exceeds the case budget, use on-the-fly iteration over the 27 adjacent cells including the home cell. Keep the same neighbour-set acceptance test for either representation.
- Variable smoothing length: cell size set by the largest support in each resolution level; multi-level grids when adaptive_resolution is active.
- Periodic and rotated (sector) halos supplied by sector_phases through a halo-provider interface.

### Scheduler and time control
- Ordered list of `Stage` objects (architecture §8), configured per phase.
- Global time step = minimum of `max_stable_dt` across active stages, with optional sub-cycling for stages that declare their own step (thermal, wall_film).
- CUDA graphs capture the steady per-step kernel sequence; graphs are rebuilt when configuration changes.
- Asynchronous output: device → pinned host buffers on a separate stream.

### Mass ledger
- Every creation, deletion and transfer of mass (emitters, sinks, splits, film exchange, bearing hold-up) is recorded in f64 per source category.
- A check stage verifies `Σ particle mass + Σ held-up mass + Σ film mass = initial + inflow − outflow` within tolerance every N steps.

### Multi-GPU
- Spatial decomposition by Morton ranges or axis-aligned slabs; halos exchanged with NCCL or peer copies.
- Dynamic load balancing by particle count and measured kernel cost.
- Gauges reduce across devices at flush time.

### Precision
- f32 for particle state; f32 positions are adequate at metre scale with sub-millimetre spacing.
- f64 for ledgers, gauge totals, energy balances and time.

### Determinism
- Deterministic mode: stable sort, fixed reduction order (no atomics in reductions), fixed seeds. Slower; used for regression tests and restarts.

### Python API
- PyO3 + maturin wheel; `particlesimulation.Simulation`, `particlesimulation.Case`.
- Zero-copy device arrays via DLPack (interoperable with CuPy, PyTorch, Warp).
- Python callbacks at phase boundaries and output intervals (not per step).

## Interfaces

- `ParticleStore` — allocate, register field, view, compact.
- `NeighborGrid` — build, iterate, halo hooks.
- `Stage` — prepare, execute, max_stable_dt.
- `Scheduler` — phase configuration, step loop, sub-cycling.
- `MassLedger` — record, check, report.
- `Device` / `DeviceGroup` — single and multi-GPU contexts.

## Configuration (case keys)

```toml
[runtime]
devices = [0]
deterministic = false
reorder_interval = 20
neighbor_mode = "on_the_fly"   # or "stored"
ledger_check_interval = 100
```

## Verification and acceptance

- Neighbour search: identical neighbour sets vs brute force on random, clustered and multi-resolution particle sets.
- Reorder invariance: compare neighbour sets by stable particle identity and physical outputs within a specified numerical tolerance. Test bitwise repeatability for the same ordering, build, device and deterministic settings.
- Ledger: synthetic emit/delete/transfer sequences balance to round-off. Insert a particle inside kernel support and delete one after grid construction. At the next interaction, compare live neighbour identities to brute force.
- Multi-GPU: gauge statistics statistically equivalent to single GPU on reference cases.
- Restart: deterministic restart reproduces uninterrupted run bitwise.
- Performance: throughput reported per stage; regressions beyond threshold fail CI.

## Risks and open questions

- Stored vs on-the-fly neighbour lists for DFSPH: memory vs repeated search cost.
- Multi-level grids with strongly varying h may hurt coherence; needs benchmarking.
- CUDA graph rebuild cost when emitters change particle counts frequently.
