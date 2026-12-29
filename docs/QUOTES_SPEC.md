# FabReady — Supplier Quote Comparison Spec (`quotes`) v1 (2026-12-28)

Scoped and built 2026-12-28 under Rakshit's direction: "Scope and then
build in fabready not a new tool to.track but a feature to be added
would be easier to track". The pause on new tools is lifted for this
feature only; it is a FabReady feature, not a new product.

## 1. The pain

A small hardware shop sends one BOM to two or three part suppliers —
LCSC, DigiKey, Mouser — and gets back three files in three different
shapes. Comparing them is hand work in a spreadsheet: which supplier
is cheapest on which line, who is missing a part, and — the dangerous
one — who quietly quoted a *different* part number than the BOM asked
for. A substitution read as a match becomes a wrong-part order.

`fabready quotes` reads the BOM and the suppliers' own exported
quote/cart files and prints one comparison. It never fetches anything:
the files the suppliers gave the user are the only data.

## 2. Command shape

```
python -m fabready quotes BOM.csv QUOTE.csv QUOTE.csv [QUOTE.csv ...]
                          [--boards N] [--json PATH]
```

- The BOM is a CSV file, parsed by the same route as `bom-scrub`
  (KiCad Preflight's parser via the bridge, plus FIX-5's dialect
  re-read — quantity-less JLCPCB-format BOMs, shadowed LCSC columns,
  `PN` / `Quantity Per PCB` spellings). v1 takes the BOM file path
  directly, exactly like `bom-scrub`; project-folder BOM discovery
  stays `package` mode's job (non-goal, §8).
- Two or more quote files. A supplier is identified by the file's
  **content** (its header row), never by its filename. Two files from
  the same supplier are a usage error — which one would be
  authoritative is a human decision, not a guess.
- `--boards N` (default 1): quantities needed are BOM quantity × N.
- Report-only: nothing is written except the optional `--json`
  report. No file is edited, nothing is uploaded, nothing is ordered.

## 3. Input formats (v1 — researched, not invented)

Each format below is the supplier's own CSV export as documented in
public sources on 2026-12-28 (sources in §9). Header matching is
case/punctuation-insensitive (Preflight's `_norm_header`), so the
spelling variants the suppliers themselves use (`Unit Price` vs
`Unit Price($)`, `Customer NO.` vs `Customer #`) collapse to one
column each. A file whose headers match none of the three formats is
a usage error naming what was expected.

### 3.1 LCSC — cart export (also: order export)

Cart export (every field quoted):

```
Type, LCSC Part Number, Manufacture Part Number, Manufacturer,
Package, Customer #, Description, RoHS, Order Qty.,
Min\Mult Order Qty., Unit Price, Order Price, Product Link
```

Order export differs only in the customer column spelling
(`Customer NO.`) and price headers (`Unit Price($)`,
`Order Price($)`); both are the same format to the parser.

Columns read: LCSC Part Number (supplier part number), Manufacture
Part Number (MPN), Manufacturer, Customer # / Customer NO. (customer
reference), Order Qty., Unit Price, Order Price.
**The LCSC export carries no stock column and no lead-time column.**
Stock and lead time for LCSC lines are reported as "not in file" —
never inferred from price, package, or anything else.

### 3.2 DigiKey — cart / myLists export

```
Index, Quantity, Part Number, Manufacturer Part Number,
Description, Customer Reference, Available, Backorder,
Unit Price, Extended Price
```

(`Part Number` in this export is DigiKey's own part number; the
order-details export spells it `DigiKey Part #` — both spellings are
accepted for that column.)

Columns read: Part Number / DigiKey Part # (supplier part number),
Manufacturer Part Number (MPN), Customer Reference, Quantity,
Available (units in stock at export time), Backorder (units on
backorder), Unit Price, Extended Price.
**The DigiKey export carries no lead-time column** — lead time is
reported as "not in file".

### 3.3 Mouser — order history / cart export

```
Mouser #, Mfr. #, Manufacturer, Customer #, Description,
Order Qty., Price (USD), Ext.: (USD)
```

Variant spellings of the same export: `Mouser No`, `Mfr. No`,
`Quantity`, `Unit Price (USD)`.

