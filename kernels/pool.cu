// Particle pool, emitters, drains, per-step ledger and gauges (M1-011).
// Compiled with -fmad=false so the drain crossing decision is bit-identical to the host mirror
// `collector::Collector::captures` (same operations and order; crates/particlesimulation/src/pool.rs).
//
// Pool: fluid slots [0, cap). A slot is active when removed[slot] == 0. Inactive slots are parked outside the
// neighbour grid (park_x0 + slot * park_dx, y/z spread over the grid's y/z cells so parked slots are not
// concentrated in one cell) with zero velocity; the integrator skips them. Free slots are kept on a device
// stack free_stack[0, *free_top). Every slot activation draws a fresh id from *next_id, so ids are unique
// over the run even though slots are reused: the id array is separate from the buffer index.
//
// Order on the stack (M1-023): the slots freed in one step are pushed together in descending slot index, so the lowest
// is on top and is reused first, as in the initial stack. Drains only mark a slot in the bitmap freed_mask (one bit
// per slot) and count it in its group (GROUP_SLOTS slots); ps_pool_push_freed then places the marked slots by rank.
// The result does not depend on thread scheduling.
//
// Counters (unsigned long long, cnt[]):
//   0 free_top   1 next_id   2 emitted   3 drained   4 emit_deficit (requested but no free slot)   5 excluded (M1-081)

#define C_FREE_TOP 0
#define C_NEXT_ID 1
#define C_EMITTED 2
#define C_DRAINED 3
#define C_DEFICIT 4
#define C_EXCLUDED 5

// Values per row of the excluded-particle log (pool.rs: EXCLUDED_ROW).
#define EXCLUDED_ROW 8

// One thread block of ps_pool_push_freed covers one group: 256 mask words of 32 slots (pool.rs: GROUP_SLOTS).
#define GROUP_WORDS 256
#define GROUP_SLOTS (32 * GROUP_WORDS)

__device__ __forceinline__ void park(unsigned int i, double *x, double *y, double *z,
                                     double park_x0, double park_dx, double py0, double pz0, double pcell,
                                     unsigned int pny, unsigned int pnz) {
    x[i] = park_x0 + (double)i * park_dx;
    y[i] = py0 + ((double)(i % pny) + 0.5) * pcell;
    z[i] = pz0 + ((double)((i / pny) % pnz) + 0.5) * pcell;
}

// Emission of one layer of n_emit points: thread k takes the slot stack[top - 1 - k] (LIFO, so drained
// slots are reused first) and activates it at (px + ox, py + oy, pz + oz) with velocity (u, v, w), density rho0
// and id next_id + k. ps_pool_emit_commit must follow (it moves the counters).
extern "C" __global__ void ps_pool_emit(
    const double *px, const double *py, const double *pz, unsigned int n_emit, double ox, double oy, double oz,
    double u, double v, double w, double rho0,
    double *x, double *y, double *z, double *vx, double *vy, double *vz, double *rho,
    unsigned int *removed, unsigned long long *ids, const unsigned int *free_stack, const unsigned long long *cnt) {
    unsigned int k = blockIdx.x * blockDim.x + threadIdx.x;
    if (k >= n_emit) return;
    unsigned long long top = cnt[C_FREE_TOP];
    if ((unsigned long long)k >= top) return;
    unsigned int s = free_stack[top - 1 - k];
    x[s] = px[k] + ox; y[s] = py[k] + oy; z[s] = pz[k] + oz;
    vx[s] = u; vy[s] = v; vz[s] = w;
    rho[s] = rho0;
    removed[s] = 0u;
    ids[s] = cnt[C_NEXT_ID] + (unsigned long long)k;
}

extern "C" __global__ void ps_pool_emit_commit(unsigned int n_emit, unsigned long long *cnt) {
    if (blockIdx.x != 0 || threadIdx.x != 0) return;
    unsigned long long top = cnt[C_FREE_TOP];
    unsigned long long e = (unsigned long long)n_emit < top ? (unsigned long long)n_emit : top;
    cnt[C_FREE_TOP] = top - e;
    cnt[C_NEXT_ID] += e;
    cnt[C_EMITTED] += e;
    cnt[C_DEFICIT] += (unsigned long long)n_emit - e;
}

