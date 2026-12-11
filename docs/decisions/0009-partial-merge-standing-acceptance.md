# 0009 Standing acceptance of named partial merges

Date: 2026-12-11. Decided by: operator (ruling on "R18/A1 ledger"), relayed by the loop manager.

A merge that is partial, names its failed required check, and names a follow-up backlog item is
accepted as merged-partial without asking the operator (round.py resolve --accept-failed, citing
this decision as the ruling). A round that waits on an operator ruling always completes with
--wake-on so a ruling note wakes the loop.
