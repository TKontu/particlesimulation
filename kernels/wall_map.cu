// Exact-wall map (M1-080, opt-in wcsph.exact_wall_map): what a wall without wall particles adds to the liquid, read from one grid per body. Kept apart from
// the pair loop of kernels/wcsph.cu: one launch per body after the rates kernel, adding to what that wrote. Fields, formulas and host oracles:
// crates/particlesimulation/src/wall_map.rs (WallMap::read, wall_rates, wall_load).
// Values per node, lengths in spacings: S, G (3), L, M, d. Nodes `step` apart; a grid with one node along an axis does not change along it.
// R = float: node values, interpolated fields and the terms in FP32; the place in the grid, density offsets and loads in FP64, as in wcsph.cu.
#define PS_SHARED 0xffffffffu

#define PS_MAP_PARAMS const float *map, unsigned int nx, unsigned int ny, unsigned int nz, double mx, double my, double mz, double step, double dp, \
    double r00, double r01, double r02, double r10, double r11, double r12, double r20, double r21, double r22, double ox, double oy, double oz
#define PS_MAP_ARGS map, nx, ny, nz, mx, my, mz, step, dp, r00, r01, r02, r10, r11, r12, r20, r21, r22, ox, oy, oz

template <typename R> struct WallAt { R s, gx, gy, gz, l, m, d; };

__device__ __forceinline__ void grid_place(double v, double o, double step, unsigned int n, unsigned int *i, double *f) {
    *i = 0; *f = 0.0;
    if (n == 1) return;
    double q = fmin(fmax((v - o) / step, 0.0), (double)(n - 1));
    unsigned int k = (unsigned int)q;
    if (k > n - 2) k = n - 2;
    *i = k; *f = q - (double)k;
}

// Fields at (x, y, z), G turned into the global frame: p = o + R p0, so the rest place is o + R^T (p - o).
template <typename R>
__device__ __forceinline__ WallAt<R> map_read(double x, double y, double z, PS_MAP_PARAMS) {
    const double a = x - ox, b = y - oy, c = z - oz;
    unsigned int i, j, k;
    double fx, fy, fz;
    grid_place(ox + r00 * a + r10 * b + r20 * c, mx, step, nx, &i, &fx);
    grid_place(oy + r01 * a + r11 * b + r21 * c, my, step, ny, &j, &fy);
    grid_place(oz + r02 * a + r12 * b + r22 * c, mz, step, nz, &k, &fz);
    R v[7] = {R(0), R(0), R(0), R(0), R(0), R(0), R(0)};
    for (int q = 0; q < 8; ++q) {
        const int bx = q & 1, by = (q >> 1) & 1, bz = q >> 2;
        if ((bx && nx == 1) || (by && ny == 1) || (bz && nz == 1)) continue;
        const R w = (R)((bx ? fx : 1.0 - fx) * (by ? fy : 1.0 - fy) * (bz ? fz : 1.0 - fz));
        const float *n = map + 7 * ((size_t)(i + bx) + (size_t)nx * ((size_t)(j + by) + (size_t)ny * (size_t)(k + bz)));
        for (int e = 0; e < 7; ++e) v[e] += w * (R)n[e];
    }
    const R u = (R)(1.0 / dp);
    const R gx = v[1] * u, gy = v[2] * u, gz = v[3] * u;
    WallAt<R> o;
    o.s = v[0];
    o.gx = (R)r00 * gx + (R)r01 * gy + (R)r02 * gz; o.gy = (R)r10 * gx + (R)r11 * gy + (R)r12 * gz; o.gz = (R)r20 * gx + (R)r21 * gy + (R)r22 * gz;
    o.l = v[4] * u * u; o.m = v[5] * u; o.d = v[6] * (R)dp;
    return o;
}

__device__ __forceinline__ void body_record(unsigned int i, unsigned int group, const double *f, unsigned int cap, unsigned int *count, unsigned int *key, double *load) {
    unsigned int s = atomicAdd(count, 1u);
    if (s >= cap) return;  // the host grows the list and repeats the rates (Solver::launch_rates)
    key[2 * (size_t)s] = i; key[2 * (size_t)s + 1] = group;
    for (int q = 0; q < 6; ++q) load[6 * (size_t)s + q] = f[q];
}

#define PS_WALL_RATES_PARAMS const double *x, const double *y, const double *z, const double *vx, const double *vy, const double *vz, const double *rho, \
    const unsigned int *removed, unsigned int n_fluid, PS_MAP_PARAMS, double wx, double wy, double wz, unsigned int group, \
    double mass, double rho0, double c0, double mu, int limiter, int wall_pclamp, int pfloor_on, double pfloor, int wall_vdens, const double *ksum, double floor_below, \
    int density_only, int loads, int by_body, double *ax, double *ay, double *az, double *drho, double *wall_load, \
    unsigned int *body_owner, unsigned int shared_cap, unsigned int *shared_count, unsigned int *shared_key, double *shared_load
#define PS_WALL_RATES_ARGS x, y, z, vx, vy, vz, rho, removed, n_fluid, PS_MAP_ARGS, wx, wy, wz, group, mass, rho0, c0, mu, limiter, wall_pclamp, pfloor_on, pfloor, \
    wall_vdens, ksum, floor_below, density_only, loads, by_body, ax, ay, az, drho, wall_load, body_owner, shared_cap, shared_count, shared_key, shared_load

