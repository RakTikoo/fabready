#!/usr/bin/env python3
"""Build the KiCad PCM package for FabReady.

Mirrors kicad-preflight's pcm/build_pcm.py (the structure that passed
PCM review, MR!791, merged 2026-12-19), with one deliberate
difference: the zip does NOT bundle the FabReady engine. The plugin
is a front door that calls the installed `fabready` package (PyPI),
so the code that runs inside KiCad is always the user's installed,
versioned engine — never a stale copy frozen into a zip.

Produces, under pcm_plugin/dist/ (gitignored):
  * com.github.RakTikoo.fabready-<version>.zip — the package archive
    (metadata.json WITHOUT download_* keys, per the official addons
    guide: a file cannot carry its own hash). The zip is built
    reproducibly: sorted entries, fixed timestamps — two builds of
    the same tree produce byte-identical archives.
  * metadata-submission.json — the metadata WITH download_sha256 /
    download_size / install_size / download_url filled in; this is
    the file a merge request to https://gitlab.com/kicad/addons/metadata
    would carry, IF AND WHEN Rakshit approves a submission. Building
    it submits nothing.
  * repository.json + packages.json — a self-hosted third-party PCM
    repository pair, for the same future, separately approved step.

Usage: python3 pcm_plugin/build_pcm.py [--download-base URL] [--dist DIR]
Does NOT upload or submit anything anywhere.
"""

import argparse
import datetime
import hashlib
import json
import shutil
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).parent
PKG = HERE / "package"
IDENTIFIER = "com.github.RakTikoo.fabready"
FIXED_DATE = (1980, 1, 1, 0, 0, 0)  # zip epoch: reproducible archives


def build(dist, download_base):
    meta = json.loads((PKG / "metadata.json").read_text(encoding="utf-8"))
    version = meta["versions"][0]["version"]
    if dist.exists():
        shutil.rmtree(dist)
    stage = dist / "stage"
    shutil.copytree(PKG / "plugins", stage / "plugins",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(PKG / "resources", stage / "resources")
    shutil.copy2(PKG / "metadata.json", stage / "metadata.json")

    zip_name = f"{IDENTIFIER}-{version}.zip"
    zip_path = dist / zip_name
    install_size = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                install_size += path.stat().st_size
                info = zipfile.ZipInfo(str(path.relative_to(stage)),
                                       date_time=FIXED_DATE)
                info.external_attr = 0o644 << 16
                zf.writestr(info, path.read_bytes())
    blob = zip_path.read_bytes()
    sha = hashlib.sha256(blob).hexdigest()

    download_url = f"{download_base}/v{version}/{zip_name}"
    submission = json.loads(json.dumps(meta))
    submission["versions"][0].update({
        "download_sha256": sha,
        "download_size": len(blob),
        "download_url": download_url,
        "install_size": install_size,
    })
    (dist / "metadata-submission.json").write_text(
        json.dumps(submission, indent=4) + "\n", encoding="utf-8")

    # packages.json is a PackageArray object ({"packages": [...]}) per
    # the official v2 schema — a bare array is rejected by PCM.
    packages_blob = (json.dumps({"packages": [submission]}, indent=4)
                     + "\n").encode("utf-8")
    (dist / "packages.json").write_bytes(packages_blob)
    # repository.json must carry the required "packages" resource
    # pointing at packages.json (schema v2: Repository requires name +
    # packages; the resource requires url + update_timestamp).
    now = int(time.time())
    (dist / "repository.json").write_text(json.dumps({
        "$schema": "https://go.kicad.org/pcm/schemas/v2",
        "name": "FabReady (third-party)",
        "description": "Self-hosted repository for FabReady, used until "
                       "the official PCM listing lands.",
        "maintainer": meta["author"],
        "packages": {
            "url": f"{download_base}/v{version}/packages.json",
            "sha256": hashlib.sha256(packages_blob).hexdigest(),
            "update_timestamp": now,
            "update_time_utc": datetime.datetime.fromtimestamp(
                now, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        },
    }, indent=4) + "\n", encoding="utf-8")
    return zip_path, len(blob), sha, install_size, download_url


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--download-base",
                    default="https://github.com/RakTikoo/fabready"
                            "/releases/download")
    ap.add_argument("--dist", default=None,
                    help="output directory (default: pcm_plugin/dist)")
    args = ap.parse_args(argv)
    dist = Path(args.dist) if args.dist else HERE / "dist"
    zip_path, size, sha, install_size, url = build(dist, args.download_base)
    print(f"Built {zip_path} ({size} bytes, sha256 {sha[:16]}…)")
    print(f"Install size {install_size} bytes; download URL {url}")
    print("Nothing was uploaded or submitted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
