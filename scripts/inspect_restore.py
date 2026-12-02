"""Inspect historical TiVo restore ZIPs using verified HTTP byte ranges."""
import json
import re
import zipfile
from pathlib import Path

from discover_active import RemoteZip

DATA = Path("data/restore-contents.json")


def inspect(images):
    records = json.loads(DATA.read_text()) if DATA.exists() else {"sources": {}, "errors": {}}
    for item in images:
        if item["format"] != "zip":
            continue
        try:
            with zipfile.ZipFile(RemoteZip(item["url"], item["bytes"])) as archive:
                old = records["sources"].get(item["url"], {})
                previous = {row["name"]: row for row in old.get("files", [])}
                files = []
                names = set()
                for entry in archive.infolist():
                    if entry.is_dir():
                        continue
                    names.add(entry.filename)
                    if not entry.filename.lower().endswith((
                        ".img", ".vhd", ".mfs", ".tbk", ".bak", ".iso", ".bin",
                        ".hex", ".fw", ".rom", ".zip", ".cpio", ".new.dat.br",
                    )):
                        continue
                    file = {
                        "name": entry.filename,
                        "bytes": entry.file_size,
                        "compressed_bytes": entry.compress_size,
                        "crc32": f"{entry.CRC:08x}",
                    }
                    earlier = previous.get(entry.filename, {})
                    if all(earlier.get(field) == value for field, value in file.items()):
                        if "sha256" in earlier:
                            file["sha256"] = earlier["sha256"]
                    files.append(file)
                commands = []
                for entry in archive.infolist():
                    if not entry.filename.lower().endswith((".bat", ".sh")):
                        continue
                    script = archive.read(entry).decode("utf-8", "replace")
                    commands.extend(
                        {"partition": partition, "image": image}
                        for partition, image in re.findall(
                            r"(?im)^\s*update\s+partition\s+(\S+)\s+(\S+)\s*$",
                            script,
                        )
                        if image in names
                    )
                android = {"boot.img", "system.img"}.issubset(names)
                records["sources"][item["url"]] = {
                    "source_id": item["id"],
                    "bytes": item["bytes"],
                    "type": "android-flash" if android else "zip",
                    "file_count": len(names),
                    "files": files,
                    "flash_commands": commands,
                }
                records["errors"].pop(item["url"], None)
                print(f"Inspected restore ZIP: {item['name']} ({len(files)} firmware components)", flush=True)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            records["errors"][item["url"]] = str(exc)
            print(f"Could not inspect restore ZIP: {item['name']} ({exc})", flush=True)
    serialized = json.dumps(records, separators=(",", ":")) + "\n"
    if not DATA.exists() or DATA.read_text() != serialized:
        DATA.write_text(serialized)
    return records
