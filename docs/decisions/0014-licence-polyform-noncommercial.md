# Licence: PolyForm Noncommercial 1.0.0, with commercial licences for companies

The operator (TKontu, Tuomo Vendelin) decided on 2026-12-13, through the loop manager.

## Decision

1. **Licence.** The repository is licensed under the PolyForm Noncommercial License 1.0.0 (`LICENSE.md`, the official 1.0.0 text unchanged). The `Required Notice:` line in `NOTICE` must travel with every copy, fork and derived work, which gives attribution in forks. It is a source-available licence, not open source in the OSI sense, and is not described as open source.
2. **Business model: dual licensing.**
   - Free: individuals for personal, non-commercial use, and the noncommercial organisations the licence names (charities, education, public research, government).
   - Companies and commercial use need a separate commercial licence from the copyright holder (`COMMERCIAL.md`).
   - The commercial licence terms are written later, with legal review, before a first sale.
3. **Keeping that possible.**
   - The copyright holder must own, or be licensed to relicense, all code. Before accepting outside contributions, introduce a contributor licence agreement.
   - No copyleft code (GPL, LGPL, AGPL) and no code without a licence or under a source-available licence is copied in. Decision 0013, item 5 already says so.
   - Permissive code that is copied (MIT, BSD, Apache-2.0, ISC) keeps its own licence and is listed in `THIRD_PARTY_NOTICES`.
   - External tools such as DualSPHysics may be run for comparison but are not shipped with the product.
4. **Checks the loop adds.**
   - A dependency licence check in the local gate (for example `cargo-deny` with an allow-list of permissive licences). A copyleft dependency fails the gate.
   - `license-file` set in the crate manifests.
   - A one-time audit of existing code for copied third-party pieces, recorded in `THIRD_PARTY_NOTICES`.
5. **Workflow pack.** The reconcile-loop pack files (`.agent/`, `scripts/` and similar) are the copyright holder's own work and fall under the same licence. Their earlier separate MIT file was removed by the operator on 2026-12-11.

This record is not legal advice. Get legal review before commercial terms are offered.
