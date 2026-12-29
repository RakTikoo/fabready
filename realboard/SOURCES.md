# Real-board corpus — expansion round sources and licences (2026-12-28)

The first four boards (esp-rust-board, upsy-desky, piantor L/R) came
from the KiCad Preflight corpus; their sources and licences are
recorded in that corpus's `SOURCES.md`
(`~/workspace/agentic-spikes/kicad-preflight-src/corpus/SOURCES.md`).

The expansion round added the projects below. Method, same as the
Preflight corpus: each project was downloaded as a tarball of an
exact commit from codeload.github.com
(`https://codeload.github.com/<owner>/<repo>/tar.gz/<commit-sha>`);
the commit SHA and tarball SHA-256 are recorded per project, so the
corpus is byte-reproducible. Each licence file was read from the
extracted tree before the project was used. Projects are test
inputs only: the extracted trees live outside this repository in
`../fabready-realboard-inputs/` and are never committed here.

## 1. Corne (crkbd) — foostan/crkbd
- URL: https://github.com/foostan/crkbd
- Commit: 1747b2623b018a7b5acc6d1f7e316debad96a727
- Tarball SHA-256: bf6b535d278adebfde26a313da5642897c9fb994b1e7896c9dfae39b00dee3b9
- Licence: **CC BY 4.0** (`LICENSE_CC`, full Creative Commons
  Attribution 4.0 text) and **MIT** (`LICENSE_MIT`, "Copyright (c)
  2023 foostan"); GitHub detects CC-BY-4.0 for the repo. Both are
  recognised open licences.
- Boards used: `pcbs/corne-cherry/hotswap/corne-cherry.kicad_pcb`
  and `pcbs/corne-chocolate/hotswap/corne-chocolate.kicad_pcb`
  (KiCad 7-era format, version 20221018). Each variant ships a
  JLCPCB production folder with a BOM, a CPL and zipped Gerbers
  (`jlcpcb/production_files/`); the CPL is used as ground truth.

## 2. Lily58 — kata0510/Lily58
- URL: https://github.com/kata0510/Lily58
- Commit: 58c649797c185b7b32b9928d4546665153cfacfd
- Tarball SHA-256: 154eee6be48eee6b601a7326dd4f4a73a94106651d842f32b42301f28321f912
- Licence: **MIT** (`LICENSE`, "Copyright (c) 2018 Naoki Katahira").
- Board used: `Pro/PCB/Lily58_Pro.kicad_pcb` (KiCad 5 format,
  version 20171130, `(module ...)` footprints).

## 3. Sofle — josefadamcik/SofleKeyboard
- URL: https://github.com/josefadamcik/SofleKeyboard
- Commit: fb294f7c58d0f91c379a9ef339159d4d056643e9
- Tarball SHA-256: fe629f2de3bd3d87b36f433b48fc94287a16bc11f65f5895dcb5558c3904ad0f
- Licence: **MIT** (`LICENSE`, "Copyright (c) 2019 Josef Adamcik").
- Boards used: `Sofle_Pico/PCB/Sofle_Pico.kicad_pcb` (KiCad 7-era
  format, version 20221018; ships its own KiCad position files in
  `Sofle_Pico/PCB/pcb_assembly/`, used as ground truth) and
  `Sofle_RGB/PCB/SofleKeyboard.kicad_pcb` (KiCad 5 format).

## 4. OrangeCrab — orangecrab-fpga/orangecrab-hardware
- URL: https://github.com/orangecrab-fpga/orangecrab-hardware
- Commit: c511d569fe2af39467041f888bc231020f40c6ac
- Tarball SHA-256: b9aeaf78111743e1f99b3abe445c851e98c4d6e043b9a61c604ddb76e5a0f1e1
- Licence: **CERN Open Hardware Licence v1.2** for the hardware
  (`LICENCE-CERN-OHL`; the README's Licence section states "Hardware
  in this repository is licensed under CERN OHL v1.2"), **MIT** for
  gateware/software/firmware (`LICENCE-MIT`).
- Board used: `hardware/orangecrab_r0.2.1/OrangeCrab.kicad_pcb`
  (KiCad 5 format, version 20171130). Its `Production/` folder ships
  KiCad position files (`.pos` and `-pos.csv`) and a BOM, used as
  ground truth / scrub input.

## 5. Fomu — im-tomu/fomu-hardware
- URL: https://github.com/im-tomu/fomu-hardware
- Commit: 9fdebede731c1d963335d65d25c7663cb934f925
- Tarball SHA-256: 10af123b456f7f55db83e8ad855af0fcb96948e3b945427d8efee97d699a6cb8
- Licence: **CC BY-SA 4.0** (`LICENSE`, full Creative Commons
  Attribution-ShareAlike 4.0 text; GitHub detects CC-BY-SA-4.0) and
  the **TAPR Open Hardware License 1.0** (`LICENSE.TAPR`). Both are
  recognised open licences.
- Board used: `archive/pvt/pcb/tomu-fpga.kicad_pcb` (KiCad 5
  format, version 20171130). The pvt1 release ships KiCad position
  files and a BOM (`archive/pvt/releases/pvt1/gerber/`), used as
  ground truth / scrub input.

## 6. ULX3S — emard/ulx3s
- URL: https://github.com/emard/ulx3s
- Commit: 6a92cec6b177191c5b0f80e260013a1f8ec147dd
- Tarball SHA-256: c34da1fe9468a5f9ac2ee45bf3907cc2b78a66ef98d768b7a5564c3460cbf180
- Licence: **MIT-style** (`LICENSE.md`, "Copyright (c) 2016-2018
  EMARD", standard MIT permission text covering "this hardware,
  software, and associated documentation files").
- Board used: `ulx3s.kicad_pcb` (version 20221018). `plot/ulx3s/`
  ships KiCad 5-era text position files (`ulx3s-top.pos`,
  `ulx3s-bottom.pos`, exported 2021), a BOM, Gerbers and drills,
  used as ground truth / scrub input / package-mode input.

## 7. Ferris — pierrechevalier83/ferris
- URL: https://github.com/pierrechevalier83/ferris
- Commit: abc96ada2dafc403ef8a3b5031748954140980b5
- Tarball SHA-256: ed934fbfc7a03d59b63f86fac5788eee3278348d51244fef31bec86be05b9826
- Licence: **Solderpad Hardware License 2.1** for the KiCad files
  (`LICENSE`, "# Hardware — SOLDERPAD HARDWARE LICENSE VERSION
  2.1"; the readme states "the kicad files are released under the
  solderpad license, version 2.1").
- Boards used: `0.1/base/ferris.kicad_pcb` and
  `0.2/bling/ferris.kicad_pcb` (both KiCad 5 format, version
  20171130). `0.1/bom.csv` used as a scrub input.

## 8. Framework Expansion Cards — FrameworkComputer/ExpansionCards
- URL: https://github.com/FrameworkComputer/ExpansionCards
- Commit: 2904a95d60d4ba771c5c3c56d6fdba7078243fe8
- Tarball SHA-256: dfea4532b35b2fd2cadfff26d7adf006551e8928823d1c95661f1db70541f0a7
- Licence: **CC BY 4.0** (`LICENSE`, full Creative Commons
  Attribution 4.0 text).
- Board used: `Electrical/Microcontroller/Microcontroller.kicad_pcb`
  (KiCad 5 format, version 20171130).

## Considered and not used this round
- **icebreaker-fpga/icebreaker** — the repo's default branch is an
  archive branch and GitHub detects no licence for it; not used.
- **GlasgowEmbedded/glasgow** — GitHub detects 0BSD (a software
  licence); which terms cover the interface-board design files was
  not established from the repo in this round, so the board was not
  used. Revisit only with the hardware licence pinned down.
- **keebio/nyquist, keebio/iris, blackmagic-debug/hardware** — the
  repos were not found at those names (404); not pursued further
  this round.
