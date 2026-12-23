// Riemann WCSPH (M1-001): one constant-property liquid, stationary dummy-particle walls, gravity.
// Particle layout: ids [0, n_fluid) are fluid, [n_fluid, n) are wall particles; positions are the
// same SoA buffers the M0-002 neighbour search reads. Neighbour lists come from that search.
//
// Pair convention (SPHinXsys): e = (r_j - r_i)/r, dW = dW/dr <= 0 (Wendland C2, support 2h).
//   u_L = u_i.e, u_R = u_j.e, rho_bar = (rho_i + rho_j)/2
//   p*  = (rho_j p_i + rho_i p_j)/(rho_i + rho_j) + 0.5 beta rho_bar c (u_L - u_R),
//         beta = min(3 max(u_L - u_R, 0)/c, 1) with the low-dissipation limiter (Zhang et al. 2017,
//         `limiter` = 1), else beta = 1 (full acoustic Riemann dissipation, M1-001 default: with
//         continuity density the limited form let a bulk lattice instability grow, see NOTES.md)
//         With wall_dnormal = 1 (M1-056, opt-in) u_L - u_R of a wall pair is ((u_i - u_j).n)(n.e) here, n = wall normal into the
//         fluid: a sliding wall approaches upstream and recedes downstream, and the limiter would keep only the push.
//   du_i/dt  += 2 p* V_j dW e / rho_i                    (pressure)
//            += 2 mu V_j dW/r (u_i - u_j) / rho_i        (Morris laminar viscosity, visc_form 0)
//            += 2 (d+2) mu V_j dW/r ((u_i - u_j).e) e / rho_i  (central pair force, Monaghan 2005,
//               visc_form 1, d = 3: same bulk Laplacian for divergence-free flow, conserves angular
//               momentum, so wall torques carry the full shear stress; see M1-002 NOTES)
//   u*  = (u_L + u_R)/2 + dP/(2 rho_bar c),  dP = (p_i - p_j) + rho_bar g.(r_j - r_i)
//         (Riemann interface velocity; dP is the jump net of the hydrostatic difference, so a fluid
//          at hydrostatic rest has dP = 0 and the density dissipation does not drift it)
//         With wall_vdens = 1 (M1-047, opt-in) u_R of a wall pair is v_w.e here, in the density rate only: with the ghost
//         velocity 2 v_w - u_i a particle nearing a wall gains density at twice the rate the spacing closes.
//         With wall_vnear > 0 as well (M1-055, opt-in) a wall pair closer than wall_vnear and closing, (u_i - v_w).e > 0,
//         keeps the ghost velocity here: liquid that drifts into the wall builds up pressure sooner.
//   drho_i/dt += 2 rho_i V_j (u_L - u*) (-dW)            (continuity with Riemann dissipation)
//            += delta h c 2 psi V_j (-dW)/r, psi = rho_j - rho_i - rho0 g.(r_j - r_i)/c^2 (delta-SPH, fluid j, delta > 0)
// Gravity is a vector g = (gx, gy, gz) (M1-003; M1-001/M1-002 pass (0, 0, -g) or 0).
// Wall particle j seen from fluid i: rho_j = rho_i, p_j = p_i + rho_i g.(r_j - r_i) (hydrostatic
// extrapolation as in SPHinXsys' Riemann wall; with wall_accel = 1, g -> g - a_w for the prescribed wall
// acceleration a_w, Adami et al. 2012, also in dP), V_j = dp^3, and the no-slip ghost velocity
// u_j = 2 v_w - u_i (M1-002; v_w = prescribed wall-particle velocity, 0 for stationary walls, which
// reproduces the M1-001 rule u_j = -u_i exactly).
// With adami = 1 the ghost velocity is per wall particle instead of per pair (Adami et al. 2012):
// u_j = 2 v_w - u~_j, u~_j the Shepard (W-weighted) mean of fluid velocities around wall particle j
// (ps_wall_ghost_velocity). On a curved moving wall the per-pair mirror 2 v_w - u_i shears a fluid in
// rigid rotation (u_i - v_w(r_j) = w x (r_i - r_j) != 0); the Shepard mean does not (see M1-002 NOTES).
// With wall_mode = 2 (extrapolated, Morris et al. 1997) the ghost velocity is the linear extrapolation
// of the fluid velocity through the wall surface: u_j = v_w - (d_j / d_i) (u_i - v_w), d_j = depth of
// wall particle j below the surface (stored), d_i = (r_i - r_j).n_j - d_j the fluid particle's height
// above the local tangent plane (n_j = surface normal into the fluid, rotated with the body), floored
// at d_floor. wall_mode: 0 mirror (2 v_w - u_i), 1 Shepard (adami), 2 extrapolated.
// Optional periodic z (period_z > 0): dz is the minimum image, positions wrap into [0, period_z).
// No suction where there is little liquid (M1-068, opt-in, floor_below > 0): a fluid particle whose kernel sum over rest (ksum,
// ps_kernel_sum, once per step) is below floor_below is floored at 0 as a fluid by the M1-017 cut-off (momentum flux only) and, for its wall
// pairs, as by the M1-016 clamp (the wall pressure it sees, also in dP). The Shepard mean of ps_wall_pressure keeps the raw pressures.
// Wall loads: for each fluid i the force its wall pairs exert on wall group b (0 = stationary,
// 1 = all moving bodies together), F_b = -m_i * sum a_ij, and its moment about the global origin, r_j x F_ij, are
// written per fluid particle (f64); the host sums them (Solver::wall_loads).
// Per-body loads (M1-018, ps_wcsph_rates_bodies, launched only on load steps with two or more bodies): the same
// kernel also writes body_owner[i] = the one moving group particle i loads (its moving-body row is then that body's
// load), 0 = none, PS_SHARED = several. A shared particle walks its list once more per body and appends one record
// (i, group, F, M) per body to a list sized by such contacts, not by bodies x particles. shared_count counts all
// records, also those beyond shared_cap: the host then grows the list and relaunches (Solver::wall_loads_by_body).

// Neighbour ids of particle i in either list layout (M1-014): pooled = 0: max_nb slots per particle; pooled = 1:
// counts[i] ids from offsets[i] in the shared pool (kernels/neighbours.cu). Same ids in the same order.
__device__ __forceinline__ const unsigned int *neighbour_ids(const unsigned int *list, const unsigned int *offsets, int pooled,
                                                             unsigned int max_nb, unsigned int i) {
    return list + (pooled ? (size_t)offsets[i] : (size_t)i * max_nb);
}

__device__ __forceinline__ double wendland_w(double r, double h, double alpha) {
    double q = r / h;
    if (q >= 2.0) return 0.0;
    double t = 1.0 - 0.5 * q;
    return alpha * t * t * t * t * (2.0 * q + 1.0);
}

// Per-wall ghost velocity 2 v_w - u~ (Shepard mean of fluid neighbours; no fluid neighbour: v_w).
extern "C" __global__ void ps_wall_ghost_velocity(
    const double *x, const double *y, const double *z, const double *vx, const double *vy, const double *vz,
    unsigned int n_fluid, unsigned int n_wall,
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb,
    double h, double alpha, double period_z,
    const double *wvx, const double *wvy, const double *wvz, double *gvx, double *gvy, double *gvz) {
    unsigned int k = blockIdx.x * blockDim.x + threadIdx.x;
    if (k >= n_wall) return;
    unsigned int j = n_fluid + k;
    double xj = x[j], yj = y[j], zj = z[j];
    double su = 0.0, sv = 0.0, sw = 0.0, sW = 0.0;
    unsigned int c = counts[j];
    if (c > max_nb) c = max_nb;
    const unsigned int *ids = neighbour_ids(list, offsets, pooled, max_nb, j);
    for (unsigned int q = 0; q < c; ++q) {
        unsigned int i = ids[q];
        if (i >= n_fluid) continue;
        double dx = x[i] - xj, dy = y[i] - yj, dz = z[i] - zj;
        if (period_z > 0.0) dz -= period_z * rint(dz / period_z);
        double W = wendland_w(sqrt(dx * dx + dy * dy + dz * dz), h, alpha);
        su += W * vx[i]; sv += W * vy[i]; sw += W * vz[i]; sW += W;
    }
    double a = wvx[k], b = wvy[k], e = wvz[k];
    if (sW > 0.0) { gvx[k] = 2.0 * a - su / sW; gvy[k] = 2.0 * b - sv / sW; gvz[k] = 2.0 * e - sw / sW; }
    else { gvx[k] = a; gvy[k] = b; gvz[k] = e; }
}

// Wall pressure (M1-016, opt-in; Adami et al. 2012 generalised wall boundary, eq. 27, as in SPHinXsys and
// DualSPHysics mDBC's Shepard-weighted boundary extrapolation): per wall particle w,
//   p_w = (sum_f p_f W_wf + (g - a_w).sum_f rho_f (r_w - r_f) W_wf) / sum_f W_wf     (no fluid neighbour: p_w = 0)
// clamp = 1: p_w = max(p_w, 0) (no wall suction; DualSPHysics mDBC keeps boundary density >= rho0, English et al. 2022).
// The rates kernel then uses p_j = p_w, rho_j = rho0 + p_w / c0^2 for every fluid i seeing w (wall_pmode = 1).
extern "C" __global__ void ps_wall_pressure(
    const double *x, const double *y, const double *z, const double *rho,
    unsigned int n_fluid, unsigned int n_wall,
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb,
    double h, double alpha, double period_z, double rho0, double c0, double gx, double gy, double gz,
    int wall_accel, const double *wax, const double *way, const double *waz, int clamp,
    const unsigned int *removed, double *pw) {
    unsigned int k = blockIdx.x * blockDim.x + threadIdx.x;
    if (k >= n_wall) return;
    unsigned int j = n_fluid + k;
    double xj = x[j], yj = y[j], zj = z[j];
    double ax = gx, ay = gy, az = gz;
    if (wall_accel) { ax -= wax[k]; ay -= way[k]; az -= waz[k]; }
    double sp = 0.0, sW = 0.0, sh = 0.0;
    unsigned int c = counts[j];
    if (c > max_nb) c = max_nb;
    const unsigned int *ids = neighbour_ids(list, offsets, pooled, max_nb, j);
    for (unsigned int q = 0; q < c; ++q) {
        unsigned int i = ids[q];
        if (i >= n_fluid || removed[i]) continue;
        double dx = xj - x[i], dy = yj - y[i], dz = zj - z[i];  // r_w - r_f
        if (period_z > 0.0) dz -= period_z * rint(dz / period_z);
        double W = wendland_w(sqrt(dx * dx + dy * dy + dz * dz), h, alpha);
        if (W <= 0.0) continue;
        sp += W * c0 * c0 * (rho[i] - rho0);
        sh += W * rho[i] * (ax * dx + ay * dy + az * dz);
        sW += W;
    }
    double p = sW > 0.0 ? (sp + sh) / sW : 0.0;
    if (clamp && p < 0.0) p = 0.0;
    pw[k] = p;
}

