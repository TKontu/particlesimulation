> Provenance: LLM-built literature research (Claude Research), commissioned by the operator (TKontu) on 2026-12-12. Not expert-reviewed. DOIs marked unverified were not checked.

# SPH oil flow validation references

Dec 12, 2026 · @Tuomo

Start with the TUM FZG C-PT gearbox (Liu et al. 2018, open access) for oil distribution and churning loss, and with Leprince et al. 2012 for splash flow into a collector. Treat raw dam-break peaks as untrustworthy in WCSPH and score pressure impulse instead. Build your own orifice-drain case, because no published SPH Cd benchmark exists. Use the standard δ-SPH, shifting and Adami-wall stack with the true oil viscosity.

How to read the citations: a DOI given without a flag was confirmed during this research, either on the publisher page, a repository record, or a doi.org redirect to the matching article. Items marked **unverified** or **not confirmed** have a correct title and venue but a DOI or detail that could not be checked. No raw datasets are published for any gearbox case; every number must be digitised from figures or requested from the authors.

## Ranked validation cases

Ranked by suitability as a first engineering validation for an SPH gearbox-oil code: geometry availability, measurement quality, repeatability and openness. Difficulty is for a new GPU WCSPH code.

| Rank | Case | Quantities measured | Data access | Difficulty | Relevance to gearbox oil |
| --- | --- | --- | --- | --- | --- |
| 1 | [FZG C-PT dip-lubricated gearbox, Liu et al. 2018](https://www.mdpi.com/2075-4442/6/2/47/htm) | High-speed images of oil distribution (0.9–2.1 m/s, 3 oils); churning loss at 10.5–20 m/s (10-run mean ± SD) | Open access; full gear geometry and oil data in tables; digitise loss plot | Medium (gear pair, 1 mm particles, \~10 s runs) | Very high; already used by nanoFluidX, SPHinXsys and DIVE |
| 2 | [Splash flow rate onto casing walls, Leprince et al. 2012](https://doi.org/10.1155/2012/365414) | Oil flow rate through a wall window into a collector vs speed, immersion, gear/disc geometry | Open access (Advances in Tribology) | Low–medium (single gear or disc) | Very high: direct analogue of catch pots and troughs |
| 3 | [Single gear churning with housing, Changenet & Velex 2007/2008](https://core.ac.uk/download/357545066.pdf) | Churning torque vs speed, immersion, viscosity, flange/deflector clearances | 2008 paper open on CORE; 2007 paper paywalled (ASME) | Low–medium | High: torque on a single rotating body |
| 4 | [FZG parameter study, Hildebrand et al. 2024](https://doaj.org/article/deff89a4c22b48e3ab91c1d189e758a0) | No-load loss torque vs speed, immersion, rotation direction; wetted area | Open access | Medium | High: tests trends, not just one point |
| 5 | [FZG with guide plate, Hildebrand et al. 2022](https://link.springer.com/content/pdf/10.1007/s10010-021-00523-5.pdf) | High-speed images (3000 fps) at 2.1, 7, 10 m/s | Open access | Medium | High for routing hardware; qualitative only |
| 6 | [Chalmers gearbox, Ji et al. 2018](https://research.chalmers.se/en/publication/503745) / [Mastrone et al. 2020](https://research.chalmers.se/en/publication/517692) | PIV velocity fields in the sump, aeration, torque | Paywalled; data on request (Chalmers) | Medium–high | Medium–high: only case with velocity fields |
| 7 | [Tank drain through orifice (own construction)](https://www.usbr.gov/tsc/techreferences/mands/wmm/chap02_08.html) | h(t), Cd vs resolution | Analytical (Torricelli) plus Cd ≈ 0.61 | Low | High for head-driven drains |
| 8 | [Lobovský et al. 2014 dam break](https://arxiv.org/pdf/1308.0115) | Wall pressure (4 sensors, 20 kHz, 100 repeats), percentiles, impulse | arXiv preprint; data URL in paper currently unreachable | Low | Medium: numerics check, not oil physics |
| 9 | [SPHERIC Test 2 (Kleefsman/MARIN dam break with box)](https://www.spheric-sph.org/tests/test-02) | Water heights, pressures on the box | Direct zip download | Low–medium (3-D) | Medium: 3-D splash on an obstacle |
| 10 | [Venturi meter, Sigalotti et al. 2023](https://pmc.ncbi.nlm.nih.gov/articles/PMC10692172) | Centreline velocity and pressure, 10–25 L/min | Open access | Low–medium | Medium: inlet/outlet BC check |
| 11 | [Oil jet on single gear, Massini et al. 2017](https://flore.unifi.it/handle/2158/1208952) | Torque loss vs jet angle and distance, oil flow, temperatures, jet imaging | Paper paywalled; [PhD thesis open](https://flore.unifi.it/retrieve/e398c37b-dbae-179a-e053-3705fe0a4cff/Phd_thesis_Massini_final.pdf) | High (high speed, jet + gear) | Medium–high for jet supplies |
| 12 | [Planetary churning, Boni et al. 2017](https://www.jstage.jst.go.jp/article/jamdsm/11/6/11_2017jamdsm0079/_article) | Churning loss vs speed, temperature, level, planets | Free access | High | Medium |

Not ranked because they hold no measured data: Keller et al. 2019 SPH jet study (analytical comparison) and the MPS gearbox papers (mostly simulation).

## Q1. Gearbox and rotating-machinery oil benchmarks

The best-documented, most reusable gearbox benchmark is the TUM FZG no-load rig with type C-PT gears, because the geometry, oils, operating points, high-speed images and churning-loss data are published in an open-access paper, and several SPH codes (Liu et al. 2019, nanoFluidX, SPHinXsys) have already been compared against it.

### FZG C-PT dip-lubricated spur gearbox (TUM, Munich)

- [Liu, Jurkschat, Lohner, Stahl (2018), Lubricants 6(2):47](https://www.mdpi.com/2075-4442/6/2/47/htm), DOI [10.3390/lubricants6020047](https://doi.org/10.3390/lubricants6020047). Open access (CC BY). Geometry is in Table 1: centre distance 91.5 mm, z = 16/24, mn = 4.5 mm, b = 14 mm, tip diameters 82.5/118.4 mm. Oils FVA2/3/4 (ISO VG 32/100/460) with density and viscosity at 40 and 100 °C. Pinion immersion 9 mm, 40 °C sump, 240–5225 rpm (0.9–20 m/s).
  - Measured: high-speed camera images (about 5000 fps) of oil distribution at 0.9, 1.4 and 2.1 m/s for all three oils; churning power loss for FVA3 at 10.5, 15.7 and 20 m/s, each the mean of ten runs with standard deviation (plot only, torque meter ±0.1 % of 10 N·m).
  - Access: download the paper; digitise Figure 7 for loss values. Raw data is not published.
- [Liu, Jurkschat, Lohner, Stahl (2017), Tribology International 109:346–354](https://doi.org/10.1016/j.triboint.2016.12.042), DOI 10.1016/j.triboint.2016.12.042. Finite-volume CFD against FZG images and churning loss (paywalled).
- [Liu, Arfaoui, Stanic, Montigny, Jurkschat, Lohner, Stahl (2019), Proc. IMechE Part J 233(1):74–86](https://journals.sagepub.com/doi/10.1177/1350650118760626), DOI 10.1177/1350650118760626 (online 2018). The first SPH (nanoFluidX) study on the same rig: oil distribution and churning loss. SPH was reported as weaker at low speed and better above about 10 m/s ([DFG project 389373218 results](https://gepris.dfg.de/gepris/projekt/389373218/ergebnisse)).
- [Hildebrand, Liu, Paschold, Lohner, Stahl (2024), Engineering Science and Technology, an Int. J. 53:101661](https://doaj.org/article/deff89a4c22b48e3ab91c1d189e758a0), DOI 10.1016/j.jestch.2024.101661 (open access). One untuned numerical setup across speed, immersion depth and rotation direction, compared with experiments and analytical models. Analytical models underestimate magnitude but follow trends.
- [Hildebrand, Dangl, Sedlmair, Lohner, Stahl (2022), Forschung im Ingenieurwesen 86:395–408](https://link.springer.com/content/pdf/10.1007/s10010-021-00523-5.pdf), DOI 10.1007/s10010-021-00523-5 (open access). Same housing (260 × 171 × 56 mm) with an oil guide plate; high-speed images at 3000 fps at 2.1, 7 and 10 m/s, FVA3, 13.5 mm immersion. Loss torque was too small to measure here, so it is a qualitative oil-routing case.
- [FVA 857 II project page](https://www.mec.ed.tum.de/en/fzg/projects/current-projects/fva-857-ii-cfd-simulation-practical-gearboxes/) (TUM FZG, started 2023). Goal is an SPH guideline for practical gearboxes validated against FVA 857 I data. Results are reserved for FVA members, so treat as not open.
- SPH comparisons on this rig: [Deshpande et al. (2019), SAE 2019-01-0348](https://saemobilus.sae.org/content/2019-01-0348) (nanoFluidX churning loss, paywalled); [Yu, Wu, Haidn, Hu (2025), arXiv:2512.09904](https://arxiv.org/html/2512.09904v1) (SPHinXsys, GPU, churning torque at 60/90/120 °C within experimental scatter); [DIVE gearbox validation note](https://www.divecae.com/blog/gearbox-validation) (vendor, losses at 10.5/15.7/20 m/s, no error numbers).

### Chalmers gearbox with PIV (Gothenburg)

- [Ji, Stanic, Hartono, Chernoray (2018), Tribology International 127:47–58](https://research.chalmers.se/en/publication/503745), DOI 10.1016/j.triboint.2018.05.034. Multiphase SPH, nine runs (three oil levels × three Reynolds numbers), compared with PIV velocity fields and aeration (bubble sizes) in the sump. Some velocity discrepancies remain.
- [Mastrone, Hartono, Chernoray, Concli (2020), Tribology International 151:106496](https://research.chalmers.se/en/publication/517692), DOI 10.1016/j.triboint.2020.106496. FVM (OpenFOAM) against torque and PIV on the same rig. Good agreement on torque and vortices.
- Data: PIV fields are in figures only. Request from the Chalmers group (Chernoray). This is the only gearbox case with measured velocity fields under the free surface.

### ECAM / INSA Lyon (Changenet, Velex, Ville): churning and splash flow rates

- [Changenet & Velex (2007), J. Mechanical Design 129(1):128–133](https://doi.org/10.1115/1.2403727), DOI 10.1115/1.2403727. Single gears and gear pairs, churning torque vs speed, immersion, viscosity; the standard dimensionless churning-loss correlation (Reynolds- and Froude-number based).
- [Changenet & Velex (2008), J. Mechanical Design 130:062603](https://core.ac.uk/download/357545066.pdf), DOI 10.1115/1.2900714 (open preprint on CORE). Housing 380 × 260 × 100 mm with movable flanges and deflectors; seven spur gears (m = 1.5–5 mm), h/Rp ≈ 0.5, 1000–7150 rpm, three oils 48–320 cSt; churning torque by contactless strain gauge (±0.002 N·m). The best source for a single partially immersed gear with known housing clearances.
- [Leprince, Changenet, Ville, Velex (2012), Advances in Tribology 2012:365414](https://doi.org/10.1155/2012/365414), open access. Oil flow rate splashed onto casing walls, measured with an adjustable window feeding a collection tank placed at several positions, for a single spur gear or disc vs speed, geometry and immersion. This is the closest published analogue to your catch-pot and trough problem.
- [Boni, Neurouth, Changenet, Ville (2017), JAMDSM 11(6):JAMDSM0079](https://www.jstage.jst.go.jp/article/jamdsm/11/6/11_2017jamdsm0079/_article), DOI 10.1299/jamdsm.2017jamdsm0079 (free access). Planetary set churning loss vs speed, temperature, level, number of planets; oil-ring formation.
- Neurouth et al. (2017), J. Tribology 139(6):061104 (splash-lubrication flow-rate model and experiments). Cited by Hildebrand et al. 2022; DOI not confirmed here, so mark **unverified**.
- [Seetharaman & Kahraman (2009), J. Tribology 131:022202](https://next.sciencegate.app/document/10.1115/1.3085942), DOI 10.1115/1.3085942. Gear-pair churning loss experiments (Ohio State), widely used as a model-validation set.

### Single rotating disc or gear (simplest canonical case)

- Boness (1989), "Churning losses of discs and gears running partially submerged in oil", ASME International Power Transmission and Gearing Conference, Chicago. Smooth discs and gears, torque vs speed and immersion. No DOI found; the proceedings are hard to get, so mark **unverified access**.
- Changenet & Velex 2007/2008 and Leprince et al. 2012 (above) include discs or single gears and are the most accessible sources. Leprince 2012 is open and gives both torque-side context and splash flow rates.
- [Murthy, Lippert, Beck (2025), arXiv:2511.00496](https://arxiv.org/html/2511.00496v1) compares FVM, PreonLab and MESHFREE on three cases: FZG oil distribution (Liu 2018), single-gear torque from Mauz's 1988 Stuttgart thesis (47 teeth, 868 rpm, 480 × 300 × 110 mm, three oils), and grease. Useful as a recent independent code comparison; Mauz's thesis itself is a print dissertation.

### Oil jet impingement on gears

- [Keller, Braun, Wieth, Chaussonnet, Dauch, Koch, Schwitzke, Bauer (2019), J. Tribology 141(7)](https://dissem.in/p/115459277/smoothed-particle-hydrodynamics-simulation-of-oil-jet-gear-interaction1/), DOI 10.1115/1.4043640. SPH (KIT ITS) of oil jet on a rotating spur gear; single vs multiphase, three jet inclinations. Compared mainly with analytical jet-gear kinematics.
- [Keller, Kromer, Cordes, Schwitzke, Bauer (2020), Aeronautical Journal 124(1279):1301–1317](https://www.cambridge.org/core/product/F0A04E97567509CF1BD75C82CA29CAAE/core-reader), DOI 10.1017/aer.2020.44. VOF study, 21 cases; states experimental validation is still pending.
- [Massini, Fondelli, Facchini, Tarchi, Leonardi (2017), ASME GT2017-64703](https://flore.unifi.it/handle/2158/1208952), DOI 10.1115/GT2017-64703. Univ. Florence rig: single spur gear, jet angle and distance varied, torque loss, oil mass flow, temperatures, high-speed imaging. The [Massini PhD thesis](https://flore.unifi.it/retrieve/e398c37b-dbae-179a-e053-3705fe0a4cff/Phd_thesis_Massini_final.pdf) is openly downloadable and holds more detail.
- [Liu, Link, Lohner, Stahl (2019), Proc. IMechE Part C 233(21–22):7412–7422](https://gepris.dfg.de/gepris/projekt/389373218/ergebnisse): FZG injection-lubrication CFD (DOI not confirmed here).
- Classic kinematics: Akin, Mross, Townsend (1975), J. Lubrication Technology, DOI 10.1115/1.3452576 (jet impingement depth model, used as an analytical check).

### MPS and other particle gearbox studies

- [Shen et al. (2023), Lubricants 11(12):520](https://mdpi.com/2075-4442/11/12/520) and Liu, Wei, Zhou, Xie (2023), Lubrication Science 35(8):596–615 use MPS (Particleworks) for spiral-bevel and reducer splash lubrication. Mostly simulation with limited quantitative measurement; useful as practice examples, weak as validation data. No specific "Ji et al. MPS gearbox" paper could be identified; the Ji et al. 2018 paper above is SPH.

### Consensus

- Churning loss is reproducible to within about ±10–20 % by FVM and SPH at moderate to high speed; the trend with immersion and speed is robust. Measured losses carry several-percent run-to-run scatter, so compare against the scatter band, not a single value.
- Oil distribution comparisons are almost always qualitative (images). Quantitative routing data (flow into a collector) exists mainly from the Lyon group (Leprince 2012, Neurouth 2017).
- SPH needs 1 mm or finer particles for FZG-size gears, and loss accuracy degrades at low speed (below about 2–5 m/s) where viscous films dominate.

### Open issues

- Low-speed churning, where SPH underpredicts or is noisy; aeration and foaming; temperature-dependent viscosity in the mesh.
- Splitting measured loss into churning, squeezing and windage. Rigs subtract bearing and seal drag differently.
- No public raw datasets: every benchmark above requires digitising figures or asking the authors.

## Q2. Dam-break impact pressure in WCSPH

A first-impact peak several times the measured value, growing with c0, is documented WCSPH behaviour: the unfiltered peak is bounded by the water-hammer pressure ρ·c0·U rather than by the physical (air-cushioned, finite-sensor) peak, so the raw peak is not a fair validation metric. Validate on pressure impulse, filtered or band-limited pressure, and the experimental percentile band instead.

### The benchmark itself

- [Lobovský, Botia-Vera, Castellana, Mas-Soler, Souto-Iglesias (2014), J. Fluids and Structures 48:407–434](https://arxiv.org/pdf/1308.0115), DOI 10.1016/j.jfluidstructs.2014.03.009 (open preprint arXiv:1308.0115). Tank 1610 × 600 × 150 mm, H = 300 and 600 mm, 100 repetitions each, Kulite XTL-190 sensors with 4.2 mm sensing diameter at 3, 15, 30 and 80 mm above the bed, sampled at 20 kHz.
  - H = 300 mm, sensor 1 peak: median 91.4 mbar, 2.5–97.5 % band 75–131 mbar. H = 600 mm: median 185.7 mbar, band 161–344 mbar.
  - Pressure impulse is more repeatable than the peak. For H = 300 mm the median impulse is 5.15 mbar·s.
  - Data: the paper says videos, MATLAB figures and pressure records were posted at canal.etsin.upm.es/papers/lobovskyetaljfs2013/. That URL did not respond when checked on 12 Dec 2026, so **access unverified**; ask the CEHINAV group (UPM) if it stays down. The percentile tables in the paper are enough for a band comparison.
- Naming note: [SPHERIC Test 2](https://www.spheric-sph.org/tests/test-02) is the 3-D MARIN dam break with a box obstacle ([Kleefsman et al. 2005, J. Comput. Phys. 206:363–393](https://www.marin.nl/en/publications/a-volume-of-fluid-based-simulation-method-for-wave-impact-problems), DOI 10.1016/j.jcp.2004.12.007), not Lobovský. Its zip (geometry, water heights, pressures, Excel) downloads directly from the SPHERIC page.

### Why the peak overshoots and scales with c0

- [Pilloton, Bardazzi, Colagrossi, Marrone (2022), Eur. J. Mech. B/Fluids 93:65–92](https://iris.cnr.it/retrieve/daaaad79-e7af-4d00-a3a9-741064ac832d/prod_465487-doc_190880.pdf), DOI 10.1016/j.euromechflu.2022.01.002. In δ-SPH sloshing, pressures below about 1.4–2 bar (ship scale) were insensitive to c0; above that, peaks are bounded by the water-hammer limit ρc0U and so depend on c0. SPH rise times were about 7× longer than measured, partly from 9 kHz output sampling.
- [Sun, Pilloton, Antuono, Colagrossi (2023), J. Comput. Phys. 483:112056](https://iris.cnr.it/retrieve/d5c2da8c-839e-46ed-90ec-df3c26a61595/prod_481025-doc_197692.pdf), DOI 10.1016/j.jcp.2023.112056. δ+-SPH dam break against Lobovský P1. Adds an acoustic damper term; probe signals were deliberately unfiltered and not area-averaged. Oscillations at P1 grow with resolution. Uses c0 = 20√(gH) and quotes a minimum c0 > 17.3√(gH) from a potential-flow peak estimate of about 3ρgH.
- [Marrone, Colagrossi, Di Mascio, Le Touzé (2015), J. Fluids and Structures](https://www.iac.cnr.it/prediction-energy-losses-water-impacts-using-incompressible-and-weakly-compressible-models), DOI 10.1016/j.jfluidstructs.2015.01.014. WCSPH vs incompressible level-set on impacts; energy lost at impact goes partly into acoustic waves.
- Order of magnitude for H = 600 mm with c0 = 20√(gH) ≈ 48 m/s and front speed U ≈ 2√(gH) ≈ 4.9 m/s: ρc0U ≈ 2.3 bar against a measured median of 0.19 bar. The real SPH overshoot is lower because the front is not planar and the kernel smears it, but this explains why the peak tracks c0.

### How published SPH work measures and scores pressure

| Practice | What groups do | Sources |
| --- | --- | --- |
| Probe definition | Kernel (Shepard-normalised) average of fluid particles at a fixed point near the wall, wall particles excluded; or average wall-normal force over a line as wide as the kernel support | [Jančík & Hyhlík 2021](https://acm.kme.zcu.cz//article/view/643/577); [Lipari 2025](https://spheric2025.upc.edu/wp-content/uploads/2025/05/2025_SPHERIC_Extended_Abstract_Lipari.pdf) |
| Sensor area | Lobovský sensor is 4.2 mm diameter. Averaging the SPH signal over an equivalent area (or at least one kernel support) is the fair match; Sun et al. 2023 show raw point values | Lobovský 2014; Sun 2023 |
| Time filtering | Gaussian time filter in post-processing (Jančík); wavelet filter that removes the acoustic band set by c0, resolution and tank size (Meringolo 2017); or an in-solver acoustic damper (Sun 2023) | see links |
| Sampling | Experiments at 20 kHz. Output SPH probes at least that often; 9 kHz output inflated rise times in Pilloton 2022 | Lobovský; Pilloton |
| c0 | 10× max velocity (Jančík; SPHinXsys gearbox work) or 20√(gH) (Sun 2023); state it and run a c0 sweep | as above |
| Diagnostics | Fourier spectra of probe signals separate flow (low frequency) from acoustic and particle-scale bands near c0/(4h) | Lipari 2025 |

- [Meringolo, Colagrossi, Marrone, Aristodemo (2017), J. Fluids and Structures 70:1–23](https://iris.cnr.it/handle/20.500.14243/329693), DOI 10.1016/j.jfluidstructs.2017.01.005. The standard reference for filtering acoustic components out of WCSPH pressure.
- [Jančík & Hyhlík (2021), Applied and Computational Mechanics 15(2)](https://doi.org/10.24132/acm.2021.643), DOI 10.24132/acm.2021.643 (open). WCSPH against Lobovský with kernel-averaged virtual sensors and Gaussian time filtering; P1 still overpredicted.
- [Lipari (2025), SPHERIC Barcelona abstract](https://zenodo.org/records/14743217), DOI 10.5281/zenodo.14743217, and Lipari & Colagrossi (2022), "Dam break flow benchmarks: quo vadis?", DOI 10.5281/zenodo.6391457 (cited by Lipari 2025; PDF on Zenodo). A high-resolution 2-D dam-break SPH dataset is at DOI 10.4121/c.5353691 (4TU.ResearchData, cited by Lipari 2025; landing page not checked).

### Fair metrics for WCSPH vs measured impact

1. **Pressure impulse** (time integral over the impact event, minus hydrostatic): insensitive to c0 and the most repeatable experimentally.
2. **Peak of the filtered or area-averaged signal**, compared against the experimental 2.5–97.5 % band rather than the median alone.
3. **Arrival time and the post-impact quasi-steady pressure** (the shoulder after the spike): both are robust in WCSPH.
4. **Statistics for repeated events** (sloshing, splash): peak-over-threshold counts, exceedance curves, averages of the largest k peaks (Pilloton 2022).
5. **Rise time**: report it but do not score on it; WCSPH single-phase models get it wrong by large factors.

### Consensus and open issues

- Consensus: raw first-impact peaks from single-phase WCSPH are not physical; c0 sweep plus impulse is the accepted fair check. Agreement is good up to the first impact; after the plunging jet traps air (t√(g/H) > 6 in Sun 2023), single-phase models diverge.
- Open: no agreed standard filter or sensor-area definition, so published "agreement" is hard to compare across codes. For your oil housings, wall impact peaks matter less than flow routing, so use dam break mainly to check front speed, impulse and the absence of spurious pressure noise.

## Q3. Free outflow, drains and inflow boundaries

No widely cited SPH benchmark reports discharge-coefficient error against Torricelli or orifice experiments, so you will have to build this case yourself; the open-boundary literature (Tafuni 2018, Lastiwka 2009, Federico 2012, Ferrand 2017, Negi 2020) covers channels, pipes and wakes, not head-driven drains.

### Tank draining and orifice discharge

- "Numerical Simulation of Tank Discharge Using Smoothed Particle Hydrodynamics", Applied Mechanics and Materials 553:168–173 (2014), DOI [10.4028/www.scientific.net/AMM.553.168](https://www.doi.org/10.4028/www.scientific.net/AMM.553.168). 2-D WCSPH falling-head discharge compared with the analytical solution. Authors and Cd error not visible on the landing page, so **details unverified**.
- [Sigalotti, Alvarado-Rodríguez, Aragón et al. (2023), Scientific Reports](https://pmc.ncbi.nlm.nih.gov/articles/PMC10692172), DOI 10.1038/s41598-023-48520-8 (open). Modified DualSPHysics with LES through a Venturi meter, compared with experiments at 10–25 L/min. Velocity RMSE 4.3–7.1 %, pressure 1.4–6.8 %. The finest run has roughly 19 particles across the 6 mm throat (my estimate from the stated h). Inlet with prescribed density and velocity; non-reflecting outflow zone plus buffer reservoir.
- [Chatzoglou & Liakopoulos (2025), Water 17(2):152](https://mdpi.com/2073-4441/17/2/152), DOI 10.3390/w17020152 (open). DualSPHysics sluice gate and weir; mDBC walls with laminar + SPS turbulence gave correct discharge, other combinations did not.
- Reference value for your own case: a sharp-edged, fully contracted orifice has a contraction coefficient of about 0.61 ([USBR Water Measurement Manual, ch. 2](https://www.usbr.gov/tsc/techreferences/mands/wmm/chap02_08.html)); the coefficient shifts with wall proximity and approach velocity.

**Recommended verification case (my construction, not from a paper):** a cylindrical tank with a sharp-edged bottom orifice, d/D ≤ 0.1, draining to atmosphere. Compare h(t) to Torricelli with Cd as the single fitted parameter; the code passes if the fitted Cd lands at 0.60–0.63 and stays constant as h falls. Run 5, 10, 20 and 40 particles across the orifice. Expect Cd to be overpredicted at coarse resolution because the vena contracta is under-resolved; 15–20 particles across is a reasonable starting target, consistent with the Venturi result above.

### Boundary treatment for outlets

| Situation | Treatment | Key references |
| --- | --- | --- |
| Drain to atmosphere (free-falling jet) | No open BC needed. Let particles fall through the opening and delete them at a sink plane a few h below, where the jet is supercritical and cannot send information back | Practice in DualSPHysics, PreonLab and nanoFluidX gearbox models |
| Drain into a pipe or sump with back-pressure | Buffer layer at least one kernel radius deep; prescribe pressure (density from EOS), extrapolate velocity from mirrored ghost nodes | Tafuni 2018; Negi 2020 |
| Long outlet where waves reflect | Characteristic (Riemann-invariant) or hybrid do-nothing outlet | Lastiwka 2009; Negi 2020; Ferrand 2017 |
| Recirculating flow at the outlet | Unresolved in SPH; extend the domain so backflow does not reach the boundary | Vacondio et al. 2021 grand challenges |

- [Tafuni, Domínguez, Vacondio, Crespo (2018), CMAME 342:604–624](https://air.unipr.it/bitstream/11381/2850222/2/1-s2.0-S0045782518303906-main%20%281%29.pdf), DOI 10.1016/j.cma.2018.08.004 (open manuscript). DualSPHysics buffer layers; values at ghost nodes by first-order corrected interpolation plus a Taylor term. Inlet: velocity and depth imposed, density extrapolated. Validated on cylinder wake (St within about 1 %), open channel (under 1 % velocity error at H/100) and waves. Open-boundary cost about 13 % of runtime.
- [Lastiwka, Basa, Quinlan (2009), Int. J. Numer. Meth. Fluids 61(7):709–724](https://research.universityofgalway.ie/en/publications/permeable-and-non-reflecting-boundary-conditions-in-sph-4/) (DOI not shown on the repository page; **unverified**). Characteristic-based permeable boundaries.
- Federico, Marrone, Colagrossi, Aristodemo, Antuono (2012), "Simulating 2D open-channel flows through an SPH model", Eur. J. Mech. B/Fluids 34:35–46 ([MaRDI record](https://portal.mardi4nfdi.de/wiki/Publication:1940647)). Inflow/outflow by freezing particles in buffer regions. DOI **not confirmed**.
- [Ferrand, Joly, Kassiotis, Violeau, Leroy, Morel, Rogers (2017), Computer Physics Communications 210](https://portal.mardi4nfdi.de/wiki/Publication:1686918), DOI 10.1016/j.cpc.2016.09.009. Unsteady open boundaries with semi-analytical walls and a Riemann solver.
- [Negi, Ramachandran, Haftu, "An improved non-reflecting outlet boundary condition for weakly-compressible SPH", arXiv:1907.04034](https://arxiv.org/pdf/1907.04034) (published version not confirmed here). Compares do-nothing, mirroring (Tafuni), characteristics (Lastiwka) and a hybrid; hybrid and modified do-nothing work best; about 6 particle layers for inlet, outlet and walls with their kernel.
- [Negi & Ramachandran, "How to train your solver: verification of boundary conditions for SPH", arXiv:2208.10848](https://ar5iv.labs.arxiv.org/html/2208.10848). Method of manufactured solutions for walls and open boundaries; at least 2 ghost layers are needed for a consistent viscous Laplacian. Code at gitlab.com/pypr/mms\_sph\_bc.

### Inflow with a fixed mass flow

- Standard WCSPH practice: a buffer (emitter) zone at least one kernel radius deep in which particles move at the prescribed velocity; density (pressure) is extrapolated from the interior (Tafuni 2018) or held at reference. New particles are spawned whenever a buffer particle crosses into the fluid.
- To hit an exact mass flow, prescribe the particle emission rate ṅ = ṁ / m\_p, not just the velocity, because WCSPH density fluctuates by up to about 1 % and changes the effective flux. Ramp the inflow over a few acoustic times to avoid a pressure wave at start-up.
- For gearbox jets, a short nozzle section modelled as an emitter with a parabolic or plug profile is enough; check the jet's mass flow by counting particles through a plane downstream.
- [Domínguez et al. (2022), Computational Particle Mechanics 9(5):867–895](https://digitalcommons.njit.edu/fac_pubs/2714), DOI 10.1007/s40571-021-00404-2, describes the DualSPHysics inlet/outlet implementation and mDBC walls; the source is open, so it is a good reference implementation to compare against.

### Consensus and open issues

- Consensus: buffer zones of one kernel radius with extrapolated or prescribed quantities work for unidirectional inflow and outflow; free-fall drains are best handled by a particle sink.
- Open: backflow at outlets, free surfaces crossing an open boundary, and quantitative orifice validation. Report Cd convergence with resolution so others can judge your drain model.

## Q4. Recommended WCSPH configuration for oil flows

For ν = 1e-4 to 1e-3 m²/s the flow is laminar at the scale SPH resolves (tooth-scale Re of roughly 25–500, gear-scale Re up to a few thousand), so use a physical laminar viscous operator, δ-SPH density diffusion with a hydrostatic correction, particle shifting, Adami-type dummy walls that include wall acceleration, and a c0 of at least 10× the gear tip speed. The acoustic time-step limit dominates in practice; the viscous limit binds only when h < 2ν/c0.

| Component | Recommendation | Why / source |
| --- | --- | --- |
| Kernel | Wendland C2, h/dx ≈ 1.3–2.0 | Default in DualSPHysics and SPHinXsys; no pairing instability |
| Viscosity | Morris-type laminar operator with the true ν; artificial viscosity only as a small stabiliser (α ≤ 0.01) or none | Morris, Fox, Zhu 1997; oil viscosity supplies the damping |
| Density diffusion | δ-SPH, δ ≈ 0.1, with a correction that removes the hydrostatic contribution near free surfaces and walls | Molteni & Colagrossi 2009; Antuono et al. 2010, 2012; Green, Vacondio, Peiró 2019 |
| Alternative to δ-SPH | Riemann-solver SPH with a dissipation limiter (SPHinXsys) | Zhang, Hu, Adams 2017 |
| Particle shifting | Fickian shifting with free-surface treatment (Lind 2012; δ+-SPH) for free-surface flows; transport-velocity (Adami 2013) for enclosed, fully filled regions | Essential for long runs behind rotating teeth, where voids and clumping appear |
| Tensile instability | δ+-SPH tensile instability control (switch the pressure-gradient form where p < 0) plus shifting; Monaghan artificial stress as fallback | Sun et al. 2017; Monaghan 2000 |
| Wall boundary | Adami 2012 dummy particles: pressure extrapolated from fluid including the wall's acceleration term, no-slip via extrapolated velocity; or mDBC. Wall thickness of at least one kernel support, never fewer than 2 layers | Adami 2012; English et al. 2022; Negi & Ramachandran 2022 |
| Moving gears | Rigid dummy particles moving with prescribed kinematics; include centripetal acceleration in the Adami pressure extrapolation | Same |
| Time integration | Kick-drift-kick velocity Verlet or symplectic; advective CFL ≈ 0.25, acoustic CFL ≈ 0.6 if dual stepping; viscous Δt ≤ 0.125 h²/ν | Violeau & Leroy 2014; Zhang, Rezavand, Hu 2020 (≈2.8× speed-up) |
| Sound speed | c0 ≥ 10·max(U\_tip, U\_jet, √(2gH)); check density variation stays below about 1 % | Common rule; Sun 2023 adds c0 > 17.3√(gH) for impacts |
| Air phase | Single-phase for distribution and churning; multiphase only for aeration and bubble studies | Liu 2019; Ji 2018 |
| Surface tension | Usually negligible for splash; add a CSF/CSS model for dripping, ligament breakup and film tearing | Zöller, Adams, Adami 2023 |

### Resolution guidance

- FZG-size gears (module 4.5 mm, 14 mm face width): 1 mm particles is the reported working resolution for churning loss and distribution ([DIVE validation note](https://www.divecae.com/blog/gearbox-validation); TUM FVM work also used 1 mm cells). Expect low-speed loss errors at that size.
- Jets: at least 4–8 particles across the jet diameter to keep a coherent jet to impingement (engineering judgement; Keller et al. 2019 used fine resolution only near the jet).
- Films: SPH cannot represent a film thinner than about 2–3 particle spacings, so wall films and wetted-area metrics are resolution-limited. Use variable resolution (Vacondio et al. 2013 splitting/coalescing; SPHinXsys multi-resolution) near gear meshes and drains.
- Time step example (my calculation): dx = 0.5 mm, h = 0.65 mm, U\_tip = 20 m/s, c0 = 200 m/s gives an acoustic step of about 0.8 µs. Viscous step for ν = 1e-3 m²/s is about 53 µs, so acoustics dominate at this size. The viscous step binds only when h < 2ν/c0: about 0.01 mm at c0 = 200 m/s, or about 0.1 mm for a slow drainage case run with c0 = 20 m/s and ν = 1e-3 m²/s.

### Key references for this section

- [Adami, Hu, Adams (2012), J. Comput. Phys. 231(21):7057–7075](https://doi.org/10.1016/j.jcp.2012.05.005), DOI 10.1016/j.jcp.2012.05.005. Generalised wall BC.
- [Adami, Hu, Adams (2013), J. Comput. Phys. 241:292–307](https://doi.org/10.1016/j.jcp.2013.01.043), DOI 10.1016/j.jcp.2013.01.043. Transport-velocity formulation.
- [Antuono, Colagrossi, Marrone, Molteni (2010), Comput. Phys. Commun. 181(3):532–549](https://doi.org/10.1016/j.cpc.2009.11.002), DOI 10.1016/j.cpc.2009.11.002. δ-SPH.
- [Antuono et al. (2012), Comput. Phys. Commun. 183:2570](https://ui.adsabs.harvard.edu/abs/2012CoPhC.183.2570A), DOI 10.1016/j.cpc.2012.07.006. Numerical diffusive terms in WCSPH.
- [Marrone et al. (2011), CMAME 200(13):1526–1542](https://doi.org/10.1016/j.cma.2010.12.016), DOI 10.1016/j.cma.2010.12.016. δ-SPH for violent impact flows.
- Molteni & Colagrossi (2009), Comput. Phys. Commun., DOI 10.1016/j.cpc.2008.12.004 (as cited by Lipari 2025).
- [Green, Vacondio, Peiró (2019), Computers & Fluids](https://portal.mardi4nfdi.de/wiki/Publication:1739746), DOI 10.1016/j.compfluid.2018.11.020. Consistent diffusion term for the continuity equation.
- [Sun, Colagrossi, Marrone, Zhang (2017), CMAME 315:25–49](https://doi.org/10.1016/j.cma.2016.10.028), DOI 10.1016/j.cma.2016.10.028. δ+-SPH (shifting plus tensile instability control).
- [Lind, Xu, Stansby, Rogers (2012), J. Comput. Phys. 231(4):1499–1523](https://doi.org/10.1016/j.jcp.2011.10.027), DOI 10.1016/j.jcp.2011.10.027. Fickian shifting.
- [Zhang, Hu, Adams (2017), J. Comput. Phys. 335:605](https://ui.adsabs.harvard.edu/abs/2017JCoPh.335..605Z), DOI 10.1016/j.jcp.2017.01.027. Low-dissipation Riemann-solver WCSPH.
- [Zhang, Rezavand, Hu, "Dual-criteria time stepping for WCSPH", arXiv:1905.12302](https://arxiv.org/pdf/1905.12302) (J. Comput. Phys. 2020; journal DOI not confirmed here).
- [Violeau & Leroy (2014), J. Comput. Phys. 256:388–415](https://doi.org/10.1016/j.jcp.2013.09.001), DOI 10.1016/j.jcp.2013.09.001. Maximum stable time step in WCSPH.
- [English et al. (2022), Computational Particle Mechanics 9](https://link.springer.com/doi/10.1007/s40571-021-00403-3), DOI 10.1007/s40571-021-00403-3. mDBC.
- [Vacondio, Rogers, Stansby, Mignosa, Feldman (2013), CMAME 256:132–148](https://doi.org/10.1016/j.cma.2012.12.014), DOI 10.1016/j.cma.2012.12.014. Particle splitting and coalescing.
- [Zhang et al. (2021), SPHinXsys, Comput. Phys. Commun.](https://arxiv.org/abs/2010.12375), DOI 10.1016/j.cpc.2021.108066. Open-source reference implementation (C++), including the gearbox solver of Yu et al. 2025.
- Morris, Fox, Zhu (1997), "Modeling low Reynolds number incompressible flows using SPH", J. Comput. Phys. 136 ([PSU record](https://pure.psu.edu/en/publications/modeling-low-reynolds-number-incompressible-flows-using-sph/)); Monaghan (2000), "SPH without a tensile instability", J. Comput. Phys. 159 ([MaRDI record](https://portal.mardi4nfdi.de/wiki/Publication:1976835)); Skillen et al. (2013), CMAME 265 ([Cardiff ORCA](https://orca.cardiff.ac.uk/169399)). DOIs for these three **not confirmed** here.

### Consensus and open issues

- Consensus: δ-SPH (or Riemann dissipation) plus shifting plus Adami/mDBC walls is the standard stable WCSPH stack in all three major open codes. Physical viscosity at oil levels makes the scheme far better behaved than water cases.
- Open: accurate wall shear and churning torque at low speed (viscous-dominated regime) is sensitive to wall-BC order and near-wall resolution; there is no agreed best practice for thin films on housing walls; temperature-dependent viscosity is rarely coupled.

## Validation ladder

Each rung isolates one new ingredient, so a failure points at one part of the code. Run every rung with your oil viscosity range, not only water.

1. **Hydrostatic tank at rest** (analytical). Pressure profile and free-surface height stay flat for 10 s or more. Checks wall BC, density diffusion with hydrostatic correction, and c0. Pass: pressure error under 1 % of ρgH, no drift.
2. **Poiseuille and Couette flow, then manufactured solutions** (analytical; [Negi & Ramachandran 2022](https://ar5iv.labs.arxiv.org/html/2208.10848)). Checks the viscous operator and no-slip walls. Pass: second-order or near second-order convergence of velocity.
3. **Rotating cylinder in a fixed cylinder (Taylor–Couette)** (analytical torque). Checks moving walls, wall acceleration in the pressure extrapolation, and torque integration; this is the torque path used later for churning loss.
4. **Dam break** ([Lobovský 2014](https://arxiv.org/pdf/1308.0115) in 2-D, then [SPHERIC Test 2](https://www.spheric-sph.org/tests/test-02) in 3-D). Front position, pressure impulse and filtered peak against the percentile band, with a c0 sweep. Checks free surface, shifting and noise control.
5. **Inflow and outflow**: channel with velocity inlet and pressure outlet ([Tafuni 2018](https://air.unipr.it/bitstream/11381/2850222/2/1-s2.0-S0045782518303906-main%20%281%29.pdf)), then a free jet from an emitter. Pass: mass flow through a downstream plane within 1 % of the prescribed value; jet trajectory matches ballistic path.
6. **Tank drain through an orifice** (Torricelli). Fitted Cd 0.60–0.63, constant as head falls, converged with 15–20+ particles across the orifice.
7. **Jet on a flat plate, then on a rotating gear**. Plate force against ρQU; gear impingement depth against Akin–Townsend kinematics; [Massini 2017](https://flore.unifi.it/handle/2158/1208952) torque loss if you need quantitative jet data.
8. **Single partially immersed disc or gear**. Churning torque against [Changenet & Velex](https://core.ac.uk/download/357545066.pdf); splash flow rate into a wall collector against [Leprince 2012](https://doi.org/10.1155/2012/365414). This is the first rung that tests catch-pot style quantities.
9. **FZG C-PT gearbox**. Oil distribution images at 0.9–2.1 m/s and churning loss at 10.5–20 m/s ([Liu 2018](https://www.mdpi.com/2075-4442/6/2/47/htm)); trends with immersion and rotation direction ([Hildebrand 2024](https://doaj.org/article/deff89a4c22b48e3ab91c1d189e758a0)); routing with a guide plate ([Hildebrand 2022](https://link.springer.com/content/pdf/10.1007/s10010-021-00523-5.pdf)). Compare to SPH results already published on the same rig.
10. **Your own housing on a simple rig**. Public data on flow into troughs, bearings and drains is thin, so measure catch-pot flow rates (timed volume per collector) and drain-down time on a transparent replica of your housing. This closes the gap between the literature and your fixed-flow inlets and head-driven drains.

## Sources

Gearbox and rotating machinery

- Liu, Jurkschat, Lohner, Stahl (2018). Lubricants 6(2):47. [10.3390/lubricants6020047](https://doi.org/10.3390/lubricants6020047)
- Liu, Jurkschat, Lohner, Stahl (2017). Tribology International 109:346–354. [10.1016/j.triboint.2016.12.042](https://doi.org/10.1016/j.triboint.2016.12.042)
- Liu, Arfaoui, Stanic, Montigny, Jurkschat, Lohner, Stahl (2019). Proc. IMechE Part J 233(1):74–86. [10.1177/1350650118760626](https://journals.sagepub.com/doi/10.1177/1350650118760626)
- Hildebrand, Liu, Paschold, Lohner, Stahl (2024). Eng. Sci. Technol. Int. J. 53:101661. [10.1016/j.jestch.2024.101661](https://doi.org/10.1016/j.jestch.2024.101661)
- Hildebrand, Dangl, Sedlmair, Lohner, Stahl (2022). Forsch. Ingenieurwes. 86:395–408. [10.1007/s10010-021-00523-5](https://doi.org/10.1007/s10010-021-00523-5)
- Ji, Stanic, Hartono, Chernoray (2018). Tribology International 127:47–58. [10.1016/j.triboint.2018.05.034](https://doi.org/10.1016/j.triboint.2018.05.034)
- Mastrone, Hartono, Chernoray, Concli (2020). Tribology International 151:106496. [10.1016/j.triboint.2020.106496](https://doi.org/10.1016/j.triboint.2020.106496)
- Changenet, Velex (2007). J. Mech. Des. 129(1):128. [10.1115/1.2403727](https://doi.org/10.1115/1.2403727)
- Changenet, Velex (2008). J. Mech. Des. 130:062603. [10.1115/1.2900714](https://doi.org/10.1115/1.2900714)
- Leprince, Changenet, Ville, Velex (2012). Advances in Tribology 2012:365414. [10.1155/2012/365414](https://doi.org/10.1155/2012/365414)
- Boni, Neurouth, Changenet, Ville (2017). JAMDSM 11(6). [10.1299/jamdsm.2017jamdsm0079](https://doi.org/10.1299/jamdsm.2017jamdsm0079)
- Seetharaman, Kahraman (2009). J. Tribology 131. [10.1115/1.3085942](https://doi.org/10.1115/1.3085942)
- Neurouth et al. (2017). J. Tribology 139(6):061104. DOI **unverified**
- Boness (1989). ASME Int. Power Transmission and Gearing Conf. No DOI; **unverified access**
- Deshpande et al. (2019). SAE 2019-01-0348. [SAE Mobilus](https://saemobilus.sae.org/content/2019-01-0348)
- Yu, Wu, Haidn, Hu (2025). [arXiv:2512.09904](https://arxiv.org/abs/2512.09904)
- Murthy, Lippert, Beck (2025). [arXiv:2511.00496](https://arxiv.org/abs/2511.00496)
- Keller et al. (2019). J. Tribology 141(7). [10.1115/1.4043640](https://doi.org/10.1115/1.4043640)
- Keller, Kromer, Cordes, Schwitzke, Bauer (2020). Aeronaut. J. 124(1279):1301–1317. [10.1017/aer.2020.44](https://doi.org/10.1017/aer.2020.44)
- Massini, Fondelli, Facchini, Tarchi, Leonardi (2017). ASME GT2017-64703. [10.1115/GT2017-64703](https://doi.org/10.1115/GT2017-64703)
- Akin, Mross, Townsend (1975). J. Lubr. Technol. [10.1115/1.3452576](https://doi.org/10.1115/1.3452576)

Dam break and impact pressure

- Lobovský, Botia-Vera, Castellana, Mas-Soler, Souto-Iglesias (2014). J. Fluids Struct. 48:407–434. [10.1016/j.jfluidstructs.2014.03.009](https://doi.org/10.1016/j.jfluidstructs.2014.03.009)
- Kleefsman, Fekken, Veldman, Iwanowski, Buchner (2005). J. Comput. Phys. 206:363–393. [10.1016/j.jcp.2004.12.007](https://doi.org/10.1016/j.jcp.2004.12.007)
- Meringolo, Colagrossi, Marrone, Aristodemo (2017). J. Fluids Struct. 70:1–23. [10.1016/j.jfluidstructs.2017.01.005](https://doi.org/10.1016/j.jfluidstructs.2017.01.005)
- Pilloton, Bardazzi, Colagrossi, Marrone (2022). Eur. J. Mech. B/Fluids 93:65–92. [10.1016/j.euromechflu.2022.01.002](https://doi.org/10.1016/j.euromechflu.2022.01.002)
- Sun, Pilloton, Antuono, Colagrossi (2023). J. Comput. Phys. 483:112056. [10.1016/j.jcp.2023.112056](https://doi.org/10.1016/j.jcp.2023.112056)
- Marrone, Colagrossi, Di Mascio, Le Touzé (2015). J. Fluids Struct. [10.1016/j.jfluidstructs.2015.01.014](https://doi.org/10.1016/j.jfluidstructs.2015.01.014)
- Jančík, Hyhlík (2021). Appl. Comput. Mech. 15(2). [10.24132/acm.2021.643](https://doi.org/10.24132/acm.2021.643)
- Lipari (2025). SPHERIC abstract. [10.5281/zenodo.14743217](https://doi.org/10.5281/zenodo.14743217)
- Lipari, Colagrossi (2022). SPHERIC. [10.5281/zenodo.6391457](https://doi.org/10.5281/zenodo.6391457)

Open boundaries and drains

- Tafuni, Domínguez, Vacondio, Crespo (2018). CMAME 342:604–624. [10.1016/j.cma.2018.08.004](https://doi.org/10.1016/j.cma.2018.08.004)
- Ferrand et al. (2017). Comput. Phys. Commun. 210. [10.1016/j.cpc.2016.09.009](https://doi.org/10.1016/j.cpc.2016.09.009)
- Lastiwka, Basa, Quinlan (2009). Int. J. Numer. Meth. Fluids 61(7):709–724. DOI **unverified**
- Federico et al. (2012). Eur. J. Mech. B/Fluids 34:35–46. DOI **unverified**
- Negi, Ramachandran, Haftu. [arXiv:1907.04034](https://arxiv.org/abs/1907.04034); Negi, Ramachandran. [arXiv:2208.10848](https://arxiv.org/abs/2208.10848)
- Sigalotti et al. (2023). Sci. Rep. [10.1038/s41598-023-48520-8](https://doi.org/10.1038/s41598-023-48520-8)
- Chatzoglou, Liakopoulos (2025). Water 17(2):152. [10.3390/w17020152](https://doi.org/10.3390/w17020152)
- Tank discharge SPH (2014). Appl. Mech. Mater. 553:168–173. [10.4028/www.scientific.net/AMM.553.168](https://doi.org/10.4028/www.scientific.net/AMM.553.168) (authors **unverified**)
- Vacondio et al. (2021). Comput. Part. Mech. 8:575–588. [10.1007/s40571-020-00354-1](https://doi.org/10.1007/s40571-020-00354-1)

Solver methods: see the reference list under Q4, plus Domínguez et al. (2022), Comput. Part. Mech. 9(5):867–895, [10.1007/s40571-021-00404-2](https://doi.org/10.1007/s40571-021-00404-2).
