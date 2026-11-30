"""Discover TiVo Stream 4K OTA packages and current TiVo OS versions."""
import html
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

STREAM = Path("data/stream4k.json")
TIVO_OS = Path("data/tivo-os.json")
AERO_URL = "https://manhattan-tv.com/support/aero/software-updates"


def fetch(url):
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30
    ) as response:
        return response.read().decode("utf-8")


def main():
    catalog = json.loads(STREAM.read_text())
    known = {image["source_id"] for image in catalog["images"]}
    try:
        records = json.loads(fetch("https://otachecker.com/api/ota/list?brand=eSTREAM4K"))["data"]
        for record in records:
            if "/SEI400TV/" not in record["fingerprint"] or record["id"] in known:
                continue
            source = f'https://otachecker.com/ota/{record["id"]}'
            page = fetch(source)
            match = re.search(
                r'href="(https://android\.googleapis\.com/packages/ota-api/package/[0-9a-f]{40}\.zip)"',
                page,
            )
            if not match:
                continue
            url = html.unescape(match.group(1))
            with urllib.request.urlopen(
                urllib.request.Request(url, method="HEAD"), timeout=30
            ) as response:
                size = int(response.headers["Content-Length"])
            if size != record["size"]:
                raise ValueError(f"OTA size changed at {url}")
            build = re.search(r"\bVersion\s+(\d+)\b", record.get("title") or "")
            catalog["images"].append({
                "id": f'stream4k-{record["id"]}',
                "device": "SEI400TV",
                "build": build.group(1) if build else None,
                "name": f'SEI400TV-{record["id"]}.zip',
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

    versions = sorted(set(re.findall(
        r"v\d+\.\d+\.\d+(?:-evolution\.\d+)?", fetch(AERO_URL)
    )))
    if not versions:
        raise ValueError("No Manhattan Aero TiVo OS versions found")
    if versions != json.loads(TIVO_OS.read_text())["versions"]:
        TIVO_OS.write_text(json.dumps({"source": AERO_URL, "versions": versions}, indent=2) + "\n")
        print(f"Found {len(versions)} TiVo OS release versions (downloads unavailable)", flush=True)


if __name__ == "__main__":
    main()
