# GPU work is always queued

The operator (TKontu) decided this on 2026-12-14, through the loop manager (ruling with the reference gpu-queue). Written down by the planner (LLM-built, supervised round 4 after the restart).

## Ruling

Keep GPU work queued in `gq` if it pushes things forward; the queue decides what runs next.

- Lanes submit their next runs with `gq run` instead of waiting for a free card or idling between runs. Claims follow the GPU rules in AGENTS.md.
- The planner keeps useful assigned runs ahead. An empty queue is fine when nothing useful is ready (clarification below).
- The rules for overflow on an RTX 3090 do not change: never queue for one.
- Running lanes are not interrupted.

## How the planner carries it out

- A queued run belongs to an assignment and has its rules committed before it starts. The queue is not filled with runs that answer no question; if none is ready, the handoff says so.
- A run whose input is the result of an earlier run waits for that run by its process ID, then joins the queue.
- A queued run that an earlier result has made pointless is taken out of the queue by its lane.

## Clarification of 2026-12-14

The operator, through the loop manager: "Always queued, if it pushes things forward".

- Only runs that move the main path or an open question forward are queued.
- No filler, repeat or busy-work runs to keep a card occupied. An empty queue is fine when nothing useful is ready.
