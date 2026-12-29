# The Top-5 Fix Classes — v0.1 spec

Selection rule: a class qualifies only if (a) it is a documented recurring
cause of fab holds / engineering queries (EQs), (b) the fix is mechanical
and does not change electrical intent, and (c) the fix can be *verified*
by re-running Preflight / kicad-cli afterwards. Classes that fail (b) or
(c) — e.g. track-width and clearance violations — are flag-only, forever,
unless a future spec re-qualifies them.

Evidence base: KiCad Preflight RULES.md / COVERAGE.md (58 rules, classes
23–34), the DFM failure list in the 2026-12-18 research report (silk over
pads, mask webs, edge clearance, drill units, unclosed outlines), and
JLCPCB's documented #1 hold cause (Gerber outline, BOM part numbers, CPL
rotations failing EQ).

---

## FIX-1 — Silk-over-pad clipping (SILK_CLIP)

- **Answers:** silkscreen graphics/text overlapping exposed pads — a
  classic EQ / unreadable-or-missing-silk outcome. (Preflight class 30
  is a stated Gap today; FabReady adds the geometry check *as part of
  this fix*, using Preflight's geometry-lite pad shapes.)
- **Preconditions:** pad shapes are exactly modelled (circle/rect/oval/
  roundrect). Custom/trapezoid pads → abstain for that footprint.
- **Transform:** clip silk segments/arcs against each pad expanded by
  0.05 mm; remove silk fragments shorter than 0.1 mm created by clipping.
  Text is never moved or reworded; text overlapping a pad is flagged,
  not clipped (moving text changes intent).
- **Verify:** zero silk/pad overlaps remain on modelled pads; Preflight
  re-run shows no new findings; rendered diff lists every clipped item
  by footprint + coordinates.
- **Abstain:** any unmodelled pad in the footprint; silk that is a
  footprint's *only* identifying marking and overlaps by design
  (test-point markers) → flag with reason.

## FIX-2 — Board-outline endpoint snapping (OUTLINE_SNAP)

- **Answers:** BOARD_OUTLINE_OPEN (Preflight BLOCK) where the chain
  fails to close only because endpoints miss by a small gap.
- **Preconditions:** every unmatched endpoint pair is within **0.25 mm**;
  the chain is otherwise a single loop; no self-intersection after snap
  (checked).
- **Transform:** move each endpoint to the pair midpoint. Nothing else
  on Edge.Cuts is touched.
- **Verify:** outline closes within Preflight's 0.01 mm chaining
  tolerance; total outline area changes by < 0.1%; kicad-cli DRC
  (if present) no longer reports invalid outline.
- **Abstain:** any gap > 0.25 mm; multiple disjoint open chains; a chain
  that Preflight classifies as a notch/slot candidate; area change
  ≥ 0.1%. Those are design intent, not typos — flag only.

## FIX-3 — Zone refill (ZONE_REFILL)

- **Answers:** ZONE_UNFILLED (Preflight CAUTION) — zones with no usable
  stored fill export as missing copper.
- **Preconditions:** `kicad-cli` is installed and its version matches
  the project's KiCad major version. FabReady never implements its own
  zone filler.
- **Transform:** invoke KiCad's own refill (`kicad-cli pcb drc --refill-zones`
  path / KiCad action), save. No zone property (net, clearance, layer)
  is ever edited.
- **Verify:** every pour zone now has a usable filled polygon;
  Preflight geometry-lite zone checks run on the new fill; DRC
  finding count does not increase.
- **Abstain:** no kicad-cli, version mismatch, or refill produces new
  DRC errors → revert and report.

## FIX-4 — CPL rotation & format correction (CPL_FIX)

- **Answers:** CPL_PART_MISSING / CPL_UNKNOWN_REFERENCE are flags, but
  the *fixable* CPL class is wrong rotations / fab format — the
  best-documented cause of assembly EQs (this is what the bennymeg and
  Bouni fabrication toolkits exist to correct; Preflight class 34 is a
  stated Gap: "validates, does not generate or correct").
