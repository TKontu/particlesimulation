// Cell-sorted dyadic-cell float4 listless 27-cell traversal kernels (M1-115 Tier-1 Step 2).
//
// Canonical state (x, y, z, vx, vy, vz, rho) stays in f64 on device.
// Each step packs sorted fluid particles into compact float4 working arrays:
//   pos_drho_s[s] = (float(x - (ox + cx * cell)), float(y - (oy + cy * cell)),
//                    float(z - (oz + cz * cell_z)), float(rho - rho0))
//   vel_vol_s[s]  = (float(vx), float(vy), float(vz), removed ? -1.0f : float(mass / rho))
// where `cell` is a 10-bit dyadic f32-exact cell edge >= 2h + 2 * speed_guard * c0 * dt.
//
// Two mandatory guardrails (validation/runs/M1-115/listless_float4/HOST_STUDY.md):
//   1. Both the target-cell loop (i_base += 32) and the shared-memory neighbour-cell loader
//      (j_base += 32) tile over arbitrary cell lengths (never assume cell_len <= 32).
//   2. After kick, update vel_vol_s; after drift + runaway exclusion, re-pack pos_drho_s
//      (and vel_vol_s) relative to the step-start cell origins (cx, cy, cz) without re-sorting.

#define PS_LL_WARPS_PER_BLOCK 4
#define PS_LL_BLOCK_SIZE (32 * PS_LL_WARPS_PER_BLOCK)

// Fuse cell_start/cell_end marking, compact nonempty_cells emission, and initial float4 packing.
extern "C" __global__ void ps_listless_bounds_and_pack(
    const unsigned int * __restrict__ sorted_keys,
    const unsigned int * __restrict__ sorted_vals,
    unsigned int n,
    unsigned int * __restrict__ cell_start,
    unsigned int * __restrict__ cell_end,
    unsigned int * __restrict__ nonempty_cells,
    unsigned int * __restrict__ n_nonempty,
    const double * __restrict__ x,
    const double * __restrict__ y,
    const double * __restrict__ z,
    const double * __restrict__ vx,
    const double * __restrict__ vy,
    const double * __restrict__ vz,
    const double * __restrict__ rho,
    const unsigned int * __restrict__ removed,
    double ox, double oy, double oz,
    double cell, double cell_z, double period_z,
    unsigned int nx, unsigned int ny,
    double rho0, double mass,
    float4 * __restrict__ pos_drho_s,
    float4 * __restrict__ vel_vol_s,
    double * __restrict__ x0_out,
    double * __restrict__ y0_out,
    double * __restrict__ z0_out) {
    unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n) return;
    unsigned int k = sorted_keys[s];
    if (s == 0 || sorted_keys[s - 1] != k) {
        cell_start[k] = s;
        unsigned int idx = atomicAdd(n_nonempty, 1u);
        nonempty_cells[idx] = k;
    }
    if (s == n - 1 || sorted_keys[s + 1] != k) {
        cell_end[k] = s + 1;
    }
    unsigned int nxy = nx * ny;
    unsigned int cz = k / nxy;
    unsigned int rem = k - cz * nxy;
    unsigned int cy = rem / nx;
    unsigned int cx = rem - cy * nx;
    unsigned int i = sorted_vals[s];
    double xi = x[i];
    double yi = y[i];
    double zi = z[i];
    if (x0_out != nullptr) {
        x0_out[i] = xi;
        y0_out[i] = yi;
        z0_out[i] = zi;
    }
    double x_rel = xi - (ox + (double)cx * cell);
    double y_rel = yi - (oy + (double)cy * cell);
    double z_rel = zi - (oz + (double)cz * cell_z);
    if (period_z > 0.0) z_rel -= period_z * rint(z_rel / period_z);
    double r = rho[i];
    pos_drho_s[s] = make_float4((float)x_rel, (float)y_rel, (float)z_rel, (float)(r - rho0));
    vel_vol_s[s] = make_float4((float)vx[i], (float)vy[i], (float)vz[i],
                               removed[i] ? -1.0f : (float)(mass / r));
}

// Refresh density offset and volume in float4 buffers after a density reset (once every N steps).
extern "C" __global__ void ps_listless_update_rho(
    const unsigned int * __restrict__ sorted_vals,
    unsigned int n,
    const double * __restrict__ rho,
    const unsigned int * __restrict__ removed,
    double rho0, double mass,
    float4 * __restrict__ pos_drho_s,
    float4 * __restrict__ vel_vol_s) {
    unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n) return;
    unsigned int i = sorted_vals[s];
    double r = rho[i];
    float4 p = pos_drho_s[s];
    p.w = (float)(r - rho0);
    pos_drho_s[s] = p;
    float4 v = vel_vol_s[s];
    v.w = removed[i] ? -1.0f : (float)(mass / r);
    vel_vol_s[s] = v;
}

// Refresh velocities in vel_vol_s after ps_wcsph_kick (before Pass-2 density rate).
extern "C" __global__ void ps_listless_update_vel(
    const unsigned int * __restrict__ sorted_vals,
    unsigned int n,
    const double * __restrict__ vx,
    const double * __restrict__ vy,
    const double * __restrict__ vz,
    float4 * __restrict__ vel_vol_s) {
    unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n) return;
    float w = vel_vol_s[s].w;
    if (w < 0.0f) return;
    unsigned int i = sorted_vals[s];
    vel_vol_s[s] = make_float4((float)vx[i], (float)vy[i], (float)vz[i], w);
}

// Fused velocity kick + vel_vol_s refresh in sorted order (M1-115 Priority #3, Fusion 3B).
// Bit-identical to ps_wcsph_kick followed by ps_listless_update_vel.
extern "C" __global__ void ps_listless_kick_and_update_vel(
    const unsigned int * __restrict__ sorted_vals,
    unsigned int n,
    double * __restrict__ vx,
    double * __restrict__ vy,
    double * __restrict__ vz,
    const double * __restrict__ ax,
    const double * __restrict__ ay,
    const double * __restrict__ az,
    double dt, double damp,
    float4 * __restrict__ vel_vol_s) {
    unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n) return;
    float w_vol = vel_vol_s[s].w;
    if (w_vol < 0.0f) return;
    unsigned int i = sorted_vals[s];
    double u = (vx[i] + dt * ax[i]) * damp;
    double v = (vy[i] + dt * ay[i]) * damp;
    double w = (vz[i] + dt * az[i]) * damp;
    vx[i] = u;
    vy[i] = v;
    vz[i] = w;
    vel_vol_s[s] = make_float4((float)u, (float)v, (float)w, w_vol);
}