// Precision (M1-007): the pair maths is a template on R. ps_wcsph_rates (R = double) is the FP64 path,
// unchanged in its arithmetic; ps_wcsph_rates_f32 (R = float) evaluates the kernel, Riemann flux and
// viscous term in FP32 and sums them per particle in FP32. Kept in FP64 in both: stored state (positions,
// velocities, density), the pair separation r_j - r_i (subtracted in double before the cast, so no
// cancellation of absolute coordinates), the density offsets rho - rho0 behind the pressures, and the
// wall-load accumulators (forces and moments summed over pairs and then over particles).
template <typename R>
__device__ __forceinline__ R wendland_dw_t(R r, R h, R alpha) {
    R q = r / h;
    if (q >= R(2)) return R(0);
    R t = R(1) - R(0.5) * q;
    return alpha / h * (R(-5) * q) * t * t * t;
}

#define PS_SHARED 0xffffffffu
#define PS_TENSION_SUMS 20

// DENSITY_ONLY (M1-060): the second pass of the opt-in update order; writes drho and nothing else.
// PROFILE (M1-074): the DualSPHysics-like profile, see ps_wall_mirror_point. Entry points *_profile; without it the code is the one before.
// TENSION (M1-078): the tension control, see surface_flag_impl. Entry points *_tension; without it the code is the one before.
template <typename R, bool BODIES, bool DENSITY_ONLY = false, bool PROFILE = false, bool TENSION = false>
__device__ __forceinline__ void wcsph_rates_impl(
    const double *x, const double *y, const double *z,
    const double *vx, const double *vy, const double *vz, const double *rho,
    unsigned int n_fluid,
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb,
    double h_d, double alpha_d, double mass_d, double wall_volume_d, double rho0, double c0_d, double mu_d,
    double gx_d, double gy_d, double gz_d, int limiter, double beta_min_d, double inv_vcut2_d, int visc_form,
    const double *wvx, const double *wvy, const double *wvz, const unsigned int *wall_group,
    const double *gvx, const double *gvy, const double *gvz, int wall_mode,
    const double *wnx, const double *wny, const double *wnz, const double *wdepth, double d_floor_d,
    double period_z, int loads,
    int wall_accel, const double *wax, const double *way, const double *waz,
    double delta, int wall_pmode, int wall_pclamp, const double *pw, int pfloor_on, double pfloor_d, int wall_vdens, double wall_vnear, int wall_dnormal,
    const double *ksum, double floor_below,
    double *ax, double *ay, double *az, double *drho, double *wall_load,
    unsigned int *body_owner, unsigned int shared_cap, unsigned int *shared_count, unsigned int *shared_key, double *shared_load,
    const unsigned int *switched = nullptr, double *tension = nullptr) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    const R h = (R)h_d, alpha = (R)alpha_d, mass = (R)mass_d, wall_volume = (R)wall_volume_d, c0 = (R)c0_d, mu = (R)mu_d;
    const R gx = (R)gx_d, gy = (R)gy_d, gz = (R)gz_d, d_floor = (R)d_floor_d;
    const R c02 = c0 * c0;
    double xi = x[i], yi = y[i], zi = z[i];
    R ui = (R)vx[i], vi = (R)vy[i], wi = (R)vz[i];
    R ri = (R)rho[i];
    R pi = c02 * (R)(rho[i] - rho0);
    const bool thin = floor_below > 0.0 && ksum[i] < floor_below;  // M1-068: little liquid around i, no suction on it
    const bool sw = TENSION && switched[i];
    double T[TENSION ? 18 : 1] = {};  // oil pairs, wall group 0, moving walls: force and moment
    R fx = R(0), fy = R(0), fz = R(0), dr = R(0);
    double L[12] = {0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0};  // F0, M0, F1, M1
    unsigned int c = counts[i];
    if (c > max_nb) c = max_nb;  // reached only on overflow, which the host guard turns into an error
    const unsigned int *ids = neighbour_ids(list, offsets, pooled, max_nb, i);
    unsigned int cur = 0, next = PS_SHARED, owner = 0;  // BODIES: group of this walk (0 = all), lowest group above cur
  for (;;) {  // one walk; BODIES: one more per body for a shared particle
    for (unsigned int k = 0; k < c; ++k) {
        unsigned int j = ids[k];
        if (BODIES && cur) {
            if (j < n_fluid) continue;
            unsigned int grp = wall_group[j - n_fluid];
            if (grp > cur && grp < next) next = grp;
            if (grp != cur) continue;
        }
        double dxd = x[j] - xi, dyd = y[j] - yi, dzd = z[j] - zi;
        if (period_z > 0.0) dzd -= period_z * rint(dzd / period_z);
        R dx = (R)dxd, dy = (R)dyd, dz = (R)dzd;
        R r = sqrt(dx * dx + dy * dy + dz * dz);
        if (r <= R(1e-12) * h) continue;
        R dw = wendland_dw_t<R>(r, h, alpha);
        if (dw == R(0)) continue;
        R ex = dx / r, ey = dy / r, ez = dz / r;
        R uL = ui * ex + vi * ey + wi * ez;
        R rj, pj, uR, uRd, Vj, uj, vj, wj;  // uRd: u_R of the density rate
        R gdx = gx * dx + gy * dy + gz * dz;  // g.(r_j - r_i)
        if (j < n_fluid) {
            rj = (R)rho[j];
            pj = c02 * (R)(rho[j] - rho0);
            uj = (R)vx[j]; vj = (R)vy[j]; wj = (R)vz[j];
            uR = uj * ex + vj * ey + wj * ez;
            uRd = uR;
            Vj = mass / rj;
        } else if (PROFILE) {  // pw = density of the wall particle from its mirror point, 0 = switched off; gv = its no-slip velocity
            unsigned int w = j - n_fluid;
            if (!(pw[w] > 0.0)) continue;
            rj = (R)pw[w];
            pj = c02 * (R)(pw[w] - rho0);
            uj = (R)gvx[w]; vj = (R)gvy[w]; wj = (R)gvz[w];
            uR = uj * ex + vj * ey + wj * ez;
            uRd = (R)wvx[w] * ex + (R)wvy[w] * ey + (R)wvz[w] * ez;
            Vj = mass / rj;
        } else {
            rj = ri;
            unsigned int w = j - n_fluid;
            // Wall-acceleration term (Adami et al. 2012): (g - a_w).(r_j - r_i), a_w = prescribed wall
            // acceleration; off (wall_accel = 0) reproduces M1-001/M1-002 exactly.
            if (wall_accel) gdx -= (R)wax[w] * dx + (R)way[w] * dy + (R)waz[w] * dz;
            if (wall_pmode == 1) {
                // Adami 2012 per-wall pressure (ps_wall_pressure, M1-016); wall density from the EOS.
                pj = (R)pw[w];
                if (thin && pj < R(0)) pj = R(0);
                rj = (R)rho0 + pj / c02;
            } else {
                pj = pi + ri * gdx;
                if ((wall_pclamp || thin) && pj < R(0)) pj = R(0);  // M1-016 tensile control at walls (no suction)
            }
            if (wall_mode == 1) { uj = (R)gvx[w]; vj = (R)gvy[w]; wj = (R)gvz[w]; }
            else if (wall_mode == 2) {
                R dj = (R)wdepth[w];
                R di = -(dx * (R)wnx[w] + dy * (R)wny[w] + dz * (R)wnz[w]) - dj;  // (r_i - r_j).n_j - d_j
                R ratio = dj / fmax(di, d_floor);
                R a = (R)wvx[w], b = (R)wvy[w], e = (R)wvz[w];
                uj = a - ratio * (ui - a); vj = b - ratio * (vi - b); wj = e - ratio * (wi - e);
            } else { uj = R(2) * (R)wvx[w] - ui; vj = R(2) * (R)wvy[w] - vi; wj = R(2) * (R)wvz[w] - wi; }
            uR = uj * ex + vj * ey + wj * ez;
            uRd = uR;
            if (wall_vdens) {
                const R uw = (R)wvx[w] * ex + (R)wvy[w] * ey + (R)wvz[w] * ez;
                if (!(r < (R)wall_vnear && uL > uw)) uRd = uw;
            }
            Vj = wall_volume;
        }
        R rbar = R(0.5) * (ri + rj);
        R du = uL - uR;
        if (wall_dnormal && j >= n_fluid) {  // M1-056: ((u_i - u_j).n)(n.e), only the motion along the wall's normal
            unsigned int w = j - n_fluid;
            R nx = (R)wnx[w], ny = (R)wny[w], nz = (R)wnz[w];
            du = ((ui - uj) * nx + (vi - vj) * ny + (wi - wj) * nz) * (nx * ex + ny * ey + nz * ez);
        }
        R beta = limiter ? fmin(R(3) * fmax(du, R(0)) / c0, R(1)) : R(1);
        if (limiter && j < n_fluid && beta_min_d > 0.0) {
            R beta_low = (R)beta_min_d;
            const R inv_vcut2 = (R)inv_vcut2_d;
            if (inv_vcut2 > R(0)) {
                R dvx = ui - uj, dvy = vi - vj, dvz = wi - wj;
                R vrel2 = dvx * dvx + dvy * dvy + dvz * dvz;
                R q2 = vrel2 * inv_vcut2;
                beta_low = (q2 > R(1e8)) ? R(0) : (beta_low / (R(1) + q2 * q2));
            }
            beta = fmax(beta, beta_low);
        }
        // M1-017 tensile control (opt-in): negative-pressure cut-off in the momentum flux only. Both pair pressures
        // (fluid and wall) are clipped at pfloor (<= 0) before the Riemann average; the density equation (dP) and
        // the EOS keep the raw pressures.
        R pim = pi, pjm = pj;
        if (pfloor_on) { const R pf = (R)pfloor_d; if (pim < pf) pim = pf; if (pjm < pf) pjm = pf; }
        if (floor_below > 0.0) {  // M1-068: each liquid particle by its own sum, so both sides of a pair see the same two pressures
            if (thin && pim < R(0)) pim = R(0);
            if (j < n_fluid && ksum[j] < floor_below && pjm < R(0)) pjm = R(0);
        }
        R pstar = PROFILE ? (rj * pim + ri * pjm) / (ri + rj) : (rj * pim + ri * pjm) / (ri + rj) + R(0.5) * beta * rbar * c0 * du;
        if (TENSION && sw) {  // M1-078: p_j - p_i
            pstar -= pim;
            if (loads && !cur) {
                const double f = (double)(R(-2) * pim * Vj * dw / ri) * mass_d, Fx = f * (double)ex, Fy = f * (double)ey, Fz = f * (double)ez;
                const bool oil = j < n_fluid;
                double *q = oil ? T : T + (wall_group[j - n_fluid] ? 12 : 6);
                const double s = oil ? 1.0 : -1.0, X = oil ? xi : x[j], Y = oil ? yi : y[j], Z = oil ? zi : z[j];
                q[0] += s * Fx; q[1] += s * Fy; q[2] += s * Fz;
                q[3] += s * (Y * Fz - Z * Fy); q[4] += s * (Z * Fx - X * Fz); q[5] += s * (X * Fy - Y * Fx);
            }
        }
        R fp = R(2) * pstar * Vj * dw / ri;
        R fv = R(2) * mu * Vj * dw / (r * ri);
        R pax, pay, paz;
        if (visc_form == 1) {
            R cc = R(5) * fv * ((ui - uj) * ex + (vi - vj) * ey + (wi - wj) * ez);
            pax = (fp + cc) * ex; pay = (fp + cc) * ey; paz = (fp + cc) * ez;
        } else {
            pax = fp * ex + fv * (ui - uj); pay = fp * ey + fv * (vi - vj); paz = fp * ez + fv * (wi - wj);
        }
        fx += pax; fy += pay; fz += paz;
        if (!DENSITY_ONLY && loads && j >= n_fluid) {
            double *g = L + 6 * (wall_group[j - n_fluid] ? 1 : 0);
            double Fx = -mass_d * (double)pax, Fy = -mass_d * (double)pay, Fz = -mass_d * (double)paz;
            double X = x[j], Y = y[j], Z = z[j];
            g[0] += Fx; g[1] += Fy; g[2] += Fz;
            g[3] += Y * Fz - Z * Fy; g[4] += Z * Fx - X * Fz; g[5] += X * Fy - Y * Fx;
            if (BODIES && !cur) {
                unsigned int grp = wall_group[j - n_fluid];
                if (grp) {
                    owner = (owner == 0 || owner == grp) ? grp : PS_SHARED;
                    if (grp < next) next = grp;
                }
            }
        }
        R dP = (pi - pj) + rbar * gdx;
        R ustar = PROFILE ? R(0.5) * (uL + uRd) : R(0.5) * (uL + uRd) + R(0.5) * dP / (rbar * c0);
        dr += R(2) * ri * Vj * (uL - ustar) * (-dw);
        // delta-SPH density diffusion (Molteni & Colagrossi 2009), fluid pairs only, with the hydrostatic density
        // difference removed (rho0 g.(r_j - r_i) / c0^2) so a fluid at rest does not drift (M1-012, opt-in).
        if (delta > 0.0 && j < n_fluid) {
            R psi = (rj - ri) - (R)rho0 * gdx / c02;
            dr += (R)delta * h * c0 * R(2) * psi * Vj * (-dw) / r;
        }
    }
    if (!BODIES || !cur) {
        drho[i] = (double)dr;
        if (DENSITY_ONLY) return;
        ax[i] = (double)fx + gx_d;
        ay[i] = (double)fy + gy_d;
        az[i] = (double)fz + gz_d;
        if (loads) for (int q = 0; q < 12; ++q) wall_load[(size_t)q * n_fluid + i] = L[q];
        if (TENSION && sw && loads) {
            atomicAdd(tension, 1.0);
            for (int q = 0; q < 18; ++q) if (T[q] != 0.0) atomicAdd(tension + 1 + q, T[q]);
            atomicAdd(tension + 19, sqrt(T[0] * T[0] + T[1] * T[1] + T[2] * T[2]));
        }
    }
    if (!BODIES) return;
    if (!cur) {
        body_owner[i] = owner;
        if (owner != PS_SHARED) return;
    } else {
        unsigned int s = atomicAdd(shared_count, 1u);
        if (s < shared_cap) {
            shared_key[2 * (size_t)s] = i; shared_key[2 * (size_t)s + 1] = cur;
            for (int q = 0; q < 6; ++q) shared_load[6 * (size_t)s + q] = L[6 + q];
        }
        if (next == PS_SHARED) return;
    }
    cur = next; next = PS_SHARED;
    for (int q = 6; q < 12; ++q) L[q] = 0.0;
  }
}

