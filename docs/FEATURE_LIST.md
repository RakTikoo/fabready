# FabReady — Expansive Feature List (2026-12-19)

Written under Rakshit's standing directive (2026-12-19): every agentic
product carries an **expansive** feature list aimed at a real
product/company — and every item must name the concrete user pain it
removes. An item that cannot name its pain is cut or marked
**speculative**. Breadth is the goal; usefulness is the filter.

Phases: **built** (in the repo today) · **next** (designed, in the
build sequence) · **later** (designed or clearly implied, not yet
sequenced) · **hosted-layer** (paid layer, design only — H-1B gate:
nothing monetised, advertised, or launched now; switch-on only after
the India move, business set up there first).

Grounding: SPEC.md, docs/TOP5_FIXES.md, docs/ARCHITECTURE.md,
docs/BENCHMARK.md, docs/MONETIZATION.md, docs/USER_RAMP.md, and the
research reports of 2026-12-18 (defensible niches) and 2026-12-19
(scalability, Part B1).

---

## 1. Core pipeline & fix classes

### 1. Preflight bridge — **built**
- **Pain:** a second, home-grown board parser would drift from the
  checker users already trust.
- **Why:** FabReady consumes KiCad Preflight unchanged (env var or
  installed package) and refuses to run without it — one engine, one
  set of findings, no silent fallback.

### 2. FIX-5 BOM scrub, report-only — **built**
- **Pain:** missing or placeholder LCSC part numbers are a documented
  #1 cause of fab engineering queries (EQs) — the order stalls for
  days while a human answers email.
- **Why:** per-row report of missing/placeholder MPNs, quantity vs
  reference-count mismatches, and duplicate references, before upload.

### 3. FIX-4 CPL generation (JLCPCB format) with coverage report — **built**
- **Pain:** wrong or missing pick-and-place rotations are the other
  #1 assembly EQ; a rotated polarised part can scrap a whole run.
- **Why:** CPL generated from the board, offsets applied only from a
  versioned table, unknown parts flagged at offset 0 — never guessed.

### 4. FIX-2 outline snap v1 — **built**
- **Pain:** an Edge.Cuts outline that misses closing by a fraction of
  a millimetre gets the whole order rejected before anything else is
  looked at.
- **Why:** snaps a single small (0.01–0.25 mm) straight-line gap to
  its midpoint, new file only, abstains on everything else.

### 5. FIX-1 silk-over-pad clipping — **next**
- **Pain:** silkscreen printed over exposed pads comes back
  unreadable or missing, and fabs raise it as an EQ.
- **Why:** corpus-gated in TOP5_FIXES; text is flagged, never moved —
  clipping geometry only, on exactly-modelled pads only.

### 6. FIX-3 zone refill via kicad-cli — **next**
- **Pain:** a board saved with unfilled zones exports as missing
  copper — the failure is discovered when the boards arrive.
- **Why:** refill only through KiCad's own filler (never a home-grown
  one); abstains when kicad-cli is absent or version-mismatched.

### 7. FIX-2 v2 — arcs and multi-chain outlines — **next**
- **Pain:** v1 abstains on most real-world outlines (arcs, multiple
  chains), which are exactly the boards with rounded corners and
  slots that users actually order.
- **Why:** extends the snap class under the same area-change and
  self-intersection guards; still abstains rather than redraw intent.

### 8. FIX-5 live LCSC lookup — **next**
- **Pain:** the bundled sample dataset cannot tell a user the part
  is out of stock, obsolete, or Extended-fee — the fab tells them,
  mid-order.
- **Why:** live stock / Basic-vs-Extended / lifecycle per BOM row,
  with every report still naming its data source and date.

### 9. FIX-5 exact-match substitution (apply, not just report) — **next**
- **Pain:** a dead part found at order time means a manual BOM respin
  under time pressure — the moment wrong substitutions get picked.
- **Why:** substitution only on exact match across value, footprint,
  and pin count; ambiguous candidates are presented, never picked
  (TOP5_FIXES §5; benchmark bar is 100% substitution precision).

### 10A. Local agent mode (`agent` + `watch`) — **built-local** (2026-12-19)
- **Pain:** the fix classes are separate manual commands; a designer
  iterating on a board re-runs each one by hand per save and has no
  single record of what changed, what was fixed, and what abstained.
