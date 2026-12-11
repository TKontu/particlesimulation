# M1-002: rotating-cylinder Couette: run notes

All records come from real device runs on an NVIDIA RTX A2000 12GB (CUDA_DEVICE_ORDER=PCI_BUS_ID,
CUDA_VISIBLE_DEVICES=2 for the main and hydrostatic runs, 4 for the diagnostics), built from code revision
a7d640e39fd6bc2085b7fa68ca6634b155aba74a. The executor measured these figures with LLM-built code and analysis; no expert has reviewed them.

## Stated before the run
Case `cases/couette/couette.json` (see its README): R1 = 10 mm, R2 = 20 mm, ω = 1 rad/s with a 0.02 s ramp,
20 rings across the gap, periodic z over 6 mm, μ = 1 Pa·s, Re = 0.1. Average over t ∈ [0.2, 0.3] s,
radii 12–18 mm, tolerance 3% of ω·R1 for the profile and 3% for the torque.

## Results
| record | profile error / ω·R1 at 12…18 mm | inner T/L error | outer/inner | steps | wall s | peak mem |
| --- | --- | --- | --- | --- | --- | --- |
| `run_record.json` (central viscosity, extrapolated wall, t = 0.3 s): **pass** | −0.23 −0.19 −0.12 −0.10 −0.07 −0.07 −0.05 % | −0.52 % | −1.00002 | 10 667 | 393 | 66 MiB |
| `diagnostic_mirror_run_record.json` (central, mirror wall 2v_w − u_i, t = 0.15 s) | −0.01 … −0.11 % | −0.10 % | −0.99995 | 5 334 | 207 | 66 MiB |
| `diagnostic_morris_run_record.json` (Morris viscosity, extrapolated wall, t = 0.15 s): **fails torque** | −2.3 … −0.45 % | −35.5 % | −1.59 | 2 134 | 64 | 66 MiB |
| `hydrostatic_regression_run_record.json` (M1-001 case, unchanged defaults) | pressure +0.28 / +0.42 / +0.56 %, max \|u\| 3.26e-5 m/s: **pass**, identical to M1-001 | | | 24 653 | 209 | |

Particle count: 45 240 fluid + 13 572 wall = 58 812. Simulated time 0.3 s. The torque is steady from t ≈ 0.05 s (`history`).

## Diagnosis that set the design (negative result)
With the M1-001 Morris viscosity the profile passed, but the inner torque was 35% low and the outer
torque only 3% off. Both wall-velocity rules (mirror, Shepard/Adami, extrapolated) gave the same result,
so the wall rule was not the cause. The Morris pair force (u_i − u_j) is non-central, so it does not
conserve angular momentum. The torque its wall pairs transmit is μ ∂u_θ/∂r, not the shear stress
μ(∂u_θ/∂r − u_θ/r). The analytic ratio of the two is (A − B/R²)/(−2B/R²): 5/8 = 0.625 at R1 and 1.0 at R2.
The measured values were 0.645 and 1.03. The profile does not depend on μ, so it could not show this.
Fix: the central pair form (Monaghan 2005), 2(d+2)·μ·V_j·(dW/dr)/r·((u_i−u_j)·e)·e/ρ_i. It has the same bulk
Laplacian and conserves angular momentum. It needs a smaller viscous step (`viscous_cfl` 0.05; 0.125 blew up within 12 steps).

## Choices
- Axial boundary: periodic z (neighbour search with a minimum-image z, cells tiling the period).
- Wall: rotated dummy-particle rings, 3 layers each side. Inner rings are moved rigidly from the
  prescribed rotation at the start of each step, before the neighbour rebuild. This stays with dummy
  particles instead of the architecture's SDF ghost nodes (a residual, not an architecture change).
- Ghost velocity: `extrapolated` (Morris 1997, v_w − (d_j/d_i)(u_i − v_w), per-wall normals rotated with
  the body). `mirror` (2v_w − u_i) passed equally well (see the diagnostic run).
- Viscosity: `monaghan_central` for this case. Morris remains the solver default, so M1-001 is unchanged.
- Dissipation: Riemann β = 1 (limiter off), as in M1-001. At Re = 0.1 the measured torque shows no bias above 0.5%.
- Torque: the f64 sum of r_wall × F_pair over fluid–wall pairs (pressure and viscous), each fluid thread
  writes its sum and the host adds them, time-averaged over the window.

## Residuals
- On a cubic lattice at h = 1.5dp the central form gives 0.93 of the exact Laplacian (host test `viscosity_forms_…`;
  Morris gives 1.0006). This does not show on the ring lattice here, but it is untested on other lattices (M1-003 gear).
- The wall pressure has no wall-acceleration term (centripetal ρω²R ≈ 0.01 Pa here, negligible; it matters for fast gears).
- Tested only at Re = 0.1 and one resolution, because the run passed and no finer trend run was required.
- Peak memory is about 1.1 kB per particle here (66 MiB for 58 812 particles, including context overhead). The
  per-fluid wall-load buffer adds 96 B per fluid particle.
- The spin-up ramp is linear only, and there is a single moving body (group 1).
