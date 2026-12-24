// Clean multi-body FP32 exact-wall map kernels (M1-115 CUDA Kernel-Floor Sprint Lane 1, opt-in wcsph.wall_map_fast_f32).
//
// Eliminates SM_86's 1:64 FP64 ALU floor and per-body launch/DRAM overhead while keeping kernels/wall_map.cu 100% untouched.
// Compiled twice by build.rs:
//   - wall_map_fast.ptx       (single-precision maps)
//   - wall_map_fast_half.ptx  (-DPS_MAP_HALF, IEEE half-float maps)
//
// Two mandatory precision safeguards (validation/runs/M1-115/cuda_floor_sprint_design/NOTES.md §1.3):
//   Safeguard A: Single grid_place_f32 per particle-body pair shared by reach_bits and map_read_at_f32 / map_distance_at_f32 (zero dual-path fallback).
//   Safeguard B: Separable trilinear lerp (a + f * (b - a)) in map_distance_at_f32 so constant d = 3.0f (FLAT_UP_TO) cells yield exact d == 3.0f and
//                sx == sy == sz == 0.0f (0 ULP), paired with gnorm2 > 1.0e-10f.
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
#define PS_CENTRAL_FIELDS 6
#define PS_REACH_FIELDS 1u
#define PS_REACH_SLOPE 2u
#define PS_REACH_BEHIND 4u
#define PS_GUARD_MARGIN 1e-5
#define PS_MAX_WALL_BODIES 8

#ifdef PS_MAP_SPARSE
__device__ __forceinline__ size_t fast_map_node_idx(
    unsigned int x, unsigned int y, unsigned int z,
    const unsigned int *block_table, unsigned int tnx, unsigned int tny) {
    const unsigned int bx = x >> 2, by = y >> 2, bz = z >> 2;
    const unsigned int bid = block_table[(size_t)bx + (size_t)tnx * ((size_t)by + (size_t)tny * (size_t)bz)];
    return ((size_t)bid << 6) | (size_t)((x & 3u) | ((y & 3u) << 2) | ((z & 3u) << 4));
}
#endif

// By-value constant-memory pack (176 B/body dense, 192 B/body sparse; 8 bodies = 1416/1544 B in cmem[0]).
// All large-offset subtractions (grid_origin - body_origin, body_origin - map_origin) and reciprocals are computed in FP64 on the host before casting to f32.
struct WallMapBodyF32 {
    const map_value *map;
    const unsigned char *reach_bits;
    const float *central;
#ifdef PS_MAP_SPARSE
    const unsigned int *block_table;
#endif
    unsigned int nx, ny, nz;
#ifdef PS_MAP_SPARSE
    unsigned int tnx, tny;
#endif
    unsigned int bnx, bny, bnz;
    unsigned int bshift, group;
    float rel_ox, rel_oy, rel_oz;
    float mox, moy, moz;
    float inv_step, dp, inv_dp, dp_over_step;
    float r00, r01, r02;
    float r10, r11, r12;
    float r20, r21, r22;
    float wx, wy, wz;
    float alx, aly, alz;
    float wall_vnear, wall_vramp, wall_bar_r;
    float pad0, pad1;
};

struct WallMapPackF32 {
    unsigned int count;
    unsigned int pad0;
    WallMapBodyF32 bodies[PS_MAX_WALL_BODIES];
};

// Companion pack for map_guard FP64 pushback (184 B/body dense, 200 B/body sparse; 8 bodies = 1480/1608 B in cmem[0]).
struct WallMapGuardBody {
    const map_value *map;
#ifdef PS_MAP_SPARSE
    const unsigned int *block_table;
#endif
    double ox, oy, oz;
    double mx, my, mz;
    double step, dp;
    double r00, r01, r02;
    double r10, r11, r12;
    double r20, r21, r22;
    double wx, wy, wz;
    unsigned int nx, ny, nz, group;
#ifdef PS_MAP_SPARSE
    unsigned int tnx, tny;
#endif
};

struct WallMapGuardPack {
    unsigned int count;
    unsigned int pad0;
    WallMapGuardBody bodies[PS_MAX_WALL_BODIES];
};

// --- Helpers ---

__device__ __forceinline__ void grid_place_f32(float u, float inv_step, unsigned int n, unsigned int *i, float *f) {
    if (n == 1u) { *i = 0u; *f = 0.0f; return; }
    const float q = fminf(fmaxf(u * inv_step, 0.0f), (float)(n - 1u));
    unsigned int k = (unsigned int)q;
    if (k > n - 2u) k = n - 2u;
    *i = k;
    *f = q - (float)k;
}

__device__ __forceinline__ size_t reach_block_f32(unsigned int i, unsigned int n, unsigned int bn, unsigned int bshift) {
    return i == 0u ? 0u : i + 2u >= n ? (size_t)(bn - 1u) : (size_t)(1u + ((i - 1u) >> bshift));
}

__device__ __forceinline__ bool reach_hit_f32(
    const unsigned char *reach_bits,
    unsigned int ic, unsigned int jc, unsigned int kc,
    unsigned int nx, unsigned int ny, unsigned int nz,
    unsigned int bnx, unsigned int bny, unsigned int bnz, unsigned int bshift,
    unsigned int bit) {
    const size_t bi = reach_block_f32(ic, nx, bnx, bshift);
    const size_t bj = reach_block_f32(jc, ny, bny, bshift);
    const size_t bk = reach_block_f32(kc, nz, bnz, bshift);
    return (reach_bits[bi + (size_t)bnx * (bj + (size_t)bny * bk)] & bit) != 0u;
}

// Separable trilinear lerp for distance d only (0 ULP on constant cells).
__device__ __forceinline__ float map_distance_only_at_f32(
    const WallMapBodyF32 &b,
    unsigned int ic, unsigned int jc, unsigned int kc,
    float fx, float fy, float fz) {
    const unsigned int dx = (b.nx > 1u) ? 1u : 0u;
    const unsigned int dy = (b.ny > 1u) ? 1u : 0u;
    const unsigned int dz = (b.nz > 1u) ? 1u : 0u;
#ifdef PS_MAP_SPARSE
    const float d000 = PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic, jc, kc, b.block_table, b.tnx, b.tny) + 6]);
    const float d100 = dx ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic + 1u, jc, kc, b.block_table, b.tnx, b.tny) + 6]) : d000;
    const float d010 = dy ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic, jc + 1u, kc, b.block_table, b.tnx, b.tny) + 6]) : d000;
    const float d110 = (dx && dy) ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic + 1u, jc + 1u, kc, b.block_table, b.tnx, b.tny) + 6]) : (dy ? d010 : d100);
#else
    const size_t sy = (size_t)b.nx;
    const size_t sz = (size_t)b.nx * (size_t)b.ny;
    const size_t b0 = (size_t)ic + sy * (size_t)jc + sz * (size_t)kc;
    const float d000 = PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * b0 + 6]);
    const float d100 = dx ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b0 + dx) + 6]) : d000;
    const float d010 = dy ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b0 + sy) + 6]) : d000;
    const float d110 = (dx && dy) ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b0 + dx + sy) + 6]) : (dy ? d010 : d100);
#endif
    const float c00 = d000 + fx * (d100 - d000);
    const float c10 = d010 + fx * (d110 - d010);
    const float c0 = c00 + fy * (c10 - c00);
    if (!dz) return c0;
#ifdef PS_MAP_SPARSE
    const float d001 = PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic, jc, kc + 1u, b.block_table, b.tnx, b.tny) + 6]);
    const float d101 = dx ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic + 1u, jc, kc + 1u, b.block_table, b.tnx, b.tny) + 6]) : d001;
    const float d011 = dy ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic, jc + 1u, kc + 1u, b.block_table, b.tnx, b.tny) + 6]) : d001;
    const float d111 = (dx && dy) ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic + 1u, jc + 1u, kc + 1u, b.block_table, b.tnx, b.tny) + 6]) : (dy ? d011 : d101);
#else
    const size_t b1 = b0 + sz;
    const float d001 = PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * b1 + 6]);
    const float d101 = dx ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b1 + dx) + 6]) : d001;
    const float d011 = dy ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b1 + sy) + 6]) : d001;
    const float d111 = (dx && dy) ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b1 + dx + sy) + 6]) : (dy ? d011 : d101);
#endif
    const float c01 = d001 + fx * (d101 - d001);
    const float c11 = d011 + fx * (d111 - d011);
    const float c1 = c01 + fy * (c11 - c01);
    return c0 + fz * (c1 - c0);
}

// Separable trilinear lerp for distance d and dimensionless slope (sx, sy, sz) (Safeguard B).
__device__ __forceinline__ float map_distance_at_f32(
    const WallMapBodyF32 &b,
    unsigned int ic, unsigned int jc, unsigned int kc,
    float fx, float fy, float fz, float dp_over_step,
    float *sx, float *sy, float *sz) {
    const unsigned int dx = (b.nx > 1u) ? 1u : 0u;
    const unsigned int dy = (b.ny > 1u) ? 1u : 0u;
    const unsigned int dz = (b.nz > 1u) ? 1u : 0u;
#ifdef PS_MAP_SPARSE
    const float d000 = PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic, jc, kc, b.block_table, b.tnx, b.tny) + 6]);
    const float d100 = dx ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic + 1u, jc, kc, b.block_table, b.tnx, b.tny) + 6]) : d000;
    const float d010 = dy ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic, jc + 1u, kc, b.block_table, b.tnx, b.tny) + 6]) : d000;
    const float d110 = (dx && dy) ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic + 1u, jc + 1u, kc, b.block_table, b.tnx, b.tny) + 6]) : (dy ? d010 : d100);
#else
    const size_t stride_y = (size_t)b.nx;
    const size_t stride_z = (size_t)b.nx * (size_t)b.ny;
    const size_t b0 = (size_t)ic + stride_y * (size_t)jc + stride_z * (size_t)kc;
    const float d000 = PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * b0 + 6]);
    const float d100 = dx ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b0 + dx) + 6]) : d000;
    const float d010 = dy ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b0 + stride_y) + 6]) : d000;
    const float d110 = (dx && dy) ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b0 + dx + stride_y) + 6]) : (dy ? d010 : d100);
#endif
    const float c00 = d000 + fx * (d100 - d000);
    const float c10 = d010 + fx * (d110 - d010);
    const float c0 = c00 + fy * (c10 - c00);
    const float gx0 = (d100 - d000) + fy * ((d110 - d010) - (d100 - d000));
    const float gy0 = c10 - c00;
    if (!dz) {
        *sx = dx ? gx0 * dp_over_step : 0.0f;
        *sy = dy ? gy0 * dp_over_step : 0.0f;
        *sz = 0.0f;
        return c0;
    }
#ifdef PS_MAP_SPARSE
    const float d001 = PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic, jc, kc + 1u, b.block_table, b.tnx, b.tny) + 6]);
    const float d101 = dx ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic + 1u, jc, kc + 1u, b.block_table, b.tnx, b.tny) + 6]) : d001;
    const float d011 = dy ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic, jc + 1u, kc + 1u, b.block_table, b.tnx, b.tny) + 6]) : d001;
    const float d111 = (dx && dy) ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * fast_map_node_idx(ic + 1u, jc + 1u, kc + 1u, b.block_table, b.tnx, b.tny) + 6]) : (dy ? d011 : d101);
#else
    const size_t b1 = b0 + stride_z;
    const float d001 = PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * b1 + 6]);
    const float d101 = dx ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b1 + dx) + 6]) : d001;
    const float d011 = dy ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b1 + stride_y) + 6]) : d001;
    const float d111 = (dx && dy) ? PS_MAP_NUMBER(b.map[PS_MAP_FIELDS * (b1 + dx + stride_y) + 6]) : (dy ? d011 : d101);
