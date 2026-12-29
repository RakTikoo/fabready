import csv
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fabready.fixes import cpl_fix

FIXTURES = Path(__file__).parent / "fixtures"
PREFLIGHT_SAMPLES = (Path.home() / "workspace" / "agentic-spikes" /
                     "kicad-preflight-src" / "samples")


def parse_cpl(text):
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["Designator", "Mid X", "Mid Y", "Layer", "Rotation"], rows[0]
    return {r[0]: r for r in rows[1:]}


def _footprint_block(ref, rotation_text, uuid_suffix):
    return (
        "\t(footprint \"Resistor_SMD:R_0805_2012Metric\"\n"
        "\t\t(layer \"F.Cu\")\n"
        f"\t\t(uuid \"b000000{uuid_suffix}-0000-4000-8000-000000000001\")\n"
        f"\t\t(at 10 10 {rotation_text})\n"
        f"\t\t(property \"Reference\" \"{ref}\" (at 0 -2.2 0) "
        "(layer \"F.SilkS\"))\n"
        "\t\t(property \"Value\" \"330R\" (at 0 2.2 0) (layer \"F.Fab\"))\n"
        "\t\t(attr smd)\n"
        "\t\t(pad \"1\" smd rect (at -0.95 0) (size 1.1 1.3) "
        "(layers \"F.Cu\") (net 0 \"\"))\n"
        "\t\t(pad \"2\" smd rect (at 0.95 0) (size 1.1 1.3) "
        "(layers \"F.Cu\") (net 0 \"\"))\n\t)\n")


def _board_with(*footprint_blocks):
    return (
        "(kicad_pcb\n\t(version 20240108)\n\t(generator \"pcbnew\")\n"
        "\t(layers\n\t\t(0 \"F.Cu\" signal)\n\t\t(31 \"B.Cu\" signal)\n\t)\n"
        "\t(net 0 \"\")\n" + "".join(footprint_blocks) + ")\n")


def _one_footprint_board(ref, rotation_text, uuid_suffix):
    return _board_with(_footprint_block(ref, rotation_text, uuid_suffix))


class AdversarialCplTest(unittest.TestCase):
    def test_rotation_not_rounded_to_360(self):
        # Adversarial review Minor-1: a stored 359.999999 must be
        # emitted as 359.999999, not rounded to "360" by %g formatting.
        cpl, _ = cpl_fix.generate_cpl(
            _one_footprint_board("R1", "359.999999", "1"), offsets={})
        rows = parse_cpl(cpl)
        self.assertEqual(rows["R1"][4], "359.999999")

    def test_duplicate_designators_flagged(self):
        # Adversarial review Minor-2: duplicate refs must be flagged
        # in coverage (TOP5_FIXES FIX-4 verify step), not passed
        # through silently.
        board = _board_with(_footprint_block("R1", "0", "1"),
                            _footprint_block("R1", "0", "2"))
        _, coverage = cpl_fix.generate_cpl(board, offsets={})
        self.assertEqual(coverage["duplicate_refs"], ["R1"])
        self.assertIn("DUPLICATE R1", cpl_fix.render_coverage_text(coverage))


def _footprint_block_at(ref, x, y, uuid_suffix):
    return (
        "\t(footprint \"Resistor_SMD:R_0805_2012Metric\"\n"
        "\t\t(layer \"F.Cu\")\n"
        f"\t\t(uuid \"c000000{uuid_suffix}-0000-4000-8000-000000000001\")\n"
        f"\t\t(at {x} {y})\n"
        f"\t\t(property \"Reference\" \"{ref}\" (at 0 -2.2 0) "
        "(layer \"F.SilkS\"))\n"
        "\t\t(property \"Value\" \"330R\" (at 0 2.2 0) (layer \"F.Fab\"))\n"
        "\t\t(attr smd)\n"
        "\t\t(pad \"1\" smd rect (at -0.95 0) (size 1.1 1.3) "
        "(layers \"F.Cu\") (net 0 \"\"))\n"
        "\t\t(pad \"2\" smd rect (at 0.95 0) (size 1.1 1.3) "
        "(layers \"F.Cu\") (net 0 \"\"))\n\t)\n")


