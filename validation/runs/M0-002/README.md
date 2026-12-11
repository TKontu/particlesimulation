# M0-002 run record: GPU neighbours on the tank particles

`run_record.json` was produced by the command in `cases/tank/README.md` on a clean checkout
(`code_revision` has no `-dirty` suffix), selecting GPU 1 (RTX 3090, PCI 06:11.0) with
`CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=1`.

## Upstream choice

- **Used:** CUB `cub::DeviceRadixSort::SortPairs` from the CUDA 12.8 toolkit (CCCL bundled with
  nvcc 12.8.61) for the grid sort, plus our own cell-range and 27-cell traversal kernels in `kernels/neighbours.cu`.
- **Evaluated, not used:** cuNSearch at the pinned commit 9575b429e4f51ff2b706f09ef062681247799089.
  The pinned `include/cuNSearch.h` / `include/PointSet.h` don't fit our buffers in two concrete ways:
  - **Buffer ownership and layout:** a point set is registered from a host array
    (`add_point_set(Real const* x, n)`), and the GPU positions live in a library-owned interleaved
    `3*n` buffer (`PointSet::device_points()`). Our positions are cudarc-owned SoA f64 buffers
    (`DeviceParticles {x, y, z}`), so every search would first need a device-side repack into
    cuNSearch's buffer, and buffer lifetimes would be split between two owners.
  - **List memory:** cuNSearch also owns the neighbour-list memory (CSR, `device_neighbor_list`).
    Its size is not bounded by the caller, and the lists must be fetched again after each search.
    The assignment needs an explicit bound with overflow reported as an error.
  - **Stream ordering:** this was not a blocker, since cuNSearch runs on the default stream, as we do.
  - **Build:** cuNSearch needs a CMake C++ build linked into the Rust host. CUB needs one small
    `nvcc -lib` wrapper (`kernels/cub_sort.cu`).

## Conventions

- Neighbour of i: `j != i && ((dx*dx + dy*dy) + dz*dz) <= h*h`, dx = x[j] - x[i], f64, no FMA
  (`-fmad=false`), i.e. r <= h inclusive. The host oracle evaluates the same expression.
- Stable identity is the index in the fill order. Only an index array is sorted.
- Memory bound: `max_neighbours` slots per particle. The kernel records the true maximum count and
  `update` returns `Overflow` if any particle exceeds it.
