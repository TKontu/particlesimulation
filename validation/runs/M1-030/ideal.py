"""Ideal planar jet of full width H on a normal plate, free-streamline theory, derived here (LLM-built).

Hodograph zeta = (u - i v)/U. The flow fills the half disc |zeta| < 1, u > 0; the plate is the diameter u = 0, the free surface
the arc |zeta| = 1. Inflow H U enters at zeta = 1, H U / 2 leaves at each of zeta = +-i. Reflection in the plate adds a source at
-1, so W = (H U / pi) ln((zeta^2 - 1)/(zeta^2 + 1)). With dz = dW/(U zeta):
    z = x + i y = -(2 H / pi) (atan zeta + atanh zeta),  plate at x = 0, jet coming from x -> -inf, axis y = 0.
On the plate (zeta = -i w): y/H = (2/pi)(atanh w + atan w), w = speed / U. Pressure: p / (0.5 rho U^2) = 1 - |zeta|^2.
The floor jet of thickness b is the upper half of a jet with H = 2 b.
"""
import numpy as np


def z_of(zeta): return -(2 / np.pi) * (np.arctan(zeta) + np.arctanh(zeta))


def zeta_of(z):
    """Inverse by Newton continuation from the stagnation point; z in units of H, inside the jet."""
    z = np.atleast_1d(np.asarray(z, complex))
    s = np.zeros_like(z)
    n = 60
    for k in range(1, n + 1):
        t = z * k / n
        for _ in range(8 if k == n else 3):
            s = s - (z_of(s) - t) / (-(2 / np.pi) * 2 / (1 - s ** 4))
    return s


def pressure(dist, y, H):
    """p / stagnation pressure at distance `dist` from the plate and height `y` from the axis [m]."""
    z = (-np.asarray(dist, float) + 1j * np.asarray(y, float)) / H
    s = zeta_of(z)
    assert np.all(np.abs(z_of(s) - z) < 1e-9) and np.all(np.abs(s) <= 1.0), "point outside the ideal jet"
    return 1 - np.abs(s) ** 2


def wendland(q): return np.where(q < 2, (1 - q / 2) ** 4 * (2 * q + 1), 0.0)


def probe_reading(y0, H, dp, floor, diameter=None, h_ratio=1.5, nz=None):
    """What the gauge (kernels/probes.cu) reads in the ideal field sampled on the fluid lattice (first layer dp/2 off the
    wall). floor: no fluid below y = 0. diameter: the 13-point area face with the 3-D weight instead of the line gauge."""
    h = h_ratio * dp
    m = int(np.ceil(2 * h / dp)) + 2
    j0 = int(np.floor(y0 / dp))
    d = (np.arange(m) + 0.5) * dp
    y = (np.arange(j0 - m - 2, j0 + m + 3) + 0.5) * dp
    if floor: y = y[y > 0]
    D, Y = np.meshgrid(d, y, indexing="ij")
    P = pressure(D.ravel(), np.abs(Y).ravel(), H).reshape(D.shape)
    if diameter is None:
        w = wendland(np.hypot(D, Y - y0) / h)
        return float((w * P).sum() / w.sum())
    z = (np.arange(-m, m) + 0.5) * dp
    out = []
    for i in range(-2, 3):
        for j in range(-2, 3):
            if i * i + j * j > 4: continue
            r = 0.25 * diameter
            w = sum(wendland(np.sqrt(D ** 2 + (Y - y0 - i * r) ** 2 + (zz - j * r) ** 2) / h) for zz in z)
            out.append((w * P).sum() / w.sum())
    return float(np.mean(out))


def check():
    w = np.linspace(0, 1 - 1e-12, 2_000_001)
    y = (2 / np.pi) * (np.arctanh(w) + np.arctan(w))
    force = 2 * np.trapezoid(0.5 * (1 - w ** 2), y)      # units of rho U^2 H
    assert abs(force - 1) < 1e-5, force                  # momentum balance
    s = zeta_of([-0.001])[0].real / 0.001
    assert abs(s - np.pi / 4) < 1e-4, s                  # known strain rate pi/4 U/H
    assert abs(pressure([3.0], [0.0], 1.0)[0]) < 0.01    # jet far upstream at ambient pressure
    # free surface far downstream lies H/2 off the plate: flux of each outgoing sheet
    assert abs(abs(z_of(np.exp(-1j * (np.pi / 2 - 1e-9))).real) - 0.5) < 1e-6
    return {"force_over_rhoU2H": round(float(force), 6), "strain_rate_H_over_U": round(float(s), 6)}


if __name__ == "__main__": print(check())
