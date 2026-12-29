# Real-board benchmark — first run (2026-12-28)

Measured against FabReady 0.2.1 (repo head `1f779ee`) with the KiCad
Preflight engine from the sibling checkout. Harness:
`realboard/run_realboard.py`; raw record: `realboard/results.json`.
Expectations were written from the documented behaviour (README,
docs/TOP5_FIXES.md, docs/BENCHMARK.md) before the harness ran.
This record is kept in the repository under `realboard/` (first
committed with the 2026-12-28 fix push, `1144a68`).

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

Both fixes were pushed to `main` on 2026-12-28 (commit `1144a68`)
and published in release 0.2.2 (2026-12-28). The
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
   ever built. (Corpus size itself is addressed by the expansion
   round below: 4 → 15 boards.)

## Expansion round (2026-12-28): 4 → 15 boards

Measured against FabReady 0.2.2 (repo head `a341a8a`, the release
commit) with the same harness, generalised so any board shipping
KiCad position files (CSV or legacy text `.pos`) or a shipped
JLCPCB CPL can be compared field-by-field. `results.json` now
holds this round's full record (the previous post-fix record is
preserved in git history). New boards were sourced as tarballs of
exact commits with licences read from the extracted trees —
sources, SHAs and licences in `realboard/SOURCES.md`. Boards are
test inputs only and are not redistributed.

| Board | Source | Licence | Format | Footprints |
|---|---|---|---|---|
| corne-cherry | foostan/crkbd @ 1747b26 | CC BY 4.0 + MIT | KiCad 7-era (20221018) | 180 |
| corne-chocolate | foostan/crkbd @ 1747b26 | CC BY 4.0 + MIT | KiCad 7-era (20221018) | 180 |
| lily58-pro | kata0510/Lily58 @ 58c6497 | MIT | KiCad 5 (20171130) | 87 |
| sofle-pico | josefadamcik/SofleKeyboard @ fb294f7 | MIT | KiCad 7-era (20221018) | 116 |
| sofle-rgb | josefadamcik/SofleKeyboard @ fb294f7 | MIT | KiCad 5 (20171130) | 97 |
| orangecrab-r021 | orangecrab-fpga/orangecrab-hardware @ c511d56 | CERN OHL v1.2 | KiCad 5 (20171130) | 163 |
| fomu-pvt | im-tomu/fomu-hardware @ 9fdebed | CC BY-SA 4.0 + TAPR OHL 1.0 | KiCad 5 (20171130) | 55 |
| ulx3s | emard/ulx3s @ 6a92cec | MIT-style | KiCad 7-era (20221018) | 235 |
| ferris-01-base | pierrechevalier83/ferris @ abc96ad | Solderpad 2.1 | KiCad 5 (20171130) | 98 |
| ferris-02-bling | pierrechevalier83/ferris @ abc96ad | Solderpad 2.1 | KiCad 5 (20171130) | 145 |
| framework-microcontroller | FrameworkComputer/ExpansionCards @ 2904a95 | CC BY 4.0 | KiCad 5 (20171130) | 34 |

### Per-board results (unmodified boards)

Corpus totals: 15 boards, 1,606 footprint nodes, 804 emitted,
121 excluded, 2 skipped. No run crashed on any board, and every
board file was byte-identical after all runs.

| Board | CPL emitted / excluded / skipped | Every footprint accounted | FIX-2 outline verdict |
|---|---|---|---|
| esp-rust-board | 54 / 42 / 0 | yes (96) | abstain — unmodelled items (gr_arc, gr_circle) |
| upsy-desky | 45 / 3 / 0 | yes (48) | abstain — unmodelled item (gr_rect) |
| piantor left | 29 / 7 / 0 | yes (36) | abstain — unmodelled items (gr_arc) |
| piantor right | 29 / 7 / 0 | yes (36) | abstain — unmodelled items (gr_arc) |
| corne-cherry | 166 / 14 / 0 | yes (180) | abstain — unmodelled items (gr_arc, gr_circle, gr_curve) |
| corne-chocolate | 166 / 14 / 0 | yes (180) | abstain — unmodelled items (gr_arc, gr_circle, gr_curve) |
| lily58-pro | **0 / 0 / 0** | **no (87)** | already closed — clean no-op |
| sofle-pico | 99 / 15 / 2 | yes (116) | abstain — unmodelled items (gr_arc) |
| sofle-rgb | **0 / 0 / 0** | **no (97)** | abstain — 30 disjoint Edge.Cuts chains (notch/slot/cutout candidates) |
| orangecrab-r021 | **0 / 0 / 0** | **no (163)** | abstain — unmodelled items (gr_arc) |
| fomu-pvt | **0 / 0 / 0** | **no (55)** | abstain — unmodelled items (gr_arc) |
| ulx3s | 216 / 19 / 0 | yes (235) | already closed — clean no-op |
| ferris-01-base | **0 / 0 / 0** | **no (98)** | abstain — unmodelled items (gr_arc) |
| ferris-02-bling | **0 / 0 / 0** | **no (145)** | abstain — unmodelled items (gr_arc) |
| framework-microcontroller | **0 / 0 / 0** | **no (34)** | abstain — unmodelled items (gr_arc) |

