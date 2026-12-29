"""Supplier quote comparison — report-only (docs/QUOTES_SPEC.md).

Reads the project BOM (Preflight's parser via the bridge, plus
FIX-5's dialect re-read — the same route as bom-scrub) and two or
more supplier quote/cart files in the suppliers' own export formats
(LCSC cart/order export, DigiKey cart/myLists export, Mouser
order/cart export — layouts and sources in QUOTES_SPEC §3), and
prints one comparison: per BOM row, each supplier's part number,
price, stock and lead time **as given in their file**, the cheapest
eligible offer marked, the lines a supplier did not quote, and the
lines where a supplier quoted a different part number than the BOM
asked for (substitution — flagged, never accepted).

Files in, files out: no network call exists in this module, no price
is looked up, and a field a supplier's export does not carry (the
LCSC and Mouser exports carry no stock or lead time; the DigiKey
export carries no lead time) is reported as "not in file", never
inferred. Every derived number (line cost at the needed quantity,
totals) is computed from values in the input files and labelled
derived. Report-only: nothing is written except the caller's
optional --json report.
"""

import csv
import io
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import preflight_bridge
from .fixes import bom_scrub

FORMAT_LABELS = {
    "lcsc": "LCSC cart/order export",
    "digikey": "DigiKey cart/myLists export",
    "mouser": "Mouser order/cart export",
}

# Column maps: normalised header (Preflight's _norm_header) -> field.
# Layouts and sources: docs/QUOTES_SPEC.md §3.
_COLUMN_MAPS = {
    "lcsc": {
        "supplier_pn": {"lcscpartnumber"},
        "mpn": {"manufacturepartnumber"},
        "manufacturer": {"manufacturer"},
        "customer_ref": {"customerno", "customer"},
        "qty": {"orderqty"},
        "unit_price": {"unitprice"},
        "ext_price": {"orderprice"},
        "min_mult": {"minmultorderqty"},
    },
    "digikey": {
        "supplier_pn": {"partnumber", "digikeypart", "digikeypartnumber"},
        "mpn": {"manufacturerpartnumber"},
        "customer_ref": {"customerreference"},
        "qty": {"quantity"},
        "stock": {"available"},
        "backorder": {"backorder"},
        "unit_price": {"unitprice"},
        "ext_price": {"extendedprice"},
    },
    "mouser": {
        "supplier_pn": {"mouser", "mouserno", "mousernumber",
                        "mouserpartnumber", "mouserpartno"},
        "mpn": {"mfr", "mfrno", "mfrpartnumber",
                "manufacturerpartnumber"},
        "manufacturer": {"manufacturer"},
        "customer_ref": {"customer", "customerno", "customerpartnumber"},
        "qty": {"orderqty", "quantity"},
        "unit_price": {"priceusd", "unitpriceusd", "price", "unitprice"},
        "ext_price": {"extusd", "extpriceusd", "ext", "extendedprice"},
    },
}

# Core columns every documented layout carries (QUOTES_SPEC §3). A
# file whose headers identify a format but which lacks one of these
# has had a column renamed or dropped; reading it anyway would
# silently produce a comparison with no prices (or no quantities),
# so it is a usage error naming the missing column — never a silent
# misread (QUOTES_SPEC §9).
_REQUIRED_FIELDS = ("supplier_pn", "mpn", "qty", "unit_price",
                    "ext_price")
_FIELD_LABELS = {
    "supplier_pn": "supplier part number",
    "mpn": "manufacturer part number (MPN)",
    "qty": "quantity",
    "unit_price": "unit price",
    "ext_price": "extended price",
}

# Fields each format does NOT carry (QUOTES_SPEC §3): reported as
# "not in file" on every line from that supplier.
_NOT_CARRIED = {
    "lcsc": ["stock", "lead_time"],
    "digikey": ["lead_time"],
    "mouser": ["stock", "lead_time"],
}

_CURRENCY_BY_SYMBOL = {"$": "USD", "€": "EUR", "£": "GBP"}
_DESIGNATOR = re.compile(r"^[A-Za-z]+\d+$")
_CENT = Decimal("0.01")


