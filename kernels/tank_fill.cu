// Cell-centred tank fill: particle `idx` -> cell (i, j, k) with i fastest.
// Positions are written to structure-of-arrays device buffers x, y, z.
extern "C" __global__ void tank_fill(double *x, double *y, double *z,
                                     unsigned int nx, unsigned int ny,
                                     unsigned int n, double spacing) {
    unsigned int idx = blockIdx.x * blockDim.x + threadIdx.x;
    if (idx >= n) return;  // partial tail block
    unsigned int i = idx % nx;
    unsigned int j = (idx / nx) % ny;
    unsigned int k = idx / (nx * ny);
    x[idx] = (i + 0.5) * spacing;
    y[idx] = (j + 0.5) * spacing;
    z[idx] = (k + 0.5) * spacing;
}