class MidYConventionTest(unittest.TestCase):
    """Regression for the real-board benchmark's Finding 1 (2026-12-28):
    the CPL Mid Y must be the stored board Y NEGATED — the KiCad
    position-file convention JLCPCB expects. The synthetic corpus
    originally expected the stored Y unchanged, encoding the same
    pass-through assumption as the code, so the defect shipped
    invisible until a real board's own .pos files were compared."""

    def test_esp_rust_board_c1_row(self):
        # Ground truth: esp-rust-board stores C1 at (151.4348, 90.6272)
        # and its shipped placement/esp-rust-board-top-pos.csv carries
        # PosX 151.434800, PosY -90.627200 for the same part.
        cpl, coverage = cpl_fix.generate_cpl(
            _board_with(_footprint_block_at("C1", "151.4348", "90.6272",
                                            "1")),
            offsets={})
        rows = parse_cpl(cpl)
        self.assertEqual(rows["C1"][1], "151.4348")   # Mid X unchanged
        self.assertEqual(rows["C1"][2], "-90.6272")   # Mid Y negated
        cov = [r for r in coverage["rows"] if r["ref"] == "C1"][0]
        self.assertEqual(cov["mid_y"], -90.6272)

    def test_negative_stored_y_flips_positive(self):
        cpl, _ = cpl_fix.generate_cpl(
            _board_with(_footprint_block_at("R1", "100", "-25.5", "2")),
            offsets={})
        self.assertEqual(parse_cpl(cpl)["R1"][2], "25.5000")

    def test_zero_y_is_not_negative_zero(self):
        cpl, _ = cpl_fix.generate_cpl(
            _board_with(_footprint_block_at("R1", "100", "0", "3")),
            offsets={})
        self.assertEqual(parse_cpl(cpl)["R1"][2], "0.0000")


class SyntheticBoardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cpl, cls.coverage = cpl_fix.generate_cpl_file(
            FIXTURES / "board.kicad_pcb", offsets_path=FIXTURES / "offsets.json")
        cls.rows = parse_cpl(cls.cpl)

    def test_header_and_emitted_refs(self):
        self.assertEqual(set(self.rows), {"U1", "R1", "D1", "C1"})

    def test_known_offset_applied(self):
        # U1: stored 90 + fixture offset 90 = 180
        self.assertEqual(self.rows["U1"][4], "180")
        self.assertEqual(self.coverage["with_known_offset"], 1)
        self.assertEqual(self.coverage["known_offset_pct"], 25.0)

    def test_unknown_offset_zero_and_flagged(self):
        self.assertEqual(self.rows["R1"][4], "0")  # stored 0, unchanged
        flagged = {f["ref"] for f in self.coverage["flagged_unknowns"]}
        self.assertEqual(flagged, {"R1", "D1", "C1"})

    def test_polarised_unknown_flagged_not_rotated(self):
        # D1 LED: stored rotation 180 must pass through untouched,
        # and the flag must call out polarisation explicitly.
        self.assertEqual(self.rows["D1"][4], "180")
        d1 = [f for f in self.coverage["flagged_unknowns"] if f["ref"] == "D1"][0]
        self.assertTrue(d1["polarised"])
        self.assertIn("never assumed symmetric", d1["reason"])

    def test_bottom_side_footprint(self):
        # C1 on B.Cu: Layer Bottom. Stored rotation 270 emits as 270
        # because 270 is a fixed point of the bottom mirror formula
        # ((180 - 270) % 360 == 270) — discriminating mirror cases
        # live in BottomMirrorTest. Mid X as stored; Mid Y negated
        # (KiCad position-file convention).
        self.assertEqual(self.rows["C1"][3], "Bottom")
        self.assertEqual(self.rows["C1"][4], "270")
        self.assertEqual(self.rows["C1"][1], "40.0000")
        self.assertEqual(self.rows["C1"][2], "-20.0000")
        c1 = [f for f in self.coverage["flagged_unknowns"] if f["ref"] == "C1"][0]
        self.assertTrue(c1["polarised"])  # tantalum / CP_Elec

    def test_positions_and_top_layer(self):
        # U1 stored at (10, 10): Mid X passes through, Mid Y is the
        # stored Y negated (KiCad position-file convention).
        self.assertEqual(self.rows["U1"][1:4], ["10.0000", "-10.0000", "Top"])

    def test_excluded_and_skipped_listed_not_emitted(self):
        excluded = {e["ref"]: e["reason"] for e in self.coverage["excluded"]}
        self.assertEqual(excluded.get("MH1"), "board_only")
        self.assertEqual(excluded.get("TP1"), "exclude_from_pos_files")
        skipped_refs = {s.get("ref") for s in self.coverage["skipped"]}
        self.assertIn("R9", skipped_refs)  # footprint with no (at ...)

    def test_default_empty_table_flags_everything(self):
        _, coverage = cpl_fix.generate_cpl_file(FIXTURES / "board.kicad_pcb")
        self.assertEqual(coverage["with_known_offset"], 0)
        self.assertEqual(coverage["known_offset_pct"], 0.0)
        self.assertEqual(coverage["unknown_offset"], 4)