- **Why:** `fabready agent <project-dir>` snapshots the board files
  (SHA-256 manifest; state in `.fabready-agent/state.json`), and on
  change runs the pipeline per board — FIX-2 applied to a package
  copy only on the engine's snap verdict with its re-analysis
  verification, FIX-4 CPL from the resulting board, FIX-5 report-only
  as designed — and writes the package plus a JSON+text agent report
  (changes since last run, applied fixes with evidence, abstains with
  reasons, claim scope). No changes → reports `no_changes`, applies
  nothing. `fabready watch` polls hashes and re-runs the cycle on
  change. Local and offline only: no git branch/commits (that is
  item 10, still **next**), no upload, no ordering — a human
  always places the order. (Package zip assembly/validation arrived
  as item 11, **built** 2026-12-22; Gerber generation is still not
  built — package mode assembles Gerbers the user exported.)

### 10. Full pipeline run: branch, one commit per fix class, re-verify, auto-revert — **next**
- **Pain:** today the fix classes run as separate commands; the
  fix → re-check → trust loop per board is still manual.
- **Why:** SPEC §1 steps 2–3 — each fix lands as its own readable
  commit answering a named finding; a fix that doesn't clear its
  finding, or creates a new BLOCK, reverts itself and reports failed.

### 11. Fab package generation & validation — **built** (2026-12-22)
- **Pain:** a zip with the wrong structure, naming, or a missing
  layer is rejected at upload even when the board itself is fine.
- **Why:** `fabready package <project-dir>` zips the project's own
  Gerber + drill files (exported from KiCad — FabReady does not
  generate Gerbers; that half of the original item stays unbuilt,
  stated plainly), a FIX-4 CPL generated from the board (after
  FIX-2 when its snap verdict applies), and the project BOM
  re-headed to the chosen fab's format with values unchanged —
  validated as a package against the board's own stackup before the
  user ever uploads: one Gerber per copper layer, mask, front
  silkscreen, outline, at least one drill file, an LCSC number on
  every BOM row, a non-empty CPL. `ready` writes the zip;
  `incomplete` names each missing piece and writes nothing;
  `abstain` states why (no Gerbers at all, or two different files
  claiming the same layer).

### 12. Flag-only coverage expansion (mask webs, drill-unit mismatches, paste/stencil issues) — **later**
- **Pain:** the research DFM failure list (mask webs, edge
  clearance, drill units) contains killers FabReady currently
  neither fixes nor flags — silence reads as "checked".
- **Why:** these stay flag-only forever under the safety boundary,
  but each flag names the fab consequence and the human action —
  expanding *honest coverage* is a feature, not a gap admission.

### 13. Assembly-side package (stencil file, assembly drawing, test-point report) — **later**
- **Pain:** assembly houses ask for files the fab package doesn't
  include; the user hand-builds them per order.
- **Why:** same package moment, same validation — generated from the
  board, checked like everything else.

### 14. Multi-fab quoting — **later**
- **Pain:** comparing price/lead time across fabs is manual
  tab-hopping with re-uploads per fab.
- **Why:** SPEC §1 step 5 — quotes from 2–3 fabs where APIs/pages
  allow it without payment; fab-neutral quoting is the thing no
  single fab will build (2026-12-18 research, Candidate A risk note).

### 15. EQ tracking & drafted replies — **later**
- **Pain:** an EQ round-trip eats days; each reply is manual
  archaeology through the design to find what the fab is asking.
- **Why:** SPEC §1 step 7 — EQs tracked against the package that
  caused them, replies/fixes drafted for human approval, resubmitted
  as a corrected package. The human always sends.

## 2. Front doors & integrations

### 16. GitHub Action wiring — **next**
- **Pain:** without a CI gate, board problems are found at upload
  time — the most expensive moment.
- **Why:** `action/action.yml` exists as a placeholder that says so;
  wiring it (report by default, fix opt-in, fixes as a PR with the
  readable diff) is ARCHITECTURE's first front door and the
  prove-or-kill vehicle.

### 17. KiCad PCM plugin — **built-local** (2026-12-19)
- **Pain:** leaving KiCad to run a CLI breaks the user's flow at the
  exact moment of ordering.
