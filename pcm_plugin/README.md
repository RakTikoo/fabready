# FabReady — KiCad PCM plugin

The in-KiCad front door for FabReady, packaged for KiCad's Plugin and
Content Manager (PCM). Identifier: `com.github.RakTikoo.fabready`.
Structure mirrors kicad-preflight's `pcm/` — the layout that passed
official PCM review (MR!791, merged 2026-12-19) — with one deliberate
difference explained below.

## What it does

In the PCB Editor: **Tools → External Plugins → FabReady** (or the
toolbar button). With a board open, the plugin runs the full current
FabReady pipeline — the same code as `python -m fabready agent` — on
the board file **as last saved on disk**:

- **FIX-2** outline snap: applied to a package **copy** only, on the
  engine's snap verdict with its re-verification recorded as evidence.
  The open board is never edited in place.
- **FIX-4** CPL generation (JLCPCB format) from the resulting board,
  unknown footprints flagged, never guessed.
- **FIX-5** BOM scrub: report-only, as designed (proposals listed,
  never applied), against the labelled SAMPLE dataset.
- Abstains are shown with their reasons; the report dialog carries
  the fixes applied with evidence, the flags, and the claim-scope
  line, in the agent report's own words.

The package and reports land in the project's `fabready-out/` folder
(`package/` + `agent_report.json` / `agent_report.txt`). If the open
board has unsaved changes, save (Ctrl+S) and run again — the dialog
says this up front. Nothing is uploaded; nothing is ever ordered.

One difference from `docs/ARCHITECTURE.md` §2, stated openly: the
architecture sketched a per-fix-class accept step in the dialog.
Because the plugin never touches the open board — fixes exist only
in the package copy — there is nothing in place to accept or reject;
reviewing the package *is* the acceptance step. The dialog therefore
shows the completed report instead of an accept flow.

## Requirement: the FabReady engine (not bundled)

Unlike Preflight's plugin, this zip does **not** bundle its engine.
The plugin calls the installed FabReady package as a subprocess, so
the code that runs is always the user's installed, versioned engine
(never a stale copy frozen into a zip), and its dependency — the
KiCad Preflight engine — resolves the normal Python way.

Install once, with a Python 3.10+ that is on your PATH (KiCad embeds
its own Python, which is usually not the one you want):

```
pip install fabready
```

The plugin probes candidate interpreters (`FABREADY_PYTHON` if set,
then KiCad's own Python, `python3`, `python`) for an importable
FabReady + Preflight engine. If none is found, the dialog shows the
install command in plain language — no traceback, nothing run,
nothing changed. Source-checkout users can instead set
`FABREADY_PYTHON` to their checkout's Python and
`FABREADY_PREFLIGHT_SRC` to a kicad-preflight checkout.

## Layout

- `package/metadata.json` — in-archive PCM metadata (schema v2, no
  `download_*` keys; a file cannot carry its own hash).
- `package/plugins/__init__.py` — the Action Plugin (pcbnew/wx code,
  isolated here; imports cleanly to a no-op outside KiCad).
- `package/plugins/fabready_plugin/runner.py` — the KiCad-independent
  glue: interpreter probe, snapshot copy, subprocess run, report
  formatting. Pure stdlib; unit-tested headless.
- `package/plugins/icon.png`, `package/resources/icon.png` — the
  FabReady icon (64×64, from the repo's `icon.png`).
- `build_pcm.py` — reproducible zip builder (sorted entries, fixed
  timestamps; two builds are byte-identical). Also emits
  `metadata-submission.json` and a self-hosted `repository.json` /
  `packages.json` pair under `dist/` (gitignored). It uploads and
  submits nothing.

## Build

```
python3 pcm_plugin/build_pcm.py
# -> pcm_plugin/dist/com.github.RakTikoo.fabready-0.1.3.zip
```

## Test status — read before relying on this

- **Headless: tested.** The FabReady repo suite
  (`python3 -m unittest discover -s tests`, see `tests/test_pcm_plugin.py`)
  covers the runner against fixture boards with the real engine
  (fix applied to the package copy only, abstain shown with reason,
  project board byte-identical), the not-installed path,
  `metadata.json` validity (required fields, identifier format,
  version matching the package, no `download_*` keys), and the zip
  builder (contents, submission hash, byte-reproducibility).
  76 tests, all passing at build time.
- **Inside KiCad: NOT tested yet.** No KiCad installation was
  reachable from the build environment (no KiCad on the build VM;
  the laptop pool was not reachable from it), so the plugin has
  never been loaded by a real KiCad. The owed check, mirroring the
  probe Preflight's plugin passed in Nov 2026: install the built zip
  via PCM on a stock KiCad 8+, open a board, run FabReady from
  Tools → External Plugins, and confirm the dialog matches the CLI
  agent's report on the same project. Until that is done, treat the
  in-KiCad path as unverified.

## Submission status

**Not submitted.** Building the zip is local work only. A PCM
submission (merge request to gitlab.com/kicad/addons/metadata) is a
public step and waits for Rakshit's separate approval, like every
public step in this repo.