// Drain: an active particle whose step segment (start, x) crosses the outlet plane in the outflow direction
// (d0 < 0 <= d1) inside the rectangle leaves the pool: flagged, parked, its slot marked in freed_mask and counted in freed_group.
// free_top already includes the marked slots; ps_pool_push_freed must follow the step's last drain to write them.
// Start point: the stored position (sx, sy, sz) when sx is not null (particle shifting on, M1-045: the shift also moves
// particles), else x - dt u, the position before the drift of ps_wcsph_integrate (x += dt u) up to rounding. That rounding
// can change a decision at the plane, so runs without shifting keep x - dt u.
extern "C" __global__ void ps_pool_drain(
    double *x, double *y, double *z, double *vx, double *vy, double *vz,
    const double *sx, const double *sy, const double *sz,
    unsigned int *removed, unsigned int cap, double dt,
    double cx, double cy, double cz, double nx, double ny, double nz,
    double ux, double uy, double uz, double wx, double wy, double wz, double ha, double hb,
    double park_x0, double park_dx, double py0, double pz0, double pcell, unsigned int pny, unsigned int pnz,
    unsigned int *freed_mask, unsigned int *freed_group, unsigned long long *cnt) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= cap || removed[i]) return;
    double bx = x[i], by = y[i], bz = z[i];
    double ax, ay, az;
    if (sx) { ax = sx[i]; ay = sy[i]; az = sz[i]; }
    else { ax = bx - dt * vx[i]; ay = by - dt * vy[i]; az = bz - dt * vz[i]; }
    double d0 = ((ax - cx) * nx + (ay - cy) * ny) + (az - cz) * nz;
    double d1 = ((bx - cx) * nx + (by - cy) * ny) + (bz - cz) * nz;
    if (!(d0 < 0.0 && d1 >= 0.0)) return;
    double t = d0 / (d0 - d1);
    double rx = (ax + t * (bx - ax)) - cx, ry = (ay + t * (by - ay)) - cy, rz = (az + t * (bz - az)) - cz;
    double su = (rx * ux + ry * uy) + rz * uz;
    double sv = (rx * wx + ry * wy) + rz * wz;
    if (!(fabs(su) <= ha && fabs(sv) <= hb)) return;
    removed[i] = 1u;
    park(i, x, y, z, park_x0, park_dx, py0, pz0, pcell, pny, pnz);
    vx[i] = 0.0; vy[i] = 0.0; vz[i] = 0.0;
    atomicOr(&freed_mask[i / 32], 1u << (i % 32));
    atomicAdd(&freed_group[i / GROUP_SLOTS], 1u);
    atomicAdd(&cnt[C_FREE_TOP], 1ull);
    atomicAdd(&cnt[C_DRAINED], 1ull);
}

// Runaway oil (M1-081): an active particle whose speed after the step's kick is above the limit leaves the pool for good: flagged, parked,
// at rest, counted in cnt[C_EXCLUDED]. Runs after ps_wcsph_integrate (which is not changed by it) and before the particle shift and the
// drains, so it is in no sum after this step and no drain can count it again. Its slot stays off the free stack, as a collector's:
// only drained slots are reused. A non-finite state is left to the guard. The row log[EXCLUDED_ROW * k] = step, id, x, y, z, u, v, w (after
// the drift) is written for the first log_cap particles; the count goes on when the log is full.
extern "C" __global__ void ps_pool_exclude(
    double *x, double *y, double *z, double *vx, double *vy, double *vz, unsigned int *removed, const unsigned long long *ids,
    unsigned int cap, double u2_limit, unsigned long long step,
    double park_x0, double park_dx, double py0, double pz0, double pcell, unsigned int pny, unsigned int pnz,
    double *log, unsigned long long log_cap, unsigned long long *cnt) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= cap || removed[i]) return;
    double u = vx[i], v = vy[i], w = vz[i];
    double u2 = u * u + v * v + w * w;
    if (!(isfinite(u2) && u2 > u2_limit)) return;
    unsigned long long k = atomicAdd(&cnt[C_EXCLUDED], 1ull);
    if (k < log_cap) {
        double *r = log + EXCLUDED_ROW * k;
        r[0] = (double)step; r[1] = (double)ids[i];
        r[2] = x[i]; r[3] = y[i]; r[4] = z[i]; r[5] = u; r[6] = v; r[7] = w;
    }
    removed[i] = 1u;
    park(i, x, y, z, park_x0, park_dx, py0, pz0, pcell, pny, pnz);
    vx[i] = 0.0; vy[i] = 0.0; vz[i] = 0.0;
}

