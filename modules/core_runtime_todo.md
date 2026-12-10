# core_runtime — TODO

Acceptance criteria: see [core_runtime_architecture.md](core_runtime_architecture.md#verification-and-acceptance).

## Cluster A — Project foundations
- [ ] Rust CLI, CUDA tank fill and run record — [M0-001](../backlog/items/M0-001.md)
- [ ] Uniform-grid neighbour kernel on the existing device buffers — [M0-002](../backlog/items/M0-002.md)
- [ ] Python package skeleton with PyO3 + maturin
- [ ] Logging, error types, configuration loading
- [ ] Licence and attribution files

## Cluster B — Particle store
- [ ] SoA buffer allocator with capacity headroom
- [ ] Field registry for module-specific fields
- [ ] Compaction after deletions
- [ ] Host mirrors and pinned buffers for output
- [ ] Unit tests: allocate, grow, compact, field views

## Cluster C — Neighbour search
- [ ] Morton code computation and stable sort
- [ ] Uniform cell grid build (cell start/end ranges)
- [ ] On-the-fly 27-cell iteration helper for kernels
- [ ] Optional stored neighbour lists
- [ ] Halo-provider interface (periodic, rotated)
- [ ] Brute-force reference and randomized correctness tests
- [ ] Multi-level grid support for variable h

## Cluster D — Scheduler and time control
- [ ] `Stage` trait and pipeline configuration per phase
- [ ] Global dt from stage limits; sub-cycling support
- [ ] CUDA graph capture and invalidation
- [ ] Asynchronous output stream

## Cluster E — Mass ledger
- [ ] Ledger categories (particles, emitters, sinks, film, bearings, splits)
- [ ] Periodic balance check stage with tolerance
- [ ] Ledger report in run record

## Cluster F — Determinism and checkpoints
- [ ] Deterministic sort and reductions
- [ ] Seeded RNG service
- [ ] Checkpoint write/read primitives (particle store, ledger, RNG state)
- [ ] Bitwise restart test

## Cluster G — Multi-GPU
- [ ] Domain decomposition (Morton ranges / slabs)
- [ ] Halo exchange (NCCL or peer copies)
- [ ] Particle migration between devices
- [ ] Load balancing by measured cost
- [ ] Cross-device gauge reductions
- [ ] Statistical equivalence test vs single GPU

## Cluster H — Python API
- [ ] `Simulation`, `Case` bindings
- [ ] DLPack zero-copy array export
- [ ] Callbacks at phase boundaries and output intervals
- [ ] Example notebooks

## Cluster I — Performance
- [ ] Per-stage timers and throughput metrics
- [ ] Memory accounting per particle and per body
- [ ] Performance regression thresholds in CI

## Full module completion (after the CLI MVP)
- All acceptance checks pass in CI; a minimal case runs from Python end-to-end on single and multi-GPU.
