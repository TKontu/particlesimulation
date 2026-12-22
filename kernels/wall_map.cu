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

// Conservative FP32 reach-block classifier (M1-115 Lever 2C-2): returns true ONLY when `n <= 1`
// or `q` is strictly separated by `eps = 0.05f + 1e-4f * max(|q|, scale)` from every integer
// reach-block boundary (`0`, `1`, `1 + m*(1<<bshift)`, `n - 2`, `n - 1`). Whenever it returns
// false, `nothing_to_read` falls through to the exact unmodified FP64 `grid_place` check.
__device__ __forceinline__ bool reach_block_safe_f32(float q, float scale, unsigned int n, unsigned int bn, unsigned int bshift, size_t *blk) {
    if (n <= 1u) { *blk = 0u; return true; }
    if (!isfinite(q)) return false;
    const float eps = 0.05f + 1e-4f * fmaxf(fabsf(q), scale);
    if (q < -eps) { *blk = 0u; return true; }
    const float last_node = (float)(n - 1u);
    if (q > last_node + eps) { *blk = (size_t)(bn - 1u); return true; }
    if (n == 2u) {
        if (q > eps && q < 1.0f - eps) { *blk = 0u; return true; }
        return false;
    }
    if (q > eps && q < 1.0f - eps) { *blk = 0u; return true; }
    const float last_cell = (float)(n - 2u);
    if (q > last_cell + eps && q < last_node - eps) { *blk = (size_t)(bn - 1u); return true; }
    if (q > 1.0f + eps && q < last_cell - eps) {
        const unsigned int i = (unsigned int)q;
        const unsigned int m = (i - 1u) >> bshift;
        const unsigned int lo_i = 1u + (m << bshift);
        const unsigned int hi_i = 1u + ((m + 1u) << bshift);
        const float lo = (float)lo_i;
        const float hi = (float)(hi_i < (n - 2u) ? hi_i : (n - 2u));
        if (q > lo + eps && q < hi - eps) { *blk = (size_t)(1u + m); return true; }
    }
    return false;
}

__device__ __forceinline__ bool nothing_to_read(const double *x, const double *y, const double *z, const unsigned int *removed, unsigned int n_fluid, PS_MAP_PARAMS, PS_REACH_PARAMS, unsigned int bit) {
    const unsigned int p = blockIdx.x * blockDim.x + threadIdx.x;
    if (p >= n_fluid || removed[p]) return true;
    const double a = x[p] - ox, b = y[p] - oy, c = z[p] - oz;
    const float af = (float)a, bf = (float)b, cf = (float)c;
    const float inv_step = 1.0f / (float)step;
    const float d0x = (float)(ox - mx), d0y = (float)(oy - my), d0z = (float)(oz - mz);
    const float r_scale = (fabsf(af) + fabsf(bf) + fabsf(cf)) * inv_step;
    const float qx = (d0x + (float)r00 * af + (float)r10 * bf + (float)r20 * cf) * inv_step;
    const float qy = (d0y + (float)r01 * af + (float)r11 * bf + (float)r21 * cf) * inv_step;
    const float qz = (d0z + (float)r02 * af + (float)r12 * bf + (float)r22 * cf) * inv_step;
    size_t bx, by, bz;
    if (reach_block_safe_f32(qx, fabsf(d0x) * inv_step + r_scale, nx, bnx, bshift, &bx) &&
        reach_block_safe_f32(qy, fabsf(d0y) * inv_step + r_scale, ny, bny, bshift, &by) &&
        reach_block_safe_f32(qz, fabsf(d0z) * inv_step + r_scale, nz, bnz, bshift, &bz)) {
        if (!(reach_bits[bx + (size_t)bnx * (by + (size_t)bny * bz)] & bit)) return true;
    }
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
    double gx, double gy, double gz, double alx, double aly, double alz, double reach, double mass, double rho0, double c0, double mu, int limiter, int wall_inward_damping, int corner_exact_normal, int corner_convex_only, int wall_pclamp, int pfloor_on, double pfloor, int wall_vdens, double wall_vnear, double wall_vramp, double wall_vmach, double wall_bar_r, double wall_bar_k, int wall_bar_p, double wall_bar_damp, const double *ksum, double floor_below, \
    int density_only, int loads, int by_body, double *ax, double *ay, double *az, double *drho, double *wall_load, \
    unsigned int *body_owner, unsigned int shared_cap, unsigned int *shared_count, unsigned int *shared_key, double *shared_load
#define PS_WALL_RATES_ARGS x, y, z, vx, vy, vz, rho, removed, n_fluid, PS_MAP_ARGS, wx, wy, wz, group, gx, gy, gz, alx, aly, alz, reach, mass, rho0, c0, mu, limiter, wall_inward_damping, corner_exact_normal, corner_convex_only, wall_pclamp, pfloor_on, pfloor, \
    wall_vdens, wall_vnear, wall_vramp, wall_vmach, wall_bar_r, wall_bar_k, wall_bar_p, wall_bar_damp, ksum, floor_below, density_only, loads, by_body, ax, ay, az, drho, wall_load, body_owner, shared_cap, shared_count, shared_key, shared_load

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
    const R ramp = (wall_vramp > 0.0) ? fmin(fmax(R(1) - w.d / (R)wall_vramp, R(0)), R(1)) : R(0);
    const R u_in = size > R(0) ? into / size : R(0);
    const R impact = (wall_vnear > 0.0 && w.d < (R)wall_vnear && u_in > (R)wall_vmach * c) ? R(1) : R(0);
    const R vfac = wall_vdens ? (R(1) + fmax(ramp, impact)) : R(2);
    drho[i] += (double)(vfac * ri * into - (pm - pw) / c * w.m);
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
    R dp_bar = R(0);
    if (wall_bar_r > 0.0 && w.d < (R)wall_bar_r) {
        const R sb = R(1) - fmax(w.d, R(0)) / (R)wall_bar_r;
        const R sb2 = sb * sb;
        dp_bar = (R)wall_bar_k * (R)rho0 * c * c * ((wall_bar_p == 3) ? (sb2 * sb) : sb2);
        if (u_in > R(0) && wall_bar_damp > 0.0) dp_bar += (R)wall_bar_damp * ri * c * u_in * sb2;
    }
    const R push = -(a + b + R(2) * dp_bar + beta * ri * c * du) / ri;
    const R k = R(4) * (R)mu / ri, ux = (R)wx, uy = (R)wy, uz = (R)wz;
    R pgx = w.gx, pgy = w.gy, pgz = w.gz;
    if (corner_exact_normal && size > R(0) && push < R(0)) {
        bool allow_corner = true;
        if (corner_convex_only) {
            const R s_rel = fmin(fmax(R(1) - w.d / (R)reach, R(0)), R(1));
            const R s2 = s_rel * s_rel;
            const R s6 = s2 * s2 * s2;
            const R s_flat = R(0.5) * s6 * (R(7) - R(9) * s_rel + R(3) * s2);
            allow_corner = (w.s < R(0.95) * s_flat);
        }
        if (allow_corner) {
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
