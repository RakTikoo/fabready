"""Package mode: assembly + validation of the orderable fab zip.

Fixture projects are built inline: a board (closed outline, or the
FIX-2 gap outline), a BOM CSV, and a set of small fake Gerber/drill
files with KiCad plot names. Package mode never generates Gerbers —
the fixtures stand in for files the user exported from KiCad.
"""

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from fabready import package as package_mode  # noqa: E402


def gr_line(x1, y1, x2, y2, layer="Edge.Cuts"):
    return (f'\t(gr_line (start {x1:g} {y1:g}) (end {x2:g} {y2:g}) '
            f'(stroke (width 0.1) (type default)) (layer "{layer}") '
            f'(uuid "00000000-0000-4000-8000-000000000000"))')


def footprint(ref, value, fp, x, y, rot=None):
    at = f"(at {x:g} {y:g}" + (f" {rot:g}" if rot is not None else "") + ")"
    return (f'\t(footprint "{fp}"\n'
            f'\t\t(layer "F.Cu")\n'
            f'\t\t(uuid "a0000000-0000-4000-8000-00000000000{ref[-1]}")\n'
            f'\t\t{at}\n'
            f'\t\t(property "Reference" "{ref}" (at 0 -2 0) '
            f'(layer "F.SilkS"))\n'
            f'\t\t(property "Value" "{value}" (at 0 2 0) '
            f'(layer "F.Fab"))\n'
            f'\t\t(attr smd)\n'
            f'\t\t(pad "1" smd rect (at -0.95 0) (size 1.1 1.3) '
            f'(layers "F.Cu" "F.Paste" "F.Mask") (net 1 "NET"))\n'
            f'\t)')


def board(*items):
    return ("(kicad_pcb\n\t(version 20240108)\n\t(generator \"pcbnew\")\n"
            "\t(layers\n\t\t(0 \"F.Cu\" signal)\n"
            "\t\t(31 \"B.Cu\" signal)\n\t)\n"
            "\t(net 0 \"\")\n\t(net 1 \"NET\")\n"
            + "\n".join(items) + "\n)\n")


def parts():
    return (footprint("U1", "NE555", "Package_SO:SOIC-8_3.9x4.9mm", 10, 10, 90),
            footprint("R1", "330R", "Resistor_SMD:R_0805_2012Metric", 20, 10))


def closed_board():
    return board(
        gr_line(0, 0, 50, 0), gr_line(50, 0, 50, 30),
        gr_line(50, 30, 0, 30), gr_line(0, 30, 0, 0), *parts())


def gap_board(gap=0.2):
    """50x30 outline with one small gap on the bottom edge (FIX-2)."""
    return board(
        gr_line(0, 0, 25, 0), gr_line(25 + gap, 0, 50, 0),
        gr_line(50, 0, 50, 30), gr_line(50, 30, 0, 30),
        gr_line(0, 30, 0, 0), *parts())


GERBER_SET = {
    "board-F_Cu.gtl": "%FSLAX46Y46*%\nG04 F_Cu*\nM02*\n",
    "board-B_Cu.gbl": "%FSLAX46Y46*%\nG04 B_Cu*\nM02*\n",
    "board-F_Mask.gts": "%FSLAX46Y46*%\nG04 F_Mask*\nM02*\n",
    "board-B_Mask.gbs": "%FSLAX46Y46*%\nG04 B_Mask*\nM02*\n",
    "board-F_Silkscreen.gto": "%FSLAX46Y46*%\nG04 F_SilkS*\nM02*\n",
    "board-Edge_Cuts.gm1": "%FSLAX46Y46*%\nG04 Edge_Cuts*\nM02*\n",
    "board.drl": "M48\n; DRILL file\nT1C0.800\n%\n",
}

BOM_OK = ("Comment,Designator,Footprint,LCSC Part #,Quantity\n"
          "NE555,U1,SOIC-8,C12345,1\n"
          "330R,R1,0805,C17630,1\n")


def make_project(tmp, board_text, gerbers=GERBER_SET, bom=BOM_OK):
    project = Path(tmp) / "proj"
    project.mkdir()
    (project / "board.kicad_pcb").write_text(board_text, encoding="utf-8")
    if bom is not None:
        (project / "bom.csv").write_text(bom, encoding="utf-8")
    if gerbers is not None:
        gdir = project / "gerbers"
        gdir.mkdir()
        for name, text in gerbers.items():
            (gdir / name).write_text(text, encoding="utf-8")
    return project


def zip_path(project):
    return project / "fabready-out" / "board-fab-package.zip"


