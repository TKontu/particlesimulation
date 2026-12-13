# Dam-break reference data (M1-012, step 1: sourcing)

Status: data sourced; metric **operator-accepted** 2026-12-11 as proposed (LLM-built proposal, accepted by the operator, not an expert judgement); nothing has been run. The metric, tolerance and
reasoning below are **LLM-built** (Claude, R14/A3, 2026-12-11) and were accepted by the operator 2026-12-11 (ruling on this README).

## Files and how to get them

Neither source states a licence that permits redistribution, so no data file is committed.
`./fetch.sh` downloads them into `raw/` (gitignored) and checks every file against `SHA256SUMS`.
Retrieved and verified 2026-12-11.

| File | Source URL | SHA-256 |
| --- | --- | --- |
| SPHERIC_Test2.zip | https://9449af45-2363-44f6-8b03-03b6b7c2aee5.usrfiles.com/archives/9449af_6ce73873d6d04315853e481c337dbfca.zip (linked from https://www.spheric-sph.org/tests/test-02) | a2ad06e3…62bf6d1 |
| test_case_2_v1p1.pdf (in zip) | as above | 36b56e3a…afaa |
| test_case_2_exp_data.xls (in zip) | as above | 8126f8c8…883d8c |
| test_case_2.f (in zip) | as above | 675c4e2f…cdd |
| lobovsky2014_arxiv1308.0115.pdf | https://arxiv.org/pdf/1308.0115v1 | 728f4173…0509 |

Full digests are in `SHA256SUMS`.

### Provenance and licence

- **SPHERIC Test 2** (3-D dam break with box; Issa & Violeau, EDF, release 1.1, March 2006), from
  the MARIN experiment of Kleefsman et al., J. Comput. Phys. 206 (2005) 363–393. The page and archive
  state no licence; terms unknown, so treat as "fetch, do not redistribute". Content: 7395 samples
  (dt ≈ 1 ms, ~7.4 s) of pressures P1–P8 (Pa) and water heights H1–H4 (m).
- **Lobovský, Botia-Vera, Castellana, Mas-Soler, Souto-Iglesias (2014)**, "Experimental
  investigation of dynamic pressure loads during dam break", J. Fluids Struct. 48, 407–434,
  doi:10.1016/j.jfluidstructs.2014.03.009; preprint arXiv:1308.0115. arXiv licence is the
  non-exclusive distribution licence (arXiv only may redistribute). **The raw time series are not
  publicly available** from either source; only tabulated statistics (Tables 1–2) and figures are.
  Nothing was digitised from figures here. Later items read figures of the preprint: Fig. 24
  ([M1-026](../../runs/M1-026/NOTES.md)) and Fig. 20, with checks on Figs. 17 and 19
  ([M1-027](../../runs/M1-027/NOTES.md)). Origin and licence: [THIRD_PARTY_NOTICES](../../../THIRD_PARTY_NOTICES).

## Metric (proposed before any run; operator-accepted 2026-12-11)

Primary case: Lobovský H = 300 mm (tank 1610 × 600 × 150 mm, water column 600 mm long × 300 mm
high, quasi-2-D, 100 repetitions, water at 25 °C).

1. **Surge-front position.** Front x along the dry bed from the gate, non-dimensional
   x/H vs t* = t·√(g/H). Metric: mean front speed v/√(gH) fitted over t* > 1 until the front
   reaches the far wall. Reference: 1.56 (Lobovský Table 1, H = 300 mm).
   **Tolerance ±10 % (1.40–1.72).** Basis: Table 1 itself spreads 1.48–1.74 across Martin & Moyce
   and Dressler for comparable dry-bed runs, so differences inside ±10 % are not separable from
   inter-experiment scatter; a solver outside it is wrong rather than different.
2. **Pressure probe: sensor 1** (downstream wall, centre-line, z = 3 mm). Metric: first impact peak
   pressure, output at ≥ 20 kHz, the experiment's sampling rate (Lobovský §2.5.2).
   Reference: median 91.44 mb; **tolerance = the measured 2.5–97.5 % band, 75.06–130.98 mb**
   (Lobovský Table 2, 100 runs). Secondary check sensor 3 (z = 30 mm): 39.79–49.62 mb. Basis: impact
   peaks are random variables in the experiment; inside the 95 % band is indistinguishable from a
   real repetition. Impact time is
   reported, not gated.

Secondary (full history, optional): SPHERIC Test 2 P1 and H2 time series — the only fully tabulated
pressure history. Proposed metric: arrival time of P1 rise within ±0.02 s and RMS error of P1 over
0–2 s within 20 % of its peak. This tolerance has **no measured basis** (single run, no repeat
statistics) and is a residual to set after a first run.

## Draft case geometry (not implemented)

- 2-D (x–z) slice of the Lobovský tank: floor 1.61 m, walls at x = 0 and x = 1.61 m, water block
  0 ≤ x ≤ 0.60 m, 0 ≤ z ≤ 0.30 m, gate removed at t = 0 (instant removal; the paper's gate takes
  ~0.1 s, which delays the front — note as a known bias).
- Probes: wall pressure at (1.61, 0.003), (1.61, 0.015), (1.61, 0.030), (1.61, 0.080); front
  tracker = max x of fluid particles with z < h (h ~ 2 particle spacings).
- Fluid: water, ρ = 997 kg/m³, μ ≈ 0.89 mPa·s, g = 9.81 m/s². Run to t* ≈ 7 (≈ 1.2 s).
- The 3-D quasi-2-D width 0.15 m may be modelled later; the SPHERIC case needs 3-D plus a box
  obstacle and so depends on the general case schema (decision 0007 item 4).

## Residuals

- Lobovský time histories (median/percentile pressure curves, H1–H4 levels) exist only as figures;
  the authors or the journal supplement would be needed for raw data.
- SPHERIC licence unknown; ask SPHERIC if redistribution is wanted.
- The tolerances are LLM-built proposals, not expert judgements.
