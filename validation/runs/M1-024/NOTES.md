# M1-024: pooled neighbour lists as the default (run notes)

Code, runs and analysis are LLM-built (R25/A17 executor, Claude); no expert has reviewed them. Start revision 2eeca5e, run revision
5eab4ee. Device for every run: RTX A2000 12 GB, PCI 00000000:09:0D.0, under gq leases. Decision: 0011.

## Result
- **A case that names no layout now runs on the pooled list** if `max_neighbours` <= 256, and on the stored list above that.
  `neighbour_pool_entries: 0` (or `--neighbour-pool 0`) asks for the stored list. A number >= 1 works as before.
- **Same results as the stored list in eight pairs.** Two values differ: probe maxima of the dam break, by 1.3e-16 and 3.2e-16
  relative. The cause is the probe's summation order, not the lists (below).
- **No case that runs today fails under the default.** The largest demand was 88.0 of 128 entries per particle (Couette).
- `tank_drain_q70` and `tank_drain_q85` stop on a list of 257 neighbours (limit 256). The base binary stops with the same error.

![largest pool demand per case](pool_demand.png)

## Default pool size
`wcsph::default_pool_entries`: 1.05 n, rounded down, at most 256. n is the larger of

- the neighbours in a full cubic lattice within 1.01 times the support (2 h_ratio spacings), and
- the volume of the support sphere, 4/3 pi (2 h_ratio)^3, which is the mean in a disordered fluid.

| h_ratio | lattice within 1.01 x support | sphere volume | default entries |
| --- | --- | --- | --- |
| 1.2 | 56 | 57.9 | 60 |
| 1.3 | 80 | 73.6 | 84 |
| 1.4 | 80 | 92.0 | 96 |
| 1.5 | 122 | 113.1 | 128 |
| 1.6 | 146 | 137.3 | 153 |
| 1.8 | 202 | 195.4 | 212 |

The margin is 5 % (less the rounding) over a fluid without any surface or wall. Memory is entries x particles x 4 bytes plus a 4-byte
offset: 516 bytes per particle at 128 entries, against 768 for the stored list at 192 neighbours. `NeighbourSearch::with_layout`
checks the total against `MAX_POOL_ENTRIES` (2^32 - 1), so the default is refused above about 33.5 million particles.

## Stored against default, tolerance 0 (`comparison.json`)
One binary, one device. `compare.py` compares every value in the two records. Only these may differ: timing, device memory, the layout
fields (`neighbour_lists`, `neighbour_pool`, `neighbour_pool_entries`) and file paths; the exact patterns are in `may_differ`.

| case | particles | ran to | values | other differences | CSV | frames |
| --- | --- | --- | --- | --- | --- | --- |
| Couette | 58 812 | 0.3 s, its end | 1081 | 0 | - | - |
| two gears | 168 374 | 0.12 s, its end | 892 | 0 | - | - |
| hydrostatic tank | 31 276 | 1.5 s, its end | 766 | 0 | - | - |
| gear sump with collector, 19 mm, **f32** | 99 318 | 0.6027 s, its end | 4362 | 0 | identical bytes | 7 of 7 identical |
| dam break, pair walls (`..._pairnn_tc0`) | 98 880 | 1.2 s, its end | 208 | **2** | identical bytes | 8 of 8 identical |
| dam break, **Adami walls** (`..._adami_nn_tc0`) | 98 880 | 0.4 s | 208 | 0 | identical bytes | 4 of 4 identical |
| tank drain q55 | 33 720 | 2.2 s, flooding stop | 1767 | 0 | - | 3 of 3 identical |
| tank drain flood, 512 neighbours | 33 720 | flooding stop | 619 | 0 | - | 2 of 2 identical |

- The flood case runs on the stored list on both sides, as decided.
- The Adami case was cut at 0.4 s because this scheme stops on the speed guard at 0.45 s (M1-017). No Adami run is full length.
- **Base binary (2eeca5e, no layout named) against the new default**: Couette, two gears and tank q55 differ only in the revision
  string and, for the tank, in the reworded text of the memory note.

### The two values that differ
- **Which:** the maximum pressure of sensors 2 and 4 in the dam-break record. 113 396.462 465 208 26 against ...24 Pa, and
  2853.632 872 835 957 against ...958 Pa. The probe CSV prints fewer digits and is byte-identical.
