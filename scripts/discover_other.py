#!/usr/bin/env python3
"""Index public TiVo restore images and TiVo OS release announcements."""
import hashlib
import html
import json
import re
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