### Finding 4 (defect): CPL generation silently emits an empty CPL on KiCad 5 boards

Every KiCad 5 board in the corpus (file version 20171130, which
stores footprints as `(module ...)` instead of `(footprint ...)`)
produced an **empty CPL with no error**: 0 emitted, 0 excluded,
0 skipped, against 34–163 real footprints per board — 679
footprints across 7 boards. The cause is visible in the code:
`fabready/fixes/cpl_fix.py` iterates only
`children(root, "footprint")`, so `(module ...)` footprints are
never seen, and nothing in the coverage report says the board's
format was not understood — the report reads as "a board with no
parts". A user running FabReady on a KiCad 5 design (or a KiCad
6/7 design saved from one, a common case for long-lived OSHW
projects) would receive an empty CPL file and no warning. The
FIX-2 outline analyser, which reads root-level items rather than
footprints, works on the same boards (abstain / already-closed
verdicts above, all expectations met), so the gap is specific to
the footprint-reading path. Recorded with evidence; **not fixed
in this round**, per the round's rules.

Polarised-part behaviour held on every board where CPL generation
ran: 100 polarised parts flagged across corne-cherry (4),
corne-chocolate (4), sofle-pico (61) and ulx3s (31), plus the
original boards' 11 (111 in total) — none rotated (offset 0,
output = stored).

### CPL vs ground truth (expansion boards)

