// Exact-wall map (M1-080, opt-in wcsph.exact_wall_map): what a wall without wall particles adds to the liquid, read from one grid per body. Kept apart from
// the pair loop of kernels/wcsph.cu: one launch per body after the rates kernel, adding to what that wrote. Fields, formulas and host oracles:
// crates/particlesimulation/src/wall_map.rs (WallMap::read, wall_rates, wall_load, WallMap::distance, guard).
// Values per node, lengths in spacings: S, G (3), L, M, d, T (xx, xy, xz, yy, yz, zz; M1-087), S_lat (M1-103). Nodes `step` apart; a grid with one node along an axis does not change along it.
// R = float: node values, interpolated fields and the terms in FP32; the place in the grid, density offsets and loads in FP64, as in wcsph.cu.
// Compiled twice (build.rs): as it stands for maps in single precision, and with PS_MAP_HALF for maps of IEEE half floats (M1-115 step 4, opt-in
// wcsph.wall_map_half, wall_map/half.rs). A half float is turned into single precision where it is read, exactly; everything after that is the same.
#ifdef PS_MAP_HALF
#include <cuda_fp16.h>
typedef __half map_value;
#define PS_MAP_NUMBER(v) __half2float(v)
#else
typedef float map_value;
#define PS_MAP_NUMBER(v) (v)
#endif
#define PS_SHARED 0xffffffffu
#define PS_MAP_FIELDS 14

#define PS_MAP_PARAMS const map_value *map, unsigned int nx, unsigned int ny, unsigned int nz, double mx, double my, double mz, double step, double dp, \
    double r00, double r01, double r02, double r10, double r11, double r12, double r20, double r21, double r22, double ox, double oy, double oz
#define PS_MAP_ARGS map, nx, ny, nz, mx, my, mz, step, dp, r00, r01, r02, r10, r11, r12, r20, r21, r22, ox, oy, oz

// T in the rest frame; tensor_times turns it. s_lat (M1-103) is populated when N == 14.
template <typename R> struct WallAt { R s, gx, gy, gz, l, m, d, t[6], s_lat; };

__device__ __forceinline__ void grid_place(double v, double o, double step, unsigned int n, unsigned int *i, double *f) {
    *i = 0; *f = 0.0;
    if (n == 1) return;
    double q = fmin(fmax((v - o) / step, 0.0), (double)(n - 1));
    unsigned int k = (unsigned int)q;
    if (k > n - 2) k = n - 2;
    *i = k; *f = q - (double)k;
}

// Distance to the wall in the rest frame without slope (in spacings), used by direct GPU S_lat (M1-107).
__device__ __forceinline__ double map_distance_only(double a, double b, double c, const map_value *map, unsigned int nx, unsigned int ny, unsigned int nz, double mx, double my, double mz,
                                                    double step) {
    unsigned int i, j, k;
    double fx, fy, fz, d = 0.0;
    grid_place(a, mx, step, nx, &i, &fx);
    grid_place(b, my, step, ny, &j, &fy);
    grid_place(c, mz, step, nz, &k, &fz);
    for (int q = 0; q < 8; ++q) {
        const int bx = q & 1, by = (q >> 1) & 1, bz = q >> 2;
        if ((bx && nx == 1) || (by && ny == 1) || (bz && nz == 1)) continue;
        const double wx = bx ? fx : 1.0 - fx, wy = by ? fy : 1.0 - fy, wz = bz ? fz : 1.0 - fz;
        const double v = PS_MAP_NUMBER(map[PS_MAP_FIELDS * ((size_t)(i + bx) + (size_t)nx * ((size_t)(j + by) + (size_t)ny * (size_t)(k + bz))) + 6]);
        d += wx * wy * wz * v;
    }
    return d;
}

// Distance to the wall and its slope in the cell of a place (a, b, c) of the rest frame, both without units.
__device__ __forceinline__ double map_distance(double a, double b, double c, const map_value *map, unsigned int nx, unsigned int ny, unsigned int nz, double mx, double my, double mz,
                                               double step, double dp, double *sx, double *sy, double *sz) {
    unsigned int i, j, k;
    double fx, fy, fz, d = 0.0;
    grid_place(a, mx, step, nx, &i, &fx);
    grid_place(b, my, step, ny, &j, &fy);
    grid_place(c, mz, step, nz, &k, &fz);
    *sx = *sy = *sz = 0.0;
    for (int q = 0; q < 8; ++q) {
        const int bx = q & 1, by = (q >> 1) & 1, bz = q >> 2;
        if ((bx && nx == 1) || (by && ny == 1) || (bz && nz == 1)) continue;
        const double wx = bx ? fx : 1.0 - fx, wy = by ? fy : 1.0 - fy, wz = bz ? fz : 1.0 - fz;
        const double v = PS_MAP_NUMBER(map[PS_MAP_FIELDS * ((size_t)(i + bx) + (size_t)nx * ((size_t)(j + by) + (size_t)ny * (size_t)(k + bz))) + 6]);
        d += wx * wy * wz * v;
        if (nx > 1) *sx += (bx ? v : -v) * wy * wz;
        if (ny > 1) *sy += (by ? v : -v) * wz * wx;
        if (nz > 1) *sz += (bz ? v : -v) * wx * wy;
    }
    const double u = dp / step;
    *sx *= u; *sy *= u; *sz *= u;
    return d;
}

// Fields at (x, y, z), G turned into the global frame: p = o + R p0, so the rest place is o + R^T (p - o).
// N: how many numbers of a node are read, 7 (without T) or all.
template <typename R, int N>
__device__ __forceinline__ WallAt<R> map_read(double x, double y, double z, PS_MAP_PARAMS) {
    const double a = x - ox, b = y - oy, c = z - oz;
    unsigned int i, j, k;
    double fx, fy, fz;
    grid_place(ox + r00 * a + r10 * b + r20 * c, mx, step, nx, &i, &fx);
    grid_place(oy + r01 * a + r11 * b + r21 * c, my, step, ny, &j, &fy);
    grid_place(oz + r02 * a + r12 * b + r22 * c, mz, step, nz, &k, &fz);
    R v[N];
    for (int e = 0; e < N; ++e) v[e] = R(0);
    for (int q = 0; q < 8; ++q) {
        const int bx = q & 1, by = (q >> 1) & 1, bz = q >> 2;
        if ((bx && nx == 1) || (by && ny == 1) || (bz && nz == 1)) continue;
        const R w = (R)((bx ? fx : 1.0 - fx) * (by ? fy : 1.0 - fy) * (bz ? fz : 1.0 - fz));
        const map_value *n = map + PS_MAP_FIELDS * ((size_t)(i + bx) + (size_t)nx * ((size_t)(j + by) + (size_t)ny * (size_t)(k + bz)));
        for (int e = 0; e < N; ++e) v[e] += w * (R)PS_MAP_NUMBER(n[e]);
    }
    const R u = (R)(1.0 / dp);
    const R gx = v[1] * u, gy = v[2] * u, gz = v[3] * u;
    WallAt<R> o;
    o.s = v[0];
    o.gx = (R)r00 * gx + (R)r01 * gy + (R)r02 * gz; o.gy = (R)r10 * gx + (R)r11 * gy + (R)r12 * gz; o.gz = (R)r20 * gx + (R)r21 * gy + (R)r22 * gz;
    o.l = v[4] * u * u; o.m = v[5] * u; o.d = v[6] * (R)dp;
    const int t_end = N < 13 ? N : 13;
    for (int e = 7; e < t_end; ++e) o.t[e - 7] = v[e];
    if (N > 13) o.s_lat = v[13];
    return o;
}

// T b with b and the result in the global frame: R T R^T b.
template <typename R>
__device__ __forceinline__ void tensor_times(const R *t, R bx, R by, R bz, double r00, double r01, double r02, double r10, double r11, double r12, double r20, double r21, double r22, R *cx, R *cy, R *cz) {
    const R a = (R)r00 * bx + (R)r10 * by + (R)r20 * bz, b = (R)r01 * bx + (R)r11 * by + (R)r21 * bz, c = (R)r02 * bx + (R)r12 * by + (R)r22 * bz;
    const R p = t[0] * a + t[1] * b + t[2] * c, q = t[1] * a + t[3] * b + t[4] * c, s = t[2] * a + t[4] * b + t[5] * c;
    *cx = (R)r00 * p + (R)r01 * q + (R)r02 * s; *cy = (R)r10 * p + (R)r11 * q + (R)r12 * s; *cz = (R)r20 * p + (R)r21 * q + (R)r22 * s;
}