def _norm_header(cell):
    return preflight_bridge.bom_module()._norm_header(cell)


def _squash(text):
    return bom_scrub._squash(text)


def _detect_supplier(norm_headers):
    """Supplier key for a normalised header row, or None."""
    headers = set(norm_headers)
    if "lcscpartnumber" in headers:
        return "lcsc"
    if "customerreference" in headers and \
            headers & _COLUMN_MAPS["digikey"]["supplier_pn"]:
        return "digikey"
    if headers & _COLUMN_MAPS["mouser"]["supplier_pn"] and \
            headers & _COLUMN_MAPS["mouser"]["mpn"]:
        return "mouser"
    return None


def _parse_money(raw):
    """(Decimal|None, currency|None) from a price cell. The raw string
    stays with the caller; an unparseable price returns None and is
    flagged by the caller, never coerced.

    Refused (None, never a guessed number): non-finite values
    (``NaN``/``Infinity`` — Decimal accepts both, and NaN then crashes
    every later comparison with InvalidOperation), negative prices,
    Python-style underscores, and comma placements that are not US
    thousands grouping — a decimal comma (``1.234,56``, ``12,34``) is
    ambiguous with grouping, so it is flagged, not silently read a
    thousand-fold wrong."""
    if raw is None:
        return None, None
    text = str(raw).strip()
    if not text:
        return None, None
    currency = None
    for symbol, code in _CURRENCY_BY_SYMBOL.items():
        if symbol in text:
            currency = code
            text = text.replace(symbol, "")
    text = text.strip()
    if "_" in text:
        return None, currency
    if "," in text:
        if "." in text:
            if text.rfind(",") > text.rfind("."):
                return None, currency  # decimal comma — ambiguous
            text = text.replace(",", "")
        elif re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+", text):
            text = text.replace(",", "")
        else:
            return None, currency  # not US thousands grouping
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None, currency
    if not value.is_finite() or value < 0:
        return None, currency
    return value, currency


def _parse_int(raw):
    if raw is None:
        return None
    text = str(raw).replace(",", "").strip()
    if not text or "_" in text:
        return None
    try:
        return int(text)
    except ValueError:
        pass
    # Spreadsheet re-saves write integral counts as "10.0"; accept the
    # integral form (a stock of "0.0" must not read as "not stated").
    # A genuinely fractional value is not a count: None.
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    if value.is_finite() and value == value.to_integral_value():
        return int(value)
    return None


def _header_currency(raw_header, field_norms, norm_headers):
    """Currency code stated in a price column's header, e.g.
    'Price (USD)' -> 'USD'; None when the header states none."""
    for raw, norm in zip(raw_header, norm_headers):
        if norm in field_norms:
            match = re.search(r"\(([A-Z]{3})\)", raw or "")
            if match:
                return match.group(1)
            if (raw or "").strip().endswith("($)"):
                return "USD"
    return None


