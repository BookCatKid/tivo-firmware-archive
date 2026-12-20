"""Find early TiVo software identities from historical MFS objects and restore evidence."""
import hashlib
import html
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path


def sources(data):
    mfs = json.loads((data / "mfs-modules.json").read_text())["models"]
    restores = json.loads((data / "restores.json").read_text())["images"]
    installed = []
    hints = []
    for model in mfs:
        for file in model["files"]:
            if not file["name"].startswith("SwSystem/") or file["name"] == "SwSystem/ACTIVE":
                continue
            installed.append({
                "software": file["name"].removeprefix("SwSystem/"),
                "model": model["model"],
                "source": file["url"],
            })
    for image in restores:
        if image.get("version_hint_unverified"):
            hints.append({
                "version": image["version_hint_unverified"],
                "model": image.get("model_hint"),
                "source": image["url"],
                "path": image["path"],
            })
    return sorted(installed, key=lambda x: (x["software"], x["model"])), sorted(
        hints, key=lambda x: x["source"]
    )


def candidates(installed, hints, modern):
    suffixes = {}
    versions = set()
    for item in installed:
        full = item["software"]
        versions.add(full)
        match = re.search(r"-(?:\d{4}-)?\d{2}-\d-\d{3}$", full)
        if match:
            base = full[:match.start()]
            suffixes.setdefault(base.split(".", 1)[0], set()).add(full[match.start() + 1:])

    for item in hints:
        version = item["version"]
        versions.add(version)
        major = version.split(".", 1)[0]
        targets = set(suffixes.get(major, ()))
        for occurrence in re.finditer(r"(?<!\d)(?:\d{4}-)?\d{2}-\d-\d{3}(?!\d)", item["path"]):
            targets.add(occurrence.group())
        if major == "20":
            targets.update(x["version"].split("-", 1)[1] for x in modern
                           if x["version"].startswith("20."))
        versions.update(f"{version}-{target}" for target in targets)

    for item in installed:
        full = item["software"]
        match = re.search(r"-(?:\d{4}-)?\d{2}-\d-\d{3}$", full)
        if not match:
            continue
        base = full[:match.start()]
        versions.update(f"{base}-{target}" for target in suffixes.get(base.split(".", 1)[0], ()))
        if base.startswith("20."):
            versions.update(f"{base}-{record['version'].split('-', 1)[1]}"
                            for record in modern if record["version"].startswith("20."))
    return sorted(versions)


def directory_entries(url, kind):
    with urllib.request.urlopen(url, timeout=30) as response:
        listing = response.read().decode("utf-8")
    entries = []
    for entry_kind, href in re.findall(r'<tr><td>(DIR|-)</td><td><a href="([^"]+)">', listing):
        link = urllib.parse.urljoin(url, html.unescape(href))
        if entry_kind == kind and link.startswith(url):
            entries.append(link)
    return entries


def rootfs_builds(data, previous):
    builds = {entry["source"]: entry for entry in previous}
    models = json.loads((data / "mfs-modules.json").read_text())["models"]
    for model in models:
        if not model["source"].endswith("/MFS/"):
            continue
        root = model["source"].removesuffix("MFS/")
        try:
            partitions = directory_entries(root, "DIR")
        except OSError as exc:
            print(f"Could not list historical filesystems at {root}: {exc}", flush=True)
            continue
        for partition in partitions:
            if partition == model["source"]:
                continue
            etc = urllib.parse.urljoin(partition, "etc/")
            source = urllib.parse.urljoin(etc, "build-version")
            try:
                if etc not in directory_entries(partition, "DIR"):
                    continue
                if source not in directory_entries(etc, "-") or source in builds:
                    continue
                with urllib.request.urlopen(source, timeout=30) as response:
                    content = response.read()
                lines = content.decode("utf-8").splitlines()
                match = re.fullmatch(r"(\d{4}\.\d{2}\.\d{2}-\d{4})\s+([A-Za-z0-9.-]+)", lines[1].strip())
                branch, build_id = lines[0].split()[:2]
                if not match:
                    raise ValueError("Invalid TiVo build-version content")
                builds[source] = {
                    "model": model["model"],
                    "component": urllib.parse.unquote(partition.removeprefix(root).rstrip("/")),
                    "software": match.group(2),
                    "build_date": match.group(1),
                    "build_branch": branch,
                    "build_id": build_id,
                    "source": source,
                    "sha256_wire": hashlib.sha256(content).hexdigest(),
                    "source_kind": "third_party_extracted_rootfs",
                }
            except (OSError, ValueError, UnicodeError, IndexError) as exc:
                print(f"Could not inspect historical build version at {source}: {exc}", flush=True)
    return sorted(builds.values(), key=lambda entry: entry["source"])