// K of the central viscosity form (M1-118, opt-in wcsph.viscosity_form monaghan_central) at a place: the integral of |W'|/r e e over the wall (xx, xy, xz, yy, yz, zz) in
// the rest frame, from a table of its own in single precision with the nodes of the map. Its trace is L.
#define PS_CENTRAL_FIELDS 6
template <typename R>
__device__ __forceinline__ void central_read(const float *central, double x, double y, double z, PS_MAP_PARAMS, R *t) {
    const double a = x - ox, b = y - oy, c = z - oz;
    unsigned int i, j, k;
    double fx, fy, fz;
    grid_place(ox + r00 * a + r10 * b + r20 * c, mx, step, nx, &i, &fx);
    grid_place(oy + r01 * a + r11 * b + r21 * c, my, step, ny, &j, &fy);
    grid_place(oz + r02 * a + r12 * b + r22 * c, mz, step, nz, &k, &fz);
    for (int e = 0; e < PS_CENTRAL_FIELDS; ++e) t[e] = R(0);
    for (int q = 0; q < 8; ++q) {
        const int bx = q & 1, by = (q >> 1) & 1, bz = q >> 2;
        if ((bx && nx == 1) || (by && ny == 1) || (bz && nz == 1)) continue;
        const R w = (R)((bx ? fx : 1.0 - fx) * (by ? fy : 1.0 - fy) * (bz ? fz : 1.0 - fz));
        const float *n = central + PS_CENTRAL_FIELDS * ((size_t)(i + bx) + (size_t)nx * ((size_t)(j + by) + (size_t)ny * (size_t)(k + bz)));
        for (int e = 0; e < PS_CENTRAL_FIELDS; ++e) t[e] += w * (R)n[e];
    }
    const R u = (R)(1.0 / dp);
    for (int e = 0; e < PS_CENTRAL_FIELDS; ++e) t[e] *= u * u;
}

// The reach test (M1-115, opt-in wcsph.wall_map_reach_test; rule and proof: crates/particlesimulation/src/wall_map/reach.rs). One byte per block of 2^bshift
// cells along each axis, the first and the last cell apart, says what the nodes of these cells hold. A kernel asks for its own bit at the place it would
// read; without the bit its result is the same as if it had not run, so it ends before it reads the map. The kernels with _reach differ from those without
// by this test alone.
// The place is computed with the expressions of map_read and of the kernels that call map_distance, so both find the same cell.
#define PS_REACH_FIELDS 1u  // some node has L > 0, or S or G other than 0
#define PS_REACH_SLOPE 2u   // the distance is not the same at all nodes
#define PS_REACH_BEHIND 4u  // some node has a distance below 0
#define PS_REACH_PARAMS const unsigned char *reach_bits, unsigned int bnx, unsigned int bny, unsigned int bnz, unsigned int bshift
#define PS_REACH_ARGS reach_bits, bnx, bny, bnz, bshift

// Block of cell i along an axis of n nodes and bn blocks (`block` in reach.rs).
__device__ __forceinline__ size_t reach_block(unsigned int i, unsigned int n, unsigned int bn, unsigned int bshift) {
    return i == 0u ? 0u : i + 2u >= n ? bn - 1u : 1u + ((i - 1u) >> bshift);
}

__device__ __forceinline__ bool nothing_to_read(const double *x, const double *y, const double *z, const unsigned int *removed, unsigned int n_fluid, PS_MAP_PARAMS, PS_REACH_PARAMS, unsigned int bit) {
    const unsigned int p = blockIdx.x * blockDim.x + threadIdx.x;
    if (p >= n_fluid || removed[p]) return true;
    const double a = x[p] - ox, b = y[p] - oy, c = z[p] - oz;
    unsigned int i, j, k;
    double fx, fy, fz;
    grid_place(ox + r00 * a + r10 * b + r20 * c, mx, step, nx, &i, &fx);
    grid_place(oy + r01 * a + r11 * b + r21 * c, my, step, ny, &j, &fy);
    grid_place(oz + r02 * a + r12 * b + r22 * c, mz, step, nz, &k, &fz);
    return !(reach_bits[reach_block(i, nx, bnx, bshift) + (size_t)bnx * (reach_block(j, ny, bny, bshift) + (size_t)bny * reach_block(k, nz, bnz, bshift))] & bit);
}

__device__ __forceinline__ void body_record(unsigned int i, unsigned int group, const double *f, unsigned int cap, unsigned int *count, unsigned int *key, double *load) {
    unsigned int s = atomicAdd(count, 1u);
    if (s >= cap) return;  // the host grows the list and repeats the rates (Solver::launch_rates)
    key[2 * (size_t)s] = i; key[2 * (size_t)s + 1] = group;
    for (int q = 0; q < 6; ++q) load[6 * (size_t)s + q] = f[q];
}

#define PS_WALL_RATES_PARAMS const double *x, const double *y, const double *z, const double *vx, const double *vy, const double *vz, const double *rho, \
    const unsigned int *removed, unsigned int n_fluid, PS_MAP_PARAMS, double wx, double wy, double wz, unsigned int group, \
    double gx, double gy, double gz, double alx, double aly, double alz, double reach, double mass, double rho0, double c0, double mu, int limiter, int wall_inward_damping, int corner_exact_normal, int wall_pclamp, int pfloor_on, double pfloor, int wall_vdens, const double *ksum, double floor_below, \
    int density_only, int loads, int by_body, double *ax, double *ay, double *az, double *drho, double *wall_load, \
    unsigned int *body_owner, unsigned int shared_cap, unsigned int *shared_count, unsigned int *shared_key, double *shared_load
#define PS_WALL_RATES_ARGS x, y, z, vx, vy, vz, rho, removed, n_fluid, PS_MAP_ARGS, wx, wy, wz, group, gx, gy, gz, alx, aly, alz, reach, mass, rho0, c0, mu, limiter, wall_inward_damping, corner_exact_normal, wall_pclamp, pfloor_on, pfloor, \
    wall_vdens, ksum, floor_below, density_only, loads, by_body, ax, ay, az, drho, wall_load, body_owner, shared_cap, shared_count, shared_key, shared_load

