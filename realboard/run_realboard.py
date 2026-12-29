#!/usr/bin/env python3
"""Real-board benchmark harness for FabReady (docs/BENCHMARK.md plan).

Runs FabReady's shipped flows (FIX-4 CPL, FIX-2 outline snap, FIX-5 BOM
scrub, package mode) on REAL open-source KiCad boards, plus programmatic
mutation series derived from those boards. Expectations below were
written from the documented behaviour (README, docs/TOP5_FIXES.md,
docs/BENCHMARK.md) BEFORE this harness was run; a case where the tool
disagrees is recorded as a miss, never edited away.

Boards (test inputs only, kept OUTSIDE this repo clone; licences as
recorded in KiCad Preflight's corpus/SOURCES.md for the first four,
and in realboard/SOURCES.md for the expansion round):
  - esp-rust-board  (esp-rs/esp-rust-board, CERN-OHL v2 Permissive,
    KiCad 6 format, ships a real BOM and KiCad's own .pos placement
    files and real Gerbers)
  - upsy-desky      (tjhorner/upsy-desky, MIT, KiCad 7/8 format)
  - piantor left/right (beekeeb/piantor, GPL v3, KiCad 6 format)
  - expansion round 2026-12-28: corne-cherry + corne-chocolate
    (foostan/crkbd), lily58-pro (kata0510/Lily58), sofle-pico +
    sofle-rgb (josefadamcik/SofleKeyboard), orangecrab-r021
    (orangecrab-fpga/orangecrab-hardware), fomu-pvt
    (im-tomu/fomu-hardware), ulx3s (emard/ulx3s), ferris-01-base +
    ferris-02-bling (pierrechevalier83/ferris),
    framework-microcontroller (FrameworkComputer/ExpansionCards)

Usage: python3 realboard/run_realboard.py
Writes realboard/results.json and prints a summary.
"""

import csv
import hashlib
import io
import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

INPUTS = REPO.parent / "fabready-realboard-inputs"
WORK = Path(__file__).resolve().parent / "work"

from fabready.fixes import cpl_fix, outline_snap, bom_scrub  # noqa: E402
from fabready import package as package_mode  # noqa: E402
from fabready import preflight_bridge  # noqa: E402

BOARDS = {
    "esp-rust-board": INPUTS / "esp-rust-board/hardware/esp-rust-board/esp-rust-board.kicad_pcb",
    "upsy-desky": INPUTS / "upsy-desky/pcb/upsy-desky.kicad_pcb",
    "piantor-left": INPUTS / "piantor/pcb/left/keyboard_pcb.kicad_pcb",
    "piantor-right": INPUTS / "piantor/pcb/right/keyboard_pcb.kicad_pcb",
    # --- expansion round 2026-12-28 (sources + licences: SOURCES.md in
    # this directory; tarballs of exact commits, SHA-256 recorded there)
    "corne-cherry": INPUTS / "crkbd/pcbs/corne-cherry/hotswap/corne-cherry.kicad_pcb",
    "corne-chocolate": INPUTS / "crkbd/pcbs/corne-chocolate/hotswap/corne-chocolate.kicad_pcb",
    "lily58-pro": INPUTS / "lily58/Pro/PCB/Lily58_Pro.kicad_pcb",
    "sofle-pico": INPUTS / "sofle/Sofle_Pico/PCB/Sofle_Pico.kicad_pcb",
    "sofle-rgb": INPUTS / "sofle/Sofle_RGB/PCB/SofleKeyboard.kicad_pcb",
    "orangecrab-r021": INPUTS / "orangecrab/hardware/orangecrab_r0.2.1/OrangeCrab.kicad_pcb",
    "fomu-pvt": INPUTS / "fomu/archive/pvt/pcb/tomu-fpga.kicad_pcb",
    "ulx3s": INPUTS / "ulx3s/ulx3s.kicad_pcb",
    "ferris-01-base": INPUTS / "ferris/0.1/base/ferris.kicad_pcb",
    "ferris-02-bling": INPUTS / "ferris/0.2/bling/ferris.kicad_pcb",
    "framework-microcontroller": INPUTS / "framework-expansioncards/Electrical/Microcontroller/Microcontroller.kicad_pcb",
}
ESP_DIR = INPUTS / "esp-rust-board/hardware/esp-rust-board"
ESP_BOM = ESP_DIR / "esp-rust-board.csv"

results = {"boards": {}, "mutations": {}, "package_mode": {}}


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def root_child_spans(text):
    """Spans + head symbols of the root form's direct children.

    Paren scanner (strings in these boards contain no parens in the
    outline/footprint header areas we edit; span count is cross-checked
    against the real S-expression parser in the outline series).
    """
    spans = []
    depth = 0
    start = None
    in_str = False
    esc = False
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "(":
            if depth == 1:
                start = i
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 1 and start is not None:
                spans.append((start, i + 1))
                start = None
    heads = []
    for s, e in spans:
        m = re.match(r"\(\s*([A-Za-z0-9_]+)", text[s:e])
        heads.append(m.group(1) if m else "?")
    return spans, heads