#endif
    const float c01 = d001 + fx * (d101 - d001);
    const float c11 = d011 + fx * (d111 - d011);
    const float c1 = c01 + fy * (c11 - c01);
    const float gx1 = (d101 - d001) + fy * ((d111 - d011) - (d101 - d001));
    const float gy1 = c11 - c01;
    *sx = dx ? (gx0 + fz * (gx1 - gx0)) * dp_over_step : 0.0f;
    *sy = dy ? (gy0 + fz * (gy1 - gy0)) * dp_over_step : 0.0f;
    *sz = (c1 - c0) * dp_over_step;
    return c0 + fz * (c1 - c0);
}

struct WallAtF32 {
    float s, gx, gy, gz, l, m, d, cx_t, cy_t, cz_t, most;
};

template <bool NEED_M>
__device__ __forceinline__ void map_read_at_rates_f32(
    const WallMapBodyF32 &b,
    unsigned int ic, unsigned int jc, unsigned int kc,
    float fx, float fy, float fz,
    float px_g, float py_g, float pz_g,
    float gx_f, float gy_f, float gz_f, float reach_f,
    WallAtF32 *o) {
    float a_bg, b_bg, c_bg;
    {
        const float bx = px_g + b.rel_ox;
        const float by = py_g + b.rel_oy;
        const float bz = pz_g + b.rel_oz;
        const float vwx = b.wy * bz - b.wz * by;
        const float vwy = b.wz * bx - b.wx * bz;
        const float vwz = b.wx * by - b.wy * bx;
        const float bgx = gx_f - (b.aly * bz - b.alz * by + b.wy * vwz - b.wz * vwy);
        const float bgy = gy_f - (b.alz * bx - b.alx * bz + b.wz * vwx - b.wx * vwz);
        const float bgz = gz_f - (b.alx * by - b.aly * bx + b.wx * vwy - b.wy * vwx);
        a_bg = b.r00 * bgx + b.r10 * bgy + b.r20 * bgz;
        b_bg = b.r01 * bgx + b.r11 * bgy + b.r21 * bgz;
        c_bg = b.r02 * bgx + b.r12 * bgy + b.r22 * bgz;
    }
    float v0 = 0.0f, v1 = 0.0f, v2 = 0.0f, v3 = 0.0f, v4 = 0.0f, v5 = 0.0f, v6 = 0.0f;
    float tp = 0.0f, tq = 0.0f, ts = 0.0f;
    #pragma unroll 1
    for (int q = 0; q < 8; ++q) {
        const unsigned int bx = (unsigned int)(q & 1);
        const unsigned int by = (unsigned int)((q >> 1) & 1);
        const unsigned int bz = (unsigned int)(q >> 2);
        if ((bx && b.nx == 1u) || (by && b.ny == 1u) || (bz && b.nz == 1u)) continue;
        const float w = (bx ? fx : (1.0f - fx)) * (by ? fy : (1.0f - fy)) * (bz ? fz : (1.0f - fz));
#ifdef PS_MAP_SPARSE
        const map_value *node = b.map + PS_MAP_FIELDS * fast_map_node_idx(ic + bx, jc + by, kc + bz, b.block_table, b.tnx, b.tny);
#else
        const map_value *node = b.map + PS_MAP_FIELDS * ((size_t)(ic + bx) + (size_t)b.nx * ((size_t)(jc + by) + (size_t)b.ny * (size_t)(kc + bz)));
#endif
        v0 += w * PS_MAP_NUMBER(node[0]);
        v1 += w * PS_MAP_NUMBER(node[1]);
        v2 += w * PS_MAP_NUMBER(node[2]);
        v3 += w * PS_MAP_NUMBER(node[3]);
        v4 += w * PS_MAP_NUMBER(node[4]);
        if (NEED_M) v5 += w * PS_MAP_NUMBER(node[5]);
        v6 += w * PS_MAP_NUMBER(node[6]);
        const float t0 = PS_MAP_NUMBER(node[7]);
        const float t1 = PS_MAP_NUMBER(node[8]);
        const float t2 = PS_MAP_NUMBER(node[9]);
        const float t3 = PS_MAP_NUMBER(node[10]);
        const float t4 = PS_MAP_NUMBER(node[11]);
        const float t5 = PS_MAP_NUMBER(node[12]);
        tp += w * (t0 * a_bg + t1 * b_bg + t2 * c_bg);
        tq += w * (t1 * a_bg + t3 * b_bg + t4 * c_bg);
        ts += w * (t2 * a_bg + t4 * b_bg + t5 * c_bg);
    }
    const float u = b.inv_dp;
    const float gx = v1 * u, gy = v2 * u, gz = v3 * u;
    o->s = v0;
    o->gx = b.r00 * gx + b.r01 * gy + b.r02 * gz;
    o->gy = b.r10 * gx + b.r11 * gy + b.r12 * gz;
    o->gz = b.r20 * gx + b.r21 * gy + b.r22 * gz;
    o->l = v4 * u * u;
    o->m = NEED_M ? (v5 * u) : 0.0f;
    o->d = v6 * b.dp;
    o->cx_t = b.r00 * tp + b.r01 * tq + b.r02 * ts;
    o->cy_t = b.r10 * tp + b.r11 * tq + b.r12 * ts;
    o->cz_t = b.r20 * tp + b.r21 * tq + b.r22 * ts;
    o->most = sqrtf(a_bg * a_bg + b_bg * b_bg + c_bg * c_bg) * reach_f;
}

__device__ __forceinline__ void map_read_at_4_f32(
    const WallMapBodyF32 &b,
    unsigned int ic, unsigned int jc, unsigned int kc,
    float fx, float fy, float fz,
    float *os, float *ogx, float *ogy, float *ogz) {
    float v0 = 0.0f, v1 = 0.0f, v2 = 0.0f, v3 = 0.0f;
    const float wx0 = 1.0f - fx, wy0 = 1.0f - fy, wz0 = 1.0f - fz;
#ifdef PS_MAP_SPARSE
    #pragma unroll 1
#else
    #pragma unroll
#endif
    for (int q = 0; q < 8; ++q) {
        const unsigned int bx = (unsigned int)(q & 1);
        const unsigned int by = (unsigned int)((q >> 1) & 1);
        const unsigned int bz = (unsigned int)(q >> 2);
        if ((bx && b.nx == 1u) || (by && b.ny == 1u) || (bz && b.nz == 1u)) continue;
        const float w = (bx ? fx : wx0) * (by ? fy : wy0) * (bz ? fz : wz0);
#ifdef PS_MAP_SPARSE
        const map_value *node = b.map + PS_MAP_FIELDS * fast_map_node_idx(ic + bx, jc + by, kc + bz, b.block_table, b.tnx, b.tny);
#else
        const map_value *node = b.map + PS_MAP_FIELDS * ((size_t)(ic + bx) + (size_t)b.nx * ((size_t)(jc + by) + (size_t)b.ny * (size_t)(kc + bz)));
#endif
        v0 += w * PS_MAP_NUMBER(node[0]);
        v1 += w * PS_MAP_NUMBER(node[1]);
        v2 += w * PS_MAP_NUMBER(node[2]);
        v3 += w * PS_MAP_NUMBER(node[3]);
    }
    const float u = b.inv_dp;
    const float gx = v1 * u, gy = v2 * u, gz = v3 * u;
    *os = v0;
    *ogx = b.r00 * gx + b.r01 * gy + b.r02 * gz;
    *ogy = b.r10 * gx + b.r11 * gy + b.r12 * gz;
    *ogz = b.r20 * gx + b.r21 * gy + b.r22 * gz;
}

__device__ __forceinline__ void map_read_at_drho_f32(
    const WallMapBodyF32 &b,
    unsigned int ic, unsigned int jc, unsigned int kc,
    float fx, float fy, float fz, int need_d,
    float *ogx, float *ogy, float *ogz, float *ol, float *od) {
    float v1 = 0.0f, v2 = 0.0f, v3 = 0.0f, v4 = 0.0f, v6 = 0.0f;
    const float wx0 = 1.0f - fx, wy0 = 1.0f - fy, wz0 = 1.0f - fz;
    #pragma unroll 1
    for (int q = 0; q < 8; ++q) {
        const unsigned int bx = (unsigned int)(q & 1);
        const unsigned int by = (unsigned int)((q >> 1) & 1);
        const unsigned int bz = (unsigned int)(q >> 2);
        if ((bx && b.nx == 1u) || (by && b.ny == 1u) || (bz && b.nz == 1u)) continue;
        const float w = (bx ? fx : wx0) * (by ? fy : wy0) * (bz ? fz : wz0);
#ifdef PS_MAP_SPARSE
        const map_value *node = b.map + PS_MAP_FIELDS * fast_map_node_idx(ic + bx, jc + by, kc + bz, b.block_table, b.tnx, b.tny);
#else
        const map_value *node = b.map + PS_MAP_FIELDS * ((size_t)(ic + bx) + (size_t)b.nx * ((size_t)(jc + by) + (size_t)b.ny * (size_t)(kc + bz)));
#endif
        v1 += w * PS_MAP_NUMBER(node[1]);
        v2 += w * PS_MAP_NUMBER(node[2]);
        v3 += w * PS_MAP_NUMBER(node[3]);
        v4 += w * PS_MAP_NUMBER(node[4]);
        if (need_d) v6 += w * PS_MAP_NUMBER(node[6]);
    }
    const float u = b.inv_dp;
    const float gx = v1 * u, gy = v2 * u, gz = v3 * u;
    *ogx = b.r00 * gx + b.r01 * gy + b.r02 * gz;
    *ogy = b.r10 * gx + b.r11 * gy + b.r12 * gz;
    *ogz = b.r20 * gx + b.r21 * gy + b.r22 * gz;
    *ol = v4 * u * u;
    *od = v6 * b.dp;
}

__device__ __forceinline__ void central_read_at_f32(
    const WallMapBodyF32 &b,
    unsigned int ic, unsigned int jc, unsigned int kc,
    float fx, float fy, float fz,
    float *t) {
    #pragma unroll
    for (int e = 0; e < PS_CENTRAL_FIELDS; ++e) t[e] = 0.0f;
    const float wx0 = 1.0f - fx, wy0 = 1.0f - fy, wz0 = 1.0f - fz;
    #pragma unroll
    for (int q = 0; q < 8; ++q) {
        const unsigned int bx = (unsigned int)(q & 1);
        const unsigned int by = (unsigned int)((q >> 1) & 1);
        const unsigned int bz = (unsigned int)(q >> 2);
        if ((bx && b.nx == 1u) || (by && b.ny == 1u) || (bz && b.nz == 1u)) continue;
        const float w = (bx ? fx : wx0) * (by ? fy : wy0) * (bz ? fz : wz0);
#ifdef PS_MAP_SPARSE
        const float *node = b.central + PS_CENTRAL_FIELDS * fast_map_node_idx(ic + bx, jc + by, kc + bz, b.block_table, b.tnx, b.tny);
#else
        const float *node = b.central + PS_CENTRAL_FIELDS * ((size_t)(ic + bx) + (size_t)b.nx * ((size_t)(jc + by) + (size_t)b.ny * (size_t)(kc + bz)));
#endif
        #pragma unroll
        for (int e = 0; e < PS_CENTRAL_FIELDS; ++e) t[e] += w * node[e];
    }
    const float u2 = b.inv_dp * b.inv_dp;
    #pragma unroll
    for (int e = 0; e < PS_CENTRAL_FIELDS; ++e) t[e] *= u2;
}

__device__ __forceinline__ void tensor_times_f32(
    const float *t, float bx, float by, float bz,
    float r00, float r01, float r02,
    float r10, float r11, float r12,
    float r20, float r21, float r22,
    float *cx, float *cy, float *cz) {
    const float a = r00 * bx + r10 * by + r20 * bz;
    const float b = r01 * bx + r11 * by + r21 * bz;
    const float c = r02 * bx + r12 * by + r22 * bz;
    const float p = t[0] * a + t[1] * b + t[2] * c;
    const float q = t[1] * a + t[3] * b + t[4] * c;
    const float s = t[2] * a + t[4] * b + t[5] * c;
    *cx = r00 * p + r01 * q + r02 * s;
    *cy = r10 * p + r11 * q + r12 * s;
    *cz = r20 * p + r21 * q + r22 * s;
}