// density_only = 1: second pass of the update order (M1-060), writes drho alone.
// by_body = 1: the per-body split of M1-018 (body_owner, shared records); the rates kernel before it has set every owner to 0.
// CENTRAL (M1-118): friction -(20 mu/rho) K (u - v_w) from the table `central`, its moment taken at the particle; all else is the same. Without it `central` is not read.
template <typename R, bool CENTRAL = false>
__device__ __forceinline__ void wall_map_rates_impl(PS_WALL_RATES_PARAMS, const float *central = nullptr) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    const WallAt<R> w = map_read<R, 13>(x[i], y[i], z[i], PS_MAP_ARGS);
    if (!(w.l > R(0))) return;  // out of reach
    // Wall velocity at the particle, omega x (p - o).
    const double bx = x[i] - ox, by = y[i] - oy, bz = z[i] - oz;
    const R rx = (R)(vx[i] - (wy * bz - wz * by)), ry = (R)(vy[i] - (wz * bx - wx * bz)), rz = (R)(vz[i] - (wx * by - wy * bx));
    const R ri = (R)rho[i], c = (R)c0;
    const R p = c * c * (R)(rho[i] - rho0);
    const bool thin = floor_below > 0.0 && ksum[i] < floor_below;
    // Weight of the liquid beside the wall: T (g - a_w), a_w = alpha x (p - o) + w x (w x (p - o)); pm = mean wall pressure along G.
    const double vwx = wy * bz - wz * by, vwy = wz * bx - wx * bz, vwz = wx * by - wy * bx;
    const R bgx = (R)(gx - (aly * bz - alz * by + wy * vwz - wz * vwy)), bgy = (R)(gy - (alz * bx - alx * bz + wz * vwx - wx * vwz)), bgz = (R)(gz - (alx * by - aly * bx + wx * vwy - wy * vwx));
    R cx, cy, cz;
    tensor_times<R>(w.t, bgx, bgy, bgz, r00, r01, r02, r10, r11, r12, r20, r21, r22, &cx, &cy, &cz);
    const R size2 = w.gx * w.gx + w.gy * w.gy + w.gz * w.gz, size = sqrt(size2);
    const R most = sqrt(bgx * bgx + bgy * bgy + bgz * bgz) * (R)reach;
    const R pm = p + (size > R(0) ? ri * fmin(fmax((w.gx * cx + w.gy * cy + w.gz * cz) / size2, -most), most) : R(0));
    const R pw = (wall_pclamp || thin) && pm < R(0) ? R(0) : pm;
    const R into = rx * w.gx + ry * w.gy + rz * w.gz;
    drho[i] += (double)((wall_vdens ? R(1) : R(2)) * ri * into - (pm - pw) / c * w.m);
    if (density_only) return;
    R a = p, b = pw;
    if (pfloor_on) { const R f = (R)pfloor; a = fmax(a, f); b = fmax(b, f); }
    if (thin) { a = fmax(a, R(0)); b = fmax(b, R(0)); }
    const R on = b > pm ? R(0) : R(1);  // a floored wall has one pressure and no weight along it
    if (on != R(0)) b = p;
    const R du = size > R(0) ? R(2) * into / size : R(0);
    const R beta = limiter
        ? (wall_inward_damping ? (du > R(0) ? R(1) : R(0)) : fmin(R(3) * fmax(du, R(0)) / c, R(1)))
        : R(1);
    const R push = -(a + b + beta * ri * c * du) / ri;
    const R k = R(4) * (R)mu / ri, ux = (R)wx, uy = (R)wy, uz = (R)wz;
    R pgx = w.gx, pgy = w.gy, pgz = w.gz;
    if (corner_exact_normal && size > R(0) && push < R(0)) {
        const double a0 = ox + r00 * bx + r10 * by + r20 * bz;
        const double b0 = oy + r01 * bx + r11 * by + r21 * bz;
        const double c0_r = oz + r02 * bx + r12 * by + r22 * bz;
        double dgx, dgy, dgz;
        map_distance(a0, b0, c0_r, map, nx, ny, nz, mx, my, mz, step, dp, &dgx, &dgy, &dgz);
        const double gnorm = sqrt(dgx * dgx + dgy * dgy + dgz * dgz);
        if (gnorm > 1e-12) {
            const double inv_g = 1.0 / gnorm;
            const R nx_e = (R)((r00 * dgx + r01 * dgy + r02 * dgz) * inv_g);
            const R ny_e = (R)((r10 * dgx + r11 * dgy + r12 * dgz) * inv_g);
            const R nz_e = (R)((r20 * dgx + r21 * dgy + r22 * dgz) * inv_g);
            const R cos_theta = -(w.gx * nx_e + w.gy * ny_e + w.gz * nz_e) / size;
            if (cos_theta < R(0.98)) {
                const R inv_cos = R(1) / fmax(cos_theta, R(0.5));
                const R scale = -size * inv_cos;
                pgx = scale * nx_e;
                pgy = scale * ny_e;
                pgz = scale * nz_e;
            }
        }
    }
    const R px = push * pgx - on * cx, py = push * pgy - on * cy, pz = push * pgz - on * cz;
    R fx, fy, fz;
    if (CENTRAL) {
        R t[PS_CENTRAL_FIELDS], qx, qy, qz;
        central_read<R>(central, x[i], y[i], z[i], PS_MAP_ARGS, t);
        tensor_times<R>(t, rx, ry, rz, r00, r01, r02, r10, r11, r12, r20, r21, r22, &qx, &qy, &qz);
        const R k5 = R(5) * k;
        fx = -k5 * qx; fy = -k5 * qy; fz = -k5 * qz;
    } else {
        fx = -k * (w.l * rx - (uy * w.gz - uz * w.gy)); fy = -k * (w.l * ry - (uz * w.gx - ux * w.gz)); fz = -k * (w.l * rz - (ux * w.gy - uy * w.gx));
    }
    ax[i] += (double)(px + fx); ay[i] += (double)(py + fy); az[i] += (double)(pz + fz);
    if (!loads) return;
    // On the body: the opposite, the push taken at the particle, the friction at the nearest point of the surface (CENTRAL: at the particle, its forces point along
    // lines through it).
    const double e = !CENTRAL && size > R(0) ? (double)(w.d / size) : 0.0;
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
extern "C" __global__ void ps_wall_map_rates_reach(PS_WALL_RATES_PARAMS, PS_REACH_PARAMS) {
    if (nothing_to_read(x, y, z, removed, n_fluid, PS_MAP_ARGS, PS_REACH_ARGS, PS_REACH_FIELDS)) return;
    wall_map_rates_impl<double>(PS_WALL_RATES_ARGS);
}
extern "C" __global__ void ps_wall_map_rates_f32_reach(PS_WALL_RATES_PARAMS, PS_REACH_PARAMS) {
    if (nothing_to_read(x, y, z, removed, n_fluid, PS_MAP_ARGS, PS_REACH_ARGS, PS_REACH_FIELDS)) return;
    wall_map_rates_impl<float>(PS_WALL_RATES_ARGS);
}

// The rates with the central viscosity form (M1-118). The reach test serves them as it stands: they too end on !(w.l > 0) before they read K.
extern "C" __global__ void ps_wall_map_rates_central(PS_WALL_RATES_PARAMS, const float *central) { wall_map_rates_impl<double, true>(PS_WALL_RATES_ARGS, central); }
extern "C" __global__ void ps_wall_map_rates_central_f32(PS_WALL_RATES_PARAMS, const float *central) { wall_map_rates_impl<float, true>(PS_WALL_RATES_ARGS, central); }
extern "C" __global__ void ps_wall_map_rates_central_reach(PS_WALL_RATES_PARAMS, const float *central, PS_REACH_PARAMS) {
    if (nothing_to_read(x, y, z, removed, n_fluid, PS_MAP_ARGS, PS_REACH_ARGS, PS_REACH_FIELDS)) return;
    wall_map_rates_impl<double, true>(PS_WALL_RATES_ARGS, central);
}
extern "C" __global__ void ps_wall_map_rates_central_f32_reach(PS_WALL_RATES_PARAMS, const float *central, PS_REACH_PARAMS) {
    if (nothing_to_read(x, y, z, removed, n_fluid, PS_MAP_ARGS, PS_REACH_ARGS, PS_REACH_FIELDS)) return;
    wall_map_rates_impl<float, true>(PS_WALL_RATES_ARGS, central);
}

// S (or direct GPU wall-fixed S_lat when use_lat != 0, M1-103/M1-107/M1-108) and G of all bodies at every particle, 4 rows of n_fluid, added body by body (the host clears them first):
// for the kernel sum, the density reset and the shifting.
// shape_kind: 0 = Box/Outside (3D wall-fixed Cartesian lattice, M1-107), 1 = Cylinder, 2 = OutsideCylinder (rotationally invariant local cylindrical lattice, M1-108).
#define PS_WALL_SUMS_PARAMS const double *x, const double *y, const double *z, const unsigned int *removed, unsigned int n_fluid, PS_MAP_PARAMS, int use_lat, \
    double anc_x, double anc_y, double anc_z, double h, double alpha, \
    int shape_kind, double cyl_cx, double cyl_cy, double cyl_cz, double cyl_r, double cyl_hl, double *out