// Re-pack post-drift positions and rho/removed relative to step-start cell origins without re-sorting.
extern "C" __global__ void ps_listless_repack_pos(
    const unsigned int * __restrict__ sorted_keys,
    const unsigned int * __restrict__ sorted_vals,
    unsigned int n,
    const double * __restrict__ x,
    const double * __restrict__ y,
    const double * __restrict__ z,
    const double * __restrict__ rho,
    const unsigned int * __restrict__ removed,
    double ox, double oy, double oz,
    double cell, double cell_z, double period_z,
    unsigned int nx, unsigned int ny,
    double rho0, double mass,
    float4 * __restrict__ pos_drho_s,
    float4 * __restrict__ vel_vol_s) {
    unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n) return;
    unsigned int k = sorted_keys[s];
    unsigned int nxy = nx * ny;
    unsigned int cz = k / nxy;
    unsigned int rem = k - cz * nxy;
    unsigned int cy = rem / nx;
    unsigned int cx = rem - cy * nx;
    unsigned int i = sorted_vals[s];
    double x_rel = x[i] - (ox + (double)cx * cell);
    double y_rel = y[i] - (oy + (double)cy * cell);
    double z_rel = z[i] - (oz + (double)cz * cell_z);
    if (period_z > 0.0) z_rel -= period_z * rint(z_rel / period_z);
    double r = rho[i];
    pos_drho_s[s] = make_float4((float)x_rel, (float)y_rel, (float)z_rel, (float)(r - rho0));
    float4 v = vel_vol_s[s];
    v.w = removed[i] ? -1.0f : (float)(mass / r);
    vel_vol_s[s] = v;
}

