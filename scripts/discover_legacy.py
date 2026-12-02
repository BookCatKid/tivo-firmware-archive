#!/usr/bin/env python3
"""Discover historic TiVo restore images and extracted software modules."""
import hashlib
import html
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

import inspect_restore


def fetch(url):
    return urllib.request.urlopen(url, timeout=30).read().decode("utf-8")


def has_mfs_signature(url):
    request = urllib.request.Request(url, headers={"Range": "bytes=0-15"})
    with urllib.request.urlopen(request, timeout=30) as response:
        magic = response.read(16)
    return magic.startswith((b"KABT", b"MFSLIVEV"))


def main():
    catalog = Path("data/restores.json")
    found = {item["url"]: item for item in json.loads(catalog.read_text())["images"]}
    urls = list(found)
    root = os.path.commonprefix(urls)
    mirror = root[:root.rfind("/") + 1]
    pending = [mirror]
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
            if not link.startswith(mirror):
                continue
            if kind == "DIR":
                if name not in ("Videos/", "_Tools/") and "/TiVo%20MFS%20Dumps/" not in url:
                    pending.append(link)
            else:
                supported = name.lower().endswith((".tbk", ".mfs", ".vhd", ".zip", ".iso",
                                                   ".bak", ".img", ".bin"))
                backup = not supported and has_mfs_signature(link)
                if not (supported or backup):
                    continue
                if link not in found:
                    relative = urllib.parse.unquote(link[len(mirror):])
                    found[link] = {
                        "id": "restore-" + hashlib.sha256(link.encode()).hexdigest()[:12],
                        "name": html.unescape(name),
                        "path": relative,
                        "url": link,
                        "bytes": int(size),
                        "format": "mfs" if backup else name.rsplit(".", 1)[-1].lower(),
                    }
                    print(f"Discovered restore image: {relative}", flush=True)
                elif found[link]["bytes"] != int(size):
                    raise ValueError(f"Source image changed size: {link}")
                if backup:
                    found[link]["format"] = "mfs"

    images = sorted(found.values(), key=lambda item: item["path"])
    if images != json.loads(catalog.read_text())["images"]:
        catalog.write_text(json.dumps({"images": images}, separators=(",", ":")) + "\n")

    mfs_file = Path("data/mfs-modules.json")
    existing_mfs = {
        entry["source"]: entry
        for entry in json.loads(mfs_file.read_text())["models"]
    } if mfs_file.exists() else {}
    mfs_root = urllib.parse.urljoin(mirror, "TiVo%20MFS%20Dumps/")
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
                files = list({file["url"]: file for file in files + old["files"]}.values())
            existing_mfs[model_url] = {
                "id": "mfs-" + hashlib.sha256(model_url.encode()).hexdigest()[:12],
                "model": html.unescape(name.rstrip("/")),
                "source": model_url,
                "files": sorted(files, key=lambda file: file["name"]),
            }
    mfs = {"models": sorted(existing_mfs.values(), key=lambda model: model["source"])}
    if not mfs_file.exists() or mfs != json.loads(mfs_file.read_text()):
        mfs_file.write_text(json.dumps(mfs, separators=(",", ":")) + "\n")
    inspect_restore.inspect(images)


if __name__ == "__main__":
    main()
