"""Discover TiVo Stream 4K OTA packages and current TiVo OS versions."""
import html
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

STREAM = Path("data/stream4k.json")
TIVO_OS = Path("data/tivo-os.json")


def fetch(url):
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30
    ) as response:
        return response.read().decode("utf-8")


class RemoteZip(io.RawIOBase):
    """Read ZIP metadata by absolute HTTP byte range, without downloading the OTA."""

    def __init__(self, url, size):
        self.url = url
        self.size = size
        self.position = 0
        self.buffer_start = 0
        self.buffer = b""

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.position

    def seek(self, offset, whence=io.SEEK_SET):
        if whence == io.SEEK_END:
            self.position = self.size + offset
        elif whence == io.SEEK_CUR:
            self.position += offset
        else:
            self.position = offset
        if self.position < 0:
            raise ValueError("Invalid OTA ZIP range")
        return self.position

    def read(self, size=-1):
        if size < 0:
            size = self.size - self.position
        size = min(size, self.size - self.position)
        if size <= 0:
            return b""
        offset = self.position - self.buffer_start
        if 0 <= offset and offset + size <= len(self.buffer):
            result = self.buffer[offset:offset + size]
        else:
            start = min(self.position, max(0, self.size - 4096))
            end = min(self.size - 1, max(self.position + size - 1, start + 4095))
            for attempt in range(3):
                headers = {"Range": f"bytes={start}-{end}"}
                if attempt:
                    headers["Cache-Control"] = "no-cache"
                request = urllib.request.Request(self.url, headers=headers)
                with urllib.request.urlopen(request, timeout=60) as response:
                    if response.status == 206 and response.headers.get(
                        "Content-Range", ""
                    ).startswith(f"bytes {start}-{end}/"):
                        data = response.read()
                        if len(data) == end - start + 1:
                            break
            else:
                raise ValueError(f"Firmware source does not support reliable range reads: {self.url}")
            self.buffer_start = start
            self.buffer = data
            result = data[self.position - start:self.position - start + size]
        self.position += size
        return result


def read_ota_metadata(url, size):
    with zipfile.ZipFile(RemoteZip(url, size)) as package:
        metadata = package.read("META-INF/com/android/metadata").decode("utf-8")
    return dict(line.split("=", 1) for line in metadata.splitlines() if "=" in line)


def main():
    catalog = json.loads(STREAM.read_text())
    known = {image["source_id"] for image in catalog["images"]}
    trusted_hosts = {urllib.parse.urlsplit(image["url"]).hostname for image in catalog["images"]}
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(catalog["index"]).query)
    brand = query["brand"][0]
    error_file = STREAM.with_name("active-discovery-errors.json")
    errors = json.loads(error_file.read_text()) if error_file.exists() else {}

    try:
        page = 0
        while True:
            separator = "&" if "?" in catalog["index"] else "?"
            result = json.loads(fetch(f'{catalog["index"]}{separator}page={page}'))
            for record in result["data"]:
                parts = record["fingerprint"].split("/")
                if len(parts) < 2 or parts[0] != brand or record["id"] in known:
                    continue
                device = parts[1]
                source = urllib.parse.urljoin(catalog["index"], f"/ota/{record['id']}")
                try:
                    body = fetch(source)
                    match = re.search(
                        r'href="(https://[^"]+/packages/ota-api/package/[^"]+\.zip)"',
                        body,
                    )
                    if not match:
                        raise ValueError(f"No original OTA download URL on {source}")
                    url = html.unescape(match.group(1))
                    if urllib.parse.urlsplit(url).hostname not in trusted_hosts:
                        raise ValueError(f"Unexpected OTA distribution host: {url}")
                    with urllib.request.urlopen(
                        urllib.request.Request(url, method="HEAD"), timeout=30
                    ) as response:
                        size = int(response.headers["Content-Length"])
                    if size != record["size"]:
                        raise ValueError(f"OTA size changed at {url}")
                    metadata = read_ota_metadata(url, size)
                    if metadata.get("pre-device") != device:
                        raise ValueError(f"Original OTA device differs: {source}")
                    build = metadata["post-build-incremental"]
                except (urllib.error.URLError, ValueError, zipfile.BadZipFile, KeyError) as exc:
                    errors[str(record["id"])] = str(exc)
                    print(f"OTA discovery failed {source}: {exc}", flush=True)
                    continue

                errors.pop(str(record["id"]), None)
                catalog["images"].append({
                    "id": f'{brand.lower()}-{record["id"]}',
                    "device": device,
                    "build": build,
                    "source_title": record.get("title"),
                    "name": f'{device}-{record["id"]}.zip',
                    "url": url,
                    "bytes": size,
                    "source": source,
                    "source_id": record["id"],
                })
                known.add(record["id"])
                print(f"Discovered original {brand} OTA: {device} build {build}", flush=True)
            page += 1
            if page >= result["pagination"]["pages"]:
                break
    except urllib.error.HTTPError as exc:
        if exc.code != 429:
            raise
        print(f"{brand} OTA index rate-limited", flush=True)
    finally:
        catalog["images"].sort(key=lambda image: image["id"])
        if catalog != json.loads(STREAM.read_text()):
            STREAM.write_text(json.dumps(catalog, indent=2) + "\n")
        if errors or error_file.exists():
            serialized = json.dumps(errors, indent=2) + "\n"
            if not error_file.exists() or error_file.read_text() != serialized:
                error_file.write_text(serialized)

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
