<p align="center"><img src="icon.png" width="140" alt=""></p>

# FabReady

Your KiCad board is designed — and then the fab emails back. A BOM row has no part number, the pick-and-place rotations cannot be vouched for, the board outline misses closing by a fraction of a millimetre, and the order waits days while a human answers. FabReady works on exactly those mechanical problems: it fixes the ones it can prove, on copies and never in place, reports the rest, and assembles the validated package you upload to JLCPCB.

**Try it:** `pip install fabready`

![FabReady chain running on the pkg-gap-board fixture](docs/demo.gif)

*A real run, recorded as it happened: `python -m fabready chain
pkg-gap-board` on this repository's pkg-gap-board fixture project —
the outline gap is fixed on a copy, the remaining BLOCK findings
stand, and no package is assembled.*

**Measured results, method, and limits:** https://raktikoo.github.io/fabready/proof.html

**Web page:** https://raktikoo.github.io/tools/fabready/

**Status: public repo, early build — no launch, no advertising.**
**Spec + phase 1 + FIX-2 v1 landed 2026-12-18; agent layer
(agent + watch) landed 2026-12-19 and shipped in 0.1.3; package
mode (assemble + validate the orderable fab zip) landed
2026-12-22, in 0.2.0; chain mode (Preflight check → fix → re-check
→ package, one combined report) landed 2027-01-01, in 0.3.0.
KiCad PCM plugin built-local 2026-12-19
(headless-tested; NOT yet run inside KiCad — see
`pcm_plugin/README.md`).**

FabReady is the agentic evolution of KiCad Preflight: Preflight *checks*,
FabReady *fixes and packages* — on copies, with a human-readable
report, and a human approving every irreversible step.

The existing `kicad-preflight` CLI stays unchanged as the free MIT engine
underneath. Most FabReady commands use its parsers — the BOM parser,
the placeholder part-number set, and the S-expression parser (see
"Dependency" below). The `chain` command (0.3.0) runs the full flow
on top of that: it runs Preflight's check engine on the project,
applies the fixes FabReady can prove to a copy, re-runs Preflight on
the fixed copy to verify, and only then packages — and if Preflight
still BLOCKs after the fixes, it packages nothing and says so. What
the chain does not do: findings FabReady has no provable fix for are
reported, never fixed and never hidden, and they keep the verdict
blocked. (An earlier version of this README described the chained
flow as if it already existed, months before it did; the correction
landed first, then the flow.)

## What works today (phase 1 + FIX-2 v1)

- `python -m fabready bom-scrub BOM.csv` — FIX-5 BOM scrub in
  **report-only** mode: missing/placeholder part numbers, quantity vs
  reference-count mismatches, duplicate references, and what *would*
  change under the exact-match rule in `docs/TOP5_FIXES.md`. It writes
  nothing. Stock flags come from a bundled, clearly labelled SAMPLE
  dataset — **live LCSC lookup is not built yet** and every report
  says so.
- `python -m fabready cpl BOARD.kicad_pcb` — FIX-4 CPL generation in
  JLCPCB format, with a coverage report. The rotation-offset table is
  deliberately empty until entries are verified against real orders:
  unknown footprints get offset 0 and are flagged, never guessed
  (bottom-side rotations follow the documented mirror formula —
  see `docs/TOP5_FIXES.md` FIX-4).
- `python -m fabready outline-snap BOARD.kicad_pcb [--out NEW.kicad_pcb]`
  — FIX-2 board-outline endpoint snapping, **conservative v1**: it snaps
  only a single open chain of root-level `gr_line` items on Edge.Cuts
  with exactly one gap of > 0.01 mm and ≤ 0.25 mm, moving both endpoints
  to their midpoint, and only when the snapped outline does not
  self-intersect and its area changes by < 0.1%. Without `--out` it is
  report-only; with `--out` it writes the snapped copy (never in place)
  on a snap verdict only, preserving the rest of the file byte-for-byte.
  Any other Edge.Cuts item type (arc/circle/rect/poly/text/...),
  multiple chains or gaps, branching vertices, a larger gap, or a
  missing outline → abstain with a stated reason, nothing written. An
  already-closed outline is a clean no-op.