__device__ __forceinline__ void body_record_f32(
    unsigned int i, unsigned int group, const double *f,
    unsigned int cap, unsigned int *count, unsigned int *key, double *load) {
    unsigned int s = atomicAdd(count, 1u);
    if (s >= cap) return;
    key[2 * (size_t)s] = i;
    key[2 * (size_t)s + 1] = group;
    #pragma unroll
    for (int q = 0; q < 6; ++q) load[6 * (size_t)s + q] = f[q];
}

// (Bodies are accessed directly via `#pragma unroll` over `bi = 0..PS_MAX_WALL_BODIES` so every
// `pack.bodies[bi].field` stays a direct cmem[0] LDC load with 0 B stack and 0 register copy.)

// ============================================================================
// 1. Multi-Body Pass-1 Rates Kernel (sorted order, L2-hot pos_drho_s)
// ============================================================================

#define PS_FAST_RATES_PARAMS \
    const float4 * __restrict__ pos_drho_s, \
    const float4 * __restrict__ vel_vol_s, \
    const unsigned int * __restrict__ sorted_keys, \
    const unsigned int * __restrict__ sorted_vals, \
    unsigned int n_fluid, unsigned int grid_nx, unsigned int grid_ny, \
    float cell_f, float cell_z_f, \
    double grid_ox, double grid_oy, double grid_oz, double cell_d, double cell_z_d, double period_z, \
    WallMapPackF32 pack, \
    float gx_f, float gy_f, float gz_f, \
    float reach_f, double mass_d, float rho0_f, float c0_f, float inv_c0_f, float c02_f, float mu_f, \
    int limiter, int wall_inward_damping, int corner_exact_normal, int corner_convex_only, \
    int wall_pclamp, int pfloor_on, float pfloor_f, \
    int wall_vdens, float wall_vmach_f, float wall_bar_k_f, int wall_bar_p, float wall_bar_damp_f, \
    int pinch_relief, \
    const double * __restrict__ ksum, float floor_below_f, int by_body, \
    double * __restrict__ ax, double * __restrict__ ay, double * __restrict__ az, double * __restrict__ drho, \
    double * __restrict__ wall_load, unsigned int * __restrict__ body_owner, \
    unsigned int shared_cap, unsigned int * __restrict__ shared_count, \
    unsigned int * __restrict__ shared_key, double * __restrict__ shared_load

#define PS_FAST_RATES_ARGS \
    pos_drho_s, vel_vol_s, sorted_keys, sorted_vals, n_fluid, grid_nx, grid_ny, cell_f, cell_z_f, \
    grid_ox, grid_oy, grid_oz, cell_d, cell_z_d, period_z, pack, \
    gx_f, gy_f, gz_f, reach_f, mass_d, rho0_f, c0_f, inv_c0_f, c02_f, mu_f, \
    limiter, wall_inward_damping, corner_exact_normal, corner_convex_only, \
    wall_pclamp, pfloor_on, pfloor_f, wall_vdens, wall_vmach_f, wall_bar_k_f, wall_bar_p, wall_bar_damp_f, \
    pinch_relief, \
    ksum, floor_below_f, by_body, ax, ay, az, drho, wall_load, body_owner, \
    shared_cap, shared_count, shared_key, shared_load

