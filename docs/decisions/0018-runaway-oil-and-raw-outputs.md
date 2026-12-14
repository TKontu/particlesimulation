# Runaway oil is removed and counted; raw run outputs leave git

The operator (TKontu) decided both on 2026-12-14, through the loop manager (rulings with the references runaway and run-outputs). Written down by the planner (LLM-built, supervised round 3 after the restart).

## Rulings

1. Runaway particles are removed and counted instead of stopping the run. A run fails when more than 1 % of the oil has been excluded. Then the 2 mm splash run goes to 0.30 s.
2. Run summaries stay in git. Bulky raw run outputs are kept outside git and linked from the record.

## How the planner carries them out

- Runaway means faster than the existing speed limit, a tenth of the sound speed unless the case says otherwise. The limit itself does not change. The share is all oil excluded since the start over the initial oil.
- It applies to scene cases with a circulating pool, which is the splash case. Tank, dam-break, ring and gear cases still stop at the limit: they are checks, and an excluded particle would hide a failed one. ([M1-081](../../backlog/items/M1-081.md))
- Excluded oil is its own line in the mass balance. Reaching the end this way is not a cure of the stop, and no record calls it one.
- Raw outputs above 100 kB move to a data folder outside the checkout, each with its checksum in a list in git. Git history is not rewritten, so old links keep working and a clone does not get smaller. ([M1-082](../../backlog/items/M1-082.md))
