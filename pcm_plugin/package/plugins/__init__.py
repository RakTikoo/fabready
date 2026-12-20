"""FabReady — KiCad Action Plugin entry point (PCM package).

The in-KiCad front door for FabReady, the agentic layer over KiCad
Preflight. One engine, three front doors (CLI, agent, this plugin):
no fix logic lives in this file. `Run()` takes the open board's saved
file, hands it to `fabready_plugin.runner` (bundled next to this
file), which runs the installed `fabready` package's agent pipeline
on a snapshot copy — FIX-2 outline snap applied to a package copy
only, FIX-4 CPL generation, FIX-5 BOM scrub report-only, abstains
preserved with reasons — and shows the agent's report in a dialog.
The open board is never edited in place.

If FabReady is not installed, the dialog says so plainly, with the
`pip install fabready` command, instead of crashing (KiCad embeds
its own Python; the plugin probes for an interpreter that has
FabReady — see runner.py).

Per the official KiCad developer docs (PCB Python Bindings):
https://dev-docs.kicad.org/en/apis-and-binding/pcbnew/index.html

STATUS: NOT YET RUN INSIDE KICAD. The runner glue, report formatting,
not-installed path, metadata and zip builder are unit-tested headless
in the FabReady repo; an in-KiCad load test (install the built zip
via PCM, open a board, run from Tools -> External Plugins) is still
owed — no KiCad installation was reachable from the build
environment. Nothing here claims otherwise. See ../../README.md.
"""

import os
import sys

try:
    import pcbnew
except ImportError:  # imported outside KiCad (e.g. by the test suites)
    pcbnew = None


if pcbnew is not None:

    class FabReadyAction(pcbnew.ActionPlugin):
        def defaults(self):
            self.name = "FabReady"
            self.category = "Fix & package"
            self.description = (
                "Fix & Package the open board with FabReady: provable "
                "mechanical fixes applied to a package copy (never in "
                "place), JLCPCB CPL, BOM scrub report — one report "
                "before you order.")
            self.show_toolbar_button = True
            self.icon_file_name = os.path.join(
                os.path.dirname(__file__), "icon.png")

        def Run(self):
            import wx

            board = pcbnew.GetBoard()
            if board is None:
                wx.MessageBox("No board is open.", "FabReady",
                              wx.OK | wx.ICON_WARNING)
                return
            board_file = board.GetFileName()
            if not board_file:
                wx.MessageBox(
                    "This board has never been saved. Save it first "
                    "(Ctrl+S) — FabReady runs on the saved board file.",
                    "FabReady", wx.OK | wx.ICON_WARNING)
                return
            plugin_dir = os.path.dirname(os.path.abspath(__file__))
            if plugin_dir not in sys.path:
                sys.path.insert(0, plugin_dir)
            from fabready_plugin.runner import run_on_board

            result = run_on_board(board_file)
            dlg = wx.Dialog(None, title="FabReady — report",
                            size=(760, 560))
            sizer = wx.BoxSizer(wx.VERTICAL)
            sizer.Add(wx.TextCtrl(dlg, value=result["text"],
                                  style=wx.TE_MULTILINE | wx.TE_READONLY
                                  | wx.HSCROLL),
                      1, wx.EXPAND | wx.ALL, 8)
            dlg.SetSizer(sizer)
            dlg.ShowModal()
            dlg.Destroy()

    FabReadyAction().register()
