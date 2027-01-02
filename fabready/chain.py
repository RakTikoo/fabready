"""FabReady chain mode — the SPEC §1 flow as one command.

``fabready chain PROJECT_DIR`` runs the designed pipeline end to end:

1. **Check.** KiCad Preflight's check engine runs on the project,
   in-process through the bridge (engine >= 0.7.1; the bridge refuses
   older trees). This is the step package mode never had: the full
   PASS / CAUTION / BLOCK verdict, with findings.
2. **Fix.** The fixes FabReady can prove are applied to a *copy* of
   the project — the project itself is never edited. Today that is
   FIX-2 outline snap, when its own analysis returns a snap verdict
   and its verification passes. FIX-5 BOM scrub runs alongside, in
   its designed report-only mode: flags and would-change proposals,
   nothing written.
3. **Re-verify.** Preflight runs again on the fixed copy. Per SPEC
   §3, a fix whose finding is still present afterwards, or that
   produces a new BLOCK finding, is reverted on the copy and
   reported as failed — the after-verdict then describes the
   un-fixed project, honestly.
4. **Package.** Package mode assembles the fab zip from the original
   project (it applies the same FIX-2 snap internally to the board
   copy its CPL is generated from, so the package carries the same
   fix the re-check verified), and Preflight's gerber-mode checks
   then validate the written zip's actual contents.

One combined report — ``chain_report.json`` / ``chain_report.txt`` —
shows the before verdict and findings, the fixes with their
evidence, the after verdict and findings, and the package result.

The hard rule: **if the after-fix Preflight verdict is BLOCK, no
package is assembled and the chain verdict is ``blocked``.** A
package is never called ready over a standing BLOCK — that is the
disconnect this mode exists to close (package mode alone once said
READY on a project Preflight BLOCKed, because the two verdicts never
met). Findings FabReady cannot fix are reported, never hidden: they
are what keeps the verdict blocked.

Nothing is uploaded and nothing is ever ordered; a human always
places the order.
"""

import json
import shutil
import tempfile
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import agent as agent_mode
from . import package as package_mode
from . import preflight_bridge
from .fixes import bom_scrub, outline_snap

CLAIM_SCOPE = (
    "FabReady chain runs KiCad Preflight's check engine before and "
    "after FabReady's provable fixes, then package mode. Fixes land "
    "only on copies — the project is never edited. A standing "
    "Preflight BLOCK after fixes blocks packaging: no zip is "
    "written and the verdict says so. Findings FabReady cannot fix "
    "are reported, not fixed and not hidden. 'ready' means Preflight "
    "did not BLOCK, the package is complete, and Preflight's "
    "gerber-mode checks passed on the package contents — it is not "
    "a promise the fab will accept the order. Nothing is uploaded "
    "and nothing is ever ordered; a human always places the order."
)

# The Preflight rule FIX-2 answers: geometry layer, root-level
# Edge.Cuts endpoints that do not pair up (the outline does not
# close). FIX-2 v1 scope is narrower than the rule (single gr_line
# chain, one small gap) — when the rule fires outside that scope the
# fix abstains and the finding stands, which the report shows.
OUTLINE_OPEN_RULE = "BOARD_OUTLINE_OPEN"


def _utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _finding_key(finding):
    return (finding["rule"], finding["severity"], finding["where"],
            finding["message"])


def _findings_of(engine_report):
    return [f.to_dict() for f in engine_report.findings]


def _diff_findings(before, after):
    """(cleared, new): findings present in `before` but not `after`,
    and vice versa — multiset difference on full finding identity."""
    # Multiset difference on full finding identity: consume matches
    # one-for-one so a finding that appears twice and clears once is
    # reported exactly once.
    after_counts = Counter(_finding_key(f) for f in after)
    cleared = []
    for f in before:
        key = _finding_key(f)
        if after_counts.get(key, 0) > 0:
            after_counts[key] -= 1
        else:
            cleared.append(f)
    before_counts = Counter(_finding_key(f) for f in before)
    new = []
    for f in after:
        key = _finding_key(f)
        if before_counts.get(key, 0) > 0:
            before_counts[key] -= 1
        else:
            new.append(f)
    return cleared, new


def _copy_project(project_dir, dest):
    """Copy the project's input files (package mode's exclusions:
    hidden parts and the fabready-out directory are never inputs)
    into `dest`, preserving relative paths."""
    for rel, path in package_mode._iter_project_files(project_dir):
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)