// Pass-1 fluid-fluid rates (acceleration, plus density rate when !SKIP_DENSITY).
// Zero FP64/D2F inside the 27-cell pair loop; tiled over arbitrary cell lengths.
template <bool SKIP_DENSITY>
__device__ __forceinline__ void listless_rates_impl(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_vals,
    const unsigned int * __restrict__ cell_start,
    const unsigned int * __restrict__ cell_end,
    const unsigned int * __restrict__ nonempty_cells,
    const unsigned int * __restrict__ n_nonempty,
    unsigned int nx, unsigned int ny, unsigned int nz,
    float cell_f, float cell_z_f, int periodic_z,
    float h, float inv_h, float dw_coef, float rho0_f, float c0, float inv_c0, float c02,
    float mu, float gx, float gy, float gz,
    double gx_d, double gy_d, double gz_d,
    int limiter, float beta_min, float inv_vcut2, int visc_form, int pfloor_on, float pfloor,
    const double * __restrict__ ksum, float floor_below,
    float delta_hc2, float rho0_inv_c02,
    double * __restrict__ ax, double * __restrict__ ay, double * __restrict__ az,
    double * __restrict__ drho) {
    __shared__ float4 sm_pos[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float4 sm_vel[PS_LL_WARPS_PER_BLOCK][32];

    const unsigned int warp_in_blk = threadIdx.x >> 5;
    const unsigned int lane = threadIdx.x & 31u;
    const unsigned int n_cells = *n_nonempty;
    const unsigned int total_warps = (gridDim.x * blockDim.x) >> 5;
    const unsigned int nxy = nx * ny;

    for (unsigned int warp_id = ((blockIdx.x * blockDim.x + threadIdx.x) >> 5);
         warp_id < n_cells; warp_id += total_warps) {
        const unsigned int key = nonempty_cells[warp_id];
        const unsigned int i0 = cell_start[key];
        const unsigned int i1 = cell_end[key];
        const int cz = (int)(key / nxy);
        const unsigned int rem = key - (unsigned int)cz * nxy;
        const int cy = (int)(rem / nx);
        const int cx = (int)(rem - (unsigned int)cy * nx);

        for (unsigned int si = i0 + lane; (si - lane) < i1; si += 32u) {
            bool active_i = (si < i1);
            float4 pi = make_float4(0.f, 0.f, 0.f, 0.f);
            float4 vi = make_float4(0.f, 0.f, 0.f, -1.f);
            if (active_i) {
                pi = pos_drho_s[si];
                vi = vel_vol_s[si];
                if (vi.w < 0.0f) active_i = false;
            }
            if (__ballot_sync(0xffffffffu, active_i) == 0u) continue;

            const float ri = rho0_f + pi.w;
            const float pim_raw = c02 * pi.w;
            float pim = (pfloor_on && pim_raw < pfloor) ? pfloor : pim_raw;
            if (active_i && floor_below > 0.0f) {
                const unsigned int orig_i = sorted_vals[si];
                if ((float)ksum[orig_i] < floor_below && pim < 0.0f) pim = 0.0f;
            }
            float fx = 0.0f, fy = 0.0f, fz = 0.0f;
            float dr = 0.0f;

            for (int nc = 0; nc < 27; ++nc) {
                const int dz = nc / 9 - 1;
                const int rem9 = nc - (dz + 1) * 9;
                const int dy = rem9 / 3 - 1;
                const int dx = rem9 - (dy + 1) * 3 - 1;
                int kz = cz + dz;
                if (periodic_z) {
                    if (kz < 0) kz += (int)nz;
                    else if (kz >= (int)nz) kz -= (int)nz;
                } else if (kz < 0 || kz >= (int)nz) {
                    continue;
                }
                const int ky = cy + dy;
                const int kx = cx + dx;
                if (ky < 0 || ky >= (int)ny || kx < 0 || kx >= (int)nx) continue;
                const unsigned int nkey = ((unsigned int)kz * ny + (unsigned int)ky) * nx + (unsigned int)kx;
                const unsigned int s0 = cell_start[nkey];
                if (s0 == 0xFFFFFFFFu) continue;
                const unsigned int s1 = cell_end[nkey];
                const float off_x = (float)dx * cell_f;
                const float off_y = (float)dy * cell_f;
                const float off_z = (float)dz * cell_z_f;

                for (unsigned int j_base = s0; j_base < s1; j_base += 32u) {
                    const unsigned int tile_len = min(32u, s1 - j_base);
                    if (lane < tile_len) {
                        sm_pos[warp_in_blk][lane] = pos_drho_s[j_base + lane];
                        sm_vel[warp_in_blk][lane] = vel_vol_s[j_base + lane];
                    }
                    unsigned int thin_mask = 0u;
                    if (floor_below > 0.0f) {
                        const bool thin_j = (lane < tile_len) && ((float)ksum[sorted_vals[j_base + lane]] < floor_below);
                        thin_mask = __ballot_sync(0xffffffffu, thin_j);
                    }
                    __syncwarp();
                    if (active_i) {
                        for (unsigned int k = 0; k < tile_len; ++k) {
                            if (j_base + k == si) continue;
                            const float4 vj = sm_vel[warp_in_blk][k];
                            if (vj.w < 0.0f) continue;
                            const float4 pj = sm_pos[warp_in_blk][k];
                            const float ddx = (pj.x - pi.x) + off_x;
                            const float ddy = (pj.y - pi.y) + off_y;
                            const float ddz = (pj.z - pi.z) + off_z;
                            const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
                            if (r2 >= 4.0f * h * h) continue;
                            const float inv_r = rsqrtf(r2);
                            const float r = r2 * inv_r;
                            if (r <= 1e-12f * h) continue;
                            const float q = r * inv_h;
                            if (q >= 2.0f) continue;
                            const float t = 1.0f - 0.5f * q;
                            const float dw = dw_coef * q * t * t * t;
                            const float ex = ddx * inv_r;
                            const float ey = ddy * inv_r;
                            const float ez = ddz * inv_r;
                            const float dvx = vi.x - vj.x;
                            const float dvy = vi.y - vj.y;
                            const float dvz = vi.z - vj.z;
                            const float rj = rho0_f + pj.w;
                            const float p_j = c02 * pj.w;
                            float pjm = (pfloor_on && p_j < pfloor) ? pfloor : p_j;
                            if ((thin_mask & (1u << k)) && pjm < 0.0f) {
                                pjm = 0.0f;
                            }
                            const float Vj = vj.w;
                            const float rbar = 0.5f * (ri + rj);
                            const float du = SKIP_DENSITY
                                ? (dvx * ex + dvy * ey + dvz * ez)
                                : ((vi.x * ex + vi.y * ey + vi.z * ez) - (vj.x * ex + vj.y * ey + vj.z * ez));
                            float beta_low = beta_min;
                            if (inv_vcut2 > 0.0f) {
                                const float q2 = (dvx * dvx + dvy * dvy + dvz * dvz) * inv_vcut2;
                                beta_low = __fdividef(beta_min, 1.0f + q2 * q2);
                            }
                            const float beta = limiter ? fmaxf(beta_low, fminf(3.0f * fmaxf(du, 0.0f) * inv_c0, 1.0f)) : 1.0f;
                            const float pstar = __fdividef(rj * pim + ri * pjm, ri + rj) + 0.5f * beta * rbar * c0 * du;
                            const float vdw = Vj * dw;
                            const float fp = pstar * vdw;
                            const float fv = mu * vdw * inv_r;
                            if (visc_form == 1) {
                                const float cc = 5.0f * fv * du;
                                const float ft = fp + cc;
                                fx += ft * ex;
                                fy += ft * ey;
                                fz += ft * ez;
                            } else {
                                fx += fp * ex + fv * dvx;
                                fy += fp * ey + fv * dvy;
                                fz += fp * ez + fv * dvz;
                            }
                            if (!SKIP_DENSITY) {
                                const float gdx = gx * ddx + gy * ddy + gz * ddz;
                                const float dP = c02 * (pi.w - pj.w) + rbar * gdx;
                                dr += ri * (du - __fdividef(dP, rbar * c0)) * (-vdw);
                                if (delta_hc2 > 0.0f) {
                                    const float psi = (pj.w - pi.w) - rho0_inv_c02 * gdx;
                                    dr += delta_hc2 * psi * (-vdw) * inv_r;
                                }
                            }
                        }
                    }
                    __syncwarp();
                }
            }
            if (active_i) {
                const float scale = 2.0f / ri;
                const unsigned int orig_i = sorted_vals[si];
                ax[orig_i] = (double)(fx * scale) + gx_d;
                ay[orig_i] = (double)(fy * scale) + gy_d;
                az[orig_i] = (double)(fz * scale) + gz_d;
                if (!SKIP_DENSITY) drho[orig_i] = (double)dr;
            }
        }
    }
}

#define PS_LL_RATES_PARAMS \
    const float4 * __restrict__ pos_drho_s, const float4 * __restrict__ vel_vol_s, \
    const unsigned int * __restrict__ sorted_vals, \
    const unsigned int * __restrict__ cell_start, const unsigned int * __restrict__ cell_end, \
    const unsigned int * __restrict__ nonempty_cells, const unsigned int * __restrict__ n_nonempty, \
    unsigned int nx, unsigned int ny, unsigned int nz, \
    float cell_f, float cell_z_f, int periodic_z, \
    float h, float inv_h, float dw_coef, float rho0_f, float c0, float inv_c0, float c02, \
    float mu, float gx, float gy, float gz, \
    double gx_d, double gy_d, double gz_d, \
    int limiter, float beta_min, float inv_vcut2, int visc_form, int pfloor_on, float pfloor, \
    const double * __restrict__ ksum, float floor_below, \
    float delta_hc2, float rho0_inv_c02, \
    double * __restrict__ ax, double * __restrict__ ay, double * __restrict__ az, \
    double * __restrict__ drho
#define PS_LL_RATES_ARGS \
    pos_drho_s, vel_vol_s, sorted_vals, cell_start, cell_end, nonempty_cells, n_nonempty, \
    nx, ny, nz, cell_f, cell_z_f, periodic_z, h, inv_h, dw_coef, rho0_f, c0, inv_c0, c02, \
    mu, gx, gy, gz, gx_d, gy_d, gz_d, limiter, beta_min, inv_vcut2, visc_form, pfloor_on, pfloor, \
    ksum, floor_below, \
    delta_hc2, rho0_inv_c02, ax, ay, az, drho

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_f32(PS_LL_RATES_PARAMS) {
    listless_rates_impl<true>(PS_LL_RATES_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_f32(PS_LL_RATES_PARAMS) {
    listless_rates_impl<false>(PS_LL_RATES_ARGS);
}

// Pass-2 post-kick fluid-fluid density rate (drho only).
extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_density_rate_f32(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_vals,
    const unsigned int * __restrict__ cell_start,
    const unsigned int * __restrict__ cell_end,
    const unsigned int * __restrict__ nonempty_cells,
    const unsigned int * __restrict__ n_nonempty,
    unsigned int nx, unsigned int ny, unsigned int nz,
    float cell_f, float cell_z_f, int periodic_z,
    float h, float inv_h, float dw_coef, float rho0_f, float c0, float c02,
    float gx, float gy, float gz,
    float delta_hc2, float rho0_inv_c02,
    double * __restrict__ drho) {
    __shared__ float4 sm_pos[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float4 sm_vel[PS_LL_WARPS_PER_BLOCK][32];

    const unsigned int warp_in_blk = threadIdx.x >> 5;
    const unsigned int lane = threadIdx.x & 31u;
    const unsigned int n_cells = *n_nonempty;
    const unsigned int total_warps = (gridDim.x * blockDim.x) >> 5;
    const unsigned int nxy = nx * ny;
    const float r2_max = 4.0f * h * h;
    const float r_min = 1e-12f * h;

    for (unsigned int warp_id = ((blockIdx.x * blockDim.x + threadIdx.x) >> 5);
         warp_id < n_cells; warp_id += total_warps) {
        const unsigned int key = nonempty_cells[warp_id];
        const unsigned int i0 = cell_start[key];
        const unsigned int i1 = cell_end[key];
        const int cz = (int)(key / nxy);
        const unsigned int rem = key - (unsigned int)cz * nxy;
        const int cy = (int)(rem / nx);
        const int cx = (int)(rem - (unsigned int)cy * nx);

        for (unsigned int i_base = i0; i_base < i1; i_base += 32u) {
            const unsigned int si = i_base + lane;
            bool active_i = (si < i1);
            float4 pi = make_float4(0.f, 0.f, 0.f, 0.f);
            float4 vi = make_float4(0.f, 0.f, 0.f, -1.f);
            if (active_i) {
                pi = pos_drho_s[si];
                vi = vel_vol_s[si];
                if (vi.w < 0.0f) active_i = false;
            }
            if (__ballot_sync(0xffffffffu, active_i) == 0u) continue;

            const float ri = rho0_f + pi.w;
            const float p_i = c02 * pi.w;
            float dr = 0.0f;

            for (int dz = -1; dz <= 1; ++dz) {
                int kz = cz + dz;
                if (periodic_z) {
                    if (kz < 0) kz += (int)nz;
                    else if (kz >= (int)nz) kz -= (int)nz;
                } else if (kz < 0 || kz >= (int)nz) {
                    continue;
                }
                const float off_z = (float)dz * cell_z_f;
                const unsigned int kz_off = (unsigned int)kz * nxy;
                for (int dy = -1; dy <= 1; ++dy) {
                    int ky = cy + dy;
                    if (ky < 0 || ky >= (int)ny) continue;
                    const float off_y = (float)dy * cell_f;
                    const unsigned int kyz_off = kz_off + (unsigned int)ky * nx;
                    for (int dx = -1; dx <= 1; ++dx) {
                        int kx = cx + dx;
                        if (kx < 0 || kx >= (int)nx) continue;
                        const unsigned int nkey = kyz_off + (unsigned int)kx;
                        const unsigned int s0 = cell_start[nkey];
                        if (s0 == 0xFFFFFFFFu) continue;
                        const unsigned int s1 = cell_end[nkey];
                        const float off_x = (float)dx * cell_f;

                        for (unsigned int j_base = s0; j_base < s1; j_base += 32u) {
                            const unsigned int tile_len = min(32u, s1 - j_base);
                            if (lane < tile_len) {
                                sm_pos[warp_in_blk][lane] = pos_drho_s[j_base + lane];
                                sm_vel[warp_in_blk][lane] = vel_vol_s[j_base + lane];
                            }
                            __syncwarp();
                            if (active_i) {
                                for (unsigned int k = 0; k < tile_len; ++k) {
                                    if (j_base + k == si) continue;
                                    const float4 vj = sm_vel[warp_in_blk][k];
                                    if (vj.w < 0.0f) continue;
                                    const float4 pj = sm_pos[warp_in_blk][k];
                                    const float ddx = (pj.x - pi.x) + off_x;
                                    const float ddy = (pj.y - pi.y) + off_y;
                                    const float ddz = (pj.z - pi.z) + off_z;
                                    const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
                                    if (r2 >= r2_max) continue;
                                    const float inv_r = rsqrtf(r2);
                                    const float r = r2 * inv_r;
                                    if (r <= r_min) continue;
                                    const float q = r * inv_h;
                                    if (q >= 2.0f) continue;
                                    const float t = 1.0f - 0.5f * q;
                                    const float neg_dw = (-dw_coef) * q * t * t * t;
                                    const float ex = ddx * inv_r;
                                    const float ey = ddy * inv_r;
                                    const float ez = ddz * inv_r;
                                    const float uL = vi.x * ex + vi.y * ey + vi.z * ez;
                                    const float uR = vj.x * ex + vj.y * ey + vj.z * ez;
                                    const float rj = rho0_f + pj.w;
                                    const float p_j = c02 * pj.w;
                                    const float Vj = vj.w;
                                    const float rbar = 0.5f * (ri + rj);
                                    const float gdx = gx * ddx + gy * ddy + gz * ddz;
                                    const float dP = (p_i - p_j) + rbar * gdx;
                                    const float ustar = 0.5f * (uL + uR) + 0.5f * __fdividef(dP, rbar * c0);
                                    dr += 2.0f * ri * Vj * (uL - ustar) * neg_dw;
                                    if (delta_hc2 > 0.0f) {
                                        const float psi = (pj.w - pi.w) - rho0_inv_c02 * gdx;
                                        dr += delta_hc2 * psi * Vj * neg_dw * inv_r;
                                    }
                                }
                            }
                            __syncwarp();
                        }
                    }
                }
            }
            if (active_i) {
                drho[sorted_vals[si]] = (double)dr;
            }
        }
    }
}

// Post-drift particle shift (exact_wall_map + float4 fluid-fluid pair sums, f64 surface/wall/cap).
extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_shift_map_f32(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_vals,
    const unsigned int * __restrict__ cell_start,
    const unsigned int * __restrict__ cell_end,
    const unsigned int * __restrict__ nonempty_cells,
    const unsigned int * __restrict__ n_nonempty,
    unsigned int n_fluid,
    unsigned int nx, unsigned int ny, unsigned int nz,
    float cell_f, float cell_z_f, int periodic_z,
    const double * __restrict__ vx,
    const double * __restrict__ vy,
    const double * __restrict__ vz,
    const double * __restrict__ wall_sums,
    double h_d, float h, float inv_h, float alpha_f, float dw_over_r_coef, float inv_w_dp,
    double coef, double dt, double surf_lo, double surf_hi, double max_shift, int wall_mode,
    double * __restrict__ sx, double * __restrict__ sy, double * __restrict__ sz) {
    __shared__ float4 sm_pos[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float sm_vol[PS_LL_WARPS_PER_BLOCK][32];

    const unsigned int warp_in_blk = threadIdx.x >> 5;
    const unsigned int lane = threadIdx.x & 31u;
    const unsigned int n_cells = *n_nonempty;
    const unsigned int total_warps = (gridDim.x * blockDim.x) >> 5;
    const unsigned int nxy = nx * ny;
    const float r2_max = 4.0f * h * h;
    const float r_min = 1e-12f * h;
    const float r2_min = r_min * r_min;

    for (unsigned int warp_id = ((blockIdx.x * blockDim.x + threadIdx.x) >> 5);
         warp_id < n_cells; warp_id += total_warps) {
        const unsigned int key = nonempty_cells[warp_id];
        const unsigned int i0 = cell_start[key];
        const unsigned int i1 = cell_end[key];
        const int cz = (int)(key / nxy);
        const unsigned int rem = key - (unsigned int)cz * nxy;
        const int cy = (int)(rem / nx);
        const int cx = (int)(rem - (unsigned int)cy * nx);

        for (unsigned int i_base = i0; i_base < i1; i_base += 32u) {
            const unsigned int si = i_base + lane;
            bool active_i = (si < i1);
            unsigned int orig_i = 0;
            float4 pi = make_float4(0.f, 0.f, 0.f, 0.f);
            float vol_i = -1.0f;
            float sum = 0.0f;
            float sgx = 0.0f, sgy = 0.0f, sgz = 0.0f;
            float scx = 0.0f, scy = 0.0f, scz = 0.0f;
            if (active_i) {
                orig_i = sorted_vals[si];
                sx[orig_i] = 0.0;
                sy[orig_i] = 0.0;
                sz[orig_i] = 0.0;
                vol_i = vel_vol_s[si].w;
                if (vol_i < 0.0f) {
                    active_i = false;
                } else {
                    const double ws = wall_sums[orig_i];
                    if (wall_mode == 1 && ws > 0.0) {
                        active_i = false;
                    } else {
                        pi = pos_drho_s[si];
                        sum = vol_i * alpha_f + (float)ws;
                        sgx = scx = (float)wall_sums[(size_t)n_fluid + orig_i];
                        sgy = scy = (float)wall_sums[(size_t)2 * n_fluid + orig_i];
                        sgz = scz = (float)wall_sums[(size_t)3 * n_fluid + orig_i];
                    }
                }
            }
            if (__ballot_sync(0xffffffffu, active_i) == 0u) continue;

            for (int dz = -1; dz <= 1; ++dz) {
                int kz = cz + dz;
                if (periodic_z) {
                    if (kz < 0) kz += (int)nz;
                    else if (kz >= (int)nz) kz -= (int)nz;
                } else if (kz < 0 || kz >= (int)nz) {
                    continue;
                }
                const float off_z = (float)dz * cell_z_f;
                const unsigned int kz_off = (unsigned int)kz * nxy;
                for (int dy = -1; dy <= 1; ++dy) {
                    int ky = cy + dy;
                    if (ky < 0 || ky >= (int)ny) continue;
                    const float off_y = (float)dy * cell_f;
                    const unsigned int kyz_off = kz_off + (unsigned int)ky * nx;
                    for (int dx = -1; dx <= 1; ++dx) {
                        int kx = cx + dx;
                        if (kx < 0 || kx >= (int)nx) continue;
                        const unsigned int nkey = kyz_off + (unsigned int)kx;
                        const unsigned int s0 = cell_start[nkey];
                        if (s0 == 0xFFFFFFFFu) continue;
                        const unsigned int s1 = cell_end[nkey];
                        const float off_x = (float)dx * cell_f;

                        for (unsigned int j_base = s0; j_base < s1; j_base += 32u) {
                            const unsigned int tile_len = min(32u, s1 - j_base);
                            if (lane < tile_len) {
                                sm_pos[warp_in_blk][lane] = pos_drho_s[j_base + lane];
                                sm_vol[warp_in_blk][lane] = vel_vol_s[j_base + lane].w;
                            }
                            __syncwarp();
                            if (active_i) {
                                for (unsigned int k = 0; k < tile_len; ++k) {
                                    if (j_base + k == si) continue;
                                    const float Vj = sm_vol[warp_in_blk][k];
                                    if (Vj < 0.0f) continue;
                                    const float4 pj = sm_pos[warp_in_blk][k];
                                    const float ddx = (pj.x - pi.x) + off_x;
                                    const float ddy = (pj.y - pi.y) + off_y;
                                    const float ddz = (pj.z - pi.z) + off_z;
                                    const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
                                    if (r2 >= r2_max) continue;
                                    if (r2 <= r2_min) continue;
                                    const float r = r2 * rsqrtf(r2);
                                    const float q = r * inv_h;
                                    if (q >= 2.0f) continue;
                                    const float t = 1.0f - 0.5f * q;
                                    const float t3 = t * t * t;
                                    const float W = alpha_f * t3 * t * (2.0f * q + 1.0f);
                                    sum += Vj * W;
                                    const float g = (-Vj) * (dw_over_r_coef * t3);
                                    const float qw = W * inv_w_dp;
                                    const float qq = qw * qw;
                                    const float tfac = 1.0f + 0.2f * qq * qq;
                                    sgx += g * ddx; sgy += g * ddy; sgz += g * ddz;
                                    scx += g * tfac * ddx; scy += g * tfac * ddy; scz += g * tfac * ddz;
                                }
                            }
                            __syncwarp();
                        }
                    }
                }
            }
            if (active_i) {
                const double gam = (double)sum;
                if (gam < surf_lo) continue;
                const double u = sqrt(vx[orig_i] * vx[orig_i] + vy[orig_i] * vy[orig_i] + vz[orig_i] * vz[orig_i]);
                const double D = coef * h_d * u * dt;
                double ex = -D * (double)scx;
                double ey = -D * (double)scy;
                double ez = -D * (double)scz;
                if (gam < surf_hi) {
                    const double ggx = (double)sgx, ggy = (double)sgy, ggz = (double)sgz;
                    const double gn = sqrt(ggx * ggx + ggy * ggy + ggz * ggz);
                    if (gn > 0.0) {
                        const double nxx = -ggx / gn, nyy = -ggy / gn, nzz = -ggz / gn;
                        const double d = ex * nxx + ey * nyy + ez * nzz;
                        ex -= d * nxx; ey -= d * nyy; ez -= d * nzz;
                    } else {
                        continue;
                    }
                }
                if (wall_mode == 2 || wall_mode == 3) {
                    const double ws = wall_sums[orig_i];
                    if (ws > 0.0) {
                        const double wgx = wall_sums[(size_t)n_fluid + orig_i];
                        const double wgy = wall_sums[(size_t)2 * n_fluid + orig_i];
                        const double wgz = wall_sums[(size_t)3 * n_fluid + orig_i];
                        const double wn = sqrt(wgx * wgx + wgy * wgy + wgz * wgz);
                        if (wn > 1e-12 / h_d) {
                            const double nxx = -wgx / wn, nyy = -wgy / wn, nzz = -wgz / wn;
                            const double dn = ex * nxx + ey * nyy + ez * nzz;
                            if (wall_mode == 3 || dn < 0.0) {
                                ex -= dn * nxx; ey -= dn * nyy; ez -= dn * nzz;
                            }
                        }
                    }
                }
                const double m = sqrt(ex * ex + ey * ey + ez * ez);
                if (m > max_shift) {
                    const double f = max_shift / m;
                    ex *= f; ey *= f; ez *= f;
                }
                sx[orig_i] = ex;
                sy[orig_i] = ey;
                sz[orig_i] = ez;
            }
        }
    }
}

// Fluid-only kernel sum over rest (for density reset, every N steps).
// Kernel values in FP32, sum in FP64 (matches ps_kernel_sum_f32).
extern "C" __global__ void ps_listless_ksum_f32(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_vals,
    const unsigned int * __restrict__ cell_start,
    const unsigned int * __restrict__ cell_end,
    const unsigned int * __restrict__ nonempty_cells,
    const unsigned int * __restrict__ n_nonempty,
    unsigned int nx, unsigned int ny, unsigned int nz,
    float cell_f, float cell_z_f, int periodic_z,
    float h, float inv_h, double alpha_over_sigma0,
    double * __restrict__ ksum) {
    __shared__ float4 sm_pos[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float sm_vol[PS_LL_WARPS_PER_BLOCK][32];

    const unsigned int warp_in_blk = threadIdx.x >> 5;
    const unsigned int lane = threadIdx.x & 31u;
    const unsigned int n_cells = *n_nonempty;
    const unsigned int total_warps = (gridDim.x * blockDim.x) >> 5;
    const unsigned int nxy = nx * ny;
    const float r2_max = 4.0f * h * h;

    for (unsigned int warp_id = ((blockIdx.x * blockDim.x + threadIdx.x) >> 5);
         warp_id < n_cells; warp_id += total_warps) {
        const unsigned int key = nonempty_cells[warp_id];
        const unsigned int i0 = cell_start[key];
        const unsigned int i1 = cell_end[key];
        const int cz = (int)(key / nxy);
        const unsigned int rem = key - (unsigned int)cz * nxy;
        const int cy = (int)(rem / nx);
        const int cx = (int)(rem - (unsigned int)cy * nx);

        for (unsigned int i_base = i0; i_base < i1; i_base += 32u) {
            const unsigned int si = i_base + lane;
            bool active_i = (si < i1);
            float4 pi = make_float4(0.f, 0.f, 0.f, 0.f);
            if (active_i) {
                if (vel_vol_s[si].w < 0.0f) active_i = false;
                else pi = pos_drho_s[si];
            }
            if (__ballot_sync(0xffffffffu, active_i) == 0u) continue;

            double fluid = 1.0;  // W(0) / alpha
            for (int dz = -1; dz <= 1; ++dz) {
                int kz = cz + dz;
                if (periodic_z) {
                    if (kz < 0) kz += (int)nz;
                    else if (kz >= (int)nz) kz -= (int)nz;
                } else if (kz < 0 || kz >= (int)nz) {
                    continue;
                }
                const float off_z = (float)dz * cell_z_f;
                const unsigned int kz_off = (unsigned int)kz * nxy;
                for (int dy = -1; dy <= 1; ++dy) {
                    int ky = cy + dy;
                    if (ky < 0 || ky >= (int)ny) continue;
                    const float off_y = (float)dy * cell_f;
                    const unsigned int kyz_off = kz_off + (unsigned int)ky * nx;
                    for (int dx = -1; dx <= 1; ++dx) {
                        int kx = cx + dx;
                        if (kx < 0 || kx >= (int)nx) continue;
                        const unsigned int nkey = kyz_off + (unsigned int)kx;
                        const unsigned int s0 = cell_start[nkey];
                        if (s0 == 0xFFFFFFFFu) continue;
                        const unsigned int s1 = cell_end[nkey];
                        const float off_x = (float)dx * cell_f;

                        for (unsigned int j_base = s0; j_base < s1; j_base += 32u) {
                            const unsigned int tile_len = min(32u, s1 - j_base);
                            if (lane < tile_len) {
                                sm_pos[warp_in_blk][lane] = pos_drho_s[j_base + lane];
                                sm_vol[warp_in_blk][lane] = vel_vol_s[j_base + lane].w;
                            }
                            __syncwarp();
                            if (active_i) {
                                for (unsigned int k = 0; k < tile_len; ++k) {
                                    if (j_base + k == si) continue;
                                    if (sm_vol[warp_in_blk][k] < 0.0f) continue;
                                    const float4 pj = sm_pos[warp_in_blk][k];
                                    const float ddx = (pj.x - pi.x) + off_x;
                                    const float ddy = (pj.y - pi.y) + off_y;
                                    const float ddz = (pj.z - pi.z) + off_z;
                                    const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
                                    if (r2 >= r2_max) continue;
                                    const float q = sqrtf(r2) * inv_h;
                                    if (q >= 2.0f) continue;
                                    const float t = 1.0f - 0.5f * q;
                                    const float w = t * t * t * t * (2.0f * q + 1.0f);
                                    fluid += (double)w;
                                }
                            }
                            __syncwarp();
                        }
                    }
                }
            }
            if (active_i) {
                ksum[sorted_vals[si]] = alpha_over_sigma0 * fluid;
            }
        }
    }
}

__device__ __forceinline__ bool ll_above(const float m[6], float t) {
    const float a = m[0] - t, d = m[3] - t, f = m[5] - t;
    const float k = a * d - m[1] * m[1];
    return a > 0.0f && k > 0.0f &&
           a * (d * f - m[4] * m[4]) - m[1] * (m[1] * f - m[4] * m[2]) + m[2] * (m[1] * m[4] - d * m[2]) > 0.0f;
}

// Marrone et al. (2010) free-surface flags with exact-wall map surface sums (for density_reset_two_sided).
extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_surface_flags_map_f32(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_vals,
    const unsigned int * __restrict__ cell_start,
    const unsigned int * __restrict__ cell_end,
    const unsigned int * __restrict__ nonempty_cells,
    const unsigned int * __restrict__ n_nonempty,
    unsigned int n_fluid,
    unsigned int nx, unsigned int ny, unsigned int nz,
    float cell_f, float cell_z_f, int periodic_z,
    float h, float inv_h, float dw_over_r_coef,
    float lambda_lo, float lambda_hi, float scan,
    const double * __restrict__ wall_surface,
    unsigned int * __restrict__ surface) {
    __shared__ float4 sm_pos[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float sm_vol[PS_LL_WARPS_PER_BLOCK][32];

    const unsigned int warp_in_blk = threadIdx.x >> 5;
    const unsigned int lane = threadIdx.x & 31u;
    const unsigned int n_cells = *n_nonempty;
    const unsigned int total_warps = (gridDim.x * blockDim.x) >> 5;
    const unsigned int nxy = nx * ny;
    const float r2_max = 4.0f * h * h;
    const float r_min = 1e-12f * h;
    const float reach = 1.4142135623730951f * scan;

    for (unsigned int warp_id = ((blockIdx.x * blockDim.x + threadIdx.x) >> 5);
         warp_id < n_cells; warp_id += total_warps) {
        const unsigned int key = nonempty_cells[warp_id];
        const unsigned int i0 = cell_start[key];
        const unsigned int i1 = cell_end[key];
        const int cz = (int)(key / nxy);
        const unsigned int rem = key - (unsigned int)cz * nxy;
        const int cy = (int)(rem / nx);
        const int cx = (int)(rem - (unsigned int)cy * nx);

        for (unsigned int i_base = i0; i_base < i1; i_base += 32u) {
            const unsigned int si = i_base + lane;
            bool active_i = (si < i1);
            unsigned int orig_i = 0;
            float4 pi = make_float4(0.f, 0.f, 0.f, 0.f);
            if (active_i) {
                orig_i = sorted_vals[si];
                surface[orig_i] = 0u;
                if (vel_vol_s[si].w < 0.0f) active_i = false;
                else pi = pos_drho_s[si];
            }
            if (__ballot_sync(0xffffffffu, active_i) == 0u) continue;

            float m[6] = {0.f, 0.f, 0.f, 0.f, 0.f, 0.f};
            float g[3] = {0.f, 0.f, 0.f};
            float nvec[3] = {0.f, 0.f, 0.f};
            bool is_surface = false;

            // Pass 0: accumulate M and g
            for (int dz = -1; dz <= 1; ++dz) {
                int kz = cz + dz;
                if (periodic_z) {
                    if (kz < 0) kz += (int)nz;
                    else if (kz >= (int)nz) kz -= (int)nz;
                } else if (kz < 0 || kz >= (int)nz) continue;
                const float off_z = (float)dz * cell_z_f;
                const unsigned int kz_off = (unsigned int)kz * nxy;
                for (int dy = -1; dy <= 1; ++dy) {
                    int ky = cy + dy;
                    if (ky < 0 || ky >= (int)ny) continue;
                    const float off_y = (float)dy * cell_f;
                    const unsigned int kyz_off = kz_off + (unsigned int)ky * nx;
                    for (int dx = -1; dx <= 1; ++dx) {
                        int kx = cx + dx;
                        if (kx < 0 || kx >= (int)nx) continue;
                        const unsigned int nkey = kyz_off + (unsigned int)kx;
                        const unsigned int s0 = cell_start[nkey];
                        if (s0 == 0xFFFFFFFFu) continue;
                        const unsigned int s1 = cell_end[nkey];
                        const float off_x = (float)dx * cell_f;
                        for (unsigned int j_base = s0; j_base < s1; j_base += 32u) {
                            const unsigned int tile_len = min(32u, s1 - j_base);
                            if (lane < tile_len) {
                                sm_pos[warp_in_blk][lane] = pos_drho_s[j_base + lane];
                                sm_vol[warp_in_blk][lane] = vel_vol_s[j_base + lane].w;
                            }
                            __syncwarp();
                            if (active_i) {
                                for (unsigned int k = 0; k < tile_len; ++k) {
                                    if (j_base + k == si) continue;
                                    const float Vj = sm_vol[warp_in_blk][k];
                                    if (Vj < 0.0f) continue;
                                    const float4 pj = sm_pos[warp_in_blk][k];
                                    const float ddx = (pj.x - pi.x) + off_x;
                                    const float ddy = (pj.y - pi.y) + off_y;
                                    const float ddz = (pj.z - pi.z) + off_z;
                                    const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
                                    if (r2 >= r2_max) continue;
                                    const float r = sqrtf(r2);
                                    if (r <= r_min) continue;
                                    const float q = r * inv_h;
                                    if (q >= 2.0f) continue;
                                    const float t = 1.0f - 0.5f * q;
                                    const float w = (-Vj) * (dw_over_r_coef * t * t * t);
                                    g[0] += w * ddx; g[1] += w * ddy; g[2] += w * ddz;
                                    m[0] += w * ddx * ddx; m[1] += w * ddx * ddy; m[2] += w * ddx * ddz;
                                    m[3] += w * ddy * ddy; m[4] += w * ddy * ddz; m[5] += w * ddz * ddz;
                                }
                            }
                            __syncwarp();
                        }
                    }
                }
            }

            bool need_scan = false;
            if (active_i) {
                g[0] += (float)wall_surface[(size_t)0 * n_fluid + orig_i];
                g[1] += (float)wall_surface[(size_t)1 * n_fluid + orig_i];
                g[2] += (float)wall_surface[(size_t)2 * n_fluid + orig_i];
                for (int q = 0; q < 6; ++q) m[q] += (float)wall_surface[(size_t)(3 + q) * n_fluid + orig_i];
                if (!ll_above(m, lambda_lo)) {
                    is_surface = true;
                } else if (!ll_above(m, lambda_hi)) {
                    nvec[0] = -((m[3] * m[5] - m[4] * m[4]) * g[0] + (m[2] * m[4] - m[1] * m[5]) * g[1] + (m[1] * m[4] - m[2] * m[3]) * g[2]);
                    nvec[1] = -((m[2] * m[4] - m[1] * m[5]) * g[0] + (m[0] * m[5] - m[2] * m[2]) * g[1] + (m[1] * m[2] - m[0] * m[4]) * g[2]);
                    nvec[2] = -((m[1] * m[4] - m[2] * m[3]) * g[0] + (m[1] * m[2] - m[0] * m[4]) * g[1] + (m[0] * m[3] - m[1] * m[1]) * g[2]);
                    const float l = sqrtf(nvec[0] * nvec[0] + nvec[1] * nvec[1] + nvec[2] * nvec[2]);
                    if (l > 0.0f) {
                        nvec[0] /= l; nvec[1] /= l; nvec[2] /= l;
                        is_surface = true;
                        need_scan = true;
                    }
                }
            }

            // Pass 1: geometric umbrella scan for particles in [lambda_lo, lambda_hi]
            if (__ballot_sync(0xffffffffu, need_scan) != 0u) {
                for (int dz = -1; dz <= 1; ++dz) {
                    int kz = cz + dz;
                    if (periodic_z) {
                        if (kz < 0) kz += (int)nz;
                        else if (kz >= (int)nz) kz -= (int)nz;
                    } else if (kz < 0 || kz >= (int)nz) continue;
                    const float off_z = (float)dz * cell_z_f;
                    const unsigned int kz_off = (unsigned int)kz * nxy;
                    for (int dy = -1; dy <= 1; ++dy) {
                        int ky = cy + dy;
                        if (ky < 0 || ky >= (int)ny) continue;
                        const float off_y = (float)dy * cell_f;
                        const unsigned int kyz_off = kz_off + (unsigned int)ky * nx;
                        for (int dx = -1; dx <= 1; ++dx) {
                            int kx = cx + dx;
                            if (kx < 0 || kx >= (int)nx) continue;
                            const unsigned int nkey = kyz_off + (unsigned int)kx;
                            const unsigned int s0 = cell_start[nkey];
                            if (s0 == 0xFFFFFFFFu) continue;
                            const unsigned int s1 = cell_end[nkey];
                            const float off_x = (float)dx * cell_f;
                            for (unsigned int j_base = s0; j_base < s1; j_base += 32u) {
                                const unsigned int tile_len = min(32u, s1 - j_base);
                                if (lane < tile_len) {
                                    sm_pos[warp_in_blk][lane] = pos_drho_s[j_base + lane];
                                    sm_vol[warp_in_blk][lane] = vel_vol_s[j_base + lane].w;
                                }
                                __syncwarp();
                                if (need_scan && is_surface) {
                                    for (unsigned int k = 0; k < tile_len; ++k) {
                                        if (j_base + k == si) continue;
                                        if (sm_vol[warp_in_blk][k] < 0.0f) continue;
                                        const float4 pj = sm_pos[warp_in_blk][k];
                                        const float ddx = (pj.x - pi.x) + off_x;
                                        const float ddy = (pj.y - pi.y) + off_y;
                                        const float ddz = (pj.z - pi.z) + off_z;
                                        const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
                                        if (r2 >= r2_max) continue;
                                        const float r = sqrtf(r2);
                                        if (r <= r_min) continue;
                                        if (r <= reach) {
                                            if (ddx * nvec[0] + ddy * nvec[1] + ddz * nvec[2] >= 0.70710678118654752f * r) {
                                                is_surface = false;
                                                break;
                                            }
                                        } else {
                                            const float a = ddx - scan * nvec[0];
                                            const float b = ddy - scan * nvec[1];
                                            const float e = ddz - scan * nvec[2];
                                            if (a * a + b * b + e * e <= scan * scan) {
                                                is_surface = false;
                                                break;
                                            }
                                        }
                                    }
                                }
                                __syncwarp();
                            }
                        }
                    }
                }
            }

            if (active_i && is_surface) {
                surface[orig_i] = 1u;
            }
        }
    }
}

// Marrone-gated two-sided density reset without neighbour lists (matches ps_density_reset_two_sided).
extern "C" __global__ void ps_listless_density_reset_two_sided(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_vals,
    const unsigned int * __restrict__ cell_start,
    const unsigned int * __restrict__ cell_end,
    const unsigned int * __restrict__ nonempty_cells,
    const unsigned int * __restrict__ n_nonempty,
    unsigned int nx, unsigned int ny, unsigned int nz,
    float cell_f, float cell_z_f, int periodic_z,
    float h, double rho0, double rho_min, double relaxation, double two_sided_below_ksum,
    const unsigned int * __restrict__ surface,
    const double * __restrict__ ksum,
    double * __restrict__ rho) {
    __shared__ float4 sm_pos[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ unsigned int sm_surf[PS_LL_WARPS_PER_BLOCK][32];

    const unsigned int warp_in_blk = threadIdx.x >> 5;
    const unsigned int lane = threadIdx.x & 31u;
    const unsigned int n_cells = *n_nonempty;
    const unsigned int total_warps = (gridDim.x * blockDim.x) >> 5;
    const unsigned int nxy = nx * ny;
    const float r2_max = 4.0f * h * h;

    for (unsigned int warp_id = ((blockIdx.x * blockDim.x + threadIdx.x) >> 5);
         warp_id < n_cells; warp_id += total_warps) {
        const unsigned int key = nonempty_cells[warp_id];
        const unsigned int i0 = cell_start[key];
        const unsigned int i1 = cell_end[key];
        const int cz = (int)(key / nxy);
        const unsigned int rem = key - (unsigned int)cz * nxy;
        const int cy = (int)(rem / nx);
        const int cx = (int)(rem - (unsigned int)cy * nx);

        for (unsigned int i_base = i0; i_base < i1; i_base += 32u) {
            const unsigned int si = i_base + lane;
            bool active_i = (si < i1);
            unsigned int orig_i = 0;
            float4 pi = make_float4(0.f, 0.f, 0.f, 0.f);
            bool in_band = false;
            if (active_i) {
                if (vel_vol_s[si].w < 0.0f) {
                    active_i = false;
                } else {
                    orig_i = sorted_vals[si];
                    in_band = (surface[orig_i] != 0u);
                    pi = pos_drho_s[si];
                }
            }
            if (__ballot_sync(0xffffffffu, active_i) == 0u) continue;

            const bool need_search = active_i && !in_band;
            if (__ballot_sync(0xffffffffu, need_search) != 0u) {
                for (int dz = -1; dz <= 1; ++dz) {
                    int kz = cz + dz;
                    if (periodic_z) {
                        if (kz < 0) kz += (int)nz;
                        else if (kz >= (int)nz) kz -= (int)nz;
                    } else if (kz < 0 || kz >= (int)nz) continue;
                    const float off_z = (float)dz * cell_z_f;
                    const unsigned int kz_off = (unsigned int)kz * nxy;
                    for (int dy = -1; dy <= 1; ++dy) {
                        int ky = cy + dy;
                        if (ky < 0 || ky >= (int)ny) continue;
                        const float off_y = (float)dy * cell_f;
                        const unsigned int kyz_off = kz_off + (unsigned int)ky * nx;
                        for (int dx = -1; dx <= 1; ++dx) {
                            int kx = cx + dx;
                            if (kx < 0 || kx >= (int)nx) continue;
                            const unsigned int nkey = kyz_off + (unsigned int)kx;
                            const unsigned int s0 = cell_start[nkey];
                            if (s0 == 0xFFFFFFFFu) continue;
                            const unsigned int s1 = cell_end[nkey];
                            const float off_x = (float)dx * cell_f;
                            for (unsigned int j_base = s0; j_base < s1; j_base += 32u) {
                                const unsigned int tile_len = min(32u, s1 - j_base);
                                if (lane < tile_len) {
                                    sm_pos[warp_in_blk][lane] = pos_drho_s[j_base + lane];
                                    const float vw = vel_vol_s[j_base + lane].w;
                                    sm_surf[warp_in_blk][lane] = (vw < 0.0f) ? 0u : surface[sorted_vals[j_base + lane]];
                                }
                                __syncwarp();
                                if (need_search && !in_band) {
                                    for (unsigned int k = 0; k < tile_len; ++k) {
                                        if (j_base + k == si || sm_surf[warp_in_blk][k] == 0u) continue;
                                        const float4 pj = sm_pos[warp_in_blk][k];
                                        const float ddx = (pj.x - pi.x) + off_x;
                                        const float ddy = (pj.y - pi.y) + off_y;
                                        const float ddz = (pj.z - pi.z) + off_z;
                                        if (ddx * ddx + ddy * ddy + ddz * ddz < r2_max) {
                                            in_band = true;
                                            break;
                                        }
                                    }
                                }
                                __syncwarp();
                            }
                        }
                    }
                }
            }

            if (active_i) {
                const double raw = rho0 * ksum[orig_i];
                const bool allow_neg = !in_band && (two_sided_below_ksum <= 0.0 || ksum[orig_i] < two_sided_below_ksum);
                const double target = allow_neg ? fmax(rho_min, raw) : fmax(rho0, raw);
                rho[orig_i] = (relaxation == 1.0) ? target : ((1.0 - relaxation) * rho[orig_i] + relaxation * target);
            }
        }
    }
}