def parse_quote_text(text, source):
    """Parse one supplier quote/cart export. Returns a quote dict:
    supplier, format label, source, currency, lines. Raises ValueError
    (a usage error at the CLI) when the headers match none of the
    three documented formats."""
    try:
        raw_rows = [r for r in csv.reader(io.StringIO(text))
                    if any((c or "").strip() for c in r)]
    except csv.Error as exc:
        raise ValueError(f"{source}: not readable as CSV ({exc})")
    if not raw_rows:
        raise ValueError(f"{source}: empty file — expected a supplier "
                         "quote/cart CSV export")
    raw_header = raw_rows[0]
    norm_headers = [_norm_header(c) for c in raw_header]
    supplier = _detect_supplier(norm_headers)
    if supplier is None:
        raise ValueError(
            f"{source}: headers match none of the documented quote "
            "formats (LCSC cart/order export, DigiKey cart/myLists "
            "export, Mouser order/cart export — docs/QUOTES_SPEC.md §3)")
    colmap = _COLUMN_MAPS[supplier]
    index = {}
    for field_name, norms in colmap.items():
        for i, norm in enumerate(norm_headers):
            if norm in norms and field_name not in index:
                index[field_name] = i
    missing = [f for f in _REQUIRED_FIELDS if f not in index]
    if missing:
        raise ValueError(
            f"{source}: headers match the {FORMAT_LABELS[supplier]}, "
            "but the file has no "
            + ", ".join(_FIELD_LABELS[f] for f in missing)
            + " column — a renamed or dropped column would be read "
            "silently wrong, so this is refused "
            "(docs/QUOTES_SPEC.md §3)")
    currency = _header_currency(raw_header, colmap["unit_price"],
                                 norm_headers)

    def cell(row, field_name):
        i = index.get(field_name)
        if i is None or i >= len(row):
            return ""
        return (row[i] or "").strip()

    lines = []
    for offset, row in enumerate(raw_rows[1:]):
        unit_price, cell_currency = _parse_money(cell(row, "unit_price"))
        ext_price, _ = _parse_money(cell(row, "ext_price"))
        if cell_currency and not currency:
            currency = cell_currency
        lines.append({
            "line_no": offset + 2,
            "supplier_pn": cell(row, "supplier_pn"),
            "mpn": cell(row, "mpn"),
            "manufacturer": cell(row, "manufacturer"),
            "customer_ref": cell(row, "customer_ref"),
            "qty_quoted": _parse_int(cell(row, "qty")),
            "unit_price_raw": cell(row, "unit_price"),
            "unit_price": str(unit_price) if unit_price is not None else None,
            "ext_price_raw": cell(row, "ext_price"),
            "ext_price": str(ext_price) if ext_price is not None else None,
            "stock": _parse_int(cell(row, "stock")),
            "backorder": _parse_int(cell(row, "backorder")),
            "min_mult": _parse_int(cell(row, "min_mult")),
            "lead_time": None,
        })
    return {"supplier": supplier, "format": FORMAT_LABELS[supplier],
            "source": source, "currency": currency, "lines": lines}


def parse_quote_file(path):
    """Read + parse a quote file from disk. Bytes that are not UTF-8
    CSV text (a supplier's .xls download, say) are a usage error with
    the remedy stated, not a traceback."""
    path = Path(path)
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(
            f"{path}: not CSV text — if this is a supplier's .xls "
            "download, save it as CSV and re-run")
    return parse_quote_text(text, str(path))


def _designator_tokens(customer_ref):
    tokens = []
    for token in re.split(r"[,\s;]+", customer_ref or ""):
        token = token.strip().upper()
        if _DESIGNATOR.match(token):
            tokens.append(token)
    return tokens


def _match_line(line, supplier, by_lcsc, by_mpn, by_ref):
    """(bom_row_index|None, matched_by|None, ambiguous_candidates).

    Routes in QUOTES_SPEC §4 precedence: LCSC number, MPN, customer
    reference designators. A route that ties the line to 2+ BOM rows
    does not match; the next route is tried, and the ambiguity is
    reported if no route matches."""
    ambiguous = []
    if supplier == "lcsc" and line["supplier_pn"]:
        hits = by_lcsc.get(_squash(line["supplier_pn"]), [])
        if len(hits) == 1:
            return hits[0], "lcsc", ambiguous
        if len(hits) > 1:
            ambiguous = list(hits)
    if line["mpn"]:
        hits = by_mpn.get(_squash(line["mpn"]), [])
        if len(hits) == 1:
            return hits[0], "mpn", ambiguous
        if len(hits) > 1:
            ambiguous = list(hits)
    tokens = _designator_tokens(line["customer_ref"])
    if tokens:
        rows = sorted({idx for t in tokens for idx in by_ref.get(t, [])})
        if len(rows) == 1:
            return rows[0], "designator", ambiguous
        if len(rows) > 1:
            ambiguous = rows
    return None, None, ambiguous