def _run_engine(engine, target):
    try:
        return engine.run(str(target))
    except Exception as exc:
        raise ValueError(
            f"KiCad Preflight could not check {target}: {exc}") from exc


def _write_reports(report, report_dir):
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "chain_report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    (report_dir / "chain_report.txt").write_text(
        render_text(report), encoding="utf-8")


def run_chain(project_dir, out_dir=None):
    """Run the SPEC §1 chain on one project. Returns the combined
    report dict (also written as chain_report.json/.txt in the out
    dir). Raises ValueError for usage errors the CLI turns into
    exit 3 (no project directory, more than one board) and
    BridgeUnavailable when no usable Preflight engine exists."""
    project_dir = Path(project_dir)
    if not project_dir.is_dir():
        raise ValueError(f"project directory not found: {project_dir}")
    out_dir = Path(out_dir) if out_dir else \
        project_dir / agent_mode.DEFAULT_OUT_NAME

    discovered = agent_mode.discover_files(project_dir)
    boards = [rel for rel in discovered
              if rel.suffix.lower() == ".kicad_pcb"]

    report = {
        "tool": "fabready chain",
        "run_at": _utcnow(),
        "project": str(project_dir),
        "board": str(boards[0]) if len(boards) == 1 else None,
        "claim_scope": CLAIM_SCOPE,
        "preflight_engine": None,
        "preflight_version": None,
        "verdict": None,
        "reason": None,
        "preflight_before": None,
        "fixes": [],
        "preflight_after": None,
        "findings_cleared": [],
        "findings_new": [],
        "bom_scrub": None,
        "package": None,
        "gerber_check": None,
    }

    def finish():
        _write_reports(report, out_dir)
        return report

    if not boards:
        report["verdict"] = "abstain"
        report["reason"] = (
            f"no .kicad_pcb board found under {project_dir} — there "
            "is nothing to check or package; point chain mode at the "
            "folder holding the board")
        return finish()
    if len(boards) > 1:
        raise ValueError(
            "multiple boards found ("
            + ", ".join(str(b) for b in boards)
            + ") — chain mode runs one board per order, like package "
              "mode; split the project or move the other board out")
    board_rel = boards[0]

    engine = preflight_bridge.engine_module()
    report["preflight_engine"] = preflight_bridge.source_description()
    report["preflight_version"] = preflight_bridge.engine_version()

    # --- 1. Check (before) -------------------------------------------
    before = _run_engine(engine, project_dir)
    before_findings = _findings_of(before)
    report["preflight_before"] = {"verdict": before.verdict,
                                  "findings": before_findings}

    # --- 2. Fix (on a copy) ------------------------------------------
    fix_entry = {"fix": "FIX-2 OUTLINE_SNAP", "applied": False,
                 "answers_rules": [OUTLINE_OPEN_RULE]}
    with tempfile.TemporaryDirectory(prefix="fabready-chain-") as tmp:
        copy_dir = Path(tmp) / "project"
        _copy_project(project_dir, copy_dir)
        board_copy = copy_dir / board_rel
        board_bytes = board_copy.read_bytes()
        board_text = board_bytes.decode("utf-8")
        analysis = outline_snap.analyze_outline(board_text)
        fix_entry["verdict"] = analysis["verdict"]
        snapped = False
        if analysis["verdict"] == "snap":
            try:
                edited = outline_snap.apply(board_text)
            except outline_snap.AbstainError as exc:
                fix_entry["verdict"] = "abstain"
                fix_entry["reason"] = exc.reason
            else:
                verified = outline_snap.verify(board_text, edited)
                fix_entry["evidence"] = {
                    "gap_mm": analysis["gap_mm"],
                    "area_change_pct": analysis["area_change_pct"],
                    "verified": verified}
                if verified:
                    board_copy.write_bytes(edited.encode("utf-8"))
                    fix_entry["applied"] = True
                    snapped = True
                else:
                    fix_entry["verdict"] = "abstain"
                    fix_entry["reason"] = (
                        "snap verification failed — the copy was "
                        "left unchanged")
        elif analysis["verdict"] == "abstain":
            fix_entry["reason"] = analysis["reason"]
        report["fixes"].append(fix_entry)

        # --- 3. Re-verify --------------------------------------------
        after = _run_engine(engine, copy_dir)
        after_findings = _findings_of(after)
        if snapped:
            cleared, new = _diff_findings(before_findings,
                                          after_findings)
            new_blocks = [f for f in new if f["severity"] == "BLOCK"]
            outline_still_open = (
                any(f["rule"] == OUTLINE_OPEN_RULE
                    for f in before_findings)
                and any(f["rule"] == OUTLINE_OPEN_RULE
                        for f in after_findings))
            if new_blocks or outline_still_open:
                # SPEC §3: revert the fix on the copy, report it as
                # failed, and let the after-verdict describe the
                # un-fixed project.
                board_copy.write_bytes(board_bytes)
                fix_entry["applied"] = False
                fix_entry["reverted"] = True
                if new_blocks:
                    fix_entry["reason"] = (
                        "re-running Preflight after the snap produced "
                        "a new BLOCK finding ("
                        + ", ".join(sorted({f["rule"]
                                            for f in new_blocks}))
                        + ") — fix reverted per SPEC §3")
                else:
                    fix_entry["reason"] = (
                        f"re-running Preflight after the snap still "
                        f"reports {OUTLINE_OPEN_RULE} — the fix did "
                        "not clear its finding, so it was reverted "
                        "per SPEC §3")
                after = _run_engine(engine, copy_dir)
                after_findings = _findings_of(after)
        report["preflight_after"] = {"verdict": after.verdict,
                                     "findings": after_findings}
        cleared, new = _diff_findings(before_findings, after_findings)
        report["findings_cleared"] = cleared
        report["findings_new"] = new

    # --- FIX-5 BOM scrub (report-only, as designed) ------------------
    bom_rels = package_mode._bom_candidates(project_dir, discovered)
    if len(bom_rels) == 1:
        scrub = bom_scrub.scrub_bom_file(project_dir / bom_rels[0])
        report["bom_scrub"] = {
            "mode": "report-only",
            "source": str(bom_rels[0]),
            "summary": scrub["summary"],
            "flagged": scrub["flagged"],
            "would_change": scrub["would_change"],
        }
        report["fixes"].append({
            "fix": "FIX-5 BOM_SCRUB", "applied": False,
            "mode": "report-only",
            "answers_rules": [],
            "note": "report-only by design — flags and would-change "
                    "proposals are in the bom_scrub section; no BOM "
                    "was written"})
    elif not bom_rels:
        report["bom_scrub"] = {
            "mode": "report-only", "source": None,
            "note": "no BOM CSV found in the project — nothing to "
                    "scrub"}
    else:
        report["bom_scrub"] = {
            "mode": "report-only", "source": None,
            "note": "multiple BOM CSVs found ("
                    + ", ".join(str(b) for b in bom_rels)
                    + ") — scrub skipped; package mode decides which "
                      "BOM belongs to the order"}

    # --- 4. Package ---------------------------------------------------
    if after.verdict == "BLOCK":
        report["package"] = {
            "result": "not packaged",
            "reason": (
                "the Preflight verdict after fixes is BLOCK — chain "
                "mode does not assemble a package over a standing "
                "BLOCK. Fix the BLOCK findings listed under "
                "preflight_after and re-run.")}
        report["verdict"] = "blocked"
        return finish()

    pkg = package_mode.build_package(project_dir, out_dir=out_dir)
    report["package"] = {
        "result": "packaged" if pkg["verdict"] == "ready" else pkg["verdict"],
        "package_verdict": pkg["verdict"],
        "reason": pkg["reason"],
        "zip": pkg["zip"],
    }
    if pkg["verdict"] != "ready":
        report["verdict"] = pkg["verdict"]  # incomplete / abstain
        return finish()

    # Gerber-mode validation of the shipped contents (SPEC §1 step 5).
    zip_path = Path(pkg["zip"]["path"])
    with tempfile.TemporaryDirectory(prefix="fabready-gerber-") as tmp:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(tmp)
        gerber_report = engine.run_gerber_package(tmp)
    report["gerber_check"] = {"verdict": gerber_report.verdict,
                              "findings": _findings_of(gerber_report)}
    if gerber_report.verdict == "BLOCK":
        zip_path.unlink()
        report["package"]["zip"] = {
            "path": str(zip_path), "written": False,
            "entries": pkg["zip"]["entries"], "size": None,
            "sha256": None,
            "removed": ("the assembled zip was removed: Preflight "
                        "gerber-mode checks BLOCKed its contents "
                        "(see gerber_check)")}
        report["package"]["result"] = "blocked"
        report["verdict"] = "blocked"
        report["reason"] = (
            "Preflight gerber-mode checks BLOCKed the assembled "
            "package contents — the zip was removed rather than left "
            "behind as an orderable file")
        return finish()

    report["verdict"] = "ready"
    return finish()


