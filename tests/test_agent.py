"""Agent mode: run/report, idempotence, abstain preservation, watch cycle."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from fabready import agent  # noqa: E402


def gr_line(x1, y1, x2, y2, layer="Edge.Cuts"):
    return (f'\t(gr_line (start {x1:g} {y1:g}) (end {x2:g} {y2:g}) '
            f'(stroke (width 0.1) (type default)) (layer "{layer}") '
            f'(uuid "00000000-0000-4000-8000-000000000000"))')


def board(*items):
    return ("(kicad_pcb\n\t(version 20240108)\n\t(generator \"pcbnew\")\n"
            + "\n".join(items) + "\n)\n")


def gap_board(gap=0.2):
    """50x30 outline with one small gap on the bottom edge."""
    return board(
        gr_line(0, 0, 25, 0), gr_line(25 + gap, 0, 50, 0),
        gr_line(50, 0, 50, 30), gr_line(50, 30, 0, 30),
        gr_line(0, 30, 0, 0))


def big_gap_board():
    """Outline with a 5 mm gap — FIX-2 must abstain (> 0.25 mm)."""
    return gap_board(gap=5.0)


def make_project(tmp, board_text, bom=False):
    project = Path(tmp) / "proj"
    project.mkdir()
    (project / "board.kicad_pcb").write_text(board_text, encoding="utf-8")
    if bom:
        (project / "bom.csv").write_text(
            "Ref,Value,Footprint,MPN\nR1,10k,R_0603,\n", encoding="utf-8")
    return project


class AgentRunTest(unittest.TestCase):
    def test_run_applies_provable_fix_and_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, gap_board(), bom=True)
            out = Path(tmp) / "out"
            original = (project / "board.kicad_pcb").read_bytes()
            report = agent.run_agent(project, out_dir=out)

            self.assertEqual(report["status"], "ran")
            self.assertEqual(len(report["applied"]), 1)
            applied = report["applied"][0]
            self.assertIn("FIX-2", applied["fix"])
            self.assertTrue(applied["evidence"]["verified"])
            self.assertAlmostEqual(applied["evidence"]["gap_mm"], 0.2,
                                   places=3)
            self.assertIn("never orders", report["claim_scope"])

            # Package: fixed copy + CPL + BOM scrub; project untouched.
            packaged = (out / "package" / "board.kicad_pcb").read_bytes()
            self.assertNotEqual(packaged, original)
            self.assertEqual((project / "board.kicad_pcb").read_bytes(),
                             original)
            self.assertTrue((out / "package" / "cpl-board.csv").exists())
            self.assertTrue(any("bom-scrub" in f
                                for f in report["package_files"]))
            self.assertEqual(len(report["report_only"]), 1)

            # Snapshot + on-disk reports + state all exist.
            self.assertTrue((out / "snapshot" / "board.kicad_pcb").exists())
            saved = json.loads((out / "agent_report.json")
                               .read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "ran")
            self.assertTrue((project / ".fabready-agent" / "state.json")
                            .exists())

    def test_second_run_no_changes_applies_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, gap_board())
            out = Path(tmp) / "out"
            agent.run_agent(project, out_dir=out)
            package_mtime = (out / "package" / "board.kicad_pcb") \
                .stat().st_mtime_ns
            report = agent.run_agent(project, out_dir=out)
            self.assertEqual(report["status"], "no_changes")
            self.assertEqual(report["applied"], [])
            self.assertEqual(report["package_files"], [])
            self.assertEqual((out / "package" / "board.kicad_pcb")
                             .stat().st_mtime_ns, package_mtime)

    def test_abstain_preserved_through_agent(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, big_gap_board())
            out = Path(tmp) / "out"
            original = (project / "board.kicad_pcb").read_bytes()
            report = agent.run_agent(project, out_dir=out)
            self.assertEqual(report["applied"], [])
            self.assertEqual(len(report["abstained"]), 1)
            self.assertTrue(report["abstained"][0]["reason"])
            # Abstained board passes into the package byte-identical.
            self.assertEqual((out / "package" / "board.kicad_pcb")
                             .read_bytes(), original)

    def test_changed_board_reruns_fully(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, gap_board())
            out = Path(tmp) / "out"
            agent.run_agent(project, out_dir=out)
            (project / "board.kicad_pcb").write_text(big_gap_board(),
                                                     encoding="utf-8")
            report = agent.run_agent(project, out_dir=out)
            self.assertEqual(report["status"], "ran")
            self.assertEqual(report["changes_since_last_run"]["changed"],
                             ["board.kicad_pcb"])
            self.assertEqual(len(report["abstained"]), 1)


class WatchCycleTest(unittest.TestCase):
    def test_cycle_detects_change_without_sleeping(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, gap_board())
            out = Path(tmp) / "out"
            known = agent.snapshot_project(project)
            changed, known, report = agent.watch_cycle(project, out, known)
            self.assertFalse(changed)
            self.assertIsNone(report)

            (project / "board.kicad_pcb").write_text(big_gap_board(),
                                                     encoding="utf-8")
            changed, known, report = agent.watch_cycle(project, out, known)
            self.assertTrue(changed)
            self.assertEqual(report["status"], "ran")

            changed, known, report = agent.watch_cycle(project, out, known)
            self.assertFalse(changed)
            self.assertIsNone(report)


class AgentCliTest(unittest.TestCase):
    def test_agent_cli_and_idempotent_second_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, gap_board())
            out = Path(tmp) / "out"
            cmd = [sys.executable, "-m", "fabready", "agent",
                   str(project), "--out", str(out)]
            first = subprocess.run(cmd, cwd=ROOT, capture_output=True,
                                   text=True, timeout=60)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertIn("APPLIED", first.stdout)
            second = subprocess.run(cmd, cwd=ROOT, capture_output=True,
                                    text=True, timeout=60)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertIn("no_changes", second.stdout)

    def test_agent_missing_project_is_usage_error_3(self):
        proc = subprocess.run(
            [sys.executable, "-m", "fabready", "agent", "/nonexistent/proj"],
            cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 3)
        self.assertIn("usage error", proc.stderr)


if __name__ == "__main__":
    unittest.main()