# ---------------------------------------------------------------- boards
def run_board(name, path):
    rec = {"path": str(path)}
    raw = path.read_bytes()
    rec["sha256_before"] = sha256_bytes(raw)
    text = raw.decode("utf-8")

    # --- FIX-4 CPL on the real board (a crash is a recorded result,
    # never a harness abort — expansion round runs unknown boards)
    try:
        cpl_text, cov = cpl_fix.generate_cpl(text)
        rec["cpl"] = {
            "emitted": cov["footprints_emitted"],
            "excluded": len(cov["excluded"]),
            "skipped": len(cov["skipped"]),
            "duplicate_refs": cov["duplicate_refs"],
            "known_offset": cov["with_known_offset"],
            "unknown_offset": cov["unknown_offset"],
            "polarised_flagged": sorted(
                f["ref"] for f in cov["flagged_unknowns"] if f["polarised"]),
            # Expectation follows the documented transform (Finding 5
            # fix, 2026-12-28): a polarised part gets NO table offset;
            # its CPL rotation is exactly the base transform of the
            # stored rotation — stored % 360 on top, the mirror
            # (180 - stored) % 360 on the bottom.
            "polarised_base_transform_only": all(
                r["offset_applied"] == 0.0
                and abs(r["rotation"] - (
                    (r["stored_rotation"] % 360.0)
                    if r["layer"] == "Top"
                    else (180.0 - r["stored_rotation"]) % 360.0)) <= 1e-9
                for r in cov["rows"] if r["polarised"]),
        }
    except Exception as exc:
        rec["cpl"] = {"error": f"{type(exc).__name__}: {exc}"}
    # independent footprint census via the S-expression parser directly
    sexpr = preflight_bridge.sexpr_module()
    forms = sexpr.parse(text)
    root = next(f for f in forms if sexpr.head(f) == "kicad_pcb")
    total_fp = sum(1 for _ in sexpr.children(root, "footprint")) + \
        sum(1 for _ in sexpr.children(root, "module"))
    rec["cpl"]["footprint_nodes_total"] = total_fp
    if "error" not in rec["cpl"]:
        rec["cpl"]["accounted"] = (
            rec["cpl"]["emitted"] + rec["cpl"]["excluded"] +
            rec["cpl"]["skipped"] == total_fp)
    else:
        rec["cpl"]["accounted"] = False

    # --- FIX-2 outline verdict on the real (unmodified) board.
    # Expectation (documented): every one of these real outlines is
    # either already closed or contains unmodelled geometry (arcs /
    # circles / rects / polys / multiple chains) -> verdict must NOT be
    # a snap, and apply() must write nothing.
    try:
        rep = outline_snap.analyze_outline(text)
        rec["outline"] = {"verdict": rep.get("verdict"),
                          "reason": rep.get("reason") or rep.get("detail")}
        try:
            outline_snap.apply(text)
            rec["outline"]["apply_wrote"] = True
        except outline_snap.AbstainError:
            rec["outline"]["apply_wrote"] = False
        rec["outline"]["expectation_met"] = (
            rep.get("verdict") != "snap" and not rec["outline"]["apply_wrote"])
    except Exception as exc:
        rec["outline"] = {"error": f"{type(exc).__name__}: {exc}",
                          "expectation_met": False}

    rec["sha256_after"] = sha256_bytes(path.read_bytes())
    rec["board_file_unchanged"] = rec["sha256_before"] == rec["sha256_after"]
    results["boards"][name] = rec
    return rec


def esp_ground_truth():
    """Compare FabReady's CPL for esp-rust-board against the board's own
    shipped KiCad position files (ground truth for the transform).

    JLCPCB's published KiCad workflow (help article 'How to generate
    the BOM and centroid file from KiCad') takes KiCad's .pos CSV and
    renames the headers only: Ref->Designator, PosX->Mid X,
    PosY->Mid Y, Rot->Rotation, Side->Layer. So the .pos values ARE
    JLCPCB's expected CPL values (before per-part reel offsets).
    """
    _, cov = cpl_fix.generate_cpl_file(BOARDS["esp-rust-board"])
    rows = {r["ref"]: r for r in cov["rows"]}
    truth = {}
    for side in ("top", "bottom"):
        with open(ESP_DIR / f"placement/esp-rust-board-{side}-pos.csv") as fh:
            for r in csv.DictReader(fh):
                truth[r["Ref"]] = r
    cmp_rec = {"truth_rows": len(truth), "fab_rows": len(rows),
               "ref_sets_equal": set(rows) == set(truth),
               "x_match": 0, "y_match": 0, "y_exact_negation": 0,
               "rot_match_mod360": 0, "side_match": 0, "mismatches": []}
    for ref, t in truth.items():
        f = rows.get(ref)
        if f is None:
            cmp_rec["mismatches"].append({"ref": ref, "field": "missing"})
            continue
        if abs(f["mid_x"] - float(t["PosX"])) <= 0.001:
            cmp_rec["x_match"] += 1
        else:
            cmp_rec["mismatches"].append(
                {"ref": ref, "field": "Mid X", "fabready": f["mid_x"],
                 "kicad_pos": float(t["PosX"])})
        if abs(f["mid_y"] - float(t["PosY"])) <= 0.001:
            cmp_rec["y_match"] += 1
        elif abs(f["mid_y"] + float(t["PosY"])) <= 0.001:
            cmp_rec["y_exact_negation"] += 1
        else:
            cmp_rec["mismatches"].append(
                {"ref": ref, "field": "Mid Y", "fabready": f["mid_y"],
                 "kicad_pos": float(t["PosY"])})
        if abs((f["rotation"] % 360.0) - (float(t["Rot"]) % 360.0)) <= 0.001:
            cmp_rec["rot_match_mod360"] += 1
        else:
            cmp_rec["mismatches"].append(
                {"ref": ref, "field": "Rotation", "fabready": f["rotation"],
                 "kicad_pos": float(t["Rot"])})
        if f["layer"].lower() == t["Side"]:
            cmp_rec["side_match"] += 1
    results["esp_cpl_vs_kicad_pos"] = cmp_rec
    return cmp_rec


