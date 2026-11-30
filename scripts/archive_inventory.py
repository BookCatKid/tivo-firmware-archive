"""Record every known source asset not yet present in GitHub Releases."""
import json
import re
import urllib.parse
from pathlib import Path

DATA = Path("data")
LIMIT = 2 * 1024**3


def read(filename, key):
    return json.loads((DATA / filename).read_text())[key]


def write(releases, unavailable):
    missing = []

    def expect(tag, name, source, size=None):
        assets = releases.get(tag, {})
        if size is not None and size > LIMIT:
            part = LIMIT // 2
            done = all(
                assets.get(f"{name}.part{i:03d}") == min(part, size - i * part)
                for i in range((size + part - 1) // part)
            ) and f"{name}.sha256" in assets
        else:
            done = name in assets and (size is None or assets[name] == size)
        if not done:
            missing.append({
                "release": tag,
                "asset": name,
                "source": source,
                "status": "source-404" if source in unavailable else "not-archived",
            })

    for item in read("catalog.json", "releases"):
        version = item["version"]
        tag = "firmware-" + version.split("-", 1)[0]
        expect(tag, version + "--manifest.txt.gz", item["manifest"])
        for file in item["files"]:
            variants = file.get("cdn") or [{"name": file["name"], "bytes": file.get("bytes")}]
            for variant in variants:
                name = variant["name"]
                expect(tag, version + "--" + name,
                       item["manifest"].rsplit("/", 1)[0] + "/" + urllib.parse.quote(name),
                       variant["bytes"])

    for item in read("stream4k.json", "images"):
        expect(item["id"], item["name"], item["url"], item["bytes"])

    for item in read("restores.json", "images"):
        asset = re.sub(r"[^A-Za-z0-9._-]+", "-", item["name"])
        expect(item["id"], f'{item["id"]}--{asset}', item["url"], item["bytes"])

    for model in read("mfs-modules.json", "models"):
        for file in model["files"]:
            asset = re.sub(r"[^A-Za-z0-9._-]+", "-", model["model"] + "-" + file["name"])
            expect(model["id"], asset, file["url"], file["bytes"])

    for catalog in DATA.glob("*-firmware.json"):
        family = catalog.stem
        for item in read(catalog.name, "images"):
            expect(f"tivo-{family}", item["asset"],
                   ", ".join(item["sources"]), item["bytes"])

    result = {"missing_assets": sorted(missing, key=lambda item: (
        item["release"], item["asset"]
    ))}
    path = DATA / "archive-gaps.json"
    if not path.exists() or json.loads(path.read_text()) != result:
        path.write_text(json.dumps(result, indent=2) + "\n")
