// M1-115 CUDA Kernel-Floor Sprint Lane 2: Warp-AABB Tile Compaction & Algebraic Slimming
// (`wcsph.listless_slim_f32`, opt-in, default false).
//
// Dedicated module keeping `kernels/listless.cu` 100% untouched:
//   - Optimization 2A: Warp-AABB [bmin, bmax] __ballot_sync shared-memory tile compaction
//     (preserving exact ascending neighbour order, skipping empty tiles with 0 __syncwarp,
//     pre-shifting pj.xyz + off, and deferring LDS.128 sm_vel until after r2 < r2_max).
//   - Optimization 2B: Algebraically slimmed ps_listless_density_rate_slim_f32<HAS_DELTA, PERIODIC_Z>
//     with flattened nc=0..26 loop and cw_coef * t^3 factoring (eliminates ex/ey/ez/uL/uR/ustar/q).
//   - Optimization 2C: Slim ps_listless_rates_nodrho_slim_f32 (eliminates ex/ey/ez and extra inv_r)
//     and ps_listless_shift_map_slim_f32 (single float4 sm_pos_vol + coalesced vel_vol_s speed).
//
// When density_rate_from_new_velocity == false, Solver::launch_rates_once cleanly retains
// ps_listless_rates_f32 from kernels/listless.cu.

#define PS_LL_WARPS_PER_BLOCK 4
#define PS_LL_BLOCK_SIZE (32 * PS_LL_WARPS_PER_BLOCK)

