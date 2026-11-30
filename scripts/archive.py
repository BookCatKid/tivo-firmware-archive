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
RESTORES = Path("data/restores.json")
RELEASE_FILE_LIMIT = 2 * 1024**3


def releases():
    return json.loads(CATALOG.read_text())["releases"]


def restores():
    return json.loads(RESTORES.read_text())["images"]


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
    downloads = []
    if base.startswith("restore-"):
        record = next(item for item in restores() if item["id"] == base)
        tag = base
        title = f'TiVo community restore: {record["name"]}'
        notes = f'Community restore/backup (not an official OTA): {record["url"]}'
        filename = re.sub(r"[^A-Za-z0-9._-]+", "-", record["name"])
        downloads.append((f"{base}--{filename}", record))
    else:
        tag = f"firmware-{base}"
        title = f"TiVo firmware {base}"
        notes = "Firmware downloaded automatically from the official TiVo distribution CDN."
        for record in releases():
            if record["version"].split("-", 1)[0] != base:
                continue
            downloads.append((
                f'{record["version"]}--manifest.txt.gz',
                {"url": record["manifest"], "sha256_wire": record.get("manifest_sha256")},
            ))
            for item in record["files"]:
                if Path(item["name"]).name != item["name"]:
                    raise ValueError(f'Invalid filename: {item["name"]}')
                downloads.append((
                    f'{record["version"]}--{item["name"]}',
                    {**item, "url": record["manifest"].rsplit("/", 1)[0] + "/" +
                     urllib.parse.quote(item["name"])},
                ))

    if subprocess.run(
        ["gh", "release", "view", tag, "--repo", repo], capture_output=True
    ).returncode:
        subprocess.run(
            ["gh", "release", "create", tag, "--repo", repo,
             "--title", title, "--notes", notes], check=True,
        )
    response = subprocess.run(
        ["gh", "release", "view", tag, "--repo", repo, "--json", "assets"],
        capture_output=True, text=True, check=True,
    )
    existing = {item["name"]: item["size"] for item in json.loads(response.stdout)["assets"]}

    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as temp:
        for asset, item in downloads:
            expected = item.get("bytes")
            if expected is not None and expected > RELEASE_FILE_LIMIT:
                print(f"Exceeds GitHub Release file limit: {item['url']}", flush=True)
                continue
            if asset in existing and (expected is None or existing[asset] == expected):
                continue
            path = Path(temp) / asset
            try:
                with urllib.request.urlopen(item["url"], timeout=60) as source:
                    with path.open("wb") as out:
                        shutil.copyfileobj(source, out)
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    print(f"Missing from source: {item['url']}", flush=True)
                    continue
                raise

            size = path.stat().st_size
            if expected is not None and size != expected:
                raise ValueError(f"Wrong download size for {asset}: {size}")
            if item.get("sha256_wire") and sha256(path) != item["sha256_wire"]:
                raise ValueError(f"Source checksum mismatch: {asset}")
            if item.get("sha256_decompressed"):
                actual = sha256(path, compressed=asset.endswith((".gz", ".tgz")))
                if actual != item["sha256_decompressed"]:
                    raise ValueError(f"Decompressed checksum mismatch: {asset}")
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
        bases = {item["version"].split("-", 1)[0] for item in releases()}
        bases.update(item["id"] for item in restores() if item["bytes"] <= RELEASE_FILE_LIMIT)
        print(json.dumps(sorted(bases)))
    elif command == "archive":
        archive(sys.argv[2])
    else:
        raise SystemExit(f"Unknown command: {command}")
