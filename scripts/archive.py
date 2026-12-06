#!/usr/bin/env python3
"""Discover and archive publicly available TiVo firmware."""
import gzip
import hashlib
import http.client
import json
import os
import re
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import zip_longest
from pathlib import Path

import archive_inventory
import discover_active
import discover_historical
import discover_legacy
import extract_remote
import inspect_updater
import sync_evidence

DATA = Path("data")
CATALOG = DATA / "catalog.json"
RESTORES = DATA / "restores.json"
MFS = DATA / "mfs-modules.json"
MISSING = DATA / "unavailable.json"
RELEASE_FILE_LIMIT = 2 * 1024**3



class WindDown(Exception):
    pass


class RateLimited(Exception):
    pass


def check_time(deadline):
    if time.monotonic() >= deadline:
        raise WindDown


def github(*args):
    result = subprocess.run(["gh", *args], capture_output=True, text=True)
    if result.returncode:
        error = result.stderr or result.stdout
        if "rate limit exceeded" in error.lower() or "secondary rate limit" in error.lower():
            raise RateLimited(error)
        raise RuntimeError(error)
    return result.stdout


def wait_for_quota(deadline):
    try:
        request = urllib.request.Request(
            "https://api.github.com/rate_limit",
            headers={
                "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
                "Accept": "application/vnd.github+json",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            reset = json.load(response)["resources"]["core"]["reset"]
        seconds = max(reset - time.time() + 5, 5)
    except (OSError, ValueError, KeyError):
        seconds = 60
    remaining = deadline - time.monotonic()
    if remaining > 0:
        print(f"GitHub API quota reached; resuming after reset in {seconds:.0f}s", flush=True)
        time.sleep(min(seconds, remaining))


def save_evidence(force=False):
    sync_evidence.publish(DATA, force)


def read(name, field):
    return json.loads((DATA / name).read_text())[field]


def bundle_names(name):
    for suffix in (".signed.bdl.tgz", ".unsigned.bdl.tgz"):
        if name.endswith(suffix):
            other = ".unsigned.bdl.tgz" if suffix == ".signed.bdl.tgz" else ".signed.bdl.tgz"
            return (name, name.removesuffix(suffix) + other)
    return (name,)


def resolve_official_bundles(known, deadline, errors=None, probed=None):
    if errors is None:
        errors = {}
    for record in known.values():
        for item in record["files"]:
            candidates = bundle_names(item["name"])
            if len(candidates) == 1:
                continue
            found = {entry["name"]: entry for entry in item.get("cdn", [])}
            changed = item.get("cdn_changed", {})
            for name in candidates:
                check_time(deadline)
                url = record["manifest"].rsplit("/", 1)[0] + "/" + urllib.parse.quote(name)
                if probed is not None and url in probed:
                    continue
                try:
                    with urllib.request.urlopen(
                        urllib.request.Request(url, method="HEAD"), timeout=30
                    ) as response:
                        size = int(response.headers["Content-Length"])
                except urllib.error.HTTPError as exc:
                    if exc.code == 404:
                        errors.pop(url, None)
                        changed.pop(name, None)
                        if probed is not None:
                            probed.add(url)
                        continue
                    errors[url] = str(exc)
                    continue
                except (OSError, ValueError) as exc:
                    errors[url] = str(exc)
                    continue
                errors.pop(url, None)
                if probed is not None:
                    probed.add(url)
                if name in found and found[name]["bytes"] != size:
                    changed[name] = size
                    print(f"Original CDN bundle size changed: {url} ({found[name]['bytes']} -> {size})", flush=True)
                else:
                    changed.pop(name, None)
                    found[name] = {"name": name, "bytes": size}
            if found:
                item["cdn"] = [found[name] for name in candidates if name in found]
            if changed:
                item["cdn_changed"] = changed
            else:
                item.pop("cdn_changed", None)


def parse_manifest(version, url, compressed):
    body = gzip.decompress(compressed).decode("ascii")
    found = re.search(r"(?m)^version (\S+)$", body)
    if not found or found.group(1) != version:
        raise ValueError(f"Unexpected firmware manifest: {url}")
    platforms = sorted({code for group in re.findall(
        r"(?m)^([A-Z0-9]{3,4}(?:,[A-Z0-9]{3,4})*)\s+\{$", body
    ) for code in group.split(",")})
    files = []
    for match in re.finditer(r"(?ms)^ {4}([^\s{}]+)\s+\{\s*\n(.*?)^ {4}\}", body):
        name, block = match.groups()
        if name == "manifest.txt.gz":
            continue
        fields = dict(re.findall(r"(?m)^\s+([a-z]+)\s+([^\s{}]+)", block))
        item = {"name": name, "bytes": int(fields["xsize"]) if fields.get("xsize") else None}
        source_digest = fields.get("sha")
        if source_digest:
            if re.fullmatch(r"[0-9a-fA-F]{64}", source_digest):
                item["sha256_decompressed"] = source_digest.lower()
            else:
                item["manifest_digest"] = source_digest
        files.append(item)
    if not platforms or not files:
        raise ValueError(f"Invalid firmware manifest: {url}")
    return {
        "version": version,
        "manifest": url,
        "manifest_sha256": hashlib.sha256(compressed).hexdigest(),
        "platforms": platforms,
        "files": files,
    }


def complete_manifest_hashes(known, deadline):
    for record in known.values():
        if record.get("manifest_sha256"):
            continue
        check_time(deadline)
        with urllib.request.urlopen(record["manifest"], timeout=30) as response:
            compressed = response.read()
        verified = parse_manifest(record["version"], record["manifest"], compressed)
        fields = ("name", "sha256_decompressed", "manifest_digest")
        original_files = sorted(tuple(item.get(field) for field in fields)
                                for item in record["files"])
        verified_files = sorted(tuple(item.get(field) for field in fields)
                                for item in verified["files"])
        if original_files != verified_files or set(record["platforms"]) != set(verified["platforms"]):
            raise ValueError(f"Official firmware manifest changed: {record['manifest']}")
        record["manifest_sha256"] = verified["manifest_sha256"]


def inspect_official_updaters(known, deadline):
    evidence_file = DATA / "updater-evidence.json"
    evidence = json.loads(evidence_file.read_text()) if evidence_file.exists() else {"sources": {}, "errors": {}}
    scanner = digest(Path(inspect_updater.__file__))
    try:
        for record in known.values():
            item = next((entry for entry in record["files"] if entry["name"] == "utils.tar.gz"), None)
            if item is None:
                continue
            version = record["version"]
            if evidence["sources"].get(version, {}).get("scanner_sha256") == scanner:
                continue
            check_time(deadline)
            url = record["manifest"].rsplit("/", 1)[0] + "/utils.tar.gz"
            try:
                with urllib.request.urlopen(url, timeout=60) as response:
                    compressed = response.read()
                with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as scratch:
                    package = Path(scratch) / "utils.tar.gz"
                    package.write_bytes(compressed)
                    if item.get("sha256_decompressed") and digest(package, decompress=True) != item["sha256_decompressed"]:
                        raise ValueError(f"Original utility archive checksum changed: {url}")
                    if (item.get("manifest_digest") and
                            re.fullmatch(r"0x[0-9a-fA-F]{40}", item["manifest_digest"])):
                        verify_manifest_sha1(package, item["manifest_digest"])
                    details = inspect_updater.inspect(package)
                evidence["sources"][version] = {
                    "url": url,
                    "sha256_wire": hashlib.sha256(compressed).hexdigest(),
                    "scanner_sha256": scanner,
                    **details,
                }
                evidence["errors"].pop(version, None)
                print(f"Inspected official updater {version}: {len(details['files'])} files", flush=True)
            except (OSError, ValueError) as exc:
                evidence["errors"][version] = str(exc)
                print(f"Could not inspect official updater {version}: {exc}", flush=True)
    finally:
        serialized = json.dumps(evidence, separators=(",", ":")) + "\n"
        if not evidence_file.exists() or evidence_file.read_text() != serialized:
            evidence_file.write_text(serialized)


def neighboring_family_candidates(known, probed):
    families = set()
    revisions = {}
    targets = {}
    for record in known.values():
        base, target = record["version"].split("-", 1)
        match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)([a-z]?)\.([A-Za-z]+)(\d+)", base)
        if not match:
            continue
        major, minor, patch, letter, style, revision = match.groups()
        family = (int(major), int(minor), int(patch), letter, style)
        families.add(family)
        revisions.setdefault((major, style), set()).add(int(revision))
        targets.setdefault(major, set()).add(target)

    neighbors = set()
    lettered = {(major, minor, patch, style) for major, minor, patch, letter, style
                in families if letter}
    for major, minor, patch, letter, style in families:
        for other in (minor - 1, minor + 1):
            if other >= 0:
                neighbors.add((major, other, patch, letter, style))
        for other in (patch - 1, patch + 1):
            if other >= 0:
                neighbors.add((major, minor, other, letter, style))
        if letter:
            if letter == "a":
                neighbors.add((major, minor, patch, "", style))
            else:
                neighbors.add((major, minor, patch, chr(ord(letter) - 1), style))
            if letter < "z":
                neighbors.add((major, minor, patch, chr(ord(letter) + 1), style))
        elif (major, minor, patch, style) in lettered:
            neighbors.add((major, minor, patch, "a", style))

    candidates = set()
    for major, minor, patch, letter, style in neighbors - families:
        for revision in revisions.get((str(major), style), ()):
            for target in targets.get(str(major), ()):
                version = f"{major}.{minor}.{patch}{letter}.{style}{revision}-{target}"
                if version not in known and version not in probed:
                    candidates.add(version)
    return sorted(candidates)


def discover(deadline, probed):
    records = read("catalog.json", "releases")
    known = {item["version"]: item for item in records}
    checked = set(json.loads((DATA / "checked.json").read_text())) if (DATA / "checked.json").exists() else set()
    families = {}
    for version in known:
        base = version.split("-", 1)[0]
        match = re.fullmatch(r"(.*?)(\d+)", base)
        if match:
            prefix, revision = match.groups()
            family = families.setdefault(prefix, {"frontier": 0, "targets": set()})
            family["frontier"] = max(family["frontier"], int(revision))
    targets_by_major = {}
    for item in records:
        base, target = item["version"].split("-", 1)
        targets_by_major.setdefault(base.split(".", 1)[0], set()).add(target)
    for prefix, family in families.items():
        family["targets"].update(targets_by_major.get(prefix.split(".", 1)[0], set()))

    evidence_file = DATA / "updater-evidence.json"
    if evidence_file.exists():
        for item in json.loads(evidence_file.read_text())["sources"].values():
            for base in item["versions"]:
                match = re.fullmatch(r"(.*?)(\d+)", base)
                if not match:
                    continue
                prefix, revision = match.groups()
                family = families.setdefault(prefix, {"frontier": 0, "targets": set()})
                family["frontier"] = max(family["frontier"], int(revision))
                family["targets"].update(targets_by_major.get(base.split(".", 1)[0], set()))

    official = {}
    for url in json.loads((DATA / "official-versions.json").read_text()):
        check_time(deadline)
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                body = response.read().decode("utf-8", "replace")
            official[url] = sorted(set(re.findall(r"\b\d+\.\d+\.\d+[a-z]?\.(?:v|RC|V)\d+\b", body)))
        except urllib.error.URLError as exc:
            print(f"Official version page unavailable: {url} ({exc})", flush=True)
    if official:
        evidence_file = DATA / "official-versions.json"
        old = json.loads(evidence_file.read_text()) if evidence_file.exists() else {}
        updated = {**old, **official}
        if updated != old:
            evidence_file.write_text(json.dumps(updated, indent=2) + "\n")
        for versions in official.values():
            for base in versions:
                match = re.fullmatch(r"(.*?)(\d+)", base)
                if not match:
                    continue
                prefix, revision = match.groups()
                group = families.setdefault(prefix, {"frontier": 0, "targets": set()})
                group["frontier"] = max(group["frontier"], int(revision))
                group["targets"].update(targets_by_major.get(base.split(".", 1)[0], set()))

    source = records[0]["manifest"].rsplit("/", 2)[0] + "/"
    errors_file = DATA / "discovery-errors.json"
    source_errors = json.loads(errors_file.read_text()) if errors_file.exists() else {}

    def probe_manifest(version):
        check_time(deadline)
        url = f"{source}{version}/manifest.txt.gz"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30):
                pass
            with urllib.request.urlopen(url, timeout=30) as response:
                compressed = response.read()
            return version, parse_manifest(version, url, compressed), None
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return version, None, 404
            return version, None, str(exc)
        except (OSError, ValueError) as exc:
            return version, None, str(exc)

    def record_probe(version, record, failure):
        probed.add(version)
        if record is not None:
            known[version] = record
            checked.discard(version)
            source_errors.pop(version, None)
        elif failure == 404:
            checked.add(version)
            source_errors.pop(version, None)
        else:
            source_errors[version] = failure
            print(f"Manifest discovery failed {version}: {failure}", flush=True)

    try:
        complete_manifest_hashes(known, deadline)
        discover_historical.fingerprint_modules(DATA)
        mfs_evidence = discover_historical.inspect_mfs(DATA)
        discover_historical.inspect_installers(DATA, mfs_evidence["objects"])
        installed, historical_hints = discover_historical.sources(DATA)
        historic_file = DATA / "historical-update-evidence.json"
        historical = json.loads(historic_file.read_text()) if historic_file.exists() else {"probes": {}}
        historical["installed"] = installed
        historical["restore_hints"] = historical_hints
        historical["rootfs_builds"] = discover_historical.rootfs_builds(
            DATA, historical.get("rootfs_builds", [])
        )
        historic_candidates = sorted(set(
            discover_historical.candidates(installed, historical_hints, records)
        ) | {entry["software"] for entry in historical["rootfs_builds"]})
        print(f"Checking {len(historic_candidates)} historical update-directory candidates", flush=True)

        try:
            candidates = (v for v in historic_candidates if v not in known and v not in probed)
            with ThreadPoolExecutor(max_workers=6) as pool:
                for version, record, failure in pool.map(probe_manifest, candidates):
                    record_probe(version, record, failure)
                    historical["probes"][version] = 200 if record else failure
                    if record:
                        print(f"Discovered historical original CDN manifest {version}", flush=True)
        finally:
            serialized = json.dumps(historical, separators=(",", ":")) + "\n"
            if not historic_file.exists() or historic_file.read_text() != serialized:
                historic_file.write_text(serialized)

        major_revision_frontier = {}
        for record in known.values():
            base = record["version"].split("-", 1)[0]
            match = re.fullmatch(r"(.*?)(\d+)", base)
            if not match:
                continue
            prefix, revision = match.groups()
            label = re.search(r"([A-Za-z]+)$", prefix)
            if label:
                key = (prefix.split(".", 1)[0], label.group())
                major_revision_frontier[key] = max(
                    major_revision_frontier.get(key, 0), int(revision)
                )

        candidates = []
        for prefix, family in sorted(families.items()):
            label = re.search(r"([A-Za-z]+)$", prefix)
            key = (prefix.split(".", 1)[0], label.group()) if label else None
            frontier = max(family["frontier"], major_revision_frontier.get(key, 0))
            for number in range(1, frontier + 2):
                for target in sorted(family["targets"]):
                    version = f"{prefix}{number}-{target}"
                    if version not in known and version not in probed:
                        candidates.append(version)
        candidates.sort(key=lambda version: version in checked)
        print(f"Checking {len(candidates)} known-family manifest candidates", flush=True)
        with ThreadPoolExecutor(max_workers=6) as pool:
            for version, record, failure in pool.map(probe_manifest, candidates):
                record_probe(version, record, failure)
                if record:
                    print(f"Discovered {version}: {len(record['files'])} files", flush=True)

        while True:
            adjacent = neighboring_family_candidates(known, probed)
            adjacent.sort(key=lambda version: version in checked)
            if not adjacent:
                break
            print(f"Checking {len(adjacent)} neighboring-family manifest candidates", flush=True)
            found = False
            with ThreadPoolExecutor(max_workers=6) as pool:
                for version, record, failure in pool.map(probe_manifest, adjacent):
                    record_probe(version, record, failure)
                    if record:
                        found = True
                        print(f"Discovered adjacent family {version}: {len(record['files'])} files", flush=True)
            if not found:
                break
        resolve_official_bundles(known, deadline, source_errors, probed)
        inspect_official_updaters(known, deadline)
    finally:
        updated = sorted(known.values(), key=lambda item: item["version"])
        serialized = json.dumps({"releases": updated}, separators=(",", ":")) + "\n"
        if CATALOG.read_text() != serialized:
            CATALOG.write_text(serialized)
        checked_file = DATA / "checked.json"
        if not checked_file.exists() or checked != set(json.loads(checked_file.read_text())):
            checked_file.write_text(json.dumps(sorted(checked)) + "\n")
        if source_errors or errors_file.exists():
            serialized = json.dumps(source_errors, indent=2) + "\n"
            if not errors_file.exists() or errors_file.read_text() != serialized:
                errors_file.write_text(serialized)