#define PS_WALL_SUMS_ARGS x, y, z, removed, n_fluid, PS_MAP_ARGS, use_lat, anc_x, anc_y, anc_z, h, alpha, shape_kind, cyl_cx, cyl_cy, cyl_cz, cyl_r, cyl_hl, out
__device__ __forceinline__ void wall_map_sums_impl(PS_WALL_SUMS_PARAMS) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    const WallAt<double> w = map_read<double, 7>(x[i], y[i], z[i], PS_MAP_ARGS);
    if (!use_lat) {
        const double v[4] = {w.s, w.gx, w.gy, w.gz};
        for (int q = 0; q < 4; ++q) out[(size_t)q * n_fluid + i] += v[q];
        return;
    }
    double s_lat = 0.0;
    const double reach = 2.0 * h;
    if (w.l > 0.0) {
        const double px = x[i] - ox, py = y[i] - oy, pz = z[i] - oz;
        const double a0 = ox + r00 * px + r10 * py + r20 * pz;
        const double b0 = oy + r01 * px + r11 * py + r21 * pz;
        const double c0 = oz + r02 * px + r12 * py + r22 * pz;
        if (shape_kind == 0) {
            const double d_p = map_distance_only(a0, b0, c0, map, nx, ny, nz, mx, my, mz, step);
            if (d_p * dp < reach) {
                const long long x0 = (long long)floor((a0 - anc_x - reach) / dp - 0.5);
                const long long x1 = (long long)ceil((a0 - anc_x + reach) / dp - 0.5);
                const long long y0 = (long long)floor((b0 - anc_y - reach) / dp - 0.5);
                const long long y1 = (long long)ceil((b0 - anc_y + reach) / dp - 0.5);
                const long long z0 = (long long)floor((c0 - anc_z - reach) / dp - 0.5);
                const long long z1 = (long long)ceil((c0 - anc_z + reach) / dp - 0.5);
                const double reach2 = reach * reach;
                double sum = 0.0;
                for (long long ix = x0; ix <= x1; ++ix) {
                    const double qx = anc_x + ((double)ix + 0.5) * dp;
                    const double dx = a0 - qx;
                    const double dx2 = dx * dx;
                    if (dx2 >= reach2) continue;
                    for (long long iy = y0; iy <= y1; ++iy) {
                        const double qy = anc_y + ((double)iy + 0.5) * dp;
                        const double dy = b0 - qy;
                        const double dxy2 = dx2 + dy * dy;
                        if (dxy2 >= reach2) continue;
                        for (long long iz = z0; iz <= z1; ++iz) {
                            const double qz = anc_z + ((double)iz + 0.5) * dp;
                            const double dz = c0 - qz;
                            const double r2 = dxy2 + dz * dz;
                            if (r2 >= reach2) continue;
                            if (map_distance_only(qx, qy, qz, map, nx, ny, nz, mx, my, mz, step) < 0.0) {
                                const double q = sqrt(r2) / h;
                                const double t = 1.0 - 0.5 * q;
                                sum += alpha * t * t * t * t * (2.0 * q + 1.0);
                            }
                        }
                    }
                }
                s_lat = dp * dp * dp * sum;
            }
        } else {
            const double r_p = hypot(a0 - cyl_cx, b0 - cyl_cy);
            const double z_p = c0;
            double d_analytic;
            if (shape_kind == 1) {
                const double dr = r_p - cyl_r;
                if (cyl_hl >= 0.0) {
                    const double dz = fabs(z_p - cyl_cz) - cyl_hl;
                    d_analytic = hypot(fmax(dr, 0.0), fmax(dz, 0.0)) + fmin(fmax(dr, dz), 0.0);
                } else {
                    d_analytic = dr;
                }
            } else {
                d_analytic = cyl_r - r_p;
            }
            if (d_analytic < reach) {
                const long long x0 = (long long)floor((r_p - cyl_r - reach) / dp - 0.5);
                const long long x1 = (long long)ceil((r_p - cyl_r + reach) / dp - 0.5);
                const long long my_l = (long long)ceil(reach / dp);
                const long long z0 = (long long)floor((z_p - anc_z - reach) / dp - 0.5);
                const long long z1 = (long long)ceil((z_p - anc_z + reach) / dp - 0.5);
                const double reach2 = reach * reach;
                const double cyl_r2 = cyl_r * cyl_r;
                double sum = 0.0;
                for (long long ix = x0; ix <= x1; ++ix) {
                    const double qx = cyl_r + ((double)ix + 0.5) * dp;
                    const double dx = r_p - qx;
                    const double dx2 = dx * dx;
                    if (dx2 >= reach2) continue;
                    const double qx2 = qx * qx;
                    for (long long iy = -my_l; iy <= my_l; ++iy) {
                        const double qy = (double)iy * dp;
                        const double dxy2 = dx2 + qy * qy;
                        if (dxy2 >= reach2) continue;
                        const double rq2 = qx2 + qy * qy;
                        if (shape_kind == 1 ? !(rq2 < cyl_r2) : !(rq2 > cyl_r2)) continue;
                        for (long long iz = z0; iz <= z1; ++iz) {
                            const double qz = anc_z + ((double)iz + 0.5) * dp;
                            if (shape_kind == 1 && cyl_hl >= 0.0 && !(fabs(qz - cyl_cz) < cyl_hl)) continue;
                            const double dz = z_p - qz;
                            const double r2 = dxy2 + dz * dz;
                            if (r2 >= reach2) continue;
                            const double q = sqrt(r2) / h;
                            const double t = 1.0 - 0.5 * q;
                            sum += alpha * t * t * t * t * (2.0 * q + 1.0);
                        }
                    }
                }
                s_lat = dp * dp * dp * sum;
            }
        }
    }
    const double v[4] = {s_lat, w.gx, w.gy, w.gz};
    for (int q = 0; q < 4; ++q) out[(size_t)q * n_fluid + i] += v[q];
}
extern "C" __global__ void ps_wall_map_sums(PS_WALL_SUMS_PARAMS) { wall_map_sums_impl(PS_WALL_SUMS_ARGS); }
extern "C" __global__ void ps_wall_map_sums_reach(PS_WALL_SUMS_PARAMS, PS_REACH_PARAMS) {
    if (nothing_to_read(x, y, z, removed, n_fluid, PS_MAP_ARGS, PS_REACH_ARGS, PS_REACH_FIELDS)) return;
    wall_map_sums_impl(PS_WALL_SUMS_ARGS);
}

// G (3) and global-frame R T R^T (6: xx, xy, xz, yy, yz, zz) of all bodies at every particle, 9 rows of n_fluid,
// added body by body (the host clears them first): wall part of Marrone free-surface detection with exact_wall_map (M1-096).
#define PS_WALL_SURFACE_PARAMS const double *x, const double *y, const double *z, const unsigned int *removed, unsigned int n_fluid, PS_MAP_PARAMS, double *out
#define PS_WALL_SURFACE_ARGS x, y, z, removed, n_fluid, PS_MAP_ARGS, out
__device__ __forceinline__ void wall_map_surface_sums_impl(PS_WALL_SURFACE_PARAMS) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    const WallAt<double> w = map_read<double, 13>(x[i], y[i], z[i], PS_MAP_ARGS);
    if (!(w.l > 0.0)) return;
    out[(size_t)0 * n_fluid + i] += w.gx;
    out[(size_t)1 * n_fluid + i] += w.gy;
    out[(size_t)2 * n_fluid + i] += w.gz;
    const double R[3][3] = {{r00, r01, r02}, {r10, r11, r12}, {r20, r21, r22}};
    const double T[3][3] = {{w.t[0], w.t[1], w.t[2]}, {w.t[1], w.t[3], w.t[4]}, {w.t[2], w.t[4], w.t[5]}};
    double RT[3][3];
    for (int a = 0; a < 3; ++a)
        for (int b = 0; b < 3; ++b)
            RT[a][b] = R[a][0] * T[0][b] + R[a][1] * T[1][b] + R[a][2] * T[2][b];
    const int idx[6][2] = {{0, 0}, {0, 1}, {0, 2}, {1, 1}, {1, 2}, {2, 2}};
    for (int q = 0; q < 6; ++q) {
        const int a = idx[q][0], b = idx[q][1];
        out[(size_t)(3 + q) * n_fluid + i] += RT[a][0] * R[b][0] + RT[a][1] * R[b][1] + RT[a][2] * R[b][2];
    }
}
extern "C" __global__ void ps_wall_map_surface_sums(PS_WALL_SURFACE_PARAMS) { wall_map_surface_sums_impl(PS_WALL_SURFACE_ARGS); }
extern "C" __global__ void ps_wall_map_surface_sums_reach(PS_WALL_SURFACE_PARAMS, PS_REACH_PARAMS) {
    if (nothing_to_read(x, y, z, removed, n_fluid, PS_MAP_ARGS, PS_REACH_ARGS, PS_REACH_FIELDS)) return;
    wall_map_surface_sums_impl(PS_WALL_SURFACE_ARGS);
}

// The wall's share of the kernel sum over rest, S rho0/m / sigma0, added to the liquid's own (ps_kernel_sum without wall particles). reset = 1: also the
// density reset of ps_density_reset from that sum (with opt-in relaxation beta in (0, 1], M1-108).
extern "C" __global__ void ps_wall_map_kernel_sum(const double *wall_sums, const unsigned int *removed, unsigned int n_fluid, double weight, int reset, double rho0,
                                                  double relaxation, double *ksum, double *rho) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    ksum[i] += weight * wall_sums[i];
    if (reset) {
        const double target = fmax(rho0, rho0 * ksum[i]);
        rho[i] = (relaxation == 1.0) ? target : ((1.0 - relaxation) * rho[i] + relaxation * target);
    }
}

// The guard (M1-087, opt-in wcsph.wall_map_guard; rule: wall_map.rs `guard`): after the step, liquid behind the surface of this body goes back onto it and
// loses the part of its velocity relative to the wall that points into it. Pose and turning speed are those of the end of the step.
// totals: 9 per wall group since the start: uses, impulse on the body (3), its moment about the global origin (3), energy given to the liquid, way moved.
// now (6 per group): force and moment of this step, for the body's load. touched: uses per particle.
#define PS_GUARD_MARGIN 1e-5
#define PS_WALL_GUARD_PARAMS double *x, double *y, double *z, double *vx, double *vy, double *vz, const unsigned int *removed, unsigned int n_fluid, PS_MAP_PARAMS, \
    double wx, double wy, double wz, unsigned int group, double mass, double dt, double *totals, double *now, unsigned int *touched