- **Why:** "Fix & Package" inside KiCad, package to `fabready-out/`
  (ARCHITECTURE §2). Built: Action Plugin + runner glue in
  `pcm_plugin/` (mirrors kicad-preflight's merged PCM structure),
  full pipeline via the installed `fabready` package as a subprocess,
  agent report in the dialog, reproducible PCM zip. Two honest
  deltas: the dialog shows the completed report rather than
  ARCHITECTURE's per-class accept flow (the plugin never edits the
  open board, so acceptance = reviewing the package copy), and the
  plugin is **not yet run inside KiCad** — no KiCad was reachable
  from the build environment; the in-KiCad load test is still owed.
  PCM submission is a separate public step, not done.

### 18. KiCad 9/10 support — **later**
- **Pain:** a growing share of users are on KiCad 9/10, where
  FabReady currently abstains on untested-version files.
- **Why:** corpus-gated un-abstaining, inheriting Preflight's
  KICAD_VERSION_UNTESTED stance until the benchmark bars pass on
  9/10 files separately (BENCHMARK honesty rules).

### 19. Second fab: PCBWay — **later**
- **Pain:** JLCPCB-only excludes users whose fab is PCBWay (stock,
  geography, or house preference); the prove criteria already
  predict users will ask for exactly this.
- **Why:** a fab is a data file (`data/fabs/<fab>.json`), not a
  rewrite — PCBWay is the designed second entry.

### 20. More fabs as data files (OSH Park, Eurocircuits, Aisler, …) — **later**
- **Pain:** regional and specialist fabs have their own minimums and
  package shapes; a one-fab tool can't serve their users at all.
- **Why:** same data-file mechanism as #19; each new fab is rules +
  package format + corpus boards, not new code paths.

### 21. Multi-ECAD intake (EasyEDA / Altium / Fusion BOM+CPL mode) — **later**
- **Pain:** teams not on KiCad can't use the BOM scrub or CPL checks
  at all — and the scalability research is blunt that KiCad-only
  caps FabReady's ceiling in the low single-digit $M.
- **Why:** 2026-12-19 research Part B1 — the $10M path is a fab
  *transaction layer* (400k–1M packages/yr), which requires leaving
  KiCad-only; BOM/CPL-level checks are ECAD-portable because the
  Preflight BOM module already is.

### 22. CPL offset contribution pipeline — **next**
- **Pain:** the rotation offset table starts empty by design, so
  early users get flags where later users could get fixes.
- **Why:** verified offsets flow back from real orders (repo issue
  #2 is the intake), each entry carrying its source; the table is a
  compounding community data asset, not a static file.

### 23. Per-fab rules database, versioned and dated — **next**
- **Pain:** fab capability pages change; stale minimums give false
  confidence in both directions.
- **Why:** every rule entry carries source + date; reports cite the
  rules version they were checked against.

## 3. Review, trust & safety UX

### 24. Rotation visual-check sheet — **next**
- **Pain:** a wrong rotation is invisible in a CSV — the user cannot
  verify the one fix most likely to scrap a run.
- **Why:** per-footprint orientation markers rendered for human
  eyeballing, included in every CPL diff (TOP5_FIXES FIX-4 verify
  step).

### 25. Approve-to-order summary — **next**
- **Pain:** before paying, there is no single page that says what
  was fixed, what was only flagged, and what the BOM risks are.
- **Why:** SPEC §1 step 6 — one summary: fixes, flags, BOM risks,
  quotes, Preflight verdict before → after. The human orders.

### 26. Plain-language abstain reasons — **next**
- **Pain:** an unexplained abstain reads as a bug; users route
  around tools they can't predict.
- **Why:** every abstain names the condition that fired and what
  would have to change — the abstain *is* the trust claim, so it
  must be legible.

### 27. Rendered board diff (before/after) — **later**
- **Pain:** text diffs of `.kicad_pcb` files are unreadable; users
  approve fixes they cannot actually see.
- **Why:** rendered overlay of changed geometry per fix class, so
  review happens on the board, not on S-expressions.

## 4. Team & workflow

### 28. Project fab profiles — **later**
- **Pain:** a team re-enters its house fab, house rules, and package
  preferences on every board.
- **Why:** one profile per project/repo, consumed by CLI, Action,
  and plugin alike.

### 29. CI gate mode (fail the build on post-fix BLOCK) — **later**
- **Pain:** a report nobody is forced to read doesn't stop a bad
  board merging.
- **Why:** the Action gains an org-grade gate mode: BLOCK after
  fixes = red build, with the summary on the PR.

## 5. Data assets (the moat, built deliberately)

### 30. Failure → fix → accepted corpus — **later**
- **Pain:** without outcome data, "will the fab accept this?" is
  opinion; every competitor can copy the fix code, not the outcomes.
- **Why:** SPEC §5 — per-fab, anonymised, licence-recorded outcome
  corpus; it is what makes the first-pass EQ rate measurably better
  over time instead of merely claimed.

### 31. LCSC alternate-parts database — **later**
- **Pain:** exact-match alternates are re-derived from scratch on
  every scrub.
- **Why:** verified alternates from real scrub outcomes accumulate
  into the maintained database the hosted layer serves (SPEC §5).

### 32. Benchmark corpus build-out & published results — **next**
- **Pain:** no public numbers exist yet; "trust me" is not a
  position in a market of free checkers.
- **Why:** BENCHMARK.md — ≥20 mutated boards per class plus the
  must-abstain suite, run against KiCad DRC, the two fabrication
  toolkits, KiBot, and Preflight; one silent wrong fix fails a
  release. (Publishing results is public-facing → Rakshit's
  go-ahead, per BENCHMARK honesty rules.)

## 6. Hosted layer (design only — H-1B gate)

### 33. Hosted runs — **hosted-layer**
- **Pain:** installing Python + KiCad tooling to get one board
  checked is friction most occasional designers won't cross.
- **Why:** upload a project, get the fixed branch + package back
  (MONETIZATION split table). People pay for not running it
  themselves, not for the code — the code stays MIT.

### 34. Live-data service — **hosted-layer**
- **Pain:** LCSC data, fab rules, and the EQ corpus go stale the
  day a static file ships.
- **Why:** the maintained, served data layer is the second thing
  the hosted tier sells (MONETIZATION); the local tool degrades
  honestly when it's absent.

### 35. Per-package & subscription billing — **hosted-layer**
- **Pain:** — (seller-side, named honestly) occasional designers
  won't subscribe; per-package pricing ($15–49) matches the order
  moment, subscription ($29–79/mo) matches repeat designers.
- **Why:** MONETIZATION pricing, from research comparables; the
  research's $10M condition (~200k packages/yr at $49, or 8–10k
  subscribers at ~$80/mo) is a *transaction* number — billing must
  attach to the order, not the seat.