template <bool WRITE_DRHO, bool RECORD_LOADS, bool CENTRAL>
__device__ __forceinline__ void wall_map_rates_multi_f32_impl(PS_FAST_RATES_PARAMS) {
    const unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n_fluid) return;
    const float4 p_cell = pos_drho_s[s];
    const unsigned int key = sorted_keys[s];
    const unsigned int nxy = grid_nx * grid_ny;
    const unsigned int cz = key / nxy;
    const unsigned int rem = key - cz * nxy;
    const unsigned int cy = rem / grid_nx;
    const unsigned int cx = rem - cy * grid_nx;
    const float px_g = (float)cx * cell_f + p_cell.x;
    const float py_g = (float)cy * cell_f + p_cell.y;
    const float pz_g = (float)cz * cell_z_f + p_cell.z;

    float w_pinch = 0.0f;
    float pinch_gvx = 0.0f, pinch_gvy = 0.0f, pinch_gvz = 0.0f;
    float pinch_gsum = 0.0f;
    float pinch_qwx = 0.0f, pinch_qwy = 0.0f, pinch_qwz = 0.0f;
    float pinch_msum = 0.0f;
    float dr_vel_raw = 0.0f, dr_cav_acc = 0.0f;
    if (pinch_relief && pack.count > 1u) {
        unsigned int active_cnt = 0u;
        float gvx = 0.0f, gvy = 0.0f, gvz = 0.0f, gsum = 0.0f;
        #pragma unroll 1
        for (unsigned int bi = 0u; bi < pack.count; ++bi) {
            const WallMapBodyF32 &b = pack.bodies[bi];
            const float bx0 = px_g + b.rel_ox;
            const float by0 = py_g + b.rel_oy;
            const float bz0 = pz_g + b.rel_oz;
            const float ux = b.mox + (b.r00 * bx0 + b.r10 * by0 + b.r20 * bz0);
            const float uy = b.moy + (b.r01 * bx0 + b.r11 * by0 + b.r21 * bz0);
            const float uz = b.moz + (b.r02 * bx0 + b.r12 * by0 + b.r22 * bz0);
            unsigned int ic, jc, kc;
            float fx, fy, fz;
            grid_place_f32(ux, b.inv_step, b.nx, &ic, &fx);
            grid_place_f32(uy, b.inv_step, b.ny, &jc, &fy);
            grid_place_f32(uz, b.inv_step, b.nz, &kc, &fz);
            if (!reach_hit_f32(b.reach_bits, ic, jc, kc, b.nx, b.ny, b.nz, b.bnx, b.bny, b.bnz, b.bshift, PS_REACH_FIELDS)) continue;
            float wgx, wgy, wgz, wl, wd;
            map_read_at_drho_f32(b, ic, jc, kc, fx, fy, fz, 0, &wgx, &wgy, &wgz, &wl, &wd);
            if (!(wl > 0.0f)) continue;
            const float gmag = sqrtf(wgx * wgx + wgy * wgy + wgz * wgz);
            if (gmag > 0.0f) {
                gvx += wgx; gvy += wgy; gvz += wgz;
                gsum += gmag;
                active_cnt += 1u;
            }
        }
        if (active_cnt >= 2u && gsum > 0.0f) {
            const float gvec_mag = sqrtf(gvx * gvx + gvy * gvy + gvz * gvz);
            const float phi_pinch = 1.0f - gvec_mag / gsum;
            w_pinch = fminf(fmaxf((phi_pinch - 0.35f) / 0.30f, 0.0f), 1.0f);
            if (WRITE_DRHO) {
                pinch_gvx = gvx; pinch_gvy = gvy; pinch_gvz = gvz; pinch_gsum = gsum;
            }
        }
    }

    float acc_x = 0.0f, acc_y = 0.0f, acc_z = 0.0f;
    float dr_acc = 0.0f;

    #pragma unroll
    for (unsigned int bi = 0u; bi < PS_MAX_WALL_BODIES; ++bi) {
        if (bi >= pack.count) break;
        const WallMapBodyF32 &b = pack.bodies[bi];
        unsigned int ic, jc, kc;
        float fx, fy, fz;
        {
            const float bx0 = px_g + b.rel_ox;
            const float by0 = py_g + b.rel_oy;
            const float bz0 = pz_g + b.rel_oz;
            const float ux = b.mox + (b.r00 * bx0 + b.r10 * by0 + b.r20 * bz0);
            const float uy = b.moy + (b.r01 * bx0 + b.r11 * by0 + b.r21 * bz0);
            const float uz = b.moz + (b.r02 * bx0 + b.r12 * by0 + b.r22 * bz0);
            grid_place_f32(ux, b.inv_step, b.nx, &ic, &fx);
            grid_place_f32(uy, b.inv_step, b.ny, &jc, &fy);
            grid_place_f32(uz, b.inv_step, b.nz, &kc, &fz);
        }
        if (!reach_hit_f32(b.reach_bits, ic, jc, kc, b.nx, b.ny, b.nz, b.bnx, b.bny, b.bnz, b.bshift, PS_REACH_FIELDS)) continue;

        if (vel_vol_s[s].w < 0.0f) return;

        WallAtF32 w;
        map_read_at_rates_f32<WRITE_DRHO>(b, ic, jc, kc, fx, fy, fz, px_g, py_g, pz_g, gx_f, gy_f, gz_f, reach_f, &w);
        if (!(w.l > 0.0f)) continue;

        const float4 vi = vel_vol_s[s];
        const float drho_p = pos_drho_s[s].w;
        const unsigned int orig_i = sorted_vals[s];
        const bool thin = (floor_below_f > 0.0f) && ((float)ksum[orig_i] < floor_below_f);
        const float bx = px_g + b.rel_ox;
        const float by = py_g + b.rel_oy;
        const float bz = pz_g + b.rel_oz;
        const float rx = vi.x - (b.wy * bz - b.wz * by);
        const float ry = vi.y - (b.wz * bx - b.wx * bz);
        const float rz = vi.z - (b.wx * by - b.wy * bx);
        const float ri = rho0_f + drho_p;
        const float p = c02_f * drho_p;
        const float k_visc = 4.0f * mu_f / ri;
        float fx_a, fy_a, fz_a;
        if (CENTRAL) {
            float tc[PS_CENTRAL_FIELDS], qx, qy, qz;
            central_read_at_f32(b, ic, jc, kc, fx, fy, fz, tc);
            tensor_times_f32(tc, rx, ry, rz, b.r00, b.r01, b.r02, b.r10, b.r11, b.r12, b.r20, b.r21, b.r22, &qx, &qy, &qz);
            const float k5 = 5.0f * k_visc;
            fx_a = -k5 * qx; fy_a = -k5 * qy; fz_a = -k5 * qz;
        } else {
            fx_a = -k_visc * (w.l * rx - (b.wy * w.gz - b.wz * w.gy));
            fy_a = -k_visc * (w.l * ry - (b.wz * w.gx - b.wx * w.gz));
            fz_a = -k_visc * (w.l * rz - (b.wx * w.gy - b.wy * w.gx));
        }
        const float into = rx * w.gx + ry * w.gy + rz * w.gz;
        const float size2 = w.gx * w.gx + w.gy * w.gy + w.gz * w.gz;
        const float size = sqrtf(size2);
        const float u_in = size > 0.0f ? into / size : 0.0f;
        const float pm = p + (size > 0.0f ? ri * fminf(fmaxf((w.gx * w.cx_t + w.gy * w.cy_t + w.gz * w.cz_t) / size2, -w.most), w.most) : 0.0f);
        const float pw = ((wall_pclamp || thin) && pm < 0.0f) ? 0.0f : pm;

        if (WRITE_DRHO) {
            const float ramp = (b.wall_vramp > 0.0f) ? fminf(fmaxf(1.0f - w.d / b.wall_vramp, 0.0f), 1.0f) : 0.0f;
            const float impact = (b.wall_vnear > 0.0f && w.d < b.wall_vnear && u_in > wall_vmach_f * c0_f) ? 1.0f : 0.0f;
            const float vfac = wall_vdens ? (1.0f + fmaxf(ramp, impact)) : 2.0f;
            if (!pinch_relief) {
                dr_acc += vfac * ri * into - (pm - pw) * inv_c0_f * w.m;
            } else {
                float pw_eff = pfloor_on ? fmaxf(pw, pfloor_f) : pw;
                if (thin) pw_eff = fmaxf(pw_eff, 0.0f);
                dr_vel_raw += vfac * ri * into;
                dr_cav_acc -= (pm - pw_eff) * inv_c0_f * w.m;
                if (w_pinch > 0.0f) {
                    const float vwx_b = b.wy * bz - b.wz * by;
                    const float vwy_b = b.wz * bx - b.wx * bz;
                    const float vwz_b = b.wx * by - b.wy * bx;
                    pinch_qwx += size * vwx_b;
                    pinch_qwy += size * vwy_b;
                    pinch_qwz += size * vwz_b;
                    pinch_msum += w.m;
                }
            }
        }

        float a_p = p, b_p = pw;
        if (pfloor_on) { a_p = fmaxf(a_p, pfloor_f); b_p = fmaxf(b_p, pfloor_f); }
        if (thin) { a_p = fmaxf(a_p, 0.0f); b_p = fmaxf(b_p, 0.0f); }
        const float on = (b_p > pm) ? 0.0f : 1.0f;
        if (on != 0.0f) b_p = p;
        if (pinch_relief && w_pinch > 0.0f && b_p > 0.0f) {
            b_p *= (1.0f - w_pinch);
        }
        float dp_bar = 0.0f;
        if (b.wall_bar_r > 0.0f && w.d < b.wall_bar_r) {
            const float sb = 1.0f - fmaxf(w.d, 0.0f) / b.wall_bar_r;
            const float sb2 = sb * sb;
            dp_bar = wall_bar_k_f * rho0_f * c02_f * ((wall_bar_p == 3) ? (sb2 * sb) : sb2);
            if (u_in > 0.0f && wall_bar_damp_f > 0.0f) dp_bar += wall_bar_damp_f * ri * c0_f * u_in * sb2;
        }
        if (pinch_relief && w_pinch < 1.0f) {
            const float d_dp = w.d * b.inv_dp;
            if (d_dp < 0.45f) {
                const float s_c = fminf(fmaxf((d_dp - 0.15f) * (1.0f / 0.30f), 0.0f), 1.0f);
                const float s_eff = 1.0f - (1.0f - w_pinch) * (1.0f - s_c);
                if (a_p < 0.0f) a_p *= s_eff;
                if (b_p < 0.0f) b_p *= s_eff;
                if (d_dp < 0.35f) {
                    const float s_bar = 1.0f - fmaxf(d_dp, 0.0f) * (1.0f / 0.35f);
                    dp_bar += (1.0f - w_pinch) * (0.001f * rho0_f * c02_f * s_bar * s_bar + 0.35f * ri * c0_f * fmaxf(u_in, 0.0f) * s_bar);
                }
            }
        }
        const float du = 2.0f * u_in;
        const float beta = limiter
            ? (wall_inward_damping ? (du > 0.0f ? 1.0f : 0.0f) : fminf(3.0f * fmaxf(du, 0.0f) * inv_c0_f, 1.0f))
            : 1.0f;
        const float push = -(a_p + b_p + 2.0f * dp_bar + beta * ri * c0_f * du) / ri;
        float pgx = w.gx, pgy = w.gy, pgz = w.gz;
        if (corner_exact_normal && size > 0.0f && push < 0.0f) {
            bool allow_corner = true;
            if (corner_convex_only) {
                const float s_rel = fminf(fmaxf(1.0f - w.d / reach_f, 0.0f), 1.0f);
                const float s2 = s_rel * s_rel;
                const float s6 = s2 * s2 * s2;
                const float s_flat = 0.5f * s6 * (7.0f - 9.0f * s_rel + 3.0f * s2);
                allow_corner = (w.s < 0.95f * s_flat);
            }
            if (allow_corner) {
                float dgx, dgy, dgz;
                map_distance_at_f32(b, ic, jc, kc, fx, fy, fz, b.dp_over_step, &dgx, &dgy, &dgz);
                const float gnorm2 = dgx * dgx + dgy * dgy + dgz * dgz;
                if (gnorm2 > 1.0e-10f) {
                    const float inv_g = rsqrtf(gnorm2);
                    const float nx_e = (b.r00 * dgx + b.r01 * dgy + b.r02 * dgz) * inv_g;
                    const float ny_e = (b.r10 * dgx + b.r11 * dgy + b.r12 * dgz) * inv_g;
                    const float nz_e = (b.r20 * dgx + b.r21 * dgy + b.r22 * dgz) * inv_g;
                    const float cos_theta = -(w.gx * nx_e + w.gy * ny_e + w.gz * nz_e) / size;
                    if (cos_theta < 0.98f) {
                        const float scale = -size / fmaxf(cos_theta, 0.5f);
                        pgx = scale * nx_e;
                        pgy = scale * ny_e;
                        pgz = scale * nz_e;
                    }
                }
            }
        }
        const float px_a = push * pgx - on * w.cx_t;
        const float py_a = push * pgy - on * w.cy_t;
        const float pz_a = push * pgz - on * w.cz_t;
        acc_x += px_a + fx_a;
        acc_y += py_a + fy_a;
        acc_z += pz_a + fz_a;

        if (RECORD_LOADS) {
            const double e = (!CENTRAL && size > 0.0f) ? (double)(w.d / size) : 0.0;
            const double X = grid_ox + ((double)cx * cell_d + (double)p_cell.x);
            const double Y = grid_oy + ((double)cy * cell_d + (double)p_cell.y);
            double Z = grid_oz + ((double)cz * cell_z_d + (double)p_cell.z);
            if (period_z > 0.0) Z -= period_z * floor(Z / period_z);
            const double sx_l = X + e * (double)w.gx;
            const double sy_l = Y + e * (double)w.gy;
            const double sz_l = Z + e * (double)w.gz;
            const double Px = -mass_d * (double)px_a, Py = -mass_d * (double)py_a, Pz = -mass_d * (double)pz_a;
            const double Fx = -mass_d * (double)fx_a, Fy = -mass_d * (double)fy_a, Fz = -mass_d * (double)fz_a;
            const double f[6] = {
                Px + Fx, Py + Fy, Pz + Fz,
                Y * Pz - Z * Py + sy_l * Fz - sz_l * Fy,
                Z * Px - X * Pz + sz_l * Fx - sx_l * Fz,
                X * Py - Y * Px + sx_l * Fy - sy_l * Fx
            };
            double *row = wall_load + (b.group ? (size_t)6 * n_fluid : 0) + orig_i;
            if (by_body && b.group) {
                const unsigned int own = body_owner[orig_i];
                if (own == 0u) body_owner[orig_i] = b.group;
                else if (own != b.group) {
                    if (own != PS_SHARED) {
                        double g[6];
                        #pragma unroll
                        for (int q = 0; q < 6; ++q) g[q] = row[(size_t)q * n_fluid];
                        body_record_f32(orig_i, own, g, shared_cap, shared_count, shared_key, shared_load);
                        body_owner[orig_i] = PS_SHARED;
                    }
                    body_record_f32(orig_i, b.group, f, shared_cap, shared_count, shared_key, shared_load);
                }
            }
            #pragma unroll
            for (int q = 0; q < 6; ++q) row[(size_t)q * n_fluid] += f[q];
        }
    }

    if (WRITE_DRHO && pinch_relief) {
        if (w_pinch > 0.0f && pinch_gsum > 0.0f) {
            const float4 vi = vel_vol_s[s];
            const float drho_p = p_cell.w;
            const float ri = rho0_f + drho_p;
            const float p = c02_f * drho_p;
            const float inv_gs = 1.0f / pinch_gsum;
            const float dr_net = ri * ((vi.x - pinch_qwx * inv_gs) * pinch_gvx
                                     + (vi.y - pinch_qwy * inv_gs) * pinch_gvy
                                     + (vi.z - pinch_qwz * inv_gs) * pinch_gvz);
            dr_acc = (1.0f - w_pinch) * dr_vel_raw + w_pinch * dr_net + dr_cav_acc - w_pinch * (p * inv_c0_f) * pinch_msum;
        } else {
            dr_acc = dr_vel_raw + dr_cav_acc;
        }
    }

    if (acc_x != 0.0f || acc_y != 0.0f || acc_z != 0.0f || (WRITE_DRHO && dr_acc != 0.0f)) {
        const unsigned int orig_i = sorted_vals[s];
        ax[orig_i] += (double)acc_x;
        ay[orig_i] += (double)acc_y;
        az[orig_i] += (double)acc_z;
        if (WRITE_DRHO) drho[orig_i] += (double)dr_acc;
    }
}

