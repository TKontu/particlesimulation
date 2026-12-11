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
//            += 2 mu V_j dW/r (u_i - u_j) / rho_i        (Morris laminar viscosity)
//   u*  = (u_L + u_R)/2 + dP/(2 rho_bar c),  dP = (p_i - p_j) + rho_bar g.(r_j - r_i)
//         (Riemann interface velocity; dP is the jump net of the hydrostatic difference, so a fluid
//          at hydrostatic rest has dP = 0 and the density dissipation does not drift it)
//   drho_i/dt += 2 rho_i V_j (u_L - u*) (-dW)            (continuity with Riemann dissipation)
// Wall particle j seen from fluid i: rho_j = rho_i, p_j = p_i + rho_i g.(r_j - r_i) (hydrostatic
// extrapolation as in SPHinXsys' Riemann wall), u_j = -u_i (stationary no-slip wall), V_j = dp^3.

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
    double gz, int limiter,
    double *ax, double *ay, double *az, double *drho) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    double xi = x[i], yi = y[i], zi = z[i];
    double ui = vx[i], vi = vy[i], wi = vz[i];
    double ri = rho[i];
    double pi = c0 * c0 * (ri - rho0);
    double fx = 0.0, fy = 0.0, fz = 0.0, dr = 0.0;
    unsigned int c = counts[i];
    if (c > max_nb) c = max_nb;  // never reached: overflow is an error on the host before rates
    for (unsigned int k = 0; k < c; ++k) {
        unsigned int j = list[(size_t)i * max_nb + k];
        double dx = x[j] - xi, dy = y[j] - yi, dz = z[j] - zi;
        double r = sqrt(dx * dx + dy * dy + dz * dz);
        if (r <= 1e-12 * h) continue;
        double dw = wendland_dw(r, h, alpha);
        if (dw == 0.0) continue;
        double ex = dx / r, ey = dy / r, ez = dz / r;
        double uL = ui * ex + vi * ey + wi * ez;
        double rj, pj, uR, Vj, uj, vj, wj;
        if (j < n_fluid) {
            rj = rho[j];
            pj = c0 * c0 * (rj - rho0);
            uj = vx[j]; vj = vy[j]; wj = vz[j];
            uR = uj * ex + vj * ey + wj * ez;
            Vj = mass / rj;
        } else {
            rj = ri;
            pj = pi + ri * gz * dz;  // g = (0, 0, gz): g.(r_j - r_i) = gz * dz
            uj = -ui; vj = -vi; wj = -wi;
            uR = -uL;
            Vj = wall_volume;
        }
        double rbar = 0.5 * (ri + rj);
        double du = uL - uR;
        double beta = limiter ? fmin(3.0 * fmax(du, 0.0) / c0, 1.0) : 1.0;
        double pstar = (rj * pi + ri * pj) / (ri + rj) + 0.5 * beta * rbar * c0 * du;
        double fp = 2.0 * pstar * Vj * dw / ri;
        double fv = 2.0 * mu * Vj * dw / (r * ri);
        fx += fp * ex + fv * (ui - uj);
        fy += fp * ey + fv * (vi - vj);
        fz += fp * ez + fv * (wi - wj);
        double dP = (pi - pj) + rbar * gz * dz;
        double ustar = 0.5 * (uL + uR) + 0.5 * dP / (rbar * c0);
        dr += 2.0 * ri * Vj * (uL - ustar) * (-dw);
    }
    ax[i] = fx;
    ay[i] = fy;
    az[i] = fz + gz;
    drho[i] = dr;
}

// Symplectic Euler (kick, then drift) with optional velocity relaxation u *= damp (damp = 1: off).
// Also folds max |u|^2 (non-negative doubles order like their bit patterns) and a non-finite flag.
extern "C" __global__ void ps_wcsph_integrate(
    double *x, double *y, double *z, double *vx, double *vy, double *vz, double *rho,
    const double *ax, const double *ay, const double *az, const double *drho,
    unsigned int n_fluid, double dt, double damp,
    unsigned long long *max_u2_bits, unsigned int *non_finite) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid) return;
    double u = (vx[i] + dt * ax[i]) * damp;
    double v = (vy[i] + dt * ay[i]) * damp;
    double w = (vz[i] + dt * az[i]) * damp;
    vx[i] = u; vy[i] = v; vz[i] = w;
    rho[i] += dt * drho[i];
    x[i] += dt * u; y[i] += dt * v; z[i] += dt * w;
    double u2 = u * u + v * v + w * w;
    if (!isfinite(u2) || !isfinite(rho[i]) || !isfinite(x[i]) || !isfinite(y[i]) || !isfinite(z[i])) {
        atomicAdd(non_finite, 1u);
    } else {
        atomicMax(max_u2_bits, (unsigned long long)__double_as_longlong(u2));
    }
}
