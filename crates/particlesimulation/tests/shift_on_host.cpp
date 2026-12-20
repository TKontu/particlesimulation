// The particle shift of kernels/wcsph.cu in double and in single precision, compiled for the host and run particle after particle (tests/shift_single_precision.rs,
// M1-115): the kernel source itself is checked where there is no card. It shows the formulas and their rounding, not what the card's compiler makes of them; the GPU
// tests do that.
// stdin, doubles: the fifteen numbers below; x, y, z of liquid and walls; vx, vy, vz, rho, removed of the liquid; S, Gx, Gy, Gz of the wall map per liquid particle.
// stdout, doubles, first in double and then in single precision: sx, sy, sz, and the class of each particle: 0 below surf_lo, 1 up to surf_hi, 2 above.
#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <vector>
#define __device__
#define __global__
#define __forceinline__ inline
struct { unsigned int x; } blockIdx, blockDim{1}, threadIdx{0};
template <typename T> T atomicAdd(T *p, T v) { T o = *p; *p += v; return o; }
template <typename T> T atomicMax(T *p, T v) { T o = *p; if (v > o) *p = v; return o; }
template <typename T> T atomicCAS(T *p, T old, T v) { T o = *p; if (o == old) *p = v; return o; }
inline long long __double_as_longlong(double v) { long long q; memcpy(&q, &v, 8); return q; }
#include "../../../kernels/wcsph.cu"

typedef std::vector<double> Row;
static Row in(size_t n) { Row v(n); if (n && fread(v.data(), 8, n, stdin) != n) throw "short input"; return v; }

// Every other particle for a few; else by cells of the kernel's reach. Empty slots lie far away and stay out of the cells.
struct Lists { std::vector<unsigned int> counts, offsets, ids; };
static Lists lists(const Row &x, const Row &y, const Row &z, const Row &removed, double reach, bool all) {
    const unsigned int n = (unsigned int)x.size();
    const auto gone = [&](unsigned int i) { return i < removed.size() && removed[i] != 0.0; };
    Lists l;
    l.counts.resize(n); l.offsets.resize(n);
    double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
    for (unsigned int i = 0; i < n; ++i) if (!gone(i)) {
        const double p[3] = {x[i], y[i], z[i]};
        for (int k = 0; k < 3; ++k) { lo[k] = fmin(lo[k], p[k]); hi[k] = fmax(hi[k], p[k]); }
    }
    const double a = reach * (1.0 + 1e-6);
    size_t m[3];
    for (int k = 0; k < 3; ++k) m[k] = all ? 1 : (size_t)((hi[k] - lo[k]) / a) + 1;
    const auto at = [&](double v, int k) { return all ? (size_t)0 : (size_t)((v - lo[k]) / a); };
    std::vector<std::vector<unsigned int>> cells(m[0] * m[1] * m[2]);
    for (unsigned int i = 0; i < n; ++i) if (!gone(i)) cells[at(x[i], 0) + m[0] * (at(y[i], 1) + m[1] * at(z[i], 2))].push_back(i);
    for (unsigned int i = 0; i < n; ++i) {
        l.offsets[i] = (unsigned int)l.ids.size();
        if (gone(i)) continue;
        const size_t c[3] = {at(x[i], 0), at(y[i], 1), at(z[i], 2)};
        for (size_t w = c[2] ? c[2] - 1 : 0; w <= c[2] + 1 && w < m[2]; ++w) for (size_t v = c[1] ? c[1] - 1 : 0; v <= c[1] + 1 && v < m[1]; ++v)
            for (size_t u = c[0] ? c[0] - 1 : 0; u <= c[0] + 1 && u < m[0]; ++u) for (unsigned int j : cells[u + m[0] * (v + m[1] * w)]) {
                const double dx = x[j] - x[i], dy = y[j] - y[i], dz = z[j] - z[i];
                if (j != i && (all || dx * dx + dy * dy + dz * dz < a * a)) l.ids.push_back(j);
            }
        l.counts[i] = (unsigned int)l.ids.size() - l.offsets[i];
    }
    return l;
}

int main() {
    const Row q = in(15);
    const unsigned int n_fluid = (unsigned int)q[0], n = n_fluid + (unsigned int)q[1], max_nb = n;
    const double h = q[2], alpha = q[3], mass = q[4], wall_volume = q[5], period_z = q[6];
    const Row px = in(n), py = in(n), pz = in(n), pu = in(n_fluid), pv = in(n_fluid), pw = in(n_fluid), pr = in(n_fluid), gone = in(n_fluid), sums = in(4 * (size_t)n_fluid);
    const Lists l = lists(px, py, pz, gone, 2.0 * h, n <= 4000 || period_z > 0.0);
    std::vector<unsigned int> removed_(n_fluid);
    for (unsigned int i = 0; i < n_fluid; ++i) removed_[i] = gone[i] != 0.0;
    const double *x = px.data(), *y = py.data(), *z = pz.data(), *rho = pr.data();
    const unsigned int *counts = l.counts.data(), *list = l.ids.data(), *offsets = l.offsets.data(), *removed = removed_.data();
    const int pooled = 1;
    // For the class: every particle moves at 1 m/s, and a huge G in the place of that of the map makes the sum of the shift something else than 0 for sure. Gamma does not
    // contain G, so there is a shift exactly where Gamma reaches surf_lo.
    const Row one(n_fluid, 1.0), zero(n_fluid, 0.0);
    Row probe(sums);
    for (unsigned int i = 0; i < n_fluid; ++i) { probe[n_fluid + i] = 1e12; probe[2 * (size_t)n_fluid + i] = probe[3 * (size_t)n_fluid + i] = 0.0; }
#define RUN(PLAIN, WITH_MAP) { \
        Row s(3 * (size_t)n_fluid, 0.0), t(3 * (size_t)n_fluid, 0.0), cls(n_fluid, 0.0); \
        { \
            const double *vx = pu.data(), *vy = pv.data(), *vz = pw.data(), coef = q[7], dt = q[8], w_dp = q[9], surf_lo = q[10], surf_hi = q[11], max_shift = q[12]; \
            const int wall_mode = (int)q[13]; \
            double *sx = s.data(), *sy = sx + n_fluid, *sz = sy + n_fluid; \
            for (blockIdx.x = 0; blockIdx.x < n_fluid; ++blockIdx.x) { if (q[14] != 0.0) WITH_MAP(PS_SHIFT_ARGS, sums.data()); else PLAIN(PS_SHIFT_ARGS); } \
        } \
        for (int k = 10; k < 12; ++k) { \
            const double *vx = one.data(), *vy = zero.data(), *vz = zero.data(), coef = 1.0, dt = 1.0, w_dp = q[9], surf_lo = q[k], surf_hi = 0.0, max_shift = 1e300; \
            const int wall_mode = 0; \
            double *sx = t.data(), *sy = sx + n_fluid, *sz = sy + n_fluid; \
            for (blockIdx.x = 0; blockIdx.x < n_fluid; ++blockIdx.x) { WITH_MAP(PS_SHIFT_ARGS, probe.data()); cls[blockIdx.x] += sx[blockIdx.x] != 0.0; } \
        } \
        for (const Row *r : {&s, &cls}) if (fwrite(r->data(), 8, r->size(), stdout) != r->size()) return 1; }
    RUN(ps_particle_shift, ps_particle_shift_map)
    RUN(ps_particle_shift_f32, ps_particle_shift_map_f32)
    return 0;
}
