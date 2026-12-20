> LLM-built (R25/A35, item M1-057), not expert-reviewed. Reading only: nothing from the reference codes was built or run, and our solver was not changed.
> Corrected where the tests of [M1-059](../../validation/runs/M1-059/NOTES.md) (R25/A38) showed a statement to be wrong or settled it; these places name M1-059.

# What proven SPH codes do, term by term

How to read it:

- **S** = SPHinXsys, tag `v1.5_update_sycl_2000`. **D** = DualSPHysics, tag `v5.4.0`. Commits, licences and the folders that the short file names stand for are under [Sources](#sources).
- "Ours" is this repository at f98f403.
- Formulas are in our notation: e points from the liquid particle i to its neighbour j, n is the wall normal into the liquid, v_w the wall velocity, c the sound speed, V a particle volume, dW < 0 the kernel slope.
- Results of M1-054, M1-055 and M1-056 come from their branches, which were not merged when this was written. They are unreviewed, and some commits were not yet on GitHub.

## The three questions

### 1. A wall that only slides: does it push the liquid?

**No, in neither code's main formulation. The rule of [M1-056](../../backlog/items/M1-056.md) has the right idea and agrees with SPHinXsys for sliding.**

| | wall velocity | direction used | a flat wall that only slides |
| --- | --- | --- | --- |
| S, Riemann dissipation | 2 (u_i - v_w), v_w of the wall particle | the wall normal n, for the speed and for the force | no push, no drag |
| S, viscosity | 2 (u_i - v_w) | all components | drag only |
| D, pressure | none | - | no push |
| D, laminar viscosity, mDBC no-slip | tangential part of 2 v_w - u_ghost | all components | drag only |
| D, artificial viscosity, mDBC no-slip | the same | the pair line e, approaching pairs only | **a push remains**, see below |
| ours, limiter on | 2 v_w - u_i | the pair line e, approaching pairs only | **strong push** |
| ours, M1-056 rule | 2 v_w - u_i | n for the speed, e for the force | no push, no drag |

- S: `fluid_integration.hpp:221-226`, the same in the newer `acoustic_step_2nd_half.hpp:128-132`. The paper says it too: a one-sided Riemann problem along the wall normal [P1, section 2.3]. The sibling multiphase paper drops the dissipation at walls altogether [P3, eq. 13].
- D: `JSphCpu_mdbc.cpp:400-411` (velocity), `JSphCpu.cpp:988-1012` (viscosity); GPU `JSphGpu_ker.cu:723-748`.
- Ours: `kernels/wcsph.cu:223-236`.
- **How M1-056 still differs from S.** (a) S pushes along n, M1-056 along e with a factor n.e. For oil that hits a wall at 2 m/s, 4 mm spacing, half a spacing away, the S form with our sign is 2.4 times stronger (7300 against 3100 m/s2, pair formulas). (b) S damps the other side: see question 3. Neither matters for sliding.
- **On a curved wall both leave a small push**, because n changes from one wall particle to the next. M1-056 accepted that error in its rules.
- D's artificial viscosity has our fault in a small size: with its usual factor 0.01 the push at rim speed is 255 m/s2 at half a spacing, ours 9300 (pair formulas, 4 mm, c = 100 m/s). For a disk in D, use the laminar viscosity ([M1-058](../../backlog/items/M1-058.md)).
- Our own runs agree so far: with the M1-056 rule the gap at the 4 mm disk closes, and the ring drag is 0.42, 0.75 and 0.90 of the exact value at 4, 2 and 1.5 mm (branch commit 523c02d).

### 2. What keeps liquid out of walls?

**Each code has a safeguard that we do not have.** Neither uses a rule like that of [M1-055](../../backlog/items/M1-055.md).

- **S computes the density again from the particle positions**, walls included, once per advection step (`density_summation.cpp:8-22`, `density_summation.hpp:29-32`). At a free surface it keeps the larger of that value and the rest density. A particle that has crept into a wall with liquid behind it then has too many neighbours, so it gets pressure whatever its speed was: 5 to 12 % too dense at 0.3 spacings deep (kernel sum on a regular lattice, h from 1.5 to 1.3 spacings; first written as 5 to 9 %, corrected by M1-059). A particle without liquid behind it gets none until it is about 0.6 spacings deep or more. Between two resets S uses the same ghost velocity as our old rule (`fluid_integration.hpp:223-224`); the drift it causes is wiped out each time.
- **D uses the real wall velocity in the density rate**, which is exactly our [M1-047](../../backlog/items/M1-047.md) rule (`JSphCpu.cpp:877-886`). For this it offers a separate **no-penetration correction**: a particle that is still closing and nearer than 0.75 spacings to the plane of the first wall layer, so 0.25 spacings above the wall surface, gets its normal velocity mirrored (`JSphCpu.cpp:716-727`, `952-973`). Seen in a run of M1-059: -0.75 m/s became +0.75 m/s. The code also has a softer range, but it compares a distance in metres with a pure number, so at our spacings it is never reached. (First written as: reduced below 1.25 spacings, reversed when very close.) It is off by default.
- **We only integrate a rate.** Liquid that creeps in slowly never builds up density. In the M1-055 jet the particles beyond the plate have a density within 0.1 % of rest, with every rule tried (branch commit 19bd46e). That is what a missing reset would look like, but it has not been tested.
- **A caution:** [M1-043](../../backlog/items/M1-043.md) advised against a reset, because 1 % of density is 25 000 Pa in our jet and the sum is that noisy. On the lattice a liquid particle at the wall already reads 4 to 7 % too dense when it sits between wall particles. S lives with this; whether we can is test 2.
- The M1-055 rule switches between the rules of S and D by distance. At 1.25 spacings it left 6 particles inside instead of 34, but it works on the rate, not on the cause.

### 3. The limiter in the runs that stop

**Our limiter is the one of SPHinXsys. What we left out is what surrounds it, above all the time integration.** The constant 3 and the form come from the same paper in both codes (Zhang, Hu and Adams 2017).

- **Time integration: the best candidate.** S updates the velocity first and computes the density rate from the new velocity (`fluid_integration.hpp:50-61`, `167-196`; same order in [P2, eqs. 13-15]). We compute both rates from the old state and then update both (`kernels/wcsph.cu:361-366`). For pressure waves that is the forward Euler method, which makes them grow unless something damps them. The full dissipation did; the limiter takes it away.
- [M1-054](../../backlog/items/M1-054.md) has the evidence: the tank runs stop on growing pressure waves between the first layers of the jet. A host model of the jet stops at the same steps as the solver, and with the density rate taken from the new velocity it does not stop (growth rate +573 per second becomes -142; branch commit 6b19cc4). This has not been tried in the solver.
- **Density reset:** S has it, we do not. [M1-001](../../validation/runs/M1-001/NOTES.md) already saw a lattice instability with the limiter and no reset.
- **Which pairs are damped.** The paper damps approaching pairs, and so do we. In the code of S the sign works out the other way: its speed jump is positive when a pair separates, so the limiter leaves approaching pairs undamped (`fluid_integration.hpp:190-192` with `riemann_solver.h:93-96` and `neighborhood.cpp:265`). M1-059 followed the pair list that the liquid uses and evaluated the formula: it damps separating pairs only, by exactly as much as ours damps approaching ones. A second function in the same file (`InterfaceState`, `riemann_solver.h:102-116`) has the sign of the paper. Not confirmed by a run of S or by its authors. Do not copy the sign.
- D has no such limiter. It uses artificial or laminar viscosity with density diffusion, and a Verlet or symplectic step.
- The 4.6 % Couette torque error and the 160 mL/s tank are separate matters: free fall alone brings that jet to the speed limit (M1-054 rules).

## Primary family per area

| area | primary | why |
| --- | --- | --- |
| density, pressure and limiter, fixed and moving walls, viscosity, time integration | **S** | our pair formulas come from there; these terms lean on each other and should be taken together |
| shifting | **D** | ours is the same formula; S moves particles only inside the liquid and relies on its density reset |
| inflow and outflow | **S** | its emitter and outflow removal are closest to our emitter and drain |
| kernel | ours stays | a recorded test supports it, see the table |

D is the second opinion everywhere else. GPUSPH and PySPH were opened for licence and version only: no stage needed them.

## The map

File names without a folder are in the main source folders listed under [Sources](#sources). "Records" says what our own runs tell about the difference.

| stage | S (SPHinXsys) | D (DualSPHysics) | ours | difference and records |
| --- | --- | --- | --- | --- |
| **Kernel, smoothing length** | Wendland C2, support 2h, h = 1.3 spacings (`kernel_wendland_c2.cpp:8-45`, `adaptation.h:71`) | Wendland default, cubic optional; h = 1.5 spacings in the template, 1.73 in its dam break (`GenCase_CaseTemplate.xml:14`, `CaseDambreak_Def.xml:13`) | Wendland C2, support 2h, h = 1.5 (`wcsph.cu:135-140`, `wcsph.rs:268`) | **Harmless.** h = 1.3 gave 2.5 % pressure error in still water, 1.5 passed (M1-001). Keep. |
| **Pressure from density** | linear, p = c²(rho - rho0) (`weakly_compressible_fluid.cpp:17-20`) | power law, exponent 7 (`FunSphEos.h:38-46`, template line 10) | linear (`wcsph.rs:356`) | **Harmless** at 1 % density change. |
| **Density rate, liquid pairs** | rho sum V (u_i - u_j).e' dW plus a pressure jump term, never limited (`fluid_integration.hpp:76-79`, `190-194`); e' = -e | the same sum, no pressure jump; optional density diffusion, factor 0.1 (`JSphCpu.cpp:877-886`, `922-940`) | as S, with the hydrostatic part taken out of the jump; optional diffusion as D (`wcsph.cu:261-269`) | Hydrostatic part: **harmless**, still water is right (M1-029). S has no diffusion term, D no jump term: using both, as we may, is our own mix. |
| **Density reset** | from particle positions, walls included, once per advection step; at a free surface max(sum, rho0) (`density_summation.cpp:8-22`, `58-78`, `density_summation.hpp:29-32`). The papers keep the larger of sum and old density instead [P1 eq. 12, P2 eq. 11] | none; diffusion smooths the field | **none** | **Suspect.** Density drifts from spacing at walls and by shifting (M1-041, M1-043); liquid in walls stays at rest density (M1-055). M1-043 advised against a reset because the sum is noisy. |
| **Pressure force, liquid pairs** | mean pressure plus limited dissipation, factor 3 (`fluid_integration.hpp:75`, `192`, `riemann_solver.h:87-96`) | mean pressure only (`JSphCpu.cpp:858-864`) | density-weighted mean plus the same limited term; the limiter is off by default (`wcsph.cu:228-237`, `wcsph.rs:283`) | Weighting: **harmless**. Limiter off: numerical viscosity 570 times the oil's at 4 mm (M1-051). Side of the limiter: see question 3. |
| **Fixed wall, pressure** | per pair: p_i plus the hydrostatic step, never below p_i (`fluid_integration.hpp:105-108`) | DBC: wall density from its own rate, not below rest (`JSphCpu.cpp:1607-1631`). mDBC: taken from a mirror point in the liquid (`JSphCpu_mdbc.cpp:182-209`, `361-392`) | per pair as S but it may fall below p_i; Adami and a floor at zero pressure are opt-in (`wcsph.cu:207-215`) | The floor differs: S limits the step, ours the pressure. The zero floor keeps liquid out of the gear housing (M1-038). |
| **Wall, density rate** | ghost velocity 2 v_w - u_i (`fluid_integration.hpp:223-224`) | mDBC no-slip: v_w (`JSphCpu.cpp:877-886`) | ghost velocity; v_w opt-in (`wcsph.cu:223-225`) | With the ghost velocity and no reset the jet reads 13 % too high at the wall; with v_w liquid enters (M1-047, M1-052). Each code pairs its rule with a safeguard we lack. |
| **Moving wall, dissipation** | only along the wall normal (`fluid_integration.hpp:221-226`) | no such term | along the pair line (`wcsph.cu:229-236`) | **Explains the gap at the disk** (M1-051). M1-056 corrects it. |
| **Moving wall, acceleration** | g - a_w in the wall pressure, always on (`fluid_integration.hpp:105-106`) | the same, mDBC no-slip (`JSphCpu_mdbc.cpp:192-194`) | opt-in (`wcsph.cu:207`) | Small for slow walls; not tested at 1000 rpm. At the rim the wall acceleration is about 90 g. |
| **Viscosity** | 2 mu V dW (u_i - u_j)/r; at walls u_i - u_j = 2 (u_i - v_w) (`viscous_dynamics.hpp:35-53`, `92-115`); central form optional | laminar: the same pair form; default is artificial viscosity (`JSphCpu.cpp:999-1012`) | as S, both forms (`wcsph.cu:238-245`) | Same formula. Harmless for the flow between walls, **not for the torque:** the non-central form reads 38 % too low in steady shear ([M1-118](../../validation/runs/M1-118/shear_torque/NOTES.md)). Do not copy the central wall form of S: at this tag it multiplies by the viscosity twice (`viscous_dynamics.hpp:139-143`). |
| **Shifting** | 0.2 h² times the kernel gradient sum, once per advection step; inside the liquid only, where switched on (`transport_velocity_correction.hpp:38-67`, `.h:72`). Not used in its dam-break example | 2 h \|u\| dt times the gradient; at most 0.1 spacing; faded at the surface, can be off near walls (`JSphShifting.cpp:390-418`, `JSphCpu.cpp:942-950`) | as D plus a clumping term; at most 0.05 spacing; along the surface only (`wcsph.cu:425-439`) | None of the basic forms changes the density with the shift. That makes the 2 % gap in the jet (M1-043). S removes it by the reset, D by its newer "advanced" form (`JSphCpu.cpp:898-920`). |
| **Time integration** | velocity first, then density from the new velocity, in half steps (`fluid_integration.hpp:50-61`, `167-196`) | Verlet, or a two-stage symplectic step (`JSphCpu.cpp:1638-1661`, `JSphCpuSingle.cpp:897-932`) | one evaluation; velocity and density both from the old state (`wcsph.cu:361-366`) | **Best candidate for the stops with the limiter** (M1-054). |
| **Time step** | acoustic 0.6 h/(c + u), advection 0.25 h/u; neighbours and viscosity once per advection step (`fluid_time_step.cpp:23-30`, `fluid_time_step.h:48`, `132`) | 0.2 times the smallest of force and sound limits, variable (`JSphCpu.cpp:2035-2049`, template line 16) | 0.25 h/(1.1 c), fixed (`wcsph.rs:446-449`) | In spacings over c: S 0.78, D 0.30 to 0.35, ours 0.34. The size is not the fault. The two-level step of S saves time. |
| **Inflow** | particles in a feeding zone keep the set velocity and rest density until they leave (`fluid_boundary.cpp:50-59`, `75-90`) | several layers with set or extrapolated state (`JSphCpu.cpp:1571-1587`, `JSphCpu_InOut.cpp:55`) | one layer gets velocity and density once, then it is free (`pool.cu:40-55`) | **Suspect, second to the time integration:** the tank stops start in the first layers below the emitter (M1-054). |
| **Outflow** | removed past a plane (`fluid_boundary.cpp:98-106`) | the same layers, or removal | removed when crossing the opening (`pool.cu:73-102`) | **Harmless.** |

Two results have no explanation in this map: the weak push in the dam-break corner (M1-042) and the high drain flow (M1-044).

## What to test in M1-059

Tests 2 to 5 are done, see the [results of M1-059](../../validation/runs/M1-059/NOTES.md); the list below is the plan as written before them. In this order. Each needs a few thousand particles at most. S is not built here; building it is a decision for the planner. D is installed.

| # | difference | small setup | what shows it |
| --- | --- | --- | --- |
| 1 | Density rate from the old or the new velocity | a periodic block of liquid with one small pressure wave, limiter on, no wall | the wave grows in ours and not in S or D. Then the 55 mL/s tank with the new order |
| 2 | Density reset | (a) still liquid with one layer placed 0.3 spacings into a wall, all speeds zero; (b) the same liquid at rest in its normal place | (a) S should push the layer out and ours not; (b) how much false pressure the sum makes at the wall |
| 3 | Dissipation at a moving wall: force along n or along e | one liquid particle over a flat wall and over the disk: sliding, then approaching | force on the particle: equal for sliding on the flat wall, up to 2.4 times apart for approach |
| 4 | Which pairs the limiter damps | two layers moving together, then apart, at 1 m/s | the sign of the extra force in S. Settles our reading of its code |
| 5 | Wall density rate with a safeguard | one particle drifting slowly into a wall | depth reached: S, D with and without no-penetration, ours with each rule |
| 6 | Feeding zone | the jet of the 55 mL/s tank alone, first layers held at the set state | whether it still stops. Only if 1 does not settle it |

If 1 and 2 hold, take them together with the limiter and the normal rule of M1-056 as one block from S. That needs a recorded decision, because [decision 0012](../decisions/0012-literature-based-validation-and-scheme.md) asks for one change at a time.

**Differences that hurt nothing we measured:** kernel size, pressure law, density weighting of the mean pressure, hydrostatic correction, outflow. The form of the viscosity stood here too; it leaves the flow right but not the torque (M1-118, 2026-12-20).

## Premises of the assignment

1. S handles a sliding wall in its Riemann terms in readable source: **true**. File `fluid_integration.hpp`, velocity of the wall particle (for an elastic wall its time average), normal of the wall particle turned towards the liquid.
2. D 5.4 has mDBC with no-slip for moving bodies: **true** (`JSph.cpp:708-716`; wall velocity and acceleration from the prescribed motion, `JSphCpu.cpp:2229-2233`). Free slip is marked as in development (`DualSphDef.h:459-462`).
3. Our limiter comes from the same paper as that of S: **true for constant and form**, confirmed through P3 (eq. 8 and text), which quotes it. The original paper could not be read. The side it acts on differs in the code of S, see question 3.

## Sources

| code | version read | licence | use here |
| --- | --- | --- | --- |
| [SPHinXsys](https://github.com/Xiangyu-Hu/SPHinXsys) | tag v1.5_update_sycl_2000, commit 64d6069f | Apache-2.0 | source text may be copied with notice; none was |
| [DualSPHysics](https://github.com/DualSPHysics/DualSPHysics) | tag v5.4.0, commit c00d28bc | LGPL-2.1 | read only, formulas in our own notation |
| [GPUSPH](https://github.com/GPUSPH/gpusph) | tag v5.0, commit ec5e7b15 | GPL-3.0 | licence and version only |
| [PySPH](https://github.com/pypr/pysph) | tag 1.0b2, commit 82df33fc | BSD-3-Clause | licence and version only |

Folders. S: `src/shared/`, with `fluid_*`, `density_*`, `viscous_*` and `transport_*` in `particle_dynamics/fluid_dynamics/` (`fluid_boundary.cpp` in its `boundary_condition/`), `acoustic_step_2nd_half.hpp` in `shared_ck/particle_dynamics/fluid_dynamics/`, `riemann_solver.h` and `weakly_compressible_fluid.cpp` in `materials/`, the kernel in `kernels/`, `adaptation.h` in `adaptations/`, `neighborhood.cpp` in `particle_neighborhood/`. D: `src/source/`; the XML template in `doc/xml_format/`, its dam break in `examples/main/01_DamBreak/`. Ours: `kernels/` and `crates/particlesimulation/src/`.

Papers read in full text (open preprints):

- P1: Zhang et al., SPHinXsys, [arXiv 2010.12375](https://arxiv.org/abs/2010.12375).
- P2: Zhang, Rezavand, Hu, dual-criteria time stepping, [arXiv 1905.12302](https://arxiv.org/abs/1905.12302).
- P3: Rezavand, Zhang, Hu, violent multiphase flows, [arXiv 1903.09216](https://arxiv.org/abs/1903.09216).

**Not read:** Zhang, Hu and Adams 2017 (J. Comput. Phys. 335, 605-620), the source of the limiter: no open copy found. Also not opened: English et al. 2022 (mDBC), Adami et al. 2012, Sun et al. 2019. What D does is taken from its code alone.

**Limits.** D was read in its CPU code; the GPU code was compared for the wall velocity, the viscosity and the no-penetration correction only. Forces quoted from pair formulas and the kernel sums were computed by short scripts for a flat wall on a regular lattice, not by a run. Nothing here was confirmed by the authors of the codes.
