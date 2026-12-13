# Sub-particle-scale parts as component models with ports

The operator (TKontu) decided on 2026-12-13, through the loop manager. Status: **accepted for later.** It does not change the current round's priorities: the scheme fixes (M1-068, M1-069) and the splash case come first.

## Context

Some parts of a lubricated housing are far below any affordable particle spacing:
- orifices and drains;
- thin films on moving parts;
- journal-bearing gaps (10–100 µm, at 10–100 MPa);
- gear-mesh films.

Resolving them with particles is either impossible (bearings would need 10¹²–10¹⁵ particles in a 3D housing) or biased (the resolved drain passes 12 % too much). Engineering practice models them with reduced physics: the orifice law, the Reynolds thin-film equation with cavitation, wall functions and film models.

## Decision

1. **Component interface.** Add a component model with ports to the architecture:
   - **Inlet ports** capture particles arriving at the part and record the mass supplied. This reuses the drain machinery and the mass ledger.
   - An **internal reduced model** computes the flow, losses and state of the part from the supply and the operating conditions.
   - **Outlet ports** emit the flow the part passes, as particles. This reuses the fixed-flow emitter machinery.
   - A **starvation flag** marks a part whose demand exceeds its supply, and the mass ledger stays closed.
2. **Order of instances.**
   - a. **Drain or orifice:** flow = Cd · A · √(2 g h) from the local head. It replaces the resolved orifice in housings, rises with head as decision 0006 requires, and removes the resolution bias. This is the first instance.
   - b. **Wall-shear correction** (wall function) for torque on moving walls, if churning loss is needed.
   - c. **Journal bearing:** Reynolds equation with cavitation (Elrod or JFO), and optionally thermal effects. One-way coupling first (supply → leakage flow), two-way only if needed.
   - d. **Surface film model** for thin films on moving parts. This is the largest item. It changes the physics model, so it needs its own decision before work starts.
3. **Guard against masking.** A sub-model must not hide a bulk scheme defect. Use one only where the physical scale is below the particle spacing, and only after the bulk particle scheme passes its reference and convergence checks (decision 0013). Each instance is validated against its own analytic or published reference, and the resolved-particle result is kept as a comparison where it is affordable.
4. **Provenance and licences.** Reduced models are written from published equations under decisions 0013 and 0014.

## When

Planning starts once the splash case (Leprince 2012) runs to its full simulated time with the current scheme. The planner then adds the interface and instance 2a as backlog items.