// Writes the slots marked by this step's drains on the free stack in descending order: the slot with r marked slots
// below it goes to free_stack[top - 1 - r]. Launch one block of GROUP_WORDS threads per group; thread = mask word.
// A group without marked slots returns after one read. Clears its mask words; the host clears freed_group before
// the next step's drains (other groups read it here).
extern "C" __global__ void ps_pool_push_freed(
    unsigned int *freed_mask, const unsigned int *freed_group, unsigned int words,
    unsigned int *free_stack, const unsigned long long *cnt) {
    __shared__ unsigned int ones[GROUP_WORDS];
    __shared__ unsigned long long below;
    unsigned int g = blockIdx.x, t = threadIdx.x;
    if (freed_group[g] == 0) return;
    // Marked slots in the groups below this one, summed by all threads of the block.
    if (t == 0) below = 0;
    __syncthreads();
    unsigned long long part = 0;
    for (unsigned int j = t; j < g; j += GROUP_WORDS) part += freed_group[j];
    if (part) atomicAdd(&below, part);
    unsigned int w = g * GROUP_WORDS + t;
    unsigned int m = w < words ? freed_mask[w] : 0u;
    ones[t] = __popc(m);
    __syncthreads();
    if (m == 0) return;
    unsigned long long rank = below;
    for (unsigned int j = 0; j < t; j++) rank += ones[j];
    unsigned long long top = cnt[C_FREE_TOP];
    freed_mask[w] = 0u;
    while (m) {
        free_stack[top - 1 - rank] = w * 32 + (unsigned int)(__ffs((int)m) - 1);
        rank++;
        m &= m - 1;
    }
}

// Block-reduced count of active slots, and of active slots outside the box [lo, hi] (escaped).
// out[0] += active, out[1] += escaped.
extern "C" __global__ void ps_pool_count(
    const double *x, const double *y, const double *z, const unsigned int *removed, unsigned int cap,
    double lx, double ly, double lz, double hx, double hy, double hz, unsigned long long *out) {
    __shared__ unsigned int sa[256], se[256];
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    unsigned int a = 0, e = 0;
    if (i < cap && !removed[i]) {
        a = 1;
        double px = x[i], py = y[i], pz = z[i];
        if (!(px >= lx && px <= hx && py >= ly && py <= hy && pz >= lz && pz <= hz)) e = 1;
    }
    sa[threadIdx.x] = a; se[threadIdx.x] = e;
    __syncthreads();
    for (unsigned int s = blockDim.x / 2; s > 0; s >>= 1) {
        if (threadIdx.x < s) { sa[threadIdx.x] += sa[threadIdx.x + s]; se[threadIdx.x] += se[threadIdx.x + s]; }
        __syncthreads();
    }
    if (threadIdx.x == 0) {
        if (sa[0]) atomicAdd(&out[0], (unsigned long long)sa[0]);
        if (se[0]) atomicAdd(&out[1], (unsigned long long)se[0]);
    }
}

