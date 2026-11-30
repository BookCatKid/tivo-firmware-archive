"""Inspect update installers embedded in official TiVo utility packages."""
import gzip
import hashlib
import re
import subprocess


def inspect(source, workdir):
    raw = gzip.decompress(source.read_bytes())
    if raw.startswith((b"070701", b"070702")):
        archive_format = "newc"
    elif raw.startswith((b"\xc7\x71", b"\x71\xc7")):
        archive_format = "binary"
    else:
        raise ValueError(f"Unknown TiVo utility archive format: {source}")

    package = workdir / "utils.cpio"
    package.write_bytes(raw)
    directory = workdir / "files"
    subprocess.run(
        ["7z", "x", "-y", f"-o{directory}", str(package)],
        check=True, capture_output=True,
    )

    files = []
    links = set()
    versions = set()
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        contents = path.read_bytes()
        files.append({
            "name": path.relative_to(directory).as_posix(),
            "bytes": len(contents),
            "sha256": hashlib.sha256(contents).hexdigest(),
        })
        if b"\0" in contents:
            continue
        text = contents.decode("utf-8", "replace")
        links.update(re.findall(r"https?://[^\s\"'<>]+", text))
        versions.update(re.findall(r"\b\d+\.\d+\.\d+[a-z]?\.(?:v|RC|V)\d+\b", text))

    if not files:
        raise ValueError(f"No files in original TiVo utility archive: {source}")

    return {
        "format": archive_format,
        "files": files,
        "urls": sorted(links),
        "versions": sorted(versions),
    }
