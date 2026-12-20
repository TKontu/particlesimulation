// Fixed-radius neighbour search on a uniform grid (M0-002).
// Grid sort is done by CUB (kernels/cub_sort.cu); these kernels hash, mark cell ranges and traverse.
// Compiled with -fmad=false so the distance test is bit-identical to the host oracle:
//   neighbour  <=>  j != i  &&  ((dx*dx + dy*dy) + dz*dz) <= h*h,  dx = x[j] - x[i]  (r <= h, inclusive).
// A particle is known here by its index into the SoA position buffers; these kernels never move one. With the cell order on (M1-115) the solver
// moves them between the sort and ps_cell_bounds and renames sorted_vals (kernels/cell_order.cu).
// Optional periodic z (M1-002): period_z > 0 means z in [oz, oz + period_z) wraps, the z cell edge is
// cell_z = period_z / nz (>= cell), cell z indices wrap modulo nz (nz >= 3) and dz is the minimum
// image dz - period_z * rint(dz / period_z). period_z == 0 leaves the non-periodic path unchanged.

__device__ __forceinline__ unsigned int cell_axis(double v, double o, double cell, unsigned int n) {
    double c = floor((v - o) / cell);
    if (!(c > 0.0)) return 0;                 // also maps NaN to 0
    if (c >= (double)(n - 1)) return n - 1;   // clamp: monotone, so |cell diff| <= 1 is preserved
    return (unsigned int)c;
}

extern "C" __global__ void ps_cell_hash(const double *x, const double *y, const double *z, unsigned int n,
                                        double ox, double oy, double oz, double cell, double cell_z,
                                        unsigned int nx, unsigned int ny, unsigned int nz,
                                        unsigned int *keys, unsigned int *vals) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n) return;
    unsigned int cx = cell_axis(x[i], ox, cell, nx);
    unsigned int cy = cell_axis(y[i], oy, cell, ny);
    unsigned int cz = cell_axis(z[i], oz, cell_z, nz);
    keys[i] = cx + nx * (cy + ny * cz);
    vals[i] = i;
}

extern "C" __global__ void ps_fill_u32(unsigned int *a, unsigned int n, unsigned int v) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n) a[i] = v;
}

// cell_start must be pre-filled with 0xFFFFFFFF (empty cell).
extern "C" __global__ void ps_cell_bounds(const unsigned int *sorted_keys, unsigned int n,
                                          unsigned int *cell_start, unsigned int *cell_end) {
    unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n) return;
    unsigned int k = sorted_keys[s];
    if (s == 0 || sorted_keys[s - 1] != k) cell_start[k] = s;
    if (s == n - 1 || sorted_keys[s + 1] != k) cell_end[k] = s + 1;
}

