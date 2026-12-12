# M1-009 departures from PROTOCOL.md

Dated log, LLM-built. PROTOCOL.md itself is unchanged.

1. **Fewer members (2026-12-12 05:15 UTC, before `analyse.py` was run on any full run).** The 1 mm 27 mm run took 0.54 h against a forecast
   of 0.11 h. The raw curves of the two finished 1 mm runs had been looked at by then. All 12 runs would take more than 6 GPU h, so the 0.75 mm part
   drops from three members to one per fill and the 1 mm part from three to two, as the packet directs. By the protocol's own rule a setting with fewer
   than two complete members is unresolved, so **the 0.75 mm spacing cannot return a verdict, and the item outcome cannot be "persists" or "absent"**.
   The single 0.75 mm runs are reported as exploratory.
2. **No rule for a failed end check.** Both finished runs fail the solver's end check: some liquid is lodged inside the housing side
   walls, less than one spacing deep. The mass balance is exact. The protocol did not foresee this. Such runs are kept in the analysis and marked.
