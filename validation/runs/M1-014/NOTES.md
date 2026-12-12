# M1-014: performance round 2 (run notes)

Update (R25): step 3 is done as an opt-in pooled list, and 1e7 particles run on one GPU; see [step3/NOTES.md](step3/NOTES.md). The
step-3 and 1e7 statements below describe the state at R24.

The code, the runs and this analysis are LLM-built (R24/A3 executor). No expert has reviewed them. All timings are on an
NVIDIA GeForce RTX 3090 (CUDA_DEVICE_ORDER=PCI_BUS_ID, PCI 00000000:06:11.0, gq device 1) under gq leases. Within each
table the variants ran interleaved on the same device. Base = 1fa1f1e. Final = the code at cac04b8.

## Outcome per step (packet order)

| step | result | kept |
| --- | --- | --- |
| 1. skip wall-particle neighbour lists | neighbour-list stage 1.9-2.1x faster (gear, hydrostatic), 1.16x (dam break, Adami), 1.07x (1.29M particles); physics bit-identical | yes |
| 2. cell-sorted state (sorted traversal + gathered positions) | slower than step 1 in every case | no, reverted (negative result) |
| 3. replace the stored neighbour list | not attempted this round | — (residual) |

### Step 1: what changed
The solver's wall kernels (Shepard ghost velocity, Adami wall pressure) read only the fluid neighbours of a wall particle.
The rates and shift kernels read only fluid lists. So wall particles now get:
- `WallLists::FluidOnly`, fluid neighbours only, on steps where a wall kernel runs and in `wall_pressure_preview`;
- `WallLists::Skip`, no list (count 0), on every other step.

The traversal and list order are otherwise unchanged. Wall kernels sum over the same fluid entries in the same order, so the
results are bit-identical. `NeighbourSearch` defaults to `WallLists::All` (the oracle-compared full lists).
Production caller: `wcsph::Solver::from_particles` and `Solver::step`. Test: `gpu_wall_lists_fluid_only_and_skip`
(tests/gpu_neighbours.rs) compares both modes with the filtered host oracle.

### Benchmark (`final_vs_base/`, 2 repeats; `compare.py`, `comparison.json`)
Cases: gear_sump collector 19 mm to 0.12 s, in f32 with N = 50 and in f64 with N = 1. Dam break (limiter + delta + shift + Adami)
to 0.1 s. Hydrostatic tank to 0.3 s. Target case `dam_target_1m.json` (dam break at dp = 2 mm, 25 slab layers: 1 125 000 fluid +
166 650 wall particles, f64, 367 steps to 0.005 s).

| case | particles | base all-particle-steps/s | final | speed-up | neighbour list ms/step base → final |
| --- | --- | --- | --- | --- | --- |
| gear 19 mm f32 N50 | 99 318 | 6.78e7 | 9.89e7 | 1.46x | 0.825 → 0.394 |
| gear 19 mm f64 N1 | 99 318 | 1.83e7 | 2.37e7 | 1.29x | 2.44 → 1.27 |
| dam break Adami | 98 880 | 5.16e6 | 5.52e6 | 1.07x | 7.27 → 6.26 |
| hydrostatic | 31 276 | 1.22e7 | 1.50e7 | 1.23x | 1.01 → 0.533 |
| target 1.29M | 1 291 650 | 5.95e6 | 6.11e6 | 1.03x | 73.8 → 69.1 |

Both repeats agree within 1 %. Every final record (minus timing, path and memory fields) and every CSV is byte-identical to the
base record of the same repeat (`identical_record`, `identical_csv` in comparison.json). The gain is smaller where walls are
few relative to fluid, or where the wall kernels run (the Adami dam break still builds the walls' fluid lists).

### Step 2: negative result (`step2_vs_step1/`, 1 repeat; `step2_sorted_traversal_reverted.patch`)
The variant ran one thread per cell-sorted slot. The traversal read positions from a cell-sorted copy, gathered each step
(+24 B/particle). The lists were identical. Measured against step 1: neighbour list 0.398 → 0.492 ms (gear f32), 1.28 → 1.62 ms
(gear f64), 69.3 → 78.0 ms (1.29M particles); the dam break was unchanged (6.30 → 6.26 ms). Reverted. A likely cause (not
verified): every case builds its particles on a lattice in id order, so id order is already spatially coherent, and slot order
scatters the list writes. Full cell-sorted state (reordering all solver arrays) was not tried. It could pay off once a long
run has mixed the ids; no measurement shows that yet.

### Contended runs (`contended_gpu0/`, not used)
The first pass ran on gq device 0 while an unleased process held that GPU at 99 % utilisation (nvidia-smi pid 3037191). The
integration kernel, untouched by M1-014, moved 39 → 63 ms/step between variants there. Those timings are noise, and only
the identity checks in them are used.

## Run-time budget (target scale)
Basis: the `target` case above, final code, f64 (default precision), RTX 3090, 6.11e6 all-particle-steps/s =
0.211 s per step at 1.29M particles, dt = 1.362e-5 s (c0 = 50 m/s, dp = 2 mm).
- Measured: 367 steps (0.005 s simulated) in 78 s of wall time.
- Extrapolated (linear in steps, untested): 1 s simulated = 73 400 steps ≈ 4.3 h; 3 s ≈ 13 h at 1.3M particles.
- Extrapolated to 1e7 particles (untested): the same case refined has 7.7x the particles and dt ≈ 1.98x smaller (dp scales
  as N^-1/3 at a fixed aspect ratio). At the same per-particle rate that is about 15x per simulated second, roughly 66 h per
  simulated second. In addition the stored list cannot be allocated at that size (next section).
- Not measured: f32 at target scale (M1-007 showed 3–4x at 0.1M particles).
- Stage split at 1.29M (final): rates 101 ms, neighbour list 69 ms, integration ~40 ms per timed step. Note that the integration
  figure includes the load-recording steps, which the timer over-samples.

## Memory bound (scale)
Measured peak device use for the 1.29M target case: 1.31 GB (≈ 1 015 B/particle). Of that, the stored list is
max_neighbours × 4 B = 768 B/particle. `MAX_LIST_ENTRIES` = 2^29 caps the stored list at 2.8M particles for
max_neighbours = 192: `NeighbourSearch::new` returns `ListTooLarge` above that, with no silent truncation. **1e7 particles is
therefore not reachable with the stored list.** Linear extrapolation gives ≈ 10 GB at 1e7, untested. Removing the stored list
(step 3) is the path to 1e7. Step 1 does not change the allocation size.

## Gates (code at cac04b8)
- host: `cargo test --workspace`, 52 passed, 0 failed.
- gpu: `CUDA_DEVICE_ORDER=PCI_BUS_ID cargo test --workspace --features gpu`, 74 passed, 0 failed (gq lease 003b847f18,
  RTX 3090 gq device 0; an earlier pass with the step-2 code: lease 66c238d126, device 1, 74 passed).

## Residuals
- Step 3 (replace the stored list) was not attempted. It touches kernels/wcsph.cu, which M1-017 is editing in parallel, and it
  is the change that 1e7 particles needs.
- "Existing validation records reproduce" is shown as bit-identity to the base on short runs of 5 cases. The full-length
  M1-007, M1-012 and M1-016 records were not rerun.
- The budget at 1e7 and for f32 is extrapolated, not measured.
