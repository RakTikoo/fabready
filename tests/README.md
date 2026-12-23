# Tests

Run: `python3 -m unittest discover -s tests -v` (stdlib only).

Suites present (phase 1: FIX-5 report-only + FIX-4 CPL; FIX-2 v1):

- `test_bom_scrub.py` — adversarial BOM (placeholder MPN `TBD`, quantity
  5 vs 1 ref, identical duplicate ref, obsolete SAMPLE part with one
  exact-match alternate, low-stock part), fill-LCSC only with a unique
  supplied mapping, ambiguous candidates (2 exact → flagged, none
  picked), near-match candidate (wrong footprint → never substituted),
  unlabelled dataset refused, `apply()` abstains. Plus Preflight's own
  good/broken sample BOMs.
- `test_cpl_fix.py` — synthetic board fixture (`fixtures/board.kicad_pcb`):
  known offset applied (U1: 90 stored + 90 fixture = 180), unknown
  offsets flagged at 0, polarised LED (D1) and tantalum (C1) with
  unknown offsets flagged and NOT rotated, bottom-side footprint (C1:
  Layer=Bottom, stored rotation passed through), `board_only` /
  `exclude_from_pos_files` footprints excluded and listed, footprint
  with no `(at ...)` skipped and listed. Plus Preflight's good sample
  board (5 footprints, empty bundled table → 0% known, all flagged).
- `test_cli.py` — `python -m fabready bom-scrub|cpl` end-to-end,
  JSON outputs, missing file → exit 3 with no traceback.
- `test_package.py` — package mode on inline fixture projects
  (board + BOM + fake Gerber/drill files with KiCad plot names):
  complete set → `ready`, zip contents verified (Gerber bytes
  unchanged, BOM/CPL headers exact, FIX-2 snap evidence in the
  report, project board untouched), closed-outline ready,
  identical duplicate layer file deduped; missing layer / missing
  BOM / BOM row without an LCSC number → `incomplete` naming the
  piece, no zip; no Gerbers → clean abstain (FabReady does not
  generate them), two different files claiming one layer →
  abstain. Plus CLI: ready → exit 0, abstain → exit 0 (verdict is
  data), missing project → exit 3.
- `test_outline_snap.py` — FIX-2 v1 on synthetic boards built inline:
  snap happy paths (0.2 mm bottom-edge gap, midpoint exact, closure
  verified, rest of file byte-for-byte unchanged incl. a silk decoy at
  identical coordinates; corner gap on a large board), already-closed
  no-op, and must-abstain cases — gap > 0.25 mm, two disjoint chains,
  closed loop + open slot chain, branching vertex, non-`gr_line`
  Edge.Cuts items (arc/circle/text), missing outline, area change
  ≥ 0.1% (small board), self-intersection after snap (spiral chain),
  unreadable coordinates, degenerate segment. Plus CLI: report-only
  writes nothing, `--out` writes the snapped copy + JSON, `--out`
  naming the input refused (exit 3), abstain/already-closed write no
  file, missing file → exit 3.

Fixtures in `fixtures/`: `bom_adversarial.csv`, `board.kicad_pcb`,
`offsets.json` (test-only offset, labelled as such).

- `test_benchmark.py` — runs `benchmark/run_benchmark.py` (the
  synthetic v1 corpus: 24 cases over FIX-5 / FIX-4 / FIX-2 / package
  mode, expectations hand-authored in `benchmark/expected.json`) as
  a subprocess and asserts every case matches.

Not yet built (per docs/BENCHMARK.md): the real-board /
mutated-board corpus (≥20/board/class) and the full adversarial
must-abstain suite for FIX-1/3. The synthetic corpus in `benchmark/`
covers the shipped behaviours on synthetic inputs only — FIX-2's
must-abstain cases are part of it, not corpus-scale coverage. Do
not claim that coverage yet.
