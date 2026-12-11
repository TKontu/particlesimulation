// Fixed-radius neighbour search on a uniform grid (M0-002).
// Grid sort is done by CUB (kernels/cub_sort.cu); these kernels hash, mark cell ranges and traverse.
// Compiled with -fmad=false so the distance test is bit-identical to the host oracle:
//   neighbour  <=>  j != i  &&  ((dx*dx + dy*dy) + dz*dz) <= h*h,  dx = x[j] - x[i]  (r <= h, inclusive).
// Particle identity = index into the SoA position buffers; positions are never reordered.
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

// Writes up to max_nb ids per particle into list[i*max_nb ..]; counts[i] is the TRUE count, and
// max_count receives the largest true count so the host can report overflow (never silent truncation).
extern "C" __global__ void ps_neighbours(const double *x, const double *y, const double *z, unsigned int n,
                                         const unsigned int *sorted_vals,
                                         const unsigned int *cell_start, const unsigned int *cell_end,
                                         double ox, double oy, double oz, double cell, double cell_z,
                                         double period_z,
                                         unsigned int nx, unsigned int ny, unsigned int nz,
                                         double h2, unsigned int max_nb,
                                         unsigned int *counts, unsigned int *list, unsigned int *max_count) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n) return;
    double xi = x[i], yi = y[i], zi = z[i];
    int cx = (int)cell_axis(xi, ox, cell, nx);
    int cy = (int)cell_axis(yi, oy, cell, ny);
    int cz = (int)cell_axis(zi, oz, cell_z, nz);
    bool per = period_z > 0.0;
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
                    if (j == i) continue;
                    double ddx = x[j] - xi, ddy = y[j] - yi, ddz = z[j] - zi;
                    if (per) ddz -= period_z * rint(ddz / period_z);
                    double r2 = (ddx * ddx + ddy * ddy) + ddz * ddz;
                    if (r2 <= h2) {
                        if (c < max_nb) list[(size_t)i * max_nb + c] = j;
                        ++c;
                    }
                }
            }
        }
    }
    counts[i] = c;
    atomicMax(max_count, c);
}