#define PS_RATES_PARAMS \
    const double *x, const double *y, const double *z, \
    const double *vx, const double *vy, const double *vz, const double *rho, \
    unsigned int n_fluid, \
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb, \
    double h, double alpha, double mass, double wall_volume, double rho0, double c0, double mu, \
    double gx, double gy, double gz, int limiter, double beta_min, double inv_vcut2, int visc_form, \
    const double *wvx, const double *wvy, const double *wvz, const unsigned int *wall_group, \
    const double *gvx, const double *gvy, const double *gvz, int wall_mode, \
    const double *wnx, const double *wny, const double *wnz, const double *wdepth, double d_floor, \
    double period_z, int loads, \
    int wall_accel, const double *wax, const double *way, const double *waz, \
    double delta, int wall_pmode, int wall_pclamp, const double *pw, int pfloor_on, double pfloor, int wall_vdens, double wall_vnear, int wall_dnormal, const double *ksum, double floor_below, \
    double *ax, double *ay, double *az, double *drho, double *wall_load
#define PS_RATES_ARGS x, y, z, vx, vy, vz, rho, n_fluid, counts, list, offsets, pooled, max_nb, h, alpha, mass, wall_volume, rho0, c0, mu, \
    gx, gy, gz, limiter, beta_min, inv_vcut2, visc_form, wvx, wvy, wvz, wall_group, gvx, gvy, gvz, wall_mode, wnx, wny, wnz, wdepth, d_floor, \
    period_z, loads, wall_accel, wax, way, waz, delta, wall_pmode, wall_pclamp, pw, pfloor_on, pfloor, wall_vdens, wall_vnear, wall_dnormal, ksum, floor_below, ax, ay, az, drho, wall_load

extern "C" __global__ void ps_wcsph_rates(PS_RATES_PARAMS) { wcsph_rates_impl<double, false>(PS_RATES_ARGS, nullptr, 0, nullptr, nullptr, nullptr); }
extern "C" __global__ void ps_wcsph_rates_f32(PS_RATES_PARAMS) { wcsph_rates_impl<float, false>(PS_RATES_ARGS, nullptr, 0, nullptr, nullptr, nullptr); }

// M1-060, opt-in update order, after SPHinXsys (Apache-2.0, commit 64d6069f, fluid_integration.hpp: first half updates
// the velocity, second half takes the density rate from it; Zhang, Rezavand, Hu, arXiv 1905.12302, eqs. 13-15). Written independently. Sequence:
// rates from the old state (forces, wall loads) -> ps_wcsph_kick -> this pass -> ps_wcsph_integrate with kicked = 1.
// This pass sees the new fluid velocity (damping included; also in every ghost velocity) and the step-start positions,
// densities, pressures, wall pressures and wall velocities. Pair formulas are those above. Not taken over: the half
// steps of position and density.
extern "C" __global__ void ps_wcsph_density_rate(PS_RATES_PARAMS) { wcsph_rates_impl<double, false, true>(PS_RATES_ARGS, nullptr, 0, nullptr, nullptr, nullptr); }
extern "C" __global__ void ps_wcsph_density_rate_f32(PS_RATES_PARAMS) { wcsph_rates_impl<float, false, true>(PS_RATES_ARGS, nullptr, 0, nullptr, nullptr, nullptr); }

extern "C" __global__ void ps_wcsph_rates_profile(PS_RATES_PARAMS) { wcsph_rates_impl<double, false, false, true>(PS_RATES_ARGS, nullptr, 0, nullptr, nullptr, nullptr); }
extern "C" __global__ void ps_wcsph_rates_profile_f32(PS_RATES_PARAMS) { wcsph_rates_impl<float, false, false, true>(PS_RATES_ARGS, nullptr, 0, nullptr, nullptr, nullptr); }
extern "C" __global__ void ps_wcsph_density_rate_profile(PS_RATES_PARAMS) { wcsph_rates_impl<double, false, true, true>(PS_RATES_ARGS, nullptr, 0, nullptr, nullptr, nullptr); }
extern "C" __global__ void ps_wcsph_density_rate_profile_f32(PS_RATES_PARAMS) { wcsph_rates_impl<float, false, true, true>(PS_RATES_ARGS, nullptr, 0, nullptr, nullptr, nullptr); }

// Density reset (M1-064, opt-in), after the free-surface density summation of SPHinXsys (Apache-2.0, commit 64d6069f,
// density_summation.cpp:8-16 and 74-78, density_summation.hpp:29-32; Zhang, Rezavand, Hu, arXiv 1905.12302). Written independently:
//   rho_i = max(rho0, rho0 / sigma0 (W(0) + sum_f W_if + wall_weight sum_w W_iw)),
// sigma0 = the same sum on a full lattice (so the lattice at rest reads rho0), wall_weight = V_w rho0 / m. Reads positions only and
// writes the density in place. Run every N steps on the step's new lists, before the forces (Solver::step). R = float: kernel values in
// FP32, their sum in FP64, since 1e-6 of the density is already 9 Pa at 100 m/s.
// Not taken over: the neighbour lists stay those of every step (SPHinXsys keeps one set from reset to reset); the interval is fixed.
// RESET = false (ps_kernel_sum, M1-068, opt-in): the sum over sigma0 itself, 1 on the full lattice, into `out`; once per step, for the
// floors of wcsph_rates_impl.
template <typename R, bool RESET>
__device__ __forceinline__ void lattice_sum_impl(
    const double *x, const double *y, const double *z, unsigned int n_fluid,
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb,
    double h_d, double alpha_d, double period_z, double rho0, double sigma0, double wall_weight, const unsigned int *removed, double relaxation, double *out) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    const R h = (R)h_d;
    const double xi = x[i], yi = y[i], zi = z[i];
    double fluid = 1.0, wall = 0.0;  // in units of W(0) = alpha
    unsigned int c = counts[i];
    if (c > max_nb) c = max_nb;
    const unsigned int *ids = neighbour_ids(list, offsets, pooled, max_nb, i);
    for (unsigned int k = 0; k < c; ++k) {
        unsigned int j = ids[k];
        if (j < n_fluid && removed[j]) continue;
        double dzd = z[j] - zi;
        if (period_z > 0.0) dzd -= period_z * rint(dzd / period_z);
        R dx = (R)(x[j] - xi), dy = (R)(y[j] - yi), dz = (R)dzd;
        R q = sqrt(dx * dx + dy * dy + dz * dz) / h;
        if (q >= R(2)) continue;
        R t = R(1) - R(0.5) * q;
        R w = t * t * t * t * (R(2) * q + R(1));
        if (j < n_fluid) fluid += (double)w; else wall += (double)w;
    }
    if (RESET) {
        const double target = fmax(rho0, rho0 * (alpha_d / sigma0) * (fluid + wall_weight * wall));
        out[i] = (relaxation == 1.0) ? target : ((1.0 - relaxation) * out[i] + relaxation * target);
    } else {
        out[i] = (alpha_d / sigma0) * (fluid + wall_weight * wall);
    }
}

#define PS_RESET_PARAMS const double *x, const double *y, const double *z, unsigned int n_fluid, \
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb, \
    double h, double alpha, double period_z, double rho0, double sigma0, double wall_weight, const unsigned int *removed, double relaxation, double *out
#define PS_RESET_ARGS x, y, z, n_fluid, counts, list, offsets, pooled, max_nb, h, alpha, period_z, rho0, sigma0, wall_weight, removed, relaxation, out
extern "C" __global__ void ps_density_reset(PS_RESET_PARAMS) { lattice_sum_impl<double, true>(PS_RESET_ARGS); }
extern "C" __global__ void ps_density_reset_f32(PS_RESET_PARAMS) { lattice_sum_impl<float, true>(PS_RESET_ARGS); }
extern "C" __global__ void ps_kernel_sum(PS_RESET_PARAMS) { lattice_sum_impl<double, false>(PS_RESET_ARGS); }
extern "C" __global__ void ps_kernel_sum_f32(PS_RESET_PARAMS) { lattice_sum_impl<float, false>(PS_RESET_ARGS); }

