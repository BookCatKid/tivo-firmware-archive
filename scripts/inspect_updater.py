"""Inspect original TiVo utility CPIO archives."""
import gzip
import hashlib
import re
import struct
from pathlib import PurePosixPath


def cpio_files(data):
    files = {}
    offset = 0
    while offset < len(data):
        if data[offset:offset + 6] in (b"070701", b"070702"):
            header = data[offset:offset + 110]
            if len(header) != 110:
                raise ValueError("Truncated newc header")
            fields = [int(header[6 + i * 8:14 + i * 8], 16) for i in range(13)]
            mode, size, namesize = fields[1], fields[6], fields[11]
            start = offset + 110
            content_start = (start + namesize + 3) & ~3
            next_offset = (content_start + size + 3) & ~3
        elif data[offset:offset + 2] in (b"\xc7\x71", b"\x71\xc7"):
            endian = "<" if data[offset:offset + 2] == b"\xc7\x71" else ">"
            if len(data) - offset < 26:
                raise ValueError("Truncated binary CPIO header")
            fields = struct.unpack_from(endian + "13H", data, offset)
            mode, namesize = fields[3], fields[10]
            size = (fields[11] << 16) | fields[12]
            start = offset + 26
            content_start = (start + namesize + 1) & ~1
            next_offset = (content_start + size + 1) & ~1
        elif not data[offset:].strip(b"\0"):
            break
        else:
            raise ValueError("Invalid CPIO header")

        name = data[start:start + namesize]
        if not namesize or len(name) != namesize or name[-1] != 0 or next_offset > len(data):
            raise ValueError("Invalid CPIO entry")
        path = PurePosixPath(name[:-1].decode("utf-8", "replace"))
        if str(path) == "TRAILER!!!":
            break
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Unsafe CPIO entry")
        if (mode & 0o170000) in (0o100000, 0o120000):
            files[path.as_posix()] = data[content_start:content_start + size]
        offset = next_offset
    return files


def inspect(source):
    raw = gzip.decompress(source.read_bytes())
    if raw.startswith((b"070701", b"070702")):
        archive_format = "newc"
    elif raw.startswith((b"\xc7\x71", b"\x71\xc7")):
        archive_format = "binary"
    else:
        raise ValueError("Unknown TiVo utility archive format")

    files = []
    links = set()
    versions = set()
    for name, contents in sorted(cpio_files(raw).items()):
        files.append({
            "name": name,
            "bytes": len(contents),
            "sha256": hashlib.sha256(contents).hexdigest(),
        })
        if b"\0" in contents:
            continue
        text = contents.decode("utf-8", "replace")
        links.update(re.findall(r"https?://[^\s\"'<>]+", text))
        versions.update(re.findall(r"\b\d+\.\d+\.\d+[a-z]?\.(?:v|RC|V)\d+\b", text))
    if not files:
        raise ValueError("No files in original TiVo utility archive")

    return {
        "format": archive_format,
        "files": files,
        "urls": sorted(links),
        "versions": sorted(versions),
    }
