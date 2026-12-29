import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fabready import quotes

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parent.parent


def _read(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def _report(boards=1):
    parsed = [quotes.parse_quote_text(_read(name), name)
              for name in ("quote_lcsc.csv", "quote_digikey.csv",
                           "quote_mouser.csv")]
    return quotes.compare_quotes(_read("bom_quotes.csv"), parsed,
                                 boards=boards, bom_source="bom_quotes.csv")


def _row(report, refs_first):
    for brow in report["lines"]:
        if brow["refs"] and brow["refs"][0] == refs_first:
            return brow
    raise AssertionError(f"no BOM row starting {refs_first}")


def _codes(brow, supplier=None):
    return [i["code"] for i in brow["issues"]
            if supplier is None or i["supplier"] == supplier]


class FormatDetectionTest(unittest.TestCase):
    def test_three_documented_formats_detected(self):
        for name, supplier in (("quote_lcsc.csv", "lcsc"),
                               ("quote_digikey.csv", "digikey"),
                               ("quote_mouser.csv", "mouser")):
            parsed = quotes.parse_quote_text(_read(name), name)
            self.assertEqual(parsed["supplier"], supplier)
            self.assertTrue(parsed["lines"])

    def test_lcsc_order_export_spelling(self):
        # QUOTES_SPEC §3.1: the order export spells the price headers
        # Unit Price($) / Order Price($) and the customer column
        # Customer NO. — same format to the parser.
        text = ("LCSC Part Number,Manufacture Part Number,Manufacturer,"
                "Customer NO.,Package,Description,RoHS,Order Qty.,"
                "Min\\Mult Order Qty.,Unit Price($),Order Price($)\n"
                "C25804,0402WGF1002TCE,UNI-ROYAL,C25804,0402,Resistor,"
                "yes,2,100,0.0017,0.0034\n")
        parsed = quotes.parse_quote_text(text, "order.csv")
        self.assertEqual(parsed["supplier"], "lcsc")
        self.assertEqual(parsed["currency"], "USD")
        line = parsed["lines"][0]
        self.assertEqual(line["unit_price"], "0.0017")
        self.assertEqual(line["qty_quoted"], 2)

    def test_digikey_order_export_part_number_spelling(self):
        text = ("DigiKey Part #,Manufacturer Part Number,Description,"
                "Customer Reference,Quantity,Available,Backorder,"
                "Unit Price,Extended Price\n"
                "311-10.0KJRCT-ND,RC0402FR-0710KL,RES,R1,2,5000,0,"
                "0.0021,0.0042\n")
        parsed = quotes.parse_quote_text(text, "order.csv")
        self.assertEqual(parsed["supplier"], "digikey")
        self.assertEqual(parsed["lines"][0]["supplier_pn"],
                         "311-10.0KJRCT-ND")
        self.assertEqual(parsed["lines"][0]["stock"], 5000)

    def test_mouser_variant_spellings(self):
        text = ("Mouser No,Mfr. No,Manufacturer,Customer Part Number,"
                "Description,Quantity,Unit Price (USD),"
                "Ext. Price (USD)\n"
                "603-RC0402FR-0710KL,RC0402FR-0710KL,YAGEO,R1,RES,"
                "2,0.0019,0.0038\n")
        parsed = quotes.parse_quote_text(text, "cart.csv")
        self.assertEqual(parsed["supplier"], "mouser")
        self.assertEqual(parsed["currency"], "USD")
        self.assertEqual(parsed["lines"][0]["mpn"], "RC0402FR-0710KL")

    def test_unknown_format_is_usage_error(self):
        with self.assertRaises(ValueError):
            quotes.parse_quote_text("Foo,Bar\n1,2\n", "mystery.csv")

    def test_non_csv_bytes_are_usage_error_with_remedy(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cart.xls"
            path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 32)
            with self.assertRaises(ValueError) as ctx:
                quotes.parse_quote_file(path)
            self.assertIn("save it as CSV", str(ctx.exception))

    def test_fields_a_format_does_not_carry_are_null(self):
        # §3.4: LCSC/Mouser exports carry no stock or lead time; the
        # DigiKey export carries no lead time. Null, never inferred.
        report = _report()
        r = _row(report, "R1")
        self.assertIsNone(r["offers"]["lcsc"]["stock"])
        self.assertIn("stock", r["offers"]["lcsc"]["not_in_file"])
        self.assertIn("lead_time", r["offers"]["mouser"]["not_in_file"])
        self.assertIn("lead_time", r["offers"]["digikey"]["not_in_file"])
        self.assertEqual(r["offers"]["digikey"]["stock"], 5000)


class MatchingTest(unittest.TestCase):
    def test_match_routes(self):
        report = _report()
        r = _row(report, "R1")
        self.assertEqual(r["offers"]["lcsc"]["matched_by"], "lcsc")
        self.assertEqual(r["offers"]["digikey"]["matched_by"], "mpn")
        d = _row(report, "D1")
        self.assertEqual(d["offers"]["digikey"]["matched_by"], "designator")

    def test_substitution_flagged_and_excluded(self):
        report = _report()
        d = _row(report, "D1")
        self.assertIn("SUBSTITUTED_PART", _codes(d, "digikey"))
        self.assertNotIn("digikey", d["cheapest"])
        # excluded from digikey's priced total: 3 lines counted, not 4
        self.assertEqual(report["totals"]["digikey"]["lines_counted"], 3)
        self.assertEqual(report["summary"]["substituted"], 1)

    def test_lcsc_anchored_mpn_difference_is_informational(self):
        # QUOTES_SPEC §4 amendment: the LCSC number matches, so the
        # quoted part IS the asked part; the BOM's MPN field naming a
        # different manufacturer's number is flagged as information
        # and the offer still counts.
        report = _report()
        r = _row(report, "R1")
        self.assertIn("MPN_DIFFERS_FROM_BOM", _codes(r, "lcsc"))
        self.assertNotIn("SUBSTITUTED_PART", _codes(r, "lcsc"))
        self.assertIn("lcsc", r["cheapest"])

    def test_missing_lines_shown_not_quoted(self):
        report = _report()
        u1 = _row(report, "U1")
        self.assertNotIn("lcsc", u1["offers"])
        self.assertNotIn("digikey", u1["offers"])
        self.assertNotIn("mouser", _row(report, "R3")["offers"])
        self.assertEqual(report["summary"]["not_quoted_cells"], 3)

    def test_unmatched_quote_line_listed(self):
        report = _report()
        self.assertEqual(len(report["unmatched_quote_lines"]), 1)
        entry = report["unmatched_quote_lines"][0]
        self.assertEqual(entry["supplier_pn"], "OSC-50-ND")
        self.assertEqual(entry["reason"], "matches no BOM row")

    def test_ambiguous_mpn_is_not_matched(self):
        bom = ("Designator,Quantity,Value,Footprint,MPN,LCSC\n"
               "R1,1,10k,R_0402,DUP-1,\n"
               "R2,1,10k,R_0603,DUP-1,\n")
        digikey = ("Index,Quantity,Part Number,Manufacturer Part "
                   "Number,Description,Customer Reference,Available,"
                   "Backorder,Unit Price,Extended Price\n"
                   "1,1,X-ND,DUP-1,RES,,10,0,0.01,0.01\n")
        mouser = ("Mouser #,Mfr. #,Manufacturer,Customer #,Description,"
                  "Order Qty.,Price (USD),Ext.: (USD)\n"
                  "603-X,OTHER,YAGEO,R1,RES,1,0.02,0.02\n")
        parsed = [quotes.parse_quote_text(digikey, "dk.csv"),
                  quotes.parse_quote_text(mouser, "mo.csv")]
        report = quotes.compare_quotes(bom, parsed)
        self.assertEqual(len(report["unmatched_quote_lines"]), 1)
        self.assertIn("ambiguous",
                      report["unmatched_quote_lines"][0]["reason"])

    def test_second_line_for_same_row_not_merged(self):
        lcsc = _read("quote_lcsc.csv") + (
            '"Resistors","C25804","0402WGF1002TCE","UNI-ROYAL","0402",'
            '"C25804","Duplicate line","yes","2","100","0.0099",'
            '"0.0198","https://www.lcsc.com/product-detail/C25804.html"\n')
        parsed = [quotes.parse_quote_text(lcsc, "lcsc.csv"),
                  quotes.parse_quote_text(_read("quote_digikey.csv"), "dk.csv")]
        report = quotes.compare_quotes(_read("bom_quotes.csv"), parsed)
        reasons = [e["reason"] for e in report["unmatched_quote_lines"]]
        self.assertTrue(any("second lcsc line" in r for r in reasons))
        r = _row(report, "R1")
        self.assertEqual(r["offers"]["lcsc"]["unit_price"], "0.0017")


class ComparisonTest(unittest.TestCase):
    def test_cheapest_markings(self):
        report = _report()
        self.assertEqual(_row(report, "R1")["cheapest"], ["lcsc"])
        self.assertEqual(_row(report, "C1")["cheapest"], ["lcsc"])
        self.assertEqual(_row(report, "U1")["cheapest"], ["mouser"])
        self.assertEqual(_row(report, "D1")["cheapest"], ["lcsc"])
        self.assertEqual(_row(report, "R3")["cheapest"], ["digikey"])
        self.assertEqual(report["summary"]["cheapest_marked"], 5)

    def test_zero_stock_offer_is_not_cheapest_eligible(self):
        # DigiKey's C-row unit price is the lowest, but its file says
        # Available 0 — the cheapest mark goes to LCSC instead.
        report = _report()
        c = _row(report, "C1")
        self.assertEqual(c["offers"]["digikey"]["stock"], 0)
        self.assertEqual(c["cheapest"], ["lcsc"])

    def test_quantity_short_flag(self):
        report = _report()
        self.assertIn("QUANTITY_SHORT", _codes(_row(report, "R1"), "digikey"))

    def test_boards_multiplier(self):
        report = _report(boards=10)
        r = _row(report, "R1")
        self.assertEqual(r["qty_needed"], 20)
        self.assertIn("QUANTITY_SHORT", _codes(r, "lcsc"))
        self.assertEqual(r["offers"]["lcsc"]["line_cost"], "0.0340")

    def test_price_inconsistent_flag(self):
        report = _report()
        self.assertIn("PRICE_INCONSISTENT", _codes(_row(report, "C1"), "lcsc"))

    def test_totals_and_like_for_like(self):
        report = _report()
        self.assertEqual(report["totals"]["lcsc"]["total"], "0.0373")
        self.assertEqual(report["totals"]["digikey"]["total"], "0.0113")
        self.assertEqual(report["totals"]["mouser"]["total"], "3.9054")
        like = report["like_for_like"]
        self.assertEqual(like["rows"], 2)  # R and C rows only
        self.assertEqual(like["per_supplier"]["lcsc"]["total"], "0.0096")

    def test_conflicting_stated_currencies_block_cheapest(self):
        lcsc_eur = ("\"Type\",\"LCSC Part Number\",\"Manufacture Part "
                    "Number\",\"Manufacturer\",\"Package\",\"Customer "
                    "#\",\"Description\",\"RoHS\",\"Order Qty.\","
                    "\"Min\\Mult Order Qty.\",\"Unit Price\","
                    "\"Order Price\",\"Product Link\"\n"
                    "\"Resistors\",\"C25804\",\"0402WGF1002TCE\","
                    "\"UNI-ROYAL\",\"0402\",\"C25804\",\"RES\",\"yes\","
                    "\"2\",\"100\",\"€0.0017\",\"€0.0034\",\"x\"\n")
        parsed = [quotes.parse_quote_text(lcsc_eur, "lcsc.csv"),
                  quotes.parse_quote_text(_read("quote_mouser.csv"), "mo.csv")]
        report = quotes.compare_quotes(_read("bom_quotes.csv"), parsed)
        r = _row(report, "R1")
        self.assertEqual(r["cheapest"], [])
        self.assertIn("different stated currencies",
                      r["cheapest_note"])

    def test_usage_errors(self):
        parsed = quotes.parse_quote_text(_read("quote_lcsc.csv"), "lcsc.csv")
        with self.assertRaises(ValueError):
            quotes.compare_quotes(_read("bom_quotes.csv"), [parsed])
        with self.assertRaises(ValueError):
            quotes.compare_quotes(_read("bom_quotes.csv"),
                                  [parsed, dict(parsed)])
        with self.assertRaises(ValueError):
            quotes.compare_quotes(_read("bom_quotes.csv"),
                                  [parsed, quotes.parse_quote_text(
                                      _read("quote_digikey.csv"), "dk.csv")],
                                  boards=0)


class EspRustEndToEndTest(unittest.TestCase):
    """End-to-end on a real BOM from the real-board corpus
    (esp-rust-board, CERN-OHL v2 Permissive; realboard/SOURCES.md)
    with hand-built quote fixtures in the suppliers' documented
    formats. The BOM's MPN column is empty throughout, so the LCSC
    lines must anchor by C-number and the DigiKey lines by customer
    reference designators — the two routes a real quote round-trip
    actually uses for this board."""

    @classmethod
    def setUpClass(cls):
        cls.report = quotes.compare_quote_files(
            FIXTURES / "esp_rust_bom.csv",
            [FIXTURES / "quote_lcsc_esp.csv",
             FIXTURES / "quote_digikey_esp.csv"])

    def test_all_27_rows_compared(self):
        self.assertEqual(self.report["summary"]["bom_rows"], 27)
        self.assertEqual(self.report["summary"]["unmatched_quote_lines"], 0)
        self.assertEqual(self.report["summary"]["substituted"], 0)

    def test_lcsc_coverage_by_c_number(self):
        totals = self.report["totals"]["lcsc"]
        self.assertEqual(totals["quoted_lines"], 25)
        for brow in self.report["lines"]:
            if "lcsc" in brow["offers"]:
                self.assertEqual(brow["offers"]["lcsc"]["matched_by"], "lcsc")
        # U2 carries no LCSC number and U3 was left out of the quote:
        # both must show as not quoted, not silently matched.
        by_ref = {b["refs"][0]: b for b in self.report["lines"] if b["refs"]}
        self.assertNotIn("lcsc", by_ref["U2"]["offers"])
        self.assertNotIn("lcsc", by_ref["U3"]["offers"])

    def test_digikey_designator_route(self):
        totals = self.report["totals"]["digikey"]
        self.assertEqual(totals["quoted_lines"], 6)
        by_ref = {b["refs"][0]: b for b in self.report["lines"] if b["refs"]}
        u2 = by_ref["U2"]
        self.assertEqual(u2["offers"]["digikey"]["matched_by"], "designator")
        self.assertEqual(u2["offers"]["digikey"]["unit_price"], "3.4200")
        self.assertEqual(u2["cheapest"], ["digikey"])
        # like-for-like: the 4 rows both suppliers quoted
        self.assertEqual(self.report["like_for_like"]["rows"], 4)


class CliTest(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "fabready", *args],
                              cwd=ROOT, capture_output=True, text=True,
                              timeout=60)

    def test_quotes_cli_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "quotes.json"
            proc = self.run_cli(
                "quotes", str(FIXTURES / "bom_quotes.csv"),
                str(FIXTURES / "quote_lcsc.csv"),
                str(FIXTURES / "quote_digikey.csv"),
                str(FIXTURES / "quote_mouser.csv"),
                "--json", str(out))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("REPORT ONLY", proc.stdout)
            self.assertIn("SUBSTITUTED_PART", proc.stdout)
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["summary"]["bom_rows"], 5)
            self.assertEqual(report["summary"]["substituted"], 1)

    def test_quotes_one_file_is_usage_error_3(self):
        proc = self.run_cli("quotes", str(FIXTURES / "bom_quotes.csv"),
                            str(FIXTURES / "quote_lcsc.csv"))
        self.assertEqual(proc.returncode, 3)
        self.assertIn("usage error", proc.stderr)

    def test_quotes_unknown_format_is_usage_error_3(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.csv"
            bad.write_text("Foo,Bar\n1,2\n", encoding="utf-8")
            proc = self.run_cli("quotes", str(FIXTURES / "bom_quotes.csv"),
                                str(bad), str(FIXTURES / "quote_lcsc.csv"))
            self.assertEqual(proc.returncode, 3)
            self.assertIn("usage error", proc.stderr)


if __name__ == "__main__":
    unittest.main()