Six expansion boards ship ground truth. Two kinds: KiCad position
files (sofle-pico, orangecrab-r021, fomu-pvt, ulx3s) and shipped
JLCPCB CPL files (corne-cherry, corne-chocolate — the CPL in each
variant's `jlcpcb/production_files/` folder).

| Board | Truth rows | FabReady rows | Ref sets | Mid X / Mid Y | Rotation | Layer |
|---|---|---|---|---|---|---|
| corne-cherry (CPL) | 164 | 165 | differ by the G*** logo only | 0 / 0 raw; **164/164 after one constant translation** (dx +166.86, dy −95.15 mm) | see Finding 5 | 164/164 |
| corne-chocolate (CPL) | 164 | 165 | differ by the G*** logo only | 0 / 0 raw; **164/164 after one constant translation** (same origin) | see Finding 5 | 164/164 |
| sofle-pico (.pos) | 94 | 97 | **differ both ways** (see below) | 63 of 65 shared refs agree after one constant translation | 64/65 shared refs | 64/65 shared refs |
| orangecrab-r021 (.pos) | 144 | 0 | — | — | — | — (Finding 4) |
| fomu-pvt (.pos) | 38 | 0 | — | — | — | — (Finding 4) |
| ulx3s (.pos) | 206 | 216 | 10 extra refs in FabReady output | 0 / 0 raw; **206/206 after one constant translation** (dx +94.10, dy −112.22 mm) | **206/206** | **206/206** |

Reading the position columns: on all three boards where CPL
generation ran and truth exists, the raw X/Y differences are a
single constant translation (the truth files were exported
against a different placement origin than the board-file
coordinates FabReady reads), and after removing that one
translation the per-part positions agree exactly — 164/164,
164/164, 206/206, and 63/65 on sofle-pico. The transform itself
(including the fixed Mid Y negation) is consistent with every
position file in the corpus; the origin a given fab export used
is not something the board file records, so the raw-column zeros
are an origin difference, not per-part error.

ULX3S extra refs: FabReady emits H1–H4 (mounting holes), J1–J5
and LCD1, which the project's own position files do not list.
The position files were exported by KiCad 5.1.9 in 2021 and the
board file has since been re-saved in a newer format, so the
record cannot distinguish "board changed after export" from
"exclusion attributes lost in conversion"; the fact recorded is
that a CPL from the current board file carries 10 rows the
project's shipped placement data does not.

Sofle Pico's position files do not describe the current board
file exactly, in either direction: 29 truth refs (D51 and up —
diodes) are absent from FabReady's CPL, and 32 CPL refs (LED1–
LED29, J4, J7, REF** — see Finding 6) are absent from the files.
Of the 65 refs present in both, 63 agree in position (after the
constant translation) and 64 in rotation and layer. The
comparison on this board measures file-vs-board drift as much as
FabReady, so no verdict is drawn from it beyond the counts.
(FabReady's own exclusions on this board were explicit and
correct: 15 footprints excluded with reasons — through-hole and
`exclude_from_pos_files` parts — and 2 reference-less clipboard
footprints skipped with reasons; those 2 are the same footprints
KiCad's files list with an empty reference.)

### Finding 5 (evidence): bottom-side rotation follows the mirror formula on 328 real parts

The first round left bottom-side rotation **not verified**: the
corpus held one bottom-side graphic at 180°, which cannot
discriminate, while practitioner documentation claimed the CPL
rotation for a bottom part must be `(180 − stored) % 360`, not
FabReady's pass-through. The corne boards settle the descriptive
question for shipped production files. Both variants are
reversible PCBs whose shipped CPLs place **all 164 parts on the
bottom side**. Comparing FabReady's pass-through output against
those CPLs, rotation by rotation:

- pass-through agrees on 39/164 (cherry) and 37/164 (chocolate) —
  exactly the parts stored at 90°/270°, where the two formulas
  coincide;
- the mirror formula `(180 − submitted) = FabReady's stored`
  agrees on **164/164 on both boards** — i.e. every submitted
  rotation equals `(180 − stored) % 360`, with no exceptions
  among the 328 bottom-side parts where the formulas differ or
  coincide.

So on the only real bottom-side production data in the corpus,
FabReady's bottom-side rotations would be wrong on 125–127 of
164 parts per board (every part not stored at 90°/270°), by exactly
the mirror term the practitioner documentation describes. Two
limits on this evidence, stated plainly: the corne CPLs are
production files shipped in the project repo (in the folder the
project designates for JLCPCB production), not records of a
verified order; and both boards come from one project and one
toolchain, so this is strong evidence about that toolchain's
submissions, not yet the real-order evidence issue #2 asks for.
The label on issue #2 should change from "documented conflict"
to "directly observed on shipped production files; real-order
confirmation still outstanding". **No code change in this
round** — the transform change is a product decision that
belongs with the issue #2 evidence standard.

### Finding 6 (minor): placeholder designators are emitted

On sofle-pico, three unannotated footprints that carry no
`board_only` / `exclude_from_pos_files` attribute are emitted
into the CPL under the literal placeholder designator `REF**`
(three rows, one designator). KiCad's own position files omit
them. A CPL with duplicate placeholder designators would draw a
fab question at best. (Three further `REF**` footprints on the
same board do carry `board_only` and were correctly excluded.)
Recorded; not fixed in this round.

### BOM scrub on six more real BOMs (baselines, no mutations)

| BOM | Rows | Flag codes (count) | Proposals |
|---|---|---|---|
| corne-cherry (JLCPCB format) | 21 | BOM_QUANTITY_MISMATCH ×21 | 0 |
| corne-chocolate (JLCPCB format) | 21 | BOM_QUANTITY_MISMATCH ×21 | 0 |
| orangecrab-r021 (KiCad export) | 47 | BOM_MISSING_MPN ×47, BOM_MISSING_LCSC ×47 | 0 |
| fomu-pvt (KiCad export) | 55 | BOM_MISSING_LCSC ×52, PART_NOT_IN_SAMPLE_DATA ×40, BOM_MISSING_MPN ×12, BOM_PLACEHOLDER_MPN ×3 | 0 |
| ulx3s (multi-vendor sheet) | 62 | BOM_QUANTITY_MISMATCH ×52, PART_NOT_IN_SAMPLE_DATA ×51, BOM_MISSING_LCSC ×43, BOM_ROW_WITHOUT_REFERENCES ×10 | 0 |
| ferris-01-base (JLCPCB format) | 16 | BOM_QUANTITY_MISMATCH ×16, BOM_MISSING_MPN ×16, BOM_MISSING_LCSC ×16 | 0 |

No BOM crashed the scrub, and no substitution or fill proposal
was produced for any real part — the precision-critical behaviour
held on all six. The flag patterns, though, expose three
format-coverage gaps, recorded as Finding 7.

### Finding 7 (format coverage): FIX-5 misreads three real BOM dialects

1. **Quantity-less BOMs are flagged on every row.** JLCPCB's own
   BOM format (Comment / Designator / Footprint / LCSC) carries
   no quantity column — quantity is the designator count. On both
   corne BOMs and the ferris BOM, every row's parsed quantity is
   empty (`qty_raw = ''`), and every row is flagged
   BOM_QUANTITY_MISMATCH (21/21, 21/21, 16/16). ULX3S's sheet
   names the column "Quantity Per PCB", which the header aliases
   do not cover, so 52 of its rows hit the same flag. A quantity
   check that fires on 100% of a valid format's rows is noise on
   exactly the BOM dialect that accompanies a JLCPCB CPL.
2. **A second LCSC column is shadowed.** The ferris BOM carries
   its LCSC numbers in a ` LCSC Part #` column while its `LCSC`
   column is empty; the parser takes the first matching column,
   so all 16 rows are flagged BOM_MISSING_LCSC despite every row
   carrying a C-number.
3. **Bare `PN` is not an MPN alias.** OrangeCrab's BOM carries
   manufacturer part numbers under `PN` / `PN_1`; the alias set
   has `partnumber` but not `pn`, so all 47 rows are flagged
   BOM_MISSING_MPN despite carrying part numbers. (Its
   BOM_MISSING_LCSC flags are true: the BOM carries no LCSC
   numbers.)

Recorded with the parsed values as evidence; not fixed in this
round.

### Mutation series (expansion)

| Series | Cases | Passed | Notes |
|---|---|---|---|
| CPL rotation scramble (original boards) | 20 | **20** | unchanged from the first round |
| CPL rotation scramble (expansion boards) | 8 applicable | **8** | corne ×2, sofle-pico, ulx3s (k=1 @ +90°, k=2 @ −90° each); the 7 KiCad 5 boards are not applicable (empty base CPL, Finding 4) — 14 cases recorded not-applicable, not failed |
| Outline gap (all 15 boards × 5 gaps) | 75 | **75** | snap at ≤ 0.24 mm, abstain at 0.26 / 1.0 mm, on every board including the KiCad 5 set |
| BOM mutations (real esp BOM) | 20 | **20** | unchanged from the first round |

### Package mode (expansion projects)

| Project | Verdict | Notes |
|---|---|---|
| orangecrab-r021 | abstain | Gerbers ship only inside a zip; package mode found no loose Gerber/drill files and abstained with the export instruction — the documented behaviour |
| corne-cherry | abstain | same (production Gerbers zipped) |
| ulx3s-plot | error (recorded) | pointed at the plot folder alone, `build_package` raised `ValueError: no .kicad_pcb board found` instead of returning an abstain verdict — an inconsistency in how the no-board case is reported, recorded as observed |

The original three package runs are unchanged (esp incomplete
for the one genuine reason — U2 has no LCSC number; upsy-desky
and piantor abstain for want of Gerbers). No board file was
modified by any package run.

### Not measured (unchanged honesty list)

- Package acceptance by a fab's online viewer; time saved;
  first-pass EQ rate (user-test metrics).
- Bottom-side Mid X (still one graphic sample class of evidence;
  the corne CPLs' X values agree with FabReady's after the
  constant translation on all 164 bottom parts per board, which
  adds bottom-side X evidence for the pass-through convention on
  those boards — recorded here as an observation, not a verdict).
- Per-part reel offsets: still unverified, table still empty.
- KiCad 9/10 boards: still none in the corpus.
- Zone-fill and silk-over-pad mutation classes (FIX-1 / FIX-3
  not built).

### Suite

Repo test suite after this round: **96 tests, OK** (unchanged —
this round added no repo tests; the harness lives in
`realboard/`).

## Fix round (2026-12-28, later still): Findings 4–7 and the package no-board case fixed

Rakshit's direction on the expansion round's findings was "fix
all". Every fix below is on `main` after the 0.2.2 release commit —
**not in a release**; no version was bumped and nothing was
uploaded anywhere. The expansion round's record is preserved
above and in `results-expansion.json`; `results.json` now holds
this round's re-run of the full corpus and mutation series.

### Finding 4 — FIXED: KiCad 5 `(module ...)` footprints are read

`parse_pcb_footprints` now iterates `module` nodes alongside
`footprint` nodes (KiCad 5 stores the same data — `(layer ...)`,
`(at ...)`, `(fp_text reference/value ...)` — under the older
spelling). A KiCad 5 module carrying `(attr ... virtual ...)` is
excluded as the KiCad 5 analogue of `exclude_from_pos_files`:
before choosing that rule, the shipped .pos files of
orangecrab-r021 and fomu-pvt were checked directly — 0 of 27
virtual modules appear in them, and every .pos ref belongs to a
non-virtual module. The never-silent half is fixed too: coverage
now carries `footprints_found` and a `warnings` list — an empty
CPL states plainly whether no footprints could be read at all
(naming the formats read) or footprints were found but none could
be emitted, and the text coverage report prints the warning.

Re-run: the seven KiCad 5 boards now emit — lily58-pro 87,
sofle-rgb 97, orangecrab-r021 151 (+12 virtual excluded),
fomu-pvt 40 (+15 virtual excluded), ferris-01-base 95,
ferris-02-bling 128, framework-microcontroller 25 (+9 virtual
excluded). CPL accounting now balances on **15 of 15 boards**
(1,423 emitted + 175 excluded + 8 skipped = 1,606 footprints);
no board file changed; polarised parts on every board still get
offset 0 with exactly the base transform (the harness check was
renamed `polarised_base_transform_only` and made layer-aware —
see Finding 5).

Ground truth on the two KiCad 5 boards whose .pos files could not
be compared before: orangecrab-r021 rotations match its .pos on
all 78 top parts and follow the mirror on all 66 bottom parts
(below); positions agree 78/78 on top parts after one constant
translation, and bottom positions differ by the .pos bottom-view
X convention (also below). fomu-pvt: positions agree 38/38 after
one constant translation.

### Finding 5 — FIXED: bottom-side rotation now follows the mirror formula

`generate_cpl` emits `(180 − stored + offset) % 360` for
bottom-side parts; top side and the offset mechanism are
unchanged. The mirror is the base transform (like the Mid Y
negation), so it applies with offset 0 too. Regression tests pin
the corne production pairs directly (C2: stored 0 → submitted
180; C1: stored 180 → submitted 0).

Re-run against ground truth, stated in full because the two kinds
of truth file disagree with each other:

- **Shipped JLCPCB production CPLs (corne ×2): rotation match
  164/164 on both boards** (was 39/164 and 37/164 under
  pass-through). Positions after one constant translation
  164/164, layers 164/164 — FabReady now reproduces the only real
  JLCPCB submission files in the corpus exactly, field for field.
- **KiCad .pos files (orangecrab, fomu, ulx3s, sofle-pico):**
  bottom rotations now differ from the .pos values by exactly
  the mirror term — on every bottom part (mirror counts 66/66,
  38/38, 155/155, 61/61), while top parts still match exactly
  (78/78, 51/51, and sofle-pico's drifted 3/3). This is the two
  conventions colliding, measured rather than hidden: KiCad's
  .pos Rot is the stored rotation, and a .pos-renamed CPL would
  carry it unchanged, while the shipped production CPLs embody
  the mirror. FabReady follows the production files. The esp
  comparison shows the same single point: rotation match
  54/54 → 53/54, the one change being the bottom-side logo
  graphic G*** (.pos Rot 180, CPL now 0) — a graphic, not a
  placed part, and the same part whose bottom Mid X the first
  round left undecided.

The label stands as the expansion round set it: **directly
observed on shipped production files; real-order confirmation
still outstanding** (issue #2). The offset table stays empty.

One related observation, recorded and NOT changed: orangecrab's
bottom .pos positions satisfy `fab_x + pos_x = constant` exactly
(spread 0.0 across 66 parts) — KiCad's .pos mirrors bottom X
about its export origin, the bottom-view convention the first
round met on the esp logo. Practitioner CPL documentation says
Mid X is never mirrored, and the corne production CPLs agree
with pass-through X after translation (164/164 ×2), so Mid X
stays pass-through; the .pos bottom-X convention is recorded
here as the reason a single global translation scores
orangecrab at 78/144 rather than per-part agreement.

### Finding 6 — FIXED: placeholder designators are skipped-unannotated

A designator of the `<letters>**` shape (`REF**`, and upsy-desky's
`Ref**`) is no longer emitted; the footprint is listed under
`skipped` with an "unannotated placeholder" reason. The check sits
after the attribute exclusions, so board_only placeholders stay
excluded exactly as before (sofle-pico: 3 REF** board_only still
excluded, 3 REF** now skipped instead of emitted). `G***` is a
different shape (three asterisks) and is still emitted — KiCad's
own position files carry it. Effect on the re-run: sofle-pico
emitted 99 → 96 with skipped 2 → 5; upsy-desky emitted 45 → 44
with its `Ref**` logo now skipped; ferris-02-bling skips 2.

### Finding 7 — FIXED: the BOM scrub re-reads three dialects

FIX-5 now re-reads the raw CSV before checking (Preflight's
aliases via the bridge, plus the extra spellings), repairs the
parsed rows in memory only, and discloses the re-read in the
report's `dialect` record and text output:

- **No quantity column → no quantity check.** Quantity is the
  designator count by definition in that dialect.
- **Shadowed LCSC:** when the parser's LCSC column is absent or
  empty on every row and another LCSC column is populated, values
  are read from the populated one. A populated parser-picked
  column is never overridden.
- **`PN` / `PN_1` are MPN aliases; `Quantity Per PCB` is a
  quantity column** (values then face the normal mismatch check).

Re-run flag counts on the six baseline BOMs (pre-fix → post-fix):
corne-cherry 21 → **0**, corne-chocolate 21 → **0**,
ferris-01-base 48 → **2** (the TRRS-jack row genuinely carries
no LCSC number in either LCSC column and no MPN — a true flag),
orangecrab-r021 94 → **87** (BOM_MISSING_MPN 47 → 0; the
remaining flags are the true missing-LCSC 40 and two now-visible
real signals: 7 rows whose PN is a placeholder and 40 MPNs absent
from the SAMPLE dataset), ulx3s 156 → **104**
(BOM_QUANTITY_MISMATCH 52 → 0; the rest unchanged),
fomu-pvt 107 → 107 (no dialect issue there). Proposals on real
BOMs: still **zero** — precision held. The esp BOM baseline is
unchanged (2 flags, both genuine) and the BOM mutation series
still passes 20/20, including its quantity cases, so the real
mismatch check is not muted. Package mode's BOM re-heading path
uses `parse_bom` directly and does not yet get the re-read — the
same shadowed-LCSC dialect would under-report LCSC numbers
there; recorded as a follow-up, not silently expanded into this
round.

### Package no-board case — FIXED

`build_package` on a folder with no `.kicad_pcb` now returns an
`abstain` verdict ("no .kicad_pcb board found under … — there is
nothing to package") with the reports written, instead of raising
ValueError. Re-run: ulx3s-plot records `abstain` (was an error
record); the other five package runs are unchanged (esp
incomplete, four abstains for want of loose Gerbers).

### Mutation series (fix round)

| Series | Cases | Passed | Notes |
|---|---|---|---|
| CPL rotation scramble (original boards) | 20 | **20** | expectation made layer-aware: bottom parts shift by −delta under the mirror |
| CPL rotation scramble (expansion boards) | 22 | **22** | all 22 cases now applicable (the 7 KiCad 5 boards joined; was 8 applicable / 14 not). Protocol correction: candidate selection now skips duplicate designators (repeated `G***` logos cannot be tracked through ref-keyed rows — the first fix-round run scored lily58-pro 1/2 for exactly that harness reason, not a code defect) |
| Outline gap (all 15 boards × 5 gaps) | 75 | **75** | unchanged |
| BOM mutations (real esp BOM) | 20 | **20** | unchanged |

### Suite

Repo test suite after this round: **118 tests, OK** (96 + 22 new:
BottomMirrorTest ×4, KiCad5ModuleTest ×5, PlaceholderRefTest ×3,
EmptyCplWarningTest ×3, BomDialectTest ×6, package no-board
abstain ×1 — each built from the real-board evidence above). The
synthetic benchmark still passes 24/24 (inside the suite).

### What remains undone (updated)

1. Real-order confirmation of the bottom-side mirror (issue #2's
   evidence standard) — the formula now follows the shipped
   production files, but no verified order record exists yet.
   The same order would also settle bottom-side Mid X.
2. Populate the offset table only from verified orders (issue #2).
3. Package mode's BOM re-heading path should get the Finding 7
   dialect re-read (recorded above).
4. KiCad 9/10 real boards, and the ≥20-variant classes for the
   remaining plan mutations (zones, silk) if those fix classes
   are ever built.