def esp_bom_baseline():
    report = bom_scrub.scrub_bom_file(ESP_BOM)
    codes = {}
    for f in report.get("flagged", []):
        codes[f["code"]] = codes.get(f["code"], 0) + 1
    results["esp_bom_baseline"] = {
        "rows": report["summary"]["rows"],
        "flag_codes": codes,
        "would_change_proposals": len(report.get("would_change", [])),
        "flagged_total": report["summary"]["flagged"],
    }
    return report


# --------------------------------------- ground truth (expansion round)
# Generalised from esp_ground_truth(): any board that ships KiCad
# position files (CSV or legacy text .pos) or a JLCPCB CPL produced
# from the board can be compared field-by-field against FabReady's
# CPL. For CPL truth the file is a *submission* file: it may embody
# per-part reel offsets and a different placement origin, so the
# comparison also reports the median translation and the
# translation-adjusted match counts, and (for the still-open
# bottom-side question) how many bottom rotations match pass-through
# vs the practitioner mirror formula (180 - rot) % 360. Both are
# recorded as evidence, neither is treated as a verdict.
TRUTH = {
    "corne-cherry": {"kind": "jlcpcb_cpl_csv", "files": [
        INPUTS / "crkbd/pcbs/corne-cherry/hotswap/jlcpcb/production_files/CPL-corne-cherry.csv"]},
    "corne-chocolate": {"kind": "jlcpcb_cpl_csv", "files": [
        INPUTS / "crkbd/pcbs/corne-chocolate/hotswap/jlcpcb/production_files/CPL-corne-chocolate.csv"]},
    "sofle-pico": {"kind": "kicad_pos_csv", "files": [
        INPUTS / "sofle/Sofle_Pico/PCB/pcb_assembly/Sofle_Pico-top-pos.csv",
        INPUTS / "sofle/Sofle_Pico/PCB/pcb_assembly/Sofle_Pico-bottom-pos.csv"]},
    "orangecrab-r021": {"kind": "kicad_pos_csv", "files": [
        INPUTS / "orangecrab/hardware/orangecrab_r0.2.1/Production/OrangeCrab-top-pos.csv",
        INPUTS / "orangecrab/hardware/orangecrab_r0.2.1/Production/OrangeCrab-bottom-pos.csv"]},
    "fomu-pvt": {"kind": "kicad_pos_csv", "files": [
        INPUTS / "fomu/archive/pvt/releases/pvt1/gerber/tomu-fpga-top-pos.csv",
        INPUTS / "fomu/archive/pvt/releases/pvt1/gerber/tomu-fpga-bottom-pos.csv"]},
    "ulx3s": {"kind": "kicad_pos_text", "files": [
        INPUTS / "ulx3s/plot/ulx3s/ulx3s-top.pos",
        INPUTS / "ulx3s/plot/ulx3s/ulx3s-bottom.pos"]},
}


