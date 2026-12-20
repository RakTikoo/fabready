"""FabReady plugin support package (bundled inside the PCM package).

Only `runner` lives here: the KiCad-independent glue that locates an
installed FabReady and runs its agent pipeline. It imports nothing
from KiCad (no pcbnew, no wx) and is unit-tested headless by the
FabReady repo's test suite. The Action Plugin itself is the sibling
`__init__.py` one level up.
"""