def module_refs(data):
    references = []
    for offset in range(len(data) - 3):
        if data[offset:offset + 2] != b"\x80\x12":
            continue
        size = int.from_bytes(data[offset + 2:offset + 4], "big")
        if size < 12 or (size - 4) % 8 or offset + size > len(data):
            continue
        entries = [data[pos:pos + 8] for pos in range(offset + 4, offset + size, 8)]
        if all(entry[4:] == b"\xff" * 4 and int.from_bytes(entry[:4], "big") > 0
               for entry in entries):
            references.extend(int.from_bytes(entry[:4], "big") for entry in entries)
    if not references:
        references = [int(match.group(1)) for match in
                      re.finditer(rb"/SwModule/(\d+)", data)]
    return references


def fingerprint_modules(data):
    file = data / "mfs-modules.json"
    catalog = json.loads(file.read_text())
    sources = {}
    for model in catalog["models"]:
        for entry in model["files"]:
            sources.setdefault(entry["url"], []).append(entry)

    indexed = 0
    for url, entries in sources.items():
        hashes = {entry["sha256_wire"] for entry in entries if entry.get("sha256_wire")}
        if len(hashes) > 1:
            raise ValueError(f"Conflicting historical source fingerprints: {url}")
        if hashes:
            checksum = hashes.pop()
        else:
            try:
                checksum = hashlib.sha256()
                length = 0
                with urllib.request.urlopen(url, timeout=60) as response:
                    while block := response.read(1024 * 1024):
                        checksum.update(block)
                        length += len(block)
                if length != entries[0]["bytes"]:
                    raise ValueError(f"Historical source length changed: {url}")
                checksum = checksum.hexdigest()
            except (OSError, ValueError) as exc:
                print(f"Could not fingerprint historical source: {exc}", flush=True)
                continue
            indexed += 1
        for entry in entries:
            entry["sha256_wire"] = checksum

    if catalog != json.loads(file.read_text()):
        file.write_text(json.dumps(catalog, separators=(",", ":")) + "\n")
    print(f"Historical MFS source fingerprints: {len(sources)} sources, {indexed} newly verified", flush=True)