// ---------------------------------------------------------------------------
// Optimization 2B: Algebraically Slimmed Pass-2 Density Rate (+ optional M1-127 C1a Balsara)
// ---------------------------------------------------------------------------
template <bool HAS_DELTA, bool PERIODIC_Z, bool WRITE_BALSARA>
__device__ __forceinline__ void listless_density_rate_slim_impl(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_vals,
    const unsigned int * __restrict__ cell_start,
    const unsigned int * __restrict__ cell_end,
    const unsigned int * __restrict__ nonempty_cells,
    const unsigned int * __restrict__ n_nonempty,
    unsigned int nx, unsigned int ny, unsigned int nz, unsigned int nxy,
    float cell_f, float cell_z_f,
    float r2_max, float r2_cull, float r2_min, float half_inv_h,
    float cw_coef, float rho0_f, float inv_c0, float c02,
    float gx, float gy, float gz,
    float delta_hc2, float rho0_inv_c02,
    float eps_balsara, float * __restrict__ balsara,
    double * __restrict__ drho) {
    __shared__ float4 sm_pos[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float4 sm_vel[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float sm_aabb[PS_LL_WARPS_PER_BLOCK][9]; // [0..5]=bmin/bmax, [6..8]=off_x/y/z
    __shared__ int sm_cell[PS_LL_WARPS_PER_BLOCK][5];   // [0..2]=cx,cy,cz, [3]=i1, [4]=s1

    const unsigned int warp_in_blk = threadIdx.x >> 5;
    const unsigned int lane = threadIdx.x & 31u;

    for (unsigned int warp_id = ((blockIdx.x * blockDim.x + threadIdx.x) >> 5);
         warp_id < *n_nonempty; warp_id += (gridDim.x * PS_LL_WARPS_PER_BLOCK)) {
        const unsigned int key = nonempty_cells[warp_id];
        const unsigned int i0 = cell_start[key];
        const unsigned int i1_val = cell_end[key];
        if (lane == 0u) {
            const int cz = (int)(key / nxy);
            const unsigned int rem = key - (unsigned int)cz * nxy;
            const int cy = (int)(rem / nx);
            const int cx = (int)(rem - (unsigned int)cy * nx);
            sm_cell[warp_in_blk][0] = cx;
            sm_cell[warp_in_blk][1] = cy;
            sm_cell[warp_in_blk][2] = cz;
            sm_cell[warp_in_blk][3] = (int)i1_val;
        }
        __syncwarp();

        for (unsigned int si = i0 + lane; (si - lane) < (unsigned int)sm_cell[warp_in_blk][3]; si += 32u) {
            bool active_i = (si < (unsigned int)sm_cell[warp_in_blk][3]);
            float4 pi = make_float4(0.f, 0.f, 0.f, 0.f);
            float vix = 0.f, viy = 0.f, viz = 0.f;
            if (active_i) {
                pi = pos_drho_s[si];
                const float4 vi = vel_vol_s[si];
                if (vi.w < 0.0f) active_i = false;
                else { vix = vi.x; viy = vi.y; viz = vi.z; }
            }
            if (__ballot_sync(0xffffffffu, active_i) == 0u) continue;

            // Compute tight warp-level 3D AABB [bmin, bmax] over active pi.xyz
            float bmin_x = active_i ? pi.x :  1e30f, bmax_x = active_i ? pi.x : -1e30f;
            float bmin_y = active_i ? pi.y :  1e30f, bmax_y = active_i ? pi.y : -1e30f;
            float bmin_z = active_i ? pi.z :  1e30f, bmax_z = active_i ? pi.z : -1e30f;
            #pragma unroll
            for (int m = 16; m >= 1; m >>= 1) {
                bmin_x = fminf(bmin_x, __shfl_xor_sync(0xffffffffu, bmin_x, m));
                bmax_x = fmaxf(bmax_x, __shfl_xor_sync(0xffffffffu, bmax_x, m));
                bmin_y = fminf(bmin_y, __shfl_xor_sync(0xffffffffu, bmin_y, m));
                bmax_y = fmaxf(bmax_y, __shfl_xor_sync(0xffffffffu, bmax_y, m));
                bmin_z = fminf(bmin_z, __shfl_xor_sync(0xffffffffu, bmin_z, m));
                bmax_z = fmaxf(bmax_z, __shfl_xor_sync(0xffffffffu, bmax_z, m));
            }
            if (lane == 0u) {
                sm_aabb[warp_in_blk][0] = bmin_x;
                sm_aabb[warp_in_blk][1] = bmax_x;
                sm_aabb[warp_in_blk][2] = bmin_y;
                sm_aabb[warp_in_blk][3] = bmax_y;
                sm_aabb[warp_in_blk][4] = bmin_z;
                sm_aabb[warp_in_blk][5] = bmax_z;
            }
            __syncwarp();

            const float delta_over_ri = HAS_DELTA ? __fdividef(delta_hc2, rho0_f + pi.w) : 0.0f;
            float dr_unscaled = 0.0f;
            float div_v = 0.0f, curl_x = 0.0f, curl_y = 0.0f, curl_z = 0.0f;

            for (int nc = 0; nc < 27; ++nc) {
                const int dz = nc / 9 - 1;
                const int rem9 = nc - (dz + 1) * 9;
                const int dy = rem9 / 3 - 1;
                const int dx = rem9 - (dy + 1) * 3 - 1;
                int kz = sm_cell[warp_in_blk][2] + dz;
                if (PERIODIC_Z) {
                    if (kz < 0) kz += (int)nz;
                    else if (kz >= (int)nz) kz -= (int)nz;
                } else {
                    if (kz < 0 || kz >= (int)nz) continue;
                }
                const int ky = sm_cell[warp_in_blk][1] + dy;
                const int kx = sm_cell[warp_in_blk][0] + dx;
                if (ky < 0 || ky >= (int)ny || kx < 0 || kx >= (int)nx) continue;
                const unsigned int nkey = ((unsigned int)kz * ny + (unsigned int)ky) * nx + (unsigned int)kx;
                const unsigned int s0 = cell_start[nkey];
                if (s0 == 0xFFFFFFFFu) continue;
                const unsigned int s1_val = cell_end[nkey];
                if (lane == 0u) {
                    sm_cell[warp_in_blk][4] = (int)s1_val;
                    sm_aabb[warp_in_blk][6] = (float)dx * cell_f;
                    sm_aabb[warp_in_blk][7] = (float)dy * cell_f;
                    sm_aabb[warp_in_blk][8] = (float)dz * cell_z_f;
                }
                __syncwarp();

                for (unsigned int j_base = s0; j_base < (unsigned int)sm_cell[warp_in_blk][4]; j_base += 32u) {
                    const unsigned int tile_len = min(32u, (unsigned int)sm_cell[warp_in_blk][4] - j_base);
                    bool keep = false;
                    float qx = 0.f, qy = 0.f, qz = 0.f, pjw = 0.f;
                    if (lane < tile_len) {
                        if (vel_vol_s[j_base + lane].w >= 0.0f) {
                            const float4 pj = pos_drho_s[j_base + lane];
                            qx = pj.x + sm_aabb[warp_in_blk][6];
                            qy = pj.y + sm_aabb[warp_in_blk][7];
                            qz = pj.z + sm_aabb[warp_in_blk][8];
                            pjw = pj.w;
                            const float ex = fmaxf(sm_aabb[warp_in_blk][0] - qx, fmaxf(qx - sm_aabb[warp_in_blk][1], 0.0f));
                            const float ey = fmaxf(sm_aabb[warp_in_blk][2] - qy, fmaxf(qy - sm_aabb[warp_in_blk][3], 0.0f));
                            const float ez = fmaxf(sm_aabb[warp_in_blk][4] - qz, fmaxf(qz - sm_aabb[warp_in_blk][5], 0.0f));
                            keep = (ex * ex + ey * ey + ez * ez < r2_cull);
                        }
                    }
                    const unsigned int keep_mask = __ballot_sync(0xffffffffu, keep);
                    if (keep_mask == 0u) continue;
                    const unsigned int compact_len = __popc(keep_mask);
                    if (keep) {
                        const unsigned int dst = __popc(keep_mask & ((1u << lane) - 1u));
                        sm_pos[warp_in_blk][dst] = make_float4(qx, qy, qz, pjw);
                        sm_vel[warp_in_blk][dst] = vel_vol_s[j_base + lane];
                    }
                    __syncwarp();

                    if (active_i) {
                        #pragma unroll 1
                        for (unsigned int k = 0; k < compact_len; ++k) {
                            const float4 pjk = sm_pos[warp_in_blk][k];
                            const float ddx = pjk.x - pi.x;
                            const float ddy = pjk.y - pi.y;
                            const float ddz = pjk.z - pi.z;
                            const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
                            if (r2 >= r2_max || r2 <= r2_min) continue;
                            const float r = r2 * rsqrtf(r2);
                            const float t = fmaxf(0.0f, 1.0f - half_inv_h * r);
                            const float4 vjk = sm_vel[warp_in_blk][k];
                            const float dvx = vix - vjk.x;
                            const float dvy = viy - vjk.y;
                            const float dvz = viz - vjk.z;
                            const float dv_dr = dvx * ddx + dvy * ddy + dvz * ddz;
                            const float gdx = gx * ddx + gy * ddy + gz * ddz;
                            const float w_r = (cw_coef * vjk.w) * (t * t * t);
                            if (WRITE_BALSARA) {
                                div_v += w_r * dv_dr;
                                curl_x += w_r * (dvy * ddz - dvz * ddy);
                                curl_y += w_r * (dvz * ddx - dvx * ddz);
                                curl_z += w_r * (dvx * ddy - dvy * ddx);
                            }
                            const float drho_ij = pi.w - pjk.w;
                            const float rbar = rho0_f + 0.5f * (pi.w + pjk.w);
                            const float dP = c02 * drho_ij + rbar * gdx;
                            float term = dv_dr - (r * inv_c0) * __fdividef(dP, rbar);
                            if (HAS_DELTA) {
                                term -= delta_over_ri * (drho_ij + rho0_inv_c02 * gdx);
                            }
                            dr_unscaled += w_r * term;
                        }
                    }
                    __syncwarp();
                }
            }
            if (active_i) {
                const unsigned int orig_i = sorted_vals[si];
                const float ri = rho0_f + pi.w;
                drho[orig_i] = (double)(ri * dr_unscaled);
                if (WRITE_BALSARA) {
                    const float abs_div = fabsf(div_v);
                    const float abs_curl = sqrtf(curl_x * curl_x + curl_y * curl_y + curl_z * curl_z);
                    balsara[orig_i] = __fdividef(abs_div, abs_div + abs_curl + eps_balsara);
                }
            }
        }
    }
}

#define PS_LL_DR_SLIM_PARAMS \
    const float4 * __restrict__ pos_drho_s, const float4 * __restrict__ vel_vol_s, \
    const unsigned int * __restrict__ sorted_vals, \
    const unsigned int * __restrict__ cell_start, const unsigned int * __restrict__ cell_end, \
    const unsigned int * __restrict__ nonempty_cells, const unsigned int * __restrict__ n_nonempty, \
    unsigned int nx, unsigned int ny, unsigned int nz, unsigned int nxy, \
    float cell_f, float cell_z_f, \
    float r2_max, float r2_cull, float r2_min, float half_inv_h, \
    float cw_coef, float rho0_f, float inv_c0, float c02, \
    float gx, float gy, float gz, \
    float delta_hc2, float rho0_inv_c02, \
    double * __restrict__ drho
#define PS_LL_DR_SLIM_ARGS \
    pos_drho_s, vel_vol_s, sorted_vals, cell_start, cell_end, nonempty_cells, n_nonempty, \
    nx, ny, nz, nxy, cell_f, cell_z_f, r2_max, r2_cull, r2_min, half_inv_h, \
    cw_coef, rho0_f, inv_c0, c02, gx, gy, gz, delta_hc2, rho0_inv_c02, 0.0f, nullptr, drho

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 12)
void ps_listless_density_rate_slim_f32_delta0_np(PS_LL_DR_SLIM_PARAMS) {
    listless_density_rate_slim_impl<false, false, false>(PS_LL_DR_SLIM_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 12)
void ps_listless_density_rate_slim_f32_delta0_pz(PS_LL_DR_SLIM_PARAMS) {
    listless_density_rate_slim_impl<false, true, false>(PS_LL_DR_SLIM_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 12)
void ps_listless_density_rate_slim_f32_delta1_np(PS_LL_DR_SLIM_PARAMS) {
    listless_density_rate_slim_impl<true, false, false>(PS_LL_DR_SLIM_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 12)
void ps_listless_density_rate_slim_f32_delta1_pz(PS_LL_DR_SLIM_PARAMS) {
    listless_density_rate_slim_impl<true, true, false>(PS_LL_DR_SLIM_ARGS);
}

#define PS_LL_DR_SLIM_BAL_PARAMS \
    PS_LL_DR_SLIM_PARAMS, float eps_balsara, float * __restrict__ balsara
#define PS_LL_DR_SLIM_BAL_ARGS \
    pos_drho_s, vel_vol_s, sorted_vals, cell_start, cell_end, nonempty_cells, n_nonempty, \
    nx, ny, nz, nxy, cell_f, cell_z_f, r2_max, r2_cull, r2_min, half_inv_h, \
    cw_coef, rho0_f, inv_c0, c02, gx, gy, gz, delta_hc2, rho0_inv_c02, eps_balsara, balsara, drho

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_density_rate_slim_f32_delta0_np_balsara(PS_LL_DR_SLIM_BAL_PARAMS) {
    listless_density_rate_slim_impl<false, false, true>(PS_LL_DR_SLIM_BAL_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_density_rate_slim_f32_delta0_pz_balsara(PS_LL_DR_SLIM_BAL_PARAMS) {
    listless_density_rate_slim_impl<false, true, true>(PS_LL_DR_SLIM_BAL_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_density_rate_slim_f32_delta1_np_balsara(PS_LL_DR_SLIM_BAL_PARAMS) {
    listless_density_rate_slim_impl<true, false, true>(PS_LL_DR_SLIM_BAL_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_density_rate_slim_f32_delta1_pz_balsara(PS_LL_DR_SLIM_BAL_PARAMS) {
    listless_density_rate_slim_impl<true, true, true>(PS_LL_DR_SLIM_BAL_ARGS);
}

// ---------------------------------------------------------------------------
// M1-127 C1a Balsara helper kernels (step-0 / post-reorder init + sorted gather)
// ---------------------------------------------------------------------------
extern "C" __global__ void ps_listless_gather_balsara_f32(
    const float * __restrict__ balsara,
    const unsigned int * __restrict__ sorted_vals,
    unsigned int n_fluid,
    float * __restrict__ balsara_s) {
    const unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s < n_fluid) {
        balsara_s[s] = balsara[sorted_vals[s]];
    }
}

template <bool PERIODIC_Z>
__device__ __forceinline__ void listless_balsara_init_slim_impl(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_vals,
    const unsigned int * __restrict__ cell_start,
    const unsigned int * __restrict__ cell_end,
    const unsigned int * __restrict__ nonempty_cells,
    const unsigned int * __restrict__ n_nonempty,
    unsigned int nx, unsigned int ny, unsigned int nz, unsigned int nxy,
    float cell_f, float cell_z_f,
    float r2_max, float r2_cull, float r2_min, float half_inv_h,
    float cw_coef, float eps_balsara,
    float * __restrict__ balsara, float * __restrict__ balsara_s) {
    __shared__ float4 sm_pos[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float4 sm_vel[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float sm_aabb[PS_LL_WARPS_PER_BLOCK][9];
    __shared__ int sm_cell[PS_LL_WARPS_PER_BLOCK][5];

    const unsigned int warp_in_blk = threadIdx.x >> 5;
    const unsigned int lane = threadIdx.x & 31u;

    for (unsigned int warp_id = ((blockIdx.x * blockDim.x + threadIdx.x) >> 5);
         warp_id < *n_nonempty; warp_id += (gridDim.x * PS_LL_WARPS_PER_BLOCK)) {
        const unsigned int key = nonempty_cells[warp_id];
        const unsigned int i0 = cell_start[key];
        const unsigned int i1_val = cell_end[key];
        if (lane == 0u) {
            const int cz = (int)(key / nxy);
            const unsigned int rem = key - (unsigned int)cz * nxy;
            const int cy = (int)(rem / nx);
            const int cx = (int)(rem - (unsigned int)cy * nx);
            sm_cell[warp_in_blk][0] = cx;
            sm_cell[warp_in_blk][1] = cy;
            sm_cell[warp_in_blk][2] = cz;
            sm_cell[warp_in_blk][3] = (int)i1_val;
        }
        __syncwarp();

        for (unsigned int si = i0 + lane; (si - lane) < (unsigned int)sm_cell[warp_in_blk][3]; si += 32u) {
            bool active_i = (si < (unsigned int)sm_cell[warp_in_blk][3]);
            float4 pi = make_float4(0.f, 0.f, 0.f, 0.f);
            float vix = 0.f, viy = 0.f, viz = 0.f;
            if (active_i) {
                pi = pos_drho_s[si];
                const float4 vi = vel_vol_s[si];
                if (vi.w < 0.0f) active_i = false;
                else { vix = vi.x; viy = vi.y; viz = vi.z; }
            }
            if (__ballot_sync(0xffffffffu, active_i) == 0u) continue;

            float bmin_x = active_i ? pi.x :  1e30f, bmax_x = active_i ? pi.x : -1e30f;
            float bmin_y = active_i ? pi.y :  1e30f, bmax_y = active_i ? pi.y : -1e30f;
            float bmin_z = active_i ? pi.z :  1e30f, bmax_z = active_i ? pi.z : -1e30f;
            #pragma unroll
            for (int m = 16; m >= 1; m >>= 1) {
                bmin_x = fminf(bmin_x, __shfl_xor_sync(0xffffffffu, bmin_x, m));
                bmax_x = fmaxf(bmax_x, __shfl_xor_sync(0xffffffffu, bmax_x, m));
                bmin_y = fminf(bmin_y, __shfl_xor_sync(0xffffffffu, bmin_y, m));
                bmax_y = fmaxf(bmax_y, __shfl_xor_sync(0xffffffffu, bmax_y, m));
                bmin_z = fminf(bmin_z, __shfl_xor_sync(0xffffffffu, bmin_z, m));
                bmax_z = fmaxf(bmax_z, __shfl_xor_sync(0xffffffffu, bmax_z, m));
            }
            if (lane == 0u) {
                sm_aabb[warp_in_blk][0] = bmin_x;
                sm_aabb[warp_in_blk][1] = bmax_x;
                sm_aabb[warp_in_blk][2] = bmin_y;
                sm_aabb[warp_in_blk][3] = bmax_y;
                sm_aabb[warp_in_blk][4] = bmin_z;
                sm_aabb[warp_in_blk][5] = bmax_z;
            }
            __syncwarp();

            float div_v = 0.0f, curl_x = 0.0f, curl_y = 0.0f, curl_z = 0.0f;

            for (int nc = 0; nc < 27; ++nc) {
                const int dz = nc / 9 - 1;
                const int rem9 = nc - (dz + 1) * 9;
                const int dy = rem9 / 3 - 1;
                const int dx = rem9 - (dy + 1) * 3 - 1;
                int kz = sm_cell[warp_in_blk][2] + dz;
                if (PERIODIC_Z) {
                    if (kz < 0) kz += (int)nz;
                    else if (kz >= (int)nz) kz -= (int)nz;
                } else {
                    if (kz < 0 || kz >= (int)nz) continue;
                }
                const int ky = sm_cell[warp_in_blk][1] + dy;
                const int kx = sm_cell[warp_in_blk][0] + dx;
                if (ky < 0 || ky >= (int)ny || kx < 0 || kx >= (int)nx) continue;
                const unsigned int nkey = ((unsigned int)kz * ny + (unsigned int)ky) * nx + (unsigned int)kx;
                const unsigned int s0 = cell_start[nkey];
                if (s0 == 0xFFFFFFFFu) continue;
                const unsigned int s1_val = cell_end[nkey];
                if (lane == 0u) {
                    sm_cell[warp_in_blk][4] = (int)s1_val;
                    sm_aabb[warp_in_blk][6] = (float)dx * cell_f;
                    sm_aabb[warp_in_blk][7] = (float)dy * cell_f;
                    sm_aabb[warp_in_blk][8] = (float)dz * cell_z_f;
                }
                __syncwarp();

                for (unsigned int j_base = s0; j_base < (unsigned int)sm_cell[warp_in_blk][4]; j_base += 32u) {
                    const unsigned int tile_len = min(32u, (unsigned int)sm_cell[warp_in_blk][4] - j_base);
                    bool keep = false;
                    float qx = 0.f, qy = 0.f, qz = 0.f, pjw = 0.f;
                    if (lane < tile_len) {
                        if (vel_vol_s[j_base + lane].w >= 0.0f) {
                            const float4 pj = pos_drho_s[j_base + lane];
                            qx = pj.x + sm_aabb[warp_in_blk][6];
                            qy = pj.y + sm_aabb[warp_in_blk][7];
                            qz = pj.z + sm_aabb[warp_in_blk][8];
                            pjw = pj.w;
                            const float ex = fmaxf(sm_aabb[warp_in_blk][0] - qx, fmaxf(qx - sm_aabb[warp_in_blk][1], 0.0f));
                            const float ey = fmaxf(sm_aabb[warp_in_blk][2] - qy, fmaxf(qy - sm_aabb[warp_in_blk][3], 0.0f));
                            const float ez = fmaxf(sm_aabb[warp_in_blk][4] - qz, fmaxf(qz - sm_aabb[warp_in_blk][5], 0.0f));
                            keep = (ex * ex + ey * ey + ez * ez < r2_cull);
                        }
                    }
                    const unsigned int keep_mask = __ballot_sync(0xffffffffu, keep);
                    if (keep_mask == 0u) continue;
                    const unsigned int compact_len = __popc(keep_mask);
                    if (keep) {
                        const unsigned int dst = __popc(keep_mask & ((1u << lane) - 1u));
                        sm_pos[warp_in_blk][dst] = make_float4(qx, qy, qz, pjw);
                        sm_vel[warp_in_blk][dst] = vel_vol_s[j_base + lane];
                    }
                    __syncwarp();

                    if (active_i) {
                        #pragma unroll 1
                        for (unsigned int k = 0; k < compact_len; ++k) {
                            const float4 pjk = sm_pos[warp_in_blk][k];
                            const float ddx = pjk.x - pi.x;
                            const float ddy = pjk.y - pi.y;
                            const float ddz = pjk.z - pi.z;
                            const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
                            if (r2 >= r2_max || r2 <= r2_min) continue;
                            const float r = r2 * rsqrtf(r2);
                            const float t = fmaxf(0.0f, 1.0f - half_inv_h * r);
                            const float4 vjk = sm_vel[warp_in_blk][k];
                            const float dvx = vix - vjk.x;
                            const float dvy = viy - vjk.y;
                            const float dvz = viz - vjk.z;
                            const float w_r = (cw_coef * vjk.w) * (t * t * t);
                            div_v += w_r * (dvx * ddx + dvy * ddy + dvz * ddz);
                            curl_x += w_r * (dvy * ddz - dvz * ddy);
                            curl_y += w_r * (dvz * ddx - dvx * ddz);
                            curl_z += w_r * (dvx * ddy - dvy * ddx);
                        }
                    }
                    __syncwarp();
                }
            }
            if (active_i) {
                const float abs_div = fabsf(div_v);
                const float abs_curl = sqrtf(curl_x * curl_x + curl_y * curl_y + curl_z * curl_z);
                const float fb = __fdividef(abs_div, abs_div + abs_curl + eps_balsara);
                balsara_s[si] = fb;
                balsara[sorted_vals[si]] = fb;
            }
        }
    }
}

#define PS_LL_BAL_INIT_PARAMS \
    const float4 * __restrict__ pos_drho_s, const float4 * __restrict__ vel_vol_s, \
    const unsigned int * __restrict__ sorted_vals, \
    const unsigned int * __restrict__ cell_start, const unsigned int * __restrict__ cell_end, \
    const unsigned int * __restrict__ nonempty_cells, const unsigned int * __restrict__ n_nonempty, \
    unsigned int nx, unsigned int ny, unsigned int nz, unsigned int nxy, \
    float cell_f, float cell_z_f, \
    float r2_max, float r2_cull, float r2_min, float half_inv_h, \
    float cw_coef, float eps_balsara, \
    float * __restrict__ balsara, float * __restrict__ balsara_s
#define PS_LL_BAL_INIT_ARGS \
    pos_drho_s, vel_vol_s, sorted_vals, cell_start, cell_end, nonempty_cells, n_nonempty, \
    nx, ny, nz, nxy, cell_f, cell_z_f, r2_max, r2_cull, r2_min, half_inv_h, \
    cw_coef, eps_balsara, balsara, balsara_s

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 10)
void ps_listless_balsara_init_slim_f32_np(PS_LL_BAL_INIT_PARAMS) {
    listless_balsara_init_slim_impl<false>(PS_LL_BAL_INIT_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 10)
void ps_listless_balsara_init_slim_f32_pz(PS_LL_BAL_INIT_PARAMS) {
    listless_balsara_init_slim_impl<true>(PS_LL_BAL_INIT_ARGS);
}

// ---------------------------------------------------------------------------
// Optimization 2C (part 1): Slim Pass-1 Acceleration-Only Fluid Rates (+ optional M1-127 C1a Balsara)
// ---------------------------------------------------------------------------
// VISC_MODE: 0 = Morris, 1 = MonaghanCentral, 2 = runtime visc_form
// VCUT_MODE: 0 = off,    1 = on,              2 = runtime inv_vcut2 > 0
template <int VISC_MODE, int VCUT_MODE, bool PERIODIC_Z, bool USE_BALSARA, bool USE_SMAG = false>
__device__ __forceinline__ void listless_rates_nodrho_slim_impl(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_vals,
    const unsigned int * __restrict__ cell_start,
    const unsigned int * __restrict__ cell_end,
    const unsigned int * __restrict__ nonempty_cells,
    const unsigned int * __restrict__ n_nonempty,
    unsigned int nx, unsigned int ny, unsigned int nz,
    float cell_f, float cell_z_f,
    float r2_max, float r2_cull, float r2_min, float half_inv_h,
    float dw_over_r_coef, float rho0_f, float c0, float inv_c0, float c02,
    float mu, double gx_d, double gy_d, double gz_d,
    int limiter, float beta_min, float inv_vcut2, int visc_form, float pfloor_eff,
    const float * __restrict__ balsara_s, float cs_dp2,
    double * __restrict__ ax, double * __restrict__ ay, double * __restrict__ az) {
    __shared__ float4 sm_pos[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float4 sm_vel[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float sm_bal[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float sm_aabb[PS_LL_WARPS_PER_BLOCK][9]; // [0..5]=bmin/bmax, [6..8]=off_x/y/z
    __shared__ int sm_cell[PS_LL_WARPS_PER_BLOCK][5];   // [0..2]=cx,cy,cz, [3]=i1, [4]=s1

    const unsigned int warp_in_blk = threadIdx.x >> 5;
    const unsigned int lane = threadIdx.x & 31u;
    const unsigned int nxy = nx * ny;

    for (unsigned int warp_id = ((blockIdx.x * blockDim.x + threadIdx.x) >> 5);
         warp_id < *n_nonempty; warp_id += (gridDim.x * PS_LL_WARPS_PER_BLOCK)) {
        const unsigned int key = nonempty_cells[warp_id];
        const unsigned int i0 = cell_start[key];
        const unsigned int i1_val = cell_end[key];
        if (lane == 0u) {
            const int cz = (int)(key / nxy);
            const unsigned int rem = key - (unsigned int)cz * nxy;
            const int cy = (int)(rem / nx);
            const int cx = (int)(rem - (unsigned int)cy * nx);
            sm_cell[warp_in_blk][0] = cx;
            sm_cell[warp_in_blk][1] = cy;
            sm_cell[warp_in_blk][2] = cz;
            sm_cell[warp_in_blk][3] = (int)i1_val;
        }
        __syncwarp();

        for (unsigned int si = i0 + lane; (si - lane) < (unsigned int)sm_cell[warp_in_blk][3]; si += 32u) {
            bool active_i = (si < (unsigned int)sm_cell[warp_in_blk][3]);
            float4 pi = make_float4(0.f, 0.f, 0.f, 0.f);
            float vix = 0.f, viy = 0.f, viz = 0.f;
            if (active_i) {
                pi = pos_drho_s[si];
                const float4 vi = vel_vol_s[si];
                if (vi.w < 0.0f) active_i = false;
                else { vix = vi.x; viy = vi.y; viz = vi.z; }
            }
            if (__ballot_sync(0xffffffffu, active_i) == 0u) continue;

            float bmin_x = active_i ? pi.x :  1e30f, bmax_x = active_i ? pi.x : -1e30f;
            float bmin_y = active_i ? pi.y :  1e30f, bmax_y = active_i ? pi.y : -1e30f;
            float bmin_z = active_i ? pi.z :  1e30f, bmax_z = active_i ? pi.z : -1e30f;
            #pragma unroll
            for (int m = 16; m >= 1; m >>= 1) {
                bmin_x = fminf(bmin_x, __shfl_xor_sync(0xffffffffu, bmin_x, m));
                bmax_x = fmaxf(bmax_x, __shfl_xor_sync(0xffffffffu, bmax_x, m));
                bmin_y = fminf(bmin_y, __shfl_xor_sync(0xffffffffu, bmin_y, m));
                bmax_y = fmaxf(bmax_y, __shfl_xor_sync(0xffffffffu, bmax_y, m));
                bmin_z = fminf(bmin_z, __shfl_xor_sync(0xffffffffu, bmin_z, m));
                bmax_z = fmaxf(bmax_z, __shfl_xor_sync(0xffffffffu, bmax_z, m));
            }
            if (lane == 0u) {
                sm_aabb[warp_in_blk][0] = bmin_x;
                sm_aabb[warp_in_blk][1] = bmax_x;
                sm_aabb[warp_in_blk][2] = bmin_y;
                sm_aabb[warp_in_blk][3] = bmax_y;
                sm_aabb[warp_in_blk][4] = bmin_z;
                sm_aabb[warp_in_blk][5] = bmax_z;
            }
            __syncwarp();

            const float ri = rho0_f + pi.w;
            const float pim = fmaxf(c02 * pi.w, pfloor_eff);
            const float f_bi = (USE_BALSARA && active_i) ? balsara_s[si] : 0.0f;
            float fx = 0.0f, fy = 0.0f, fz = 0.0f;

            for (int nc = 0; nc < 27; ++nc) {
                const int dz = nc / 9 - 1;
                const int rem9 = nc - (dz + 1) * 9;
                const int dy = rem9 / 3 - 1;
                const int dx = rem9 - (dy + 1) * 3 - 1;
                int kz = sm_cell[warp_in_blk][2] + dz;
                if (PERIODIC_Z) {
                    if (kz < 0) kz += (int)nz;
                    else if (kz >= (int)nz) kz -= (int)nz;
                } else {
                    if (kz < 0 || kz >= (int)nz) continue;
                }
                const int ky = sm_cell[warp_in_blk][1] + dy;
                const int kx = sm_cell[warp_in_blk][0] + dx;
                if (ky < 0 || ky >= (int)ny || kx < 0 || kx >= (int)nx) continue;
                const unsigned int nkey = ((unsigned int)kz * ny + (unsigned int)ky) * nx + (unsigned int)kx;
                const unsigned int s0 = cell_start[nkey];
                if (s0 == 0xFFFFFFFFu) continue;
                const unsigned int s1 = cell_end[nkey];

                for (unsigned int j_base = s0; j_base < s1; j_base += 32u) {
                    const unsigned int tile_len = min(32u, s1 - j_base);
                    bool keep = false;
                    float4 pj = make_float4(0.f, 0.f, 0.f, 0.f);
                    float4 vj = make_float4(0.f, 0.f, 0.f, -1.f);
                    float qx = 0.f, qy = 0.f, qz = 0.f;
                    if (lane < tile_len) {
                        vj = vel_vol_s[j_base + lane];
                        if (vj.w >= 0.0f) {
                            pj = pos_drho_s[j_base + lane];
                            const int tdz = nc / 9 - 1;
                            const int trem9 = nc - (tdz + 1) * 9;
                            const int tdy = trem9 / 3 - 1;
                            const int tdx = trem9 - (tdy + 1) * 3 - 1;
                            qx = pj.x + (float)tdx * cell_f;
                            qy = pj.y + (float)tdy * cell_f;
                            qz = pj.z + (float)tdz * cell_z_f;
                            const float ex = fmaxf(sm_aabb[warp_in_blk][0] - qx, fmaxf(qx - sm_aabb[warp_in_blk][1], 0.0f));
                            const float ey = fmaxf(sm_aabb[warp_in_blk][2] - qy, fmaxf(qy - sm_aabb[warp_in_blk][3], 0.0f));
                            const float ez = fmaxf(sm_aabb[warp_in_blk][4] - qz, fmaxf(qz - sm_aabb[warp_in_blk][5], 0.0f));
                            keep = (ex * ex + ey * ey + ez * ez < r2_cull);
                        }
                    }
                    const unsigned int keep_mask = __ballot_sync(0xffffffffu, keep);
                    if (keep_mask == 0u) continue;
                    const unsigned int compact_len = __popc(keep_mask);
                    const unsigned int dst = __popc(keep_mask & ((1u << lane) - 1u));
                    if (keep) {
                        sm_pos[warp_in_blk][dst] = make_float4(qx, qy, qz, pj.w);
                        sm_vel[warp_in_blk][dst] = vj;
                        if (USE_BALSARA) {
                            sm_bal[warp_in_blk][dst] = balsara_s[j_base + lane];
                        }
                    }
                    __syncwarp();

                    if (active_i) {
                        for (unsigned int k = 0; k < compact_len; ++k) {
                            const float4 pjk = sm_pos[warp_in_blk][k];
                            const float ddx = pjk.x - pi.x;
                            const float ddy = pjk.y - pi.y;
                            const float ddz = pjk.z - pi.z;
                            const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
                            if (r2 >= r2_max || r2 <= r2_min) continue;
                            const float inv_r = rsqrtf(r2);
                            const float r = r2 * inv_r;
                            const float t = fmaxf(0.0f, 1.0f - half_inv_h * r);
                            const float4 vjk = sm_vel[warp_in_blk][k];
                            const float dvx = vix - vjk.x;
                            const float dvy = viy - vjk.y;
                            const float dvz = viz - vjk.z;
                            const float dv_dr = dvx * ddx + dvy * ddy + dvz * ddz;
                            const float du = dv_dr * inv_r;
                            const float rj = rho0_f + pjk.w;
                            const float pjm = fmaxf(c02 * pjk.w, pfloor_eff);
                            const float rbar = 0.5f * (ri + rj);
                            float beta_low = beta_min;
                            if (VCUT_MODE == 1 || (VCUT_MODE == 2 && inv_vcut2 > 0.0f)) {
                                const float q2 = (dvx * dvx + dvy * dvy + dvz * dvz) * inv_vcut2;
                                beta_low = __fdividef(beta_min, 1.0f + q2 * q2);
                            }
                            float beta_approach = fminf(3.0f * fmaxf(du, 0.0f) * inv_c0, 1.0f);
                            if (USE_BALSARA) {
                                beta_approach *= 0.5f * (f_bi + sm_bal[warp_in_blk][k]);
                            }
                            const float beta = limiter ? fmaxf(beta_low, beta_approach) : 1.0f;
                            const float pstar = __fdividef(rj * pim + ri * pjm, ri + rj) + 0.5f * beta * rbar * c0 * du;
                            const float vdw_over_r = (vjk.w * dw_over_r_coef) * (t * t * t);
                            const float fp_over_r = pstar * vdw_over_r;
                            float fv = mu * vdw_over_r;
                            if (USE_SMAG) {
                                const float dv_mag = sqrtf(dvx * dvx + dvy * dvy + dvz * dvz);
                                if (rbar * dv_mag * r > 130.0f * mu) {
                                    fv += fminf(rbar * cs_dp2 * dv_mag * inv_r, 20.0f * mu) * vdw_over_r;
                                }
                            }
                            if (VISC_MODE == 1 || (VISC_MODE == 2 && visc_form == 1)) {
                                const float ft_over_r = fp_over_r + 5.0f * fv * du * inv_r;
                                fx += ft_over_r * ddx;
                                fy += ft_over_r * ddy;
                                fz += ft_over_r * ddz;
                            } else {
                                fx += fp_over_r * ddx + fv * dvx;
                                fy += fp_over_r * ddy + fv * dvy;
                                fz += fp_over_r * ddz + fv * dvz;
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
            }
        }
    }
}

#define PS_LL_RATES_SLIM_PARAMS \
    const float4 * __restrict__ pos_drho_s, const float4 * __restrict__ vel_vol_s, \
    const unsigned int * __restrict__ sorted_vals, \
    const unsigned int * __restrict__ cell_start, const unsigned int * __restrict__ cell_end, \
    const unsigned int * __restrict__ nonempty_cells, const unsigned int * __restrict__ n_nonempty, \
    unsigned int nx, unsigned int ny, unsigned int nz, \
    float cell_f, float cell_z_f, \
    float r2_max, float r2_cull, float r2_min, float half_inv_h, \
    float dw_over_r_coef, float rho0_f, float c0, float inv_c0, float c02, \
    float mu, double gx_d, double gy_d, double gz_d, \
    int limiter, float beta_min, float inv_vcut2, int visc_form, float pfloor_eff, \
    double * __restrict__ ax, double * __restrict__ ay, double * __restrict__ az
#define PS_LL_RATES_SLIM_ARGS \
    pos_drho_s, vel_vol_s, sorted_vals, cell_start, cell_end, nonempty_cells, n_nonempty, \
    nx, ny, nz, cell_f, cell_z_f, r2_max, r2_cull, r2_min, half_inv_h, \
    dw_over_r_coef, rho0_f, c0, inv_c0, c02, \
    mu, gx_d, gy_d, gz_d, limiter, beta_min, inv_vcut2, visc_form, pfloor_eff, \
    nullptr, 0.0f, ax, ay, az

// Hot specialized variants (Morris)
extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 10)
void ps_listless_rates_nodrho_slim_f32_m_v0_t0_np(PS_LL_RATES_SLIM_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 0, false, false>(PS_LL_RATES_SLIM_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 10)
void ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz(PS_LL_RATES_SLIM_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 0, true, false>(PS_LL_RATES_SLIM_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 10)
void ps_listless_rates_nodrho_slim_f32_m_v1_t0_np(PS_LL_RATES_SLIM_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 1, false, false>(PS_LL_RATES_SLIM_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 10)
void ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz(PS_LL_RATES_SLIM_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 1, true, false>(PS_LL_RATES_SLIM_ARGS);
}

// General fallback variants covering MonaghanCentral
extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_gen_np(PS_LL_RATES_SLIM_PARAMS) {
    listless_rates_nodrho_slim_impl<2, 2, false, false>(PS_LL_RATES_SLIM_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_gen_pz(PS_LL_RATES_SLIM_PARAMS) {
    listless_rates_nodrho_slim_impl<2, 2, true, false>(PS_LL_RATES_SLIM_ARGS);
}

#define PS_LL_RATES_SLIM_BAL_PARAMS \
    PS_LL_RATES_SLIM_PARAMS, const float * __restrict__ balsara_s
#define PS_LL_RATES_SLIM_BAL_ARGS \
    pos_drho_s, vel_vol_s, sorted_vals, cell_start, cell_end, nonempty_cells, n_nonempty, \
    nx, ny, nz, cell_f, cell_z_f, r2_max, r2_cull, r2_min, half_inv_h, \
    dw_over_r_coef, rho0_f, c0, inv_c0, c02, \
    mu, gx_d, gy_d, gz_d, limiter, beta_min, inv_vcut2, visc_form, pfloor_eff, \
    balsara_s, 0.0f, ax, ay, az

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_m_v0_t0_np_balsara(PS_LL_RATES_SLIM_BAL_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 0, false, true>(PS_LL_RATES_SLIM_BAL_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz_balsara(PS_LL_RATES_SLIM_BAL_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 0, true, true>(PS_LL_RATES_SLIM_BAL_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_m_v1_t0_np_balsara(PS_LL_RATES_SLIM_BAL_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 1, false, true>(PS_LL_RATES_SLIM_BAL_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz_balsara(PS_LL_RATES_SLIM_BAL_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 1, true, true>(PS_LL_RATES_SLIM_BAL_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_gen_np_balsara(PS_LL_RATES_SLIM_BAL_PARAMS) {
    listless_rates_nodrho_slim_impl<2, 2, false, true>(PS_LL_RATES_SLIM_BAL_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_gen_pz_balsara(PS_LL_RATES_SLIM_BAL_PARAMS) {
    listless_rates_nodrho_slim_impl<2, 2, true, true>(PS_LL_RATES_SLIM_BAL_ARGS);
}

#define PS_LL_RATES_SLIM_SMAG_PARAMS \
    PS_LL_RATES_SLIM_PARAMS, float cs_dp2
#define PS_LL_RATES_SLIM_SMAG_ARGS \
    pos_drho_s, vel_vol_s, sorted_vals, cell_start, cell_end, nonempty_cells, n_nonempty, \
    nx, ny, nz, cell_f, cell_z_f, r2_max, r2_cull, r2_min, half_inv_h, \
    dw_over_r_coef, rho0_f, c0, inv_c0, c02, \
    mu, gx_d, gy_d, gz_d, limiter, beta_min, inv_vcut2, visc_form, pfloor_eff, \
    nullptr, cs_dp2, ax, ay, az

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_m_v0_t0_np_smag(PS_LL_RATES_SLIM_SMAG_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 0, false, false, true>(PS_LL_RATES_SLIM_SMAG_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_m_v0_t0_pz_smag(PS_LL_RATES_SLIM_SMAG_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 0, true, false, true>(PS_LL_RATES_SLIM_SMAG_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_m_v1_t0_np_smag(PS_LL_RATES_SLIM_SMAG_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 1, false, false, true>(PS_LL_RATES_SLIM_SMAG_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_m_v1_t0_pz_smag(PS_LL_RATES_SLIM_SMAG_PARAMS) {
    listless_rates_nodrho_slim_impl<0, 1, true, false, true>(PS_LL_RATES_SLIM_SMAG_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_gen_np_smag(PS_LL_RATES_SLIM_SMAG_PARAMS) {
    listless_rates_nodrho_slim_impl<2, 2, false, false, true>(PS_LL_RATES_SLIM_SMAG_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 8)
void ps_listless_rates_nodrho_slim_f32_gen_pz_smag(PS_LL_RATES_SLIM_SMAG_PARAMS) {
    listless_rates_nodrho_slim_impl<2, 2, true, false, true>(PS_LL_RATES_SLIM_SMAG_ARGS);
}

// ---------------------------------------------------------------------------
// Optimization 2C (part 2): Slim Shift Map (single float4 sm_pos_vol + AABB + vel_vol_s speed)
// ---------------------------------------------------------------------------
template <bool PERIODIC_Z>
__device__ __forceinline__ void listless_shift_map_slim_impl(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_vals,
    const unsigned int * __restrict__ cell_start,
    const unsigned int * __restrict__ cell_end,
    const unsigned int * __restrict__ nonempty_cells,
    const unsigned int * __restrict__ n_nonempty,
    unsigned int n_fluid,
    unsigned int nx, unsigned int ny, unsigned int nz,
    float cell_f, float cell_z_f,
    const double * __restrict__ wall_sums,
    float r2_max, float r2_cull, float r2_min, float inv_h,
    float alpha_f, float dw_over_r_coef, float inv_w_dp,
    double coef_h_dt, double surf_lo, double surf_hi, double max_shift,
    double * __restrict__ sx, double * __restrict__ sy, double * __restrict__ sz) {
    __shared__ float4 sm_pos_vol[PS_LL_WARPS_PER_BLOCK][32];
    __shared__ float sm_aabb[PS_LL_WARPS_PER_BLOCK][6];
    __shared__ int sm_cell[PS_LL_WARPS_PER_BLOCK][4];

    const unsigned int warp_in_blk = threadIdx.x >> 5;
    const unsigned int lane = threadIdx.x & 31u;
    const unsigned int nxy = nx * ny;

    for (unsigned int warp_id = ((blockIdx.x * blockDim.x + threadIdx.x) >> 5);
         warp_id < *n_nonempty; warp_id += (gridDim.x * PS_LL_WARPS_PER_BLOCK)) {
        const unsigned int key = nonempty_cells[warp_id];
        const unsigned int i0 = cell_start[key];
        const unsigned int i1_val = cell_end[key];
        if (lane == 0u) {
            const int cz = (int)(key / nxy);
            const unsigned int rem = key - (unsigned int)cz * nxy;
            const int cy = (int)(rem / nx);
            const int cx = (int)(rem - (unsigned int)cy * nx);
            sm_cell[warp_in_blk][0] = cx;
            sm_cell[warp_in_blk][1] = cy;
            sm_cell[warp_in_blk][2] = cz;
            sm_cell[warp_in_blk][3] = (int)i1_val;
        }
        __syncwarp();

        for (unsigned int si = i0 + lane; (si - lane) < (unsigned int)sm_cell[warp_in_blk][3]; si += 32u) {
            bool active_i = (si < (unsigned int)sm_cell[warp_in_blk][3]);
            float pix = 0.f, piy = 0.f, piz = 0.f;
            float sum = 0.0f;
            float sgx = 0.0f, sgy = 0.0f, sgz = 0.0f;
            float scx = 0.0f, scy = 0.0f, scz = 0.0f;
            if (active_i) {
                const unsigned int orig_i = sorted_vals[si];
                sx[orig_i] = 0.0;
                sy[orig_i] = 0.0;
                sz[orig_i] = 0.0;
                const float vol_i = vel_vol_s[si].w;
                if (vol_i < 0.0f) {
                    active_i = false;
                } else {
                    const double ws = wall_sums[orig_i];
                    const float4 pi = pos_drho_s[si];
                    pix = pi.x; piy = pi.y; piz = pi.z;
                    sum = vol_i * alpha_f + (float)ws;
                    sgx = scx = (float)wall_sums[(size_t)n_fluid + orig_i];
                    sgy = scy = (float)wall_sums[(size_t)2 * n_fluid + orig_i];
                    sgz = scz = (float)wall_sums[(size_t)3 * n_fluid + orig_i];
                }
            }
            if (__ballot_sync(0xffffffffu, active_i) == 0u) continue;

            float bmin_x = active_i ? pix :  1e30f, bmax_x = active_i ? pix : -1e30f;
            float bmin_y = active_i ? piy :  1e30f, bmax_y = active_i ? piy : -1e30f;
            float bmin_z = active_i ? piz :  1e30f, bmax_z = active_i ? piz : -1e30f;
            #pragma unroll
            for (int m = 16; m >= 1; m >>= 1) {
                bmin_x = fminf(bmin_x, __shfl_xor_sync(0xffffffffu, bmin_x, m));
                bmax_x = fmaxf(bmax_x, __shfl_xor_sync(0xffffffffu, bmax_x, m));
                bmin_y = fminf(bmin_y, __shfl_xor_sync(0xffffffffu, bmin_y, m));
                bmax_y = fmaxf(bmax_y, __shfl_xor_sync(0xffffffffu, bmax_y, m));
                bmin_z = fminf(bmin_z, __shfl_xor_sync(0xffffffffu, bmin_z, m));
                bmax_z = fmaxf(bmax_z, __shfl_xor_sync(0xffffffffu, bmax_z, m));
            }
            if (lane == 0u) {
                sm_aabb[warp_in_blk][0] = bmin_x;
                sm_aabb[warp_in_blk][1] = bmax_x;
                sm_aabb[warp_in_blk][2] = bmin_y;
                sm_aabb[warp_in_blk][3] = bmax_y;
                sm_aabb[warp_in_blk][4] = bmin_z;
                sm_aabb[warp_in_blk][5] = bmax_z;
            }
            __syncwarp();

            for (int nc = 0; nc < 27; ++nc) {
                const int dz = nc / 9 - 1;
                const int rem9 = nc - (dz + 1) * 9;
                const int dy = rem9 / 3 - 1;
                const int dx = rem9 - (dy + 1) * 3 - 1;
                int kz = sm_cell[warp_in_blk][2] + dz;
                if (PERIODIC_Z) {
                    if (kz < 0) kz += (int)nz;
                    else if (kz >= (int)nz) kz -= (int)nz;
                } else {
                    if (kz < 0 || kz >= (int)nz) continue;
                }
                const int ky = sm_cell[warp_in_blk][1] + dy;
                const int kx = sm_cell[warp_in_blk][0] + dx;
                if (ky < 0 || ky >= (int)ny || kx < 0 || kx >= (int)nx) continue;
                const unsigned int nkey = ((unsigned int)kz * ny + (unsigned int)ky) * nx + (unsigned int)kx;
                const unsigned int s0 = cell_start[nkey];
                if (s0 == 0xFFFFFFFFu) continue;
                const unsigned int s1 = cell_end[nkey];

                for (unsigned int j_base = s0; j_base < s1; j_base += 32u) {
                    const unsigned int tile_len = min(32u, s1 - j_base);
                    bool keep = false;
                    float qx = 0.f, qy = 0.f, qz = 0.f, vw = -1.f;
                    if (lane < tile_len) {
                        vw = vel_vol_s[j_base + lane].w;
                        if (vw >= 0.0f) {
                            const float4 pj = pos_drho_s[j_base + lane];
                            const int tdz = nc / 9 - 1;
                            const int trem9 = nc - (tdz + 1) * 9;
                            const int tdy = trem9 / 3 - 1;
                            const int tdx = trem9 - (tdy + 1) * 3 - 1;
                            qx = pj.x + (float)tdx * cell_f;
                            qy = pj.y + (float)tdy * cell_f;
                            qz = pj.z + (float)tdz * cell_z_f;
                            const float ex = fmaxf(sm_aabb[warp_in_blk][0] - qx, fmaxf(qx - sm_aabb[warp_in_blk][1], 0.0f));
                            const float ey = fmaxf(sm_aabb[warp_in_blk][2] - qy, fmaxf(qy - sm_aabb[warp_in_blk][3], 0.0f));
                            const float ez = fmaxf(sm_aabb[warp_in_blk][4] - qz, fmaxf(qz - sm_aabb[warp_in_blk][5], 0.0f));
                            keep = (ex * ex + ey * ey + ez * ez < r2_cull);
                        }
                    }
                    const unsigned int keep_mask = __ballot_sync(0xffffffffu, keep);
                    if (keep_mask == 0u) continue;
                    const unsigned int compact_len = __popc(keep_mask);
                    if (keep) {
                        const unsigned int dst = __popc(keep_mask & ((1u << lane) - 1u));
                        sm_pos_vol[warp_in_blk][dst] = make_float4(qx, qy, qz, vw);
                    }
                    __syncwarp();

                    if (active_i) {
                        #pragma unroll 1
                        for (unsigned int k = 0; k < compact_len; ++k) {
                            const float4 pv = sm_pos_vol[warp_in_blk][k];
                            const float ddx = pv.x - pix;
                            const float ddy = pv.y - piy;
                            const float ddz = pv.z - piz;
                            const float r2 = ddx * ddx + ddy * ddy + ddz * ddz;
                            if (r2 >= r2_max || r2 <= r2_min) continue;
                            const float r = r2 * rsqrtf(r2);
                            const float q = r * inv_h;
                            const float t = fmaxf(0.0f, 1.0f - 0.5f * q);
                            const float t3 = t * t * t;
                            const float W = alpha_f * t3 * t * (2.0f * q + 1.0f);
                            const float Vj = pv.w;
                            sum += Vj * W;
                            const float g = (-Vj) * (dw_over_r_coef * t3);
                            const float qw = W * inv_w_dp;
                            const float qq = qw * qw;
                            const float tfac = 1.0f + 0.2f * qq * qq;
                            sgx += g * ddx; sgy += g * ddy; sgz += g * ddz;
                            const float gt = g * tfac;
                            scx += gt * ddx; scy += gt * ddy; scz += gt * ddz;
                        }
                    }
                    __syncwarp();
                }
            }
            if (active_i) {
                const unsigned int orig_i = sorted_vals[si];
                const double gam = (double)sum;
                if (gam < surf_lo) continue;
                const float4 vi = vel_vol_s[si];
                const double u = sqrt((double)vi.x * (double)vi.x + (double)vi.y * (double)vi.y + (double)vi.z * (double)vi.z);
                const double D = coef_h_dt * u;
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

#define PS_LL_SHIFT_SLIM_PARAMS \
    const float4 * __restrict__ pos_drho_s, const float4 * __restrict__ vel_vol_s, \
    const unsigned int * __restrict__ sorted_vals, \
    const unsigned int * __restrict__ cell_start, const unsigned int * __restrict__ cell_end, \
    const unsigned int * __restrict__ nonempty_cells, const unsigned int * __restrict__ n_nonempty, \
    unsigned int n_fluid, unsigned int nx, unsigned int ny, unsigned int nz, \
    float cell_f, float cell_z_f, \
    const double * __restrict__ wall_sums, \
    float r2_max, float r2_cull, float r2_min, float inv_h, \
    float alpha_f, float dw_over_r_coef, float inv_w_dp, \
    double coef_h_dt, double surf_lo, double surf_hi, double max_shift, \
    double * __restrict__ sx, double * __restrict__ sy, double * __restrict__ sz
#define PS_LL_SHIFT_SLIM_ARGS \
    pos_drho_s, vel_vol_s, sorted_vals, cell_start, cell_end, nonempty_cells, n_nonempty, \
    n_fluid, nx, ny, nz, cell_f, cell_z_f, wall_sums, \
    r2_max, r2_cull, r2_min, inv_h, alpha_f, dw_over_r_coef, inv_w_dp, \
    coef_h_dt, surf_lo, surf_hi, max_shift, sx, sy, sz

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 10)
void ps_listless_shift_map_slim_f32_np(PS_LL_SHIFT_SLIM_PARAMS) {
    listless_shift_map_slim_impl<false>(PS_LL_SHIFT_SLIM_ARGS);
}

extern "C" __global__ __launch_bounds__(PS_LL_BLOCK_SIZE, 10)
void ps_listless_shift_map_slim_f32_pz(PS_LL_SHIFT_SLIM_PARAMS) {
    listless_shift_map_slim_impl<true>(PS_LL_SHIFT_SLIM_ARGS);
}
