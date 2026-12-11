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
//   du_i/dt  += 2 p* V_j dW e / rho_i                    (pressure)
//            += 2 mu V_j dW/r (u_i - u_j) / rho_i        (Morris laminar viscosity, visc_form 0)
//            += 2 (d+2) mu V_j dW/r ((u_i - u_j).e) e / rho_i  (central pair force, Monaghan 2005,
//               visc_form 1, d = 3: same bulk Laplacian for divergence-free flow, conserves angular
//               momentum, so wall torques carry the full shear stress; see M1-002 NOTES)
//   u*  = (u_L + u_R)/2 + dP/(2 rho_bar c),  dP = (p_i - p_j) + rho_bar g.(r_j - r_i)
//         (Riemann interface velocity; dP is the jump net of the hydrostatic difference, so a fluid
//          at hydrostatic rest has dP = 0 and the density dissipation does not drift it)
//   drho_i/dt += 2 rho_i V_j (u_L - u*) (-dW)            (continuity with Riemann dissipation)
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
// Wall loads: for each fluid i the force its wall pairs exert on wall group b (0 = stationary,
// 1 = moving body), F_b = -m_i * sum a_ij, and its moment about the global origin, r_j x F_ij, are
// written per fluid particle (f64); the host sums them (Solver::wall_loads).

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
    const unsigned int *counts, const unsigned int *list, unsigned int max_nb,
    double h, double alpha, double period_z,
    const double *wvx, const double *wvy, const double *wvz, double *gvx, double *gvy, double *gvz) {
    unsigned int k = blockIdx.x * blockDim.x + threadIdx.x;
    if (k >= n_wall) return;
    unsigned int j = n_fluid + k;
    double xj = x[j], yj = y[j], zj = z[j];
    double su = 0.0, sv = 0.0, sw = 0.0, sW = 0.0;
    unsigned int c = counts[j];
    if (c > max_nb) c = max_nb;
    for (unsigned int q = 0; q < c; ++q) {
        unsigned int i = list[(size_t)j * max_nb + q];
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

__device__ __forceinline__ double wendland_dw(double r, double h, double alpha) {
    double q = r / h;
    if (q >= 2.0) return 0.0;
    double t = 1.0 - 0.5 * q;
    return alpha / h * (-5.0 * q) * t * t * t;
}

extern "C" __global__ void ps_wcsph_rates(
    const double *x, const double *y, const double *z,
    const double *vx, const double *vy, const double *vz, const double *rho,
    unsigned int n_fluid,
    const unsigned int *counts, const unsigned int *list, unsigned int max_nb,
    double h, double alpha, double mass, double wall_volume, double rho0, double c0, double mu,
    double gx, double gy, double gz, int limiter, int visc_form,
    const double *wvx, const double *wvy, const double *wvz, const unsigned int *wall_group,
    const double *gvx, const double *gvy, const double *gvz, int wall_mode,
    const double *wnx, const double *wny, const double *wnz, const double *wdepth, double d_floor,
    double period_z, int loads,
    int wall_accel, const double *wax, const double *way, const double *waz,
    double *ax, double *ay, double *az, double *drho, double *wall_load) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    double xi = x[i], yi = y[i], zi = z[i];
    double ui = vx[i], vi = vy[i], wi = vz[i];
    double ri = rho[i];
    double pi = c0 * c0 * (ri - rho0);
    double fx = 0.0, fy = 0.0, fz = 0.0, dr = 0.0;
    double L[12] = {0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0};  // F0, M0, F1, M1
    unsigned int c = counts[i];
    if (c > max_nb) c = max_nb;  // never reached: overflow is an error on the host before rates
    for (unsigned int k = 0; k < c; ++k) {
        unsigned int j = list[(size_t)i * max_nb + k];
        double dx = x[j] - xi, dy = y[j] - yi, dz = z[j] - zi;
        if (period_z > 0.0) dz -= period_z * rint(dz / period_z);
        double r = sqrt(dx * dx + dy * dy + dz * dz);
        if (r <= 1e-12 * h) continue;
        double dw = wendland_dw(r, h, alpha);
        if (dw == 0.0) continue;
        double ex = dx / r, ey = dy / r, ez = dz / r;
        double uL = ui * ex + vi * ey + wi * ez;
        double rj, pj, uR, Vj, uj, vj, wj;
        double gdx = gx * dx + gy * dy + gz * dz;  // g.(r_j - r_i)
        if (j < n_fluid) {
            rj = rho[j];
            pj = c0 * c0 * (rj - rho0);
            uj = vx[j]; vj = vy[j]; wj = vz[j];
            uR = uj * ex + vj * ey + wj * ez;
            Vj = mass / rj;
        } else {
            rj = ri;
            unsigned int w = j - n_fluid;
            // Wall-acceleration term (Adami et al. 2012): (g - a_w).(r_j - r_i), a_w = prescribed wall
            // acceleration; off (wall_accel = 0) reproduces M1-001/M1-002 exactly.
            if (wall_accel) gdx -= wax[w] * dx + way[w] * dy + waz[w] * dz;
            pj = pi + ri * gdx;
            if (wall_mode == 1) { uj = gvx[w]; vj = gvy[w]; wj = gvz[w]; }
            else if (wall_mode == 2) {
                double dj = wdepth[w];
                double di = -(dx * wnx[w] + dy * wny[w] + dz * wnz[w]) - dj;  // (r_i - r_j).n_j - d_j
                double ratio = dj / fmax(di, d_floor);
                uj = wvx[w] - ratio * (ui - wvx[w]); vj = wvy[w] - ratio * (vi - wvy[w]); wj = wvz[w] - ratio * (wi - wvz[w]);
            } else { uj = 2.0 * wvx[w] - ui; vj = 2.0 * wvy[w] - vi; wj = 2.0 * wvz[w] - wi; }
            uR = uj * ex + vj * ey + wj * ez;
            Vj = wall_volume;
        }
        double rbar = 0.5 * (ri + rj);
        double du = uL - uR;
        double beta = limiter ? fmin(3.0 * fmax(du, 0.0) / c0, 1.0) : 1.0;
        double pstar = (rj * pi + ri * pj) / (ri + rj) + 0.5 * beta * rbar * c0 * du;
        double fp = 2.0 * pstar * Vj * dw / ri;
        double fv = 2.0 * mu * Vj * dw / (r * ri);
        double pax, pay, paz;
        if (visc_form == 1) {
            double c = 5.0 * fv * ((ui - uj) * ex + (vi - vj) * ey + (wi - wj) * ez);
            pax = (fp + c) * ex; pay = (fp + c) * ey; paz = (fp + c) * ez;
        } else {
            pax = fp * ex + fv * (ui - uj); pay = fp * ey + fv * (vi - vj); paz = fp * ez + fv * (wi - wj);
        }
        fx += pax; fy += pay; fz += paz;
        if (loads && j >= n_fluid) {
            double *g = L + 6 * (wall_group[j - n_fluid] ? 1 : 0);
            double Fx = -mass * pax, Fy = -mass * pay, Fz = -mass * paz;
            double X = x[j], Y = y[j], Z = z[j];
            g[0] += Fx; g[1] += Fy; g[2] += Fz;
            g[3] += Y * Fz - Z * Fy; g[4] += Z * Fx - X * Fz; g[5] += X * Fy - Y * Fx;
        }
        double dP = (pi - pj) + rbar * gdx;
        double ustar = 0.5 * (uL + uR) + 0.5 * dP / (rbar * c0);
        dr += 2.0 * ri * Vj * (uL - ustar) * (-dw);
    }
    ax[i] = fx + gx;
    ay[i] = fy + gy;
    az[i] = fz + gz;
    drho[i] = dr;
    if (loads) for (int q = 0; q < 12; ++q) wall_load[(size_t)q * n_fluid + i] = L[q];
}

// Rigid prescribed motion of wall group 1 (M1-002): p = o + R (p0 - o), n = R n0, v = w x (p - o),
// a = alpha x (p - o) + w x v (M1-003).
// Group 0 walls keep their positions and zero velocity. R is row-major.
extern "C" __global__ void ps_wall_kinematics(
    double *x, double *y, double *z, double *wvx, double *wvy, double *wvz,
    const double *x0, const double *y0, const double *z0, const unsigned int *wall_group,
    double *wnx, double *wny, double *wnz, const double *nx0, const double *ny0, const double *nz0,
    unsigned int n_fluid, unsigned int n_wall,
    double r00, double r01, double r02, double r10, double r11, double r12, double r20, double r21, double r22,
    double ox, double oy, double oz, double wx, double wy, double wz,
    double alx, double aly, double alz, double *wax, double *way, double *waz) {
    unsigned int k = blockIdx.x * blockDim.x + threadIdx.x;
    if (k >= n_wall || wall_group[k] == 0) return;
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

// Symplectic Euler (kick, then drift) with optional velocity relaxation u *= damp (damp = 1: off).
// Also folds max |u|^2 (non-negative doubles order like their bit patterns) and a non-finite flag.
// Particles removed by the collector (removed[i] != 0, M1-004; parked outside the grid) are not advanced.
extern "C" __global__ void ps_wcsph_integrate(
    double *x, double *y, double *z, double *vx, double *vy, double *vz, double *rho,
    const double *ax, const double *ay, const double *az, const double *drho,
    unsigned int n_fluid, double dt, double damp, double period_z,
    unsigned long long *max_u2_bits, unsigned int *non_finite, const unsigned int *removed) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    double u = (vx[i] + dt * ax[i]) * damp;
    double v = (vy[i] + dt * ay[i]) * damp;
    double w = (vz[i] + dt * az[i]) * damp;
    vx[i] = u; vy[i] = v; vz[i] = w;
    rho[i] += dt * drho[i];
    x[i] += dt * u; y[i] += dt * v; z[i] += dt * w;
    if (period_z > 0.0) z[i] -= period_z * floor(z[i] / period_z);
    double u2 = u * u + v * v + w * w;
    if (!isfinite(u2) || !isfinite(rho[i]) || !isfinite(x[i]) || !isfinite(y[i]) || !isfinite(z[i])) {
        atomicAdd(non_finite, 1u);
    } else {
        atomicMax(max_u2_bits, (unsigned long long)__double_as_longlong(u2));
    }
}