// M1-018: rates plus per-body loads (see the header).
#define PS_BODY_PARAMS unsigned int *body_owner, unsigned int shared_cap, unsigned int *shared_count, unsigned int *shared_key, double *shared_load
#define PS_BODY_ARGS body_owner, shared_cap, shared_count, shared_key, shared_load
extern "C" __global__ void ps_wcsph_rates_bodies(PS_RATES_PARAMS, PS_BODY_PARAMS) { wcsph_rates_impl<double, true>(PS_RATES_ARGS, PS_BODY_ARGS); }
extern "C" __global__ void ps_wcsph_rates_bodies_f32(PS_RATES_PARAMS, PS_BODY_PARAMS) { wcsph_rates_impl<float, true>(PS_RATES_ARGS, PS_BODY_ARGS); }
// M1-078: rates with the tension control. The density rate keeps its pressures, so its pass has no such form.
#define PS_TENSION_PARAMS const unsigned int *switched, double *tension
extern "C" __global__ void ps_wcsph_rates_tension(PS_RATES_PARAMS, PS_TENSION_PARAMS) { wcsph_rates_impl<double, false, false, false, true>(PS_RATES_ARGS, nullptr, 0, nullptr, nullptr, nullptr, switched, tension); }
extern "C" __global__ void ps_wcsph_rates_tension_f32(PS_RATES_PARAMS, PS_TENSION_PARAMS) { wcsph_rates_impl<float, false, false, false, true>(PS_RATES_ARGS, nullptr, 0, nullptr, nullptr, nullptr, switched, tension); }
extern "C" __global__ void ps_wcsph_rates_bodies_tension(PS_RATES_PARAMS, PS_BODY_PARAMS, PS_TENSION_PARAMS) { wcsph_rates_impl<double, true, false, false, true>(PS_RATES_ARGS, PS_BODY_ARGS, switched, tension); }
extern "C" __global__ void ps_wcsph_rates_bodies_tension_f32(PS_RATES_PARAMS, PS_BODY_PARAMS, PS_TENSION_PARAMS) { wcsph_rates_impl<float, true, false, false, true>(PS_RATES_ARGS, PS_BODY_ARGS, switched, tension); }
extern "C" __global__ void ps_wcsph_rates_bodies_profile(PS_RATES_PARAMS, PS_BODY_PARAMS) { wcsph_rates_impl<double, true, false, true>(PS_RATES_ARGS, PS_BODY_ARGS); }
extern "C" __global__ void ps_wcsph_rates_bodies_profile_f32(PS_RATES_PARAMS, PS_BODY_PARAMS) { wcsph_rates_impl<float, true, false, true>(PS_RATES_ARGS, PS_BODY_ARGS); }

// Rigid prescribed motion of one moving wall group (M1-002; N bodies M1-013): p = o + R (p0 - o), n = R n0,
// v = w x (p - o), a = alpha x (p - o) + w x v (M1-003). One launch per body over the wall index span
// [k_begin, k_end) that holds its group; walls of other groups in the span are skipped.
// Group 0 walls keep their positions and zero velocity. R is row-major.
extern "C" __global__ void ps_wall_kinematics(
    double *x, double *y, double *z, double *wvx, double *wvy, double *wvz,
    const double *x0, const double *y0, const double *z0, const unsigned int *wall_group,
    double *wnx, double *wny, double *wnz, const double *nx0, const double *ny0, const double *nz0,
    unsigned int n_fluid, unsigned int k_begin, unsigned int k_end, unsigned int group,
    double r00, double r01, double r02, double r10, double r11, double r12, double r20, double r21, double r22,
    double ox, double oy, double oz, double wx, double wy, double wz,
    double alx, double aly, double alz, double *wax, double *way, double *waz) {
    unsigned int k = k_begin + blockIdx.x * blockDim.x + threadIdx.x;
    if (k >= k_end || wall_group[k] != group) return;
    double a = x0[k] - ox, b = y0[k] - oy, c = z0[k] - oz;
    double px = r00 * a + r01 * b + r02 * c, py = r10 * a + r11 * b + r12 * c, pz = r20 * a + r21 * b + r22 * c;
    unsigned int j = n_fluid + k;
    x[j] = ox + px; y[j] = oy + py; z[j] = oz + pz;
    double na = nx0[k], nb = ny0[k], nc = nz0[k];
    wnx[k] = r00 * na + r01 * nb + r02 * nc; wny[k] = r10 * na + r11 * nb + r12 * nc; wnz[k] = r20 * na + r21 * nb + r22 * nc;
    double vxk = wy * pz - wz * py, vyk = wz * px - wx * pz, vzk = wx * py - wy * px;
    wvx[k] = vxk; wvy[k] = vyk; wvz[k] = vzk;
    // a = alpha x p + w x (w x p) (M1-003: wall-acceleration pressure term).
    wax[k] = aly * pz - alz * py + wy * vzk - wz * vyk;
    way[k] = alz * px - alx * pz + wz * vxk - wx * vzk;
    waz[k] = alx * py - aly * px + wx * vyk - wy * vxk;
}

// No-penetration correction (M1-069, opt-in), after DualSPHysics 5.4 (LGPL-2.1, JSphCpu.cpp:716-727, 952-973, 1886-1933; read, then written
// independently, decision 0013). Runs after the rates and before the velocity update, only when the option is on. Fluid i, at the step start,
// with wall particle j of the first layer (depth d_j < 0.875 dp) within 1.25 dp, nearer than 1.5 d_j to the plane of j (a quarter spacing above a flat
// surface) and closing, (u_i - v_w).n_j < 0: its velocity along n_j is mirrored relative to the wall, and what the rates gave along n_j is dropped.
// Not taken over: (1) the softer range of the reference (it compares metres with a pure number and is not reached on a flat wall); (2) its mirroring of x, y and z
// apart, which is a mirror only on walls along the axes. Here the nearest such wall particle gives the normal; a second and third one count only as
// another face (n.n <= 0.9), so an edge and a corner mirror each face once. On faces along the axes both forms agree.
// totals (f64, 8 per wall group): corrected faces, impulse on the wall [N s] (3), its moment about the global origin, taken at the liquid (3), energy given to the
// liquid [J]; each against the same step without the correction, so they add to the wall loads and nothing is counted twice.
#define PS_NOPEN_FACES 3
extern "C" __global__ void ps_wall_no_penetration(
    const double *x, const double *y, const double *z, const double *vx, const double *vy, const double *vz, unsigned int n_fluid,
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb, double period_z,
    double dp, double dt, double mass, const double *wvx, const double *wvy, const double *wvz, const unsigned int *wall_group,
    const double *wnx, const double *wny, const double *wnz, const double *wdepth, const unsigned int *removed,
    double *ax, double *ay, double *az, double *totals) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    unsigned int c = counts[i];
    if (c > max_nb) c = max_nb;
    const unsigned int *ids = neighbour_ids(list, offsets, pooled, max_nb, i);
    const double u0 = vx[i], v0 = vy[i], w0 = vz[i];
    double u = u0, v = v0, w = w0, a = ax[i], b = ay[i], e = az[i];  // mirrored start velocity, what is left of the rates
    double fn[PS_NOPEN_FACES][3];
    int faces = 0;
    for (; faces < PS_NOPEN_FACES; ++faces) {
        double best = 1.25 * 1.25 * dp * dp;
        unsigned int hit = 0xffffffffu;
        for (unsigned int k = 0; k < c; ++k) {
            unsigned int j = ids[k];
            if (j < n_fluid) continue;
            unsigned int q = j - n_fluid;
            double d = wdepth[q];
            if (d >= 0.875 * dp) continue;
            double dx = x[i] - x[j], dy = y[i] - y[j], dz = z[i] - z[j];
            if (period_z > 0.0) dz -= period_z * rint(dz / period_z);
            double r2 = dx * dx + dy * dy + dz * dz;
            if (r2 > best || (r2 == best && j > hit)) continue;
            double nx = wnx[q], ny = wny[q], nz = wnz[q];
            if (dx * nx + dy * ny + dz * nz >= 1.5 * d) continue;
            if ((u - wvx[q]) * nx + (v - wvy[q]) * ny + (w - wvz[q]) * nz >= 0.0) continue;
            bool same = false;
            for (int f = 0; f < faces; ++f) same = same || fn[f][0] * nx + fn[f][1] * ny + fn[f][2] * nz > 0.9;
            if (same) continue;
            best = r2; hit = j;
        }
        if (hit == 0xffffffffu) break;
        unsigned int q = hit - n_fluid;
        double nx = wnx[q], ny = wny[q], nz = wnz[q];
        fn[faces][0] = nx; fn[faces][1] = ny; fn[faces][2] = nz;
        double uo = u + dt * a, vo = v + dt * b, wo = w + dt * e;  // velocity after the step so far
        double s = 2.0 * ((u - wvx[q]) * nx + (v - wvy[q]) * ny + (w - wvz[q]) * nz);
        u -= s * nx; v -= s * ny; w -= s * nz;
        double an = a * nx + b * ny + e * nz;
        a -= an * nx; b -= an * ny; e -= an * nz;
        double un = u + dt * a, vn = v + dt * b, wn = w + dt * e;
        double Jx = -mass * (un - uo), Jy = -mass * (vn - vo), Jz = -mass * (wn - wo);
        double *t = totals + 8 * (size_t)wall_group[q];
        atomicAdd(t, 1.0);
        atomicAdd(t + 1, Jx); atomicAdd(t + 2, Jy); atomicAdd(t + 3, Jz);
        atomicAdd(t + 4, y[i] * Jz - z[i] * Jy); atomicAdd(t + 5, z[i] * Jx - x[i] * Jz); atomicAdd(t + 6, x[i] * Jy - y[i] * Jx);
        atomicAdd(t + 7, 0.5 * mass * (un * un + vn * vn + wn * wn - uo * uo - vo * vo - wo * wo));
    }
    if (faces) { ax[i] = (u - u0) / dt + a; ay[i] = (v - v0) / dt + b; az[i] = (w - w0) / dt + e; }
}

// The velocity update of ps_wcsph_integrate on its own (M1-060): same arithmetic, removed particles left alone.
extern "C" __global__ void ps_wcsph_kick(double *vx, double *vy, double *vz, const double *ax, const double *ay, const double *az,
                                         unsigned int n_fluid, double dt, double damp, const unsigned int *removed) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    vx[i] = (vx[i] + dt * ax[i]) * damp;
    vy[i] = (vy[i] + dt * ay[i]) * damp;
    vz[i] = (vz[i] + dt * az[i]) * damp;
}

