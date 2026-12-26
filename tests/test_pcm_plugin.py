"""PCM plugin: runner glue, report formatting, metadata, zip builder.

Everything here runs headless — the plugin's KiCad/wx code is isolated
in pcm_plugin/package/plugins/__init__.py, which these tests never
import. The runner tests run the REAL fabready engine as a subprocess
(the same way the plugin does inside KiCad), against fixture boards.
"""

import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parent.parent
PCM = ROOT / "pcm_plugin"
PKG = PCM / "package"
sys.path.insert(0, str(ROOT))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


runner = _load("fabready_plugin_runner",
               PKG / "plugins" / "fabready_plugin" / "runner.py")
build_pcm = _load("fabready_build_pcm", PCM / "build_pcm.py")


def gr_line(x1, y1, x2, y2, layer="Edge.Cuts"):
    return (f'\t(gr_line (start {x1:g} {y1:g}) (end {x2:g} {y2:g}) '
            f'(stroke (width 0.1) (type default)) (layer "{layer}") '
            f'(uuid "00000000-0000-4000-8000-000000000000"))')


def board(*items):
    return ("(kicad_pcb\n\t(version 20240108)\n\t(generator \"pcbnew\")\n"
            + "\n".join(items) + "\n)\n")


def gap_board(gap=0.2):
    return board(
        gr_line(0, 0, 25, 0), gr_line(25 + gap, 0, 50, 0),
        gr_line(50, 0, 50, 30), gr_line(50, 30, 0, 30),
        gr_line(0, 30, 0, 0))


def make_project(tmp, board_text, bom=True):
    project = Path(tmp) / "proj"
    project.mkdir()
    (project / "board.kicad_pcb").write_text(board_text, encoding="utf-8")
    if bom:
        (project / "bom.csv").write_text(
            "Ref,Value,Footprint,MPN\nR1,10k,R_0603,\n", encoding="utf-8")
    return project


def child_env():
    """Env for the runner's subprocess: repo importable, engine found."""
    env = {"PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get(
        "PYTHONPATH", "")}
    src = os.environ.get("FABREADY_PREFLIGHT_SRC")
    if not src:
        default = (Path.home() / "workspace" / "agentic-spikes"
                   / "kicad-preflight-src")
        if default.is_dir():
            env["FABREADY_PREFLIGHT_SRC"] = str(default)
    return env


class MetadataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta = json.loads((PKG / "metadata.json").read_text(
            encoding="utf-8"))

    def test_required_fields(self):
        for field in ("$schema", "name", "identifier", "description",
                      "description_full", "author", "license",
                      "resources", "type", "versions"):
            self.assertIn(field, self.meta)
        self.assertEqual(self.meta["type"], "plugin")
        self.assertEqual(self.meta["license"], "MIT")
        self.assertEqual(self.meta["author"]["name"], "RakTikoo")

    def test_identifier_format(self):
        ident = self.meta["identifier"]
        self.assertEqual(ident, "com.github.RakTikoo.fabready")
        # PCM identifiers: reverse-domain, dot-separated labels.
        self.assertRegex(ident, r"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")

    def test_version_matches_package(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        version = re.search(r'^version = "([^"]+)"', pyproject, re.M)
        entry = self.meta["versions"][0]
        self.assertEqual(entry["version"], version.group(1))
        self.assertEqual(entry["version"], "0.2.1")
        self.assertIn("kicad_version", entry)
        self.assertIn("status", entry)

    def test_no_download_keys_in_archive_metadata(self):
        # A file cannot carry its own hash: download_* belongs only in
        # the submission copy build_pcm.py emits outside the zip.
        for key in self.meta["versions"][0]:
            self.assertFalse(key.startswith("download_"), key)


class NotInstalledTest(unittest.TestCase):
    def test_not_installed_message_is_plain(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, gap_board())
            result = runner.run_on_board(
                project / "board.kicad_pcb",
                candidates=["/nonexistent/fabready-python"])
        self.assertEqual(result["status"], "not_installed")
        self.assertIn("pip install fabready", result["text"])
        self.assertIsNone(result["report"])

    def test_missing_board_is_a_plain_error(self):
        result = runner.run_on_board("/nonexistent/board.kicad_pcb",
                                     candidates=[sys.executable])
        self.assertEqual(result["status"], "error")
        self.assertIn("not found", result["text"])


class RunnerPipelineTest(unittest.TestCase):
    def run_plugin(self, board_text):
        tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(tmp))
        project = make_project(tmp, board_text)
        original = (project / "board.kicad_pcb").read_bytes()
        with mock.patch.dict(os.environ, child_env()):
            result = runner.run_on_board(
                project / "board.kicad_pcb", candidates=[sys.executable])
        return project, original, result

    def test_applies_provable_fix_to_package_copy_only(self):
        project, original, result = self.run_plugin(gap_board())
        self.assertEqual(result["status"], "ok", result["text"])
        report = result["report"]
        self.assertEqual(len(report["applied"]), 1)
        self.assertIn("FIX-2", report["applied"][0]["fix"])
        self.assertTrue(report["applied"][0]["evidence"]["verified"])
        self.assertEqual(len(report["report_only"]), 1)  # FIX-5 scrub
        packaged = (project / "fabready-out" / "package"
                    / "board.kicad_pcb").read_bytes()
        self.assertNotEqual(packaged, original)
        self.assertTrue((project / "fabready-out" / "package"
                         / "cpl-board.csv").exists())
        # The project board on disk is byte-identical: never in place.
        self.assertEqual((project / "board.kicad_pcb").read_bytes(),
                         original)

    def test_dialog_text_carries_evidence_abstains_and_scope(self):
        _, _, result = self.run_plugin(gap_board())
        self.assertIn("APPLIED", result["text"])
        self.assertIn("Claim scope:", result["text"])
        self.assertIn("never orders", result["text"])
        self.assertIn("last saved", result["text"])
        self.assertIn("NOT edited", result["text"])

    def test_abstain_is_shown_with_reason(self):
        project, original, result = self.run_plugin(gap_board(gap=5.0))
        self.assertEqual(result["status"], "ok", result["text"])
        self.assertEqual(result["report"]["applied"], [])
        self.assertEqual(len(result["report"]["abstained"]), 1)
        self.assertIn("ABSTAINED", result["text"])
        packaged = (project / "fabready-out" / "package"
                    / "board.kicad_pcb").read_bytes()
        self.assertEqual(packaged, original)  # abstain = untouched copy


class ZipBuilderTest(unittest.TestCase):
    def build(self, tmp, name):
        dist = Path(tmp) / name
        build_pcm.main(["--dist", str(dist)])
        return dist / "com.github.RakTikoo.fabready-0.2.1.zip"

    def test_zip_contents_and_submission_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            zip_path = self.build(tmp, "d1")
            with zipfile.ZipFile(zip_path) as zf:
                names = set(zf.namelist())
                in_meta = json.loads(zf.read("metadata.json"))
            for expected in (
                    "metadata.json", "plugins/__init__.py",
                    "plugins/icon.png",
                    "plugins/fabready_plugin/__init__.py",
                    "plugins/fabready_plugin/runner.py",
                    "resources/icon.png"):
                self.assertIn(expected, names)
            self.assertFalse(any("__pycache__" in n for n in names))
            for key in in_meta["versions"][0]:
                self.assertFalse(key.startswith("download_"), key)
            submission = json.loads(
                (Path(tmp) / "d1" / "metadata-submission.json")
                .read_text(encoding="utf-8"))
            entry = submission["versions"][0]
            blob = zip_path.read_bytes()
            self.assertEqual(entry["download_sha256"],
                             hashlib.sha256(blob).hexdigest())
            self.assertEqual(entry["download_size"], len(blob))
            self.assertTrue(entry["download_url"].endswith(
                "/v0.2.1/com.github.RakTikoo.fabready-0.2.1.zip"))
            self.assertGreater(entry["install_size"], 0)

    def test_zip_is_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = self.build(tmp, "d1").read_bytes()
            second = self.build(tmp, "d2").read_bytes()
            self.assertEqual(hashlib.sha256(first).hexdigest(),
                             hashlib.sha256(second).hexdigest())


if __name__ == "__main__":
    unittest.main()