// Per-step ledger, one thread. Inventory = active slots counted by ps_pool_count (independent of the counters).
// residual = (active - prev_active) - ((E - prev_E) - (D - prev_D) - (C - prev_C) - (X - prev_X)), in particles (X: excluded).
// led: 0 prev_active 1 prev_E 2 prev_D 3 prev_C 4 max |residual| 5 steps with residual != 0 6 steps checked
//      7 min active 8 max active 9 max escaped (any step) 10 prev_X
// count[0..2) is the ps_pool_count output of this step; it is zeroed here for the next step.
extern "C" __global__ void ps_pool_ledger(unsigned long long *count, const unsigned long long *cnt,
                                          const unsigned int *captured, unsigned long long *led) {
    if (blockIdx.x != 0 || threadIdx.x != 0) return;
    long long a = (long long)count[0];
    long long e = (long long)cnt[C_EMITTED], d = (long long)cnt[C_DRAINED];
    long long c = captured ? (long long)captured[0] : 0;
    long long o = (long long)cnt[C_EXCLUDED];
    long long res = (a - (long long)led[0]) - ((e - (long long)led[1]) - (d - (long long)led[2]) - (c - (long long)led[3]) - (o - (long long)led[10]));
    unsigned long long r = (unsigned long long)(res < 0 ? -res : res);
    if (r > led[4]) led[4] = r;
    if (r) led[5] += 1;
    led[6] += 1;
    if ((unsigned long long)a < led[7]) led[7] = (unsigned long long)a;
    if ((unsigned long long)a > led[8]) led[8] = (unsigned long long)a;
    if (count[1] > led[9]) led[9] = count[1];
    led[0] = (unsigned long long)a; led[1] = (unsigned long long)e; led[2] = (unsigned long long)d; led[3] = (unsigned long long)c; led[10] = (unsigned long long)o;
    count[0] = 0; count[1] = 0;
}

// Gauge: block-reduced count of active slots inside the box [lo, hi] into *out.
extern "C" __global__ void ps_pool_gauge(
    const double *x, const double *y, const double *z, const unsigned int *removed, unsigned int cap,
    double lx, double ly, double lz, double hx, double hy, double hz, unsigned long long *out) {
    __shared__ unsigned int sa[256];
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    unsigned int a = 0;
    if (i < cap && !removed[i]) {
        double px = x[i], py = y[i], pz = z[i];
        if (px >= lx && px < hx && py >= ly && py < hy && pz >= lz && pz < hz) a = 1;
    }
    sa[threadIdx.x] = a;
    __syncthreads();
    for (unsigned int s = blockDim.x / 2; s > 0; s >>= 1) {
        if (threadIdx.x < s) sa[threadIdx.x] += sa[threadIdx.x + s];
        __syncthreads();
    }
    if (threadIdx.x == 0 && sa[0]) atomicAdd(out, (unsigned long long)sa[0]);
}

// Multi-outlet fused drain + active/escaped count in one pass (M1-115 Priority #3, Fusion 3D).
// Compiled with -fmad=false so every outlet crossing decision is 100% bit-identical to ps_pool_drain.
#define PS_MAX_POOL_OUTLETS 4

struct PoolOutletDesc {
    double cx, cy, cz;
    double nx, ny, nz;
    double ux, uy, uz;
    double wx, wy, wz;
    double ha, hb;
};

struct PoolOutletPack {
    unsigned int count;
    unsigned int pad0;
    PoolOutletDesc outlets[PS_MAX_POOL_OUTLETS];
};

