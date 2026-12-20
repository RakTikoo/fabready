"""FabReady KiCad plugin — runner glue (no KiCad imports, pure stdlib).

This module is the testable half of the PCM plugin. It contains NO
fix logic of its own: it locates an installed FabReady (the PyPI
package, which pulls in the KiCad Preflight engine as its dependency),
runs the real ``fabready agent`` pipeline as a subprocess on a
*snapshot copy* of the board's project files, and formats the agent's
own report for the dialog. The open board and the project on disk are
never edited — fixes land only in the package under ``fabready-out/``,
exactly as the CLI agent writes them.

Why a subprocess: KiCad embeds its own Python, which is usually not
the Python FabReady was installed into. Probing candidate interpreters
for an importable ``fabready`` keeps the plugin honest — if none is
found, the user gets a plain message with the install command instead
of a traceback.

The snapshot copy matters too: the agent keeps per-project state and
treats an unchanged project as ``no_changes``. Inside KiCad the user
expects a full run on every click, so the pipeline always runs against
a fresh temporary copy of the saved board file (plus any sibling BOM
CSVs) while the package and report are written to the real project's
``fabready-out/``.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PIP_INSTALL_COMMAND = "pip install fabready"

NOT_INSTALLED_TEXT = (
    "FabReady is not installed for any Python on this machine.\n"
    "\n"
    "The KiCad plugin is only a front door: the checking/fixing engine\n"
    "is the FabReady package (which installs the KiCad Preflight\n"
    "engine as its dependency). Install it with:\n"
    "\n"
    f"    {PIP_INSTALL_COMMAND}\n"
    "\n"
    "Use the pip of a Python 3.10+ that is on your PATH (KiCad embeds\n"
    "its own Python, which is usually not the one you want). If you\n"
    "run FabReady from a source checkout instead, set FABREADY_PYTHON\n"
    "to that checkout's Python. If the Preflight engine lives in a\n"
    "source checkout rather than an installed package, also set\n"
    "FABREADY_PREFLIGHT_SRC to the kicad-preflight checkout path.\n"
    "Nothing was run and nothing was changed."
)

ENGINE_MISSING_TEXT = (
    "FabReady was found, but its KiCad Preflight engine was not.\n"
    "\n"
    "A normal install brings the engine with it:\n"
    "\n"
    f"    {PIP_INSTALL_COMMAND}\n"
    "\n"
    "If you run FabReady from a source checkout, set\n"
    "FABREADY_PREFLIGHT_SRC to a kicad-preflight checkout instead.\n"
    "Nothing was run and nothing was changed."
)

_PROBE = (
    "import fabready.agent, fabready.preflight_bridge as b\n"
    "try:\n"
    "    b.source_description()\n"
    "except Exception:\n"
    "    raise SystemExit(4)\n"
)


def python_candidates():
    """Interpreter candidates, best first (FABREADY_PYTHON wins)."""
    seen = []
    for cand in (os.environ.get("FABREADY_PYTHON"), sys.executable,
                 "python3", "python"):
        if cand and cand not in seen:
            seen.append(cand)
    return seen


def _probe(python):
    """0 = fabready + engine importable, 4 = engine missing, else None."""
    try:
        proc = subprocess.run([python, "-c", _PROBE],
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode == 0:
        return 0
    if proc.returncode == 4:
        return 4
    return None


def find_python(candidates=None):
    """First interpreter that can run FabReady.

    Returns ``(python, None)`` or ``(None, message)`` where the message
    is the plain-language text the dialog shows.
    """
    engine_missing = False
    for cand in candidates if candidates is not None else python_candidates():
        result = _probe(cand)
        if result == 0:
            return cand, None
        if result == 4:
            engine_missing = True
    return None, ENGINE_MISSING_TEXT if engine_missing else NOT_INSTALLED_TEXT


def _is_bom_csv(path):
    return path.suffix.lower() == ".csv" and "bom" in path.name.lower()


def _snapshot(board_path, project_dir, snap_dir):
    """Copy the saved board + sibling BOM CSVs into the snapshot dir."""
    shutil.copyfile(board_path, snap_dir / board_path.name)
    for path in sorted(project_dir.iterdir()):
        if path.is_file() and _is_bom_csv(path) and path != board_path:
            shutil.copyfile(path, snap_dir / path.name)


def format_text(board_name, out_dir, agent_stdout):
    """Dialog text: honesty header + the agent's own rendered report."""
    header = (
        f"FabReady — {board_name}\n"
        "Ran on the board file as last saved on disk. If the open board\n"
        "has unsaved changes, save it (Ctrl+S) and run FabReady again to\n"
        "include them. The open board was NOT edited: fixes are in the\n"
        f"package under {out_dir} — review them there before ordering.\n"
        "\n"
    )
    return header + agent_stdout


def run_on_board(board_path, project_dir=None, out_dir=None,
                 candidates=None):
    """Run the FabReady agent pipeline for one board. Never raises.

    Returns a dict: ``status`` is ``ok`` / ``not_installed`` /
    ``error``; ``text`` is the dialog text; ``report`` is the agent
    report dict (only on ``ok``); ``out_dir`` where the package went.
    """
    board_path = Path(board_path)
    project_dir = Path(project_dir) if project_dir else board_path.parent
    out_dir = Path(out_dir) if out_dir else project_dir / "fabready-out"

    if not board_path.is_file():
        return {"status": "error", "report": None, "out_dir": str(out_dir),
                "text": f"FabReady: board file not found: {board_path}\n"
                        "Save the board in KiCad first, then run again."}

    python, message = find_python(candidates)
    if python is None:
        return {"status": "not_installed", "report": None,
                "out_dir": str(out_dir), "text": message}

    with tempfile.TemporaryDirectory(prefix="fabready-plugin-") as tmp:
        snap_dir = Path(tmp) / "project"
        snap_dir.mkdir()
        _snapshot(board_path, project_dir, snap_dir)
        try:
            proc = subprocess.run(
                [python, "-m", "fabready", "agent", str(snap_dir),
                 "--out", str(out_dir)],
                capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.SubprocessError) as exc:
            return {"status": "error", "report": None,
                    "out_dir": str(out_dir),
                    "text": f"FabReady could not run: {exc}"}
        report_path = out_dir / "agent_report.json"
        if proc.returncode != 0 or not report_path.is_file():
            detail = (proc.stderr or proc.stdout or "").strip()
            return {"status": "error", "report": None,
                    "out_dir": str(out_dir),
                    "text": "FabReady run failed.\n\n" + detail}
        report = json.loads(report_path.read_text(encoding="utf-8"))
    return {"status": "ok", "report": report, "out_dir": str(out_dir),
            "text": format_text(board_path.name, out_dir, proc.stdout)}


if __name__ == "__main__":  # headless smoke path: runner.py BOARD.kicad_pcb
    result = run_on_board(sys.argv[1])
    print(result["text"])
    raise SystemExit(0 if result["status"] == "ok" else 3)