// density_only = 1: second pass of the update order (M1-060), writes drho alone.
// by_body = 1: the per-body split of M1-018 (body_owner, shared records); the rates kernel before it has set every owner to 0.
template <typename R>
__device__ __forceinline__ void wall_map_rates_impl(PS_WALL_RATES_PARAMS) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    const WallAt<R> w = map_read<R>(x[i], y[i], z[i], PS_MAP_ARGS);
    if (!(w.l > R(0))) return;  // out of reach
    // Wall velocity at the particle, omega x (p - o).
    const double bx = x[i] - ox, by = y[i] - oy, bz = z[i] - oz;
    const R rx = (R)(vx[i] - (wy * bz - wz * by)), ry = (R)(vy[i] - (wz * bx - wx * bz)), rz = (R)(vz[i] - (wx * by - wy * bx));
    const R ri = (R)rho[i], c = (R)c0;
    const R p = c * c * (R)(rho[i] - rho0);
    const bool thin = floor_below > 0.0 && ksum[i] < floor_below;
    const R pw = (wall_pclamp || thin) && p < R(0) ? R(0) : p;
    const R into = rx * w.gx + ry * w.gy + rz * w.gz;
    drho[i] += (double)((wall_vdens ? R(1) : R(2)) * ri * into - (p - pw) / c * w.m);
    if (density_only) return;
    R a = p, b = pw;
    if (pfloor_on) { const R f = (R)pfloor; a = fmax(a, f); b = fmax(b, f); }
    if (thin) { a = fmax(a, R(0)); b = fmax(b, R(0)); }
    const R size = sqrt(w.gx * w.gx + w.gy * w.gy + w.gz * w.gz);
    const R du = size > R(0) ? R(2) * into / size : R(0);
    const R beta = limiter ? fmin(R(3) * fmax(du, R(0)) / c, R(1)) : R(1);
    const R push = -R(2) / ri * (R(0.5) * (a + b) + R(0.5) * beta * ri * c * du);
    const R k = R(4) * (R)mu / ri, ux = (R)wx, uy = (R)wy, uz = (R)wz;
    const R px = push * w.gx, py = push * w.gy, pz = push * w.gz;
    const R fx = -k * (w.l * rx - (uy * w.gz - uz * w.gy)), fy = -k * (w.l * ry - (uz * w.gx - ux * w.gz)), fz = -k * (w.l * rz - (ux * w.gy - uy * w.gx));
    ax[i] += (double)(px + fx); ay[i] += (double)(py + fy); az[i] += (double)(pz + fz);
    if (!loads) return;
    // On the body: the opposite, the push taken at the particle, the friction at the nearest point of the surface.
    const double e = size > R(0) ? (double)(w.d / size) : 0.0;
    const double X = x[i], Y = y[i], Z = z[i], sx = X + e * (double)w.gx, sy = Y + e * (double)w.gy, sz = Z + e * (double)w.gz;
    const double Px = -mass * (double)px, Py = -mass * (double)py, Pz = -mass * (double)pz, Fx = -mass * (double)fx, Fy = -mass * (double)fy, Fz = -mass * (double)fz;
    const double f[6] = {Px + Fx, Py + Fy, Pz + Fz, Y * Pz - Z * Py + sy * Fz - sz * Fy, Z * Px - X * Pz + sz * Fx - sx * Fz, X * Py - Y * Px + sx * Fy - sy * Fx};
    double *row = wall_load + (group ? (size_t)6 * n_fluid : 0) + i;
    if (by_body && group) {
        const unsigned int own = body_owner[i];
        if (own == 0) body_owner[i] = group;
        else if (own != group) {
            if (own != PS_SHARED) {  // the moving row still holds the load on that one body alone
                double g[6];
                for (int q = 0; q < 6; ++q) g[q] = row[(size_t)q * n_fluid];
                body_record(i, own, g, shared_cap, shared_count, shared_key, shared_load);
                body_owner[i] = PS_SHARED;
            }
            body_record(i, group, f, shared_cap, shared_count, shared_key, shared_load);
        }
    }
    for (int q = 0; q < 6; ++q) row[(size_t)q * n_fluid] += f[q];
}

extern "C" __global__ void ps_wall_map_rates(PS_WALL_RATES_PARAMS) { wall_map_rates_impl<double>(PS_WALL_RATES_ARGS); }
extern "C" __global__ void ps_wall_map_rates_f32(PS_WALL_RATES_PARAMS) { wall_map_rates_impl<float>(PS_WALL_RATES_ARGS); }

// S and G of all bodies at every particle, 4 rows of n_fluid, added body by body (the host clears them first): for the kernel sum, the density reset and
// the shifting.
extern "C" __global__ void ps_wall_map_sums(const double *x, const double *y, const double *z, const unsigned int *removed, unsigned int n_fluid, PS_MAP_PARAMS, double *out) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    const WallAt<double> w = map_read<double>(x[i], y[i], z[i], PS_MAP_ARGS);
    const double v[4] = {w.s, w.gx, w.gy, w.gz};
    for (int q = 0; q < 4; ++q) out[(size_t)q * n_fluid + i] += v[q];
}

// The wall's share of the kernel sum over rest, S rho0/m / sigma0, added to the liquid's own (ps_kernel_sum without wall particles). reset = 1: also the
// density reset of ps_density_reset from that sum.
extern "C" __global__ void ps_wall_map_kernel_sum(const double *wall_sums, const unsigned int *removed, unsigned int n_fluid, double weight, int reset, double rho0,
                                                  double *ksum, double *rho) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    ksum[i] += weight * wall_sums[i];
    if (reset) rho[i] = fmax(rho0, rho0 * ksum[i]);
}