#define PS_WALL_GUARD_ARGS x, y, z, vx, vy, vz, removed, n_fluid, PS_MAP_ARGS, wx, wy, wz, group, mass, dt, totals, now, touched
__device__ __forceinline__ void wall_map_guard_impl(PS_WALL_GUARD_PARAMS) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    const double px = x[i] - ox, py = y[i] - oy, pz = z[i] - oz;
    const double a0 = ox + r00 * px + r10 * py + r20 * pz, b0 = oy + r01 * px + r11 * py + r21 * pz, c0 = oz + r02 * px + r12 * py + r22 * pz;
    double a = a0, b = b0, c = c0;
    for (int t = 0; t < 4; ++t) {
        double sx, sy, sz;
        const double d = map_distance(a, b, c, map, nx, ny, nz, mx, my, mz, step, dp, &sx, &sy, &sz);
        const double size = sqrt(sx * sx + sy * sy + sz * sz);
        if (!(d < 0.0) || size < 1e-6) break;
        const double go = (PS_GUARD_MARGIN - d) * dp / size;
        a += go * sx; b += go * sy; c += go * sz;
    }
    const double da = a - a0, db = b - b0, dc = c - c0, way = sqrt(da * da + db * db + dc * dc);
    if (!(way > 0.0)) return;
    const double n0 = (r00 * da + r01 * db + r02 * dc) / way, n1 = (r10 * da + r11 * db + r12 * dc) / way, n2 = (r20 * da + r21 * db + r22 * dc) / way;
    const double X = x[i] + way * n0, Y = y[i] + way * n1, Z = z[i] + way * n2;
    const double qx = X - ox, qy = Y - oy, qz = Z - oz;
    const double u = vx[i], v = vy[i], w = vz[i];
    const double into = fmin((u - (wy * qz - wz * qy)) * n0 + (v - (wz * qx - wx * qz)) * n1 + (w - (wx * qy - wy * qx)) * n2, 0.0);
    const double un = u - into * n0, vn = v - into * n1, wn = w - into * n2;
    x[i] = X; y[i] = Y; z[i] = Z; vx[i] = un; vy[i] = vn; vz[i] = wn;
    const double Jx = mass * into * n0, Jy = mass * into * n1, Jz = mass * into * n2;
    const double f[9] = {1.0, Jx, Jy, Jz, Y * Jz - Z * Jy, Z * Jx - X * Jz, X * Jy - Y * Jx, 0.5 * mass * (un * un + vn * vn + wn * wn - u * u - v * v - w * w), way};
    for (int q = 0; q < 9; ++q) atomicAdd(totals + 9 * (size_t)group + q, f[q]);
    for (int q = 0; q < 6; ++q) atomicAdd(now + 6 * (size_t)group + q, f[1 + q] / dt);
    touched[i] += 1u;
}
extern "C" __global__ void ps_wall_map_guard(PS_WALL_GUARD_PARAMS) { wall_map_guard_impl(PS_WALL_GUARD_ARGS); }
extern "C" __global__ void ps_wall_map_guard_reach(PS_WALL_GUARD_PARAMS, PS_REACH_PARAMS) {
    if (nothing_to_read(x, y, z, removed, n_fluid, PS_MAP_ARGS, PS_REACH_ARGS, PS_REACH_BEHIND)) return;
    wall_map_guard_impl(PS_WALL_GUARD_ARGS);
}

// Exact-normal wall-tangent shift projection (M1-103, opt-in wcsph.shift_wall_tangent_exact_normal):
// per-body projection after ps_particle_shift_map (wall_mode = 0) and before ps_density_follows_shift / ps_apply_shift.
// Wherever d_map < reach_dp (2h / dp) and |grad d_map| > 1e-12, remove the shift component along n = R * grad d_map / |grad d_map|.
#define PS_WALL_SHIFT_PARAMS const double *x, const double *y, const double *z, const unsigned int *removed, unsigned int n_fluid, PS_MAP_PARAMS, double reach_dp, double *sx, double *sy, double *sz
#define PS_WALL_SHIFT_ARGS x, y, z, removed, n_fluid, PS_MAP_ARGS, reach_dp, sx, sy, sz
__device__ __forceinline__ void wall_map_project_shift_impl(PS_WALL_SHIFT_PARAMS) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    const double px = x[i] - ox, py = y[i] - oy, pz = z[i] - oz;
    const double a0 = ox + r00 * px + r10 * py + r20 * pz, b0 = oy + r01 * px + r11 * py + r21 * pz, c0 = oz + r02 * px + r12 * py + r22 * pz;
    double gx, gy, gz;
    const double d = map_distance(a0, b0, c0, map, nx, ny, nz, mx, my, mz, step, dp, &gx, &gy, &gz);
    if (!(d < reach_dp)) return;
    const double gnorm = sqrt(gx * gx + gy * gy + gz * gz);
    if (!(gnorm > 1e-12)) return;
    const double inv = 1.0 / gnorm;
    const double nx_g = (r00 * gx + r01 * gy + r02 * gz) * inv;
    const double ny_g = (r10 * gx + r11 * gy + r12 * gz) * inv;
    const double nz_g = (r20 * gx + r21 * gy + r22 * gz) * inv;
    const double dn = sx[i] * nx_g + sy[i] * ny_g + sz[i] * nz_g;
    sx[i] -= dn * nx_g;
    sy[i] -= dn * ny_g;
    sz[i] -= dn * nz_g;
}
extern "C" __global__ void ps_wall_map_project_shift(PS_WALL_SHIFT_PARAMS) { wall_map_project_shift_impl(PS_WALL_SHIFT_ARGS); }
extern "C" __global__ void ps_wall_map_project_shift_reach(PS_WALL_SHIFT_PARAMS, PS_REACH_PARAMS) {
    if (nothing_to_read(x, y, z, removed, n_fluid, PS_MAP_ARGS, PS_REACH_ARGS, PS_REACH_SLOPE)) return;
    wall_map_project_shift_impl(PS_WALL_SHIFT_ARGS);
}

// =================================================================================================
// Multi-body wall-map fusion (M1-115, opt-in wcsph.fused_rates_maps; requires exact_wall_map +
// wall_map_reach_test). One BodyMapDesc per body uploaded once per step (start pose in [0..n_maps),
// end pose in [n_maps..2*n_maps)), iterating bodies 0..n_maps in exact original order so particle
// states (x, y, z, vx, vy, vz, rho) are bit-identical to the unfused per-body launches.
// =================================================================================================
#define PS_MAX_BODY_MAPS 64

struct BodyMapDesc {
    const map_value *map;
    const float *central;
    const unsigned char *reach_bits;
    unsigned int nx, ny, nz;
    unsigned int bnx, bny, bnz;
    unsigned int bshift;
    unsigned int group;
    double mx, my, mz;
    double step, dp;
    double r00, r01, r02;
    double r10, r11, r12;
    double r20, r21, r22;
    double ox, oy, oz;
    double wx, wy, wz;
    double alx, aly, alz;
};

#define PS_DESC_MAP_ARGS(d) (d).map, (d).nx, (d).ny, (d).nz, (d).mx, (d).my, (d).mz, (d).step, (d).dp, \
    (d).r00, (d).r01, (d).r02, (d).r10, (d).r11, (d).r12, (d).r20, (d).r21, (d).r22, (d).ox, (d).oy, (d).oz

__device__ __forceinline__ bool desc_nothing_to_read(double xi, double yi, double zi, const BodyMapDesc &d, unsigned int bit) {
    const double a = xi - d.ox, b = yi - d.oy, c = zi - d.oz;
    unsigned int i, j, k;
    double fx, fy, fz;
    grid_place(d.ox + d.r00 * a + d.r10 * b + d.r20 * c, d.mx, d.step, d.nx, &i, &fx);
    grid_place(d.oy + d.r01 * a + d.r11 * b + d.r21 * c, d.my, d.step, d.ny, &j, &fy);
    grid_place(d.oz + d.r02 * a + d.r12 * b + d.r22 * c, d.mz, d.step, d.nz, &k, &fz);
    return !(d.reach_bits[reach_block(i, d.nx, d.bnx, d.bshift) + (size_t)d.bnx * (reach_block(j, d.ny, d.bny, d.bshift) + (size_t)d.bny * reach_block(k, d.nz, d.bnz, d.bshift))] & bit);
}