def _footprint_block_layer(ref, layer, rotation_text, uuid_suffix):
    return (
        "\t(footprint \"Capacitor_SMD:C_0805_2012Metric\"\n"
        f"\t\t(layer \"{layer}\")\n"
        f"\t\t(uuid \"d000000{uuid_suffix}-0000-4000-8000-000000000001\")\n"
        f"\t\t(at 10 10 {rotation_text})\n"
        f"\t\t(property \"Reference\" \"{ref}\" (at 0 -2.2 0) "
        "(layer \"F.SilkS\"))\n"
        "\t\t(property \"Value\" \"100n\" (at 0 2.2 0) (layer \"F.Fab\"))\n"
        "\t\t(attr smd)\n"
        "\t\t(pad \"1\" smd rect (at -0.95 0) (size 1.1 1.3) "
        "(layers \"F.Cu\") (net 0 \"\"))\n"
        "\t\t(pad \"2\" smd rect (at 0.95 0) (size 1.1 1.3) "
        "(layers \"F.Cu\") (net 0 \"\"))\n\t)\n")


class BottomMirrorTest(unittest.TestCase):
    """Regression for Finding 5 (real-board benchmark, 2026-12-28):
    bottom-side CPL rotations follow (180 - stored + offset) % 360,
    observed on 164/164 bottom parts in each corne variant's shipped
    production CPL. Pass-through agreed only at 90/270, where the
    formulas coincide. Real-order confirmation is still outstanding;
    these tests pin the shipped-production-file evidence."""

    def test_bottom_rotation_mirrored(self):
        cpl, _ = cpl_fix.generate_cpl(
            _board_with(_footprint_block_layer("C1", "B.Cu", "30", "1")),
            offsets={})
        self.assertEqual(parse_cpl(cpl)["C1"][4], "150")

    def test_corne_production_pairs(self):
        # Ground truth from corne-cherry's shipped production CPL
        # (jlcpcb/production_files/CPL-corne-cherry.csv): C2 is stored
        # at 0 and submitted at 180; C1 is stored at 180 and submitted
        # at 0. Both are C_0402 parts on the bottom side.
        for ref, stored, submitted in (("C2", "0", "180"),
                                       ("C1", "180", "0")):
            cpl, _ = cpl_fix.generate_cpl(
                _board_with(_footprint_block_layer(ref, "B.Cu", stored,
                                                   "2")),
                offsets={})
            self.assertEqual(parse_cpl(cpl)[ref][4], submitted)

    def test_mirror_applies_before_known_offset(self):
        # (180 - 30 + 10) % 360 = 160 on the bottom; the top side with
        # the same stored rotation and offset is 30 + 10 = 40.
        offsets = {"Capacitor_SMD:C_0805_2012Metric": 10.0}
        cpl, _ = cpl_fix.generate_cpl(
            _board_with(_footprint_block_layer("C1", "B.Cu", "30", "3")),
            offsets=offsets)
        self.assertEqual(parse_cpl(cpl)["C1"][4], "160")
        cpl, _ = cpl_fix.generate_cpl(
            _board_with(_footprint_block_layer("C1", "F.Cu", "30", "4")),
            offsets=offsets)
        self.assertEqual(parse_cpl(cpl)["C1"][4], "40")

    def test_polarised_bottom_unknown_offset_still_mirrored(self):
        # The mirror is the base transform, not an offset: a polarised
        # bottom part with no table entry gets the mirrored base
        # rotation, offset 0, and the polarised flag.
        block = _footprint_block_layer("D1", "B.Cu", "180", "5").replace(
            "Capacitor_SMD:C_0805_2012Metric", "Diode_SMD:D_SOD-123")
        cpl, coverage = cpl_fix.generate_cpl(_board_with(block),
                                             offsets={})
        self.assertEqual(parse_cpl(cpl)["D1"][4], "0")
        d1 = [r for r in coverage["rows"] if r["ref"] == "D1"][0]
        self.assertEqual(d1["offset_applied"], 0.0)
        self.assertTrue(d1["bottom_mirror_applied"])
        flag = [f for f in coverage["flagged_unknowns"]
                if f["ref"] == "D1"][0]
        self.assertTrue(flag["polarised"])