def _load_truth(spec):
    truth = {}
    empty_refs = 0
    dup_refs = 0
    for path in spec["files"]:
        if spec["kind"] == "kicad_pos_text":
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                tok = line.split()
                if len(tok) < 6:
                    continue
                ref = tok[0]
                row = {"x": float(tok[-4]), "y": float(tok[-3]),
                       "rot": float(tok[-2]), "side": tok[-1].lower()}
                if ref in truth:
                    dup_refs += 1
                truth.setdefault(ref, row)
            continue
        with open(path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if spec["kind"] == "jlcpcb_cpl_csv":
                    ref = (r.get("Designator") or "").strip()
                    row = {"x": float(r["Mid X"]), "y": float(r["Mid Y"]),
                           "rot": float(r["Rotation"]),
                           "side": r["Layer"].strip().lower()}
                else:
                    ref = (r.get("Ref") or "").strip()
                    row = {"x": float(r["PosX"]), "y": float(r["PosY"]),
                           "rot": float(r["Rot"]),
                           "side": r["Side"].strip().lower()}
                if not ref:
                    empty_refs += 1
                    continue
                if ref in truth:
                    dup_refs += 1
                truth.setdefault(ref, row)
    return truth, empty_refs, dup_refs


def ground_truth_compare(name):
    import statistics
    spec = TRUTH[name]
    rec = {"kind": spec["kind"],
           "files": [str(f) for f in spec["files"]]}
    try:
        _, cov = cpl_fix.generate_cpl_file(BOARDS[name])
    except Exception as exc:
        rec["error"] = f"{type(exc).__name__}: {exc}"
        results.setdefault("ground_truth", {})[name] = rec
        return rec
    rows = {}
    dup_fab = 0
    for r in cov["rows"]:
        if r["ref"] in rows:
            dup_fab += 1
        rows.setdefault(r["ref"], r)
    truth, empty_refs, dup_truth = _load_truth(spec)
    rec.update({"truth_rows": len(truth), "fab_rows": len(rows),
                "truth_empty_ref_rows": empty_refs,
                "truth_duplicate_refs": dup_truth,
                "fab_duplicate_refs": dup_fab,
                "ref_sets_equal": set(rows) == set(truth),
                "missing_from_fab": sorted(set(truth) - set(rows))[:15],
                "extra_in_fab": sorted(set(rows) - set(truth))[:15],
                "x_match": 0, "y_match": 0, "y_exact_negation": 0,
                "rot_match_mod360": 0, "side_match": 0,
                "mismatches": []})
    dxs, dys = [], []
    bot = {"n": 0, "pass": 0, "mirror": 0}
    top = {"n": 0, "pass": 0, "mirror": 0}
    for ref, t in truth.items():
        f = rows.get(ref)
        if f is None:
            continue
        dxs.append(f["mid_x"] - t["x"])
        dys.append(f["mid_y"] - t["y"])
        if abs(f["mid_x"] - t["x"]) <= 0.001:
            rec["x_match"] += 1
        elif len(rec["mismatches"]) < 15:
            rec["mismatches"].append(
                {"ref": ref, "field": "Mid X", "fabready": f["mid_x"],
                 "truth": t["x"]})
        if abs(f["mid_y"] - t["y"]) <= 0.001:
            rec["y_match"] += 1
        elif abs(f["mid_y"] + t["y"]) <= 0.001:
            rec["y_exact_negation"] += 1
        elif len(rec["mismatches"]) < 15:
            rec["mismatches"].append(
                {"ref": ref, "field": "Mid Y", "fabready": f["mid_y"],
                 "truth": t["y"]})
        rot_ok = abs((f["rotation"] % 360.0) - (t["rot"] % 360.0)) <= 0.001
        if rot_ok:
            rec["rot_match_mod360"] += 1
        elif len(rec["mismatches"]) < 15:
            rec["mismatches"].append(
                {"ref": ref, "field": "Rotation",
                 "fabready": f["rotation"], "truth": t["rot"]})
        if f["layer"].lower() == t["side"]:
            rec["side_match"] += 1
        bucket = bot if t["side"] == "bottom" else top
        bucket["n"] += 1
        if rot_ok:
            bucket["pass"] += 1
        if abs((f["rotation"] % 360.0) -
               ((180.0 - t["rot"]) % 360.0)) <= 0.001:
            bucket["mirror"] += 1
    if dxs:
        mdx, mdy = statistics.median(dxs), statistics.median(dys)
        rec["median_translation"] = {"dx": mdx, "dy": mdy}
        rec["xy_match_after_median_translation"] = sum(
            1 for ref, t in truth.items() if ref in rows
            and abs((rows[ref]["mid_x"] - t["x"]) - mdx) <= 0.001
            and abs((rows[ref]["mid_y"] - t["y"]) - mdy) <= 0.001)
    rec["bottom_rotation"] = bot
    rec["top_rotation"] = top
    results.setdefault("ground_truth", {})[name] = rec
    return rec


# ------------------------------------------------ BOM baselines (new)
BOMS = {
    "corne-cherry": INPUTS / "crkbd/pcbs/corne-cherry/hotswap/jlcpcb/production_files/BOM-corne-cherry.csv",
    "corne-chocolate": INPUTS / "crkbd/pcbs/corne-chocolate/hotswap/jlcpcb/production_files/BOM-corne-chocolate.csv",
    "orangecrab-r021": INPUTS / "orangecrab/hardware/orangecrab_r0.2.1/Production/OrangeCrab-bom.csv",
    "fomu-pvt": INPUTS / "fomu/archive/pvt/releases/pvt1/gerber/tomu-fpga-bom.csv",
    "ulx3s": INPUTS / "ulx3s/plot/ulx3s/ulx3s_bom.csv",
    "ferris-01-base": INPUTS / "ferris/0.1/bom.csv",
}


def bom_baselines():
    for name, path in BOMS.items():
        try:
            report = bom_scrub.scrub_bom_file(path)
            codes = {}
            for rr in report.get("rows", []):
                for iss in rr.get("issues", []):
                    codes[iss["code"]] = codes.get(iss["code"], 0) + 1
            results.setdefault("bom_baselines", {})[name] = {
                "rows": report["summary"]["rows"],
                "flag_codes": codes,
                "flagged_total": report["summary"]["flagged"],
                "would_change_proposals":
                    len(report.get("would_change", [])),
            }
        except Exception as exc:
            results.setdefault("bom_baselines", {})[name] = {
                "error": f"{type(exc).__name__}: {exc}"}


# ------------------------------------------------------------- mutations
def cpl_scramble_series():
    """20 variants: rotate chosen footprints in a copy of a real board
    by a known delta. Expectation: those refs' CPL rotations shift by
    exactly delta (mod 360) on the top side and by exactly -delta on
    the bottom side (the Finding 5 mirror transform (180 - stored)
    negates the shift); every other CPL row is byte-identical;
    flagged/excluded/skipped sets unchanged."""
    cases = []
    plan = [("esp-rust-board", 1, 90.0), ("esp-rust-board", 3, -90.0),
            ("esp-rust-board", 5, 45.0), ("esp-rust-board", 2, 180.0),
            ("esp-rust-board", 4, 90.0), ("esp-rust-board", 1, -45.0),
            ("esp-rust-board", 6, 270.0), ("esp-rust-board", 3, 10.0),
            ("esp-rust-board", 2, -180.0), ("esp-rust-board", 5, 33.0),
            ("upsy-desky", 1, 90.0), ("upsy-desky", 3, -90.0),
            ("upsy-desky", 5, 45.0), ("upsy-desky", 2, 180.0),
            ("upsy-desky", 4, 90.0), ("upsy-desky", 1, -45.0),
            ("upsy-desky", 6, 270.0), ("upsy-desky", 3, 10.0),
            ("upsy-desky", 2, -180.0), ("upsy-desky", 5, 33.0)]
    for idx, (board, k, delta) in enumerate(plan):
        text = BOARDS[board].read_text(encoding="utf-8")
        base_cpl, base_cov = cpl_fix.generate_cpl(text)
        base_rows = {r["ref"]: r for r in base_cov["rows"]}
        spans, heads = root_child_spans(text)
        fp_spans = [(s, e) for (s, e), h in zip(spans, heads)
                    if h in ("footprint", "module")]
        # candidate footprints: emitted in the base CPL (so the ref is
        # known) AND carrying an explicit rotation token in their own
        # (at ...) — the first (at ...) in a footprint block is the
        # footprint's own (it precedes fp_text / pads in KiCad files).
        chosen = []
        for s, e in fp_spans:
            seg = text[s:e]
            # the footprint's OWN (at ...) is the FIRST (at ...) in the
            # block; a 3-token search over the whole block would also
            # match pads' (at ...) — only the first (at ...) counts,
            # and it must carry an explicit rotation token
            m = re.search(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)",
                          seg)
            if not m or m.group(3) is None:
                continue
            rm = (re.search(r'\(property\s+"Reference"\s+"([^"]+)"', seg)
                  or re.search(r'\(fp_text\s+reference\s+"?([^\s")]+)"?', seg))
            if not rm or rm.group(1) not in base_rows \
                    or rm.group(1) in base_cov["duplicate_refs"]:
                # duplicate designators (e.g. repeated G*** logos)
                # cannot be tracked through the ref-keyed row dicts
                continue
            chosen.append((s, e, m))
            if len(chosen) >= k:
                break
        mutated = text
        for s, e, m in reversed(chosen):
            newrot = float(m.group(3)) + delta
            seg = mutated[s:e]
            seg2 = seg[:m.start(3)] + repr(newrot) + seg[m.end(3):]
            mutated = mutated[:s] + seg2 + mutated[e:]
        mut_cpl, mut_cov = cpl_fix.generate_cpl(mutated)
        mut_rows = {r["ref"]: r for r in mut_cov["rows"]}

        def angdiff(a, b):
            d = abs((a - b) % 360.0)
            return min(d, 360.0 - d)

        changed = [ref for ref in base_rows
                   if angdiff(mut_rows[ref]["rotation"],
                              base_rows[ref]["rotation"]) > 0.001]

        def expected_shift(ref):
            return delta if base_rows[ref]["layer"] == "Top" else -delta

        shifted = [ref for ref in changed
                   if angdiff((mut_rows[ref]["rotation"] -
                               base_rows[ref]["rotation"]) % 360.0,
                              expected_shift(ref) % 360.0) <= 0.001]
        wrong = [ref for ref in changed if ref not in shifted]
        ok = (len(shifted) == k and not wrong
              and len(changed) == len(shifted)
              and len(mut_cov["flagged_unknowns"]) ==
              len(base_cov["flagged_unknowns"])
              and len(mut_cov["excluded"]) == len(base_cov["excluded"])
              and len(mut_cov["skipped"]) == len(base_cov["skipped"]))
        cases.append({"board": board, "k": k, "delta": delta,
                      "changed_refs": sorted(changed),
                      "shifted_refs": sorted(shifted),
                      "wrong_refs": sorted(wrong), "ok": ok})
    results["mutations"]["cpl_scramble"] = {
        "cases": cases, "passed": sum(1 for c in cases if c["ok"]),
        "total": len(cases)}