// One traversal for both precisions (M1-007). FP64 (R = double, ps_neighbours): bit-identical to the host
// oracle. FP32 (R = float, ps_neighbours_f32): positions are cast to float before the subtraction and the
// test is ((dx*dx + dy*dy) + dz*dz) <= (float)h2. Only pairs within float rounding of r = h can differ
// (relative ~1e-7 of h); the Wendland C2 gradient vanishes cubically there, so their contribution is
// ~1e-21 of a bulk pair. Cell assignment (cell_axis, double) is shared, so candidates are the same.
// Writes up to max_nb ids per particle into list[i*max_nb ..]; counts[i] is the TRUE count, and
// max_count receives the largest true count so the host can report overflow (never silent truncation).
//
// Pooled layout (M1-014 step 3, POOLED = true): a compact list, counts[i] entries from list[offsets[i]], as in the
// count/offset lists of cuNSearch, but filled in ONE traversal: the ids are gathered in a per-thread buffer, then the
// particle claims its slots from the shared pool with an atomic bump allocation (pool_state[0], reset per build).
// Order within a particle is the stored layout's, so every sum over neighbours is bit-identical; only the place of
// each particle's block in the pool varies between builds. A claim past pool_cap stores nothing (counts[i] = 0) and
// raises pool_state[1] to the demand, which the host turns into an error.
#define PS_POOLED_MAX_NB 256  // = POOLED_MAX_NEIGHBOURS in neighbours.rs (per-thread buffer, 1 KiB)
template <typename R, bool POOLED>
__device__ __forceinline__ void neighbours_impl(const double *x, const double *y, const double *z, unsigned int n,
                                         const unsigned int *sorted_vals,
                                         const unsigned int *cell_start, const unsigned int *cell_end,
                                         double ox, double oy, double oz, double cell, double cell_z,
                                         double period_z,
                                         unsigned int nx, unsigned int ny, unsigned int nz,
                                         double h2, unsigned int max_nb,
                                         unsigned int *counts, unsigned int *list, unsigned int *max_count,
                                         unsigned int wall_from, unsigned int wall_mode,
                                         unsigned int *offsets, unsigned long long *pool_state, unsigned long long pool_cap) {
    unsigned int buf[POOLED ? PS_POOLED_MAX_NB : 1];
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n) return;
    // M1-014: ids >= wall_from are walls. wall_mode 0: full list; 1: fluid neighbours only (the only ones the
    // wall kernels read); 2: no list (count 0) when no wall kernel runs this step.
    bool wall = i >= wall_from;
    if (wall && wall_mode == 2) { counts[i] = 0; return; }
    unsigned int j_end = (wall && wall_mode == 1) ? wall_from : 0xFFFFFFFFu;
    double xi = x[i], yi = y[i], zi = z[i];
    int cx = (int)cell_axis(xi, ox, cell, nx);
    int cy = (int)cell_axis(yi, oy, cell, ny);
    int cz = (int)cell_axis(zi, oz, cell_z, nz);
    bool per = period_z > 0.0;
    const R xi_r = (R)xi, yi_r = (R)yi, zi_r = (R)zi, h2_r = (R)h2;
    unsigned int c = 0;
    for (int dz = -1; dz <= 1; ++dz) {
        int kz = cz + dz;
        if (per) kz = (kz + (int)nz) % (int)nz;
        else if (kz < 0 || kz >= (int)nz) continue;
        for (int dy = -1; dy <= 1; ++dy) {
            int ky = cy + dy;
            if (ky < 0 || ky >= (int)ny) continue;
            for (int dx = -1; dx <= 1; ++dx) {
                int kx = cx + dx;
                if (kx < 0 || kx >= (int)nx) continue;
                unsigned int key = (unsigned int)kx + nx * ((unsigned int)ky + ny * (unsigned int)kz);
                unsigned int s0 = cell_start[key];
                if (s0 == 0xFFFFFFFFu) continue;
                unsigned int s1 = cell_end[key];
                for (unsigned int s = s0; s < s1; ++s) {
                    unsigned int j = sorted_vals[s];
                    if (j == i || j >= j_end) continue;
                    R ddx = (R)x[j] - xi_r, ddy = (R)y[j] - yi_r, ddz = (R)z[j] - zi_r;
                    if (per) ddz -= (R)period_z * rint(ddz / (R)period_z);
                    R r2 = (ddx * ddx + ddy * ddy) + ddz * ddz;
                    if (r2 <= h2_r) {
                        if (c < max_nb) { if (POOLED) buf[c] = j; else list[(size_t)i * max_nb + c] = j; }
                        ++c;
                    }
                }
            }
        }
    }
    atomicMax(max_count, c);
    if (POOLED) {
        unsigned int m = c < max_nb ? c : max_nb;
        unsigned long long o = m ? atomicAdd(&pool_state[0], (unsigned long long)m) : 0ull;
        if (o + m > pool_cap) { atomicMax(&pool_state[1], o + m); counts[i] = 0; return; }
        offsets[i] = (unsigned int)o;  // pool_cap <= 2^32 - 1
        for (unsigned int k = 0; k < m; ++k) list[o + k] = buf[k];
    }
    counts[i] = c;
}

// M1-022: largest pool demand over all builds, one thread per build. pool_state[0] holds the whole demand of the build
// just done, also when it did not fit. peak[0] = largest demand, peak[1] = time of its build (bits of a double).
extern "C" __global__ void ps_pool_peak(const unsigned long long *pool_state, unsigned long long *peak, double time) {
    if (blockIdx.x || threadIdx.x || pool_state[0] <= peak[0]) return;
    peak[0] = pool_state[0];
    peak[1] = (unsigned long long)__double_as_longlong(time);
}

#define PS_NB_PARAMS const double *x, const double *y, const double *z, unsigned int n, const unsigned int *sorted_vals, \
    const unsigned int *cell_start, const unsigned int *cell_end, double ox, double oy, double oz, double cell, double cell_z, \
    double period_z, unsigned int nx, unsigned int ny, unsigned int nz, double h2, unsigned int max_nb, \
    unsigned int *counts, unsigned int *list, unsigned int *max_count, unsigned int wall_from, unsigned int wall_mode
#define PS_NB_ARGS x, y, z, n, sorted_vals, cell_start, cell_end, ox, oy, oz, cell, cell_z, period_z, nx, ny, nz, h2, max_nb, \
    counts, list, max_count, wall_from, wall_mode
extern "C" __global__ void ps_neighbours(PS_NB_PARAMS) { neighbours_impl<double, false>(PS_NB_ARGS, nullptr, nullptr, 0); }
extern "C" __global__ void ps_neighbours_f32(PS_NB_PARAMS) { neighbours_impl<float, false>(PS_NB_ARGS, nullptr, nullptr, 0); }
#define PS_POOL_PARAMS unsigned int *offsets, unsigned long long *pool_state, unsigned long long pool_cap
extern "C" __global__ void ps_neighbours_pooled(PS_NB_PARAMS, PS_POOL_PARAMS) { neighbours_impl<double, true>(PS_NB_ARGS, offsets, pool_state, pool_cap); }
extern "C" __global__ void ps_neighbours_pooled_f32(PS_NB_PARAMS, PS_POOL_PARAMS) { neighbours_impl<float, true>(PS_NB_ARGS, offsets, pool_state, pool_cap); }
