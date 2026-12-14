"""Host version of the free-surface region and of the switch of the pressure form (kernels/wcsph.cu: ps_surface_flags, ps_tension_switch), for stored states. LLM-built.

Surface particle (Marrone et al. 2010, as restated with all constants in arXiv 2611.41376, eqs. 19-22): M_i = sum_j V_j grad W_ij (x) (x_j - x_i), lambda = its smallest eigenvalue,
n = -M^-1 sum_j V_j grad W_ij made a unit vector. Surface if lambda < 0.2; inside if lambda > 0.75; between them: surface if no neighbour lies in the scan region
  |x| <= sqrt2 H and angle(n, x) <= 45 degrees,   or   |x| > sqrt2 H and |x - H n| <= H,     x = x_j - x_i, H = 1.33 spacings.
Region: surface particles and every particle with one of them within the kernel support 2h. Wall particles count as neighbours in all sums and in the scan.
Switch: a particle under suction outside the region uses p_j - p_i, every other one p_j + p_i."""
import numpy as np
from scipy.spatial import cKDTree

LOW, HIGH, SCAN = 0.2, 0.75, 1.33


def slope_over_r(r, h):
    """-(dW/dr)/r of the Wendland C2 kernel."""
    return np.where(r < 2 * h, 21 / (16 * np.pi * h**3) * 5 / h**2 * (1 - 0.5 * r / h) ** 3, 0.0)


def pairs(x, y, reach, part=20000):
    """(i, j, y_j - x_i, distance) of all pairs nearer than reach, in parts of bounded size."""
    t = cKDTree(y)
    for a in range(0, len(x), part):
        q = cKDTree(x[a:a + part]).sparse_distance_matrix(t, reach, output_type="coo_matrix")
        k = q.data > 1e-9 * reach
        i, j = q.row[k] + a, q.col[k]
        yield i, j, y[j] - x[i], q.data[k]


def classify(x, rho, walls, dp, mass, high=HIGH, walls_count=True):
    """dict: lambda, surface flag, region flag of every oil particle."""
    h, n, both = 1.5 * dp, len(x), np.concatenate([x, walls]) if walls_count else x
    vol = np.concatenate([mass / rho, np.full(len(both) - n, dp**3)])
    M, g = np.zeros((n, 3, 3)), np.zeros((n, 3))
    for i, j, d, r in pairs(x, both, 2 * h):
        w = vol[j] * slope_over_r(r, h)
        for a in range(3):
            g[:, a] += np.bincount(i, w * d[:, a], minlength=n)
            for b in range(a, 3):
                M[:, a, b] += np.bincount(i, w * d[:, a] * d[:, b], minlength=n)
    for a in range(3):
        for b in range(a):
            M[:, a, b] = M[:, b, a]
    lam = np.linalg.eigvalsh(M)[:, 0]
    middle = (lam >= LOW) & (lam <= high)
    normal = np.zeros((n, 3))
    normal[middle] = -np.linalg.solve(M[middle], g[middle][..., None])[..., 0]
    normal[middle] /= np.linalg.norm(normal[middle], axis=1)[:, None]
    blocked, H = np.zeros(n, bool), SCAN * dp
    idx = np.flatnonzero(middle)
    if len(idx):
        for i, j, d, r in pairs(x[idx], both, 2 * h):
            m = normal[idx[i]]
            near = r <= np.sqrt(2) * H
            hit = np.where(near, (d * m).sum(1) >= np.cos(np.pi / 4) * r, np.linalg.norm(d - H * m, axis=1) <= H)
            blocked[idx[i[hit]]] = True
    surface = (lam < LOW) | (middle & ~blocked)
    region = surface.copy()
    if surface.any():
        region |= cKDTree(x[surface]).query(x, distance_upper_bound=2 * h * (1 - 1e-12))[0] < np.inf
    return dict(lam=lam, surface=surface, region=region)


def switched(p, region):
    return (p < 0) & ~region