def render_text(report):
    lines = [f"FabReady chain — {report['project']}"]
    if report.get("board"):
        lines.append(f"Board: {report['board']}")
    if report.get("preflight_version"):
        lines.append(f"Preflight engine: {report['preflight_version']} "
                     f"(via {report['preflight_engine']})")
    verdict = report["verdict"]
    if verdict == "abstain":
        lines.append(f"Verdict: ABSTAIN — {report['reason']}")
        lines.append(f"Claim scope: {report['claim_scope']}")
        return "\n".join(lines) + "\n"

    before = report["preflight_before"]
    lines.append(f"Preflight BEFORE: {before['verdict']} "
                 f"({len(before['findings'])} finding(s))")
    for f in before["findings"]:
        where = f" · {f['where']}" if f["where"] else ""
        lines.append(f"  {f['severity']} {f['rule']}{where} — "
                     f"{f['message']}")
    lines.append("Fixes (applied to a project copy; the project "
                 "itself is never edited):")
    for fix in report["fixes"]:
        if fix["fix"].startswith("FIX-2"):
            if fix.get("reverted"):
                lines.append(f"  FIX-2 outline snap: REVERTED — "
                             f"{fix['reason']}")
            elif fix["applied"]:
                ev = fix["evidence"]
                lines.append(
                    f"  FIX-2 outline snap: applied "
                    f"(gap {ev['gap_mm']:.3f} mm, "
                    f"area change {ev['area_change_pct']:.4f}%, "
                    f"verified={ev['verified']}) — answers "
                    f"{OUTLINE_OPEN_RULE}")
            elif fix["verdict"] == "already_closed":
                lines.append("  FIX-2 outline: already closed — no "
                             "fix needed")
            else:
                lines.append(f"  FIX-2 outline snap: abstained — "
                             f"{fix.get('reason', '')}")
        else:
            lines.append(f"  FIX-5 BOM scrub: report-only — "
                         f"{fix['note']}")
    scrub = report.get("bom_scrub")
    if scrub and scrub.get("summary"):
        s = scrub["summary"]
        lines.append(f"BOM scrub (report-only): {s['rows']} rows, "
                     f"{s['flagged']} flagged, {s['would_change']} "
                     f"would-change proposal(s) — nothing written")
    after = report["preflight_after"]
    lines.append(f"Preflight AFTER: {after['verdict']} "
                 f"({len(after['findings'])} finding(s))")
    for f in after["findings"]:
        where = f" · {f['where']}" if f["where"] else ""
        lines.append(f"  {f['severity']} {f['rule']}{where} — "
                     f"{f['message']}")
    if report["findings_cleared"]:
        lines.append("Cleared by the fixes: "
                     + ", ".join(sorted({f["rule"]
                                         for f in
                                         report["findings_cleared"]})))
    if report["findings_new"]:
        lines.append("New after the fixes: "
                     + ", ".join(sorted({f["rule"]
                                         for f in
                                         report["findings_new"]})))
    pkg = report["package"]
    if report["verdict"] == "blocked" and pkg["result"] == "not packaged":
        lines.append(f"Package: NOT PACKAGED — {pkg['reason']}")
    elif report["verdict"] == "blocked":
        lines.append(f"Package: BLOCKED — {report['reason']}")
    elif pkg["package_verdict"] == "ready":
        z = pkg["zip"]
        lines.append(f"Package: READY — orderable zip written to "
                     f"{z['path']} ({len(z['entries'])} files, "
                     f"{z['size']} bytes)")
        gc = report.get("gerber_check")
        if gc:
            lines.append(f"Gerber-mode check on the package contents: "
                         f"{gc['verdict']} "
                         f"({len(gc['findings'])} finding(s))")
    elif pkg["package_verdict"] == "incomplete":
        lines.append("Package: INCOMPLETE — no zip written "
                     "(see package_report for the missing pieces)")
    else:
        lines.append(f"Package: ABSTAIN — {pkg.get('reason') or ''}")
    lines.append(f"Chain verdict: {verdict.upper()}")
    lines.append(f"Claim scope: {report['claim_scope']}")
    return "\n".join(lines) + "\n"