class PackageReadyTest(unittest.TestCase):
    def test_complete_package_ready_and_zip_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, gap_board())
            original = (project / "board.kicad_pcb").read_bytes()
            report = package_mode.build_package(project)

            self.assertEqual(report["verdict"], "ready")
            self.assertEqual(report["missing"], [])
            # FIX-2 snap applied to the CPL's board copy, verified.
            self.assertEqual(report["outline_fix"]["verdict"], "snap")
            self.assertTrue(report["outline_fix"]["evidence"]["verified"])
            # The project board itself is never edited.
            self.assertEqual((project / "board.kicad_pcb").read_bytes(),
                             original)

            zp = zip_path(project)
            self.assertTrue(zp.exists())
            self.assertEqual(report["zip"]["path"], str(zp))
            with zipfile.ZipFile(zp) as zf:
                names = zf.namelist()
                self.assertEqual(names, sorted(names))
                self.assertEqual(set(names), {
                    "board-F_Cu.gtl", "board-B_Cu.gbl",
                    "board-F_Mask.gts", "board-B_Mask.gbs",
                    "board-F_Silkscreen.gto", "board-Edge_Cuts.gm1",
                    "board.drl", "bom-board.csv", "cpl-board.csv"})
                # Gerber bytes pass through unchanged.
                self.assertEqual(
                    zf.read("board-F_Cu.gtl").decode("utf-8"),
                    GERBER_SET["board-F_Cu.gtl"])
                bom_text = zf.read("bom-board.csv").decode("utf-8")
                self.assertTrue(bom_text.startswith(
                    "Comment,Designator,Footprint,LCSC Part #\n"))
                self.assertIn("NE555,U1,SOIC-8,C12345", bom_text)
                cpl_text = zf.read("cpl-board.csv").decode("utf-8")
                self.assertTrue(cpl_text.startswith(
                    "Designator,Mid X,Mid Y,Layer,Rotation\n"))
                self.assertIn("U1,", cpl_text)
                self.assertIn("R1,", cpl_text)
            # Report files land beside the zip.
            saved = json.loads((project / "fabready-out"
                                / "package_report.json")
                               .read_text(encoding="utf-8"))
            self.assertEqual(saved["verdict"], "ready")
            # The shareable HTML summary page lands beside the other
            # reports: verdict, board, checks — and the known
            # unverified bottom-side rotation item printed on it,
            # with no full local path.
            page = (project / "fabready-out" / "package_report.html") \
                .read_text(encoding="utf-8")
            self.assertIn("<!DOCTYPE html>", page)
            self.assertIn("READY", page)
            self.assertIn("board.kicad_pcb", page)
            self.assertIn("UNVERIFIED against a real order", page)
            self.assertIn("bottom-side", page)
            self.assertNotIn(str(project), page)

    def test_closed_outline_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board())
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "ready")
            self.assertEqual(report["outline_fix"]["verdict"],
                             "already_closed")
            self.assertTrue(zip_path(project).exists())

    def test_identical_duplicate_layer_deduped(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board())
            dup = project / "plot-copy"
            dup.mkdir()
            (dup / "board-F_Cu.gtl").write_text(
                GERBER_SET["board-F_Cu.gtl"], encoding="utf-8")
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "ready")
            self.assertEqual(len(report["gerbers"]["deduped"]), 1)
            self.assertEqual(report["gerbers"]["deduped"][0]["layer"],
                             "F_Cu")


class PackageIncompleteTest(unittest.TestCase):
    def test_missing_layer_named_no_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            gerbers = {k: v for k, v in GERBER_SET.items()
                       if k != "board-B_Mask.gbs"}
            project = make_project(tmp, closed_board(), gerbers=gerbers)
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "incomplete")
            self.assertTrue(any("B.Mask" in m
                                for m in report["missing"]),
                            report["missing"])
            self.assertFalse(zip_path(project).exists())

    def test_bom_row_without_lcsc_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            bom = ("Comment,Designator,Footprint,LCSC Part #,Quantity\n"
                   "NE555,U1,SOIC-8,C12345,1\n"
                   "330R,R1,0805,,1\n")
            project = make_project(tmp, closed_board(), bom=bom)
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "incomplete")
            self.assertTrue(any("R1" in m and "LCSC" in m
                                for m in report["missing"]),
                            report["missing"])
            self.assertFalse(zip_path(project).exists())

    def test_missing_bom_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board(), bom=None)
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "incomplete")
            self.assertTrue(any("BOM" in m for m in report["missing"]),
                            report["missing"])
            self.assertFalse(zip_path(project).exists())

    def test_non_bom_csvs_are_not_a_bom(self):
        # A notes CSV and a CPL-shaped CSV (Designator column but no
        # other BOM column) must not be picked up as the BOM.
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board(), bom=None)
            (project / "notes.csv").write_text(
                "Note,Text\nrev A,first spin\n", encoding="utf-8")
            (project / "cpl.csv").write_text(
                "Designator,Mid X,Mid Y,Layer,Rotation\n"
                "U1,10.0000,-10.0000,Top,90\n", encoding="utf-8")
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "incomplete")
            self.assertTrue(any("BOM" in m for m in report["missing"]),
                            report["missing"])
            self.assertFalse(zip_path(project).exists())