extern "C" __global__ void ps_pool_drain_and_count(
    double *x, double *y, double *z, double *vx, double *vy, double *vz,
    const double *sx, const double *sy, const double *sz,
    unsigned int *removed, unsigned int cap, double dt,
    PoolOutletPack pack,
    double park_x0, double park_dx, double py0, double pz0, double pcell, unsigned int pny, unsigned int pnz,
    unsigned int *freed_mask, unsigned int *freed_group, unsigned long long *cnt,
    double lx, double ly, double lz, double hx, double hy, double hz, unsigned long long *count_out) {
    __shared__ unsigned int sa[256], se[256];
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    unsigned int a = 0, e = 0;
    if (i < cap && !removed[i]) {
        double bx = x[i], by = y[i], bz = z[i];
        bool drained = false;
        if (pack.count > 0) {
            double ax, ay, az;
            if (sx) { ax = sx[i]; ay = sy[i]; az = sz[i]; }
            else { ax = bx - dt * vx[i]; ay = by - dt * vy[i]; az = bz - dt * vz[i]; }
            for (unsigned int o = 0; o < pack.count; ++o) {
                const PoolOutletDesc &od = pack.outlets[o];
                double d0 = ((ax - od.cx) * od.nx + (ay - od.cy) * od.ny) + (az - od.cz) * od.nz;
                double d1 = ((bx - od.cx) * od.nx + (by - od.cy) * od.ny) + (bz - od.cz) * od.nz;
                if (!(d0 < 0.0 && d1 >= 0.0)) continue;
                double t = d0 / (d0 - d1);
                double rx = (ax + t * (bx - ax)) - od.cx;
                double ry = (ay + t * (by - ay)) - od.cy;
                double rz = (az + t * (bz - az)) - od.cz;
                double su = (rx * od.ux + ry * od.uy) + rz * od.uz;
                double sv = (rx * od.wx + ry * od.wy) + rz * od.wz;
                if (!(fabs(su) <= od.ha && fabs(sv) <= od.hb)) continue;
                removed[i] = 1u;
                park(i, x, y, z, park_x0, park_dx, py0, pz0, pcell, pny, pnz);
                vx[i] = 0.0; vy[i] = 0.0; vz[i] = 0.0;
                atomicOr(&freed_mask[i / 32], 1u << (i % 32));
                atomicAdd(&freed_group[i / GROUP_SLOTS], 1u);
                atomicAdd(&cnt[C_FREE_TOP], 1ull);
                atomicAdd(&cnt[C_DRAINED], 1ull);
                drained = true;
                break;
            }
        }
        if (!drained) {
            a = 1;
            if (!(bx >= lx && bx <= hx && by >= ly && by <= hy && bz >= lz && bz <= hz)) e = 1;
        }
    }
    sa[threadIdx.x] = a; se[threadIdx.x] = e;
    __syncthreads();
    for (unsigned int s = blockDim.x / 2; s > 0; s >>= 1) {
        if (threadIdx.x < s) { sa[threadIdx.x] += sa[threadIdx.x + s]; se[threadIdx.x] += se[threadIdx.x + s]; }
        __syncthreads();
    }
    if (threadIdx.x == 0) {
        if (sa[0]) atomicAdd(&count_out[0], (unsigned long long)sa[0]);
        if (se[0]) atomicAdd(&count_out[1], (unsigned long long)se[0]);
    }
}

// Multi-gauge box count in one pass (up to 8 gauges per launch, M1-115 Priority #3, Fusion 3D).
#define PS_MAX_POOL_GAUGES 8

struct PoolGaugeDesc {
    double lx, ly, lz;
    double hx, hy, hz;
};

struct PoolGaugePack {
    unsigned int count;
    unsigned int pad0;
    PoolGaugeDesc gauges[PS_MAX_POOL_GAUGES];
};

extern "C" __global__ void ps_pool_gauges_multi(
    const double *x, const double *y, const double *z, const unsigned int *removed, unsigned int cap,
    PoolGaugePack pack, unsigned long long *out) {
    __shared__ unsigned int sm[PS_MAX_POOL_GAUGES][8];
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    unsigned int lane = threadIdx.x & 31u;
    unsigned int warp = threadIdx.x >> 5;
    bool active = (i < cap && !removed[i]);
    double px = 0.0, py = 0.0, pz = 0.0;
    if (active) {
        px = x[i]; py = y[i]; pz = z[i];
    }
    for (unsigned int g = 0; g < pack.count; ++g) {
        const PoolGaugeDesc &gd = pack.gauges[g];
        bool hit = active && (px >= gd.lx && px < gd.hx && py >= gd.ly && py < gd.hy && pz >= gd.lz && pz < gd.hz);
        unsigned int m = __ballot_sync(0xffffffffu, hit);
        if (lane == 0) sm[g][warp] = __popc(m);
    }
    __syncthreads();
    if (threadIdx.x < pack.count) {
        unsigned int g = threadIdx.x;
        unsigned int n_warps = (blockDim.x + 31u) >> 5;
        unsigned int sum = 0;
        for (unsigned int w = 0; w < n_warps; ++w) sum += sm[g][w];
        if (sum) atomicAdd(&out[g], (unsigned long long)sum);
    }
}
