# Real-board benchmark — first run (2026-12-28)

Measured against FabReady 0.2.1 (repo head `1f779ee`) with the KiCad
Preflight engine from the sibling checkout. Harness:
`realboard/run_realboard.py`; raw record: `realboard/results.json`.
Expectations were written from the documented behaviour (README,
docs/TOP5_FIXES.md, docs/BENCHMARK.md) before the harness ran.
Nothing in this record is published; it is a working record in a
scratch clone.

## Boards used (test inputs only — not redistributed)

Kept outside this clone in `../fabready-realboard-inputs/`, copied
from the KiCad Preflight corpus; licences as recorded in that
corpus's `SOURCES.md`:

| Board | Source | Licence | Format | Footprints |
|---|---|---|---|---|
| esp-rust-board | esp-rs/esp-rust-board @ efe1e8a | CERN-OHL v2 Permissive | KiCad 6 | 96 |
| upsy-desky | tjhorner/upsy-desky @ c64216b | MIT | KiCad 7/8 | 48 |
| piantor left + right | beekeeb/piantor @ cd847af | GPL v3 | KiCad 6 | 36 each |

esp-rust-board also ships a real BOM (`esp-rust-board.csv`), real
Gerbers + drill files, and KiCad's own exported position files
(`placement/*-pos.csv`) — used below as ground truth.

KiCad itself is **not runnable in this environment** (the local
`kicad-cli` is a wrapper whose target tree is absent), so no fresh
Gerber/position exports could be generated; the esp project's shipped
exports stand in for them. Fab online-viewer package acceptance and
the plan's time-saved / first-pass-EQ metrics are user-test metrics:
**not measured**, as the plan requires.

## Per-board results (unmodified boards)

| Board | CPL emitted / excluded / skipped | Every footprint accounted | FIX-2 outline verdict | Board file byte-identical after all runs |
|---|---|---|---|---|
| esp-rust-board | 54 / 42 / 0 | yes (54+42+0 = 96) | abstain — unmodelled items (gr_arc, gr_circle) | yes |
| upsy-desky | 45 / 3 / 0 | yes (48) | abstain — unmodelled item (gr_rect) | yes |
| piantor left | 29 / 7 / 0 | yes (36) | abstain — unmodelled items (gr_arc) | yes |
| piantor right | 29 / 7 / 0 | yes (36) | abstain — unmodelled items (gr_arc) | yes |

- No crashes, no duplicate designators, no skipped footprints on any
  real board. The offset table is empty, so all 157 emitted parts
  across the four boards were flagged "unknown offset — offset 0,
  flagged", exactly as documented.
- Polarised parts on real boards (esp D1–D9: SOD diodes, LEDs incl. an
  SK6812; upsy D1–D2) were all flagged polarised and **none was
  rotated** (offset applied 0, output rotation = stored rotation).
  This is the abstain-suite behaviour the plan makes release-critical:
  on real boards it held, 11/11 polarised parts.
- FIX-2 on real outlines: all four boards carry outline geometry v1
  does not model, and on all four the verdict was a clean abstain
  with nothing written. Real-world outlines are mostly in the
  unmodelled class — the snap path is exercised by mutations below,
  not by unmodified real boards.

## CPL vs ground truth (esp-rust-board's own KiCad position files)

JLCPCB's published KiCad workflow ("How to generate the BOM and
centroid file from KiCad", jlcpcb.com/help) takes KiCad's `.pos` CSV
and renames the headers only — Ref→Designator, PosX→Mid X,
PosY→Mid Y, Rot→Rotation, Side→Layer — so the `.pos` values are
JLCPCB's expected CPL values before per-part reel offsets. Comparing
FabReady's CPL for the same board, all 54 placed parts, ref sets
exactly equal:

| Field | Match |
|---|---|
| Designator set | 54/54 (identical) |
| Layer (Side) | 54/54 |
| Rotation (mod 360) | **54/54** |
| Mid X | 53/54 (see bottom note) |
| Mid Y | **0/54 — every value is the exact negation of the expected value** |

### Finding 1 (defect): CPL Mid Y has the wrong sign

KiCad stores board Y pointing down; its position files negate Y, and
JLCPCB expects the position-file values. FabReady emits the stored
board Y unchanged, so on a real board **every row's Mid Y is
sign-flipped**: a CPL produced today would place every part mirrored
across the X axis. The synthetic corpus did not catch this because
its CPL expectations were written from the same pass-through
assumption stated in `cpl_fix.py`'s docstring. Fix precision for the
CPL as a JLCPCB submission is therefore currently 0 on the Y field —
this is the benchmark's headline result, and it is a code defect to
fix, not a measurement dispute: the negation is exact on 54/54 rows.

