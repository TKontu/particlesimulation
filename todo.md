# particlesimulation roadmap

## First usable release

An engineer runs a bundled single-rotor sump case, changes the fill height, and sees how the simulated mass reaching a collector changes over the same number of revolutions. Deliver the case, one documented run command and a time series in kilograms. Keep both runs reproducible on one CUDA GPU. The collector result is a simulation baseline until compared with measurements. [Delivery decision](docs/decisions/0003-mvp-delivery.md)

### M0 — Run a case and count its particles

- [x] **M0-001.** Run a small rectangular tank case from the Rust CLI. Launch a CUDA kernel to generate device-resident particle positions and write a run record with particle count and initial liquid mass. Use the same entry point for later simulation steps. [Item and acceptance](backlog/items/M0-001.md)
- [x] **M0-002.** Pass the same device buffers to the fixed-radius GPU neighbour search described in M0-002 on one CUDA device. Compare neighbour identities with an exhaustive host calculation on a small fixture containing occupied and empty neighbour sets. Record device and revision. [Item and acceptance](backlog/items/M0-002.md)

M0 is complete when a fresh checkout can reproduce the tank record and a real GPU run matches the neighbour reference. The current host exposes CUDA devices and a CUDA 12.8 compiler. M0-001 still needs a working Rust toolchain and a reproducible build invocation. The GPU run can be performed there before dedicated GPU CI exists.

### M1 — Measure the first splash

