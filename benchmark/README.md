# FabReady benchmark corpus — synthetic v1

A small, honest, fully re-runnable corpus that measures what
FabReady 0.2.0 actually does on inputs whose correct behaviour is
known in advance. Every fixture is synthetic and hand-authored in
this directory; every expectation in `expected.json` was written
from the documented behaviour (README.md, docs/TOP5_FIXES.md)
before the runner was executed. A case where the tool disagrees
with its expectation is a reported miss — the corpus is never
quietly edited to make the tool look right.

This is **not** the full corpus planned in `docs/BENCHMARK.md`
(real boards with recorded licences, ≥20 mutated variants per fix
class, fab package-acceptance, time-saved and EQ-rate metrics).
That corpus is still not built; this one covers the four shipped
behaviours below on synthetic inputs only. Nothing here measures
real boards, and no number here says anything about any other tool.

## Run it

```sh
# from the repo root; needs the KiCad Preflight engine
# (FABREADY_PREFLIGHT_SRC, or the bridge's default sibling checkout)
python3 benchmark/run_benchmark.py
```

Exit code 0 means every case matched its expectation. The full
record of the run (tool version, date, per-case actual values) is
written to `benchmark/results.json`. The corpus test in the repo
suite (`tests/test_benchmark.py`) runs exactly this.

## Shape — 24 cases

| Area | Cases | What is measured |
|---|---|---|
| FIX-5 BOM scrub (report-only) | 7 | Per-case flag codes and would-change proposals against the bundled SAMPLE dataset: clean control (zero findings required), missing MPN/LCSC, quantity mismatch + identical-duplicate merge proposal, placeholder MPN, obsolete + Extended SAMPLE part with one exact-match substitute proposal, low-stock SAMPLE part, part absent from the SAMPLE dataset |
| FIX-4 CPL generation | 3 | Footprints emitted, known vs unknown rotation offsets, flagged / excluded / skipped lists on a clean board, a problem board (duplicate designator, position-less footprint, board-only and pos-file-excluded footprints), and the known-offset path via a clearly labelled synthetic offset table |
| FIX-2 outline snap v1 | 7 | Verdicts: already-closed no-op, snap at 0.10 mm and 0.20 mm gaps, abstain at 0.30 mm, abstain on an unmodelled `gr_arc`, abstain on disjoint chains, abstain on a missing outline |
| Package mode | 7 | Verdicts on fixture projects: complete → `ready` (zip entries checked exactly), missing B.Mask → `incomplete` naming it, missing Edge.Cuts Gerber → `incomplete` naming it, BOM row without LCSC → `incomplete` naming it, no Gerbers → `abstain`, two different files claiming one layer → `abstain`, gapped board → `ready` with the FIX-2 snap recorded. Every package case also asserts the project board file is byte-identical after the run |

Clean controls are deliberate: `bom-clean`, `cpl-clean-2layer`,
`outline-closed` and `pkg-complete` must produce no findings beyond
the documented ones (for CPL, the documented "unknown offset,
flagged, never guessed" behaviour of the deliberately empty shipped
offset table).

## Honest limits of this corpus

- **Synthetic boards are minimal.** The `.kicad_pcb` fixtures carry
  only the structure FabReady's parsers read (layers block,
  footprints with properties/pads, root-level Edge.Cuts lines). They
  are not real designs and were never opened in KiCad. The
  `.kicad_sch` files in the package fixtures are structural
  placeholders: no FabReady 0.2.0 code path reads schematics, and
  the corpus does not pretend otherwise.
- **Gerber fixtures are stand-ins.** Package mode assembles and
  validates files the user exported; the corpus Gerbers are small
  text files with KiCad plot names, enough to exercise discovery,
  layer classification and validation — they are not plottable
  Gerber data.
- **BOM risk flags measure the SAMPLE dataset path.** Stock/status
  data in the bundled dataset is labelled SAMPLE and fictional; the
  corpus measures that the flagging logic fires correctly on it,
  not anything about real parts. Live LCSC lookup is not built.
- **The known-offset CPL case uses a synthetic offset table**
  (`fixtures/cpl_offsets_bench.json`, labelled as such) because the
  shipped table is empty until entries are verified against real
  orders. It measures the code path, not a real rotation.
- **Not measured here:** FIX-1 and FIX-3 (not built), real-board
  behaviour, fab acceptance of a produced package, time saved, and
  the `docs/BENCHMARK.md` metric bars. Those remain "not measured",
  never estimated.