// Symplectic Euler (kick, then drift) with optional velocity relaxation u *= damp (damp = 1: off).
// Also folds max |u|^2 (non-negative doubles order like their bit patterns) via a block-level reduction
// (1 global atomicMax per block, bit-identical to per-thread atomicMax) and a non-finite flag.
// Particles removed by the collector (removed[i] != 0, M1-004; parked outside the grid) are not advanced.
// kicked = 1 (M1-060): the velocity already holds the kick and the damping (ps_wcsph_kick); skip dead vx/vy/vz write.
// EXCLUDE = true (M1-115 Priority #3, Fusion 3C): fuses M1-081 runaway exclusion (pool.cu::ps_pool_exclude)
// directly after folding u2 into max_u2_bits and drifting (x, y, z).
template <bool EXCLUDE>
__device__ __forceinline__ void wcsph_integrate_impl(
    double *x, double *y, double *z, double *vx, double *vy, double *vz, double *rho,
    const double *ax, const double *ay, const double *az, const double *drho,
    unsigned int n_fluid, double dt, double damp, double period_z,
    unsigned long long *max_u2_bits, unsigned int *non_finite, unsigned int *removed,
    double u2_limit, unsigned int step, unsigned int *first_over, int kicked,
    const double *ksum, double pinch_relax_alpha, double rho0,
    const unsigned long long *exclude_ids, unsigned long long step_u64,
    double park_x0, double park_dx, double py0, double pz0, double pcell, unsigned int pny, unsigned int pnz,
    double *exclude_log, unsigned long long exclude_log_cap, unsigned long long *exclude_cnt) {
    unsigned long long u2_bits = 0ull;
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < n_fluid && !removed[i]) {
        double u = kicked ? vx[i] : (vx[i] + dt * ax[i]) * damp;
        double v = kicked ? vy[i] : (vy[i] + dt * ay[i]) * damp;
        double w = kicked ? vz[i] : (vz[i] + dt * az[i]) * damp;
        if (!kicked) { vx[i] = u; vy[i] = v; vz[i] = w; }
        double r_new = rho[i] + dt * drho[i];
        if (pinch_relax_alpha > 0.0 && ksum[i] < 0.50) {
            r_new += pinch_relax_alpha * (rho0 - r_new);
        }
        rho[i] = r_new;
        x[i] += dt * u; y[i] += dt * v; z[i] += dt * w;
        if (period_z > 0.0) z[i] -= period_z * floor(z[i] / period_z);
        double u2 = u * u + v * v + w * w;
        if (!isfinite(u2) || !isfinite(rho[i]) || !isfinite(x[i]) || !isfinite(y[i]) || !isfinite(z[i])) {
            atomicAdd(non_finite, 1u);
        } else {
            u2_bits = (unsigned long long)__double_as_longlong(u2);
            if (EXCLUDE) {
                if (u2 > u2_limit) {
                    unsigned long long k = atomicAdd(&exclude_cnt[5], 1ull);  // C_EXCLUDED = 5
                    if (k < exclude_log_cap) {
                        double *r = exclude_log + 8 * k;  // EXCLUDED_ROW = 8
                        r[0] = (double)step_u64; r[1] = (double)exclude_ids[i];
                        r[2] = x[i]; r[3] = y[i]; r[4] = z[i]; r[5] = u; r[6] = v; r[7] = w;
                    }
                    removed[i] = 1u;
#ifdef __CUDACC__
                    x[i] = __dadd_rn(park_x0, __dmul_rn((double)i, park_dx));
                    y[i] = __dadd_rn(py0, __dmul_rn(__dadd_rn((double)(i % pny), 0.5), pcell));
                    z[i] = __dadd_rn(pz0, __dmul_rn(__dadd_rn((double)((i / pny) % pnz), 0.5), pcell));
#else
                    x[i] = park_x0 + (double)i * park_dx;
                    y[i] = py0 + ((double)(i % pny) + 0.5) * pcell;
                    z[i] = pz0 + ((double)((i / pny) % pnz) + 0.5) * pcell;
#endif
                    vx[i] = 0.0; vy[i] = 0.0; vz[i] = 0.0;
                }
            } else {
                // M1-017: record the first particle over the speed guard (first_over[0] = id, [1] = step; reset to
                // 0xffffffff by the host). Among several crossing in the same step the winner is arbitrary.
                if (u2 > u2_limit && first_over[0] == 0xffffffffu) {
                    if (atomicCAS(first_over, 0xffffffffu, i) == 0xffffffffu) first_over[1] = step;
                }
            }
        }
    }
#ifdef __CUDACC__
    // Warp + block max reduction (256-thread block = 8 warps; bit-identical to per-thread atomicMax).
    #pragma unroll
    for (int off = 16; off >= 1; off >>= 1) {
        unsigned long long other = __shfl_xor_sync(0xffffffffu, u2_bits, off);
        if (other > u2_bits) u2_bits = other;
    }
    __shared__ unsigned long long sm_max[32];
    unsigned int lane = threadIdx.x & 31u;
    unsigned int warp = threadIdx.x >> 5;
    unsigned int n_warps = (blockDim.x + 31u) >> 5;
    if (lane == 0) sm_max[warp] = u2_bits;
    __syncthreads();
    if (warp == 0) {
        unsigned long long v = (lane < n_warps) ? sm_max[lane] : 0ull;
        #pragma unroll
        for (int off = 16; off >= 1; off >>= 1) {
            unsigned long long other = __shfl_xor_sync(0xffffffffu, v, off);
            if (other > v) v = other;
        }
        if (lane == 0 && v > 0ull) {
            atomicMax(max_u2_bits, v);
        }
    }
#else
    if (u2_bits > 0ull) atomicMax(max_u2_bits, u2_bits);
#endif
}

extern "C" __global__ void ps_wcsph_integrate(
    double *x, double *y, double *z, double *vx, double *vy, double *vz, double *rho,
    const double *ax, const double *ay, const double *az, const double *drho,
    unsigned int n_fluid, double dt, double damp, double period_z,
    unsigned long long *max_u2_bits, unsigned int *non_finite, unsigned int *removed,
    double u2_limit, unsigned int step, unsigned int *first_over, int kicked,
    const double *ksum, double pinch_relax_alpha, double rho0) {
    wcsph_integrate_impl<false>(
        x, y, z, vx, vy, vz, rho, ax, ay, az, drho, n_fluid, dt, damp, period_z,
        max_u2_bits, non_finite, removed, u2_limit, step, first_over, kicked,
        ksum, pinch_relax_alpha, rho0,
        nullptr, 0ull, 0.0, 0.0, 0.0, 0.0, 0.0, 1u, 1u, nullptr, 0ull, nullptr);
}

extern "C" __global__ void ps_wcsph_integrate_exclude(
    double *x, double *y, double *z, double *vx, double *vy, double *vz, double *rho,
    const double *ax, const double *ay, const double *az, const double *drho,
    unsigned int n_fluid, double dt, double damp, double period_z,
    unsigned long long *max_u2_bits, unsigned int *non_finite, unsigned int *removed,
    double u2_limit, int kicked,
    const double *ksum, double pinch_relax_alpha, double rho0,
    const unsigned long long *exclude_ids, unsigned long long step_u64,
    double park_x0, double park_dx, double py0, double pz0, double pcell, unsigned int pny, unsigned int pnz,
    double *exclude_log, unsigned long long exclude_log_cap, unsigned long long *exclude_cnt) {
    wcsph_integrate_impl<true>(
        x, y, z, vx, vy, vz, rho, ax, ay, az, drho, n_fluid, dt, damp, period_z,
        max_u2_bits, non_finite, removed, u2_limit, 0u, nullptr, kicked,
        ksum, pinch_relax_alpha, rho0,
        exclude_ids, step_u64, park_x0, park_dx, py0, pz0, pcell, pny, pnz,
        exclude_log, exclude_log_cap, exclude_cnt);
}

// Particle shifting (M1-015, opt-in; Lind et al. 2012 with the tensile-instability term, free-surface
// treatment after Sun et al. 2017). For fluid i, with V_j = m/rho_j (fluid) or dp^3 (wall), W_dp = W(dp):
//   Gamma_i = V_i W(0) + sum_j V_j W_ij                       (kernel completeness, ~1 in the bulk)
//   gG_i    = sum_j V_j grad_i W_ij                           (gradient of Gamma; points into the fluid)
//   gC_i    = sum_j V_j grad_i W_ij (1 + 0.2 (W_ij / W_dp)^4) (concentration gradient, tensile term)
//   dr_i    = -A h |u_i| dt gC_i                              (Lind 2012, D = A h |u| dt)
// Free surface: Gamma_i < surf_lo: no shift (isolated or splash particle); surf_lo <= Gamma_i < surf_hi:
// the component along the outward normal n = -gG/|gG| is removed (shift tangential to the surface only).
// |dr_i| is capped at max_shift (a fraction of dp). Evaluated in FP64 on the post-drift positions with the
// step's neighbour lists; written to sx/sy/sz and applied by ps_apply_shift (two passes: no read/write race).
// Density and velocity are not Taylor-corrected for the shift (first-order, as in most WCSPH shifting codes).
// wall_mode = 1 (M1-072, opt-in `no_shift_at_walls`): no shift at all for a fluid particle with a wall particle of any kind within 2h, after the mode NoBound of
// DualSPHysics 5.4 (LGPL-2.1, JSphCpu.cpp:942-950, JSphShifting.cpp:390-418; read, then written independently, decision 0013). Only that rule is
// taken over; the surface treatment, the tensile term and the cap stay those above. The lists are those of the step start: fluid that comes within 2h
// during a step is held from the next step on.
// wall_mode = 2 (M1-094, opt-in `shift_tangent_at_walls`, MAP only): where S > 0 and |G| > 1e-12/h, remove only the inward wall-normal component of
// the shift along n = -G/|G| (pointing from wall into fluid); outward-normal and tangential shifts are kept unchanged.
// wall_mode = 3 (M1-099, opt-in `shift_wall_tangent_symmetric`, MAP only): where S > 0 and |G| > 1e-12/h, remove the entire wall-normal component
// along n = -G/|G| (both inward and outward), keeping tangential shifting active.
// MAP (M1-080): walls from the exact-wall map; wall_sums holds S and G of all bodies (ps_wall_map_sums). They enter Gamma, gG and gC; the tensile term is
// left out for the wall, and "a wall within 2h" is S > 0. Without it the code is the one before.
// R (M1-115, opt-in `shift_single_precision`): the precision of the pair sums Gamma, gG and gC. Entry points *_f32; with R = double the code is the one before.
// In double for every R: the difference of two positions (single precision cannot tell neighbours apart far from the origin), whether a wall particle lies within 2h
// for wall_mode 1 (it decides between a whole shift and none, and on a lattice the distance is 2h itself), and everything after the sums, once per particle: the
// comparison with surf_lo and surf_hi, the part along the surface, the wall modes 2 and 3, and the cap.
template <typename R>
__device__ __forceinline__ R wendland_w_t(R r, R h, R alpha) {
    R q = r / h;
    if (q >= R(2)) return R(0);
    R t = R(1) - R(0.5) * q;
    return alpha * t * t * t * t * (R(2) * q + R(1));
}

