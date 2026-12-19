"""FabReady agent mode — local, offline, human always orders.

The deterministic fix classes (fabready/fixes/) decide what may change;
this module is the loop around them:

- ``run_agent(project_dir)`` snapshots the project's board files
  (SHA-256 manifest), compares them with the last run's state
  (``<project>/.fabready-agent/state.json``), and — only when something
  changed — runs the existing pipeline on each board: FIX-2 outline
  snap (applied to a package COPY only when the engine's verdict is
  ``snap`` and its own re-analysis verifies the edit), FIX-4 CPL
  generation from the resulting board text, and FIX-5 BOM scrub in its
  designed report-only mode. Abstains stay abstains: they are recorded
  with their reasons and the board passes through untouched.
- ``watch(project_dir)`` polls the manifest and re-runs the cycle when
  hashes change. Stdlib only, no network, no uploads, no ordering —
  the agent prepares packages and reports; a human always places the
  order (SPEC.md §1 step 6, §2).

Nothing in the project directory is ever edited except the agent's own
state file. Fixed boards are written only inside the output package.
"""

import hashlib
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from . import preflight_bridge
from .fixes import bom_scrub, cpl_fix, outline_snap

CLAIM_SCOPE = (
    "FabReady agent prepares packages and reports only: it applies "
    "only fixes the deterministic engine marks provable, never "
    "orders, never uploads, and never edits the project in place. "
    "A run with no applied fixes means no provable fix was found in "
    "what was scanned — it is not a statement that the board is "
    "fab-ready in every respect. A human always places the order."
)

STATE_DIR_NAME = ".fabready-agent"
STATE_FILE_NAME = "state.json"
DEFAULT_OUT_NAME = "fabready-out"

_BOARD_SUFFIXES = {".kicad_pcb", ".kicad_sch"}


def _utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_bom_csv(path):
    return path.suffix.lower() == ".csv" and "bom" in path.name.lower()


def discover_files(project_dir):
    """Board/BOM files under the project, relative paths sorted.

    Hidden directories (``.git``, the agent's own state dir) and the
    default output directory are excluded so the agent never watches
    its own output.
    """
    project_dir = Path(project_dir)
    found = []
    for path in sorted(project_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(project_dir)
        if any(part.startswith(".") or part == DEFAULT_OUT_NAME
               for part in rel.parts):
            continue
        if path.suffix.lower() in _BOARD_SUFFIXES or _is_bom_csv(path):
            found.append(rel)
    return found


def snapshot_project(project_dir):
    """SHA-256 manifest: {relative path: {sha256, size}}."""
    project_dir = Path(project_dir)
    manifest = {}
    for rel in discover_files(project_dir):
        data = (project_dir / rel).read_bytes()
        manifest[str(rel)] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
        }
    return manifest


def diff_manifests(old, new):
    """added / removed / changed relative paths between two manifests."""
    old = old or {}
    return {
        "added": sorted(set(new) - set(old)),
        "removed": sorted(set(old) - set(new)),
        "changed": sorted(k for k in set(old) & set(new)
                          if old[k]["sha256"] != new[k]["sha256"]),
    }


def _state_path(project_dir):
    return Path(project_dir) / STATE_DIR_NAME / STATE_FILE_NAME


def load_state(project_dir):
    path = _state_path(project_dir)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _save_state(project_dir, state):
    path = _state_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def _write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")


