"""FabReady CLI.

    python -m fabready bom-scrub BOM.csv [--dataset PATH] [--json PATH]
    python -m fabready cpl BOARD.kicad_pcb [--offsets PATH]
                           [--out CPL.csv] [--json PATH]
    python -m fabready outline-snap BOARD.kicad_pcb
                           [--out NEW.kicad_pcb] [--json PATH]
    python -m fabready package PROJECT_DIR [--out ZIP] [--json PATH]
    python -m fabready chain PROJECT_DIR [--out DIR] [--json PATH]
    python -m fabready quotes BOM.csv QUOTE.csv QUOTE.csv [--boards N]
                           [--json PATH]

Exit codes follow Preflight's convention: 0 = ran (findings are data,
not failures), 3 = usage error (unreadable input, missing engine,
--out naming the input board). Nothing here makes a network call or
edits a file in place: bom-scrub is report-only, cpl writes only the
new CPL file named by --out (or stdout), and outline-snap without
--out is report-only — with --out it writes the snapped copy only on
a snap verdict, and refuses an --out that names the input board.
package writes its zip only on a "ready" verdict; incomplete and
abstain verdicts write only the package report. chain runs the
SPEC §1 flow (Preflight check -> provable fixes on a copy ->
Preflight re-check -> package + gerber-mode validation) and writes
only its combined report plus package mode's reports; over a
standing Preflight BLOCK it writes no zip at all.
"""

import argparse
import json
import sys
from pathlib import Path

from . import agent as agent_mode
from . import chain as chain_mode
from . import package as package_mode
from . import preflight_bridge
from . import quotes as quotes_mode
from .fixes import bom_scrub, cpl_fix, outline_snap


class _Parser(argparse.ArgumentParser):
    """Usage errors exit 3 (Preflight's convention), not argparse's 2."""

    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"fabready: usage error: {message}", file=sys.stderr)
        raise SystemExit(3)


def _write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")


def _outline_snap(args):
    if args.out and Path(args.out).resolve() == Path(args.pcb).resolve():
        print("fabready: usage error: outline-snap --out must not name "
              "the input board (never edits in place)", file=sys.stderr)
        return 3
    # Bytes in, bytes out: the snapped copy must preserve the input's
    # line endings exactly (CRLF boards stay CRLF) — read_text /
    # write_text would silently translate them (adversarial review M1).
    text = Path(args.pcb).read_bytes().decode("utf-8")
    report = outline_snap.analyze_outline(text)
    written = False
    edited = None
    if args.out and report["verdict"] == "snap":
        try:
            edited = outline_snap.apply(text)
        except outline_snap.AbstainError as exc:
            # Tokens unlocatable / verify failed after a snap
            # verdict: abstain honestly, write nothing.
            report = exc.report or report
            report = {**report, "verdict": "abstain",
                      "reason": exc.reason, "edits": []}
    sys.stdout.write(outline_snap.render_text(report))
    if args.out:
        if edited is not None:
            Path(args.out).write_bytes(edited.encode("utf-8"))
            written = True
        if written:
            print(f"Snapped board written to {args.out} "
                  f"(input {args.pcb} untouched)")
        else:
            print(f"No file written to {args.out} "
                  f"(verdict: {report['verdict']})")
    else:
        print("Report only — no file written "
              "(pass --out NEW.kicad_pcb to write the snapped copy)")
    if args.json:
        _write_json(args.json, {**report,
                                "output": {"path": args.out,
                                           "written": written}})
    return 0