template <typename R, bool MAP>
__device__ __forceinline__ void particle_shift_impl(
    const double *x, const double *y, const double *z, const double *vx, const double *vy, const double *vz,
    const double *rho, unsigned int n_fluid, const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb,
    double h, double alpha, double mass, double wall_volume, double period_z,
    double coef, double dt, double w_dp, double surf_lo, double surf_hi, double max_shift, int wall_mode,
    const unsigned int *removed, double *sx, double *sy, double *sz, const double *wall_sums) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    sx[i] = 0.0; sy[i] = 0.0; sz[i] = 0.0;
    if (removed[i]) return;
    double xi = x[i], yi = y[i], zi = z[i];
    const R hr = (R)h, ar = (R)alpha, mr = (R)mass, vwr = (R)wall_volume, w_dpr = (R)w_dp;
    R sum = (R)(mass / rho[i] * alpha);  // Gamma, from V_i W(0), W(0) = alpha
    R sgx = R(0), sgy = R(0), sgz = R(0), scx = R(0), scy = R(0), scz = R(0);  // gG, gC
    double ws = 0.0, wgx = 0.0, wgy = 0.0, wgz = 0.0;
    if (MAP) {
        ws = wall_sums[i];
        if (wall_mode == 1 && ws > 0.0) return;
        sum += (R)ws;
        wgx = wall_sums[(size_t)n_fluid + i]; wgy = wall_sums[(size_t)2 * n_fluid + i]; wgz = wall_sums[(size_t)3 * n_fluid + i];
        sgx = scx = (R)wgx; sgy = scy = (R)wgy; sgz = scz = (R)wgz;
    }
    unsigned int c = counts[i];
    if (c > max_nb) c = max_nb;
    const unsigned int *ids = neighbour_ids(list, offsets, pooled, max_nb, i);
    for (unsigned int k = 0; k < c; ++k) {
        unsigned int j = ids[k];
        if (j < n_fluid && removed[j]) continue;
        double dxd = x[j] - xi, dyd = y[j] - yi, dzd = z[j] - zi;
        if (period_z > 0.0) dzd -= period_z * rint(dzd / period_z);
        if (sizeof(R) < sizeof(double) && wall_mode == 1 && j >= n_fluid) {
            const double rd = sqrt(dxd * dxd + dyd * dyd + dzd * dzd);
            if (rd <= 1e-12 * h || rd >= 2.0 * h) continue;
            return;  // as below
        }
        const R dx = (R)dxd, dy = (R)dyd, dz = (R)dzd;
        R r = sqrt(dx * dx + dy * dy + dz * dz);
        if (r <= R(1e-12) * hr || r >= R(2) * hr) continue;
        if (wall_mode == 1 && j >= n_fluid) return;  // the shift was set to 0 above
        R Vj = j < n_fluid ? mr / (R)rho[j] : vwr;
        R W = wendland_w_t<R>(r, hr, ar);
        R dw = wendland_dw_t<R>(r, hr, ar);
        sum += Vj * W;
        // grad_i W_ij = dW/dr (r_i - r_j)/r = -dw e, e = (r_j - r_i)/r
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
    if (MAP && (wall_mode == 2 || wall_mode == 3) && ws > 0.0) {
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

#define PS_SHIFT_PARAMS const double *x, const double *y, const double *z, const double *vx, const double *vy, const double *vz, \
    const double *rho, unsigned int n_fluid, const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb, \
    double h, double alpha, double mass, double wall_volume, double period_z, \
    double coef, double dt, double w_dp, double surf_lo, double surf_hi, double max_shift, int wall_mode, \
    const unsigned int *removed, double *sx, double *sy, double *sz
#define PS_SHIFT_ARGS x, y, z, vx, vy, vz, rho, n_fluid, counts, list, offsets, pooled, max_nb, h, alpha, mass, wall_volume, period_z, \
    coef, dt, w_dp, surf_lo, surf_hi, max_shift, wall_mode, removed, sx, sy, sz
extern "C" __global__ void ps_particle_shift(PS_SHIFT_PARAMS) { particle_shift_impl<double, false>(PS_SHIFT_ARGS, nullptr); }
extern "C" __global__ void ps_particle_shift_map(PS_SHIFT_PARAMS, const double *wall_sums) { particle_shift_impl<double, true>(PS_SHIFT_ARGS, wall_sums); }
extern "C" __global__ void ps_particle_shift_f32(PS_SHIFT_PARAMS) { particle_shift_impl<float, false>(PS_SHIFT_ARGS, nullptr); }
extern "C" __global__ void ps_particle_shift_map_f32(PS_SHIFT_PARAMS, const double *wall_sums) { particle_shift_impl<float, true>(PS_SHIFT_ARGS, wall_sums); }

extern "C" __global__ void ps_apply_shift(double *x, double *y, double *z, const double *sx, const double *sy, const double *sz,
                                          unsigned int n_fluid, double period_z) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    x[i] += sx[i]; y[i] += sy[i]; z[i] += sz[i];
    if (period_z > 0.0) z[i] -= period_z * floor(z[i] / period_z);
}

// Density change from the particle shifting of a step (M1-083, wcsph.density_follows_shift).
// form: 1 = first_term (-rho div(s)), 2 = both_terms (-rho div(s) + div(rho s)).
// Evaluated in FP64 on the pre-shift positions with the step's neighbour lists; written to drho and applied by
// ps_apply_density_shift (two passes: no read/write race on rho). Oil neighbours enter both terms; walls have
// s_w = 0 and enter the first term only (wall particles, or exact-wall map G from wall_sums when MAP is true).
template <bool MAP>
__device__ __forceinline__ void density_follows_shift_impl(
    const double *x, const double *y, const double *z, const double *rho,
    const double *sx, const double *sy, const double *sz, unsigned int n_fluid,
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb,
    double h, double alpha, double mass, double wall_volume, double period_z, int form,
    const unsigned int *removed, double *drho, const double *wall_sums) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    drho[i] = 0.0;
    if (removed[i]) return;
    double xi = x[i], yi = y[i], zi = z[i];
    double rho_i = rho[i];
    double sxi = sx[i], syi = sy[i], szi = sz[i];
    double change = 0.0;
    if (MAP) {
        double gx = wall_sums[(size_t)n_fluid + i];
        double gy = wall_sums[(size_t)2 * n_fluid + i];
        double gz = wall_sums[(size_t)3 * n_fluid + i];
        change += rho_i * (sxi * gx + syi * gy + szi * gz);
    }
    unsigned int c = counts[i];
    if (c > max_nb) c = max_nb;
    const unsigned int *ids = neighbour_ids(list, offsets, pooled, max_nb, i);
    for (unsigned int k = 0; k < c; ++k) {
        unsigned int j = ids[k];
        if (j < n_fluid && removed[j]) continue;
        double dx = x[j] - xi, dy = y[j] - yi, dz = z[j] - zi;
        if (period_z > 0.0) dz -= period_z * rint(dz / period_z);
        double r = sqrt(dx * dx + dy * dy + dz * dz);
        if (r <= 1e-12 * h || r >= 2.0 * h) continue;
        double dw = wendland_dw_t<double>(r, h, alpha);
        if (j >= n_fluid) {
            double g = -wall_volume * dw / r;
            change += rho_i * (sxi * dx + syi * dy + szi * dz) * g;
        } else {
            double rho_j = rho[j];
            double g = -(mass / rho_j) * dw / r;
            double sxj = sx[j], syj = sy[j], szj = sz[j];
            change -= rho_i * ((sxj - sxi) * dx + (syj - syi) * dy + (szj - szi) * dz) * g;
            if (form == 2) {
                change += ((rho_i * sxi + rho_j * sxj) * dx + (rho_i * syi + rho_j * syj) * dy + (rho_i * szi + rho_j * szj) * dz) * g;
            }
        }
    }
    drho[i] = change;
}

#define PS_DENSITY_SHIFT_PARAMS const double *x, const double *y, const double *z, const double *rho, \
    const double *sx, const double *sy, const double *sz, unsigned int n_fluid, \
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb, \
    double h, double alpha, double mass, double wall_volume, double period_z, int form, \
    const unsigned int *removed, double *drho
#define PS_DENSITY_SHIFT_ARGS x, y, z, rho, sx, sy, sz, n_fluid, counts, list, offsets, pooled, max_nb, h, alpha, mass, wall_volume, period_z, form, removed, drho
extern "C" __global__ void ps_density_follows_shift(PS_DENSITY_SHIFT_PARAMS) { density_follows_shift_impl<false>(PS_DENSITY_SHIFT_ARGS, nullptr); }
extern "C" __global__ void ps_density_follows_shift_map(PS_DENSITY_SHIFT_PARAMS, const double *wall_sums) { density_follows_shift_impl<true>(PS_DENSITY_SHIFT_ARGS, wall_sums); }

extern "C" __global__ void ps_apply_density_shift(double *rho, const double *drho, unsigned int n_fluid, const unsigned int *removed) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    rho[i] += drho[i];
}

// Wall values from a mirror point (M1-074, scheme_profile = dualsphysics_like), after the modified dynamic boundary condition with no-slip of
// DualSPHysics 5.4 (LGPL-2.1; English et al. 2022 names the method). Written independently from the formulas; the paper could not be read, so the
// rules marked (*) follow the behaviour of its code (JSphCpu_mdbc.cpp, JSphGpu_mdbc_iker.cu), read and restated, not copied.
// Wall particle w, depth d below the surface, unit normal n into the liquid: mirror point m = x_w + 2 d n. Sums over liquid f within 2h of m, r = x_f - m:
//   density at m, exact for a linear field: first unknown of   [ sum V W    sum V W r^T  ] [ rho_m ]   [ sum m W   ]
//                                                              [ sum V F    sum V F r^T  ] [ grad  ] = [ sum m F   ],  F = dW/dr r/|r|
//   (*) taken if sum V W >= 0.1, |det| >= 1e-3 and dp^2 |M|_inf |M^-1|_inf <= 50 (lengths in m); else the mean sum m W / sum V W, and where
//       sum V W < 0.1 that mean not below rho0. No liquid in reach: the wall particle is switched off.
//   p_w = p_m - 2 d rho0 (g - a_w).n,  rho_w = rho0 + p_w / c0^2
//   velocity: (*) t = 2 v_w - u_m, u_m = sum V W u / sum V W; only its part across n is kept, for the viscosity. The density rate uses v_w.
// rho_w goes to `rhow` (the buffer of the Adami pressure; 0 = off), t to `gv*`: no new memory. The rates kernels read them with PROFILE.
// R = float: pair terms in FP32 (separations subtracted in FP64 first), sums and the solution in FP64.
__device__ __forceinline__ unsigned int grid_axis(double v, double o, double cell, unsigned int n) {  // as cell_axis in neighbours.cu
    double c = floor((v - o) / cell);
    if (!(c > 0.0)) return 0;
    return c >= (double)(n - 1) ? n - 1 : (unsigned int)c;
}

// Inverse of a 4 x 4 matrix by elimination with row pivots; returns the determinant (0: no inverse).
__device__ __forceinline__ double invert4(double m[4][4], double inv[4][4]) {
    double det = 1.0;
    for (int i = 0; i < 4; ++i) for (int k = 0; k < 4; ++k) inv[i][k] = i == k;
    for (int c = 0; c < 4; ++c) {
        int p = c;
        for (int i = c + 1; i < 4; ++i) if (fabs(m[i][c]) > fabs(m[p][c])) p = i;
        double v = m[p][c];
        if (v == 0.0) return 0.0;
        if (p != c) {
            det = -det;
            for (int k = 0; k < 4; ++k) { double t = m[p][k]; m[p][k] = m[c][k]; m[c][k] = t; t = inv[p][k]; inv[p][k] = inv[c][k]; inv[c][k] = t; }
        }
        det *= v;
        for (int k = 0; k < 4; ++k) { m[c][k] /= v; inv[c][k] /= v; }
        for (int i = 0; i < 4; ++i) if (i != c) {
            double f = m[i][c];
            for (int k = 0; k < 4; ++k) { m[i][k] -= f * m[c][k]; inv[i][k] -= f * inv[c][k]; }
        }
    }
    return det;
}