def _run_board(project_dir, rel, out_dir, report):
    """Pipeline for one board: FIX-2 (apply-if-provable) + FIX-4 CPL.

    Returns nothing; appends to report['applied' | 'abstained' |
    'checked_clean' | 'flags'] and writes package files.
    """
    src = Path(project_dir) / rel
    text = src.read_bytes().decode("utf-8")
    final_text = text

    analysis = outline_snap.analyze_outline(text)
    entry = {"fix": analysis["fix"], "file": rel}
    if analysis["verdict"] == "snap":
        try:
            edited = outline_snap.apply(text)
        except outline_snap.AbstainError as exc:
            report["abstained"].append(
                {**entry, "reason": exc.reason,
                 "stage": "apply-after-snap-verdict"})
        else:
            # apply() already re-verified the edit by re-analysis;
            # record that verification as the evidence.
            report["applied"].append({**entry, "evidence": {
                "gap_mm": analysis["gap_mm"],
                "midpoint": analysis["midpoint"],
                "area_change_pct": analysis["area_change_pct"],
                "edits": len(analysis["edits"]),
                "verified": outline_snap.verify(text, edited),
            }})
            final_text = edited
    elif analysis["verdict"] == "already_closed":
        report["checked_clean"].append(
            {**entry, "detail": "outline already closed — no fix needed"})
    else:
        report["abstained"].append({**entry, "reason": analysis["reason"]})

    package_dir = out_dir / "package"
    package_dir.mkdir(parents=True, exist_ok=True)
    board_out = package_dir / Path(rel).name
    board_out.write_bytes(final_text.encode("utf-8"))
    report["package_files"].append(str(board_out.relative_to(out_dir)))

    cpl_text, coverage = cpl_fix.generate_cpl(final_text)
    cpl_name = f"cpl-{Path(rel).stem}.csv"
    (package_dir / cpl_name).write_text(cpl_text, encoding="utf-8")
    report["package_files"].append(str((package_dir / cpl_name)
                                       .relative_to(out_dir)))
    for flagged in coverage["flagged_unknowns"]:
        report["flags"].append({
            "fix": coverage["fix"], "file": rel,
            "ref": flagged["ref"], "reason": flagged["reason"]})


def _run_bom(project_dir, rel, out_dir, report):
    """FIX-5 BOM scrub — report-only by design; proposals never applied."""
    scrub = bom_scrub.scrub_bom_file(Path(project_dir) / rel)
    package_dir = out_dir / "package"
    package_dir.mkdir(parents=True, exist_ok=True)
    name = f"bom-scrub-{Path(rel).stem}.json"
    _write_json(package_dir / name, scrub)
    report["package_files"].append(str((package_dir / name)
                                       .relative_to(out_dir)))
    report["report_only"].append({
        "fix": scrub["fix"], "file": rel,
        "rows": scrub["summary"]["rows"],
        "would_change_proposals": scrub["summary"]["would_change"],
        "flagged": scrub["summary"]["flagged"],
        "note": "FIX-5 is report-only: proposals are listed in the "
                "scrub report, never applied by the agent.",
    })


def run_agent(project_dir, out_dir=None):
    """One agent cycle. Returns the report dict (also written to out).

    Idempotent: when the snapshot matches the stored state, the run
    reports ``no_changes`` and applies nothing (no package is written).
    """
    project_dir = Path(project_dir)
    if not project_dir.is_dir():
        raise ValueError(f"project directory not found: {project_dir}")
    out_dir = Path(out_dir) if out_dir else project_dir / DEFAULT_OUT_NAME
    manifest = snapshot_project(project_dir)
    boards = [r for r in manifest if r.endswith(".kicad_pcb")]
    if not boards:
        raise ValueError(f"no .kicad_pcb board found under {project_dir}")

    state = load_state(project_dir)
    changes = diff_manifests(state["files"] if state else None, manifest)
    report = {
        "tool": "fabready agent",
        "run_at": _utcnow(),
        "project": str(project_dir),
        "claim_scope": CLAIM_SCOPE,
        "preflight_engine": preflight_bridge.source_description(),
        "changes_since_last_run": changes,
        "snapshot": manifest,
        "applied": [],
        "abstained": [],
        "checked_clean": [],
        "flags": [],
        "report_only": [],
        "package_files": [],
    }

    if state is not None and not any(changes.values()):
        report["status"] = "no_changes"
        out_dir.mkdir(parents=True, exist_ok=True)
        _write_json(out_dir / "agent_report.json", report)
        (out_dir / "agent_report.txt").write_text(render_text(report),
                                                  encoding="utf-8")
        _save_state(project_dir, {
            "version": 1, "files": manifest,
            "last_run": report["run_at"], "last_status": "no_changes"})
        return report

    report["status"] = "ran"
    # Snapshot pristine copies before anything runs.
    snapshot_dir = out_dir / "snapshot"
    for rel in manifest:
        dest = snapshot_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(project_dir / rel, dest)
    _write_json(snapshot_dir / "manifest.json", manifest)

    for rel in sorted(manifest):
        if rel.endswith(".kicad_pcb"):
            _run_board(project_dir, rel, out_dir, report)
        elif _is_bom_csv(Path(rel)):
            _run_bom(project_dir, rel, out_dir, report)

    _write_json(out_dir / "agent_report.json", report)
    (out_dir / "agent_report.txt").write_text(render_text(report),
                                              encoding="utf-8")
    _save_state(project_dir, {
        "version": 1, "files": manifest,
        "last_run": report["run_at"], "last_status": "ran",
        "last_applied": len(report["applied"]),
        "last_abstained": len(report["abstained"])})
    return report