1. **Advance a liquid.** (done R3, PR #7; seen: validation/runs/M1-001/run_record.json) Use one constant-property liquid, fixed spacing, stationary walls and one WCSPH solver. Start from the pressure update, wall treatment and time-step sequence in the [SPHinXsys worked example](https://www.sphinxsys.org/html/examples/example1_2D_dambreak.html). Record which operators and conventions carry over to the 3D tank. Run the hydrostatic tank through the CLI and check the pressure profile against the existing 2% criterion, using a declared pressure scale and sample depths. Check final mass against initial mass. [Item and acceptance (M1-001)](backlog/items/M1-001.md)
2. **Move one body.** (Couette part done R4, PR #11; seen: validation/runs/M1-002/run_record.json. Gear part done R5, PR #13; seen: validation/runs/M1-003/run_record.json.) Add prescribed rotation and no-slip moving-wall interaction. Use the rotating-cylinder Couette case to check velocity profile and torque against the existing 3% criterion. Reuse that motion path for one bundled, simplified gear in a sump. Initialise the liquid outside the rotor and housing solids. Check the initial particle positions against the body geometry and report the realised initial liquid mass for each requested fill height. [Couette part (M1-002)](backlog/items/M1-002.md) · [Gear-in-sump part (M1-003)](backlog/items/M1-003.md)
3. **Run the comparison.** (done R6, PR #15; seen: validation/runs/M1-004/fill_pair/comparison.json, dry_control/run_record.json.) [Item (M1-004)](backlog/items/M1-004.md). Supply a collector that removes each captured particle once. Write cumulative collected mass against simulated time to CSV. Run a dry-collector control and an exercised collector with nonzero capture, then rerun the bundled case with only fill height changed. Retain the two inputs, both curves and their endpoint difference. Bundle the rotor and collector geometry, starting angle, speed ramp, settling time and observation window. Define capture as crossing the collector opening in the collection direction. Exercise a crossing that traverses the opening in one step and a nearby miss. Report captured particle count and mass per particle alongside kilograms so the scale of a small difference is visible.

**MVP acceptance.** (Met R6 for the bundled geometry at 1 mm spacing: 19 mm -> 242 particles / 2.18e-4 kg, 27 mm -> 4 486 / 4.04e-3 kg over 2 revolutions, dry control 0, mass balance exact; see backlog/items/M1-004.md Status. Reproduced exactly from a fresh public clone in R25, M1-008, PR #74; installing the prerequisites on a new machine is untested.) From a fresh checkout with the documented GPU prerequisites, a user can reproduce the comparison without editing code or supplying CAD or rig data. For each run, check remaining liquid plus captured mass against initial mass using a declared tolerance, and report particle count, revolutions, device, elapsed time and peak device memory. Record the observed direction and magnitude of the change, including a negligible difference if that is what the runs show.

## Improve the running case

Keep the first two runs as a regression case. M1-005 refinement (done R7, PR #17). M1-006 (closed R13, decision 0007): not converged, start-up dominated; do not quote gear-sump capture magnitudes until a steady measure exists (seen: validation/runs/M1-006/dp05/run_record_fill19.json). M1-007 performance done R12 (PR #25). Next, per [decision 0007](docs/decisions/0007-validation-and-target-foundations.md) (independent items may run in parallel): [M1-011 filling/draining tank vs Torricelli](backlog/items/M1-011.md) (partial, PR #34: pool, ids, ledger, flooding flag done; Torricelli not met, rerun after the M1-012 scheme decision); [M1-012 dam-break validation](backlog/items/M1-012.md) (partial, PR #43: limiter + delta-SPH passes front speed, fails impact peak and long-run stability; default unchanged); [M1-015 opt-in particle shifting](backlog/items/M1-015.md) (partial, PR #47: shifting opt-in, no scheme reaches the 1.2 s window; stops are wall-adjacent blow-ups); [M1-016 wall treatment](backlog/items/M1-016.md) (partial, PR #49: opt-in Adami wall pressure and wall floor; longest run 0.74 s, next stop is in-fluid negative pressure, impact peak still fails); [M1-017 in-fluid negative pressure and impact overshoot, dam-break rerun](backlog/items/M1-017.md) (partial, PR #55 merged R24: opt-in pressure floor reaches 1.2 s with front pass; impact peak fails in every variant), then rerun M1-011 Torricelli with the chosen scheme; [M1-013 general case schema](backlog/items/M1-013.md) (done R24, PR #52: Boundary interface, N moving bodies, two-body case; existing records reproduce bit-identically on the RTX 3090, seen: validation/runs/M1-013/comparison.json); [M1-018 per-body wall loads](backlog/items/M1-018.md) (done R25, PR #67: force and torque per moving body, single-body records unchanged, seen: validation/runs/M1-018/comparison.json); per [decision 0010](https://github.com/TKontu/particlesimulation/pull/51), the references have reported: [M1-019 pressure-probe audit](backlog/items/M1-019.md) (done, PR #62: no probe or sampling choice brings any scheme into the sensor-1 band; peaks and stop times differ between single runs, cause not isolated) and [M1-020 DualSPHysics reference run](backlog/items/M1-020.md) (done, PR #60: reference also overshoots sensor 1, front passes, also with the M1-019 time treatments); [M1-021 repeatability and resolution of the first impact](backlog/items/M1-021.md) (done R25, PR #76: runs repeat exactly, also across the two GPU models; the sensor-1 peak does not converge towards the band from 5 to 2.5 mm and grows with c0, seen: validation/runs/M1-021/summary.json); [M1-026 pressure impulse of the first impact](backlog/items/M1-026.md) (done R25, PR #78: the impulse misses the measured one too, 1.6-2.0 times the measured median over 88 ms, but does not grow with c0, seen: validation/runs/M1-026/summary.json); [M1-027 first-impact pressure history against the measured band](backlog/items/M1-027.md) (done R25, PR #81: the pressure stays 1.5-1.9 times the measured median from 10 to 88 ms at 5 and 3.33 mm, so the first pulse is not the only error, seen: validation/runs/M1-027/summary.json); [M1-028 DualSPHysics pressure history against the same band](backlog/items/M1-028.md) (done R25, PR #83: undecided, the reference run rings through the band and its probe cannot read the wall, seen: validation/runs/M1-028/summary.json); next on the main path: [M1-029 wall pressure where the answer is known](backlog/items/M1-029.md), in still water (done R25, PR #101: right within 0.3 %, so the excess needs flow, seen: validation/runs/M1-029/still_water/summary.json), and [M1-030 the same under a steady jet](backlog/items/M1-030.md) (done R25, PR #94: no run passes its own steadiness rule; outside it the free jet reads 14-18 % high at the centre, the corner stays open, seen: validation/runs/M1-030/summary.json), before any scheme ranking or tweak; [M1-039 which option makes that high layer](backlog/items/M1-039.md) (done R25, PR #97: no option that could be judged removes it, four have no level, seen: validation/runs/M1-039/summary.json); [M1-041 why that layer reads high](backlog/items/M1-041.md) (done R25, PR #99: the reading is wrong and the push right, because the carried density has drifted from the particle spacing, seen: validation/runs/M1-041/summary.json); [M1-042 how much of the dam-break excess is that reading error](backlog/items/M1-042.md) (done R25, PR #105: undecided by its rules; the probe reads 1.67 times the measured median, the particles push 0.41 times, seen: validation/runs/M1-042/summary.json); [M1-043 where the density drift comes from](backlog/items/M1-043.md) (done R25, PR #106: the mirror velocity in the density equation at the wall, shifting in the rest of the jet, seen: validation/runs/M1-043/summary.json); [M1-047 density equation at walls with the real wall velocity](backlog/items/M1-047.md) (done R25 as an opt-in, PR #114: the false wall pressure in the jet is gone, the dam-break push stays too small, seen: validation/runs/M1-047/summary.json); [M1-052 does that rule let liquid into the walls](backlog/items/M1-052.md) (done R25, PR #120: yes in a long jet, so the rule is not kept; clean in the gear case together with `wall_pressure_non_negative`, seen: validation/runs/M1-052/summary.json); [M1-055 keep the right wall pressure without the leak](backlog/items/M1-055.md) (done R25, PR #133: 40 particles inside instead of 93, still rising; stays an option, seen: validation/runs/M1-055/summary.json); [M1-048 density follows the particle shift](backlog/items/M1-048.md) (waits for the splash case); [M1-014 performance round 2](backlog/items/M1-014.md) (done R25, PR #54 and PR #65: wall-particle lists cut, 1.03-1.46x; opt-in pooled lists run 1e7 particles on one GPU, outputs unchanged, 0-7 % slower, seen: validation/runs/M1-014/step3/above_cap/final_pooled_dam_target_10m.json); [M1-022 pooled lists on full-length runs](backlog/items/M1-022.md) (done R25, PR #69: full-length dam break and tank drain fit the pool, so it is proposed as the default in PR #71, seen: validation/runs/M1-022/comparison.json); [M1-023 repeatable slot order in the tank drain](backlog/items/M1-023.md) (done R25, PR #72: repeated tank runs are identical on one device and binary, seen: validation/runs/M1-023/comparison.json); [M1-024 pooled lists as the default](backlog/items/M1-024.md) (done R25, PR #111: the pool is the default up to 256 neighbours, same results as the stored list, seen: validation/runs/M1-024/comparison.json). Also: M1-010 initial overflow check done (PR #30); [M1-008 fresh-checkout reproduction](backlog/items/M1-008.md) (done R25, PR #74: a fresh public clone reproduces the fill pair exactly, top-level README added, seen: validation/runs/M1-008/comparison.json); [M1-025 peak memory of the second fill in a pair](backlog/items/M1-025.md) (done R25, PR #80: the second fill reports its real peak less 2 MiB, seen: validation/runs/M1-025/comparison.json); [M1-009 steady capture rate per revolution](backlog/items/M1-009.md) (partial R25, PR #95: unresolved, the sump drains so no steady rate exists; all runs fail the end check, seen: validation/runs/M1-009/comparison.json); [M1-038 liquid inside the walls in long gear runs](backlog/items/M1-038.md) (done R25, PR #113: `wall_pressure_non_negative` keeps them dry over 24 revolutions but raises the captured mass 1.2-2.2 times, seen: validation/runs/M1-038/summary.json); [M1-040 liquid supply in the gear case](backlog/items/M1-040.md) (ready, low priority). Per [decision 0012](docs/decisions/0012-literature-based-validation-and-scheme.md), after M1-029: [M1-031 dam-break scores](backlog/items/M1-031.md) (done R25, PR #89: front speed passes, the other three scores fail in every run set of our scheme, seen: validation/runs/M1-031/summary.json); [M1-032 standard scheme stack, one change at a time](backlog/items/M1-032.md) (change 1, density diffusion, not kept, PR #117: the solver stops the fast tank run, seen: validation/runs/M1-032/step1/summary.json; no default changed); [M1-054 which option set passes with the dissipation limiter](backlog/items/M1-054.md) (done R25, PR #129: none of 16 sets; our update order makes sound waves grow, seen: validation/runs/M1-054/summary.json); [M1-060 density rate from the new velocity](backlog/items/M1-060.md) (done R25 as an opt-in, PR #148: it removes the early stop of runs with the limiter; no set passes all checks yet, seen: validation/runs/M1-060/summary.json); [M1-061 viscous torque at the wall and the fast tank's speed rule](backlog/items/M1-061.md) (done R25, PR #145: the gap does not close with finer spacing, the splash case is not affected; speed rule corrected, seen: validation/runs/M1-061/summary.json); [M1-037 before/after checks for it](backlog/items/M1-037.md) (done R25, PR #92, first real use in PR #117); [M1-033 orifice drain to a sink](backlog/items/M1-033.md) (partial R25, PR #103: emitter check passes; discharge coefficient 0.75, 0.72, 0.69 at 5, 10, 20 across against 0.60-0.63, seen: validation/runs/M1-033/summary.json); [M1-044 why the slot drain discharges too much](backlog/items/M1-044.md) (done R25, PR #115: numerical viscosity stays possible, real viscosity does not reproduce the excess, seen: validation/runs/M1-044/summary.json); [M1-053 does the solver's own damping cause it](backlog/items/M1-053.md) (stopped R25 by operator ruling: the drain flow is accepted as a known bias; four times the damping moves Cd by 0.008); [M1-045 box-tank outlets miss shifted particles](backlog/items/M1-045.md) (done R25, PR #108: no particle lost with shifting on, unchanged with it off, seen: validation/runs/M1-045/summary.json); [M1-049 the same drain test for the slot tank](backlog/items/M1-049.md) (low priority, waits for the splash case); [M1-046 memory test on a shared card](backlog/items/M1-046.md) (done R25, PR #149, seen: validation/runs/M1-046/NOTES.md); [M1-034 splash-collector reference data](backlog/items/M1-034.md) (done R25, PR #90: can be simulated with four assumptions, seen: validation/data/leprince_2012/README.md); [M1-050 make the case ready](backlog/items/M1-050.md) (done R25, PR #112: count and return work, but no oil reaches the window at 4 mm, seen: validation/runs/M1-050/summary.json); [M1-051 does the disk throw oil to the window](backlog/items/M1-051.md) (done R25, PR #123: it does not, 0.016 mL in 0.3 s at 2 mm; cause by the rules "cannot be told", the runs point to the limiter at moving walls, seen: validation/runs/M1-051/summary.json); [M1-056 let a sliding wall drag the oil, not push it](backlog/items/M1-056.md) (done R25, PR #131: 2.34 mL at the window in 0.3 s at 2 mm, but thin contact with the disk, seen: validation/runs/M1-056/summary.json); [M1-062 why so little oil stays on the disk](backlog/items/M1-062.md) (done R25, PR #137, not settled: without the two no-suction settings the rim stays wet, but the runs stop before full speed, seen: validation/runs/M1-062/summary.json), [M1-065 the same with the new update order](backlog/items/M1-065.md) (done R25, PR #141: more oil stays, but the 2 mm run stops at 0.162 s, seen: validation/runs/M1-065/summary.json); by operator ruling, scheme terms now come from proven codes ([decision 0013](docs/decisions/0013-reference-guided-scheme.md)): [M1-057 map of our terms to the references](backlog/items/M1-057.md) (done R25, PR #128: [map](docs/research/scheme-term-map.md)), [M1-058 the splash case in DualSPHysics](backlog/items/M1-058.md) (closed R25, PR #144: undecided by its rules, the 2 mm run ended early; oil does reach the window there, 2.0 mL in 0.16 s at 2 mm, seen: validation/runs/M1-058/summary.json), [M1-059 single terms on the same small setup](backlog/items/M1-059.md) (done R25, PR #135: pressure, viscosity and density rate equal within 0.5 %; a density reset pushes liquid out of walls at a price, seen: validation/runs/M1-059/summary.json), [M1-064 density reset in our solver](backlog/items/M1-064.md) (done R25, PR #151: does not cure the stop, oil still gets into walls, seen: validation/runs/M1-064/summary.json); [M1-068 no suction only where there is little oil](backlog/items/M1-068.md) (done R25, PR #158: the 2 mm run still stops, at 0.139 s, seen: validation/runs/M1-068/summary.json); [M1-069 no-penetration correction against oil in walls](backlog/items/M1-069.md) (done R25 as an opt-in, PR #161: keeps oil out, but the 4 mm splash run stopped at 0.130 s, seen: validation/runs/M1-069/summary.json); [M1-072 no particle shifting next to a wall](backlog/items/M1-072.md) (done R26 as an opt-in, PR #168: the 2 mm run still stops, at 0.145 s, and oil clumps at the disk, seen: validation/runs/M1-072/summary.json); then, by operator ruling ([decision 0016](docs/decisions/0016-order-of-wall-and-suction-work.md)): [M1-073 no-slip with a cavitation floor](backlog/items/M1-073.md) (done R26, PR #171: the 2 mm run still stops, at 0.150 s; the floor does nothing, no-slip keeps more oil on the rim, seen: validation/runs/M1-073/summary.json), [M1-074 a whole DualSPHysics-like profile](backlog/items/M1-074.md) (step 1 done R26 as an opt-in, PR #172: holds liquid at rest, fails the turning ring as DualSPHysics does, seen: validation/runs/M1-074/summary.json); [M1-077 its splash runs](backlog/items/M1-077.md) (done R26, PR #175: they stop earlier, 2 mm at 0.080 s, with oil inside the disk, as in DualSPHysics, seen: validation/runs/M1-077/summary.json); next in the ruled order [M1-078 tension control of delta-plus SPH](backlog/items/M1-078.md) (done R26, PR #181: not cured, upsets the force balance, stays off; seen: validation/runs/M1-078/summary.json), by operator ruling now [M1-081 remove and count runaway oil, then 2 mm to 0.30 s](backlog/items/M1-081.md) (done R26, PR #187: reaches 0.30 s, 0.005 % of the oil removed, not a cure; oil in walls and the cover of the dipped rim still miss their limits; seen: validation/runs/M1-081/summary.json) and after it [M1-084 removed against collected oil, removal rate as a check](backlog/items/M1-084.md) (done R26, PR #192: 0.45 % in the M1-081 run; seen: validation/runs/M1-084/reference_2mm.json), [M1-086 why the dipped rim loses oil](backlog/items/M1-086.md) (done R26, PR #190: the bath sinks where the rim enters, a part of the loss; seen: validation/runs/M1-086/summary.json), [M1-088 does the level at the disk decide the cover](backlog/items/M1-088.md) (done R26, PR #195: 47 % with 6 mm more oil, the level is a part; seen: validation/runs/M1-088/summary.json), [M1-089 is the bare rim in DualSPHysics too, and what is the spread of the bath](backlog/items/M1-089.md) (done R26, PR #197: the spread is a fault of our solver, the rim cannot be told; seen: validation/runs/M1-089/summary.json), [M1-090 what makes the bath thinner than the solver thinks](backlog/items/M1-090.md) (R26/A19, running, **main path**), [M1-091 DualSPHysics to 0.30 s at 2 mm with no-penetration](backlog/items/M1-091.md) (R26/A20, running), [M1-085 the same run on to 1.0 s](backlog/items/M1-085.md) (done R26, PR #194: reaches 1.0 s, 0.03 % of the oil removed, no growth; new missed limit: spread of the bath; seen: validation/runs/M1-085/summary.json) and, to prepare the step after it, [M1-079 which wall model without wall particles](backlog/items/M1-079.md) (done R26, PR #177: a map of the true wall; seen: validation/runs/M1-079/summary.json) and [M1-080 that map as an opt-in, with small checks](backlog/items/M1-080.md) (partial R26, PR #188: opt-in, off; the ring passes, still water and the jet fail; seen: validation/runs/M1-080/summary.json), [M1-087 weight beside the wall and a counted guard](backlog/items/M1-087.md) (R26/A16, running), [M1-083 velocity and density follow the shifting](backlog/items/M1-083.md) (planned); by operator ruling beside them [M1-076 does the stop depend on sound speed, time step or shifting](backlog/items/M1-076.md) (done R26, PR #199: none of them cures it, and much of the stop time is chance, seen: validation/runs/M1-076/summary.json); [M1-063 save a run and resume it](backlog/items/M1-063.md) (done R25, PR #139: a resumed run equals one that never stopped, bit for bit, seen: validation/runs/M1-063/summary.json); [M1-066 verdict program and run plan for M1-035](backlog/items/M1-066.md) (done R25, PR #143: one command gives the word, seen: validation/runs/M1-035/stored_4mm.json); [M1-067 oil inside the housing walls in the run record](backlog/items/M1-067.md) (done R25, PR #147, seen: validation/runs/M1-067/summary.json); [M1-035 simulate it](backlog/items/M1-035.md) (blocked on oil in walls, M1-087, on the cover of the dipped rim, M1-091, and on the spread of the bath, M1-090); [M1-036 FZG C-PT gearbox](backlog/items/M1-036.md) (blocked on M1-035). FP32 becomes the default only after a 0.5 mm FP32 check. Product target (decision 0006): large complex 3D housings with fixed-flow supply and drain points and flow paths; near-term items keep geometry general, cases data-driven, supply at a fixed prescribed flow with outflow-driven drains whose outflow rises with liquid head, so hold-up grows only until outflow balances supply and the housing does not flood; a run exceeding the declared maximum hold-up is flagged unrealistic (rulings on PR #20), sizing for 1e6-1e7 particles and stable particle identity. Choose the next change from a specific observation. Before using a small fill-height difference to rank the cases, repeat the pair at finer spacing over the same physical window. Report whether the direction survives and how much the difference moves. If refinement reverses the ranking or shifts it by an amount comparable to the effect, report the ranking as unresolved. If the run is too slow for a user to try another fill level, profile that case. If the curves are repeatable and a catch-pot measurement is available, compare a held-out fill level using the [engineering comparison proposal](docs/decisions/0002-first-engineering-comparison.md). Keep a change when it improves the intended quantity or run cost while the existing checks still pass. Record the result either way.

## Later capabilities

The module plans describe the longer-term design. M2–M7 and the research topics below are options to draw from when a run exposes a need. Their module-wide completion criteria apply when delivering those capabilities. Python bindings, general CAD import, rich output formats and permanently hosted GPU CI can follow the CLI release.

### M2 — Engineering core
Goal: credible oil physics and first gearbox validation.
- [ ] DFSPH + implicit viscosity → fluid_solver
- [ ] Surface tension and adhesion → fluid_solver, materials
- [ ] Oil library with viscosity–temperature model; contact-angle calibration workflow → materials
- [ ] Thermal transport with viscous heating → thermal
- [ ] Provenance tags and source→sink matrix → measurement
- [ ] Gear-data kinematics (ratios, planetary). Compare adapter-generated joint motion with an equivalent prescribed core motion → gearbox adapter for scene
- [ ] FZG C-PT churning torque comparison → validation

**Exit criteria:** Couette viscous heating analytic; droplet contact angle calibrated; FZG C-PT within the module acceptance band; known labelled inputs yield the expected source shares, including untagged mass. Record which engineering quantities have independent experimental support.

### M3 — Gearbox models
Goal: the gearbox-specific capabilities that make results usable in design.
- [ ] Bearing sink elements with hold-up and pumping → bearings
- [ ] Run phases (operate → shutdown → drain) with checkpoint handoff → sector_phases
- [ ] Steady-state detection and confidence intervals → sector_phases, measurement
- [ ] Sector symmetry with validity checks → sector_phases
- [ ] Network coupling one-way, then two-way → network_coupling
- [ ] Mesh-zone sub-model v1 **(R)** → mesh_zone

**Exit criteria:** demonstrate bearing hold-up mass balance and a restart across an operate/shutdown/drain cycle; closed-loop network test converges to analytic steady state; sector vs full-model gauge differences meet the declared equivalence margins; mesh-zone v1 meets acceptance against resolved reference for spur gears.

### M4 — Scale
Goal: industrial-size cases.
- [ ] Static multi-resolution zones → adaptive_resolution
- [ ] Dynamic split/merge → adaptive_resolution
- [ ] Multi-GPU domain decomposition → core_runtime
- [ ] Multi-rate time stepping → fluid_solver
- [ ] Large planetary stage reference case → validation

**Exit criteria:** refinement interfaces pass hydrostatic and dam-break checks; multi-GPU statistically equivalent to single GPU; reference planetary case runs within memory and throughput targets.

### M5 — Wall film **(R)**
Goal: believable drainage on housing walls, ribs and troughs.
- [ ] Standalone film solver on surface meshes → wall_film
- [ ] Particle → film and film → particle transitions → wall_film
- [ ] Integration with adhesion and measurement → wall_film, measurement

**Exit criteria:** Nusselt and Jeffreys benchmarks within acceptance; ribbed-wall drainage matches fine-particle reference and tilted-plate experiment; mass ledger error at round-off level.

### M6 — Air coupling (optional)
- [ ] One-way precomputed air field → air_coupling
- [ ] Two-way coarse LBM coupling → air_coupling

**Exit criteria:** enclosed rotating-disc windage torque within acceptance; measurable effect on high-speed oil distribution documented.

### M7 — Learning and design
- [ ] Run database → learning
- [ ] Bayesian inverse calibration against video and gauges → learning
- [ ] Scalar surrogates with active learning → learning
- [ ] Parametric design loop → learning
- [ ] Learned field previews **(R)** → learning

**Exit criteria:** calibration recovers known parameters on synthetic data; surrogate interval coverage matches nominal; design loop finds known optimum on a toy problem.

---

## Research spikes

Schedule each spike when its inputs exist and its result would change an upcoming decision. Record a negative result and the operating range it rules out.

- [ ] **S1 — SDF fidelity at tooth tips and backlash gaps** → geometry. Investigate when a tooth feature or gap falls outside the measured resolution of the baseline.
- [ ] **S2 — Standalone wall film** → wall_film. De-risks M5 early.
- [ ] **S3 — Resolved mesh-zone references** → mesh_zone. Produces calibration data for M3.
- [ ] **S4 — Scheme handoff WCSPH ↔ DFSPH** → fluid_solver. Measures transients against a single-scheme control once both schemes pass their own benchmarks.
- [ ] **S5 — Learned implicit solver acceleration** → [learned_solver](modules/learned_solver_todo.md). Start only for a measured classical bottleneck. A documented no-go closes the investigation.

---

## Cross-cutting task clusters

### C1 — Verification and validation
- [ ] Before attempting dam-break validation, source the measurements, document channels and uncertainty, and agree on the metric.
- [ ] For physical validation, establish access to reference geometry, operating conditions, measured gearbox output and uncertainty for the first engineering comparison. Record missing inputs and an owner. Compare an independent operating point before claiming predictive use for that quantity.
- [ ] Benchmark catalogue with references and acceptance criteria → validation
- [ ] Experiment ladder E1–E7 planned, instrumented and archived → validation
- [ ] Resolution-convergence procedure for particle spacing → validation
- [ ] Automated validation report → validation

### C2 — Performance
- [ ] At M1, record device, peak memory, particle count, simulated duration and wall time for the single-gear baseline. Set the affordable run budget before selecting an M4 scaling technique.
- [ ] Throughput benchmarks per stage (particles·steps per second) → core_runtime
- [ ] Memory model per particle and per body → core_runtime
- [ ] Profiling hooks and regression thresholds in CI → validation

### C3 — Usability
- [ ] Python case API and examples library → scene
- [ ] CAD-to-case workflow documented end-to-end → scene, geometry
- [ ] Run reports and ParaView templates → measurement

### C4 — Reproducibility and data management
- [ ] Deterministic mode → core_runtime
- [ ] Case hashing and run database → learning
- [ ] Checkpoint/restart → sector_phases, core_runtime
- [x] [M1-082 bulky raw run outputs out of git](backlog/items/M1-082.md) (R26, PR #183 merged)

### C5 — Agentic development workflow
- [ ] Module spec template (physics assumptions, benchmark, acceptance) applied to all modules
- [ ] Each task linked to a test that defines "done"
- [ ] Human review gates for physics model choices and benchmark selection
- [ ] Golden-result regression suite guarding agent-written changes

### C6 — Licensing and attribution
- [x] [M1-070 licence check, manifest and audit](backlog/items/M1-070.md) (R25, PR #153 and PR #154 merged)
- [x] [M1-071 own input files for the DualSPHysics runs](backlog/items/M1-071.md) (R25, PR #159 merged)
- [x] [M1-075 no copyrighted content from publications](backlog/items/M1-075.md) (R26, PR #169 merged; two questions to the operator)
- [x] Attribution file for adapted MIT/Apache code (THIRD_PARTY_NOTICES)
- [ ] Rule: no code copied from LGPL sources; reference-solver use only

---

## Dependency overview

```
core_runtime ─┬─> scene ──> geometry ──> fluid_solver ──┬─> thermal
              │                 │                        ├─> adaptive_resolution
              │             materials ───────────────────┤
              │                                          ├─> wall_film (R)
              │                                          ├─> air_coupling (opt)
              │                                          ├─> mesh_zone (R)
              │                                          ├─> bearings
              │                                          └─> sector_phases
              └─> measurement ──> network_coupling ──> learning
validation harness: starts in M0; registers benchmarks as their modules become runnable
```