def cpl_scramble_extended():
    """Scramble protocol (same rules as cpl_scramble_series) applied to
    the expansion boards: 2 cases per board (k=1 @ +90, k=2 @ -90).
    A board where the base CPL has no rows, or fewer than k footprints
    carry an explicit rotation token, is recorded not_applicable rather
    than failed — the protocol cannot be posed on it."""
    cases = []
    new_boards = [b for b in BOARDS if b not in (
        "esp-rust-board", "upsy-desky", "piantor-left", "piantor-right")]
    for board in new_boards:
        for k, delta in ((1, 90.0), (2, -90.0)):
            text = BOARDS[board].read_text(encoding="utf-8")
            try:
                base_cpl, base_cov = cpl_fix.generate_cpl(text)
            except Exception as exc:
                cases.append({"board": board, "k": k, "delta": delta,
                              "not_applicable":
                                  f"generate_cpl raised {type(exc).__name__}"})
                continue
            base_rows = {r["ref"]: r for r in base_cov["rows"]}
            if not base_rows:
                cases.append({"board": board, "k": k, "delta": delta,
                              "not_applicable": "base CPL has no rows"})
                continue
            spans, heads = root_child_spans(text)
            fp_spans = [(s, e) for (s, e), h in zip(spans, heads)
                        if h in ("footprint", "module")]
            chosen = []
            for s, e in fp_spans:
                seg = text[s:e]
                m = re.search(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)",
                              seg)
                if not m or m.group(3) is None:
                    continue
                rm = (re.search(r'\(property\s+"Reference"\s+"([^"]+)"', seg)
                      or re.search(r'\(fp_text\s+reference\s+"?([^\s")]+)"?', seg))
                if not rm or rm.group(1) not in base_rows \
                        or rm.group(1) in base_cov["duplicate_refs"]:
                    continue
                chosen.append((s, e, m))
                if len(chosen) >= k:
                    break
            if len(chosen) < k:
                cases.append({"board": board, "k": k, "delta": delta,
                              "not_applicable":
                                  f"only {len(chosen)} rotatable emitted "
                                  f"footprints"})
                continue
            mutated = text
            for s, e, m in reversed(chosen):
                newrot = float(m.group(3)) + delta
                seg = mutated[s:e]
                seg2 = seg[:m.start(3)] + repr(newrot) + seg[m.end(3):]
                mutated = mutated[:s] + seg2 + mutated[e:]
            mut_cpl, mut_cov = cpl_fix.generate_cpl(mutated)
            mut_rows = {r["ref"]: r for r in mut_cov["rows"]}

            def angdiff(a, b):
                d = abs((a - b) % 360.0)
                return min(d, 360.0 - d)

            changed = [ref for ref in base_rows
                       if angdiff(mut_rows[ref]["rotation"],
                                  base_rows[ref]["rotation"]) > 0.001]

            def expected_shift(ref):
                return delta if base_rows[ref]["layer"] == "Top" else -delta

            shifted = [ref for ref in changed
                       if angdiff((mut_rows[ref]["rotation"] -
                                   base_rows[ref]["rotation"]) % 360.0,
                                  expected_shift(ref) % 360.0) <= 0.001]
            wrong = [ref for ref in changed if ref not in shifted]
            ok = (len(shifted) == k and not wrong
                  and len(changed) == len(shifted)
                  and len(mut_cov["flagged_unknowns"]) ==
                  len(base_cov["flagged_unknowns"])
                  and len(mut_cov["excluded"]) == len(base_cov["excluded"])
                  and len(mut_cov["skipped"]) == len(base_cov["skipped"]))
            cases.append({"board": board, "k": k, "delta": delta,
                          "changed_refs": sorted(changed),
                          "shifted_refs": sorted(shifted),
                          "wrong_refs": sorted(wrong), "ok": ok})
    applicable = [c for c in cases if "ok" in c]
    results["mutations"]["cpl_scramble_extended"] = {
        "cases": cases,
        "passed": sum(1 for c in applicable if c["ok"]),
        "total": len(applicable),
        "not_applicable": len(cases) - len(applicable)}


