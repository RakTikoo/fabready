# Benchmark plan — SkillScan standard

Rule: public, reproducible, our own measured numbers only. No claim
ships that the benchmark does not carry. Benchmark runs *before* the
user test and is re-run at every release.

## Status (2026-12-22)

A first, smaller corpus exists and is measured: `benchmark/` in this
repo — 24 synthetic cases over the four shipped behaviours (FIX-5
scrub, FIX-4 CPL, FIX-2 snap, package mode), expectations
hand-authored from the documented behaviour, runner and results
committed, and the repo test suite runs the corpus so a release
cannot ship with the proof stale. At FabReady 0.2.0, 24/24 cases
match their expectations; the measured record is on the proof page
(https://raktikoo.github.io/fabready/proof.html).

The corpus planned below — real boards, ≥20 mutated variants per
class, the abstain suite at corpus scale, package acceptance, time
saved, first-pass EQ rate — is still **not built**, and the metric
bars below have not been measured against anything. The synthetic
corpus does not satisfy this plan; it is the floor, not the
benchmark.

## Update (2026-12-28, working record — not published)

A first real-board run exists in a scratch clone (`realboard/`
harness + `REPORT.md` + `results.json`): the three Preflight-corpus
boards (esp-rust-board, upsy-desky, piantor L/R) through CPL
generation, outline analysis, the real esp BOM through the scrub,
package mode on all three projects, and 60 mutation cases
(20 CPL rotation scrambles, 20 outline gaps, 20 BOM mutations —
all 60 met their pre-set expectations). Headline results: the CPL
base rotation transform is verified against esp-rust-board's own
KiCad position files (54/54 rotations match), but the same
comparison found **CPL Mid Y is sign-flipped on every row** (stored
board Y emitted unchanged; JLCPCB expects the position-file value)
— a defect the synthetic corpus could not catch because its CPL
expectations encode the same assumption. Bottom-side rotation
remains unverified with a documented conflict (pass-through vs the
`(180 − rot)` mirror in practitioner documentation); per-part
offsets (issue #2) remain unverified by design. This addendum is a
pointer to the working record, not a results publication.

**Follow-up (2026-12-28, later the same day):** the Mid Y defect is
fixed and pushed to `main` (commit `1144a68`, 2026-12-28) and
published in release 0.2.2 (2026-12-28):
Mid Y is now emitted as the stored Y negated, the synthetic corpus
carries position expectations, and the re-run matches
esp-rust-board's position files at Mid Y 54/54 (Rotation and Layer
still 54/54; suite 96 tests OK; synthetic benchmark 24/24). The same
follow-up fixed the package-mode BOM discovery gap (Finding 3:
content-based discovery; the real esp BOM is now found). Detail in
`realboard/REPORT.md`, "Follow-up" section.

**Expansion round (2026-12-28, later still):** the real-board
corpus grew from 4 to 15 boards (11 more openly licensed OSHW
projects; sources and licences in `realboard/SOURCES.md`). The
expansion found a new defect the first round could not reach:
**CPL generation silently emits an empty CPL on KiCad 5
(`(module ...)` format) boards** — 0 parts, no error, on 7 of the
15 boards (679 footprints). It also produced the first
discriminating bottom-side rotation evidence: on the two corne
variants' shipped JLCPCB CPLs (164 bottom-side parts each), every
submitted rotation equals the `(180 − stored) % 360` mirror
formula, so pass-through would be wrong on 125–127 of 164 parts
per board — strong evidence from shipped production files, still
short of the real-order evidence issue #2 asks for. Full record:
`realboard/REPORT.md`, "Expansion round" section.

**Fix round (2026-12-28, later still):** all expansion findings
were fixed on `main` after the 0.2.2 release and published in
release 0.2.3 (2026-12-28).
KiCad 5 `(module ...)` boards are read (accounting now balances
on 15/15 boards; KiCad 5 `virtual` modules excluded as KiCad's
position files exclude them; an empty CPL now always carries a
plain warning); bottom-side rotation follows the mirror formula
— the re-run reproduces both corne production CPLs exactly
(rotation 164/164 each), while KiCad .pos bottom rotations now
differ by exactly that mirror term (the two file types use
different conventions; the CPL follows the submission files);
`REF**` placeholder designators are skipped-unannotated; the BOM
scrub re-reads the three misread dialects (quantity-less BOMs
flag 0 rows, was 21/21; ferris 48 → 2 flags, both genuine); and
package mode returns an abstain verdict on a board-less folder
instead of raising. Mutations after the fixes: CPL scrambles
20/20 + 22/22 (all expansion cases now applicable), outline gaps
75/75, BOM 20/20. Suite 96 → 118 tests. Full record:
`realboard/REPORT.md`, "Fix round" section.

## Alternatives compared

| System | Shape | What we compare on |
|---|---|---|
| KiCad DRC/ERC alone (kicad-cli) | checker, no fixes | findings found, fixes applied (0 by construction) |
| bennymeg JLCPCB Fabrication Toolkit | generator plugin | CPL correctness, package acceptance |
| Bouni kicad-jlcpcb-tools | generator + live parts | BOM/LCSC assignment accuracy |
| KiBot | CI output pipeline | package completeness in CI |
| KiCad Preflight (our engine) | checker | findings baseline — FabReady must never *lose* a Preflight finding silently |
| Manual (documented human workflow) | — | time from "design done" to "order placed" |

## Corpus

- **Real boards:** the open KiCad corpus Preflight already uses
  (licences recorded in its corpus/SOURCES.md — e.g. esp-rust-board,
  upsy-desky, piantor), plus any board a test user donates with licence
  noted. No board enters the corpus without a recorded licence/source.
- **Mutated boards:** each fix class gets ≥20 injected-fault variants
  per base board (silk shifted over pads, outline endpoints offset by
  0.05/0.1/0.24/0.26/1.0 mm, zones saved unfilled, CPL rotations
  scrambled, BOM rows with dead/Extended LCSC numbers).
- **Adversarial boards (the abstain suite — the important one):**
  intentional edge connectors (copper-to-edge by design), test-point
  silk markers, outline notches and routed slots, polarised parts with
  symmetric footprints, same-package IC grade variants, silk text that
  must not move. Expected behaviour on every one: **flag, do not fix.**
  A single silent wrong fix fails the release, regardless of other scores.

## Metrics (published with method, corpus version, and raw results)

1. **Fix precision** — correct fixes / all fixes attempted, per class.
   Bar to proceed to user test: ≥ 98% on mutated corpus, 100% on the
   adversarial abstain suite.
2. **Fix recall** — injected faults fixed / injected faults, per class
   (abstains on genuinely ambiguous cases count separately, not as misses).
3. **Package acceptance** — packages passing Preflight gerber-mode +
   fab online viewer checks without manual repair.
4. **BOM scrub precision** — substitutions a human reviewer judges
   exact-match / all substitutions. Bar: 100% on corpus; the rule is
   exact-match or abstain, so anything less is a bug.
5. **Time saved** — median minutes, design-done → order-ready,
   FabReady vs manual, measured in the user test (not the lab corpus).
6. **First-pass EQ rate** (user test only, the headline metric):
   boards ordered on a FabReady package that pass fab EQ first time /
   all such boards, vs each user's own previous-board rate if known.

## Honesty rules

- KiCad 9/10 files: benchmarked separately; until they pass the same
  bars, FabReady abstains on them (inherits Preflight's
  KICAD_VERSION_UNTESTED stance).
- Any metric that cannot be measured is reported as "not measured",
  never estimated.
- Results page is built locally first; publishing it is a public-facing
  action → Rakshit's go-ahead.
