// The rates kernels of kernels/wcsph.cu, compiled for the host and run particle after particle (tests/suction_evening.rs, M1-118): the kernel source itself is
// checked where there is no card. It shows the formulas, not what the card's compiler makes of them; the GPU tests do that.
// stdin, doubles: liquid, walls, then the eleven numbers below, x, y, z of all, vx, vy, vz, rho of the liquid. stdout, doubles: for each of the twelve
// kernels the density rates, the accelerations and the wall loads.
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
static Row in(size_t n) { Row v(n); if (fread(v.data(), 8, n, stdin) != n) throw "short input"; return v; }

int main() {
    const Row q = in(13);
    const unsigned int n_fluid = (unsigned int)q[0], n_wall = (unsigned int)q[1], n = n_fluid + n_wall, max_nb = n;
    const double h = q[2], alpha = q[3], mass = q[4], wall_volume = q[5], rho0 = q[6], c0 = q[7], mu = q[8], gx = q[9], gy = q[10], gz = q[11], delta = q[12];
    const Row px = in(n), py = in(n), pz = in(n), pu = in(n_fluid), pv = in(n_fluid), pw_ = in(n_fluid), pr = in(n_fluid), none(n_wall + 1, 0.0);
    const double *x = px.data(), *y = py.data(), *z = pz.data(), *vx = pu.data(), *vy = pv.data(), *vz = pw_.data(), *rho = pr.data();
    std::vector<unsigned int> counts_(n, n - 1), list_((size_t)n * n), group(n_wall + 1, 1);
    for (unsigned int i = 0; i < n; ++i) for (unsigned int j = 0, k = 0; j < n; ++j) if (j != i) list_[(size_t)i * n + k++] = j;
    const unsigned int *counts = counts_.data(), *list = list_.data(), *offsets = nullptr, *wall_group = group.data();
    const double *wvx = none.data(), *wvy = wvx, *wvz = wvx, *gvx = wvx, *gvy = wvx, *gvz = wvx, *wnx = wvx, *wny = wvx, *wnz = wvx, *wdepth = wvx, *wax = wvx, *way = wvx,
        *waz = wvx, *pw = wvx, *ksum = nullptr;
    const int pooled = 0, limiter = 1, visc_form = 0, wall_mode = 0, loads = 1, wall_accel = 0, wall_pmode = 0, wall_pclamp = 0, pfloor_on = 1, wall_vdens = 0, wall_dnormal = 0;
    const double d_floor = 0.0, period_z = 0.0, pfloor = -1e5, wall_vnear = 0.0, floor_below = 0.0;
    const unsigned int shared_cap = 4 * n_fluid;
    std::vector<unsigned int> owner(n_fluid), key(2 * shared_cap);
    Row split(6 * shared_cap);
    unsigned int *body_owner = owner.data(), *shared_key = key.data(), count = 0, *shared_count = &count;
    double *shared_load = split.data();
#define RUN(...) { \
        Row a(3 * n_fluid, 0.0), rate(n_fluid, 0.0), load(12 * n_fluid, 0.0); \
        double *ax = a.data(), *ay = ax + n_fluid, *az = ay + n_fluid, *drho = rate.data(), *wall_load = load.data(); \
        count = 0; \
        for (blockIdx.x = 0; blockIdx.x < n_fluid; ++blockIdx.x) __VA_ARGS__; \
        for (const Row *r : {&rate, &a, &load}) fwrite(r->data(), 8, r->size(), stdout); }
    RUN(ps_wcsph_rates(PS_RATES_ARGS)) RUN(ps_wcsph_rates_no_evening(PS_RATES_ARGS))
    RUN(ps_wcsph_rates_bodies(PS_RATES_ARGS, PS_BODY_ARGS)) RUN(ps_wcsph_rates_bodies_no_evening(PS_RATES_ARGS, PS_BODY_ARGS))
    RUN(ps_wcsph_density_rate(PS_RATES_ARGS)) RUN(ps_wcsph_density_rate_no_evening(PS_RATES_ARGS))
    RUN(ps_wcsph_rates_f32(PS_RATES_ARGS)) RUN(ps_wcsph_rates_no_evening_f32(PS_RATES_ARGS))
    RUN(ps_wcsph_rates_bodies_f32(PS_RATES_ARGS, PS_BODY_ARGS)) RUN(ps_wcsph_rates_bodies_no_evening_f32(PS_RATES_ARGS, PS_BODY_ARGS))
    RUN(ps_wcsph_density_rate_f32(PS_RATES_ARGS)) RUN(ps_wcsph_density_rate_no_evening_f32(PS_RATES_ARGS))
    return 0;
}