extern "C" __global__ __launch_bounds__(256, 4) void ps_wall_map_rates_multi_f32_000(PS_FAST_RATES_PARAMS) { wall_map_rates_multi_f32_impl<false, false, false>(PS_FAST_RATES_ARGS); }
#ifdef PS_MAP_SPARSE
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_multi_f32_100(PS_FAST_RATES_PARAMS) { wall_map_rates_multi_f32_impl<true,  false, false>(PS_FAST_RATES_ARGS); }
#else
extern "C" __global__ __launch_bounds__(256, 4) void ps_wall_map_rates_multi_f32_100(PS_FAST_RATES_PARAMS) { wall_map_rates_multi_f32_impl<true,  false, false>(PS_FAST_RATES_ARGS); }
#endif
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_multi_f32_010(PS_FAST_RATES_PARAMS) { wall_map_rates_multi_f32_impl<false, true,  false>(PS_FAST_RATES_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_multi_f32_110(PS_FAST_RATES_PARAMS) { wall_map_rates_multi_f32_impl<true,  true,  false>(PS_FAST_RATES_ARGS); }
extern "C" __global__ __launch_bounds__(256, 4) void ps_wall_map_rates_multi_f32_001(PS_FAST_RATES_PARAMS) { wall_map_rates_multi_f32_impl<false, false, true>(PS_FAST_RATES_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_multi_f32_101(PS_FAST_RATES_PARAMS) { wall_map_rates_multi_f32_impl<true,  false, true>(PS_FAST_RATES_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_multi_f32_011(PS_FAST_RATES_PARAMS) { wall_map_rates_multi_f32_impl<false, true,  true>(PS_FAST_RATES_ARGS); }
extern "C" __global__ __launch_bounds__(256, 3) void ps_wall_map_rates_multi_f32_111(PS_FAST_RATES_PARAMS) { wall_map_rates_multi_f32_impl<true,  true,  true>(PS_FAST_RATES_ARGS); }

// ============================================================================
// 2. Multi-Body Pass-2 Density-Rate Kernel (sorted order, slim 4/5-field fast path)
// ============================================================================

#define PS_FAST_DRHO_PARAMS \
    const float4 * __restrict__ pos_drho_s, \
    const float4 * __restrict__ vel_vol_s, \
    const unsigned int * __restrict__ sorted_keys, \
    const unsigned int * __restrict__ sorted_vals, \
    unsigned int n_fluid, unsigned int grid_nx, unsigned int grid_ny, \
    float cell_f, float cell_z_f, \
    WallMapPackF32 pack, \
    float gx_f, float gy_f, float gz_f, \
    float reach_f, float rho0_f, float c0_f, float inv_c0_f, float c02_f, \
    int wall_pclamp, int pfloor_on, float pfloor_f, int wall_vdens, float wall_vmach_f, \
    int pinch_relief, \
    const double * __restrict__ ksum, float floor_below_f, \
    double * __restrict__ drho

#define PS_FAST_DRHO_ARGS \
    pos_drho_s, vel_vol_s, sorted_keys, sorted_vals, n_fluid, grid_nx, grid_ny, cell_f, cell_z_f, pack, \
    gx_f, gy_f, gz_f, reach_f, rho0_f, c0_f, inv_c0_f, c02_f, wall_pclamp, pfloor_on, pfloor_f, wall_vdens, wall_vmach_f, \
    pinch_relief, ksum, floor_below_f, drho

template <bool NEED_PRESSURE_CLAMP>
__device__ __forceinline__ void wall_map_drho_multi_f32_impl(PS_FAST_DRHO_PARAMS) {
    const unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n_fluid) return;
    const float4 p_cell = pos_drho_s[s];
    const unsigned int key = sorted_keys[s];
    const unsigned int nxy = grid_nx * grid_ny;
    const unsigned int cz = key / nxy;
    const unsigned int rem = key - cz * nxy;
    const unsigned int cy = rem / grid_nx;
    const unsigned int cx = rem - cy * grid_nx;
    const float px_g = (float)cx * cell_f + p_cell.x;
    const float py_g = (float)cy * cell_f + p_cell.y;
    const float pz_g = (float)cz * cell_z_f + p_cell.z;
    const float drho_p = p_cell.w;

    bool any_hit = false;
    float dr_acc = 0.0f;
    float dr_vel_raw = 0.0f, dr_cav_acc = 0.0f;
    float gvx = 0.0f, gvy = 0.0f, gvz = 0.0f, gsum = 0.0f;
    float qwx = 0.0f, qwy = 0.0f, qwz = 0.0f, msum = 0.0f;
    unsigned int active_cnt = 0u;

    #pragma unroll
    for (unsigned int bi = 0u; bi < PS_MAX_WALL_BODIES; ++bi) {
        if (bi >= pack.count) break;
        const WallMapBodyF32 &b = pack.bodies[bi];
        const float bx = px_g + b.rel_ox;
        const float by = py_g + b.rel_oy;
        const float bz = pz_g + b.rel_oz;
        const float ux = b.mox + (b.r00 * bx + b.r10 * by + b.r20 * bz);
        const float uy = b.moy + (b.r01 * bx + b.r11 * by + b.r21 * bz);
        const float uz = b.moz + (b.r02 * bx + b.r12 * by + b.r22 * bz);
        unsigned int ic, jc, kc;
        float fx, fy, fz;
        grid_place_f32(ux, b.inv_step, b.nx, &ic, &fx);
        grid_place_f32(uy, b.inv_step, b.ny, &jc, &fy);
        grid_place_f32(uz, b.inv_step, b.nz, &kc, &fz);
        if (!reach_hit_f32(b.reach_bits, ic, jc, kc, b.nx, b.ny, b.nz, b.bnx, b.bny, b.bnz, b.bshift, PS_REACH_FIELDS)) continue;

        const float4 vi = vel_vol_s[s];
        if (vi.w < 0.0f) return;

        const float vwx = b.wy * bz - b.wz * by;
        const float vwy = b.wz * bx - b.wx * bz;
        const float vwz = b.wx * by - b.wy * bx;
        const float rx = vi.x - vwx, ry = vi.y - vwy, rz = vi.z - vwz;
        const float ri = rho0_f + drho_p;

        if (!NEED_PRESSURE_CLAMP) {
            float wgx, wgy, wgz, wl, wd;
            map_read_at_drho_f32(b, ic, jc, kc, fx, fy, fz, wall_vdens, &wgx, &wgy, &wgz, &wl, &wd);
            if (!(wl > 0.0f)) continue;
            const float into = rx * wgx + ry * wgy + rz * wgz;
            float vfac = 2.0f;
            if (wall_vdens) {
                const float size = sqrtf(wgx * wgx + wgy * wgy + wgz * wgz);
                const float u_in = size > 0.0f ? into / size : 0.0f;
                const float ramp = (b.wall_vramp > 0.0f) ? fminf(fmaxf(1.0f - wd / b.wall_vramp, 0.0f), 1.0f) : 0.0f;
                const float impact = (b.wall_vnear > 0.0f && wd < b.wall_vnear && u_in > wall_vmach_f * c0_f) ? 1.0f : 0.0f;
                vfac = 1.0f + fmaxf(ramp, impact);
            }
            dr_acc += vfac * ri * into;
            any_hit = true;
        } else {
            const unsigned int orig_i = sorted_vals[s];
            const bool thin = (floor_below_f > 0.0f) && ((float)ksum[orig_i] < floor_below_f);
            WallAtF32 w;
            map_read_at_rates_f32<true>(b, ic, jc, kc, fx, fy, fz, px_g, py_g, pz_g, gx_f, gy_f, gz_f, reach_f, &w);
            if (!(w.l > 0.0f)) continue;
            const float p = c02_f * drho_p;
            const float cx_t = w.cx_t, cy_t = w.cy_t, cz_t = w.cz_t;
            const float size2 = w.gx * w.gx + w.gy * w.gy + w.gz * w.gz;
            const float size = sqrtf(size2);
            const float pm = p + (size > 0.0f ? ri * fminf(fmaxf((w.gx * cx_t + w.gy * cy_t + w.gz * cz_t) / size2, -w.most), w.most) : 0.0f);
            const float pw = ((wall_pclamp || thin) && pm < 0.0f) ? 0.0f : pm;
            const float into = rx * w.gx + ry * w.gy + rz * w.gz;
            const float u_in = size > 0.0f ? into / size : 0.0f;
            const float ramp = (b.wall_vramp > 0.0f) ? fminf(fmaxf(1.0f - w.d / b.wall_vramp, 0.0f), 1.0f) : 0.0f;
            const float impact = (b.wall_vnear > 0.0f && w.d < b.wall_vnear && u_in > wall_vmach_f * c0_f) ? 1.0f : 0.0f;
            const float vfac = wall_vdens ? (1.0f + fmaxf(ramp, impact)) : 2.0f;
            if (!pinch_relief) {
                dr_acc += vfac * ri * into - (pm - pw) * inv_c0_f * w.m;
            } else {
                float pw_eff = pfloor_on ? fmaxf(pw, pfloor_f) : pw;
                if (thin) pw_eff = fmaxf(pw_eff, 0.0f);
                dr_vel_raw += vfac * ri * into;
                dr_cav_acc -= (pm - pw_eff) * inv_c0_f * w.m;
                if (size > 0.0f) {
                    gvx += w.gx; gvy += w.gy; gvz += w.gz;
                    gsum += size;
                    qwx += size * vwx; qwy += size * vwy; qwz += size * vwz;
                    active_cnt += 1u;
                }
                msum += w.m;
            }
            any_hit = true;
        }
    }

    if (any_hit) {
        if (NEED_PRESSURE_CLAMP && pinch_relief) {
            float w_pinch = 0.0f;
            if (active_cnt >= 2u && gsum > 0.0f) {
                const float gvec_mag = sqrtf(gvx * gvx + gvy * gvy + gvz * gvz);
                const float phi_pinch = 1.0f - gvec_mag / gsum;
                w_pinch = fminf(fmaxf((phi_pinch - 0.35f) / 0.30f, 0.0f), 1.0f);
            }
            if (w_pinch > 0.0f) {
                const float4 vi = vel_vol_s[s];
                const float ri = rho0_f + drho_p;
                const float p = c02_f * drho_p;
                const float inv_gs = 1.0f / gsum;
                const float dr_net = ri * ((vi.x - qwx * inv_gs) * gvx
                                         + (vi.y - qwy * inv_gs) * gvy
                                         + (vi.z - qwz * inv_gs) * gvz);
                dr_acc = (1.0f - w_pinch) * dr_vel_raw + w_pinch * dr_net + dr_cav_acc - w_pinch * (p * inv_c0_f) * msum;
            } else {
                dr_acc = dr_vel_raw + dr_cav_acc;
            }
        }
        const unsigned int orig_i = sorted_vals[s];
        drho[orig_i] += (double)dr_acc;
    }
}

extern "C" __global__ __launch_bounds__(256, 6) void ps_wall_map_drho_multi_f32_noclamp(PS_FAST_DRHO_PARAMS) { wall_map_drho_multi_f32_impl<false>(PS_FAST_DRHO_ARGS); }
extern "C" __global__ __launch_bounds__(256, 4) void ps_wall_map_drho_multi_f32_clamp(PS_FAST_DRHO_PARAMS) { wall_map_drho_multi_f32_impl<true>(PS_FAST_DRHO_ARGS); }

// ============================================================================
// 3. Multi-Body Sums Kernel (use_lat == 0, eliminates memset_zeros) & Hoisted FP32 Lattice Sums (use_lat == 1)
// ============================================================================

extern "C" __global__ __launch_bounds__(256, 6) void ps_wall_map_sums_multi_f32(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_keys,
    const unsigned int * __restrict__ sorted_vals,
    unsigned int n_fluid, unsigned int grid_nx, unsigned int grid_ny,
    float cell_f, float cell_z_f,
    WallMapPackF32 pack, int overwrite, int pinch_relief,
    double * __restrict__ out) {
    const unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n_fluid) return;
    const unsigned int orig_i = sorted_vals[s];
    const float vol = vel_vol_s[s].w;
    if (vol < 0.0f) {
        if (overwrite) {
            out[orig_i] = 0.0;
            out[(size_t)n_fluid + orig_i] = 0.0;
            out[(size_t)2 * n_fluid + orig_i] = 0.0;
            out[(size_t)3 * n_fluid + orig_i] = 0.0;
            if (pinch_relief) out[(size_t)4 * n_fluid + orig_i] = 0.0;
        }
        return;
    }
    const float4 p_cell = pos_drho_s[s];
    const unsigned int key = sorted_keys[s];
    const unsigned int nxy = grid_nx * grid_ny;
    const unsigned int cz = key / nxy;
    const unsigned int rem = key - cz * nxy;
    const unsigned int cy = rem / grid_nx;
    const unsigned int cx = rem - cy * grid_nx;
    const float cx_pos = (float)cx * cell_f;
    const float cy_pos = (float)cy * cell_f;
    const float cz_pos = (float)cz * cell_z_f;

    float sum_s = 0.0f, max_s = 0.0f, sum_gx = 0.0f, sum_gy = 0.0f, sum_gz = 0.0f;
    #pragma unroll
    for (unsigned int bi = 0u; bi < PS_MAX_WALL_BODIES; ++bi) {
        if (bi >= pack.count) break;
        const WallMapBodyF32 &b = pack.bodies[bi];
        const float bx = (cx_pos + b.rel_ox) + p_cell.x;
        const float by = (cy_pos + b.rel_oy) + p_cell.y;
        const float bz = (cz_pos + b.rel_oz) + p_cell.z;
        const float ux = b.mox + (b.r00 * bx + b.r10 * by + b.r20 * bz);
        const float uy = b.moy + (b.r01 * bx + b.r11 * by + b.r21 * bz);
        const float uz = b.moz + (b.r02 * bx + b.r12 * by + b.r22 * bz);
        unsigned int ic, jc, kc;
        float fx, fy, fz;
        grid_place_f32(ux, b.inv_step, b.nx, &ic, &fx);
        grid_place_f32(uy, b.inv_step, b.ny, &jc, &fy);
        grid_place_f32(uz, b.inv_step, b.nz, &kc, &fz);
        if (!reach_hit_f32(b.reach_bits, ic, jc, kc, b.nx, b.ny, b.nz, b.bnx, b.bny, b.bnz, b.bshift, PS_REACH_FIELDS)) continue;
        float ws, wgx, wgy, wgz;
        map_read_at_4_f32(b, ic, jc, kc, fx, fy, fz, &ws, &wgx, &wgy, &wgz);
        sum_s += ws;
        if (ws > max_s) max_s = ws;
        sum_gx += wgx; sum_gy += wgy; sum_gz += wgz;
    }

    if (overwrite) {
        out[orig_i] = (double)sum_s;
        out[(size_t)n_fluid + orig_i] = (double)sum_gx;
        out[(size_t)2 * n_fluid + orig_i] = (double)sum_gy;
        out[(size_t)3 * n_fluid + orig_i] = (double)sum_gz;
        if (pinch_relief) out[(size_t)4 * n_fluid + orig_i] = (double)max_s;
    } else if (sum_s != 0.0f || sum_gx != 0.0f || sum_gy != 0.0f || sum_gz != 0.0f) {
        out[orig_i] += (double)sum_s;
        out[(size_t)n_fluid + orig_i] += (double)sum_gx;
        out[(size_t)2 * n_fluid + orig_i] += (double)sum_gy;
        out[(size_t)3 * n_fluid + orig_i] += (double)sum_gz;
        if (pinch_relief) out[(size_t)4 * n_fluid + orig_i] = fmax(out[(size_t)4 * n_fluid + orig_i], (double)max_s);
    }
}

// Direct GPU wall-fixed S_lat (use_lat == 1, density_reset every 100 steps):
// Hoists 1D grid_place_f32(qx) to ix loop and grid_place_f32(qy) to iy loop, using FP32 separable-lerp distance in inner iz loop.
extern "C" __global__ __launch_bounds__(256, 4) void ps_wall_map_sums_lat_f32(
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_keys,
    const unsigned int * __restrict__ sorted_vals,
    unsigned int n_fluid, unsigned int grid_nx, unsigned int grid_ny,
    float cell_f, float cell_z_f,
    WallMapBodyF32 b,
    float anc_rel_x, float anc_rel_y, float anc_rel_z,
    float h_f, float inv_h_f, float alpha_f,
    int shape_kind, float cyl_rel_x, float cyl_rel_y, float cyl_rel_z, float cyl_r_f, float cyl_hl_f,
    int overwrite, int pinch_relief,
    double * __restrict__ out) {
    const unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n_fluid) return;
    const unsigned int orig_i = sorted_vals[s];
    if (vel_vol_s[s].w < 0.0f) {
        if (overwrite) {
            out[orig_i] = 0.0;
            out[(size_t)n_fluid + orig_i] = 0.0;
            out[(size_t)2 * n_fluid + orig_i] = 0.0;
            out[(size_t)3 * n_fluid + orig_i] = 0.0;
            if (pinch_relief) out[(size_t)4 * n_fluid + orig_i] = 0.0;
        }
        return;
    }
    const float4 p_cell = pos_drho_s[s];
    const unsigned int key = sorted_keys[s];
    const unsigned int nxy = grid_nx * grid_ny;
    const unsigned int cz = key / nxy;
    const unsigned int rem = key - cz * nxy;
    const unsigned int cy = rem / grid_nx;
    const unsigned int cx = rem - cy * grid_nx;

    const float bx = ((float)cx * cell_f + b.rel_ox) + p_cell.x;
    const float by = ((float)cy * cell_f + b.rel_oy) + p_cell.y;
    const float bz = ((float)cz * cell_z_f + b.rel_oz) + p_cell.z;
    const float ux = b.mox + (b.r00 * bx + b.r10 * by + b.r20 * bz);
    const float uy = b.moy + (b.r01 * bx + b.r11 * by + b.r21 * bz);
    const float uz = b.moz + (b.r02 * bx + b.r12 * by + b.r22 * bz);
    unsigned int ic, jc, kc;
    float fx, fy, fz;
    grid_place_f32(ux, b.inv_step, b.nx, &ic, &fx);
    grid_place_f32(uy, b.inv_step, b.ny, &jc, &fy);
    grid_place_f32(uz, b.inv_step, b.nz, &kc, &fz);

    float s_lat = 0.0f, wgx = 0.0f, wgy = 0.0f, wgz = 0.0f;
    if (reach_hit_f32(b.reach_bits, ic, jc, kc, b.nx, b.ny, b.nz, b.bnx, b.bny, b.bnz, b.bshift, PS_REACH_FIELDS)) {
        float wl, wd;
        map_read_at_drho_f32(b, ic, jc, kc, fx, fy, fz, 0, &wgx, &wgy, &wgz, &wl, &wd);
        if (wl > 0.0f) {
            const float reach = 2.0f * h_f;
            const float reach2 = reach * reach;
            if (shape_kind == 0) {
                const float d_p = map_distance_only_at_f32(b, ic, jc, kc, fx, fy, fz);
                if (d_p * b.dp < reach) {
                    const int x0 = (int)floorf((ux - anc_rel_x - reach) * b.inv_dp - 0.5f);
                    const int x1 = (int)ceilf((ux - anc_rel_x + reach) * b.inv_dp - 0.5f);
                    const int y0 = (int)floorf((uy - anc_rel_y - reach) * b.inv_dp - 0.5f);
                    const int y1 = (int)ceilf((uy - anc_rel_y + reach) * b.inv_dp - 0.5f);
                    const int z0 = (int)floorf((uz - anc_rel_z - reach) * b.inv_dp - 0.5f);
                    const int z1 = (int)ceilf((uz - anc_rel_z + reach) * b.inv_dp - 0.5f);
                    float sum = 0.0f;
                    for (int ix = x0; ix <= x1; ++ix) {
                        const float qx = anc_rel_x + ((float)ix + 0.5f) * b.dp;
                        const float dx = ux - qx;
                        const float dx2 = dx * dx;
                        if (dx2 >= reach2) continue;
                        unsigned int iq; float fxq;
                        grid_place_f32(qx, b.inv_step, b.nx, &iq, &fxq);
                        for (int iy = y0; iy <= y1; ++iy) {
                            const float qy = anc_rel_y + ((float)iy + 0.5f) * b.dp;
                            const float dy = uy - qy;
                            const float dxy2 = dx2 + dy * dy;
                            if (dxy2 >= reach2) continue;
                            unsigned int jq; float fyq;
                            grid_place_f32(qy, b.inv_step, b.ny, &jq, &fyq);
                            for (int iz = z0; iz <= z1; ++iz) {
                                const float qz = anc_rel_z + ((float)iz + 0.5f) * b.dp;
                                const float dz = uz - qz;
                                const float r2 = dxy2 + dz * dz;
                                if (r2 >= reach2) continue;
                                unsigned int kq; float fzq;
                                grid_place_f32(qz, b.inv_step, b.nz, &kq, &fzq);
                                if (map_distance_only_at_f32(b, iq, jq, kq, fxq, fyq, fzq) < 0.0f) {
                                    const float q = sqrtf(r2) * inv_h_f;
                                    const float t = 1.0f - 0.5f * q;
                                    const float t2 = t * t;
                                    sum += alpha_f * t2 * t2 * (2.0f * q + 1.0f);
                                }
                            }
                        }
                    }
                    s_lat = b.dp * b.dp * b.dp * sum;
                }
            } else {
                const float r_p = hypotf(ux - cyl_rel_x, uy - cyl_rel_y);
                float d_analytic;
                if (shape_kind == 1) {
                    const float dr = r_p - cyl_r_f;
                    if (cyl_hl_f >= 0.0f) {
                        const float dz = fabsf(uz - cyl_rel_z) - cyl_hl_f;
                        d_analytic = hypotf(fmaxf(dr, 0.0f), fmaxf(dz, 0.0f)) + fminf(fmaxf(dr, dz), 0.0f);
                    } else {
                        d_analytic = dr;
                    }
                } else {
                    d_analytic = cyl_r_f - r_p;
                }
                if (d_analytic < reach) {
                    const int x0 = (int)floorf((r_p - cyl_r_f - reach) * b.inv_dp - 0.5f);
                    const int x1 = (int)ceilf((r_p - cyl_r_f + reach) * b.inv_dp - 0.5f);
                    const int my_l = (int)ceilf(reach * b.inv_dp);
                    const int z0 = (int)floorf((uz - anc_rel_z - reach) * b.inv_dp - 0.5f);
                    const int z1 = (int)ceilf((uz - anc_rel_z + reach) * b.inv_dp - 0.5f);
                    const float cyl_r2 = cyl_r_f * cyl_r_f;
                    float sum = 0.0f;
                    for (int ix = x0; ix <= x1; ++ix) {
                        const float qx = cyl_r_f + ((float)ix + 0.5f) * b.dp;
                        const float dx = r_p - qx;
                        const float dx2 = dx * dx;
                        if (dx2 >= reach2) continue;
                        const float qx2 = qx * qx;
                        for (int iy = -my_l; iy <= my_l; ++iy) {
                            const float qy = (float)iy * b.dp;
                            const float dxy2 = dx2 + qy * qy;
                            if (dxy2 >= reach2) continue;
                            const float rq2 = qx2 + qy * qy;
                            if (shape_kind == 1 ? !(rq2 < cyl_r2) : !(rq2 > cyl_r2)) continue;
                            for (int iz = z0; iz <= z1; ++iz) {
                                const float qz = anc_rel_z + ((float)iz + 0.5f) * b.dp;
                                if (shape_kind == 1 && cyl_hl_f >= 0.0f && !(fabsf(qz - cyl_rel_z) < cyl_hl_f)) continue;
                                const float dz = uz - qz;
                                const float r2 = dxy2 + dz * dz;
                                if (r2 >= reach2) continue;
                                const float q = sqrtf(r2) * inv_h_f;
                                const float t = 1.0f - 0.5f * q;
                                const float t2 = t * t;
                                sum += alpha_f * t2 * t2 * (2.0f * q + 1.0f);
                            }
                        }
                    }
                    s_lat = b.dp * b.dp * b.dp * sum;
                }
            }
        }
    }

    if (overwrite) {
        out[orig_i] = (double)s_lat;
        out[(size_t)n_fluid + orig_i] = (double)wgx;
        out[(size_t)2 * n_fluid + orig_i] = (double)wgy;
        out[(size_t)3 * n_fluid + orig_i] = (double)wgz;
        if (pinch_relief) out[(size_t)4 * n_fluid + orig_i] = (double)s_lat;
    } else if (s_lat != 0.0f || wgx != 0.0f || wgy != 0.0f || wgz != 0.0f) {
        out[orig_i] += (double)s_lat;
        out[(size_t)n_fluid + orig_i] += (double)wgx;
        out[(size_t)2 * n_fluid + orig_i] += (double)wgy;
        out[(size_t)3 * n_fluid + orig_i] += (double)wgz;
        if (pinch_relief && s_lat > 0.0f) out[(size_t)4 * n_fluid + orig_i] = fmax(out[(size_t)4 * n_fluid + orig_i], (double)s_lat);
    }
}

// ============================================================================
// 4. Multi-Body Exact-Normal Shift Projection + Fused Apply Shift (sorted order)
// ============================================================================

#ifdef PS_MAP_SPARSE
extern "C" __global__ __launch_bounds__(256, 5) void ps_wall_map_project_shift_and_apply_multi_f32(
#else
extern "C" __global__ __launch_bounds__(256, 6) void ps_wall_map_project_shift_and_apply_multi_f32(
#endif
    const float4 * __restrict__ pos_drho_s,
    const float4 * __restrict__ vel_vol_s,
    const unsigned int * __restrict__ sorted_keys,
    const unsigned int * __restrict__ sorted_vals,
    unsigned int n_fluid, unsigned int grid_nx, unsigned int grid_ny,
    float cell_f, float cell_z_f,
    WallMapPackF32 pack, float reach_dp_f,
    int apply_shift, double period_z,
    double * __restrict__ sx, double * __restrict__ sy, double * __restrict__ sz,
    double * __restrict__ x, double * __restrict__ y, double * __restrict__ z) {
    const unsigned int s = blockIdx.x * blockDim.x + threadIdx.x;
    if (s >= n_fluid) return;
    const unsigned int orig_i = sorted_vals[s];
    const bool active = (vel_vol_s[s].w >= 0.0f);
    double dx_s = sx[orig_i], dy_s = sy[orig_i], dz_s = sz[orig_i];

    if (active) {
        const float4 p_cell = pos_drho_s[s];
        const unsigned int key = sorted_keys[s];
        const unsigned int nxy = grid_nx * grid_ny;
        const unsigned int cz = key / nxy;
        const unsigned int rem = key - cz * nxy;
        const unsigned int cy = rem / grid_nx;
        const unsigned int cx = rem - cy * grid_nx;
        const float cx_pos = (float)cx * cell_f;
        const float cy_pos = (float)cy * cell_f;
        const float cz_pos = (float)cz * cell_z_f;

        bool projected = false;
        #pragma unroll
        for (unsigned int bi = 0u; bi < PS_MAX_WALL_BODIES; ++bi) {
            if (bi >= pack.count) break;
            const WallMapBodyF32 &b = pack.bodies[bi];
            const float bx = (cx_pos + b.rel_ox) + p_cell.x;
            const float by = (cy_pos + b.rel_oy) + p_cell.y;
            const float bz = (cz_pos + b.rel_oz) + p_cell.z;
            const float ux = b.mox + (b.r00 * bx + b.r10 * by + b.r20 * bz);
            const float uy = b.moy + (b.r01 * bx + b.r11 * by + b.r21 * bz);
            const float uz = b.moz + (b.r02 * bx + b.r12 * by + b.r22 * bz);
            unsigned int ic, jc, kc;
            float fx, fy, fz;
            grid_place_f32(ux, b.inv_step, b.nx, &ic, &fx);
            grid_place_f32(uy, b.inv_step, b.ny, &jc, &fy);
            grid_place_f32(uz, b.inv_step, b.nz, &kc, &fz);
            if (!reach_hit_f32(b.reach_bits, ic, jc, kc, b.nx, b.ny, b.nz, b.bnx, b.bny, b.bnz, b.bshift, PS_REACH_SLOPE)) continue;

            float gx_d, gy_d, gz_d;
            const float d = map_distance_at_f32(b, ic, jc, kc, fx, fy, fz, b.dp_over_step, &gx_d, &gy_d, &gz_d);
            if (!(d < reach_dp_f)) continue;
            const float gnorm2 = gx_d * gx_d + gy_d * gy_d + gz_d * gz_d;
            if (!(gnorm2 > 1.0e-10f)) continue;
            const float inv = rsqrtf(gnorm2);
            const float nx_g = (b.r00 * gx_d + b.r01 * gy_d + b.r02 * gz_d) * inv;
            const float ny_g = (b.r10 * gx_d + b.r11 * gy_d + b.r12 * gz_d) * inv;
            const float nz_g = (b.r20 * gx_d + b.r21 * gy_d + b.r22 * gz_d) * inv;
            const double dn = dx_s * (double)nx_g + dy_s * (double)ny_g + dz_s * (double)nz_g;
            dx_s -= dn * (double)nx_g;
            dy_s -= dn * (double)ny_g;
            dz_s -= dn * (double)nz_g;
            projected = true;
        }
        if (!apply_shift && projected) {
            sx[orig_i] = dx_s;
            sy[orig_i] = dy_s;
            sz[orig_i] = dz_s;
        }
    }

    if (apply_shift) {
        x[orig_i] += dx_s;
        y[orig_i] += dy_s;
        double zn = z[orig_i] + dz_s;
        if (period_z > 0.0) zn -= period_z * floor(zn / period_z);
        z[orig_i] = zn;
    }
}

// ============================================================================
// 5. Multi-Body Guard Kernel (FP32 fast reject + exact FP64 __noinline__ pushback)
// ============================================================================

__device__ __forceinline__ void grid_place_f64_guard(double v, double o, double step, unsigned int n, unsigned int *i, double *f) {
    *i = 0u; *f = 0.0;
    if (n == 1u) return;
    double q = fmin(fmax((v - o) / step, 0.0), (double)(n - 1u));
    unsigned int k = (unsigned int)q;
    if (k > n - 2u) k = n - 2u;
    *i = k; *f = q - (double)k;
}

__device__ __forceinline__ double map_distance_f64_guard(
    double a, double b, double c,
    const WallMapGuardBody &gb,
    double *sx, double *sy, double *sz) {
    unsigned int i, j, k;
    double fx, fy, fz, d = 0.0;
    grid_place_f64_guard(a, gb.mx, gb.step, gb.nx, &i, &fx);
    grid_place_f64_guard(b, gb.my, gb.step, gb.ny, &j, &fy);
    grid_place_f64_guard(c, gb.mz, gb.step, gb.nz, &k, &fz);
    *sx = *sy = *sz = 0.0;
    for (int q = 0; q < 8; ++q) {
        const int bx = q & 1, by = (q >> 1) & 1, bz = q >> 2;
        if ((bx && gb.nx == 1u) || (by && gb.ny == 1u) || (bz && gb.nz == 1u)) continue;
        const double wx = bx ? fx : 1.0 - fx, wy = by ? fy : 1.0 - fy, wz = bz ? fz : 1.0 - fz;
#ifdef PS_MAP_SPARSE
        const double v = PS_MAP_NUMBER(gb.map[PS_MAP_FIELDS * fast_map_node_idx(i + bx, j + by, k + bz, gb.block_table, gb.tnx, gb.tny) + 6]);
#else
        const double v = PS_MAP_NUMBER(gb.map[PS_MAP_FIELDS * ((size_t)(i + bx) + (size_t)gb.nx * ((size_t)(j + by) + (size_t)gb.ny * (size_t)(k + bz))) + 6]);
#endif
        d += wx * wy * wz * v;
        if (gb.nx > 1u) *sx += (bx ? v : -v) * wy * wz;
        if (gb.ny > 1u) *sy += (by ? v : -v) * wz * wx;
        if (gb.nz > 1u) *sz += (bz ? v : -v) * wx * wy;
    }
    const double u = gb.dp / gb.step;
    *sx *= u; *sy *= u; *sz *= u;
    return d;
}

// Exact FP64 4-iteration pushback identical to kernels/wall_map.cu:453-475.
__device__ __forceinline__ bool guard_pushback_f64(
    unsigned int i, double *xi_io, double *yi_io, double *zi_io,
    double *vx, double *vy, double *vz,
    const WallMapGuardBody &gb,
    double mass, double dt,
    double *totals, double *now, unsigned int *touched) {
    const double x_cur = *xi_io, y_cur = *yi_io, z_cur = *zi_io;
    const double px = x_cur - gb.ox, py = y_cur - gb.oy, pz = z_cur - gb.oz;
    const double a0 = gb.ox + gb.r00 * px + gb.r10 * py + gb.r20 * pz;
    const double b0 = gb.oy + gb.r01 * px + gb.r11 * py + gb.r21 * pz;
    const double c0 = gb.oz + gb.r02 * px + gb.r12 * py + gb.r22 * pz;
    double a = a0, b = b0, c = c0;
    for (int t = 0; t < 4; ++t) {
        double sx, sy, sz;
        const double d = map_distance_f64_guard(a, b, c, gb, &sx, &sy, &sz);
        const double size = sqrt(sx * sx + sy * sy + sz * sz);
        if (!(d < 0.0) || size < 1e-6) break;
        const double go = (PS_GUARD_MARGIN - d) * gb.dp / size;
        a += go * sx; b += go * sy; c += go * sz;
    }
    const double da = a - a0, db = b - b0, dc = c - c0;
    const double way = sqrt(da * da + db * db + dc * dc);
    if (!(way > 0.0)) return false;
    const double n0 = (gb.r00 * da + gb.r01 * db + gb.r02 * dc) / way;
    const double n1 = (gb.r10 * da + gb.r11 * db + gb.r12 * dc) / way;
    const double n2 = (gb.r20 * da + gb.r21 * db + gb.r22 * dc) / way;
    const double X = x_cur + way * n0, Y = y_cur + way * n1, Z = z_cur + way * n2;
    const double qx = X - gb.ox, qy = Y - gb.oy, qz = Z - gb.oz;
    const double u = vx[i], v = vy[i], w = vz[i];
    const double into = fmin((u - (gb.wy * qz - gb.wz * qy)) * n0 + (v - (gb.wz * qx - gb.wx * qz)) * n1 + (w - (gb.wx * qy - gb.wy * qx)) * n2, 0.0);
    const double un = u - into * n0, vn = v - into * n1, wn = w - into * n2;
    *xi_io = X; *yi_io = Y; *zi_io = Z;
    vx[i] = un; vy[i] = vn; vz[i] = wn;
    const double Jx = mass * into * n0, Jy = mass * into * n1, Jz = mass * into * n2;
    const double f[9] = {
        1.0, Jx, Jy, Jz,
        Y * Jz - Z * Jy, Z * Jx - X * Jz, X * Jy - Y * Jx,
        0.5 * mass * (un * un + vn * vn + wn * wn - u * u - v * v - w * w),
        way
    };
    for (int q = 0; q < 9; ++q) atomicAdd(totals + 9 * (size_t)gb.group + q, f[q]);
    for (int q = 0; q < 6; ++q) atomicAdd(now + 6 * (size_t)gb.group + q, f[1 + q] / dt);
    touched[i] += 1u;
    return true;
}

// Pure FP32 fast-reject kernel (<= 36 regs, 0 B spill): scans all bodies in WallMapPackF32 and appends any
// penetrating candidate (d_f32 < 2.0e-3f) to hit_indices for the companion FP64 pushback kernel.
extern "C" __global__ __launch_bounds__(256, 6) void ps_wall_map_guard_multi_f32(
    const double * __restrict__ x, const double * __restrict__ y, const double * __restrict__ z,
    const unsigned int * __restrict__ removed, unsigned int n_fluid,
    double grid_ox, double grid_oy, double grid_oz,
    WallMapPackF32 pack,
    unsigned int hit_cap, unsigned int * __restrict__ hit_count, unsigned int * __restrict__ hit_indices) {
    const unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    const float px_g = (float)(x[i] - grid_ox);
    const float py_g = (float)(y[i] - grid_oy);
    const float pz_g = (float)(z[i] - grid_oz);

    #pragma unroll
    for (unsigned int bi = 0u; bi < PS_MAX_WALL_BODIES; ++bi) {
        if (bi >= pack.count) break;
        const WallMapBodyF32 &b = pack.bodies[bi];
        const float bx = px_g + b.rel_ox;
        const float by = py_g + b.rel_oy;
        const float bz = pz_g + b.rel_oz;
        const float ux = b.mox + (b.r00 * bx + b.r10 * by + b.r20 * bz);
        const float uy = b.moy + (b.r01 * bx + b.r11 * by + b.r21 * bz);
        const float uz = b.moz + (b.r02 * bx + b.r12 * by + b.r22 * bz);
        unsigned int ic, jc, kc;
        float fx, fy, fz;
        grid_place_f32(ux, b.inv_step, b.nx, &ic, &fx);
        grid_place_f32(uy, b.inv_step, b.ny, &jc, &fy);
        grid_place_f32(uz, b.inv_step, b.nz, &kc, &fz);
        if (!reach_hit_f32(b.reach_bits, ic, jc, kc, b.nx, b.ny, b.nz, b.bnx, b.bny, b.bnz, b.bshift, PS_REACH_BEHIND)) continue;

        const float d_f32 = map_distance_only_at_f32(b, ic, jc, kc, fx, fy, fz);
        if (d_f32 < 2.0e-3f) {
            const unsigned int slot = atomicAdd(hit_count, 1u);
            if (slot < hit_cap) hit_indices[slot] = i;
            return;
        }
    }
}

// Probe single-body penetration in FP64 without modifying state: returns way > 0 and unit outward normal (n0, n1, n2).
__device__ __forceinline__ double guard_probe_f64(
    double x_cur, double y_cur, double z_cur,
    const WallMapGuardBody &b,
    double *n0_out, double *n1_out, double *n2_out) {
    const double px = x_cur - b.ox, py = y_cur - b.oy, pz = z_cur - b.oz;
    const double a0 = b.ox + b.r00 * px + b.r10 * py + b.r20 * pz;
    const double b0 = b.oy + b.r01 * px + b.r11 * py + b.r21 * pz;
    const double c0 = b.oz + b.r02 * px + b.r12 * py + b.r22 * pz;
    double a = a0, b_c = b0, c = c0;
    for (int t = 0; t < 4; ++t) {
        double sx, sy, sz;
        const double d = map_distance_f64_guard(a, b_c, c, b, &sx, &sy, &sz);
        const double size = sqrt(sx * sx + sy * sy + sz * sz);
        if (!(d < 0.0) || size < 1e-6) break;
        const double go = (PS_GUARD_MARGIN - d) * b.dp / size;
        a += go * sx; b_c += go * sy; c += go * sz;
    }
    const double da = a - a0, db = b_c - b0, dc = c - c0;
    const double way = sqrt(da * da + db * db + dc * dc);
    if (!(way > 0.0)) return 0.0;
    *n0_out = (b.r00 * da + b.r01 * db + b.r02 * dc) / way;
    *n1_out = (b.r10 * da + b.r11 * db + b.r12 * dc) / way;
    *n2_out = (b.r20 * da + b.r21 * db + b.r22 * dc) / way;
    return way;
}

__device__ __forceinline__ void guard_record_group_f64(
    double X, double Y, double Z,
    double Jx, double Jy, double Jz,
    double dE, double way, unsigned int group, double dt,
    double *totals, double *now) {
    const double f[9] = {
        1.0, Jx, Jy, Jz,
        Y * Jz - Z * Jy, Z * Jx - X * Jz, X * Jy - Y * Jx,
        dE, way
    };
    for (int q = 0; q < 9; ++q) atomicAdd(totals + 9 * (size_t)group + q, f[q]);
    for (int q = 0; q < 6; ++q) atomicAdd(now + 6 * (size_t)group + q, f[1 + q] / dt);
}

// Companion zero-sync FP64 pushback kernel: exits immediately in ~2 us when *hit_count == 0.
// When pinch_relief == 0: exact 4-iteration FP64 pushback across all bodies in pack order.
// When pinch_relief != 0: detects opposing 2-body wedges (n_0 . n_1 < -0.2) and solves the
// simultaneous 2-plane minimum-norm projection + conservative impulse split to eliminate ping-pong.
extern "C" __global__ void ps_wall_map_guard_pushback_f64(
    double * __restrict__ x, double * __restrict__ y, double * __restrict__ z,
    double * __restrict__ vx, double * __restrict__ vy, double * __restrict__ vz,
    const unsigned int * __restrict__ removed, unsigned int n_fluid,
    WallMapGuardPack pack,
    double mass, double dt, int pinch_relief,
    unsigned int hit_cap, const unsigned int * __restrict__ hit_count, const unsigned int * __restrict__ hit_indices,
    double * __restrict__ totals, double * __restrict__ now, unsigned int * __restrict__ touched) {
    const unsigned int n_hits = *hit_count;
    if (n_hits == 0u) return;
    const unsigned int tid = blockIdx.x * blockDim.x + threadIdx.x;
    const unsigned int stride = gridDim.x * blockDim.x;
    const bool overflow = (n_hits > hit_cap);
    const unsigned int limit = overflow ? n_fluid : n_hits;
    for (unsigned int h = tid; h < limit; h += stride) {
        const unsigned int i = overflow ? h : hit_indices[h];
        if (i >= n_fluid || removed[i]) continue;
        double xi = x[i], yi = y[i], zi = z[i];
        if (!pinch_relief || pack.count < 2u) {
            bool moved_any = false;
            #pragma unroll
            for (unsigned int bi = 0u; bi < PS_MAX_WALL_BODIES; ++bi) {
                if (bi >= pack.count) break;
                const WallMapGuardBody &b = pack.bodies[bi];
                if (guard_pushback_f64(
                        i, &xi, &yi, &zi, vx, vy, vz,
                        b, mass, dt, totals, now, touched)) {
                    moved_any = true;
                }
            }
            if (moved_any) { x[i] = xi; y[i] = yi; z[i] = zi; }
            continue;
        }

        // Pinch-relief path: probe all bodies simultaneously.
        int b0_idx = -1, b1_idx = -1;
        double d0 = 0.0, d1 = 0.0;
        double n0x = 0.0, n0y = 0.0, n0z = 0.0;
        double n1x = 0.0, n1y = 0.0, n1z = 0.0;
        for (unsigned int bi = 0u; bi < pack.count; ++bi) {
            double nx_b, ny_b, nz_b;
            const double w_b = guard_probe_f64(xi, yi, zi, pack.bodies[bi], &nx_b, &ny_b, &nz_b);
            if (w_b > 0.0) {
                if (w_b > d0) {
                    b1_idx = b0_idx; d1 = d0; n1x = n0x; n1y = n0y; n1z = n0z;
                    b0_idx = (int)bi; d0 = w_b; n0x = nx_b; n0y = ny_b; n0z = nz_b;
                } else if (w_b > d1) {
                    b1_idx = (int)bi; d1 = w_b; n1x = nx_b; n1y = ny_b; n1z = nz_b;
                }
            }
        }
        if (b0_idx < 0) continue;

        // If only 1 body penetrated at (xi, yi, zi), check if pushing out of b0 pushes into another body b1.
        if (b1_idx < 0) {
            const double tx = xi + d0 * n0x, ty = yi + d0 * n0y, tz = zi + d0 * n0z;
            for (unsigned int bi = 0u; bi < pack.count; ++bi) {
                if ((int)bi == b0_idx) continue;
                double nx_b, ny_b, nz_b;
                const double w_b = guard_probe_f64(tx, ty, tz, pack.bodies[bi], &nx_b, &ny_b, &nz_b);
                if (w_b > d1) {
                    b1_idx = (int)bi; d1 = w_b; n1x = nx_b; n1y = ny_b; n1z = nz_b;
                }
            }
            if (b1_idx >= 0) {
                // Convert post-move penetration d1 into constraint at original (xi, yi, zi):
                // (d0 n0) . n1 + d1_orig = d1 => d1_req = d1 + d0 * (n0 . n1)
                const double c_tmp = n0x * n1x + n0y * n1y + n0z * n1z;
                d1 = fmax(d1 + d0 * c_tmp, 0.0);
            }
        }

        if (b1_idx >= 0) {
            const double c = n0x * n1x + n0y * n1y + n0z * n1z;
            if (c < -0.2) {
                const WallMapGuardBody &b0 = pack.bodies[b0_idx];
                const WallMapGuardBody &b1 = pack.bodies[b1_idx];
                const double det = 1.0 - c * c;
                const double max_step = 0.5 * fmin(b0.dp, b1.dp);
                double dx_w = 0.0, dy_w = 0.0, dz_w = 0.0;
                if (det >= 0.04) {
                    const double a0 = fmax((d0 - c * d1) / det, 0.0);
                    const double a1 = fmax((d1 - c * d0) / det, 0.0);
                    dx_w = a0 * n0x + a1 * n1x;
                    dy_w = a0 * n0y + a1 * n1y;
                    dz_w = a0 * n0z + a1 * n1z;
                } else {
                    // Nearly anti-parallel opposing flanks: move along open bisecting/axial direction.
                    double bx = n0x + n1x, by = n0y + n1y, bz = n0z + n1z;
                    double bmag = sqrt(bx * bx + by * by + bz * bz);
                    if (bmag > 1e-6) {
                        bx /= bmag; by /= bmag; bz /= bmag;
                    } else {
                        // Axial fallback orthogonal to n0 (gear axis is z).
                        double az_x = -n0z * n0x, az_y = -n0z * n0y, az_z = 1.0 - n0z * n0z;
                        double amag = sqrt(az_x * az_x + az_y * az_y + az_z * az_z);
                        if (amag > 1e-6) { bx = az_x / amag; by = az_y / amag; bz = az_z / amag; }
                        else { bx = 0.0; by = 1.0; bz = 0.0; }
                    }
                    const double step = fmin(fmax(fmax(d0, d1), 0.1 * max_step), max_step);
                    const double center = 0.5 * (d0 - d1);
                    dx_w = step * bx + center * n0x;
                    dy_w = step * by + center * n0y;
                    dz_w = step * bz + center * n0z;
                }
                double way = sqrt(dx_w * dx_w + dy_w * dy_w + dz_w * dz_w);
                if (way > max_step && way > 0.0) {
                    const double s = max_step / way;
                    dx_w *= s; dy_w *= s; dz_w *= s;
                    way = max_step;
                }
                const double X = xi + dx_w, Y = yi + dy_w, Z = zi + dz_w;
                const double q0x = X - b0.ox, q0y = Y - b0.oy, q0z = Z - b0.oz;
                const double q1x = X - b1.ox, q1y = Y - b1.oy, q1z = Z - b1.oz;
                const double vw0x = b0.wy * q0z - b0.wz * q0y, vw0y = b0.wz * q0x - b0.wx * q0z, vw0z = b0.wx * q0y - b0.wy * q0x;
                const double vw1x = b1.wy * q1z - b1.wz * q1y, vw1y = b1.wz * q1x - b1.wx * q1z, vw1z = b1.wx * q1y - b1.wy * q1x;
                const double u = vx[i], v = vy[i], w = vz[i];
                double un = u, vn = v, wn = w;
                double J0x = 0.0, J0y = 0.0, J0z = 0.0;
                double J1x = 0.0, J1y = 0.0, J1z = 0.0;
                if (det >= 0.04) {
                    const double into0 = fmin((u - vw0x) * n0x + (v - vw0y) * n0y + (w - vw0z) * n0z, 0.0);
                    const double into1 = fmin((u - vw1x) * n1x + (v - vw1y) * n1y + (w - vw1z) * n1z, 0.0);
                    double beta0 = (into0 - c * into1) / det;
                    double beta1 = (into1 - c * into0) / det;
                    if (beta0 > 0.0) { beta0 = 0.0; beta1 = into1; }
                    if (beta1 > 0.0) { beta1 = 0.0; beta0 = into0; }
                    un = u - beta0 * n0x - beta1 * n1x;
                    vn = v - beta0 * n0y - beta1 * n1y;
                    wn = w - beta0 * n0z - beta1 * n1z;
                    J0x = mass * beta0 * n0x; J0y = mass * beta0 * n0y; J0z = mass * beta0 * n0z;
                    J1x = mass * beta1 * n1x; J1y = mass * beta1 * n1y; J1z = mass * beta1 * n1z;
                } else {
                    const double vmid_n = 0.5 * ((vw0x * n0x + vw0y * n0y + vw0z * n0z) + (vw1x * n0x + vw1y * n0y + vw1z * n0z));
                    const double du_n = (u * n0x + v * n0y + w * n0z) - vmid_n;
                    un = u - du_n * n0x; vn = v - du_n * n0y; wn = w - du_n * n0z;
                    const double hJ = 0.5 * mass * du_n;
                    J0x = hJ * n0x; J0y = hJ * n0y; J0z = hJ * n0z;
                    J1x = J0x; J1y = J0y; J1z = J0z;
                }
                x[i] = X; y[i] = Y; z[i] = Z;
                vx[i] = un; vy[i] = vn; vz[i] = wn;
                const double dE = 0.5 * mass * (un * un + vn * vn + wn * wn - u * u - v * v - w * w);
                guard_record_group_f64(X, Y, Z, J0x, J0y, J0z, 0.5 * dE, 0.5 * way, b0.group, dt, totals, now);
                guard_record_group_f64(X, Y, Z, J1x, J1y, J1z, 0.5 * dE, 0.5 * way, b1.group, dt, totals, now);
                touched[i] += 1u;
                continue;
            }
        }

        // Non-opposing (single-body or acute/90-deg corner): standard sequential pushback.
        bool moved_any = false;
        for (unsigned int bi = 0u; bi < pack.count; ++bi) {
            const WallMapGuardBody &b = pack.bodies[bi];
            if (guard_pushback_f64(
                    i, &xi, &yi, &zi, vx, vy, vz,
                    b, mass, dt, totals, now, touched)) {
                moved_any = true;
            }
        }
        if (moved_any) { x[i] = xi; y[i] = yi; z[i] = zi; }
    }
}