class PackageBomDiscoveryTest(unittest.TestCase):
    """Finding 3 (real-board benchmark, 2026-12-28): a BOM whose
    filename does not contain "bom" — esp-rust-board ships
    bom/esp-rust-board.csv — is discovered by its header row."""

    def test_bom_found_by_content_not_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board(), bom=None)
            bom_dir = project / "bom"
            bom_dir.mkdir()
            (bom_dir / "board-parts.csv").write_text(BOM_OK,
                                                     encoding="utf-8")
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "ready")
            self.assertEqual(report["bom"]["source"],
                             str(Path("bom") / "board-parts.csv"))
            self.assertTrue(zip_path(project).exists())

    def test_two_content_boms_abstain(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board(), bom=None)
            (project / "parts-a.csv").write_text(BOM_OK, encoding="utf-8")
            (project / "parts-b.csv").write_text(
                BOM_OK.replace("C12345", "C99999"), encoding="utf-8")
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "abstain")
            self.assertIn("multiple BOM CSVs", report["reason"])
            self.assertFalse(zip_path(project).exists())

    def test_identical_bom_copies_are_one_bom(self):
        # esp-rust-board ships the same BOM at the project root and in
        # bom/: byte-identical copies are one BOM, not an abstain.
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board(), bom=None)
            (project / "parts.csv").write_text(BOM_OK, encoding="utf-8")
            bom_dir = project / "bom"
            bom_dir.mkdir()
            (bom_dir / "parts-copy.csv").write_text(BOM_OK,
                                                    encoding="utf-8")
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "ready")
            self.assertEqual(report["bom"]["source"],
                             str(Path("bom") / "parts-copy.csv"))
            self.assertEqual(report["bom"]["identical_copies"],
                             ["parts.csv"])

    def test_position_file_is_not_a_bom(self):
        # A KiCad .pos CSV (Ref + Package columns, but PosX/PosY
        # position columns) must not be mistaken for a BOM.
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board(), bom=None)
            (project / "board-top-pos.csv").write_text(
                "Ref,Val,Package,PosX,PosY,Rot,Side\n"
                "U1,NE555,SOIC-8,10.0,-10.0,90,top\n", encoding="utf-8")
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "incomplete")
            self.assertTrue(any("BOM" in m for m in report["missing"]),
                            report["missing"])
            self.assertFalse(zip_path(project).exists())


class PackageAbstainTest(unittest.TestCase):
    def test_no_gerbers_clean_abstain(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board(), gerbers=None)
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "abstain")
            self.assertIn("does not generate Gerbers", report["reason"])
            self.assertFalse(zip_path(project).exists())

    def test_no_board_abstains_not_raises(self):
        # Regression (real-board benchmark, 2026-12-28): pointing
        # package mode at a board-less folder (the ULX3S plot folder)
        # raised ValueError instead of returning an abstain verdict.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "plot-output"
            folder.mkdir()
            (folder / "board-F_Cu.gtl").write_text(
                GERBER_SET["board-F_Cu.gtl"], encoding="utf-8")
            report = package_mode.build_package(folder)
            self.assertEqual(report["verdict"], "abstain")
            self.assertIn("no .kicad_pcb board found", report["reason"])
            self.assertFalse(report["zip"]["written"])
            self.assertTrue(
                (folder / "fabready-out" / "package_report.json").exists())
            package_mode.render_text(report)  # must not raise

    def test_conflicting_layer_files_abstain(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board())
            stale = project / "old-plot"
            stale.mkdir()
            (stale / "board-F_Cu.gtl").write_text(
                "%FSLAX46Y46*%\nG04 STALE F_Cu*\nM02*\n", encoding="utf-8")
            report = package_mode.build_package(project)
            self.assertEqual(report["verdict"], "abstain")
            self.assertIn("F.Cu", report["reason"])
            self.assertIn("old-plot", report["reason"])
            self.assertFalse(zip_path(project).exists())


class PackageCliTest(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "fabready", *args],
                              cwd=ROOT, capture_output=True, text=True,
                              timeout=60)

    def test_package_cli_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board())
            proc = self.run_cli("package", str(project))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("READY", proc.stdout)
            self.assertTrue(zip_path(project).exists())

    def test_package_cli_no_gerbers_exit_0_abstain(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, closed_board(), gerbers=None)
            proc = self.run_cli("package", str(project))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("ABSTAIN", proc.stdout)

    def test_package_cli_missing_project_exit_3(self):
        proc = self.run_cli("package", "/nonexistent/proj")
        self.assertEqual(proc.returncode, 3)
        self.assertIn("usage error", proc.stderr)


if __name__ == "__main__":
    unittest.main()
