"""Chain mode: the SPEC §1 flow — Preflight check, provable fixes
on a copy, Preflight re-check, package + gerber-mode validation,
one combined report.

The blocking tests use the benchmark corpus fixtures (copied into a
temp dir first — chain mode writes its reports beside the project
only when the default out dir is used; these tests always pass an
explicit out dir inside the temp tree). The ready test builds a
minimal project inline whose schematic actually contains its PCB's
part, with a 0.1 mm outline gap FIX-2 can snap.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from fabready import chain as chain_mode  # noqa: E402

FIXTURES = ROOT / "benchmark" / "fixtures" / "projects"

SCH = """(kicad_sch
\t(version 20231120)
\t(generator "eeschema")
\t(generator_version "8.0")
\t(uuid "f0000000-0000-4000-8000-000000000001")
\t(paper "A4")
\t(lib_symbols
\t\t(symbol "Device:R"
\t\t\t(property "Reference" "R" (at 2.032 0 90) (effects (font (size 1.27 1.27))))
\t\t\t(property "Value" "R" (at 0 0 90) (effects (font (size 1.27 1.27))))
\t\t)
\t)
\t(symbol
\t\t(lib_id "Device:R")
\t\t(at 63.5 50.8 90)
\t\t(unit 1)
\t\t(exclude_from_sim no)
\t\t(in_bom yes)
\t\t(on_board yes)
\t\t(dnp no)
\t\t(uuid "f1000000-0000-4000-8000-000000000002")
\t\t(property "Reference" "R1" (at 65.532 50.8 90) (effects (font (size 1.27 1.27))))
\t\t(property "Value" "330R" (at 63.5 50.8 90) (effects (font (size 1.27 1.27))))
\t\t(property "Footprint" "Resistor_SMD:R_0805_2012Metric" (at 63.5 50.8 0) (effects (font (size 1.27 1.27)) hide))
\t\t(property "Datasheet" "~" (at 63.5 50.8 0) (effects (font (size 1.27 1.27)) hide))
\t\t(pin "1" (uuid "f1000000-0000-4000-8000-000000000011"))
\t\t(pin "2" (uuid "f1000000-0000-4000-8000-000000000012"))
\t)
\t(sheet_instances
\t\t(path "/" (page "1"))
\t)
)
"""

PCB_GAP = """(kicad_pcb
\t(version 20240108)
\t(generator "pcbnew")
\t(generator_version "8.0")
\t(general (thickness 1.6))
\t(layers
\t\t(0 "F.Cu" signal)
\t\t(31 "B.Cu" signal)
\t)
\t(net 0 "")
\t(net 1 "NET")
\t(gr_line (start 0 0) (end 50 0) (stroke (width 0.1) (type default)) (layer "Edge.Cuts") (uuid "c0000000-0000-4000-8000-000000000001"))
\t(gr_line (start 50 0) (end 50 30) (stroke (width 0.1) (type default)) (layer "Edge.Cuts") (uuid "c0000000-0000-4000-8000-000000000002"))
\t(gr_line (start 50 30) (end 0 30) (stroke (width 0.1) (type default)) (layer "Edge.Cuts") (uuid "c0000000-0000-4000-8000-000000000003"))
\t(gr_line (start 0 30) (end 0 0.1) (stroke (width 0.1) (type default)) (layer "Edge.Cuts") (uuid "c0000000-0000-4000-8000-000000000004"))
\t(footprint "Resistor_SMD:R_0805_2012Metric"
\t\t(layer "F.Cu")
\t\t(uuid "f4000000-0000-4000-8000-000000000002")
\t\t(at 25 15)
\t\t(property "Reference" "R1" (at 0 -2.2 0) (layer "F.SilkS"))
\t\t(property "Value" "330R" (at 0 2.2 0) (layer "F.Fab"))
\t\t(attr smd)
\t\t(pad "1" smd roundrect (at -0.95 0) (size 1.1 1.3) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.2) (net 1 "NET"))
\t\t(pad "2" smd roundrect (at 0.95 0) (size 1.1 1.3) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.2) (net 0 ""))
\t)
)
"""

BOM = ("Comment,Designator,Footprint,LCSC Part #,Quantity\n"
       "330R,R1,Resistor_SMD:R_0805_2012Metric,C25804,1\n")

GERBERS = {
    "board-F_Cu.gtl": "G04 fake top copper*\n",
    "board-B_Cu.gbl": "G04 fake bottom copper*\n",
    "board-F_Mask.gts": "G04 fake top mask*\n",
    "board-B_Mask.gbs": "G04 fake bottom mask*\n",
    "board-F_Silkscreen.gto": "G04 fake silkscreen*\n",
    "board-Edge_Cuts.gm1": "G04 fake outline*\n",
    "board.drl": "M48\n; fake drill\n%\n",
}


def _copy_fixture(name, tmp):
    src = FIXTURES / name
    dst = Path(tmp) / name
    shutil.copytree(src, dst)
    return dst


class BlockedChainTest(unittest.TestCase):
    """Preflight BLOCKs and FabReady cannot fix the findings: the
    chain must say BLOCKED, show the findings, and write no zip —
    the exact disconnect package mode alone once had (it said READY
    on this same fixture)."""

    def test_pkg_complete_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = _copy_fixture("pkg-complete", tmp)
            out = Path(tmp) / "out"
            report = chain_mode.run_chain(project, out_dir=out)
            self.assertEqual(report["verdict"], "blocked")
            self.assertEqual(report["preflight_before"]["verdict"],
                             "BLOCK")
            self.assertEqual(report["preflight_after"]["verdict"],
                             "BLOCK")
            self.assertEqual(report["package"]["result"],
                             "not packaged")
            self.assertFalse(
                list(out.glob("*.zip")),
                "no zip may be written while Preflight BLOCKs")
            saved = json.loads(
                (out / "chain_report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["verdict"], "blocked")
            rules = {f["rule"]
                     for f in saved["preflight_after"]["findings"]}
            self.assertIn("PCB_PART_NOT_IN_SCHEMATIC", rules)
            text = (out / "chain_report.txt").read_text(
                encoding="utf-8")
            self.assertIn("Chain verdict: BLOCKED", text)
            self.assertIn("NOT PACKAGED", text)

    def test_gap_board_fix_clears_its_finding_but_still_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = _copy_fixture("pkg-gap-board", tmp)
            out = Path(tmp) / "out"
            report = chain_mode.run_chain(project, out_dir=out)
            fix = report["fixes"][0]
            self.assertTrue(fix["applied"])
            self.assertTrue(fix["evidence"]["verified"])
            cleared = {f["rule"] for f in report["findings_cleared"]}
            self.assertIn("BOARD_OUTLINE_OPEN", cleared)
            after_rules = {f["rule"] for f in
                           report["preflight_after"]["findings"]}
            self.assertNotIn("BOARD_OUTLINE_OPEN", after_rules)
            # The remaining BLOCKs are not FabReady's to fix, so the
            # chain still blocks and writes no zip.
            self.assertEqual(report["verdict"], "blocked")
            self.assertFalse(list(out.glob("*.zip")))
            # The project itself was never edited: its board still
            # has the gap (the fix landed on the chain's copy).
            board_text = (project / "board.kicad_pcb").read_text(
                encoding="utf-8")
            self.assertIn("(start 25.1 0)", board_text)


class ReadyChainTest(unittest.TestCase):
    """A project Preflight accepts once the outline gap is snapped:
    before BLOCK (outline open) -> fix -> after not BLOCK ->
    package ready -> gerber-mode PASS -> chain ready, zip written."""

    def test_chain_ready_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            project.mkdir()
            (project / "board.kicad_sch").write_text(
                SCH, encoding="utf-8")
            (project / "board.kicad_pcb").write_text(
                PCB_GAP, encoding="utf-8")
            (project / "bom.csv").write_text(BOM, encoding="utf-8")
            for name, content in GERBERS.items():
                (project / name).write_text(content, encoding="utf-8")
            out = Path(tmp) / "out"
            report = chain_mode.run_chain(project, out_dir=out)
            self.assertEqual(report["preflight_before"]["verdict"],
                             "BLOCK")
            before_rules = {f["rule"] for f in
                            report["preflight_before"]["findings"]}
            self.assertIn("BOARD_OUTLINE_OPEN", before_rules)
            self.assertNotEqual(report["preflight_after"]["verdict"],
                                "BLOCK")
            cleared = {f["rule"] for f in report["findings_cleared"]}
            self.assertIn("BOARD_OUTLINE_OPEN", cleared)
            self.assertEqual(report["verdict"], "ready")
            self.assertEqual(report["gerber_check"]["verdict"],
                             "PASS")
            zip_path = Path(report["package"]["zip"]["path"])
            self.assertTrue(zip_path.exists())
            # The project's own board still has its gap.
            self.assertIn("(end 0 0.1)",
                          (project / "board.kicad_pcb").read_text(
                              encoding="utf-8"))


class AbstainChainTest(unittest.TestCase):
    def test_no_board_abstains(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            report = chain_mode.run_chain(tmp, out_dir=out)
            self.assertEqual(report["verdict"], "abstain")
            self.assertIn("no .kicad_pcb", report["reason"])
            self.assertTrue((out / "chain_report.json").exists())


class BridgeVersionFloorTest(unittest.TestCase):
    """The bridge must refuse a Preflight tree older than the
    declared >= 0.7.1 floor, naming the version it found — the
    stale 0.6.0 sibling fallback was the bug this guards."""

    def test_old_engine_tree_is_refused_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "old-engine"
            (fake / "preflight").mkdir(parents=True)
            (fake / "preflight" / "__init__.py").write_text(
                '__version__ = "0.6.0"\n', encoding="utf-8")
            (fake / "preflight" / "bom.py").write_text(
                "", encoding="utf-8")
            proj = Path(tmp) / "proj"
            proj.mkdir()
            (proj / "board.kicad_pcb").write_text(
                "(kicad_pcb)\n", encoding="utf-8")
            env = dict(os.environ)
            env["FABREADY_PREFLIGHT_SRC"] = str(fake)
            env["PYTHONPATH"] = str(ROOT)
            proc = subprocess.run(
                [sys.executable, "-m", "fabready", "chain", str(proj)],
                capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(proc.returncode, 3)
            self.assertIn("0.6.0", proc.stderr)
            self.assertIn("0.7.1", proc.stderr)


if __name__ == "__main__":
    unittest.main()