#define PS_WALL_RATES_MULTI_PARAMS \
    const double *x, const double *y, const double *z, const double *vx, const double *vy, const double *vz, const double *rho, \
    const unsigned int *removed, unsigned int n_fluid, const BodyMapDesc *descs, unsigned int n_maps, \
    double gx, double gy, double gz, double reach, double mass, double rho0, double c0, double mu, \
    int limiter, int wall_inward_damping, int corner_exact_normal, int wall_pclamp, int pfloor_on, double pfloor, \
    int wall_vdens, const double *ksum, double floor_below, int density_only, int loads, int by_body, \
    double *ax, double *ay, double *az, double *drho, double *wall_load, \
    unsigned int *body_owner, unsigned int shared_cap, unsigned int *shared_count, unsigned int *shared_key, double *shared_load
#define PS_WALL_RATES_MULTI_ARGS \
    x, y, z, vx, vy, vz, rho, removed, n_fluid, descs, n_maps, gx, gy, gz, reach, mass, rho0, c0, mu, \
    limiter, wall_inward_damping, corner_exact_normal, wall_pclamp, pfloor_on, pfloor, wall_vdens, ksum, floor_below, \
    density_only, loads, by_body, ax, ay, az, drho, wall_load, body_owner, shared_cap, shared_count, shared_key, shared_load

template <typename R, bool CENTRAL, bool SKIP_DENSITY>
__device__ __forceinline__ void wall_map_rates_multi_impl(PS_WALL_RATES_MULTI_PARAMS) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    const double xi = x[i], yi = y[i], zi = z[i];
    bool loaded = false;
    double vxi = 0.0, vyi = 0.0, vzi = 0.0, rhoi = 0.0;
    R ri = R(0), p = R(0);
    const R c = (R)c0;
    bool thin = false;
    double axi = 0.0, ayi = 0.0, azi = 0.0, drhoi = 0.0;

    for (unsigned int m = 0; m < n_maps; ++m) {
        const BodyMapDesc &d = descs[m];
        if (desc_nothing_to_read(xi, yi, zi, d, PS_REACH_FIELDS)) continue;
        const WallAt<R> w = map_read<R, 13>(xi, yi, zi, PS_DESC_MAP_ARGS(d));
        if (!(w.l > R(0))) continue;
        if (!loaded) {
            vxi = vx[i]; vyi = vy[i]; vzi = vz[i]; rhoi = rho[i];
            ri = (R)rhoi;
            p = c * c * (R)(rhoi - rho0);
            thin = floor_below > 0.0 && ksum[i] < floor_below;
            if (!SKIP_DENSITY) drhoi = drho[i];
            if (!density_only) { axi = ax[i]; ayi = ay[i]; azi = az[i]; }
            loaded = true;
        }
        const double bx = xi - d.ox, by = yi - d.oy, bz = zi - d.oz;
        const R rx = (R)(vxi - (d.wy * bz - d.wz * by));
        const R ry = (R)(vyi - (d.wz * bx - d.wx * bz));
        const R rz = (R)(vzi - (d.wx * by - d.wy * bx));
        const double vwx = d.wy * bz - d.wz * by, vwy = d.wz * bx - d.wx * bz, vwz = d.wx * by - d.wy * bx;
        const R bgx = (R)(gx - (d.aly * bz - d.alz * by + d.wy * vwz - d.wz * vwy));
        const R bgy = (R)(gy - (d.alz * bx - d.alx * bz + d.wz * vwx - d.wx * vwz));
        const R bgz = (R)(gz - (d.alx * by - d.aly * bx + d.wx * vwy - d.wy * vwx));
        R cx, cy, cz;
        tensor_times<R>(w.t, bgx, bgy, bgz, d.r00, d.r01, d.r02, d.r10, d.r11, d.r12, d.r20, d.r21, d.r22, &cx, &cy, &cz);
        const R size2 = w.gx * w.gx + w.gy * w.gy + w.gz * w.gz, size = sqrt(size2);
        const R most = sqrt(bgx * bgx + bgy * bgy + bgz * bgz) * (R)reach;
        const R pm = p + (size > R(0) ? ri * fmin(fmax((w.gx * cx + w.gy * cy + w.gz * cz) / size2, -most), most) : R(0));
        const R pw = (wall_pclamp || thin) && pm < R(0) ? R(0) : pm;
        const R into = rx * w.gx + ry * w.gy + rz * w.gz;
        if (!SKIP_DENSITY) {
            drhoi += (double)((wall_vdens ? R(1) : R(2)) * ri * into - (pm - pw) / c * w.m);
        }
        if (density_only) continue;
        R a = p, b = pw;
        if (pfloor_on) { const R f = (R)pfloor; a = fmax(a, f); b = fmax(b, f); }
        if (thin) { a = fmax(a, R(0)); b = fmax(b, R(0)); }
        const R on = b > pm ? R(0) : R(1);
        if (on != R(0)) b = p;
        const R du = size > R(0) ? R(2) * into / size : R(0);
        const R beta = limiter
            ? (wall_inward_damping ? (du > R(0) ? R(1) : R(0)) : fmin(R(3) * fmax(du, R(0)) / c, R(1)))
            : R(1);
        const R push = -(a + b + beta * ri * c * du) / ri;
        const R k = R(4) * (R)mu / ri, ux = (R)d.wx, uy = (R)d.wy, uz = (R)d.wz;
        R pgx = w.gx, pgy = w.gy, pgz = w.gz;
        if (corner_exact_normal && size > R(0) && push < R(0)) {
            const double a0 = d.ox + d.r00 * bx + d.r10 * by + d.r20 * bz;
            const double b0 = d.oy + d.r01 * bx + d.r11 * by + d.r21 * bz;
            const double c0_r = d.oz + d.r02 * bx + d.r12 * by + d.r22 * bz;
            double dgx, dgy, dgz;
            map_distance(a0, b0, c0_r, d.map, d.nx, d.ny, d.nz, d.mx, d.my, d.mz, d.step, d.dp, &dgx, &dgy, &dgz);
            const double gnorm = sqrt(dgx * dgx + dgy * dgy + dgz * dgz);
            if (gnorm > 1e-12) {
                const double inv_g = 1.0 / gnorm;
                const R nx_e = (R)((d.r00 * dgx + d.r01 * dgy + d.r02 * dgz) * inv_g);
                const R ny_e = (R)((d.r10 * dgx + d.r11 * dgy + d.r12 * dgz) * inv_g);
                const R nz_e = (R)((d.r20 * dgx + d.r21 * dgy + d.r22 * dgz) * inv_g);
                const R cos_theta = -(w.gx * nx_e + w.gy * ny_e + w.gz * nz_e) / size;
                if (cos_theta < R(0.98)) {
                    const R inv_cos = R(1) / fmax(cos_theta, R(0.5));
                    const R scale = -size * inv_cos;
                    pgx = scale * nx_e;
                    pgy = scale * ny_e;
                    pgz = scale * nz_e;
                }
            }
        }
        const R px = push * pgx - on * cx, py = push * pgy - on * cy, pz = push * pgz - on * cz;
        R fx, fy, fz;
        if (CENTRAL) {
            R t[PS_CENTRAL_FIELDS], qx, qy, qz;
            central_read<R>(d.central, xi, yi, zi, PS_DESC_MAP_ARGS(d), t);
            tensor_times<R>(t, rx, ry, rz, d.r00, d.r01, d.r02, d.r10, d.r11, d.r12, d.r20, d.r21, d.r22, &qx, &qy, &qz);
            const R k5 = R(5) * k;
            fx = -k5 * qx; fy = -k5 * qy; fz = -k5 * qz;
        } else {
            fx = -k * (w.l * rx - (uy * w.gz - uz * w.gy));
            fy = -k * (w.l * ry - (uz * w.gx - ux * w.gz));
            fz = -k * (w.l * rz - (ux * w.gy - uy * w.gx));
        }
        axi += (double)(px + fx); ayi += (double)(py + fy); azi += (double)(pz + fz);
        if (!loads) continue;
        const double e = !CENTRAL && size > R(0) ? (double)(w.d / size) : 0.0;
        const double sx = xi + e * (double)w.gx, sy = yi + e * (double)w.gy, sz = zi + e * (double)w.gz;
        const double Px = -mass * (double)px, Py = -mass * (double)py, Pz = -mass * (double)pz;
        const double Fx = -mass * (double)fx, Fy = -mass * (double)fy, Fz = -mass * (double)fz;
        const double f[6] = {Px + Fx, Py + Fy, Pz + Fz,
            yi * Pz - zi * Py + sy * Fz - sz * Fy,
            zi * Px - xi * Pz + sz * Fx - sx * Fz,
            xi * Py - yi * Px + sx * Fy - sy * Fx};
        double *row = wall_load + (d.group ? (size_t)6 * n_fluid : 0) + i;
        if (by_body && d.group) {
            const unsigned int own = body_owner[i];
            if (own == 0) body_owner[i] = d.group;
            else if (own != d.group) {
                if (own != PS_SHARED) {
                    double g[6];
                    for (int q = 0; q < 6; ++q) g[q] = row[(size_t)q * n_fluid];
                    body_record(i, own, g, shared_cap, shared_count, shared_key, shared_load);
                    body_owner[i] = PS_SHARED;
                }
                body_record(i, d.group, f, shared_cap, shared_count, shared_key, shared_load);
            }
        }
        for (int q = 0; q < 6; ++q) row[(size_t)q * n_fluid] += f[q];
    }
    if (loaded) {
        if (!SKIP_DENSITY) drho[i] = drhoi;
        if (!density_only) { ax[i] = axi; ay[i] = ayi; az[i] = azi; }
    }
}