- `python -m fabready agent PROJECT_DIR [--out DIR]` — **agent mode
  (2026-12-19; shipped in 0.1.3)**: snapshots the project's board files
  (SHA-256 manifest, state in `PROJECT_DIR/.fabready-agent/state.json`),
  and when something changed, runs the pipeline per board — FIX-2
  applied to a package copy only on the engine's snap verdict with its
  verification, FIX-4 CPL generated from the resulting board, FIX-5 BOM
  scrub report-only as designed — and writes the package plus an agent
  report (JSON + text: changes since last run, fixes applied with
  evidence, abstains with reasons, claim scope) to the out dir
  (default `PROJECT_DIR/fabready-out`). A run with no changes reports
  `no_changes` and applies nothing. The project itself is never edited
  (only the agent's state file is written there); nothing is uploaded
  and nothing is ever ordered — a human always places the order.
- `python -m fabready watch PROJECT_DIR [--interval SECONDS]` — the
  same cycle as a polling loop: re-runs only when board file hashes
  change, Ctrl-C stops. Stdlib only, no network.
- `python -m fabready package PROJECT_DIR [--out ZIP]` — **package
  mode (2026-12-22)**: assembles and validates the orderable fab
  package zip — the project's own Gerber + drill files (exported
  from KiCad; FabReady does **not** generate Gerbers and never calls
  KiCad's plotter), a FIX-4 CPL generated from the board (after
  FIX-2, when its snap verdict applies, on the board copy — the
  project board is never edited), and the project BOM re-headed to
  the JLCPCB format with values unchanged (FIX-5 stays report-only;
  nothing is filled in or substituted). Completeness is checked
  against the board's own stackup: one Gerber per copper layer,
  solder mask, front silkscreen, the Edge.Cuts outline, at least one
  drill file, BOM rows carrying LCSC part numbers, a non-empty CPL.
  Verdicts: `ready` (zip written — the package is complete, which
  is not a DFM pass), `incomplete` (each missing piece named, no
  zip), `abstain` (no Gerber/drill files at all, or two different
  files claiming the same layer — reason stated, no zip). One board
  per project in this version. Reports land beside the zip as
  `package_report.json` / `package_report.txt` /
  `package_report.html` — the last is one self-contained summary
  page (board, checks run, verdicts) to hand to a collaborator or
  the fab, with the known unverified item printed on it:
  bottom-side CPL rotation remains unverified against a real
  order. Nothing is
  uploaded and nothing is ever ordered — a human always places
  the order.
- `python -m fabready chain PROJECT_DIR [--out DIR]` — **chain
  mode (2027-01-01; shipped in 0.3.0)**: the SPEC §1 flow in one
  run. Preflight's check engine (≥ 0.7.1 — the bridge now refuses
  older engine trees by name) runs on the project; FIX-2 is applied
  to a project *copy* when its snap verdict and verification pass,
  with FIX-5 running report-only alongside; Preflight then re-runs
  on the fixed copy — a fix that does not clear its finding, or
  that produces a new BLOCK, is reverted on the copy and reported
  as failed (SPEC §3). Package mode then assembles the zip from the
  original project (it applies the same snap internally to the
  board copy its CPL is generated from), and Preflight's
  gerber-mode checks validate the written zip's contents. One
  combined report — `chain_report.json` / `chain_report.txt` —
  shows the before verdict and findings, the fixes with evidence,
  the after verdict and findings, and the package result. **If the
  after-fix Preflight verdict is BLOCK, no zip is written and the
  chain verdict is `blocked`** — a package is never called ready
  over a standing BLOCK (package mode alone once said READY on a
  project Preflight BLOCKed; the two verdicts now meet). Findings
  with no provable FabReady fix are listed, not fixed. The project
  itself is never edited.
- `python -m fabready quotes BOM.csv QUOTE.csv QUOTE.csv [--boards N]`
  — **supplier quote comparison (2026-12-28)**: reads the BOM plus
  two or more supplier quote/cart files in the suppliers' own export
  formats (LCSC cart/order export, DigiKey cart/myLists export,
  Mouser order/cart export — layouts in `docs/QUOTES_SPEC.md`) and
  prints one comparison: per BOM row, each supplier's part number,
  price and stock **as given in their file**, the cheapest eligible
  offer marked, the lines a supplier did not quote, and the lines
  where a supplier quoted a different part number than the BOM asked
  for — flagged as a substitution, never silently accepted. A field
  a supplier's export does not carry (the LCSC and Mouser exports
  carry no stock or lead time; DigiKey's carries no lead time) is
  reported as "not in file", never inferred. Files in, files out:
  no live lookup, no network, report-only. Example (from the test
  fixtures, one board):

  ```
  line 5: D1 — SS34 [Diode_SMD:D_SOD-123] MPN=SS34 LCSC=C8678 needed=1
      lcsc: C8678 MPN=SS34 qty=1 unit=0.0260 ext(file)=0.026 line cost(derived)=0.026 stock=not in file lead=not in file matched by lcsc [CHEAPEST stock not stated in file]
      digikey: SS34BCT-ND MPN=SS34B qty=1 unit=0.0310 ext(file)=0.031 line cost(derived)=0.031 stock=120 lead=not in file matched by designator
      mouser: 621-SS34 MPN=SS34 qty=1 unit=0.0450 ext(file)=0.045 line cost(derived)=0.045 stock=not in file lead=not in file matched by mpn
      SUBSTITUTED_PART: digikey quoted MPN 'SS34B' for a BOM row whose MPN is 'SS34' — different part, flagged, never accepted as a match
  ```

