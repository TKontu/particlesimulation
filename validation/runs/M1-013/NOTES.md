# M1-013 — General case schema (R24/A2)

Code revision of the runs: a719558 (branch task/m1-013-case-schema, base 1fa1f1e). Device: NVIDIA RTX 3090,
CUDA_DEVICE_ORDER=PCI_BUS_ID, CUDA_VISIBLE_DEVICES=0, gq leases cb1ac4d898 (base reruns) and 11a875d28d (gate + runs).
Analysis LLM-built.

## What changed
- `case.rs`: `Boundary` / `Solid` interface for immersed bodies (`BodySpec`: gear or cylinder, start angle, optional
  rotation about its own z axis), the N-body lattice builder `lattice_state` (housing walls first, then each body's
  walls contiguously, group k+1 for body k), and one loader `CaseFile::parse` for every case block. Old case files are
  unchanged and load through it (test `every_bundled_case_file_parses`, 29 files).
- `wcsph.rs` / `kernels/wcsph.cu`: `Solver` takes `&[RotatingBody]`; `ps_wall_kinematics` gets a wall span and a group
  id and is launched once per body over that body's span (total work O(n_wall), not bodies x particles).
  Two-line kernel change, otherwise untouched (M1-017 edits these files in parallel).
- `gear_sump::initial_state` now builds through `lattice_state`; the M1-003 builder is kept under `cfg(test)` as the
  oracle (`general_lattice_builder_reproduces_m1_003_builder`, three case files x fills x start angles 0 / 0.37: equal).
- `scene.rs` + `cases/two_body/two_gears.json`: data-driven `"scene"` block; first case is a gear (+25 rad/s) and a
  cylinder (−25 rad/s) in one housing.

## Reproduction (comparison.json, compare.py)
Recursive diff of every number in the record, skipping time, revision, device and performance keys.
- Head vs same-device base reruns at 1fa1f1e (`base_1fa1f1e/`), tolerance 0: hydrostatic (652 numbers), couette (966),
  gear_sump (4176): **identical**.
- Head vs committed records (M1-007 `full/hydrostatic_f64_n1.json`, `full/couette_f64_n1.json`, M1-004
  `regression_gear_sump_run_record.json`), tolerance rtol 1e-9 / atol 1e-12: no number differs. Only differences are
  case keys that later items added with defaults (density_diffusion_delta, particle_shifting, ...).

## Two-body run (two_body_run_record.json)
60 888 fluid + 107 486 wall particles, 5 280 steps to 0.12 s, 49 s. Each body's walls at its prescribed pose (max error
6.9e-18 / 1.4e-17 m; ±0.378 rev), housing unmoved, no fluid deeper than one spacing inside either body, finite, pass.
This checks the schema and motion path, not physics.

![two body](two_body.png)

## Residuals
- Wall loads stay [housing, all moving bodies together]; per-body loads need a kernel change (L[12] per thread) and are
  debt for a follow-up item (planner to file). The two-body record says so.
- Body shapes: gear and cylinder, rotation about own z only. Couette, dam_break and tank_drain keep their own geometry
  builders (loaded through `CaseFile`, not built through `lattice_state`): the ring/periodic layouts are not lattice cases.
- Init cost O(lattice points x bodies) (bbox test), capped by `MAX_BODIES` = 64; not measured at 1e6–1e7 particles.
- Untested: a body without motion in a scene run (handled as omega 0).
