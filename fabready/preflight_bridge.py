"""Bridge to the KiCad Preflight engine — reuse, never modify, never fork.

FabReady depends on Preflight as its checking engine (SPEC.md §2). This
module locates a Preflight source tree, in order:

1. ``$FABREADY_PREFLIGHT_SRC`` (explicit path to a Preflight checkout)
2. an installed ``preflight`` package importable on ``sys.path``
3. the known sibling checkout ``~/workspace/agentic-spikes/kicad-preflight-src``

The located engine must be kicad-preflight >= 0.7.1 — the floor
``pyproject.toml`` declares. An older tree is refused with the version
it actually carries named in the error, never silently used: the
sibling checkout above sat at 0.6.0 for weeks while the declared floor
was 0.7.1, and parser/check behaviour differs across that gap.

The parser modules (BOM CSV parsing and header aliases, the
placeholder-MPN set, the S-expression parser) load eagerly; the check
engine itself (``preflight.engine``) loads lazily via
:func:`engine_module`, only for callers that run checks (chain mode).
If no location yields a usable engine, :class:`BridgeUnavailable` is
raised with a user-readable message — callers turn that into a clean
usage error, never a traceback and never a home-grown fallback parser.
"""

import importlib
import os
import sys
from pathlib import Path

_DEFAULT_SRC = Path.home() / "workspace" / "agentic-spikes" / "kicad-preflight-src"

MIN_PREFLIGHT_VERSION = (0, 7, 1)


class BridgeUnavailable(RuntimeError):
    """No usable KiCad Preflight engine could be located/imported."""


_cache = {}


def _version_tuple(text):
    parts = []
    for piece in str(text).split("."):
        digits = ""
        for ch in piece:
            if ch.isdigit():
                digits += ch
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _drop_preflight_modules():
    """Forget any partially/wholly imported preflight package so the
    next candidate location is judged on its own files, not on modules
    an earlier (rejected) candidate already loaded."""
    for name in [n for n in sys.modules
                 if n == "preflight" or n.startswith("preflight.")]:
        del sys.modules[name]


def _load():
    if "bom" in _cache:
        return _cache
    candidates = []
    env = os.environ.get("FABREADY_PREFLIGHT_SRC")
    if env:
        candidates.append(Path(env).expanduser())
    candidates.append(None)  # plain import (installed package)
    candidates.append(_DEFAULT_SRC)
    errors = []
    for cand in candidates:
        inserted = False
        try:
            if cand is not None:
                if not (cand / "preflight" / "bom.py").exists():
                    errors.append(f"{cand}: no preflight/bom.py there")
                    continue
                if str(cand) not in sys.path:
                    sys.path.insert(0, str(cand))
                    inserted = True
            _drop_preflight_modules()
            package = importlib.import_module("preflight")
            version = _version_tuple(getattr(package, "__version__", "0"))
            if version < MIN_PREFLIGHT_VERSION:
                errors.append(
                    f"{cand or 'installed package'}: kicad-preflight "
                    f"{getattr(package, '__version__', '?')} is older "
                    f"than the required "
                    f"{'.'.join(map(str, MIN_PREFLIGHT_VERSION))}")
                _drop_preflight_modules()
                if inserted:
                    sys.path.remove(str(cand))
                continue
            bom = importlib.import_module("preflight.bom")
            bomchecks = importlib.import_module("preflight.bomchecks")
            sexpr = importlib.import_module("preflight.sexpr")
        except Exception as exc:  # untrusted location: any failure = try next
            errors.append(f"{cand or 'installed package'}: {exc}")
            _drop_preflight_modules()
            if inserted and str(cand) in sys.path:
                sys.path.remove(str(cand))
            continue
        _cache.update(bom=bom, bomchecks=bomchecks, sexpr=sexpr,
                      version=".".join(map(str, version)),
                      source=str(cand) if cand else "installed package")
        return _cache
    raise BridgeUnavailable(
        "KiCad Preflight engine not found (kicad-preflight >= "
        + ".".join(map(str, MIN_PREFLIGHT_VERSION))
        + " required). Set FABREADY_PREFLIGHT_SRC to a kicad-preflight "
          "checkout. Tried: " + "; ".join(errors))


def bom_module():
    return _load()["bom"]


def placeholder_mpns():
    """Preflight's placeholder-MPN set (bomchecks.PLACEHOLDER_MPNS)."""
    return set(_load()["bomchecks"].PLACEHOLDER_MPNS)


def sexpr_module():
    return _load()["sexpr"]


def source_description():
    return _load()["source"]


def engine_version():
    """Version string of the located Preflight engine (e.g. "0.7.2")."""
    return _load()["version"]


def engine_module():
    """Preflight's check engine (``preflight.engine``), loaded lazily.

    Same location and version floor as the parser modules — the engine
    that runs here is the one :func:`_load` already accepted, never a
    second search. Raises :class:`BridgeUnavailable` when no usable
    engine exists or the engine module itself fails to import.
    """
    if "engine" not in _cache:
        _load()
        try:
            _cache["engine"] = importlib.import_module("preflight.engine")
        except Exception as exc:
            raise BridgeUnavailable(
                f"KiCad Preflight check engine could not be imported "
                f"from {_cache['source']}: {exc}") from exc
    return _cache["engine"]
