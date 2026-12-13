# Reference-guided scheme: follow proven open-source SPH codes term by term

The operator (TKontu) decided on 2026-12-13, through the loop manager. Basis: about two days of validation rounds (M1-029 to M1-056) in which each failure led to a new scheme investigation. The problems were wall pressure, density drift at walls, liquid entering walls, and the dissipation limiter pushing oil off moving walls. These are problems that mature open-source SPH codes have already solved.

## Decision

1. **References, not re-derivation.** For scheme terms, take the formulation from proven open-source SPH codes and their papers, rather than deriving our own variants. Several projects may serve as references. Name one primary reference family per scheme area so that terms tuned to work together are not mixed. Candidates (confirm each licence at the time of use):
   - SPHinXsys (Riemann scheme and limiter; closest to our current scheme);
   - DualSPHysics (δ-SPH, mDBC walls, moving bodies, inflow and outflow; most validated on gear and splash cases);
   - GPUSPH, PySPH, AQUAgpusph and others where they cover a specific problem better.
2. **Term-by-term map.** For each solver stage, record the reference's formulation with paper and file references, our formulation, and any difference. The stages are kernel, density update, pressure and Riemann term with its limiter, wall treatment (fixed and moving), viscosity, shifting, time step, and inflow and outflow. Keep the map in the repository.
3. **Same inputs, same terms.** Where practical, run small identical setups through the reference and through our solver, and compare term by term: density rate, pressure, and force on the walls. Examples are still water next to a wall and a disc moving past fluid. A mismatch points to the term that is wrong.
4. **Defaults come from the reference.** Adopt coefficients, limiter constants, wall layer thickness and time-step factors from the reference unless a recorded test shows a reason not to.
5. **Licences** (wording set by the operator on 2026-12-13):
   - Any open-source or source-available code, including GPL, LGPL and AGPL, may be read to understand how a problem was solved. The resulting implementation is written independently, not transcribed or closely paraphrased.
   - Code is copied only from permissive licences (for example MIT, BSD-2/3-Clause, Apache-2.0, ISC), keeping the original copyright notice and licence text. For Apache-2.0, any NOTICE file is also carried over, and modified files are marked as changed.
   - Code with no licence, or under a source-available licence (BSL, SSPL and similar), is never copied.
   - The origin of each copied piece (URL, licence, commit) is recorded in `THIRD_PARTY_NOTICES`.

   Independently of copying, record the provenance of every scheme term: reference, paper, version.
6. **Validation stays the judge.** A reference can be wrong; DualSPHysics also overshoots the dam-break peak. Our validation cases decide whether a term is kept. Where references disagree, record both and test.
7. **Cross-check of the engineering case.** Run the Leprince 2012 splash case in a reference code (DualSPHysics) as a time-boxed check. If the reference gets oil into the collector and our solver does not, the gap is in our scheme. If neither does, the problem is the case setup or the resolution.

This decision does not change decision 0012's validation metrics or engineering ladder. It changes how scheme terms are chosen: they are taken from references, not tuned one at a time.