def main(argv=None):
    parser = _Parser(prog="fabready")
    sub = parser.add_subparsers(dest="command", required=True)

    p_bom = sub.add_parser("bom-scrub", help="FIX-5 BOM scrub (report-only)")
    p_bom.add_argument("bom")
    p_bom.add_argument("--dataset", default=None,
                       help="SAMPLE fixture dataset JSON (default: bundled)")
    p_bom.add_argument("--json", default=None, help="also write JSON report here")

    p_cpl = sub.add_parser("cpl", help="FIX-4 generate JLCPCB CPL")
    p_cpl.add_argument("pcb")
    p_cpl.add_argument("--offsets", default=None,
                       help="rotation offset table (default: fabready/data/cpl_offsets.json)")
    p_cpl.add_argument("--out", default=None, help="write CPL CSV here (default: stdout)")
    p_cpl.add_argument("--json", default=None, help="also write coverage JSON here")

    p_snap = sub.add_parser(
        "outline-snap",
        help="FIX-2 snap a single small Edge.Cuts outline gap "
             "(report-only without --out)")
    p_snap.add_argument("pcb")
    p_snap.add_argument("--out", default=None,
                        help="write snapped board copy here (snap verdict "
                             "only; must differ from the input board)")
    p_snap.add_argument("--json", default=None, help="also write JSON report here")

    p_agent = sub.add_parser(
        "agent",
        help="agent run: snapshot, apply provable fixes to a package "
             "copy, report (no changes -> applies nothing)")
    p_agent.add_argument("project", help="KiCad project directory")
    p_agent.add_argument("--out", default=None,
                         help="output directory (default: <project>/fabready-out)")

    p_watch = sub.add_parser(
        "watch",
        help="poll the project and re-run the agent cycle when board "
             "files change (Ctrl-C stops)")
    p_watch.add_argument("project", help="KiCad project directory")
    p_watch.add_argument("--out", default=None,
                         help="output directory (default: <project>/fabready-out)")
    p_watch.add_argument("--interval", type=float, default=5.0,
                         help="poll interval in seconds (default: 5)")

    p_pkg = sub.add_parser(
        "package",
        help="assemble + validate the orderable fab package zip from "
             "the project's existing Gerbers/drill, a generated CPL "
             "and the project BOM (zip written only on a 'ready' "
             "verdict; FabReady does not generate Gerbers)")
    p_pkg.add_argument("project", help="KiCad project directory")
    p_pkg.add_argument("--out", default=None,
                       help="write the zip here (default: "
                            "<project>/fabready-out/<board>-fab-package.zip)")
    p_pkg.add_argument("--json", default=None, help="also write JSON report here")

    p_chain = sub.add_parser(
        "chain",
        help="the SPEC §1 flow in one run: Preflight check, provable "
             "fixes on a project copy, Preflight re-check, then "
             "package + gerber-mode validation — one combined report "
             "(chain_report.json/.txt); no zip is written while "
             "Preflight BLOCKs")
    p_chain.add_argument("project", help="KiCad project directory")
    p_chain.add_argument("--out", default=None,
                         help="output directory (default: "
                              "<project>/fabready-out)")
    p_chain.add_argument("--json", default=None,
                         help="also write the JSON report here")

    p_quotes = sub.add_parser(
        "quotes",
        help="compare supplier quote/cart files (LCSC, DigiKey, "
             "Mouser exports) against the BOM: per-line prices as "
             "given in the files, cheapest marked, missing lines and "
             "substituted part numbers flagged (report-only, "
             "docs/QUOTES_SPEC.md)")
    p_quotes.add_argument("bom")
    p_quotes.add_argument("quote_files", nargs="+",
                          help="two or more supplier quote files, "
                               "each from a different supplier "
                               "(identified by content, not filename)")
    p_quotes.add_argument("--boards", type=int, default=1,
                          help="boards to build (quantities needed = "
                               "BOM quantity x boards; default: 1)")
    p_quotes.add_argument("--json", default=None, help="also write JSON report here")

    args = parser.parse_args(argv)
    try:
        if args.command == "agent":
            report = agent_mode.run_agent(args.project, out_dir=args.out)
            sys.stdout.write(agent_mode.render_text(report))
        elif args.command == "watch":
            return agent_mode.watch(args.project, out_dir=args.out,
                                    interval=args.interval)
        elif args.command == "package":
            report = package_mode.build_package(args.project,
                                                out_zip=args.out)
            sys.stdout.write(package_mode.render_text(report))
            if args.json:
                _write_json(args.json, report)
        elif args.command == "chain":
            report = chain_mode.run_chain(args.project,
                                          out_dir=args.out)
            sys.stdout.write(chain_mode.render_text(report))
            if args.json:
                _write_json(args.json, report)
        elif args.command == "quotes":
            report = quotes_mode.compare_quote_files(
                args.bom, args.quote_files, boards=args.boards)
            sys.stdout.write(quotes_mode.render_text(report))
            if args.json:
                _write_json(args.json, report)
        elif args.command == "bom-scrub":
            dataset = bom_scrub.load_sample_dataset(args.dataset) if args.dataset else None
            report = bom_scrub.scrub_bom_file(args.bom, dataset=dataset)
            sys.stdout.write(bom_scrub.render_text(report))
            if args.json:
                _write_json(args.json, report)
        elif args.command == "outline-snap":
            return _outline_snap(args)
        else:
            cpl_text, coverage = cpl_fix.generate_cpl_file(
                args.pcb, offsets_path=args.offsets)
            if args.out:
                Path(args.out).write_text(cpl_text, encoding="utf-8")
            else:
                sys.stdout.write(cpl_text)
            sys.stdout.write(cpl_fix.render_coverage_text(coverage))
            if args.json:
                _write_json(args.json, coverage)
    except (OSError, ValueError, preflight_bridge.BridgeUnavailable) as exc:
        print(f"fabready: usage error: {exc}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