def render_text(report):
    lines = [f"FabReady agent run — {report['project']}",
             f"Status: {report['status']}  ({report['run_at']})",
             f"Claim scope: {report['claim_scope']}"]
    ch = report["changes_since_last_run"]
    lines.append(f"Changes since last run: "
                 f"+{len(ch['added'])} added, ~{len(ch['changed'])} "
                 f"changed, -{len(ch['removed'])} removed")
    for item in report["applied"]:
        ev = item["evidence"]
        lines.append(f"APPLIED {item['fix']} on {item['file']}: "
                     f"gap {ev['gap_mm']:.3f} mm snapped to midpoint, "
                     f"area change {ev['area_change_pct']:.4f}%, "
                     f"verified={ev['verified']}")
    for item in report["abstained"]:
        lines.append(f"ABSTAINED {item['fix']} on {item['file']}: "
                     f"{item['reason']}")
    for item in report["checked_clean"]:
        lines.append(f"CLEAN {item['fix']} on {item['file']}: "
                     f"{item['detail']}")
    for item in report["report_only"]:
        lines.append(f"REPORT-ONLY {item['fix']} on {item['file']}: "
                     f"{item['rows']} rows, "
                     f"{item['would_change_proposals']} proposals "
                     f"(never applied), {item['flagged']} flagged")
    for flag in report["flags"]:
        lines.append(f"FLAG {flag['fix']} {flag.get('ref', '')} "
                     f"on {flag['file']}: {flag['reason']}")
    if report["package_files"]:
        lines.append("Package files: " + ", ".join(report["package_files"]))
    return "\n".join(lines) + "\n"


def watch_cycle(project_dir, out_dir, known_manifest):
    """One watch comparison. Returns (changed, manifest, report|None).

    Split from the sleeping loop so the cycle is testable directly.
    """
    manifest = snapshot_project(project_dir)
    if known_manifest is not None and manifest == known_manifest:
        return False, manifest, None
    report = run_agent(project_dir, out_dir=out_dir)
    return True, snapshot_project(project_dir), report


def watch(project_dir, out_dir=None, interval=5.0):
    """Poll for board changes and re-run the agent cycle. Ctrl-C stops."""
    report = run_agent(project_dir, out_dir=out_dir)
    print(render_text(report), end="")
    known = snapshot_project(project_dir)
    print(f"fabready watch: polling every {interval:g}s — Ctrl-C to stop")
    try:
        while True:
            time.sleep(interval)
            changed, known, report = watch_cycle(project_dir, out_dir, known)
            if changed:
                print(render_text(report), end="")
    except KeyboardInterrupt:
        print("fabready watch: stopped")
    return 0