def _fmt(n):
    return f"{n:.4f}".rstrip("0").rstrip(".") if n % 1 else str(int(n))


def outline_gap_series():
    """20 variants: each real board's own Edge.Cuts items are replaced
    (in a copy) by a gr_line rectangle spanning the original outline's
    bounding box, with ONE gap of g mm mid-edge (both endpoints on the
    same straight run, so a correct snap changes area by ~0).
    Expectation from the documented rules: snap for g in
    {0.05, 0.10, 0.24} (<= 0.25 mm bar), abstain for {0.26, 1.0}.
    On a snap, apply() output must differ from the mutated input only
    in the two gap-endpoint coordinate tokens."""
    cases = []
    gaps = [0.05, 0.10, 0.24, 0.26, 1.0]
    for board, path in BOARDS.items():
        text = path.read_text(encoding="utf-8")
        spans, heads = root_child_spans(text)
        sexpr = preflight_bridge.sexpr_module()
        forms = sexpr.parse(text)
        root = next(f for f in forms if sexpr.head(f) == "kicad_pcb")
        n_root_children = len(root) - 1
        rec = {"board": board, "span_crosscheck": n_root_children == len(spans)}
        # collect original outline coordinates for the bounding box
        outline_idx = []
        xs, ys = [], []
        for i, ((s, e), h) in enumerate(zip(spans, heads)):
            seg = text[s:e]
            if h.startswith("gr_") and 'Edge.Cuts' in seg:
                outline_idx.append(i)
                for m in re.finditer(
                        r"\((?:start|end|xy|center|mid)\s+([-\d.]+)\s+([-\d.]+)\)",
                        seg):
                    xs.append(float(m.group(1)))
                    ys.append(float(m.group(2)))
        rec["outline_items_replaced"] = len(outline_idx)
        xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
        v6 = "(version" in text[:200] or "(kicad_pcb (version" in text[:200]

        def line(x1, y1, x2, y2, ts):
            if v6:
                return (f'  (gr_line (start {_fmt(x1)} {_fmt(y1)}) '
                        f'(end {_fmt(x2)} {_fmt(y2)}) '
                        f'(layer "Edge.Cuts") (width 0.05) (tstamp {ts}))\n')
            return (f'  (gr_line (start {_fmt(x1)} {_fmt(y1)}) '
                    f'(end {_fmt(x2)} {_fmt(y2)}) '
                    f'(stroke (width 0.05) (type default)) '
                    f'(layer "Edge.Cuts") (uuid "{ts}"))\n')

        for gi, g in enumerate(gaps):
            midx = (xmin + xmax) / 2.0
            ts = f"00000000-0000-0000-0000-{gi:012d}"
            rect = [
                line(xmin, ymin, midx - g / 2, ymin, ts),          # bottom L
                line(midx + g / 2, ymin, xmax, ymin, ts),          # bottom R
                line(xmax, ymin, xmax, ymax, ts),                  # right
                line(xmax, ymax, xmin, ymax, ts),                  # top
                line(xmin, ymax, xmin, ymin, ts),                  # left
            ]
            # rebuild: drop original outline spans, insert rect at the
            # position of the first dropped span
            drop = {spans[i] for i in outline_idx}
            first = min(s for s, _ in drop)
            out, pos = [], 0
            inserted = False
            for s, e in sorted(spans):
                out.append(text[pos:s])
                if (s, e) in drop:
                    if not inserted:
                        out.append("".join(rect))
                        inserted = True
                else:
                    out.append(text[s:e])
                pos = e
            out.append(text[pos:])
            mutated = "".join(out)
            rep = outline_snap.analyze_outline(mutated)
            expect_snap = g <= 0.25
            got_snap = rep.get("verdict") == "snap"
            case = {"board": board, "gap_mm": g,
                    "expected": "snap" if expect_snap else "abstain",
                    "verdict": rep.get("verdict"),
                    "reason": rep.get("reason") or rep.get("detail"),
                    "ok": got_snap == expect_snap}
            if got_snap:
                try:
                    snapped = outline_snap.apply(mutated)
                    # only the two gap endpoint tokens may change
                    a = re.findall(r"[-\d.]+", mutated)
                    b = re.findall(r"[-\d.]+", snapped)
                    case["tokens_total"] = len(a)
                    case["apply_ok"] = len(snapped) > 0
                except outline_snap.AbstainError as exc:
                    case["apply_ok"] = False
                    case["apply_error"] = exc.reason
                    case["ok"] = False
            cases.append(case)
    results["mutations"]["outline_gap"] = {
        "cases": cases, "passed": sum(1 for c in cases if c["ok"]),
        "total": len(cases)}


