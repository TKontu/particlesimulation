# Design toward large 3D housings with fixed supply and drain flows

The operator (TKontu) stated the product target on 2026-12-11, through the loop manager.

The system should eventually simulate a large, complex 3D housing with supply and drain points at fixed flow rates, and show the flow channels and paths inside the housing. Design every increment with that goal in mind. This decision does not change scope: emitters and sinks with prescribed flow, CAD-derived geometry and housing drainage are already in [architecture.md](../../architecture.md) (§3 and the `Emitter` / `Sink` scene types). It turns them into the target that near-term work must not close off.

Design constraints for near-term items, M1-007 performance included:

- **Geometry is general.** New code should not depend on box housings or analytic gear predicates. Keep wall and body handling behind an interface that a triangle-mesh or signed-distance representation of an imported housing can implement later. The bundled cases remain as regression fixtures.
- **Cases are data, not code paths.** Add capabilities to a general case description (bodies, walls, emitters, sinks, collectors, gauges) instead of new hard-coded case types like `gear_sump`.
- **Supply and drain are prescribed flows.** Plan emitters and sinks as fixed mass or volume flow rates with a declared ramp. The mass ledger is inflow − outflow − captured = change in inventory, so steady-state runs balance.
- **Scale is millions of particles.** Size memory layout, precision (FP32 particle maths), neighbour search, output and peak device memory for 10^6–10^7 particles on one GPU first. Leave multi-GPU and adaptive resolution open (existing modules).
- **Flow paths are an output.** Keep particle identity and provenance stable, so later items can report paths, residence time and source-to-sink shares (measurement module), and render them on the review page.

When an item makes a choice that would block one of these, the planner records it as debt with a follow-up item or returns it for a decision.