### Bottom-side note (one sample, not a verdict)

The board's only bottom-side entry is a logo graphic (G***, not an
electrical part): KiCad's position file negates its X as well as its
Y (the bottom view convention), while practitioner documentation for
the JLCPCB CPL states Mid X is never mirrored. The two sources
disagree and one graphic part cannot settle it; bottom-side Mid X is
recorded as **not decided** by this run.

## CPL rotation verification (issue #2)

Issue #2 asks for per-part rotation offsets verified against a real
JLCPCB order. Split verdict:

- **Base rotation transform — VERIFIED for the top side.** FabReady
  emits the stored KiCad rotation (mod 360); on 53/53 real top-side
  parts that equals KiCad's own position-file Rot exactly, and
  JLCPCB's published workflow takes that value into the CPL
  unchanged. The scramble mutation series (below) confirms the
  transform mechanically: injected rotation changes propagate to the
  CPL exactly, with no other row touched.
- **Bottom-side rotation — NOT VERIFIED, with a documented conflict.**
  FabReady passes the stored rotation through for bottom parts (the
  docstring's "stored pre-mirrored" claim). Independent practitioner
  documentation for JLCPCB (the cplfix.com series, citing erfi.dev,
  tscircuit FAB-NOTES and the pnp-fixer; the same mirror is built
  into the JLCPCB-recommended Fabrication Toolkit's transformation
  approach) states the CPL rotation for a bottom part must be
  `(180 − stored + delta) % 360`. The real corpus contains exactly
  one bottom-side entry — a logo graphic at 180°, which cannot
  discriminate (and is not a placed part). This stays unverified
  until a real bottom-side part at a non-180° rotation is checked
  against a real JLCPCB order or preview, which is exactly the
  evidence issue #2 exists to collect. **Until then, FabReady's
  bottom-side rotations carry a documented risk of being wrong by
  the mirror term.**
- **Per-part reel offsets (the offset table itself) — still
  unverified, by design.** No real order data exists yet; the table
  stays empty and every part is flagged rather than guessed. The
  mechanism is corroborated: JLCPCB's guide and the Fabrication
  Toolkit README both document per-footprint rotation corrections
  (the Toolkit ships a corrections table) because KiCad and JLCPCB
  library orientations differ per footprint family. Issue #2 remains
  open and correctly labelled; this run verifies the transform the
  offsets would be added to (top side), not any offset value.

## Mutation series (injected faults on copies of the real boards)

60 cases, expectations set in advance from the documented rules:

| Series | Cases | Passed | Notes |
|---|---|---|---|
| CPL rotation scramble (esp + upsy; 1–6 footprints rotated by −180°…+270°) | 20 | **20** | Each scrambled ref's CPL rotation shifted by exactly the injected delta (mod 360); all other rows unchanged; flagged/excluded/skipped sets unchanged |
| Outline gap (each board's outline replaced by a gr_line rectangle over its own bounding box; one mid-edge gap of 0.05 / 0.10 / 0.24 / 0.26 / 1.0 mm) | 20 | **20** | Snap at ≤ 0.24 mm (12/12, apply() succeeded), abstain at 0.26 and 1.0 mm (8/8) |
| BOM mutations on the real esp BOM (quantity inflated ×5, designator dropped ×5, dead LCSC ×5, duplicate row ×3, placeholder MPN ×2) | 20 | **20** | Quantity mismatches, duplicate and placeholder flags fired as documented; no substitution or fill proposal was ever produced for a real part |

Fix precision/recall on the injected classes, as far as this run
measures them: CPL transform 20/20, outline snap verdicts 20/20,
BOM flag classes 20/20 — subject to Finding 1, which sits outside
the mutation frame (it is in the base output, not in a fix).

### Finding 2 (blind spot, documented behaviour): dead LCSC numbers

The clean real BOM (27 rows, real LCSC numbers, MPN column empty)
draws only two flags — one row with neither MPN nor LCSC. Rows whose
only identifier is an LCSC number get no dataset verdict at all
(`PART_NOT_IN_SAMPLE_DATA` fires only for MPN-carrying rows), so
replacing a live LCSC number with an invented dead one changes the
scrub output by exactly nothing (5/5 variants). This matches the
documented phase scope (live LCSC lookup is not built; the SAMPLE
dataset cannot judge real parts), but it means FIX-5 on a real BOM
today checks arithmetic (quantities, duplicates, placeholders) and
cannot say anything about whether the LCSC numbers themselves are
real. Recorded so the limit is measured, not assumed.

### Finding 3 (real-layout friction): package mode BOM discovery

Package mode on the esp project assembled all Gerbers and drills
correctly, generated the CPL (54 parts), and then reported
**incomplete: "no *bom*.csv in the project"** — the project's real
BOM is named `esp-rust-board.csv` (and sits in a folder named
`bom/`), and discovery requires the filename itself to contain
"bom". The verdict is honest and names the problem, and a rename
fixes it, but on this real project layout the package cannot reach
"ready" as shipped. (The F.Fab Gerber was correctly left out as an
unidentified, non-required layer.)

Package mode on upsy-desky and piantor (no exported Gerbers in the
project) abstained with the correct instruction to export from
KiCad — the documented behaviour, since FabReady never generates
Gerbers. Package acceptance in the plan's full sense (Preflight
gerber-mode + fab online viewer) is **not measured**: the viewer is
an online check, unavailable here.

## Not measured (per the plan's honesty rules)

- Package acceptance by a fab's online viewer; time saved;
  first-pass EQ rate (user-test metrics).
- Zone-fill and silk-over-pad mutation classes: they belong to
  Preflight checks / unbuilt fix classes (FIX-1, FIX-3 not built),
  not to a shipped FabReady fix; no FabReady verdict is claimed.
- Bottom-side CPL rotation and bottom-side Mid X (one graphic
  sample; see above).
- KiCad 9/10 boards: none of the corpus boards is KiCad 9/10
  format; the plan's separate-barring for those versions stands.

## Suite

Repo test suite after this work: **88 tests, OK** (unchanged — this
run added no repo tests; the harness lives in `realboard/`).

## Follow-up (2026-12-28, same day): Findings 1 and 3 fixed

Both fixes were pushed to `main` on 2026-12-28 (commit `1144a68`);
they are on `main` only, not yet in a published release. The
pre-fix record is
preserved as `REPORT-prefix.md` / `results-prefix.json` next to this
file; `results.json` now holds the post-fix re-run.

- **Finding 1 (Mid Y sign) — FIXED.** `generate_cpl` now emits Mid Y
  as the stored board Y negated (KiCad position-file convention);
  the pass-through claim in the module docstring is corrected. Mid X
  was re-verified against the same position files, not assumed: it
  matches on all 53 top-side parts and stays pass-through. The one
  remaining X mismatch is the bottom-side logo graphic G*** (KiCad
  negates bottom X in its .pos; practitioner documentation says Mid
  X is never mirrored) — still **not decided**, untouched.
  Re-run against esp-rust-board's position files: **Mid Y 54/54**
  (was 0/54, exact negation 54/54 → now 0), Rotation 54/54, Layer
  54/54, Mid X 53/54 (G*** only). Mutations unchanged: 20/20 × 3.
- **Corpus correction.** The synthetic benchmark's CPL cases now
  carry `positions` expectations (Mid X as stored, Mid Y negated)
  and the runner checks them; three unit expectations in
  `tests/test_cpl_fix.py` that encoded pass-through Y were corrected,
  and a new `MidYConventionTest` regression class encodes the esp
  evidence directly (C1: stored (151.4348, 90.6272) → CPL
  (151.4348, −90.6272), plus the negative-stored-Y and zero-Y cases).
- **Finding 3 (BOM discovery) — FIXED.** Package mode now falls back
  to content when no CSV is named *bom*: a project CSV whose header
  row carries a designator column plus another BOM column (Preflight's
  own header aliases) is a candidate; position files are excluded by
  their PosX/PosY columns, and byte-identical candidate copies are
  treated as one BOM (the Gerber dedupe rule), recorded in the report
  as `identical_copies`. On the real esp project the BOM is now found
  (`bom/esp-rust-board.csv`, 27 rows, root copy recorded as an
  identical copy) and the package verdict is incomplete for a genuine
  reason only: one BOM row (U2) carries no LCSC number.
- **Counts:** suite 88 → **96 tests, OK**; synthetic benchmark
  **24/24** (now including the position expectations).

## What remains undone

1. ~~Fix Finding 1 (Mid Y sign) and re-run this benchmark; the
   synthetic corpus's CPL expectations need the same correction.~~
   Done — see the follow-up section above (fix pushed to `main`,
   commit `1144a68`).
2. Decide bottom-side rotation (mirror vs pass-through) from a real
   order or JLCPCB preview of a bottom-side part at a non-180°
   rotation — issue #2's evidence standard; then encode the verdict
   as a test.
3. Populate the offset table only from verified orders (issue #2).
4. ~~BOM discovery by content, not only by filename (Finding 3).~~
   Done — see the follow-up section above.
5. KiCad 9/10 real boards, and the ≥20-variant classes for the
   remaining plan mutations (zones, silk) if those fix classes are
   ever built.
