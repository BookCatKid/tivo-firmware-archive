"""Discover TiVo Stream 4K OTA packages and current TiVo OS versions."""
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

STREAM = Path("data/stream4k.json")
TIVO_OS = Path("data/tivo-os.json")


def fetch(url):
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30
    ) as response:
        return response.read().decode("utf-8")


def main():
    catalog = json.loads(STREAM.read_text())
    known = {image["source_id"] for image in catalog["images"]}
    devices = {image["device"] for image in catalog["images"]}
    try:
        records = json.loads(fetch(catalog["index"]))["data"]
        for record in records:
            parts = record["fingerprint"].split("/")
            device = parts[1] if len(parts) > 1 else ""
            if device not in devices or record["id"] in known:
                continue
            source = urllib.parse.urljoin(catalog["index"], f"/ota/{record['id']}")
            page = fetch(source)
            match = re.search(
                r'href="(https://[^"]+/packages/ota-api/package/[^"]+\.zip)"',
                page,
            )
            if not match:
                continue
            url = html.unescape(match.group(1))
            trusted_hosts = {urllib.parse.urlsplit(image["url"]).hostname
                             for image in catalog["images"]}
            if urllib.parse.urlsplit(url).hostname not in trusted_hosts:
                raise ValueError(f"Unexpected OTA distribution host: {url}")
            with urllib.request.urlopen(
                urllib.request.Request(url, method="HEAD"), timeout=30
            ) as response:
                size = int(response.headers["Content-Length"])
            if size != record["size"]:
                raise ValueError(f"OTA size changed at {url}")
            catalog["images"].append({
                "id": f'stream4k-{record["id"]}',
                "device": device,
                "build": None,
                "source_title": record.get("title"),
                "name": f'{device}-{record["id"]}.zip',
                "url": url,
                "bytes": size,
                "source": source,
                "source_id": record["id"],
            })
            print(f"Discovered TiVo Stream 4K OTA: {source}", flush=True)
        catalog["images"].sort(key=lambda image: image["id"])
        if catalog != json.loads(STREAM.read_text()):
            STREAM.write_text(json.dumps(catalog, indent=2) + "\n")
    except urllib.error.HTTPError as exc:
        if exc.code != 429:
            raise
        print("TiVo Stream 4K OTA index rate-limited", flush=True)

    tivo_os = json.loads(TIVO_OS.read_text())
    versions = sorted(set(re.findall(
        r"v\d+\.\d+\.\d+(?:-evolution\.\d+)?",
        fetch(tivo_os["source"])
    )))
    if not versions:
        raise ValueError("No Manhattan Aero TiVo OS versions found")
    if versions != tivo_os["versions"]:
        tivo_os["versions"] = versions
        TIVO_OS.write_text(json.dumps(tivo_os, indent=2) + "\n")
        print(f"Found {len(versions)} TiVo OS release versions (downloads unavailable)", flush=True)


if __name__ == "__main__":
    main()
