# Reading notes: wall handling and adaptivity (2026-12-13)

Notes by the loop manager (LLM-built) on papers the operator supplied. The papers themselves are copyrighted and are **not** kept in this repository; see the citations. Only short citations and our own summary are recorded here.

## Truong, Yuksel, Watcharopas, Levine, Kirby — "Particle Merging-and-Splitting", IEEE Transactions on Visualization and Computer Graphics, 2021

- **Method:** particles of separate objects that collide are merged into one meta-particle for a time step, then split as an elastic collision that conserves momentum and energy. This prevents inter-penetration without the instability of penalty forces, and couples otherwise incompatible integrators (SPH, FLIP, peridynamics, mass–spring).
- **Fit for our walls: no.**
  - It is graphics-oriented: plausible rather than accurate.
  - The elastic split is the wrong physics for oil at a wall, which needs no-slip and inelastic contact.
  - The authors list no physical friction model and no angular momentum as limitations.
  - Against a fixed wall it reduces to a geometric guard.
- **Useful pointers in its related work.** Rigid-boundary methods that use no wall particles:
  - density maps (Koschier & Bender, 2017);
  - volume maps (Bender et al., 2019);
  - pressure boundaries (Band et al., 2018).

  These are implemented in SPlisHSPlasH (confirm its licence at the time of use, per decision 0013). They are candidate wall models next to semi-analytic walls (decision 0016, item 4).

## Zsolnai-Fehér — "The flow from simulation to reality", Nature Physics 18, 1260–1261 (2022), comment

- An overview of twenty years of graphics fluid simulation: spatial adaptivity, surface-only simulation, diffuse effects (foam, bubbles), cheap surface tension, learned simulators.
- **Relevant to us:** spatial adaptivity, meaning fine particles where detail matters and coarse ones elsewhere. That is the main cost lever for a large housing. The engineering SPH counterpart is adaptive particle splitting and merging; confirm the references before use.
- **Caution:** graphics methods aim at plausibility. Anything taken from them still has to pass our validation cases (decision 0012).