- **KiCad PCM plugin (built-local, 2026-12-19)** — `pcm_plugin/`: a
  "Fix & Package" Action Plugin that runs the same agent pipeline
  from inside the PCB Editor on the open board's saved file and shows
  the agent report in a dialog; the open board is never edited (fixes
  land in the `fabready-out/` package copy). It calls the installed
  `fabready` package as a subprocess and says so plainly, with the
  `pip install fabready` command, when FabReady is not installed.
  PCM zip builds reproducibly (`python3 pcm_plugin/build_pcm.py`).
  Headless parts are unit-tested; the plugin has **not yet been run
  inside KiCad** (no KiCad was reachable from the build environment)
  and has **not been submitted** to the PCM — both are separate,
  later steps. Full detail: `pcm_plugin/README.md`.
- **Benchmark corpus (synthetic v1, 2026-12-22)** — `benchmark/`:
  24 hand-authored cases (FIX-5 BOM scrub, FIX-4 CPL, FIX-2 outline
  snap, package mode) whose expectations were written from the
  documented behaviour before the runner was executed.
  `python3 benchmark/run_benchmark.py` re-runs them against the CLI;
  the repo suite runs the corpus as a test. All 24 cases match at
  0.3.0 — measured results on the
  [proof page](https://raktikoo.github.io/fabready/proof.html).
  A second corpus of 15 real open-source boards also runs against
  the tool (`realboard/`, sources and licences in
  `realboard/SOURCES.md`, full record in `realboard/REPORT.md`);
  it found real defects the synthetic corpus could not, and its
  findings drive the fix rounds recorded there.
- 162 tests, stdlib only: `python3 -m unittest discover -s tests`

**Dependency:** FabReady reuses the KiCad Preflight engine — for
parsing in every command, and for the full check itself in chain
mode (it does not reimplement either). The engine must be
kicad-preflight ≥ 0.7.1; the bridge refuses an older tree and names
the version it found. Point it at a checkout of
[RakTikoo/kicad-preflight](https://github.com/RakTikoo/kicad-preflight)
with `FABREADY_PREFLIGHT_SRC=/path/to/kicad-preflight`. Without it, the
commands stop with a clear message saying exactly that — they
never fall back to a home-grown parser. CI checks out the engine the
same way (`.github/workflows/tests.yml`).

Not built yet: FIX-1 silk clip, FIX-3 zone refill, outline snapping
beyond the v1 `gr_line`-only single-gap scope above, the SPEC §1
git-branch pipeline (one commit per fix class with auto-revert — the
agent mode above works on package copies, not branches), Gerber
generation (package mode above assembles and validates Gerber files
you exported from KiCad — it does not generate them), the GitHub
Action wiring, an in-KiCad load test of the plugin above, and the
full benchmark corpus planned in `docs/BENCHMARK.md` (real boards,
≥20 mutated variants per class, fab package acceptance — the small
synthetic corpus in `benchmark/` above is the floor, not that
benchmark). Nothing here claims that coverage.

## Hard rules

- Never silent edits. Every fix lands in a branch / patch with a diff a
  human can read in under a minute.
- Never change electrical intent. No track moves, no net changes, no
  footprint swaps that alter the circuit. See `docs/TOP5_FIXES.md` —
  anything outside the five mechanical classes is *flagged, not fixed*.
- Abstain beats guess. When a fix cannot be verified, FabReady says so
  and leaves the file untouched (the Preflight honesty rule, carried over).
- The agent never pays, never places an order. It prepares an
  approve-to-order package; the human pays the fab.
- No monetisation, no advertising, no launch for now.
  Adoption and waitlist only; the commercial layer is planned
  for later.

## Docs

- `SPEC.md` — product spec, workflow, safety boundary
- `docs/QUOTES_SPEC.md` — the `quotes` command: supplier export
  formats, matching rules, substitution rule, non-goals
- `docs/TOP5_FIXES.md` — the five fix classes, preconditions, abstains
- `docs/ARCHITECTURE.md` — KiCad plugin + GitHub Action shape
- `docs/BENCHMARK.md` — public benchmark plan (SkillScan standard)
- `benchmark/` — synthetic benchmark corpus v1: fixtures,
  hand-authored expectations, runner, measured results
- `docs/PROVE_OR_KILL.md` — the 15–20 user test, kill/prove criteria
- `docs/MONETIZATION.md` — the paid-later plan (designed now, planned for later)
- `docs/USER_RAMP.md` — how users actually arrive, from the other repos' lessons
- `CONTRIBUTING.md` — where help is wanted, and what stays out of scope

## First milestone (prove-or-kill, not a launch)

A GitHub Action / KiCad plugin that auto-fixes the top-5 mechanical DFM
classes in a branch with a human-readable diff, and emits a JLCPCB-ready
package + live LCSC BOM scrub — run by 15–20 real KiCad users on boards
they are about to order. Criteria in `docs/PROVE_OR_KILL.md`.