__device__ __forceinline__ double inf_norm4(const double m[4][4]) {
    double n = 0.0;
    for (int i = 0; i < 4; ++i) n = fmax(n, fabs(m[i][0]) + fabs(m[i][1]) + fabs(m[i][2]) + fabs(m[i][3]));
    return n;
}

template <typename R>
__device__ __forceinline__ void wall_mirror_impl(
    const double *x, const double *y, const double *z, const double *vx, const double *vy, const double *vz, const double *rho,
    unsigned int n_fluid, unsigned int n_wall, const unsigned int *sorted_vals, const unsigned int *cell_start, const unsigned int *cell_end,
    double ox, double oy, double oz, double cell, double cell_z, double period_z, unsigned int nx, unsigned int ny, unsigned int nz,
    double h_d, double alpha_d, double dp, double mass, double rho0, double c0, double gx, double gy, double gz,
    const double *wnx, const double *wny, const double *wnz, const double *wdepth, const double *wvx, const double *wvy, const double *wvz,
    const double *wax, const double *way, const double *waz, const unsigned int *removed, double *rhow, double *gvx, double *gvy, double *gvz) {
    unsigned int w = blockIdx.x * blockDim.x + threadIdx.x;
    if (w >= n_wall) return;
    const R h = (R)h_d, alpha = (R)alpha_d;
    const double nnx = wnx[w], nny = wny[w], nnz = wnz[w], s = 2.0 * wdepth[w];
    const double mx = x[n_fluid + w] + s * nnx, my = y[n_fluid + w] + s * nny;
    double mz = z[n_fluid + w] + s * nnz;
    const bool per = period_z > 0.0;
    if (per) mz -= period_z * floor((mz - oz) / period_z);
    const int cx = (int)grid_axis(mx, ox, cell, nx), cy = (int)grid_axis(my, oy, cell, ny), cz = (int)grid_axis(mz, oz, cell_z, nz);
    double M[4][4] = {}, b[4] = {}, u[3] = {};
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
                for (unsigned int q = s0, s1 = cell_end[key]; q < s1; ++q) {
                    unsigned int f = sorted_vals[q];
                    if (f >= n_fluid || removed[f]) continue;
                    double dzd = z[f] - mz;
                    if (per) dzd -= period_z * rint(dzd / period_z);
                    const R d[3] = {(R)(x[f] - mx), (R)(y[f] - my), (R)dzd};
                    R r = sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
                    if (r >= R(2) * h) continue;
                    R t = R(1) - R(0.5) * r / h, t3 = t * t * t;
                    R W = alpha * t3 * t * (R(2) * r / h + R(1)), F = R(-5) * alpha / (h * h) * t3;  // F = dW/dr / r
                    double V = mass / rho[f];
                    const R row[4] = {W, F * d[0], F * d[1], F * d[2]};
                    for (int i = 0; i < 4; ++i) {
                        double v = V * (double)row[i];
                        M[i][0] += v; M[i][1] += v * (double)d[0]; M[i][2] += v * (double)d[1]; M[i][3] += v * (double)d[2];
                        b[i] += v * (rho[f] - rho0);  // about rest, so that no digits are lost in FP32 pair terms
                    }
                    double vw = V * (double)W;
                    u[0] += vw * vx[f]; u[1] += vw * vy[f]; u[2] += vw * vz[f];
                }
            }
        }
    }
    const double sW = M[0][0];
    if (!(sW > 0.0)) { rhow[w] = 0.0; gvx[w] = wvx[w]; gvy[w] = wvy[w]; gvz[w] = wvz[w]; return; }
    double e = b[0] / sW;  // density at the mirror point minus rest
    if (sW < 0.1) e = fmax(e, 0.0);
    else {
        double inv[4][4];
        const double norm = inf_norm4(M), det = invert4(M, inv);
        if (fabs(det) >= 1e-3 && dp * dp * norm * inf_norm4(inv) <= 50.0) e = inv[0][0] * b[0] + inv[0][1] * b[1] + inv[0][2] * b[2] + inv[0][3] * b[3];
    }
    const double gn = (gx - wax[w]) * nnx + (gy - way[w]) * nny + (gz - waz[w]) * nnz;
    rhow[w] = rho0 + e - s * rho0 * gn / (c0 * c0);
    double a = 2.0 * wvx[w] - u[0] / sW, c = 2.0 * wvy[w] - u[1] / sW, g = 2.0 * wvz[w] - u[2] / sW;
    const double along = a * nnx + c * nny + g * nnz;
    gvx[w] = a - along * nnx; gvy[w] = c - along * nny; gvz[w] = g - along * nnz;
}

#define PS_MIRROR_PARAMS const double *x, const double *y, const double *z, const double *vx, const double *vy, const double *vz, const double *rho, \
    unsigned int n_fluid, unsigned int n_wall, const unsigned int *sorted_vals, const unsigned int *cell_start, const unsigned int *cell_end, \
    double ox, double oy, double oz, double cell, double cell_z, double period_z, unsigned int nx, unsigned int ny, unsigned int nz, \
    double h, double alpha, double dp, double mass, double rho0, double c0, double gx, double gy, double gz, \
    const double *wnx, const double *wny, const double *wnz, const double *wdepth, const double *wvx, const double *wvy, const double *wvz, \
    const double *wax, const double *way, const double *waz, const unsigned int *removed, double *rhow, double *gvx, double *gvy, double *gvz
#define PS_MIRROR_ARGS x, y, z, vx, vy, vz, rho, n_fluid, n_wall, sorted_vals, cell_start, cell_end, ox, oy, oz, cell, cell_z, period_z, nx, ny, nz, \
    h, alpha, dp, mass, rho0, c0, gx, gy, gz, wnx, wny, wnz, wdepth, wvx, wvy, wvz, wax, way, waz, removed, rhow, gvx, gvy, gvz
extern "C" __global__ void ps_wall_mirror_point(PS_MIRROR_PARAMS) { wall_mirror_impl<double>(PS_MIRROR_ARGS); }
extern "C" __global__ void ps_wall_mirror_point_f32(PS_MIRROR_PARAMS) { wall_mirror_impl<float>(PS_MIRROR_ARGS); }

// Tension control of delta-plus SPH (M1-078, opt-in), after Sun, Colagrossi, Marrone, Antuono, Zhang 2018 (Comput. Phys. Commun. 224, 63-80). That paper could not be
// read; the rule is taken from eq. 9 of arXiv 2505.10215 (two of the same authors, naming it), and written independently:
//   a particle i with p_i < 0 outside the free-surface region feels p_j - p_i from every pair, oil and wall, every other particle p_j + p_i.
// Here 2 p* becomes 2 (p* - p_i) in the momentum flux of i (wcsph_rates_impl, TENSION); dissipation, viscosity, density rate and EOS stay.
// Free-surface region: the surface particles and every particle with one of them within 2h. Surface particles after Marrone et al. 2010, with the constants of arXiv
// 2611.41376, eqs. 19-22 (its upper threshold is 0.8; 0.75 is that of arXiv 2608.22269): M_i = sum_j V_j grad W (x) (x_j - x_i), lambda its smallest eigenvalue,
// n = -M^-1 sum_j V_j grad W as a unit vector, H = `scan` = 1.33 dp.
//   lambda < 0.2: surface. lambda > 0.75: not. Between: surface if no neighbour x = x_j - x_i has (|x| <= sqrt2 H and angle(n, x) <= 45 degrees) or
//   (|x| > sqrt2 H and |x - H n| <= H). Wall particles count as neighbours in sums and scan.
// lambda > t is tested as M - t I being positive definite (its three leading minors > 0), so no eigenvalue is needed.
// The form does not conserve momentum pair by pair. On load steps the sums over the switched particles of what their own pressure took away go to `tension` (f64, PS_TENSION_SUMS):
// [0] count, [1-6] force and moment about the global origin on the liquid from oil pairs (without the switch the oil pairs sum to 0, so this is the whole momentum error),
// [7-12] and [13-18] change of the load on wall groups 0 and 1, [19] sum of the sizes of the oil part. The wall loads themselves are the reaction to the force applied.
template <typename R>
__device__ __forceinline__ bool above(const R m[6], R t) {  // m: xx xy xz yy yz zz
    const R a = m[0] - t, d = m[3] - t, f = m[5] - t;
    const R k = a * d - m[1] * m[1];
    return a > R(0) && k > R(0) && a * (d * f - m[4] * m[4]) - m[1] * (m[1] * f - m[4] * m[2]) + m[2] * (m[1] * m[4] - d * m[2]) > R(0);
}

#define PS_SURFACE_PARAMS const double *x, const double *y, const double *z, const double *rho, unsigned int n_fluid, \
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb, double h_d, double alpha_d, double mass, \
    double wall_volume, double period_z, double lambda_lo, double lambda_hi, double scan, const unsigned int *removed, unsigned int *surface