def _module_block(ref, layer, at_text, extra=""):
    return (
        "\t(module Lily58-footprint:Test (layer " + layer + ")\n"
        "\t\t(tedit 5C04A346) (tstamp 5B8BE8A5)\n"
        f"\t\t(at {at_text})\n"
        f"\t\t(fp_text reference {ref} (at 0 1) (layer F.SilkS) hide\n"
        "\t\t\t(effects (font (size 1 1) (thickness 0.15)))\n\t\t)\n"
        "\t\t(fp_text value 100n (at 0 -1) (layer F.Fab) hide\n"
        "\t\t\t(effects (font (size 1 1) (thickness 0.15)))\n\t\t)\n"
        + extra +
        "\t\t(pad 1 smd rect (at -0.9 0) (size 1.1 1.3) "
        "(layers F.Cu F.Paste F.Mask))\n"
        "\t\t(pad 2 smd rect (at 0.9 0) (size 1.1 1.3) "
        "(layers F.Cu F.Paste F.Mask))\n\t)\n")


def _kicad5_board(*module_blocks):
    return ("(kicad_pcb (version 4) (host pcbnew 5.1.9)\n"
            "\t(page A4)\n"
            "\t(layers\n\t\t(0 F.Cu signal)\n\t\t(31 B.Cu signal)\n\t)\n"
            "\t(net 0 \"\")\n" + "".join(module_blocks) + ")\n")


class KiCad5ModuleTest(unittest.TestCase):
    """Regression for Finding 4 (real-board benchmark, 2026-12-28):
    KiCad 5 boards store footprints as (module ...) and produced a
    silently empty CPL — 679 footprints across 7 real boards. The
    module shape below follows lily58-pro's real file (fp_text
    reference/value, (layer ...), (at ...), (attr ...))."""

    @classmethod
    def setUpClass(cls):
        board = _kicad5_board(
            _module_block("R1", "F.Cu", "10 10 90", "\t\t(attr smd)\n"),
            _module_block("C1", "B.Cu", "20 20 0", "\t\t(attr smd)\n"),
            _module_block("TP1", "F.Cu", "30 30",
                          "\t\t(attr virtual)\n"),
            _module_block("REF**", "F.Cu", "40 40", "\t\t(attr smd)\n"),
            _module_block("G***", "B.Cu", "50 50 180", ""),
        )
        cls.cpl, cls.coverage = cpl_fix.generate_cpl(board, offsets={})
        cls.rows = parse_cpl(cls.cpl)

    def test_modules_emitted(self):
        self.assertEqual(set(self.rows), {"R1", "C1", "G***"})

    def test_module_bottom_rotation_mirrored(self):
        # C1 stored 0 on B.Cu -> (180 - 0) % 360 = 180.
        self.assertEqual(self.rows["C1"][3], "Bottom")
        self.assertEqual(self.rows["C1"][4], "180")

    def test_virtual_module_excluded(self):
        excluded = {e["ref"]: e["reason"] for e in self.coverage["excluded"]}
        self.assertIn("virtual", excluded.get("TP1", ""))

    def test_placeholder_module_skipped_unannotated(self):
        skipped = {s.get("ref"): s["reason"]
                   for s in self.coverage["skipped"]}
        self.assertIn("unannotated", skipped.get("REF**", ""))

    def test_every_module_accounted(self):
        cov = self.coverage
        self.assertEqual(cov["footprints_found"], 5)
        self.assertEqual(cov["footprints_emitted"]
                         + len(cov["excluded"]) + len(cov["skipped"]), 5)
        self.assertEqual(cov["warnings"], [])


