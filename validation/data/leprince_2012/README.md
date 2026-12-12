# Splash-collector reference data: Leprince et al. 2012 (M1-034)

Readings, calculations and judgements here are **LLM-built** (R25/A15 executor); no expert has reviewed them. Nothing was simulated.

## Can it be simulated from published data alone?

**From the paper alone: no. It does not give the housing size, the shaft position or the oil viscosity at 20 °C.**

**With three open theses from the same laboratory: yes, with four assumptions.** The theses describe the same rig and give those
numbers (`rig.csv`). What is still missing:

| Gap | Why it matters | Who could supply it |
| --- | --- | --- |
| Outer size of the collector tank, and its place across the housing depth | it stands in the bath and leaves side gaps of unknown width | authors (ECAM Lyon, INSA Lyon LaMCoS) |
| Whether the immersion was set at rest or while turning | the 2016 thesis sets it at 2000 rpm and says the running level is lower; the 2012 paper does not say | authors |
| How far the level falls while the tank fills | 192 mL is 4.7 mm of level over the whole housing floor (our estimate), against h = 20 mm. The papers call it negligible | authors; or return the oil continuously and test the sensitivity |
| Housing size at the time of the 2012 tests | the theses of 2016 and 2020 differ by 6 mm in length and height and 11 mm in depth | authors |

Also unknown: shaft and hub shape, oil temperature during each run (only "20 °C"), and raw time series.

## Recommended first operating point

**Disk 1 (161 × 25 mm, smooth), oil at 20 °C, 1000 rpm, h/R = 0.25, L = 130 mm, H = 20 mm. Measured flow: 177.5 mL/s** (Fig. 6, id F047).

- The disk has no teeth to resolve and no doubt about the radius used for h. The level is 60.4 mm below the axis.
- 1000 rpm has the lowest rim speed (8.4 m/s) of the points the paper itself plots for this disk, so the largest time step.
- Paper and thesis agree here (177.5, 176.9, 176.8). They do not at 2500 rpm (147 against 157).
- The window is 40 mm wide, from 20 to 115 mm above the axis.
- Uncertainty for a comparison: ±4.9 mL/s (average standard deviation) to ±14 mL/s (largest deviation, 8 %), plus ±1 mL/s reading.
  The unknown level comes on top and may be larger: disk 2 rises from 27 to 101 mL/s between h/R 0.27 and 0.44 (Fig. 7).
- Second point, same geometry: H = 40 mm, 156.8 mL/s. It tests the height distribution.

**Cost, an estimate** (`estimate.py`; 3 s simulated, of which 1 s start-up, c0 = 84 m/s, f64, RTX 3090):

| spacing | particles | memory | time step | run time | particles across the disk |
| --- | --- | --- | --- | --- | --- |
| 2 mm | 0.74 M | 0.6 GB | 8.1e-6 s | 12 h | 12 |
| 1.5 mm | 1.5 M | 1.2 GB | 6.1e-6 s | 35 h | 17 |
| 1 mm | 4.5 M | 3.4 GB | 4.0e-6 s | 153 h (6 days) | 25 |

- Basis: 6.11e6 particle-steps/s and the time step of the 1.29 M-particle dam break (`validation/runs/M1-014`), 755 B per particle
  (its `step3`). The time is linear in steps and particles; the splash case itself is untested. An RTX A2000 was not measured on
  that case; memory fits it at every spacing listed.
- Start with 2 and 1.5 mm. The oil layer on the disk is about 1.3 mm by the paper's eq. (2), so neither resolves it. 1 mm is
  affordable only with fewer simulated seconds or a faster (f32) run. M1-035 should expect a spacing error.
- The collected oil must be returned. Otherwise the level falls by about 4 mm per second.

## Files

| File | Content |
| --- | --- |
| `flow_measured.csv` | 168 measured values: tables and figures, with conditions, reading error and, where given, standard deviation |
| `flow_model_paper.csv` | 27 values the paper **calculated** (Figs. 9, 11, 12). Not measurements |
| `churning_measured.csv` | 20 churning losses on the same rig, from the 2011 thesis |
| `rig.csv` | geometry and oil, each with source and basis (text, table, figure) |
| `second_reading.csv`, `check_second_reading.py` | 28 points read again without sight of the first values, and the comparison |
| `digitise.py`, `SHA256SUMS` | the reading script and the digests of the PDFs |
| `estimate.py`, `plot.py`, `flow.png` | cost estimate and plot |

In the CSVs, `role` = `primary` marks one value per test; `repeat` marks single tests, other sample sizes and a second source for the same test.
An empty field means the source does not say. `T_C` = 20 for Figs. 5 and 6 comes from thesis Fig. III-22 and paper Fig. 7, which plot the same
tests with their temperature.