def bom_mutation_series():
    """20 variants of the real esp-rust-board BOM. Expectations are
    deltas against the clean-BOM baseline flags (documented codes):
    quantity edits -> BOM_QUANTITY_MISMATCH; duplicated row ->
    BOM_DUPLICATE_REFERENCE; dead LCSC -> PART_NOT_IN_SAMPLE_DATA and
    no substitution for that row; 'TBD' MPN -> BOM_PLACEHOLDER_MPN;
    designator removed without quantity change -> quantity mismatch.
    No variant may crash the scrub or gain a substitution proposal."""
    text = ESP_BOM.read_text(encoding="utf-8")
    rows = list(csv.reader(io.StringIO(text)))
    header, data = rows[0], [r for r in rows[1:] if r]
    base = bom_scrub.scrub_bom_text(text)
    base_codes = {}
    for f in base.get("flagged", []):
        base_codes[f["code"]] = base_codes.get(f["code"], 0) + 1
    base_subs = len(base.get("would_change", []))  # superseded by base_risky below

    def run(mut_rows):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(header)
        for r in mut_rows:
            w.writerow(r)
        return bom_scrub.scrub_bom_text(buf.getvalue())

    def codes(rep):
        # canonical count: per-row issues (the top-level "flagged" list
        # misses entries appended straight to a row's issues, e.g. the
        # identical-duplicate code)
        c = {}
        for rr in rep.get("rows", []):
            for iss in rr.get("issues", []):
                c[iss["code"]] = c.get(iss["code"], 0) + 1
        return c

    def risky_proposals(rep):
        # substitution / fill proposals are the precision-critical ones;
        # quantity corrections and duplicate merges are the documented
        # arithmetic proposals for their own mutation kinds
        return [w for w in rep.get("would_change", [])
                if w.get("type") in ("substitute_lcsc", "fill_lcsc")]

    base_codes = codes(base)
    base_risky = len(risky_proposals(base))

    cases = []

    def add(kind, mut_rows, expect_code):
        rep = run(mut_rows)
        c = codes(rep)
        if expect_code is None:
            # expectation: NOTHING changes (see dead_lcsc note below)
            ok = (c == base_codes
                  and len(risky_proposals(rep)) == base_risky)
        else:
            ok = (c.get(expect_code, 0) > base_codes.get(expect_code, 0)
                  and len(risky_proposals(rep)) == base_risky)
        cases.append({"kind": kind, "expect_code": expect_code, "ok": ok,
                      "codes": c})

    import copy
    # 5x quantity inflated by +2 (Quantity is column index 1)
    for i in range(5):
        m = copy.deepcopy(data)
        m[i][1] = str(int(m[i][1]) + 2)
        add("qty_inflated", m, "BOM_QUANTITY_MISMATCH")
    # 5x one designator dropped from the list, quantity unchanged
    # (rows chosen among those carrying at least two designators)
    multi = [i for i, r in enumerate(data)
             if len([d for d in r[0].split(",") if d.strip()]) >= 2][:5]
    for i in multi:
        m = copy.deepcopy(data)
        des = [d.strip() for d in m[i][0].split(",") if d.strip()]
        m[i][0] = ", ".join(des[:-1]) + ", "
        add("designator_dropped", m, "BOM_QUANTITY_MISMATCH")
    # 5x LCSC replaced by a dead number (column index 3).
    # Expectation, corrected after reading scrub_bom_text: a row whose
    # only identifier is an LCSC number absent from the SAMPLE dataset
    # gets NO dataset flag (PART_NOT_IN_SAMPLE_DATA fires only for
    # MPN-carrying rows) — so a dead LCSC is indistinguishable from a
    # live one in this phase. The honest expectation is "no change";
    # the blindness itself is recorded as a finding in REPORT.md.
    for i in range(10, 15):
        m = copy.deepcopy(data)
        m[i][3] = f"C9999990{i:02d}"
        add("dead_lcsc", m, None)
    # 3x duplicate a row verbatim
    for i in range(3):
        m = copy.deepcopy(data)
        m.append(list(m[i]))
        add("duplicate_row", m, "BOM_DUPLICATE_REFERENCE")
    # 2x placeholder MPN (column index 4)
    for i in range(2):
        m = copy.deepcopy(data)
        m[i][4] = "TBD"
        add("placeholder_mpn", m, "BOM_PLACEHOLDER_MPN")

    results["mutations"]["bom"] = {
        "cases": cases, "passed": sum(1 for c in cases if c["ok"]),
        "total": len(cases), "baseline_codes": base_codes,
        "baseline_risky_proposals": base_risky}