def compare_quotes(bom_text, quotes, boards=1, bom_source="BOM"):
    """Build the comparison report. ``quotes`` is a list of quote
    dicts from parse_quote_text/parse_quote_file (2+, all different
    suppliers). Raises ValueError on usage errors."""
    if boards < 1:
        raise ValueError("--boards must be at least 1")
    if len(quotes) < 2:
        raise ValueError("quotes needs at least two supplier quote files")
    seen = set()
    for quote in quotes:
        if quote["supplier"] in seen:
            raise ValueError(
                f"two quote files from {quote['supplier']} "
                f"({quote['source']} and another) — which one is "
                "authoritative is a human decision, not a guess")
        seen.add(quote["supplier"])

    bom = preflight_bridge.bom_module()
    placeholders = preflight_bridge.placeholder_mpns()
    rows = bom.parse_bom(bom_text)
    bom_scrub._dialect_reread(bom_text, rows)

    placeholder_keys = {_squash(p) for p in placeholders}
    by_lcsc, by_mpn, by_ref = {}, {}, {}
    bom_rows = []
    for idx, row in enumerate(rows):
        if row.lcsc:
            by_lcsc.setdefault(_squash(row.lcsc), []).append(idx)
        if row.mpn and _squash(row.mpn) not in placeholder_keys:
            by_mpn.setdefault(_squash(row.mpn), []).append(idx)
        for ref in row.refs:
            by_ref.setdefault(ref.upper(), []).append(idx)
        qty_per = row.qty if row.qty is not None else (
            len(row.refs) or None)
        bom_rows.append({
            "line": row.line_no, "refs": list(row.refs),
            "value": row.value, "footprint": row.footprint,
            "mpn": row.mpn, "lcsc": row.lcsc,
            "qty_per_board": qty_per,
            "qty_needed": qty_per * boards if qty_per else None,
            "offers": {}, "issues": [],
        })

    unmatched = []
    for quote in quotes:
        supplier = quote["supplier"]
        for line in quote["lines"]:
            idx, matched_by, ambiguous = _match_line(
                line, supplier, by_lcsc, by_mpn, by_ref)
            base = {"supplier": supplier, "source": quote["source"],
                    "line_no": line["line_no"],
                    "supplier_pn": line["supplier_pn"],
                    "mpn": line["mpn"],
                    "customer_ref": line["customer_ref"]}
            if idx is None:
                reason = "matches no BOM row"
                if ambiguous:
                    reason = ("ambiguous — its part number/reference "
                              "ties to BOM lines " +
                              ", ".join(str(bom_rows[i]["line"])
                                        for i in ambiguous) +
                              "; not matched to any of them")
                unmatched.append({**base, "reason": reason})
                continue
            brow = bom_rows[idx]
            if supplier in brow["offers"]:
                unmatched.append({**base, "reason":
                    f"second {supplier} line for BOM line {brow['line']} "
                    "— the first line stands, this one is not merged in"})
                continue
            offer = {**line, "matched_by": matched_by,
                     "not_in_file": list(_NOT_CARRIED[supplier]),
                     "flags": []}

            def flag(code, message, _offer=offer, _brow=brow):
                _offer["flags"].append(code)
                _brow["issues"].append({"code": code, "supplier": supplier,
                                        "message": message})

            # substitution: the identity the line was NOT anchored by
            # contradicts the BOM (QUOTES_SPEC §4, as amended there).
            # Anchored by the LCSC number itself, the quoted part IS
            # the part the BOM's LCSC field asks for — an MPN that
            # differs then means the BOM's own two fields name
            # different manufacturers' numbers (a common, deliberate
            # pairing), so it is an informational flag and the offer
            # still counts.
            if matched_by == "lcsc" and line["mpn"] and brow["mpn"] \
                    and _squash(line["mpn"]) != _squash(brow["mpn"]):
                flag("MPN_DIFFERS_FROM_BOM",
                     f"lcsc quoted MPN {line['mpn']!r} under the BOM's "
                     f"LCSC number {brow['lcsc']!r}, but the BOM's MPN "
                     f"field says {brow['mpn']!r} — the LCSC number "
                     "matches, so this is the asked part; one of the "
                     "BOM's two part fields is stale")
            if matched_by == "designator" and line["mpn"] \
                    and brow["mpn"] and \
                    _squash(line["mpn"]) != _squash(brow["mpn"]):
                flag("SUBSTITUTED_PART",
                     f"{supplier} quoted MPN {line['mpn']!r} for a BOM "
                     f"row whose MPN is {brow['mpn']!r} — different "
                     "part, flagged, never accepted as a match")
            if matched_by in ("mpn", "designator") and supplier == "lcsc" \
                    and line["supplier_pn"] and brow["lcsc"] and \
                    _squash(line["supplier_pn"]) != _squash(brow["lcsc"]):
                flag("SUBSTITUTED_PART",
                     f"lcsc quoted part {line['supplier_pn']!r} for a "
                     f"BOM row whose LCSC number is {brow['lcsc']!r} — "
                     "different part, flagged, never accepted as a match")
            if line["unit_price_raw"] and line["unit_price"] is None:
                flag("PRICE_UNPARSEABLE",
                     f"{supplier} unit price {line['unit_price_raw']!r} "
                     "does not parse — shown raw, excluded from "
                     "cheapest and totals")
            if brow["qty_needed"] is not None and \
                    line["qty_quoted"] is not None and \
                    line["qty_quoted"] < brow["qty_needed"]:
                flag("QUANTITY_SHORT",
                     f"{supplier} quoted {line['qty_quoted']} but "
                     f"{brow['qty_needed']} are needed "
                     f"({boards} board(s)) — a stale cart is a real "
                     "failure mode")
            if line["unit_price"] is not None and \
                    line["ext_price"] is not None and \
                    line["qty_quoted"]:
                expected = Decimal(line["unit_price"]) * line["qty_quoted"]
                if abs(Decimal(line["ext_price"]) - expected) > _CENT:
                    flag("PRICE_INCONSISTENT",
                         f"{supplier} file contradicts itself: unit "
                         f"{line['unit_price']} x {line['qty_quoted']} "
                         f"= {expected} but the file's extended price "
                         f"is {line['ext_price']} — check before "
                         "trusting either number")
            # derived line cost at the needed quantity
            if line["unit_price"] is not None and \
                    brow["qty_needed"] is not None:
                offer["line_cost"] = str(
                    Decimal(line["unit_price"]) * brow["qty_needed"])
            else:
                offer["line_cost"] = None
            brow["offers"][supplier] = offer

    suppliers = [q["supplier"] for q in quotes]
    currency_of = {q["supplier"]: q["currency"] for q in quotes}
    for brow in bom_rows:
        eligible = []
        for supplier in suppliers:
            offer = brow["offers"].get(supplier)
            if offer is None or "SUBSTITUTED_PART" in offer["flags"] \
                    or offer["line_cost"] is None:
                continue
            if offer["stock"] is not None and \
                    brow["qty_needed"] is not None and \
                    offer["stock"] < brow["qty_needed"]:
                continue
            eligible.append(supplier)
        brow["cheapest"] = []
        brow["cheapest_note"] = None
        if eligible:
            # Only two DIFFERENT STATED currencies block the marking:
            # a file that states no currency (the DigiKey and LCSC
            # exports state none) is not evidence of a different
            # currency — but the assumption is noted on the line.
            stated = {currency_of[s] for s in eligible if currency_of[s]}
            if len(stated) > 1:
                brow["cheapest_note"] = (
                    "no cheapest marked — the eligible offers are "
                    "priced in different stated currencies and no "
                    "conversion is ever done")
            else:
                best = min(Decimal(brow["offers"][s]["line_cost"])
                           for s in eligible)
                brow["cheapest"] = [
                    s for s in eligible
                    if Decimal(brow["offers"][s]["line_cost"]) == best]
                if stated and any(not currency_of[s] for s in eligible):
                    brow["cheapest_note"] = (
                        "cheapest assumes the file(s) that state no "
                        f"currency are priced in {next(iter(stated))} "
                        "like the file that states it")

    def _supplier_total(supplier, row_subset):
        total = Decimal(0)
        counted = 0
        for brow in row_subset:
            offer = brow["offers"].get(supplier)
            if offer and "SUBSTITUTED_PART" not in offer["flags"] \
                    and offer["line_cost"] is not None:
                total += Decimal(offer["line_cost"])
                counted += 1
        return {"lines_counted": counted,
                "total": str(total) if counted else None,
                "currency": currency_of[supplier]}

    totals = {}
    for supplier in suppliers:
        entry = _supplier_total(supplier, bom_rows)
        entry["quoted_lines"] = sum(
            1 for brow in bom_rows if supplier in brow["offers"])
        entry["bom_rows"] = len(bom_rows)
        totals[supplier] = entry
    common_rows = [brow for brow in bom_rows
                   if all(s in brow["offers"] and
                          "SUBSTITUTED_PART" not in brow["offers"][s]["flags"]
                          and brow["offers"][s]["line_cost"] is not None
                          for s in suppliers)]
    like_for_like = None
    if common_rows and len({currency_of[s] for s in suppliers
                            if currency_of[s]}) <= 1:
        like_for_like = {
            "rows": len(common_rows),
            "per_supplier": {s: _supplier_total(s, common_rows)
                             for s in suppliers},
        }

    return {
        "feature": "QUOTES supplier quote comparison",
        "mode": "report-only",
        "boards": boards,
        "bom": {"source": bom_source, "rows": len(bom_rows)},
        "suppliers": [{"name": q["supplier"], "format": q["format"],
                       "source": q["source"], "currency": q["currency"],
                       "lines": len(q["lines"])} for q in quotes],
        "preflight_engine": preflight_bridge.source_description(),
        "lines": bom_rows,
        "unmatched_quote_lines": unmatched,
        "totals": totals,
        "like_for_like": like_for_like,
        "summary": {
            "bom_rows": len(bom_rows),
            "substituted": sum(
                1 for brow in bom_rows for issue in brow["issues"]
                if issue["code"] == "SUBSTITUTED_PART"),
            "not_quoted_cells": sum(
                1 for brow in bom_rows for s in suppliers
                if s not in brow["offers"]),
            "unmatched_quote_lines": len(unmatched),
            "cheapest_marked": sum(
                1 for brow in bom_rows if brow["cheapest"]),
        },
    }


