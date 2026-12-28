#!/usr/bin/env python3
"""FabReady benchmark runner — synthetic corpus v1.

Runs the installed-from-source FabReady CLI (``python -m fabready``)
over every case in ``expected.json`` and compares the tool's actual
output against the hand-authored expectation for that case. Prints one
line per case and a summary; writes the full record to
``results.json`` next to this script. Exit code 0 iff every case
matches its expectation.

    python3 benchmark/run_benchmark.py

FabReady needs the KiCad Preflight engine: set
FABREADY_PREFLIGHT_SRC to a kicad-preflight checkout, or keep the
usual sibling checkout at ~/workspace/agentic-spikes/kicad-preflight-src
(the bridge's default). Nothing here touches the network, and package
cases run on a throwaway copy of the fixture project — the corpus
itself is never written to.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

BENCH = Path(__file__).resolve().parent
ROOT = BENCH.parent


def _tool_env():
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    if not env.get("FABREADY_PREFLIGHT_SRC"):
        default = Path.home() / "workspace" / "agentic-spikes" / \
            "kicad-preflight-src"
        if (default / "preflight" / "bom.py").exists():
            env["FABREADY_PREFLIGHT_SRC"] = str(default)
    return env


def _run_cli(args):
    proc = subprocess.run([sys.executable, "-m", "fabready", *args],
                          cwd=ROOT, env=_tool_env(), capture_output=True,
                          text=True, timeout=120)
    return proc


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _check(failures, label, expected, actual):
    if expected != actual:
        failures.append(f"{label}: expected {expected!r}, got {actual!r}")


def _check_contains(failures, label, needle, haystack):
    if needle not in haystack:
        failures.append(f"{label}: expected {needle!r} in {haystack!r}")


def run_bom(case, tmp):
    out = Path(tmp) / "report.json"
    proc = _run_cli(["bom-scrub", str(BENCH / case["fixture"]),
                     "--json", str(out)])
    if proc.returncode != 0:
        return {}, [f"CLI exit {proc.returncode}: {proc.stderr.strip()}"]
    report = _load_json(out)
    exp = case["expect"]
    actual = {
        "flagged": report["summary"]["flagged"],
        "would_change": report["summary"]["would_change"],
        "flagged_codes": sorted(f["code"] for f in report["flagged"]),
        "would_change_types": sorted(w["type"]
                                     for w in report["would_change"]),
    }
    failures = []
    for key, value in actual.items():
        _check(failures, key, exp[key], value)
    return actual, failures


def run_cpl(case, tmp):
    out = Path(tmp) / "coverage.json"
    args = ["cpl", str(BENCH / case["fixture"]), "--json", str(out)]
    if case.get("offsets"):
        args += ["--offsets", str(BENCH / case["offsets"])]
    proc = _run_cli(args)
    if proc.returncode != 0:
        return {}, [f"CLI exit {proc.returncode}: {proc.stderr.strip()}"]
    cov = _load_json(out)
    exp = case["expect"]
    actual = {
        "footprints_emitted": cov["footprints_emitted"],
        "with_known_offset": cov["with_known_offset"],
        "unknown_offset": cov["unknown_offset"],
        "flagged_refs": sorted(f["ref"] for f in cov["flagged_unknowns"]),
        "duplicate_refs": sorted(cov["duplicate_refs"]),
        "excluded_refs": sorted(e["ref"] for e in cov["excluded"]),
        "skipped": len(cov["skipped"]),
    }
    failures = []
    for key, value in actual.items():
        _check(failures, key, exp[key], value)
    if "rotations" in exp:
        rotations = {r["ref"]: r["rotation"] for r in cov["rows"]}
        actual["rotations"] = {ref: rotations.get(ref)
                                for ref in exp["rotations"]}
        for ref, want in exp["rotations"].items():
            _check(failures, f"rotation[{ref}]", want, rotations.get(ref))
    if "positions" in exp:
        # [ref, mid_x, mid_y] per emitted row, sorted so duplicate
        # designators compare as a multiset. Mid Y is the stored board
        # Y negated (KiCad position-file convention).
        positions = sorted([r["ref"], r["mid_x"], r["mid_y"]]
                           for r in cov["rows"])
        actual["positions"] = positions
        _check(failures, "positions",
               sorted([list(p) for p in exp["positions"]]), positions)
    return actual, failures


def run_outline(case, tmp):
    out = Path(tmp) / "outline.json"
    proc = _run_cli(["outline-snap", str(BENCH / case["fixture"]),
                     "--json", str(out)])
    if proc.returncode != 0:
        return {}, [f"CLI exit {proc.returncode}: {proc.stderr.strip()}"]
    report = _load_json(out)
    exp = case["expect"]
    actual = {"verdict": report["verdict"]}
    failures = []
    _check(failures, "verdict", exp["verdict"], report["verdict"])
    if "gap_mm" in exp:
        actual["gap_mm"] = report["gap_mm"]
        if report["gap_mm"] is None or \
                abs(report["gap_mm"] - exp["gap_mm"]) > 0.01:
            failures.append(f"gap_mm: expected ~{exp['gap_mm']}, "
                            f"got {report['gap_mm']!r}")
    if "reason_contains" in exp:
        actual["reason"] = report["reason"]
        _check_contains(failures, "reason", exp["reason_contains"],
                        report["reason"])
    return actual, failures


def run_package(case, tmp):
    src = BENCH / case["fixture"]
    project = Path(tmp) / "proj"
    shutil.copytree(src, project)
    board = project / "board.kicad_pcb"
    board_hash_before = hashlib.sha256(board.read_bytes()).hexdigest()
    out = Path(tmp) / "package.json"
    proc = _run_cli(["package", str(project), "--json", str(out)])
    if proc.returncode != 0:
        return {}, [f"CLI exit {proc.returncode}: {proc.stderr.strip()}"]
    report = _load_json(out)
    exp = case["expect"]
    zip_path = project / "fabready-out" / "board-fab-package.zip"
    actual = {"verdict": report["verdict"],
              "zip_written": zip_path.exists(),
              "board_unchanged": hashlib.sha256(
                  board.read_bytes()).hexdigest() == board_hash_before}
    failures = []
    _check(failures, "verdict", exp["verdict"], report["verdict"])
    _check(failures, "zip_written", exp["zip_written"],
           actual["zip_written"])
    if not actual["board_unchanged"]:
        failures.append("board_unchanged: package mode edited the "
                        "project board")
    if "missing" in exp:
        actual["missing"] = report["missing"]
        _check(failures, "missing", exp["missing"], report["missing"])
    if "missing_contains" in exp:
        actual["missing"] = report["missing"]
        joined = "\n".join(report["missing"])
        for needle in exp["missing_contains"]:
            _check_contains(failures, "missing", needle, joined)
    if "reason_contains" in exp:
        actual["reason"] = report["reason"]
        _check_contains(failures, "reason", exp["reason_contains"],
                        report["reason"] or "")
    if "cpl_rows" in exp:
        actual["cpl_rows"] = report["cpl"]["rows"]
        _check(failures, "cpl_rows", exp["cpl_rows"], report["cpl"]["rows"])
    if "outline_fix_verdict" in exp:
        actual["outline_fix_verdict"] = report["outline_fix"]["verdict"]
        _check(failures, "outline_fix_verdict", exp["outline_fix_verdict"],
               report["outline_fix"]["verdict"])
    if "zip_entries" in exp:
        with zipfile.ZipFile(zip_path) as zf:
            entries = sorted(zf.namelist())
        actual["zip_entries"] = entries
        _check(failures, "zip_entries", sorted(exp["zip_entries"]), entries)
    return actual, failures


RUNNERS = {"bom": run_bom, "cpl": run_cpl, "outline": run_outline,
           "package": run_package}


def _fabready_version():
    text = (ROOT / "fabready" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "unknown"


def main():
    spec = _load_json(BENCH / "expected.json")
    results = []
    passed = 0
    for case in spec["cases"]:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                actual, failures = RUNNERS[case["kind"]](case, tmp)
            except Exception as exc:  # a runner crash is a failed case
                actual, failures = {}, [f"runner error: {exc!r}"]
        ok = not failures
        passed += ok
        results.append({"id": case["id"], "kind": case["kind"],
                        "passed": ok, "failures": failures,
                        "actual": actual})
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']}")
        for failure in failures:
            print(f"      {failure}")
    total = len(spec["cases"])
    print(f"\n{passed}/{total} cases match their expectations")
    record = {
        "corpus": spec["corpus"],
        "corpus_version": spec["corpus_version"],
        "fabready_version": _fabready_version(),
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": sys.version.split()[0],
        "cases_passed": passed,
        "cases_total": total,
        "cases": results,
    }
    (BENCH / "results.json").write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