def digest(path, decompress=False):
    result = hashlib.sha256()
    opener = gzip.open if decompress else open
    with opener(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def download_file(url, response, path, expected, deadline):
    with path.open("wb") as output:
        while True:
            start = output.tell()
            with response:
                try:
                    while block := response.read(1024 * 1024):
                        check_time(deadline)
                        output.write(block)
                except http.client.IncompleteRead as exc:
                    output.write(exc.partial)
                except OSError:
                    if expected is None:
                        raise
            position = output.tell()
            if expected is None or position == expected:
                return
            if position > expected or position == start:
                raise ValueError(f"Incomplete or oversized download: {url}")
            request = urllib.request.Request(url, headers={"Range": f"bytes={position}-"})
            response = urllib.request.urlopen(request, timeout=60)
            content_range = response.headers.get("Content-Range", "")
            if response.status != 206 or not content_range.startswith(f"bytes {position}-"):
                response.close()
                raise ValueError(f"Source does not support correct download resumption: {url}")


def verify_bundle(path, expected_version, manifest_digest=None):
    if manifest_digest and re.fullmatch(r"0x[0-9a-fA-F]{40}", manifest_digest):
        verify_manifest_sha1(path, manifest_digest)
    with tarfile.open(path, "r|gz") as archive:
        entry = archive.next()
        if (entry is None or not entry.isfile() or
                entry.name != path.name.split("--", 1)[-1].removesuffix(".tgz")):
            raise ValueError(f"Invalid TiVo bundle member: {path}")
        stream = archive.extractfile(entry)
        header = stream.read(160)
        if header.startswith(b"PX2a"):
            version = header[8:].split(b"\0", 1)[0].decode("ascii", "replace")
            if version != expected_version and not (
                    manifest_digest and re.fullmatch(r"0x[0-9a-fA-F]{40}", manifest_digest)):
                raise ValueError(f"Unexpected bundle version {version}: {path}")
        elif header.startswith(b"PACK"):
            length = int.from_bytes(header[4:8], "big")
            directory_length = int.from_bytes(header[16:20], "big")
            if (length + 8 != entry.size or header[12:16] != b"PDIR" or
                    header[24:28] != b"VERS" or directory_length + 20 > entry.size):
                raise ValueError(f"Invalid PACK bundle header: {path}")
            header += stream.read(max(0, directory_length + 20 - len(header)))
            if b"CDIR" not in header[20:]:
                raise ValueError(f"Missing PACK component directory: {path}")
        elif header.startswith(b"SOBJ"):
            if (header[8:12] != b"MAIN" or
                    int.from_bytes(header[16:20], "big") + 64 != entry.size or
                    int.from_bytes(header[20:24], "big") + 64 != entry.size or
                    any(tag not in header for tag in (b"MCLA", b"MANI", b"HASH"))):
                raise ValueError(f"Invalid SOBJ bundle header: {path}")
        else:
            raise ValueError(f"Unknown TiVo bundle format: {path}")
        checksum = hashlib.sha256()
        checksum.update(header)
        while block := stream.read(1024 * 1024):
            checksum.update(block)
        if (manifest_digest and
                re.fullmatch(r"0x[0-9a-fA-F]{64}000102", manifest_digest, re.IGNORECASE) and
                checksum.hexdigest() != manifest_digest[2:66].lower()):
            raise ValueError(f"Bundle SHA-256 does not match TiVo manifest: {path}")
        if archive.next() is not None:
            raise ValueError(f"Unexpected additional bundle members: {path}")


def verify_manifest_sha1(path, expected):
    checksum = hashlib.sha1()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            checksum.update(block)
    swapped = b"".join(checksum.digest()[i:i + 4][::-1] for i in range(0, 20, 4))
    if swapped.hex() != expected[2:].lower():
        raise ValueError(f"Manifest SHA-1 checksum mismatch: {path}")


def releases_on_github():
    repo = os.environ["GITHUB_REPOSITORY"]
    output = github(
        "api", "--paginate", f"repos/{repo}/releases?per_page=100",
        "--jq", ".[] | {tag: .tag_name, assets: [.assets[] | {name, size}]} | @json",
    )
    return {
        item["tag"]: {asset["name"]: asset["size"] for asset in item["assets"]}
        for item in (json.loads(line) for line in output.splitlines())
    }




def missing_embedded(source, releases, platform):
    if platform == "restore":
        file = DATA / "restore-contents.json"
        entries = json.loads(file.read_text())["sources"] if file.exists() else {}
        record = next((row for row in entries.values() if row["source_id"] == source), None)
        return bool(record and record["type"] == "android-flash" and any(
            "sha256" not in image for image in record["files"] if image["name"].endswith(".img")
        ))
    extractor_hash = digest(Path(extract_remote.__file__))
    for kind in ("remote", "adapter"):
        family = f"{platform}-{kind}-firmware"
        catalog = json.loads((DATA / f"{family}.json").read_text())
        if catalog["scanned_sources"].get(source) != extractor_hash:
            return True
        assets = releases.get(f"tivo-{family}", {})
        if any(
            assets.get(item["asset"]) != item["bytes"]
            for item in catalog["images"] if source in item["sources"]
        ):
            return True
    return False


def archive_embedded(source, package, scratch, releases, deadline, platform):
    if platform == "restore":
        file = DATA / "restore-contents.json"
        catalog = json.loads(file.read_text())
        record = next(row for row in catalog["sources"].values() if row["source_id"] == source)
        with zipfile.ZipFile(package) as bundle:
            for item in record["files"]:
                if not item["name"].endswith(".img") or "sha256" in item:
                    continue
                info = bundle.getinfo(item["name"])
                if info.file_size != item["bytes"] or f"{info.CRC:08x}" != item["crc32"]:
                    raise ValueError(f"Restore partition changed: {item['name']}")
                checksum = hashlib.sha256()
                with bundle.open(info) as payload:
                    while block := payload.read(1024 * 1024):
                        check_time(deadline)
                        checksum.update(block)
                item["sha256"] = checksum.hexdigest()
                file.write_text(json.dumps(catalog, separators=(",", ":")) + "\n")
        return
    extractor = extract_remote.extract_dvr if platform == "dvr" else extract_remote.extract
    recovered = extractor(package, scratch, lambda: check_time(deadline))
    if platform == "stream4k":
        file = DATA / "stream4k-updater-evidence.json"
        evidence = json.loads(file.read_text()) if file.exists() else {}
        evidence[source] = json.loads((scratch / "android-updaters.json").read_text())
        file.write_text(json.dumps(evidence, indent=2) + "\n")
    for kind in ("remote", "adapter"):
        family = f"{platform}-{kind}-firmware"
        catalog_file = DATA / f"{family}.json"
        catalog = json.loads(catalog_file.read_text())
        images = catalog["images"]
        tag = f"tivo-{family}"
        existing = releases.get(tag, {})
        pending = {}
        for path, location, identified in recovered:
            if kind != identified:
                continue
            sha = digest(path)
            item = next((row for row in images if row["name"] == path.name
                         and row["sha256"] == sha), None)
            if item is None:
                asset = path.name
                if any(row["asset"] == asset for row in images):
                    asset = f"{path.stem}-{sha[:12]}{path.suffix}"
                item = {
                    "name": path.name, "asset": asset,
                    "bytes": path.stat().st_size, "sha256": sha,
                    "sources": [], "source_path": location,
                }
                images.append(item)
            if source not in item["sources"]:
                item["sources"].append(source)
                item["sources"].sort()
            if item["asset"] not in existing:
                pending[item["asset"]] = path
            elif existing[item["asset"]] != item["bytes"]:
                raise ValueError(f"Archived embedded firmware size mismatch: {item['asset']}")
        catalog["scanned_sources"][source] = digest(Path(extract_remote.__file__))
        images.sort(key=lambda item: item["asset"])
        catalog_file.write_text(json.dumps(catalog, indent=2) + "\n")

        if pending:
            if tag not in releases:
                github("release", "create", tag, "--repo", os.environ["GITHUB_REPOSITORY"],
                       "--title", f"TiVo {platform} {kind} firmware",
                       "--notes", f"Firmware extracted from original TiVo {platform} software. Sources and SHA-256 hashes in data/{family}.json.")
                releases[tag] = existing
            paths = []
            for name, path in pending.items():
                final = path.with_name(name)
                if path != final:
                    path.rename(final)
                paths.append(final)
            github("release", "upload", tag, *map(str, paths),
                   "--repo", os.environ["GITHUB_REPOSITORY"])
            existing.update({path.name: path.stat().st_size for path in paths})


def validate_download(path, name, item):
    errors = []

    def check(label, operation):
        try:
            operation()
        except (OSError, ValueError, EOFError, tarfile.TarError,
                zipfile.BadZipFile, UnicodeError, KeyError) as exc:
            errors.append(f"{label}: {exc}")

    def verify_hash():
        if digest(path) != item["sha256_wire"]:
            raise ValueError("Downloaded SHA-256 differs from recorded source")

    def verify_decompressed_hash():
        if digest(path, decompress=name.endswith((".gz", ".tgz"))) != item["sha256_decompressed"]:
            raise ValueError("Decompressed SHA-256 differs from original manifest")

    def verify_old_manifest():
        verify_manifest_sha1(path, item["manifest_digest"])

    def verify_signed_bundle():
        original_name = name.split("--", 1)[-1] == item.get("name")
        verify_bundle(path, name.split("--", 1)[0],
                      item.get("manifest_digest") if original_name else None)

    if item.get("sha256_wire"):
        check("source SHA-256", verify_hash)
    if item.get("sha256_decompressed"):
        check("decompressed SHA-256", verify_decompressed_hash)
    if (item.get("manifest_digest") and
            name.split("--", 1)[-1] == item.get("name") and
            re.fullmatch(r"0x[0-9a-fA-F]{40}", item["manifest_digest"]) and
            not name.endswith((".signed.bdl.tgz", ".unsigned.bdl.tgz"))):
        check("original manifest SHA-1", verify_old_manifest)
    if name.endswith((".signed.bdl.tgz", ".unsigned.bdl.tgz")):
        check("TiVo bundle", verify_signed_bundle)

    metadata = None
    if item.get("device"):
        def verify_ota():
            nonlocal metadata
            with zipfile.ZipFile(path) as package:
                metadata = dict(line.split("=", 1) for line in
                                package.read("META-INF/com/android/metadata").decode().splitlines()
                                if "=" in line)
                bad_member = package.testzip()
                if bad_member:
                    raise ValueError(f"Invalid OTA ZIP member: {bad_member}")
            if metadata.get("pre-device") != item["device"]:
                raise ValueError("OTA device differs from original device")
            if item.get("build") and metadata.get("post-build-incremental") != item["build"]:
                raise ValueError("OTA build differs from original build")

        check("Android OTA", verify_ota)
    return errors, metadata


def archive(tag, title, notes, downloads, existing, deadline, unavailable, checked_urls):
    repo = os.environ["GITHUB_REPOSITORY"]
    assets = existing.get(tag, {})
    integrity_file = DATA / "integrity-issues.json"

    def upload(paths):
        if not paths:
            return
        if tag not in existing:
            github("release", "create", tag, "--repo", repo, "--title", title, "--notes", notes)
            existing[tag] = assets
        github("release", "upload", tag, *map(str, paths), "--repo", repo)
        assets.update({path.name: path.stat().st_size for path in paths})

    def mark_recovered(name):
        if not integrity_file.exists():
            return
        issues = json.loads(integrity_file.read_text())
        key = f"{tag}/{name}"
        if key in issues and issues[key].get("recovered_asset") != name:
            issues[key]["recovered_asset"] = name
            integrity_file.write_text(json.dumps(issues, indent=2) + "\n")

    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as temp:
        def preserve_invalid(path, name, item, errors, status):
            actual_sha256 = digest(path)
            asset = f"{name}.{status}.{actual_sha256}"
            report = {
                "release": tag,
                "asset": asset,
                "source": item["url"],
                "status": status,
                "bytes": path.stat().st_size,
                "expected_bytes": item.get("source_changed", size),
                "sha256": actual_sha256,
                "errors": errors,
            }
            saved = json.loads(integrity_file.read_text()) if integrity_file.exists() else {}
            if path.stat().st_size > RELEASE_FILE_LIMIT:
                report["parts"] = []
                with path.open("rb") as source:
                    index = 0
                    while data_left := path.stat().st_size - source.tell():
                        part = path.with_name(f"{asset}.part{index:03d}")
                        with part.open("wb") as output:
                            left = min(RELEASE_FILE_LIMIT // 2, data_left)
                            while left:
                                block = source.read(min(1024 * 1024, left))
                                output.write(block)
                                left -= len(block)
                        report["parts"].append(part.name)
                        if part.name not in assets:
                            upload([part])
                        part.unlink()
                        index += 1
            elif asset not in assets:
                target = path.with_name(asset)
                path.rename(target)
                upload([target])
            report_file = path.with_name(asset + ".json")
            if report_file.name not in assets:
                report_file.write_text(json.dumps(report, indent=2) + "\n")
                upload([report_file])
            saved[f"{tag}/{name}"] = report
            integrity_file.write_text(json.dumps(saved, indent=2) + "\n")
            print(f"Preserved {status} firmware {asset}: {'; '.join(errors)}", flush=True)

        for name, item in downloads:
            check_time(deadline)
            url = item["url"]
            if url in checked_urls:
                continue
            size = item.get("bytes")
            kind = "stream4k" if item.get("device") else item.get("embedded_kind")
            source_id = (item["id"] if kind == "stream4k" else item["source_id"]) if kind else None
            needs_embedded = kind and missing_embedded(source_id, existing, kind)
            part_size = RELEASE_FILE_LIMIT // 2
            parts = []
            if size is not None and size > RELEASE_FILE_LIMIT:
                parts = [(f"{name}.part{index:03d}", min(part_size, size - index * part_size))
                         for index in range((size + part_size - 1) // part_size)]
                complete = (all(assets.get(part) == length for part, length in parts)
                            and f"{name}.sha256" in assets)
                if complete and not needs_embedded:
                    continue
            elif name in assets:
                if (not needs_embedded and not item.get("source_changed") and
                        (size is None or assets[name] == size)):
                    continue

            try:
                response = urllib.request.urlopen(url, timeout=60)
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise
                unavailable[url] = {"status": 404, "checked": datetime.now(timezone.utc).date().isoformat()}
                checked_urls.add(url)
                print(f"Source missing: {url}", flush=True)
                continue

            unavailable.pop(url, None)
            if size is None and response.headers.get("Content-Length"):
                size = int(response.headers["Content-Length"])
            with response:
                path = Path(temp) / name
                try:
                    download_file(url, response, path, size, deadline)
                except WindDown:
                    if path.exists():
                        preserve_invalid(path, name, item, ["Archive window ended during download"], "incomplete")
                    raise
                except (OSError, ValueError, http.client.HTTPException) as exc:
                    if path.exists():
                        status = "incomplete" if size is None or path.stat().st_size < size else "corrupt"
                        preserve_invalid(path, name, item, [f"Download failed: {exc}"], status)
                        checked_urls.add(url)
                        continue
                    raise
                errors = []
                collision = name in assets and size is not None and assets[name] != size
                if collision:
                    errors.append(f"Existing release asset has {assets[name]} bytes; source has {size} bytes")
                if item.get("source_changed"):
                    errors.append(f"Original CDN file changed from {item['source_changed']} bytes to {size} bytes")
                if size is not None and path.stat().st_size != size:
                    errors.append(f"Expected {size} bytes, received {path.stat().st_size}")
                validation, metadata = validate_download(path, name, item)
                errors.extend(validation)
                if errors:
                    status = "unverified" if collision and len(errors) == 1 else "corrupt"
                    preserve_invalid(path, name, item, errors, status)
                    checked_urls.add(url)
                    continue
                if item.get("id", "").startswith("restore-") and not item.get("sha256_wire"):
                    item["sha256_wire"] = digest(path)
                    catalog_file = DATA / "restores.json"
                    catalog = json.loads(catalog_file.read_text())
                    for image in catalog["images"]:
                        if image["id"] == item["id"]:
                            image["sha256_wire"] = item["sha256_wire"]
                    catalog_file.write_text(json.dumps(catalog, separators=(",", ":")) + "\n")
                if item.get("device") and (not item.get("sha256_wire") or not item.get("build")):
                    catalog_file = DATA / "stream4k.json"
                    catalog = json.loads(catalog_file.read_text())
                    for image in catalog["images"]:
                        if image["id"] == item["id"]:
                            image["sha256_wire"] = digest(path)
                            image["build"] = metadata.get("post-build-incremental")
                    catalog_file.write_text(json.dumps(catalog, indent=2) + "\n")

                if size is not None and size > RELEASE_FILE_LIMIT:
                    if not parts:
                        parts = [(f"{name}.part{index:03d}", min(part_size, size - index * part_size))
                                 for index in range((size + part_size - 1) // part_size)]
                        complete = (all(assets.get(part) == length for part, length in parts)
                                    and f"{name}.sha256" in assets)
                    if not complete:
                        with path.open("rb") as source:
                            remaining = path.stat().st_size
                            index = 0
                            while remaining:
                                check_time(deadline)
                                part = path.with_name(f"{name}.part{index:03d}")
                                with part.open("wb") as out:
                                    left = min(part_size, remaining)
                                    while left:
                                        block = source.read(min(1024 * 1024, left))
                                        out.write(block)
                                        left -= len(block)
                                if part.name in assets:
                                    if assets[part.name] != part.stat().st_size:
                                        preserve_invalid(
                                            path, name, item,
                                            [f"Archived part has an unexpected size: {part.name}"],
                                            "unverified",
                                        )
                                        checked_urls.add(url)
                                        break
                                    with tempfile.TemporaryDirectory(dir=temp) as prior:
                                        github("release", "download", tag, "--pattern", part.name,
                                               "--dir", prior, "--repo", repo)
                                        if digest(Path(prior) / part.name) != digest(part):
                                            preserve_invalid(
                                                path, name, item,
                                                [f"Archived part differs from the source: {part.name}"],
                                                "unverified",
                                            )
                                            checked_urls.add(url)
                                            break
                                else:
                                    upload([part])
                                remaining -= part.stat().st_size
                                part.unlink()
                                index += 1
                            else:
                                receipt = path.with_name(f"{name}.sha256")
                                receipt.write_text(f"{digest(path)}  {name}\n")
                                if receipt.name not in assets:
                                    upload([receipt])
                                receipt.unlink()
                                mark_recovered(name)
                elif name not in assets:
                    upload([path])
                    mark_recovered(name)

                if kind:
                    check_time(deadline)
                    error_file = DATA / "extraction-gaps.json"
                    errors = json.loads(error_file.read_text()) if error_file.exists() else {}
                    try:
                        with tempfile.TemporaryDirectory(dir=temp) as scratch:
                            archive_embedded(source_id, path, Path(scratch), existing,
                                             deadline, kind)
                    except (RateLimited, WindDown):
                        raise
                    except Exception as exc:
                        print(f"Could not extract embedded firmware from {source_id}: {exc}", flush=True)
                        errors[source_id] = {"source": source_id, "error": str(exc)}
                    else:
                        errors.pop(source_id, None)
                    if not error_file.exists() or errors != json.loads(error_file.read_text()):
                        error_file.write_text(json.dumps(errors, indent=2) + "\n")



def archive_all(deadline, unavailable, checked_urls):
    existing = releases_on_github()
    archive_inventory.write(existing, unavailable)
    groups = {}
    for record in read("catalog.json", "releases"):
        base = record["version"].split("-", 1)[0]
        files = groups.setdefault(base, [])
        files.append((
            f'{record["version"]}--manifest.txt.gz',
            {"url": record["manifest"], "sha256_wire": record.get("manifest_sha256")},
        ))
        for item in record["files"]:
            name = item["name"]
            if Path(name).name != name:
                raise ValueError(f"Invalid firmware filename: {name}")
            variants = item.get("cdn") or [{"name": name, "bytes": item.get("bytes")}]
            for variant in variants:
                actual_name = variant["name"]
                asset = f'{record["version"]}--{actual_name}'
                entry = {
                    **item,
                    "bytes": variant["bytes"],
                    "url": record["manifest"].rsplit("/", 1)[0] + "/" + urllib.parse.quote(actual_name),
                }
                if actual_name in item.get("cdn_changed", {}):
                    entry["source_changed"] = variant["bytes"]
                    entry["bytes"] = item["cdn_changed"][actual_name]
                if name.startswith("GZroot-") and name.endswith(".ml.gz"):
                    entry.update(embedded_kind="dvr", source_id=asset)
                files.append((asset, entry))

    official_by_family = {}
    for base, downloads in sorted(groups.items()):
        family = tuple(map(int, base.split(".")[:2]))
        tasks = official_by_family.setdefault(family, [])
        for download in downloads:
            tasks.append((
                f"firmware-{base}", f"TiVo firmware {base}",
                "Official TiVo firmware downloaded directly from the distribution server.",
                [download],
            ))
    official_work = [
        task
        for row in zip_longest(*(official_by_family[key] for key in sorted(official_by_family)))
        for task in row if task is not None
    ]

    file = DATA / "restore-contents.json"
    restore_contents = json.loads(file.read_text())["sources"] if file.exists() else {}

    work = (
        [
            (item["id"], f'eSTREAM4K OTA {item["device"]} {item["build"] or item["id"]}',
             f'Original Google-hosted {item["device"]} OTA. Public source record: {item["source"]}',
             [(item["name"], item)])
            for item in read("stream4k.json", "images")
        ],
        official_work,
        [
            (model["id"], f'Historical TiVo MFS: {model["model"]}',
             f'Third-party extracted software objects: {model["source"]}',
             [
                 (re.sub(r"[^A-Za-z0-9._-]+", "-", model["model"] + "-" + item["name"]), item)
                 for item in model["files"]
             ])
            for model in read("mfs-modules.json", "models")
        ],
        [
            (item["id"], f'TiVo restore image: {item["name"]}',
             f'Community backup, not an official OTA: {item["url"]}',
             [(f'{item["id"]}--{re.sub(r"[^A-Za-z0-9._-]+", "-", item["name"])}',
               {**item, "embedded_kind": "restore", "source_id": item["id"]}
               if restore_contents.get(item["url"], {}).get("type") == "android-flash" else item)])
            for item in read("restores.json", "images")
        ],
    )
    try:
        for batch in zip_longest(*work):
            for task in batch:
                if task is None:
                    continue
                check_time(deadline)
                print(f"Archiving {task[0]}", flush=True)
                try:
                    archive(*task, existing, deadline, unavailable, checked_urls)
                except (RateLimited, WindDown):
                    raise
                except Exception as exc:
                    print(f"Archive {task[0]}: {exc}", flush=True)
    finally:
        archive_inventory.write(existing, unavailable)


def main():
    deadline = time.monotonic() + 5 * 60 * 60
    probed = set()
    checked_urls = set()
    unavailable = json.loads(MISSING.read_text()) if MISSING.exists() else {}
    try:
        cycle = 0
        while True:
            check_time(deadline)
            cycle += 1
            print(f"Discovery and preservation cycle {cycle}", flush=True)
            try:
                discover(deadline, probed)
            except WindDown:
                raise
            except Exception as exc:
                print(f"Official discovery failed: {exc}", flush=True)
            for scan in (discover_legacy.main, discover_active.main):
                try:
                    check_time(deadline)
                    scan()
                except WindDown:
                    raise
                except Exception as exc:
                    print(f"{scan.__module__} discovery failed: {exc}", flush=True)
            save_evidence()
            try:
                archive_all(deadline, unavailable, checked_urls)
            except RateLimited:
                MISSING.write_text(json.dumps(unavailable, separators=(",", ":")) + "\n")
                save_evidence(force=True)
                wait_for_quota(deadline)
            finally:
                if unavailable != (json.loads(MISSING.read_text()) if MISSING.exists() else {}):
                    MISSING.write_text(json.dumps(unavailable, separators=(",", ":")) + "\n")
                save_evidence()
    except WindDown:
        print("Five-hour archive window reached; committing evidence and wrapping up", flush=True)
    finally:
        if unavailable != (json.loads(MISSING.read_text()) if MISSING.exists() else {}):
            MISSING.write_text(json.dumps(unavailable, separators=(",", ":")) + "\n")
        save_evidence(force=True)


if __name__ == "__main__":
    main()