def compare_quote_files(bom_path, quote_paths, boards=1):
    bom_path = Path(bom_path)
    try:
        bom_text = bom_path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(
            f"{bom_path}: not CSV text — if this is a spreadsheet "
            "download saved in another encoding, save it as CSV "
            "(UTF-8) and re-run")
    quotes = [parse_quote_file(p) for p in quote_paths]
    return compare_quotes(bom_text, quotes, boards=boards,
                          bom_source=str(bom_path))


def _money(value):
    """Cents-and-below precision: 0.0034 stays 0.0034 (a 2dp render
    would call three different line costs 0.00), 3.85 stays 3.85."""
    if value is None:
        return "—"
    text = f"{Decimal(value):.4f}"
    if "." in text:
        text = text.rstrip("0")
        if text.endswith("."):
            text += "00"
        elif len(text.split(".")[1]) == 1:
            text += "0"
    return text


def _unit(value):
    if value is None:
        return "—"
    return f"{Decimal(value):.4f}"


def render_text(report):
    lines = ["FabReady QUOTES — supplier quote comparison "
             "(REPORT ONLY, no files were changed)",
             "Data: the BOM and the supplier files below are the only "
             "inputs — no live lookup, no network. A field a "
             "supplier's export does not carry is shown as "
             "'not in file', never inferred.",
             f"BOM: {report['bom']['source']} — "
             f"{report['bom']['rows']} rows, boards: {report['boards']}"]
    for sup in report["suppliers"]:
        lines.append(f"Supplier: {sup['name']} — {sup['format']} — "
                     f"{sup['source']} ({sup['lines']} lines, currency: "
                     f"{sup['currency'] or 'not stated'})")
    lines.append("")
    for brow in report["lines"]:
        label = ", ".join(brow["refs"]) or "(no refs)"
        lines.append(f"line {brow['line']}: {label} — "
                     f"{brow['value'] or '—'} [{brow['footprint'] or '—'}] "
                     f"MPN={brow['mpn'] or '—'} LCSC={brow['lcsc'] or '—'} "
                     f"needed={brow['qty_needed'] if brow['qty_needed'] is not None else '—'}")
        for sup in report["suppliers"]:
            name = sup["name"]
            offer = brow["offers"].get(name)
            if offer is None:
                lines.append(f"    {name}: not quoted")
                continue
            stock = offer["stock"] if offer["stock"] is not None \
                else "not in file"
            marks = []
            if name in brow["cheapest"]:
                marks.append("CHEAPEST")
                if offer["stock"] is None:
                    marks.append("stock not stated in file")
            lines.append(
                f"    {name}: {offer['supplier_pn'] or '—'} "
                f"MPN={offer['mpn'] or '—'} qty={offer['qty_quoted'] if offer['qty_quoted'] is not None else '—'} "
                f"unit={_unit(offer['unit_price']) if offer['unit_price'] is not None else offer['unit_price_raw'] or '—'} "
                f"ext(file)={_money(offer['ext_price'])} "
                f"line cost(derived)={_money(offer['line_cost'])} "
                f"stock={stock} lead=not in file "
                f"matched by {offer['matched_by']}"
                + (f" [{' '.join(marks)}]" if marks else ""))
        if brow["cheapest_note"]:
            lines.append(f"    note: {brow['cheapest_note']}")
        for issue in brow["issues"]:
            lines.append(f"    {issue['code']}: {issue['message']}")
    lines.append("")
    lines.append("Totals (derived: unit price from each file x quantity "
                 "needed; no shipping, tax or conversion):")
    for name, total in report["totals"].items():
        lines.append(f"  {name}: quoted {total['quoted_lines']} of "
                     f"{total['bom_rows']} lines; total over the "
                     f"{total['lines_counted']} priced, unsubstituted "
                     f"lines it quoted: {_money(total['total'])} "
                     f"{total['currency'] or '(currency not stated)'}")
    like = report["like_for_like"]
    if like:
        parts = ", ".join(
            f"{name}: {_money(t['total'])}"
            for name, t in like["per_supplier"].items())
        lines.append(f"  like-for-like over the {like['rows']} line(s) "
                     f"every supplier quoted unsubstituted: {parts}")
    else:
        lines.append("  like-for-like: no total — either no line was "
                     "quoted by every supplier, or the suppliers' "
                     "currencies differ")
    if report["unmatched_quote_lines"]:
        lines.append("")
        lines.append("Quote lines that match no BOM row "
                     "(listed, never dropped):")
        for entry in report["unmatched_quote_lines"]:
            lines.append(f"  {entry['supplier']} line {entry['line_no']} "
                         f"({entry['source']}): "
                         f"{entry['supplier_pn'] or '—'} "
                         f"MPN={entry['mpn'] or '—'} — {entry['reason']}")
    lines.append("")
    summary = report["summary"]
    lines.append(f"Summary: {summary['bom_rows']} BOM rows; "
                 f"{summary['substituted']} substituted offer(s) "
                 f"flagged; {summary['not_quoted_cells']} not-quoted "
                 f"cells; {summary['unmatched_quote_lines']} unmatched "
                 f"quote line(s); cheapest marked on "
                 f"{summary['cheapest_marked']} row(s).")
    return "\n".join(lines) + "\n"


# fixes-style contract (report-only: there is nothing to apply) -------
def check(bom_text, quote_texts, boards=1):
    """quote_texts: list of (source, text) pairs."""
    quotes = [parse_quote_text(text, source) for source, text in quote_texts]
    return compare_quotes(bom_text, quotes, boards=boards)


def plan(bom_text, quote_texts, boards=1):
    return []  # comparison only — no edits exist to plan


def apply(*args, **kwargs):
    raise RuntimeError(
        "quotes is report-only: apply() abstains and no file is ever "
        "edited. See docs/QUOTES_SPEC.md.")