- **Cause:** `ps_dam_break_probes` (kernels/probes.cu) adds the particles' shares with `atomicAdd` in f64. The order is free, and so is
  the last digit. The kernel does not read the neighbour lists.
- **Check** (`probe_repeat.rs`, `probe_repeat.txt`): both layouts were stepped together for 2000 steps. Positions, velocities and
  densities were bitwise equal at each of the four checks. One frozen state was then read 500 times in each layout: 5 to 10 distinct
  values per gauge in both, with a relative spread up to 1.3e-15. That is larger than the two differences.

## Demand of every bundled case
`initial_demand.json` (host count, no device) has the first build of all bundled cases. It equals the device's count in all 35 cases
that were compared. Entries per particle, walls and empty slots included; the default is 128.

| case | at the start | largest seen | run to |
| --- | --- | --- | --- |
| Couette | 88.0 | 88.0 | its end |
| dam break, Adami walls | 75.5 | 80.1 | 0.4 s |
| dam break, pair walls | 75.5 | 78.6 | 1.2 s, its end |
| the other dam-break files | 75.5 | 77.1 to 78.4 | 0.02 s only |
| hydrostatic tank | 60.9 | 60.9 | its end |
| gear sump 0.5 mm (`dp05`), 19 / 27 mm fill | 48.8 / 56.6 | 48.8 / 56.6 | 0.101 s |
| gear sump 0.5 mm, c0 16.5 m/s (`dp05_c165`) | 48.8 / 56.6 | not run on the device | - |
| gear sump 0.75 mm (`dp075`, `dry_dp075`) | 40.2 / 48.1 | 40.2 / 48.1 | 0.101 s |
| gear sump long runs 0.75 and 1 mm (on main since these runs) | up to 48.1 | not run on the device | - |
| gear sump 1 mm (3 files) | 32.6 / 39.6 | 33.3 / 39.6 | 19 mm f32 to its end; others 0.005 or 0.101 s |
| two gears | 39.9 | 39.9 | its end |
| tank drain q55 | 8.6 | 47.2 | flooding stop |
| tank drain q70, q85 | 15.6, 24.1 | stops on a list above 256 | after 0.9 s and 0.45 s |

`cases/tank/tank.json` has no solver block. Its neighbour check against the host search still uses the stored list.

## Tests
- Seen failing first against a stub with the old behaviour: 4 host tests (default, explicit 0, above 256, other h_ratio, bundled cases,
  error texts) and 3 device tests (layout and record of a solver, exhausted pool, bit-identical state with an explicit 0).
- h_ratio 1.3 and 1.49 run 40 steps on their own default pool with the same state as the stored list.

## Connections
- `WcsphParams::list_pool_entries` is called by `Solver::from_particles`, which every case path uses, and by the tank's memory model.
  It calls `default_pool_entries`.
- `NeighbourSearch::layout_report` fills `performance.neighbour_lists` (layout, entries per particle, entries, `max_neighbours`) in
  every solver record, and `neighbours.lists` in the plain tank record.

## Residuals
- **Older scripts:** `run_all.sh` of M1-014, M1-022 and M1-023, and `lockstep.rs`, get their stored runs by naming no layout. They are
  right for the binaries they name. With a binary from this revision on, add `--neighbour-pool 0`, or both sides run pooled. In older
  records `neighbour_pool_entries: null` means stored; the record's `code_revision` tells which applies.
- **Time and memory not measured here:** other jobs shared the device, so wall times and `device_memory` in these runs are not
  comparable (Couette took 455 s stored and 791 s pooled, the hydrostatic tank 491 s and 313 s). M1-022 measured about 1 % longer runs,
  M1-014 up to 7 % on an f32 gear case.
- `gear_sump_collector_dp05_c165` was not run: it starts from the same state as `dp05` and takes over 35 min per fill. The other
  collector cases, except the f32 one, ran only to 0.101 s, past the gear's ramp.
- The live runs are at 5eab4ee. Main was merged into the branch afterwards; only the two test gates ran on the merged code.
- The default pool has not been run above 591 172 particles, nor at another h_ratio for more than 40 steps.
- A pool that runs out during a run stops it without a run record, as before.
- 5 % margin is for a filled domain. A case with many more than 128 neighbours on average would need its own number.

## Commands
`run_all.sh` (stages full, adami, flood, cover, gears, overflow, base), then `compare.py <out> > comparison.json` and `plot.py`.
`initial_demand.rs` and `probe_repeat.rs` say how to run them. Frames and raw records are not committed.