class PlaceholderRefTest(unittest.TestCase):
    """Regression for Finding 6: REF** placeholders (sofle-pico
    carries three) were emitted into the CPL under the literal
    placeholder designator. board_only placeholders stay excluded;
    the G*** graphics designator is emitted (KiCad's own position
    files carry it)."""

    def test_ref_placeholder_skipped_not_emitted(self):
        board = _board_with(
            _footprint_block("REF**", "0", "1"),
            _footprint_block("R1", "0", "2"))
        cpl, coverage = cpl_fix.generate_cpl(board, offsets={})
        self.assertEqual(set(parse_cpl(cpl)), {"R1"})
        skipped = {s.get("ref"): s["reason"]
                   for s in coverage["skipped"]}
        self.assertIn("unannotated", skipped.get("REF**", ""))

    def test_board_only_placeholder_stays_excluded(self):
        block = _footprint_block("REF**", "0", "3").replace(
            "(attr smd)", "(attr board_only)")
        _, coverage = cpl_fix.generate_cpl(_board_with(block), offsets={})
        self.assertEqual([e["ref"] for e in coverage["excluded"]],
                         ["REF**"])
        self.assertEqual(coverage["skipped"], [])

    def test_graphics_designator_emitted(self):
        cpl, _ = cpl_fix.generate_cpl(
            _board_with(_footprint_block_layer("G***", "B.Cu", "180",
                                               "4")),
            offsets={})
        self.assertIn("G***", parse_cpl(cpl))


class EmptyCplWarningTest(unittest.TestCase):
    """An empty CPL must never pass silently (Finding 4's second
    half): the coverage report says why, in plain words."""

    def test_no_footprints_at_all_warns(self):
        _, coverage = cpl_fix.generate_cpl(_board_with(), offsets={})
        self.assertEqual(coverage["footprints_emitted"], 0)
        self.assertEqual(coverage["footprints_found"], 0)
        self.assertTrue(any("no footprints were found" in w
                            for w in coverage["warnings"]))
        self.assertIn("WARNING", cpl_fix.render_coverage_text(coverage))

    def test_all_excluded_warns(self):
        block = _footprint_block("MH1", "0", "5").replace(
            "(attr smd)", "(attr board_only)")
        _, coverage = cpl_fix.generate_cpl(_board_with(block),
                                           offsets={})
        self.assertEqual(coverage["footprints_emitted"], 0)
        self.assertEqual(coverage["footprints_found"], 1)
        self.assertTrue(any("none could be emitted" in w
                            for w in coverage["warnings"]))

    def test_nonempty_cpl_has_no_warnings(self):
        _, coverage = cpl_fix.generate_cpl(
            _one_footprint_board("R1", "0", "6"), offsets={})
        self.assertEqual(coverage["warnings"], [])


@unittest.skipUnless(PREFLIGHT_SAMPLES.exists(), "Preflight samples not present")
class PreflightSampleBoardTest(unittest.TestCase):
    def test_good_sample_board_cpl(self):
        cpl, coverage = cpl_fix.generate_cpl_file(
            PREFLIGHT_SAMPLES / "good" / "led-board.kicad_pcb")
        rows = parse_cpl(cpl)
        self.assertEqual(set(rows), {"J1", "R1", "D1", "D2", "SW1"})
        self.assertTrue(all(r[3] == "Top" for r in rows.values()))
        # J1 stored at (20, 30): Mid Y is the stored Y negated.
        self.assertEqual(rows["J1"][1:3], ["20.0000", "-30.0000"])
        # bundled offset table is empty: everything flagged, nothing rotated
        self.assertEqual(coverage["known_offset_pct"], 0.0)
        self.assertEqual(coverage["unknown_offset"], 5)


if __name__ == "__main__":
    unittest.main()
