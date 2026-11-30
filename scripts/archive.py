#!/usr/bin/env python3
"""Discover and preserve TiVo firmware from public distribution manifests."""
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CATALOG = Path("data/catalog.json")
BASE = "http://hserver-tp2.tivoservice.com:8080/TIVO_US/static/SwSystem/"


def releases():
    return json.loads(CATALOG.read_text())["releases"]


def discover():
    known = {item["version"]: item for item in releases()}
    families = {}
    for name in known:
        base, target = name.split("-", 1)
        match = re.fullmatch(r"(.*?(?:\.v|\.RC|\.V|\.B))(\d+)", base)
        if match:
            series, revision = match.groups()
            family = families.setdefault(series, {"latest": 0, "targets": set()})
            family["latest"] = max(family["latest"], int(revision))
            family["targets"].add(target)

    for series, family in sorted(families.items()):
        for number in range(1, family["latest"] + 2):
            for target in sorted(family["targets"]):
                name = f"{series}{number}-{target}"
                if name in known:
                    continue
                url = f"{BASE}{name}/manifest.txt.gz"
                try:
                    with urllib.request.urlopen(
                        urllib.request.Request(url, method="HEAD"), timeout=30
                    ) as response:
                        if response.status != 200:
                            continue
                except urllib.error.HTTPError as exc:
                    if exc.code == 404:
                        continue
                    raise

                compressed = urllib.request.urlopen(url, timeout=30).read()
                body = gzip.decompress(compressed).decode("ascii")
                version = re.search(r"(?m)^version (\S+)$", body)
                if not version or version.group(1) != name:
                    raise ValueError(f"Unexpected firmware manifest at {url}")

                platforms = sorted({
                    code
                    for group in re.findall(
                        r"(?m)^([A-Z0-9]{3,4}(?:,[A-Z0-9]{3,4})*)\s+\{$", body
                    )
                    for code in group.split(",")
                })
                files = []
                for match in re.finditer(
                    r"(?ms)^ {4}([^\s{}]+)\s+\{\s*\n(.*?)^ {4}\}", body
                ):
                    filename, block = match.groups()
                    if filename == "manifest.txt.gz":
                        continue
                    fields = dict(re.findall(r"(?m)^\s+([a-z]+)\s+([^\s{}]+)", block))
                    item = {"name": filename, "bytes": int(fields["xsize"]) if fields.get("xsize") else None}
                    digest = fields.get("sha")
                    if digest:
                        if re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                            item["sha256_decompressed"] = digest.lower()
                        else:
                            item["manifest_digest"] = digest
                    files.append(item)
                if not platforms or not files:
                    raise ValueError(f"Unrecognized firmware manifest at {url}")

                known[name] = {
                    "version": name,
                    "manifest": url,
                    "manifest_sha256": hashlib.sha256(compressed).hexdigest(),
                    "platforms": platforms,
                    "files": files,
                }
                print(f"Discovered {name}: {len(files)} files", flush=True)

    updated = sorted(known.values(), key=lambda item: item["version"])
    if updated != releases():
        CATALOG.write_text(json.dumps({"releases": updated}, separators=(",", ":")) + "\n")


def sha256(path, compressed=False):
    digest = hashlib.sha256()
    opener = gzip.open if compressed else open
    with opener(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def archive(base):
    repo = os.environ["GITHUB_REPOSITORY"]
    tag = f"firmware-{base}"
    if subprocess.run(
        ["gh", "release", "view", tag, "--repo", repo],
        capture_output=True,
    ).returncode:
        subprocess.run(
            ["gh", "release", "create", tag, "--repo", repo,
             "--title", f"TiVo firmware {base}",
             "--notes", "Firmware downloaded automatically from the official TiVo distribution CDN."],
            check=True,
        )

    existing = subprocess.run(
        ["gh", "release", "view", tag, "--repo", repo, "--json", "assets"],
        capture_output=True, text=True, check=True,
    )
    assets = {a["name"]: a["size"] for a in json.loads(existing.stdout)["assets"]}

    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as temp:
        for release in releases():
            if release["version"].split("-", 1)[0] != base:
                continue
            files = [{
                "name": "manifest.txt.gz",
                "url": release["manifest"],
                "sha256_wire": release.get("manifest_sha256"),
            }]
            files += [
                {**item, "url": release["manifest"].rsplit("/", 1)[0] + "/" +
                 urllib.parse.quote(item["name"])}
                for item in release["files"]
            ]
            for item in files:
                filename = item["name"]
                if Path(filename).name != filename:
                    raise ValueError(f"Invalid firmware filename: {filename}")
                asset = f'{release["version"]}--{filename}'
                if asset in assets and (
                    item.get("bytes") is None or assets[asset] == item["bytes"]
                ):
                    continue

                path = Path(temp) / asset
                try:
                    with urllib.request.urlopen(item["url"], timeout=60) as response:
                        with path.open("wb") as out:
                            shutil.copyfileobj(response, out)
                except urllib.error.HTTPError as exc:
                    if exc.code == 404:
                        print(f"Missing from source: {item['url']}", flush=True)
                        continue
                    raise

                size = path.stat().st_size
                if item.get("bytes") is not None and size != item["bytes"]:
                    raise ValueError(f"Wrong download size for {asset}: {size}")
                if item.get("sha256_wire") and sha256(path) != item["sha256_wire"]:
                    raise ValueError(f"Manifest changed at {item['url']}")
                if item.get("sha256_decompressed"):
                    actual = sha256(path, compressed=filename.endswith((".gz", ".tgz")))
                    if actual != item["sha256_decompressed"]:
                        raise ValueError(f"Firmware checksum mismatch for {asset}")

                subprocess.run(
                    ["gh", "release", "upload", tag, str(path), "--repo", repo,
                     "--clobber"], check=True,
                )
                print(f"Archived {asset} ({size} bytes)", flush=True)
                path.unlink()


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "discover":
        discover()
    elif command == "versions":
        print(json.dumps(sorted({
            item["version"].split("-", 1)[0] for item in releases()
        })))
    elif command == "archive":
        archive(sys.argv[2])
    else:
        raise SystemExit(f"Unknown command: {command}")
