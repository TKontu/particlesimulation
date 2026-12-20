# Still water and resting oil: what the stored states show

LLM-built (R26/A66), not expert-reviewed. Host work on states that were already there; no run on a card. [RULES.md](RULES.md) holds the series that comes next.

## 1. Where the fast particles are

`tank_h40` itself saved no places. These are other resting cases. A particle is at a wall, in an edge or in a corner when one, two or three walls lie
within 3 spacings. Fastest / root mean square, mm/s:

| case, options, time | inside | one wall | edge | corner |
| --- | --- | --- | --- | --- |
| same tank, M1-099 (`still_both_neworder`), 0.50 s | 20.4 / 4.63 | 18.1 / 4.39 | 23.0 / 5.31 | 10.0 / 4.32 |
| same tank, M1-100 (`still_sym`), 0.50 s | 0.14 / 0.08 | 0.38 / 0.09 | 4.07 / 0.75 | 3.76 / 1.57 |
| `rest_4mm`, locked scheme, 0.020 s | 6.5 / 2.1 | 18.3 / 2.9 | 77.1 / 8.9 | **485 / 176** |
| `rest_4mm`, locked scheme, 0.050 s | 4.4 / 1.3 | 12.4 / 2.4 | 37.2 / 5.1 | **223 / 62** |

- Under the locked scheme the corners of a box at rest move far faster than the rest. About 100 of 48 412 particles do it. `rest_4mm` passes its limits all the
  same: they read the pressure and the guard, not the speed.
- In the stored runs of M1-099 the motion is spread over the whole tank, not gathered in corners. So the two sets may differ in kind.
- `still_sym` differs from `still_both_neworder` in three options (inward damping, dissipation limiter, density rate from the new velocity). It does not say which of
  them matters.
- This is a suspicion about `tank_h40`, no finding. The series saves its places.

**How places are seen in the series.** A still column in `dam_break` cannot stand in for the tank: that case demands a sound speed of at least 15 sqrt(2 g H) = 21 m/s, the
tank runs at 14.0, and it has no walls along the slab. The tool in `watch` repeats the loop of the program with the library and reads all particles back. It
needs no change of the program, the solver or a kernel.

## 2. Where `rest_edges_4mm` scatters

It missed its limit by 1 %: 100.95 Pa, limit 100; `rest_4mm` reads 69.26 Pa. The scatter is the judge's own: pressure less the hydrostatic one over the sump, 13 states from
10 to 50 ms in one pool (program 2604e59; `rest_4mm` from the first run `quick1`). [edges_scatter.py](edges_scatter.py) splits it by what lies within 3 spacings:

| place | `rest_edges_4mm`: particles | scatter [Pa] | share of the squares | `rest_4mm`, same places, no box [Pa] |
| --- | --- | --- | --- | --- |
| box, beside a face | 19.5 % | 140.4 | 37.7 % | 64.3 |
| box, beside an edge | 7.9 % | 124.2 | 12.0 % | 66.6 |
| box, beside a corner | 0.8 % | 101.0 | 0.8 % | 66.0 |
| a wall of the housing | 27.3 % | 93.2 | 23.3 % | 66.2 |
| open bath | 44.5 % | 77.6 | 26.3 % | 74.8 |

- **At the box.** 28 % of the particles carry half of the scatter. Within 3 spacings of the box it is 135 Pa. Everything else reads 83.9 Pa, under the limit; in `rest_4mm` the same
  places read 71.6 Pa.
- The open bath hardly changes: 77.6 against 74.8 Pa.
- It comes in bursts: 212 Pa at the box at 30 ms, 47 Pa at 13 ms. The whole bath swings with the same beat in `rest_4mm`.
- The largest value beside a face is 724 Pa. The fastest particles, up to 532 mm/s, sit at the corners of the box; the place "face" takes in what lies over a face up to its edges, so
  it also holds these.

```sh
D=/work/particlesimulation-data/validation/runs/M1-118
python3 validation/runs/M1-118/still_water/edges_scatter.py $D/file_cases_first_run/files/rest_edges_4mm $D/first_run/quick1/rest_4mm
```

## 3. Is a row of the states the same particle every time?

Yes, for a program of today.

- The solver never moves particles in memory. Only a list of their numbers is sorted (`neighbours.rs`, "Identity"), and `write_state` writes them in memory order.
- Stored states of the same solver agree: in `rest_edges_4mm` and `rest_4mm`, 14 pairs of states 3.3 ms apart, no row moves more than 0.48 spacings, and none is more than 0.23 spacings
  from where its own speed takes it. Rows that changed places would be about one spacing off.
- The frames that `blob_flight` used before are different: they list whoever is in the first layer at the time. In the first run the places read from them jump by 38.8 spacings at 0.18 s,
  a whole row of the block, and from 0.21 s on the number changes between 798 and 802.
- M1-115 is trying another order of the particles in memory. If that becomes the default, `write_state` must put them back. If it does not, the judge refuses: the first state would not be the
  block as it was filled.

In the frames of the first run the worst place off was 0.80 spacings at 15 ms and 1.04 at 0.165 s, in x and y only and for the first layer. So the place limit of one spacing may well fail with all ten
layers. It is unchanged.

## 4. Follow-up, not built: the same switches on `film_thin`

In the first run of the film cases (2026-12-20, read by the coordinator) both films come off the underside of the wall, `film_roll` from 0.43 s and `film_thin` from 0.79 s on. The five
options of the series are plain entries of the `wcsph` block, and `film_thin` carries the locked value of each. So they can be switched there by case files alone, without new program code: 768 particles, about 4 s
per run on the card.

Seen on the host: the program reads all five switched files (program 03f73db, no card visible). Not seen: whether the solver accepts them. For this kind of case it checks combinations only after it has opened the card.
