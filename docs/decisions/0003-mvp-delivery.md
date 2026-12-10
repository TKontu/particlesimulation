# Deliver the smallest usable simulation first

The operator confirmed the MVP-first delivery direction on 2026-12-10. This decision sets the build order for the generic engine and its first gearbox application.

Use one CLI, one bundled geometry, one GPU, one solver and one collector to compare two fill heights. Use Rust for the CLI, memory management, scheduling and output. Launch CUDA C++ kernels through cudarc from the first tank fill onward and keep particle state on the device across stages. The small tank has a hand-computable count and mass. A host-side exhaustive neighbour check supplies an independent reference for small test fixtures. Keep each runnable case as the system gains a neighbour search, stationary walls, moving walls and a collection gauge. Create crates and bindings as those features need them.

For each increment, prefer a compatible upstream component, then adapt a documented implementation where integration requires it. Record the source version and notices when adopting code. Existing analytic and fixture checks still measure the integrated result.

Collected mass and the two fill heights are planning choices for the first demonstration. They can be exercised with bundled inputs. The choice of an engineering acceptance margin and physical reference remains open under [decision 0002](0002-first-engineering-comparison.md). Use actual run cost, numerical error and user feedback to choose subsequent work. The roadmap retains later research and scaling options.

The operator chose the shared LAN review hub for ongoing feedback. Publish each significant increment there as it becomes reviewable, with its actual result and a stable link for discussion. The project agent contract describes the update procedure.
