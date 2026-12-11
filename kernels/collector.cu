// Planar collector (M1-004): capture of fluid particles whose step segment crosses a rectangular opening.
// Compiled with -fmad=false so the decision is bit-identical to the host mirror
// `collector::Collector::captures` (crates/particlesimulation/src/collector.rs).
//
// Opening: centre c, unit normal n (collection direction), unit in-plane axes u, v = n x u,
// half extents (a, b). Segment p0 (position before the step) -> p1 (after the step).
//   d0 = (p0 - c).n, d1 = (p1 - c).n; crossing in the collection direction iff d0 < 0 && d1 >= 0;
//   t = d0 / (d0 - d1), q = p0 + t (p1 - p0); inside iff |(q - c).u| <= a && |(q - c).v| <= b.
// A captured particle is flagged removed (once: removed particles are skipped), counted with one
// atomicAdd, its x position at capture stored in cap_x, and it is parked at x = park_x0 + i * park_dx
// (y, z kept), velocity zero. park_x0 lies far outside the neighbour grid and park_dx exceeds the
// support, so a parked particle has no neighbours and is nobody's neighbour; ps_wcsph_integrate skips it.

extern "C" __global__ void ps_collector_capture(
    const double *px, const double *py, const double *pz,
    double *x, double *y, double *z, double *vx, double *vy, double *vz,
    unsigned int *removed, double *cap_x, unsigned int n_fluid,
    double cx, double cy, double cz, double nx, double ny, double nz,
    double ux, double uy, double uz, double wx, double wy, double wz,
    double ha, double hb, double park_x0, double park_dx, unsigned int *captured) {
    unsigned int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= n_fluid || removed[i]) return;
    double ax = px[i], ay = py[i], az = pz[i];
    double bx = x[i], by = y[i], bz = z[i];
    double d0 = ((ax - cx) * nx + (ay - cy) * ny) + (az - cz) * nz;
    double d1 = ((bx - cx) * nx + (by - cy) * ny) + (bz - cz) * nz;
    if (!(d0 < 0.0 && d1 >= 0.0)) return;
    double t = d0 / (d0 - d1);
    double rx = (ax + t * (bx - ax)) - cx, ry = (ay + t * (by - ay)) - cy, rz = (az + t * (bz - az)) - cz;
    double su = (rx * ux + ry * uy) + rz * uz;
    double sv = (rx * wx + ry * wy) + rz * wz;
    if (!(fabs(su) <= ha && fabs(sv) <= hb)) return;
    removed[i] = 1u;
    cap_x[i] = bx;
    x[i] = park_x0 + (double)i * park_dx;
    vx[i] = 0.0; vy[i] = 0.0; vz[i] = 0.0;
    atomicAdd(captured, 1u);
}
