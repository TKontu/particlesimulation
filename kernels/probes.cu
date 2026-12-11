// Probes for the dam-break case (M1-012): wall pressure gauges and a surge-front tracker.
//
// Pressure gauge k at (px[k], py[k]) in the x-y plane of a z-periodic slab: Shepard interpolation of the
// fluid pressure p = c0^2 (rho - rho0) with weight W(r_xy) V_j, r_xy = distance in the x-y plane (the
// gauge is a line along the periodic z axis, so the slab average is the 2-D value). Accumulated as
// out[2k] += p W V, out[2k+1] += W V; the host divides. A gauge without fluid in its support reads 0.
// W is the Wendland C2 shape (normalisation cancels in the Shepard ratio).
// Front: out[2 n_probes] holds the bit pattern of max x over active fluid with y < front_band (x >= 0
// assumed, so doubles order like their bit patterns; 0 when no particle qualifies).
extern "C" __global__ void ps_dam_break_probes(
    const double *x, const double *y, const double *rho, const unsigned int *removed,
    unsigned int n_fluid, double rho0, double c0, double mass, double h,
    const double *px, const double *py, unsigned int n_probes, double front_band,
    double *out, unsigned long long *front_bits) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    double xi = x[i], yi = y[i];
    double v = mass / rho[i];
    double p = c0 * c0 * (rho[i] - rho0);
    for (unsigned int k = 0; k < n_probes; ++k) {
        double dx = xi - px[k], dy = yi - py[k];
        double q = sqrt(dx * dx + dy * dy) / h;
        if (q >= 2.0) continue;
        double t = 1.0 - 0.5 * q;
        double w = t * t * t * t * (2.0 * q + 1.0) * v;
        atomicAdd(&out[2 * k], p * w);
        atomicAdd(&out[2 * k + 1], w);
    }
    if (yi < front_band && xi > 0.0) atomicMax(front_bits, (unsigned long long)__double_as_longlong(xi));
}

// Area-averaged wall sensor (M1-019): kernel interpolation at quadrature points on the sensor face.
// Point q at (qx[q], qy[q], qz[q]): Shepard interpolation of the fluid pressure with weight W(r) V_j,
// r = 3-D distance with the z axis periodic (period `period_z`). out[2q] += p W V, out[2q+1] += W V;
// the host forms the per-point ratio and averages the points of each sensor (equal-area quadrature).
extern "C" __global__ void ps_dam_break_area_probes(
    const double *x, const double *y, const double *z, const double *rho, const unsigned int *removed,
    unsigned int n_fluid, double rho0, double c0, double mass, double h, double period_z,
    const double *qx, const double *qy, const double *qz, unsigned int n_points, double *out) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    double xi = x[i], yi = y[i], zi = z[i];
    double v = mass / rho[i];
    double p = c0 * c0 * (rho[i] - rho0);
    for (unsigned int k = 0; k < n_points; ++k) {
        double dx = xi - qx[k], dy = yi - qy[k], dz = zi - qz[k];
        dz -= period_z * rint(dz / period_z);
        double q = sqrt(dx * dx + dy * dy + dz * dz) / h;
        if (q >= 2.0) continue;
        double t = 1.0 - 0.5 * q;
        double w = t * t * t * t * (2.0 * q + 1.0) * v;
        atomicAdd(&out[2 * k], p * w);
        atomicAdd(&out[2 * k + 1], w);
    }
}