def inspect_mfs(data):
    file = data / "mfs-modules.json"
    catalog = json.loads(file.read_text())
    evidence = data / "mfs-update-evidence.json"
    previous = json.loads(evidence.read_text()) if evidence.exists() else {"objects": []}
    originals = {entry["source"]: entry for entry in previous["objects"]}
    objects = []
    by_sha = {}
    errors = {}
    for model in catalog["models"]:
        active = next((file for file in model["files"] if file["name"] == "SwSystem/ACTIVE"), None)
        for entry in model["files"]:
            if not entry["name"].startswith("SwSystem/") or entry["name"] == "SwSystem/ACTIVE":
                continue
            try:
                with urllib.request.urlopen(entry["url"], timeout=30) as response:
                    content = response.read()
                if len(content) != entry["bytes"]:
                    raise ValueError("Historical SwSystem object changed size")
                sha = hashlib.sha256(content).hexdigest()
                if entry.get("sha256_wire") and sha != entry["sha256_wire"]:
                    raise ValueError("Historical SwSystem object changed SHA-256")
                refs = module_refs(content)
                obj = {
                    "model": model["model"],
                    "software": entry["name"].removeprefix("SwSystem/"),
                    "source": entry["url"],
                    "sha256": sha,
                    "module_fsids": refs,
                }
            except (OSError, ValueError) as exc:
                errors[entry["url"]] = str(exc)
                print(f"Historical software object unavailable or changed: {entry['url']}: {exc}", flush=True)
                if entry["url"] not in originals:
                    continue
                obj = {key: originals[entry["url"]][key] for key in
                       ("model", "software", "source", "sha256", "module_fsids")}
            if active and active.get("sha256_wire"):
                obj["active_alias_source"] = active["url"]
                obj["active_alias_sha256"] = active["sha256_wire"]
                obj["active_alias_matches"] = active["sha256_wire"] == obj["sha256"]
            objects.append(obj)
            by_sha.setdefault(obj["sha256"], []).append((model, obj))

    for group in by_sha.values():
        sources = {}
        for model, obj in group:
            for entry in model["files"]:
                if entry["name"].startswith("SwModule/"):
                    fsid = int(entry["name"].rsplit("/", 1)[-1])
                    if fsid in obj["module_fsids"]:
                        sources.setdefault(fsid, (model["model"], entry))
        for model, obj in group:
            local = {int(row["name"].rsplit("/", 1)[-1]) for row in model["files"]
                     if row["name"].startswith("SwModule/")}
            recovered = []
            for fsid in obj["module_fsids"]:
                if fsid in local or fsid not in sources:
                    continue
                origin, entry = sources[fsid]
                model["files"].append({
                    **entry,
                    "recovered_from_model": origin,
                    "same_sw_system_sha256": obj["sha256"],
                })
                recovered.append(fsid)
            if recovered:
                model["files"].sort(key=lambda row: row["name"])
                print(f"Recovered {len(recovered)} matching MFS modules for {model['model']}", flush=True)
            obj["cross_recovered_fsids"] = [
                int(row["name"].rsplit("/", 1)[-1]) for row in model["files"]
                if row.get("same_sw_system_sha256") == obj["sha256"]
            ]
            obj["unavailable_fsids"] = [fsid for fsid in obj["module_fsids"]
                                       if not any(row["name"] == f"SwModule/{fsid}"
                                                  for row in model["files"])]
    if catalog != json.loads(file.read_text()):
        file.write_text(json.dumps(catalog, separators=(",", ":")) + "\n")
    result = {
        "objects": sorted(objects, key=lambda row: (row["software"], row["model"])),
        "errors": errors,
    }
    if not evidence.exists() or json.loads(evidence.read_text()) != result:
        evidence.write_text(json.dumps(result, indent=2) + "\n")
    return result


def inspect_installers(data, objects):
    import gzip
    import tempfile

    import inspect_updater

    models = json.loads((data / "mfs-modules.json").read_text())["models"]
    evidence_file = data / "mfs-installer-evidence.json"
    evidence = json.loads(evidence_file.read_text()) if evidence_file.exists() else {"sources": {}, "errors": {}}
    scanner = hashlib.sha256(Path(inspect_updater.__file__).read_bytes()).hexdigest()
    for obj in objects:
        if not obj["module_fsids"]:
            continue
        model = next(row for row in models if row["model"] == obj["model"])
        first = f"SwModule/{obj['module_fsids'][0]}"
        module = next((row for row in model["files"] if row["name"] == first), None)
        if module is None:
            continue
        key = obj["software"] + "/" + module["url"]
        if evidence["sources"].get(key, {}).get("scanner_sha256") == scanner:
            continue
        try:
            with urllib.request.urlopen(module["url"], timeout=30) as response:
                raw = response.read()
            if len(raw) != module["bytes"]:
                raise ValueError(f"Historical updater module changed size: {module['url']}")
            with tempfile.TemporaryDirectory() as temp:
                folder = Path(temp)
                package = folder / "updater.cpio.gz"
                package.write_bytes(raw if raw.startswith(b"\x1f\x8b") else gzip.compress(raw))
                details = inspect_updater.inspect(package)
            evidence["sources"][key] = {
                "module": first,
                "source": module["url"],
                "model": obj["model"],
                "sha256": hashlib.sha256(raw).hexdigest(),
                "scanner_sha256": scanner,
                **details,
            }
            evidence["errors"].pop(key, None)
            print(f"Inspected historical updater {obj['software']} ({len(details['files'])} files)", flush=True)
        except (OSError, ValueError) as exc:
            evidence["errors"][key] = str(exc)
            print(f"Historical updater inspection failed: {exc}", flush=True)
    result = json.dumps(evidence, separators=(",", ":")) + "\n"
    if not evidence_file.exists() or evidence_file.read_text() != result:
        evidence_file.write_text(result)
    return evidence
