#!/usr/bin/env python3
"""Index public TiVo restore images and TiVo OS release announcements."""
import hashlib
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MIRROR = "https://repo.mariocube.com/TiVo%20Restore%20Images/"
AERO = "https://manhattan-tv.com/support/aero/software-updates"


def fetch(url):
    return urllib.request.urlopen(url, timeout=30).read().decode("utf-8")


def main():
    catalog = Path("data/restores.json")
    found = {item["url"]: item for item in json.loads(catalog.read_text())["images"]}
    pending = [MIRROR]
    seen = set()

    while pending:
        url = pending.pop()
        if url in seen:
            continue
        seen.add(url)
        rows = re.findall(
            r'<tr><td>(DIR|-)</td><td><a href="([^"]+)">([^<]*)</a></td><td>(\d+)</td>',
            fetch(url),
        )
        if not rows:
            raise ValueError(f"Unrecognized directory listing: {url}")
        for kind, href, name, size in rows:
            link = urllib.parse.urljoin(url, html.unescape(href))
            if not link.startswith(MIRROR):
                continue
            if kind == "DIR":
                if name not in ("Videos/", "_Tools/") and "/TiVo%20MFS%20Dumps/" not in url:
                    pending.append(link)
            elif name.lower().endswith((".tbk", ".mfs", ".vhd", ".zip", ".iso", ".bak", ".img", ".bin")):
                if link not in found:
                    relative = urllib.parse.unquote(link[len(MIRROR):])
                    found[link] = {
                        "id": "restore-" + hashlib.sha256(link.encode()).hexdigest()[:12],
                        "name": html.unescape(name),
                        "path": relative,
                        "url": link,
                        "bytes": int(size),
                        "format": name.rsplit(".", 1)[-1].lower(),
                    }
                    print(f"Discovered restore image: {relative}", flush=True)
                elif found[link]["bytes"] != int(size):
                    raise ValueError(f"Source image changed size: {link}")

    images = sorted(found.values(), key=lambda item: item["path"])
    if images != json.loads(catalog.read_text())["images"]:
        catalog.write_text(json.dumps({"images": images}, separators=(",", ":")) + "\n")

    mfs_file = Path("data/mfs-modules.json")
    existing_mfs = {
        entry["source"]: entry
        for entry in json.loads(mfs_file.read_text())["models"]
    } if mfs_file.exists() else {}
    mfs_root = urllib.parse.urljoin(MIRROR, "TiVo%20MFS%20Dumps/")
    models = re.findall(
        r'<tr><td>DIR</td><td><a href="([^"]+)">([^<]*)</a></td>',
        fetch(mfs_root),
    )
    for href, name in models:
        model_url = urllib.parse.urljoin(mfs_root, html.unescape(href))
        directory = fetch(model_url)
        if 'href="MFS/"' in directory:
            model_url += "MFS/"
            directory = fetch(model_url)
        files = []
        for kind in ("SwSystem", "SwModule"):
            if f'href="{kind}/"' not in directory:
                continue
            directory_url = urllib.parse.urljoin(model_url, kind + "/")
            for filename, size in re.findall(
                r'<tr><td>-</td><td><a href="([^"]+)">[^<]*</a></td><td>(\d+)</td>',
                fetch(directory_url),
            ):
                files.append({
                    "name": kind + "/" + urllib.parse.unquote(filename),
                    "bytes": int(size),
                    "url": urllib.parse.urljoin(directory_url, filename),
                })
        if files:
            old = existing_mfs.get(model_url)
            if old:
                previous = {file["url"]: file["bytes"] for file in old["files"]}
                if any(file["url"] in previous and previous[file["url"]] != file["bytes"] for file in files):
                    raise ValueError(f"Historical MFS module changed size: {model_url}")
                files = list({file["url"]: file for file in old["files"] + files}.values())
            existing_mfs[model_url] = {
                "id": "mfs-" + hashlib.sha256(model_url.encode()).hexdigest()[:12],
                "model": html.unescape(name.rstrip("/")),
                "source": model_url,
                "files": sorted(files, key=lambda file: file["name"]),
            }
    mfs = {"models": sorted(existing_mfs.values(), key=lambda model: model["source"])}
    if not mfs_file.exists() or mfs != json.loads(mfs_file.read_text()):
        mfs_file.write_text(json.dumps(mfs, separators=(",", ":")) + "\n")

    stream_file = Path("data/stream4k.json")
    stream_data = json.loads(stream_file.read_text())
    known_otas = {record["source_id"] for record in stream_data["images"] if "source_id" in record}
    try:
        listed_otas = json.loads(fetch("https://otachecker.com/api/ota/list?brand=eSTREAM4K"))["data"]
    except urllib.error.HTTPError as exc:
        if exc.code != 429:
            raise
        print("OTA index rate-limited; keeping the existing catalog", flush=True)
        listed_otas = []
    for record in listed_otas:
        device = record["fingerprint"].split("/")[1]
        if device not in ("SEI400TV", "SEI500ABB", "SEI800ABB") or record["id"] in known_otas:
            continue
        page = "https://otachecker.com/ota/" + str(record["id"])
        try:
            body = fetch(page)
        except urllib.error.HTTPError as exc:
            if exc.code != 429:
                raise
            print("OTA detail rate-limited; retrying on a later scan", flush=True)
            break
        match = re.search(
            r'href="(https://android\.googleapis\.com/packages/ota-api/package/[^"]+\.zip)"',
            body,
        )
        if not match:
            print(f"No verified download URL for {page}", flush=True)
            continue
        url = html.unescape(match.group(1))
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as response:
            size = int(response.headers["Content-Length"])
        if size != record["size"]:
            raise ValueError(f"OTA source size changed: {url}")
        stream_data["images"].append({
            "id": f'stream4k-otachecker-{record["id"]}',
            "name": f'{device}-{record["id"]}-{"incremental" if record["incremental"] else "full"}-ota.zip',
            "url": url,
            "bytes": size,
            "device": device,
            "build": record["title"] or record["fingerprint"],
            "source": page,
            "source_id": record["id"],
            "type": "official-google-hosted-ota",
        })
        known_otas.add(record["id"])
        print(f"Discovered TiVo Android OTA: {device} ({record['id']})", flush=True)
    if stream_data != json.loads(stream_file.read_text()):
        stream_data["images"].sort(key=lambda record: record["id"])
        stream_file.write_text(json.dumps(stream_data, indent=2) + "\n")

    versions_file = Path("data/tivo-os.json")
    old = json.loads(versions_file.read_text())
    current = set(re.findall(r"v\d+\.\d+\.\d+(?:-evolution\.\d+)?", fetch(AERO)))
    if not current:
        raise ValueError(f"No TiVo OS versions found at {AERO}")
    versions = sorted(set(old["versions"]) | current)
    if versions != old["versions"]:
        versions_file.write_text(json.dumps({**old, "versions": versions}, indent=2) + "\n")
        print(f"TiVo OS versions: {', '.join(versions)}", flush=True)


if __name__ == "__main__":
    main()