### 36. Fab partnership / referral integration — **hosted-layer**
- **Pain:** as a standalone KiCad tool, FabReady's ceiling is
  capped; the volume lives inside fab order flows.
- **Why:** 2026-12-19 research Part B1 — partnership/referral
  economics with fabs is the credible route past the KiCad-only
  ceiling, and fab-neutrality is the asset a fab can't build itself.

### 37. Team workspaces: private boards, shared EQ history, CI gates — **hosted-layer**
- **Pain:** hardware teams share boards and EQ threads over email;
  nothing accumulates.
- **Why:** MONETIZATION team tier — shared workspace, private-board
  handling, org CI gates, priority support.

### 38. Board-IP protection controls — **hosted-layer**
- **Pain:** users will not upload board designs — their IP — to a
  service without deletion and retention control.
- **Why:** explicit retention windows, one-click deletion, and a
  no-training-on-your-board promise, enforced in the service's data
  handling (the research notes a comparable *does* train on user
  boards; not doing so is a differentiator worth naming).

### 39. Billing/admin ops: metering, invoicing, status page, backups — **hosted-layer**
- **Pain:** a hosted layer without metering and invoicing isn't a
  business, it's a demo; downtime during someone's order window is
  a trust event.
- **Why:** standard company plumbing, designed now so switch-on
  isn't blocked on it; costs bought at India pricing where offered
  (MONETIZATION timeline).

## 7. Speculative (kept, but marked — no pain proven yet)

### 40. Drag-and-drop desktop package checker — **speculative**
- **Claimed pain:** non-CLI users won't open a terminal. Unproven —
  no user has asked yet; the CLI/Action/plugin doors may cover it.
  Revisit only if the prove-or-kill test surfaces it.

### 41. Editor (VS Code) extension — **speculative**
- **Claimed pain:** designers live in editors. Weak grounding —
  KiCad is the editor for this workflow; kept only because the
  portfolio already has a VS Code channel. Cut unless a user asks.

---

*Counts (by the phase tags above): built 4 · built-local 2 · next 14 ·
later 13 · hosted-layer 7 · speculative 2 · total 42. ("built-local"
= in the local repo, not part of any public release claim.)*
