# M1-001: WCSPH hydrostatic tank: run notes

All records come from a real device run: NVIDIA GeForce RTX 3090, CUDA_DEVICE_ORDER=PCI_BUS_ID
CUDA_VISIBLE_DEVICES=1 (ordinal 0 in the process). Figures were measured by this executor (LLM-built
code and analysis); no expert has reviewed them.

## Stated before the run
- Case `cases/hydrostatic/tank_h40.json`: H = 0.1 m, dp = 2.5 mm, 40 particles over the depth, 16 000
  fluid particles. The bundled tank has only 2 particles over its depth, too few for a profile (see the smoke run below).
- Pressure scale ρ0·g·H = 981 Pa. Sample depths 0.25H, 0.5H, 0.75H on the centre column. Tolerance 2% of ρ0·g·d.
- Residual-velocity threshold (planner default): max |u| ≤ 0.01·sqrt(g·H) = 9.9045e-3 m/s at t = 1.5 s.

## Results (head 2516d929cab5b594f00ed202f2e04f7774b6a884)
| record | pressure rel. error at 0.25/0.5/0.75 H | max \|u\| m/s | count/mass | steps | wall s | peak mem |
| --- | --- | --- | --- | --- | --- | --- |
| `run_record.json` (relaxation τ=0.05 s until 1.0 s, then 0.5 s undamped) | +0.28% / +0.42% / +0.56% | 3.26e-5 | 16000→16000, 0.25 kg→0.25 kg | 24 653 | 60.1 | 66 MiB |
| `run_record_no_damping.json` (relaxation off) | +0.28% / +0.42% / +0.56% | 3.26e-5 | same | 24 653 | 60.3 | 66 MiB |
| `bundled_tank_smoke.json` (cases/tank, 0.5 s) | +80% / +6.5% / −18%: not resolvable at 2 particles over the depth | 3.1e-4 | 32→32 | 919 | 0.7 | 34 MiB |

Mass is fixed particle mass times count. Count and mass are equal at start and end, and every particle
stays inside the tank. Relaxation made no measurable difference, because the density is set hydrostatically at the start.
Peak memory is cuMemGetInfo free at context start minus the minimum free observed, so it includes module and context overhead.

## Negative and diagnostic results that changed the design (both from uncommitted builds)
1. With the Zhang low-dissipation limiter on the Riemann p* and plain-average continuity, a bulk
   checkerboard (density alternating 995/1009 kg/m³) grew about 140/s and the run broke 0.1·c0 after 320 steps.
   Adding the Riemann u* pressure-jump term to continuity stopped the blow-up, but with the limiter
   on, particles kept moving at about 0.03–0.05 m/s even under relaxation. Fix: full acoustic dissipation
   (β = 1, `riemann_dissipation_limiter: false`). This is more dissipative than SPHinXsys, which keeps
   the limiter but resets density by summation every advection step. Revisit before dam break.
2. `diagnostic_h1.3_run_record.json` (h = 1.3·dp, β = 1; built from an uncommitted tree, so its revision is
   `-dirty`): pressure +2.2/+2.5/+2.5%, a fail. On a 3D cubic lattice the Wendland C2 gradient moment
   −Σ V z ∂W/∂z is 0.979 at h = 1.3·dp, against 1.0006 at h = 1.5·dp (computed). The discrete
   pressure gradient is therefore about 2% steep. The committed default is h = 1.5·dp. The acceptance criteria were not changed.

## SPHinXsys 2D dam break → this 3D solver
Source: the example page (Dambreak.cpp listing). That page does not state the kernel or h.

Carried over:
- Weakly compressible fluid with linear EOS, c = 10·U_max, U_max = sqrt(2gH) (the page uses 2·sqrt(gH)
  for its own case). Zero background pressure.
- Riemann pressure and density relaxation against dummy wall particles (`PressureRelaxationRiemannWithWall`,
  `DensityRelaxationRiemannWithWall`). Wall pressure is extrapolated from the fluid with the gravity term.
- Gravity as an external acceleration.
- Neighbour (cell-list) update every outer step.

Changed:
- 3D Wendland C2 (α = 21/(16π h³)) with h = 1.5·dp, chosen for 3D lattice consistency (see 2).
- Walls are 3 lattice layers below the floor and outside 4 side walls, covering the 3·dp support.
  The example extends its wall by BW = 4·dp.
- Density: continuity only. There is no `DensitySummationFreeSurface` reset. The u* dissipation is
  corrected for the hydrostatic jump (dP = p_i − p_j + ρ̄ g·(r_j − r_i)), so a fluid at rest does not drift.
- Time stepping: a single rate, symplectic Euler, with a fixed dt = min(0.25·h/(1.1·c0), 0.125·h²ρ/μ,
  0.25·sqrt(h/g)). The step is an error if max |u| > 0.1·c0. The example's dual criteria (advection Dt with acoustic
  sub-steps) are not implemented. Every step rebuilds neighbours, which is the cost of fixing it at one rate.
- Morris laminar viscosity (μ = 1e-3 Pa·s) and switchable velocity relaxation; the example shows neither.

## Residuals
- Dual-criteria stepping and density-summation reset are not implemented. With the limiter off, dissipation is high; dam break (M1 later) must check this.
- Wall model: stationary only, u_w = −u_i. Moving walls are M1 step 2 and extend `Solver::step`.
- Neighbour lists are sized for capacity × max_neighbours (192). Overflow stays an error. Memory is about 2.2 kB per particle at this size (66 MiB for 31 276 particles). This bound was measured at one size only.
