# M1-009 departures from PROTOCOL.md

Dated log, LLM-built. PROTOCOL.md itself is unchanged.

1. **Fewer members (2026-12-12 05:15 UTC, before `analyse.py` was run on any full run).** The 1 mm 27 mm run took 0.54 h against a forecast
   of 0.11 h. The raw curves of the two finished 1 mm runs had been looked at by then. All 12 runs would take more than 6 GPU h, so the 0.75 mm part
   drops from three members to one per fill and the 1 mm part from three to two, as the packet directs. By the protocol's own rule a setting with fewer
   than two complete members is unresolved, so **the 0.75 mm spacing cannot return a verdict, and the item outcome cannot be "persists" or "absent"**.
   The single 0.75 mm runs are reported as exploratory.
2. **No rule for a failed end check.** Both finished runs fail the solver's end check: some liquid is lodged inside the housing side
   walls, less than one spacing deep. The mass balance is exact. The protocol did not foresee this. Such runs are kept in the analysis and marked.
3. **Restart of the 0.75 mm, 27 mm run (2026-12-12).** The gq broker dropped out at about 05:57 UTC. `gq run` then started the queued job without a lease and
   without CUDA_VISIBLE_DEVICES, so it ran on GPU 0, which M1-021 had leased, from 05:57 to about 06:17 UTC. The R25 planner reported it and the executor
   stopped it. It was stopped for the device, not for a solver error, and had written no record or curve. Its partial output is discarded and the same run is
   queued again on GPU 1. `run_rest.sh` now refuses to start unless CUDA_VISIBLE_DEVICES is 1. M1-021 timings on GPU 0 in that period may be affected.
4. **Label only, after the 1 mm results were seen.** `analyse.py` listed runs that were never made as "stopped". It now lists them as "not_run". No rule or number changed.
5. **Device move of the 0.75 mm, 27 mm run (2026-12-12).** The restarted run started on the RTX 3090 (GPU 1, lease 8d2f5c67d6) at 06:39 UTC. An operator ruling, passed on by
   the R25 planner, puts GPU work on the A2000s because the 3090s host language models for other projects. The executor stopped the run at 07:56 UTC, a little past half-way.
   This was not a solver stop. The partial output is discarded; no curve had been written. The same case and arguments were started again on an RTX A2000 (GPU 4, lease
   30773e49b7). **This run's device therefore differs from that of the five finished runs (RTX 3090).** Whether this FP32 case gives the same result on both
   devices has not been tested. `run_rest.sh` now takes the leased device index and refuses any other.