Columns read: Mouser # / Mouser No (supplier part number),
Mfr. # / Mfr. No (MPN), Manufacturer, Customer # (customer
reference), Order Qty. / Quantity, Price (USD) / Unit Price (USD),
Ext.: (USD).
**This export carries no stock column and no lead-time column** —
both are reported as "not in file" for Mouser lines.

### 3.4 What "as given in the file" means

Price, stock and lead time appear in the comparison **only** when the
supplier's file states them, in the supplier's own numbers. Where a
format does not carry a field, the comparison shows `—` and the JSON
carries `null` with the field named in the line's `not_in_file` list.
Nothing is looked up, estimated, or carried over from another
supplier's file.

## 4. Matching — how a quote line is tied to a BOM row

Identity keys, in precedence order. A quote line is matched by the
first route that ties it to exactly one BOM row:

1. **Supplier part number (LCSC lines).** The LCSC file's
   `LCSC Part Number` equals the BOM row's LCSC number.
2. **MPN.** The quote line's MPN equals the BOM row's MPN (both
   stated, neither a placeholder). Comparison is
   whitespace/case-insensitive (FIX-5's squash rule).
3. **Customer reference.** The quote line's customer reference is a
   designator list (DigiKey's BOM tool and the other suppliers'
   customer-number fields carry the user's own references) whose
   designators intersect exactly one BOM row's designators.

A route that ties a line to **two or more** BOM rows is not a match:
the line is listed as ambiguous with the candidate rows named.
Quote lines that match no BOM row are listed in their own section —
never dropped silently. BOM rows a supplier did not quote are shown
as `not quoted` for that supplier.

**Substitutions — flagged, never accepted.** A matched line is
flagged `SUBSTITUTED_PART` when the identity it was *not* anchored by
contradicts the BOM:

- anchored by designator, but the quote line states an MPN and the
  BOM states an MPN, and they differ; or
- anchored by MPN or by designator, but the quote line is an LCSC
  line stating an LCSC number and the BOM states an LCSC number, and
  they differ.

A substituted line is excluded from the cheapest marking (§5) and
from that supplier's like-for-like total: it is not the part that was
asked for, so its price is not evidence about the part's price.

**Amendment (2026-12-28, during the build):** the first draft of
this section also flagged an LCSC-number-anchored line whose stated
MPN differed from the BOM's MPN. That is wrong for real BOMs: a BOM
routinely pairs one manufacturer's MPN with an equivalent part's
C-number (the esp-rust corpus BOM does exactly this), and when the
supplier quotes the exact C-number the BOM asks for, the quoted part
*is* the asked part. Such a line is instead flagged
`MPN_DIFFERS_FROM_BOM` — informational (one of the BOM's two part
fields is stale), and the offer still counts for cheapest and
totals. A second line from the same supplier matching a BOM row that
already has that supplier's offer is likewise not merged in: it is
listed with the unmatched lines, reason stated, and the first line
stands.

## 5. The comparison

Per BOM row, per supplier: supplier part number, MPN as quoted,
quantity quoted, unit price, the file's own extended price, stock
and lead time as given (§3.4), and how the line matched
(`matched_by`: `lcsc` / `mpn` / `designator`).

Derived numbers — each one labelled derived, each one traceable:

- **Quantity needed** = BOM quantity × `--boards`.
- **Line cost at needed quantity** = the file's unit price × quantity
  needed. (The file's own extended price is shown beside it; when the
  two disagree beyond a cent of rounding, the line is flagged
  `PRICE_INCONSISTENT` — the file contradicts itself and the user
  should look before trusting either number.)
- **Cheapest marking**: the lowest line cost among the suppliers
  whose offer is not contradicted by the files' stock data — an
  offer whose stated stock is below the quantity needed (or zero) is
  not cheapest-eligible, and a substituted offer (§4) is never
  eligible. An offer whose file states no stock is eligible and is
  marked `stock not stated in file` wherever it is used. Cheapest is
  only marked when the eligible offers' *stated* currencies do not
  conflict (§6); otherwise the line says so instead of picking one.
- **Quantity short**: a quote line whose quoted quantity is below the
  quantity needed is flagged `QUANTITY_SHORT` — suppliers quote the
  quantity they were given, and a stale cart is a real failure mode.

Totals, per supplier: the sum of line costs over the lines that
supplier quoted (labelled with its coverage, e.g. "24 of 27 lines"),
and a **like-for-like total** over only the lines every supplier
quoted with an unsubstituted offer. The two are never blended.

## 6. Money and currency

Prices are parsed with `Decimal` after stripping currency symbols
and thousands separators; the raw string from the file is kept in
the JSON beside every parsed value. A price that does not parse is
shown raw and flagged `PRICE_UNPARSEABLE`, and the line takes no
part in cheapest or totals.

**Amendment (2026-12-28, adversarial bug check):** "does not parse"
is wider than a `Decimal` failure. A parsed value that is not a
usable price is refused the same way: non-finite values (`NaN`,
`Infinity` — `Decimal` accepts both, and `NaN` then crashes every
later comparison), negative prices, underscore numerals, and comma
placements that are not US thousands grouping — a decimal comma
(`1.234,56`, `12,34`) is ambiguous with grouping and is flagged,
never silently read a thousand-fold wrong. The same check also
made two parsing rules explicit: a file whose headers identify a
format but which lacks a core column (supplier part number, MPN,
quantity, unit price, extended price) is a usage error naming the
missing column (§3), and integral counts written in float form by
spreadsheet re-saves (`10.0`) parse as the integer they are. Currency is taken from the file where
the file states it (header suffix such as `(USD)`, or a currency
symbol in the price cells); otherwise it is `null` ("not stated").
No conversion is ever done. Two different *stated* currencies among
eligible offers block the cheapest marking and the like-for-like
total; an unstated currency does not block either — the DigiKey and
LCSC exports state none, Mouser's states USD — but a line whose
cheapest marking relies on that compatibility says so ("cheapest
assumes the file(s) that state no currency are priced in …").

## 7. Exit codes

Preflight/FabReady convention, as in `cli.py`:

- `0` — the comparison ran. Missing parts, substitutions, short
  quantities and price inconsistencies are findings (data), not
  failures.
- `3` — usage error: unreadable BOM or quote file, a quote file in
  none of the three formats, fewer than two quote files, two files
  from the same supplier, or `--boards` below 1.

## 8. v1 non-goals

- No live lookups of any kind: no supplier APIs, no Octopart/Nexar,
  no network at all. (Same hard rule as FIX-5's report-only mode.)
- No XLS/XLSX input — CSV only, as exported. (The suppliers' `.xls`
  downloads must be saved as CSV first; the error message says so
  when a file is plainly not CSV text.)
- No project-folder mode: the BOM is a file argument, not discovered
  from a project directory (that is `package` mode's discovery, and
  reusing it here is a later step if a user asks).
- No price-break reasoning: the unit price in the file is the price
  at the quantity in the file. If the needed quantity differs, the
  line cost is the file's unit price × needed quantity, labelled as
  computed — v1 does not model the price the supplier *would* give
  at a different quantity.
- No minimum-order / order-multiple enforcement: `Min\Mult Order
  Qty.` is read for the LCSC report line but v1 does not flag
  multiples (the quoted quantity already comes from the supplier's
  own cart, which enforces its own rules).
- No shipping, tax, tariff, or currency conversion in any total.
- No claim about accuracy against live supplier data: the comparison
  is exactly as current as the exported files, and the report says
  so with the input filenames.

## 9. Sources for §3 (checked 2026-12-28)

- LCSC cart export header row, quoted verbatim from a real export
  reproduced in a public gist (sleemanj, "Load LCSC Cart Export Into
  Superbuy Forwarding Order", gist.github.com); LCSC order export
  columns per the Ohmventory manual (ohmventory.io/manual, "LCSC,
  TME, Farnell and others: from the order file") and the
  parts-inventory format notes below.
- DigiKey cart/myLists export and Mouser order/cart export column
  layouts per the "File formats" section of a public parts-inventory
  tool's documentation (geekychris.github.io/tools/parts-inventory),
  which reads all three suppliers' exports; DigiKey field names
  cross-checked against DigiKey product-page field naming
  ("DigiKey Part Number", "Customer Reference", "Unit Price",
  "Ext Price").
- Mouser cart page column naming (Mouser Part No. / Mfr. Part No. /
  Customer No / Pricing / Ext. Price / Availability) per Mouser's own
  shared-cart pages (mouser.ch / mouser.co.il cart shares).

Where a supplier changes an export layout, the parser's answer is a
usage error naming the expected formats — never a silent misread.