## How it was read

- **Paper, Figs. 4–7 and 9–12; thesis Fig. III-11 and Table II-11:** vector graphics. Marker centres come from the PDF drawing commands,
  axes from the frame and labels.
- **Thesis Figs. II-6, III-10, III-14, III-22:** images. Gridlines are located in the image and a marker outline is fitted near a seed value
  written in the script.
- **Reading error:** ±1 mL/s (vector), ±2 mL/s (Fig. 10, log axis), ±1.5 mL/s (images), ±0.003 (dimensionless flow), ±0.2 mL/s (Fig. 4), ±5 W.
- **Check 1:** 28 points were read again by a separate LLM agent from page images, with its own calibration and without the first values. All
  agree within the stated error; the largest flow difference is 0.4 mL/s.
- **Check 2:** 30 settings are plotted in more than one figure. 29 agree within 0.8 mL/s; the disk at 2500 rpm differs by 10 mL/s in the sources.

```sh
python3 -I digitise.py leprince2012.pdf leprince2011_thesis.pdf .   # needs pymupdf, numpy, pillow
python3 -I check_second_reading.py
python3 -I estimate.py
```

## Found while reading

- **Immersion is measured at the pitch circle, not the tip.** All 12 points of Fig. 10 match eq. (6) to 0.003 with the pitch radius of gear 4.
  With the outside diameter, as printed in eq. (6), they are off by about 0.04 to 0.09. This also shows that the thesis caption naming gear 3
  for the same data is wrong.
- Fig. 10 gives no speed or temperature, so those 12 values cannot be simulated.
- Eq. (4) as printed does not reproduce the paper's own curve in Fig. 9 (our evaluation: 599 against 77 mL/s at 1000 rpm). So the
  dimensionless flows of Figs. 11 and 12 were **not** converted to mL/s.
- The paper says a disk and a gear give similar flows. Its Figs. 5 and 6 show the disk at 1.8 times the gear (1000 and 1500 rpm, H = 20 mm).
- Fig. 7 gives H = 10 mm for disk 2 at h/Rp = 0.27; the thesis plots the same value at H = 20 mm and 0.25.

## Churning torque

**The paper reports no torque.** The Changenet and Velex papers (2007, 2008) could not be read: neither has an open copy we could download
(publisher closed, HAL record without file, CORE refused the download). Their data was therefore not used, and their gears and oils are not confirmed.

- Same rig: yes. The 2012 paper says its rig is the one of the 2008 paper, modified. The 2011 thesis says both studies used it.
- The 2011 thesis gives losses for the same gears, the same disk 1 and the same oil (its oil 1), without the collector. They are in
  `churning_measured.csv`; the torque is loss divided by angular speed.
- **None is at the recommended point.** Disk 1 was measured only at 4000 rpm and h/R = 0.53 (0.54 N·m at 20 °C); the gears at 2000 to
  6000 rpm, 100 °C. Torque for M1-035 needs its own run at 4000 rpm, or stays open.
- The housing size in the literature research (380 × 260 × 100 mm, credited to the 2008 paper) could not be checked and differs from the theses.

## Sources and licence

| Source | Licence | Used for |
| --- | --- | --- |
| Leprince, Changenet, Ville, Velex, *Advances in Tribology* 2012, 365414, doi 10.1155/2012/365414 | CC BY 3.0 (printed on the paper; Crossref) | flows, rig |
| G. Leprince, thesis, INSA Lyon 2011ISAL0151, https://theses.hal.science/tel-00708752 | all rights reserved; open to read | flows, losses, rig |
| A. Neurouth, thesis, INSA Lyon 2016LYSEI017, https://theses.hal.science/tel-01736292 | all rights reserved; open to read | housing size, shaft height |
| R. Quiban, thesis, INSA Lyon 2020LYSEI066, https://theses.hal.science/tel-03102841 | all rights reserved; open to read | housing size, shaft position |
| Quiban et al. 2021, https://hal.science/hal-03660143 | CC BY-NC 4.0 | cross-check of housing size |

The publisher's site refused our download (bot check, HTTP 403) and we did not go around it. The copy used is the one Semantic Scholar hosts:
https://pdfs.semanticscholar.org/49ab/f9bbd91b29194d06b4d0f2a53d58784311e4.pdf, retrieved 2026-12-12.
Only our own readings and citations are kept here: no PDF, page or figure. The readings are numbers, not copies of figures. Whether more is
owed to the theses' authors than citation is a question for the operator, not settled here.