#define PS_SURFACE_ARGS x, y, z, rho, n_fluid, counts, list, offsets, pooled, max_nb, h_d, alpha_d, mass, wall_volume, period_z, lambda_lo, lambda_hi, scan, removed, surface
template <typename R>
__device__ __forceinline__ void surface_flag_impl(PS_SURFACE_PARAMS, const double *wall_surface) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    surface[i] = 0;
    if (removed[i]) return;
    const R h = (R)h_d, alpha = (R)alpha_d, H = (R)scan, reach = (R)(1.4142135623730951 * scan);
    const double xi = x[i], yi = y[i], zi = z[i];
    unsigned int c = counts[i];
    if (c > max_nb) c = max_nb;
    const unsigned int *ids = neighbour_ids(list, offsets, pooled, max_nb, i);
    R m[6] = {}, g[3] = {}, n[3] = {};
    for (int pass = 0; pass < 2; ++pass) {  // 0: the sums, 1: the scan along the normal
        for (unsigned int k = 0; k < c; ++k) {
            const unsigned int j = ids[k];
            if (j < n_fluid && removed[j]) continue;
            double dzd = z[j] - zi;
            if (period_z > 0.0) dzd -= period_z * rint(dzd / period_z);
            const R d[3] = {(R)(x[j] - xi), (R)(y[j] - yi), (R)dzd};
            const R r = sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]);
            if (r <= R(1e-12) * h || r >= R(2) * h) continue;
            if (pass == 0) {
                const R w = -(R)(j < n_fluid ? mass / rho[j] : wall_volume) * wendland_dw_t<R>(r, h, alpha) / r;
                g[0] += w * d[0]; g[1] += w * d[1]; g[2] += w * d[2];
                m[0] += w * d[0] * d[0]; m[1] += w * d[0] * d[1]; m[2] += w * d[0] * d[2]; m[3] += w * d[1] * d[1]; m[4] += w * d[1] * d[2]; m[5] += w * d[2] * d[2];
            } else if (r <= reach) {
                if (d[0] * n[0] + d[1] * n[1] + d[2] * n[2] >= R(0.70710678118654752) * r) return;
            } else {
                const R a = d[0] - H * n[0], b = d[1] - H * n[1], e = d[2] - H * n[2];
                if (a * a + b * b + e * e <= H * H) return;
            }
        }
        if (pass) break;
        if (wall_surface != nullptr) {
            g[0] += (R)wall_surface[(size_t)0 * n_fluid + i];
            g[1] += (R)wall_surface[(size_t)1 * n_fluid + i];
            g[2] += (R)wall_surface[(size_t)2 * n_fluid + i];
            for (int q = 0; q < 6; ++q) m[q] += (R)wall_surface[(size_t)(3 + q) * n_fluid + i];
        }
        if (!above<R>(m, (R)lambda_lo)) break;  // too few around it for a normal
        if (above<R>(m, (R)lambda_hi)) return;
        // -adj(M) g, the direction of -M^-1 g (det M > 0 here)
        n[0] = -((m[3] * m[5] - m[4] * m[4]) * g[0] + (m[2] * m[4] - m[1] * m[5]) * g[1] + (m[1] * m[4] - m[2] * m[3]) * g[2]);
        n[1] = -((m[2] * m[4] - m[1] * m[5]) * g[0] + (m[0] * m[5] - m[2] * m[2]) * g[1] + (m[1] * m[2] - m[0] * m[4]) * g[2]);
        n[2] = -((m[1] * m[4] - m[2] * m[3]) * g[0] + (m[1] * m[2] - m[0] * m[4]) * g[1] + (m[0] * m[3] - m[1] * m[1]) * g[2]);
        const R l = sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
        if (!(l > R(0))) return;  // as many on every side: not a surface
        n[0] /= l; n[1] /= l; n[2] /= l;
    }
    surface[i] = 1;
}
extern "C" __global__ void ps_surface_flags(PS_SURFACE_PARAMS) { surface_flag_impl<double>(PS_SURFACE_ARGS, nullptr); }
extern "C" __global__ void ps_surface_flags_f32(PS_SURFACE_PARAMS) { surface_flag_impl<float>(PS_SURFACE_ARGS, nullptr); }
extern "C" __global__ void ps_surface_flags_map(PS_SURFACE_PARAMS, const double *wall_surface) { surface_flag_impl<double>(PS_SURFACE_ARGS, wall_surface); }
extern "C" __global__ void ps_surface_flags_map_f32(PS_SURFACE_PARAMS, const double *wall_surface) { surface_flag_impl<float>(PS_SURFACE_ARGS, wall_surface); }

// Marrone-gated two-sided density reset (M1-096, opt-in wcsph.density_reset_two_sided):
// Inside the Marrone 2h free-surface band (surface[i] != 0 or any fluid neighbour j with surface[j] != 0 within 2h),
// keep one-sided max(rho0, rho0 * ksum[i]).
// Outside the 2h band (interior), reset two-sided to fmax(rho_min, rho0 * ksum[i]), where rho_min = rho0 + pfloor / c0^2
// when tensile_pressure_floor_pa is set, else 0.0 (unclamped rho0 * ksum[i]).
extern "C" __global__ void ps_density_reset_two_sided(
    const double *x, const double *y, const double *z, unsigned int n_fluid,
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb,
    double h, double period_z, double rho0, double rho_min, double relaxation, double two_sided_below_ksum, const unsigned int *removed, const unsigned int *surface,
    const double *ksum, double *rho) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    bool in_band = (surface[i] != 0);
    if (!in_band) {
        unsigned int c = counts[i];
        if (c > max_nb) c = max_nb;
        const unsigned int *ids = neighbour_ids(list, offsets, pooled, max_nb, i);
        const double xi = x[i], yi = y[i], zi = z[i];
        const double r2_max = 4.0 * h * h;
        for (unsigned int k = 0; k < c; ++k) {
            const unsigned int j = ids[k];
            if (j >= n_fluid || removed[j] || !surface[j]) continue;
            double dx = x[j] - xi, dy = y[j] - yi, dz = z[j] - zi;
            if (period_z > 0.0) dz -= period_z * rint(dz / period_z);
            if (dx * dx + dy * dy + dz * dz < r2_max) { in_band = true; break; }
        }
    }
    const double raw = rho0 * ksum[i];
    const bool allow_neg = !in_band && (two_sided_below_ksum <= 0.0 || ksum[i] < two_sided_below_ksum);
    const double target = allow_neg ? fmax(rho_min, raw) : fmax(rho0, raw);
    rho[i] = (relaxation == 1.0) ? target : ((1.0 - relaxation) * rho[i] + relaxation * target);
}

// 1 for a particle under suction that is no surface particle and has none within 2h.
extern "C" __global__ void ps_tension_switch(
    const double *x, const double *y, const double *z, const double *rho, unsigned int n_fluid,
    const unsigned int *counts, const unsigned int *list, const unsigned int *offsets, int pooled, unsigned int max_nb,
    double h, double period_z, double rho0, const unsigned int *removed, const unsigned int *surface, unsigned int *switched) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    switched[i] = 0;
    if (removed[i] || surface[i] || !(rho[i] < rho0)) return;
    unsigned int c = counts[i];
    if (c > max_nb) c = max_nb;
    const unsigned int *ids = neighbour_ids(list, offsets, pooled, max_nb, i);
    for (unsigned int k = 0; k < c; ++k) {
        const unsigned int j = ids[k];
        if (j >= n_fluid || !surface[j]) continue;
        double dx = x[j] - x[i], dy = y[j] - y[i], dz = z[j] - z[i];
        if (period_z > 0.0) dz -= period_z * rint(dz / period_z);
        if (dx * dx + dy * dy + dz * dz < 4.0 * h * h) return;
    }
    switched[i] = 1;
}

#ifdef __CUDACC__
// Deterministic 2-stage GPU reduction for wall_loads / wall_loads_by_body (M1-115 Priority #3, Opt 3E).
// Slot layout (n_slots = 2 + n_bodies_split, 6 f64 each):
//   slot 0: stationary [0..6) summed independently from wall_load[0..6)
//   slot 1: moving_total [0..6) summed independently from wall_load[6..12) (preserves SumCheck independence!)
//   slot 2 + b: moving body b (group = b + 1) summed from wall_load[6..12) where owner[i] == b + 1,
//               plus shared_load records in stage 2.
extern "C" __global__ void ps_reduce_wall_loads_stage1(
    const double * __restrict__ wall_load,
    const unsigned int * __restrict__ owner,
    unsigned int n_fluid,
    unsigned int n_bodies_split,
    double * __restrict__ partial) {
    __shared__ double sm[256];
    const unsigned int tid = threadIdx.x;
    const unsigned int stride = gridDim.x * blockDim.x;
    const unsigned int start = blockIdx.x * blockDim.x + tid;
    const unsigned int n_slots = 2u + n_bodies_split;
    double *blk_out = partial + (size_t)blockIdx.x * n_slots * 6;

    // Slots 0 (stationary) and 1 (moving_total): 12 rows of wall_load.
    for (unsigned int q = 0; q < 12; ++q) {
        const double *row = wall_load + (size_t)q * n_fluid;
        double acc = 0.0;
        for (unsigned int i = start; i < n_fluid; i += stride) {
            acc += row[i];
        }
        sm[tid] = acc;
        __syncthreads();
        for (unsigned int s = blockDim.x >> 1; s > 0; s >>= 1) {
            if (tid < s) sm[tid] += sm[tid + s];
            __syncthreads();
        }
        if (tid == 0) blk_out[q] = sm[0];
    }

    // Per-body slots 2 .. 2 + n_bodies_split (sole-owner particles).
    if (n_bodies_split > 0 && owner != nullptr) {
        for (unsigned int b = 0; b < n_bodies_split; ++b) {
            const unsigned int grp = b + 1u;
            for (unsigned int q = 0; q < 6; ++q) {
                const double *row = wall_load + (size_t)(6u + q) * n_fluid;
                double acc = 0.0;
                for (unsigned int i = start; i < n_fluid; i += stride) {
                    if (owner[i] == grp) acc += row[i];
                }
                sm[tid] = acc;
                __syncthreads();
                for (unsigned int s = blockDim.x >> 1; s > 0; s >>= 1) {
                    if (tid < s) sm[tid] += sm[tid + s];
                    __syncthreads();
                }
                if (tid == 0) blk_out[(size_t)(2u + b) * 6 + q] = sm[0];
            }
        }
    }
}

extern "C" __global__ void ps_reduce_wall_loads_stage2(
    const double * __restrict__ partial,
    unsigned int n_blocks,
    unsigned int n_bodies_split,
    const unsigned int * __restrict__ shared_key,
    const double * __restrict__ shared_load,
    unsigned int shared_used,
    double * __restrict__ out) {
    __shared__ double sm[256];
    const unsigned int tid = threadIdx.x;
    const unsigned int n_slots = 2u + n_bodies_split;

    for (unsigned int slot = 0; slot < n_slots; ++slot) {
        const unsigned int grp = (slot >= 2u) ? (slot - 1u) : 0u;
        for (unsigned int q = 0; q < 6; ++q) {
            double acc = 0.0;
            for (unsigned int blk = tid; blk < n_blocks; blk += blockDim.x) {
                acc += partial[(size_t)(blk * n_slots + slot) * 6 + q];
            }
            if (grp > 0u && shared_used > 0u && shared_key != nullptr && shared_load != nullptr) {
                for (unsigned int r = tid; r < shared_used; r += blockDim.x) {
                    if (shared_key[2u * r + 1u] == grp) {
                        acc += shared_load[6u * r + q];
                    }
                }
            }
            sm[tid] = acc;
            __syncthreads();
            for (unsigned int s = blockDim.x >> 1; s > 0; s >>= 1) {
                if (tid < s) sm[tid] += sm[tid + s];
                __syncthreads();
            }
            if (tid == 0) out[(size_t)slot * 6 + q] = sm[0];
        }
    }
}
#endif

// Pack scalar guard and optional pool status into one contiguous u64[24] buffer (192 B)
// and reset non_finite, max_u2_bits, and optionally first_over in the same 1-thread launch (M1-115 Priority #3, Opt 3E).
extern "C" __global__ void ps_pack_guard_status(
    unsigned int *non_finite,
    unsigned long long *max_u2_bits,
    const unsigned long long *pool_cnt,
    const unsigned long long *pool_led,
    const unsigned int *captured,
    unsigned int *first_over,
    int reset_first_over,
    unsigned long long *out) {
    if (blockIdx.x != 0 || threadIdx.x != 0) return;
    out[0] = (unsigned long long)(*non_finite);
    out[1] = *max_u2_bits;
    *non_finite = 0u;
    *max_u2_bits = 0ull;
    for (int k = 0; k < 8; ++k) out[2 + k] = pool_cnt ? pool_cnt[k] : 0ull;
    for (int k = 0; k < 10; ++k) out[10 + k] = pool_led ? pool_led[k] : 0ull;
    out[20] = captured ? (unsigned long long)(*captured) : 0ull;
    if (first_over) {
        out[21] = (unsigned long long)first_over[0];
        out[22] = (unsigned long long)first_over[1];
        if (reset_first_over) {
            first_over[0] = 0xffffffffu;
            first_over[1] = 0xffffffffu;
        }
    } else {
        out[21] = 0xffffffffull;
        out[22] = 0xffffffffull;
    }
    out[23] = 0ull;
}