- **Preconditions:** footprint→rotation-offset entries come only from
  the versioned, tested offset table in `fabready/data/cpl_offsets.json`
  (built from the two open toolkits' published behaviour + verified
  against real orders in the user test; every entry carries its source).
  Unknown footprints get offset 0 and a flag — never a guess.
- **Transform:** generate/regenerate the CPL from the board (positions
  from footprint data, never hand-parsed CSV edits), apply offsets,
  emit in the target fab's exact format (JLCPCB first: Designator,
  Mid X, Mid Y, Layer, Rotation). Mid X is the stored X; Mid Y is the
  stored Y negated (KiCad's position-file convention — verified
  against esp-rust-board's shipped .pos files, 54/54, 2026-12-28).
  Bottom-side rotations are mirrored: `(180 − stored + offset) %
  360`. The earlier pass-through assumption was contradicted by the
  only real bottom-side production data available — both corne
  variants' shipped JLCPCB CPLs, where every one of the 328
  bottom-side submitted rotations equals the mirror formula
  (real-board benchmark Finding 5, 2026-12-28). Those files are
  shipped production files, not verified order records, so
  real-order confirmation (issue #2) is still outstanding; the
  formula follows the production-file evidence until then.
- **Verify:** CPL re-validated by Preflight (all board parts present,
  no unknown/duplicate refs); rotation table coverage % reported;
  a rotation visual-check sheet (per-footprint orientation markers)
  is included in the diff for human eyeballing.
- **Abstain:** footprint not in the offset table and not provably
  symmetric (e.g. 0201/0402 passives are rotation-safe only for
  0/180 — polarised parts are never assumed symmetric).

## FIX-5 — BOM LCSC scrub & exact-match substitution (BOM_SCRUB)

- **Answers:** BOM_MISSING_MPN / BOM_PLACEHOLDER_MPN, PART_OUT_OF_STOCK /
  PART_OBSOLETE, and JLCPCB Basic-vs-Extended cost/stock risk — from
  live LCSC data, not Preflight's offline sample dataset.
- **Dialects (report-only mode, 2026-12-28):** before any check, the
  scrub re-reads the BOM's own columns (Preflight's parser takes the
  first header matching each field): a quantity-less BOM (JLCPCB's
  own format) has no quantity to mismatch — quantity is the
  designator count; a populated second LCSC column shadowed by an
  empty first one is read from the populated column; the `PN` /
  `PN_1` and `Quantity Per PCB` header spellings are recognised.
  The re-read is disclosed in the report and never overrides a
  populated column the parser picked (real-board benchmark
  Finding 7).
- **Transform, in strict order:**
  1. Fill a missing LCSC number only when the schematic MPN maps to
     exactly one LCSC part.
  2. Fix BOM quantity = reference count, and merge duplicate-reference
     rows (BOM_QUANTITY_MISMATCH / BOM_DUPLICATE_REFERENCE) — arithmetic,
     not judgement.
  3. Substitute an out-of-stock/obsolete/Extended part **only** when a
     candidate matches on *all* of: value (semantic, incl. tolerance
     where both state it), footprint/package, and pin count — and is
     in stock and Basic (or cheaper Extended). The diff shows old/new
     LCSC numbers, stock, and price side by side.
- **Verify:** substituted BOM re-runs Preflight BOM checks clean;
  semantic value check (Preflight v0.6 online-mode rule family) passes
  for passives.
- **Abstain:** any attribute stated on one side only is never inferred;
  multiple equally-matching candidates → present ranked options, do not
  pick; active ICs with same-package variants (voltage/temp grades)
  → flag only unless the full part number matches exactly.

---

## Explicitly flag-only (not in the five, by design)

Track/drill/via/annular-ring below fab minimums; copper clearance and
copper-to-edge; ERC/parity conflicts; footprint mismatches. FabReady
reports these with the fab consequence ("JLCPCB will raise an EQ /
offer advanced process") and a suggested human action — it does not
touch the copper. This boundary is the trust claim: a tool that only
fixes what it can prove is a tool users let touch real boards.