__device__ __noinline__ double4 desc_map_sums_hit(double xi, double yi, double zi, const BodyMapDesc *d) {
    const WallAt<double> w = map_read<double, 7>(xi, yi, zi, PS_DESC_MAP_ARGS(*d));
    return make_double4(w.s, w.gx, w.gy, w.gz);
}

__device__ __noinline__ double3 desc_project_shift_hit(
    double xi, double yi, double zi, const BodyMapDesc *d, double reach_dp,
    double sxi, double syi, double szi) {
    const double px = xi - d->ox, py = yi - d->oy, pz = zi - d->oz;
    const double a0 = d->ox + d->r00 * px + d->r10 * py + d->r20 * pz;
    const double b0 = d->oy + d->r01 * px + d->r11 * py + d->r21 * pz;
    const double c0 = d->oz + d->r02 * px + d->r12 * py + d->r22 * pz;
    double gx, gy, gz;
    const double dist = map_distance(a0, b0, c0, d->map, d->nx, d->ny, d->nz, d->mx, d->my, d->mz, d->step, d->dp, &gx, &gy, &gz);
    if (!(dist < reach_dp)) return make_double3(sxi, syi, szi);
    const double gnorm = sqrt(gx * gx + gy * gy + gz * gz);
    if (!(gnorm > 1e-12)) return make_double3(sxi, syi, szi);
    const double inv = 1.0 / gnorm;
    const double nx_g = (d->r00 * gx + d->r01 * gy + d->r02 * gz) * inv;
    const double ny_g = (d->r10 * gx + d->r11 * gy + d->r12 * gz) * inv;
    const double nz_g = (d->r20 * gx + d->r21 * gy + d->r22 * gz) * inv;
    const double dn = sxi * nx_g + syi * ny_g + szi * nz_g;
    return make_double3(sxi - dn * nx_g, syi - dn * ny_g, szi - dn * nz_g);
}

__device__ __noinline__ bool desc_guard_hit(
    unsigned int i, double *xi, double *yi, double *zi,
    double *u, double *v, double *w, bool *guard_hit, unsigned int *touched_add,
    const double *vx, const double *vy, const double *vz,
    const BodyMapDesc *d, double mass, double dt, double *totals, double *now) {
    const double px = *xi - d->ox, py = *yi - d->oy, pz = *zi - d->oz;
    const double a0 = d->ox + d->r00 * px + d->r10 * py + d->r20 * pz;
    const double b0 = d->oy + d->r01 * px + d->r11 * py + d->r21 * pz;
    const double c0 = d->oz + d->r02 * px + d->r12 * py + d->r22 * pz;
    double a = a0, b = b0, c = c0;
    for (int t = 0; t < 4; ++t) {
        double dgx, dgy, dgz;
        const double dist = map_distance(a, b, c, d->map, d->nx, d->ny, d->nz, d->mx, d->my, d->mz, d->step, d->dp, &dgx, &dgy, &dgz);
        const double size = sqrt(dgx * dgx + dgy * dgy + dgz * dgz);
        if (!(dist < 0.0) || size < 1e-6) break;
        const double go = (PS_GUARD_MARGIN - dist) * d->dp / size;
        a += go * dgx; b += go * dgy; c += go * dgz;
    }
    const double da = a - a0, db = b - b0, dc = c - c0, way = sqrt(da * da + db * db + dc * dc);
    if (!(way > 0.0)) return false;
    if (!(*guard_hit)) {
        *u = vx[i]; *v = vy[i]; *w = vz[i];
        *guard_hit = true;
    }
    const double n0 = (d->r00 * da + d->r01 * db + d->r02 * dc) / way;
    const double n1 = (d->r10 * da + d->r11 * db + d->r12 * dc) / way;
    const double n2 = (d->r20 * da + d->r21 * db + d->r22 * dc) / way;
    const double X = *xi + way * n0, Y = *yi + way * n1, Z = *zi + way * n2;
    const double qx = X - d->ox, qy = Y - d->oy, qz = Z - d->oz;
    const double into = fmin((*u - (d->wy * qz - d->wz * qy)) * n0 + (*v - (d->wz * qx - d->wx * qz)) * n1 + (*w - (d->wx * qy - d->wy * qx)) * n2, 0.0);
    const double un = *u - into * n0, vn = *v - into * n1, wn = *w - into * n2;
    *xi = X; *yi = Y; *zi = Z;
    const double Jx = mass * into * n0, Jy = mass * into * n1, Jz = mass * into * n2;
    const double f[9] = {1.0, Jx, Jy, Jz, Y * Jz - Z * Jy, Z * Jx - X * Jz, X * Jy - Y * Jx,
        0.5 * mass * (un * un + vn * vn + wn * wn - (*u) * (*u) - (*v) * (*v) - (*w) * (*w)), way};
    *u = un; *v = vn; *w = wn;
    for (int q = 0; q < 9; ++q) atomicAdd(totals + 9 * (size_t)d->group + q, f[q]);
    for (int q = 0; q < 6; ++q) atomicAdd(now + 6 * (size_t)d->group + q, f[1 + q] / dt);
    *touched_add += 1u;
    return true;
}

extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_multi(PS_WALL_RATES_MULTI_PARAMS) { wall_map_rates_multi_impl<double, false, false>(PS_WALL_RATES_MULTI_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_multi_f32(PS_WALL_RATES_MULTI_PARAMS) { wall_map_rates_multi_impl<float, false, false>(PS_WALL_RATES_MULTI_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_multi_nodens(PS_WALL_RATES_MULTI_PARAMS) { wall_map_rates_multi_impl<double, false, true>(PS_WALL_RATES_MULTI_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_multi_f32_nodens(PS_WALL_RATES_MULTI_PARAMS) { wall_map_rates_multi_impl<float, false, true>(PS_WALL_RATES_MULTI_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_central_multi(PS_WALL_RATES_MULTI_PARAMS) { wall_map_rates_multi_impl<double, true, false>(PS_WALL_RATES_MULTI_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_central_multi_f32(PS_WALL_RATES_MULTI_PARAMS) { wall_map_rates_multi_impl<float, true, false>(PS_WALL_RATES_MULTI_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_central_multi_nodens(PS_WALL_RATES_MULTI_PARAMS) { wall_map_rates_multi_impl<double, true, true>(PS_WALL_RATES_MULTI_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_central_multi_f32_nodens(PS_WALL_RATES_MULTI_PARAMS) { wall_map_rates_multi_impl<float, true, true>(PS_WALL_RATES_MULTI_ARGS); }

// Helpers matching kernels/wcsph.cu for the fused map_sums + particle_shift kernel.
__device__ __forceinline__ const unsigned int *wm_neighbour_ids(const unsigned int *list, const unsigned int *offsets, int pooled,
                                                                unsigned int max_nb, unsigned int i) {
    return list + (pooled ? (size_t)offsets[i] : (size_t)i * max_nb);
}
template <typename R>
__device__ __forceinline__ R wm_wendland_w_t(R r, R h, R alpha) {
    R q = r / h;
    if (q >= R(2)) return R(0);
    R t = R(1) - R(0.5) * q;
    return alpha * t * t * t * t * (R(2) * q + R(1));
}
template <typename R>
__device__ __forceinline__ R wm_wendland_dw_t(R r, R h, R alpha) {
    R q = r / h;
    if (q >= R(2)) return R(0);
    R t = R(1) - R(0.5) * q;
    return alpha / h * (R(-5) * q) * t * t * t;
}

// Fused map_sums (!use_lat) + ps_particle_shift_map[_f32]: accumulates wall S and G across all bodies in registers,
// eliminating m.sums memset/write/read and n_maps launches while remaining bit-exact.
#define PS_SHIFT_MULTI_PARAMS \
    const double *x, const double *y, const double *z, const double *vx, const double *vy, const double *vz, \
    const double *rho, unsigned int n_fluid, const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb, \
    double h, double alpha, double mass, double wall_volume, double period_z, \
    double coef, double dt, double w_dp, double surf_lo, double surf_hi, double max_shift, int wall_mode, \
    const unsigned int *removed, double *sx, double *sy, double *sz, const BodyMapDesc *descs, unsigned int n_maps
#define PS_SHIFT_MULTI_ARGS \
    x, y, z, vx, vy, vz, rho, n_fluid, counts, list, offsets, pooled, max_nb, h, alpha, mass, wall_volume, period_z, \
    coef, dt, w_dp, surf_lo, surf_hi, max_shift, wall_mode, removed, sx, sy, sz, descs, n_maps

template <typename R>
__device__ __forceinline__ void particle_shift_map_multi_impl(PS_SHIFT_MULTI_PARAMS) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    sx[i] = 0.0; sy[i] = 0.0; sz[i] = 0.0;
    if (removed[i]) return;
    double xi = x[i], yi = y[i], zi = z[i];
    double ws = 0.0, wgx = 0.0, wgy = 0.0, wgz = 0.0;
    for (unsigned int m = 0; m < n_maps; ++m) {
        const BodyMapDesc &d = descs[m];
        if (desc_nothing_to_read(xi, yi, zi, d, PS_REACH_FIELDS)) continue;
        const double4 w = desc_map_sums_hit(xi, yi, zi, &d);
        ws += w.x; wgx += w.y; wgy += w.z; wgz += w.w;
    }
    if (wall_mode == 1 && ws > 0.0) return;
    const R hr = (R)h, ar = (R)alpha, mr = (R)mass, vwr = (R)wall_volume, w_dpr = (R)w_dp;
    R sum = (R)(mass / rho[i] * alpha) + (R)ws;
    R sgx = (R)wgx, sgy = (R)wgy, sgz = (R)wgz;
    R scx = (R)wgx, scy = (R)wgy, scz = (R)wgz;
    unsigned int c = counts[i];
    if (c > max_nb) c = max_nb;
    const unsigned int *ids = wm_neighbour_ids(list, offsets, pooled, max_nb, i);
    for (unsigned int k = 0; k < c; ++k) {
        unsigned int j = ids[k];
        if (j < n_fluid && removed[j]) continue;
        double dxd = x[j] - xi, dyd = y[j] - yi, dzd = z[j] - zi;
        if (period_z > 0.0) dzd -= period_z * rint(dzd / period_z);
        if (sizeof(R) < sizeof(double) && wall_mode == 1 && j >= n_fluid) {
            const double rd = sqrt(dxd * dxd + dyd * dyd + dzd * dzd);
            if (rd <= 1e-12 * h || rd >= 2.0 * h) continue;
            return;
        }
        const R dx = (R)dxd, dy = (R)dyd, dz = (R)dzd;
        R r = sqrt(dx * dx + dy * dy + dz * dz);
        if (r <= R(1e-12) * hr || r >= R(2) * hr) continue;
        if (wall_mode == 1 && j >= n_fluid) return;
        R Vj = j < n_fluid ? mr / (R)rho[j] : vwr;
        R W = wm_wendland_w_t<R>(r, hr, ar);
        R dw = wm_wendland_dw_t<R>(r, hr, ar);
        sum += Vj * W;
        R g = -Vj * dw / r;
        R q = W / w_dpr, t = R(1) + R(0.2) * q * q * q * q;
        sgx += g * dx; sgy += g * dy; sgz += g * dz;
        scx += g * t * dx; scy += g * t * dy; scz += g * t * dz;
    }
    const double gam = sum, ggx = sgx, ggy = sgy, ggz = sgz, gcx = scx, gcy = scy, gcz = scz;
    if (gam < surf_lo) return;
    double u = sqrt(vx[i] * vx[i] + vy[i] * vy[i] + vz[i] * vz[i]);
    double D = coef * h * u * dt;
    double ex = -D * gcx, ey = -D * gcy, ez = -D * gcz;
    if (gam < surf_hi) {
        double gn = sqrt(ggx * ggx + ggy * ggy + ggz * ggz);
        if (gn > 0.0) {
            double nx = -ggx / gn, ny = -ggy / gn, nz = -ggz / gn;
            double d = ex * nx + ey * ny + ez * nz;
            ex -= d * nx; ey -= d * ny; ez -= d * nz;
        } else { return; }
    }
    if ((wall_mode == 2 || wall_mode == 3) && ws > 0.0) {
        double wn = sqrt(wgx * wgx + wgy * wgy + wgz * wgz);
        if (wn > 1e-12 / h) {
            double nx = -wgx / wn, ny = -wgy / wn, nz = -wgz / wn;
            double dn = ex * nx + ey * ny + ez * nz;
            if (wall_mode == 3 || dn < 0.0) { ex -= dn * nx; ey -= dn * ny; ez -= dn * nz; }
        }
    }
    double m = sqrt(ex * ex + ey * ey + ez * ez);
    if (m > max_shift) { double f = max_shift / m; ex *= f; ey *= f; ez *= f; }
    sx[i] = ex; sy[i] = ey; sz[i] = ez;
}

extern "C" __global__ __launch_bounds__(256, 3) void ps_particle_shift_map_multi(PS_SHIFT_MULTI_PARAMS) { particle_shift_map_multi_impl<double>(PS_SHIFT_MULTI_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_particle_shift_map_multi_f32(PS_SHIFT_MULTI_PARAMS) { particle_shift_map_multi_impl<float>(PS_SHIFT_MULTI_ARGS); }

// Fused shift_projection (descs[0..n_maps], start-of-step pose) + ps_apply_shift + map_guard (descs[n_maps..2*n_maps], end-of-step pose).
// Exact double-precision trilinear interpolation, exact body order 0..n_maps, eliminating 2*n_maps + 1 launches and intermediate DRAM round-trips.
extern "C" __global__ __launch_bounds__(256, 3) void ps_finish_shift_and_guard_multi(
    double *x, double *y, double *z, double *vx, double *vy, double *vz,
    const double *sx, const double *sy, const double *sz,
    const unsigned int *removed, unsigned int n_fluid,
    const BodyMapDesc *descs, unsigned int n_maps,
    int do_project_shift, int do_apply_shift, int do_guard,
    double reach_dp, double period_z, double mass, double dt,
    double *totals, double *now, unsigned int *touched) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    const bool rem = removed[i] != 0u;
    if (rem) {
        if (do_apply_shift && period_z > 0.0) {
            double zi = z[i] + sz[i];
            z[i] = zi - period_z * floor(zi / period_z);
        }
        return;
    }
    double xi = x[i], yi = y[i], zi = z[i];
    if (do_apply_shift) {
        double sxi = sx[i], syi = sy[i], szi = sz[i];
        if (do_project_shift) {
            for (unsigned int m = 0; m < n_maps; ++m) {
                const BodyMapDesc &d = descs[m];
                if (desc_nothing_to_read(xi, yi, zi, d, PS_REACH_SLOPE)) continue;
                const double3 s_out = desc_project_shift_hit(xi, yi, zi, &d, reach_dp, sxi, syi, szi);
                sxi = s_out.x; syi = s_out.y; szi = s_out.z;
            }
        }
        xi += sxi; yi += syi; zi += szi;
        if (period_z > 0.0) zi -= period_z * floor(zi / period_z);
    }
    bool guard_hit = false;
    double u = 0.0, v = 0.0, w = 0.0;
    unsigned int touched_add = 0u;
    if (do_guard) {
        const BodyMapDesc *descs_end = descs + n_maps;
        for (unsigned int m = 0; m < n_maps; ++m) {
            const BodyMapDesc &d = descs_end[m];
            if (desc_nothing_to_read(xi, yi, zi, d, PS_REACH_BEHIND)) continue;
            desc_guard_hit(i, &xi, &yi, &zi, &u, &v, &w, &guard_hit, &touched_add, vx, vy, vz, &d, mass, dt, totals, now);
        }
    }
    if (do_apply_shift || guard_hit) { x[i] = xi; y[i] = yi; z[i] = zi; }
    if (guard_hit) { vx[i] = u; vy[i] = v; vz[i] = w; touched[i] += touched_add; }
}