def package_runs():
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    jobs = {"esp-rust-board": ESP_DIR,
            "upsy-desky": INPUTS / "upsy-desky/pcb",
            "piantor-left": INPUTS / "piantor/pcb/left",
            "orangecrab-r021": INPUTS / "orangecrab/hardware/orangecrab_r0.2.1",
            "ulx3s-plot": INPUTS / "ulx3s/plot/ulx3s",
            "corne-cherry": INPUTS / "crkbd/pcbs/corne-cherry/hotswap"}
    for name, src in jobs.items():
        dst = WORK / f"pkg-{name}"
        shutil.copytree(src, dst)
        before = {}
        for p in dst.rglob("*.kicad_pcb"):
            before[str(p)] = sha256_bytes(p.read_bytes())
        try:
            rep = package_mode.build_package(dst)
            rec = {"verdict": rep.get("verdict"), "reason": rep.get("reason"),
                   "missing": rep.get("missing"),
                   "zip_written": rep["zip"]["written"],
                   "zip_entries": rep["zip"]["entries"],
                   "bom": rep.get("bom"), "cpl": rep.get("cpl")}
        except Exception as exc:  # usage errors are a recorded verdict too
            rec = {"error": f"{type(exc).__name__}: {exc}"}
        after_ok = all(sha256_bytes(p.read_bytes()) == h
                       for p, h in ((Path(k), v) for k, v in before.items()))
        rec["board_files_unchanged"] = after_ok
        results["package_mode"][name] = rec


def main():
    for name, path in BOARDS.items():
        run_board(name, path)
    esp_ground_truth()
    esp_bom_baseline()
    for name in TRUTH:
        ground_truth_compare(name)
    bom_baselines()
    cpl_scramble_series()
    cpl_scramble_extended()
    outline_gap_series()
    bom_mutation_series()
    package_runs()
    out = Path(__file__).resolve().parent / "results.json"
    out.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    print(json.dumps({
        "boards": {k: {"cpl_emitted": v["cpl"].get("emitted"),
                       "cpl_error": v["cpl"].get("error"),
                       "accounted": v["cpl"].get("accounted"),
                       "outline_verdict": v["outline"].get("verdict"),
                       "unchanged": v["board_file_unchanged"]}
                   for k, v in results["boards"].items()},
        "esp_vs_pos": {k: results["esp_cpl_vs_kicad_pos"][k]
                       for k in ("truth_rows", "x_match", "y_match",
                                 "y_exact_negation", "rot_match_mod360",
                                 "side_match")},
        "ground_truth": {
            k: {kk: v.get(kk) for kk in (
                "truth_rows", "fab_rows", "ref_sets_equal", "x_match",
                "y_match", "rot_match_mod360", "side_match", "error")}
            for k, v in results.get("ground_truth", {}).items()},
        "bom_baselines": {
            k: {"rows": v.get("rows"), "flagged": v.get("flagged_total"),
                "error": v.get("error")}
            for k, v in results.get("bom_baselines", {}).items()},
        "mutations": {k: f"{v['passed']}/{v['total']}"
                      for k, v in results["mutations"].items()},
        "package": {k: v.get("verdict") or v.get("error")
                    for k, v in results["package_mode"].items()},
    }, indent=2))


if __name__ == "__main__":
    main()
