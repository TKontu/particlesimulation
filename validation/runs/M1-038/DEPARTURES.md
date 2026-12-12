# M1-038 departures from RULES.md

LLM-built. RULES.md itself is unchanged.

1. **One repeat of floor0 (2026-12-12, written after the seven half-length runs and before this repeat).** floor0 stopped between 0.84 and 1.53 s because a particle had 193 neighbours and the
   list holds 192. The rules decide "suction is the cause" from floor0 alone and do not repeat stopped runs, so that word would stay open for a storage reason. `floor0_nb384` repeats it with room for
   384 neighbours and nothing else changed. It is used for the cause only, never as a candidate setting. If it stops too, that is reported and it is not repeated again.
