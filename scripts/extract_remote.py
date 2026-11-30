"""Extract UEI remote firmware from the filesystems inside TiVo updates."""
import gzip
import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path

UEI_HEADER = b"\xff\x00\xff\xff"


def filesystem(ota, partition, directory, check_time):
    with zipfile.ZipFile(ota) as package:
        transfers = package.read(f"{partition}.transfer.list").decode().splitlines()

    unpack = subprocess.Popen(
        ["unzip", "-p", str(ota), f"{partition}.new.dat.br"],
        stdout=subprocess.PIPE,
    )
    decode = subprocess.Popen(
        ["brotli", "-d", "-c"], stdin=unpack.stdout, stdout=subprocess.PIPE,
    )
    unpack.stdout.close()
    image = directory / f"{partition}.img"
    try:
        with image.open("wb") as out:
            out.truncate(int(transfers[1]) * 4096)
            for line in transfers[4:]:
                action, _, ranges = line.partition(" ")
                if action != "new":
                    continue
                numbers = [int(n) for n in ranges.split(",")]
                for start, stop in zip(numbers[1::2], numbers[2::2]):
                    check_time()
                    out.seek(start * 4096)
                    left = (stop - start) * 4096
                    while left:
                        block = decode.stdout.read(min(left, 1024 * 1024))
                        if not block:
                            raise ValueError(f"Truncated {partition} partition")
                        out.write(block)
                        left -= len(block)
            if decode.stdout.read(1):
                raise ValueError(f"Unexpected {partition} partition data")
        if decode.wait() or unpack.wait():
            raise ValueError(f"Cannot decompress {partition} partition")
    finally:
        decode.stdout.close()
        if decode.poll() is None:
            decode.kill()
        if unpack.poll() is None:
            unpack.kill()
        decode.wait()
        unpack.wait()
    return image


def image_paths(image):
    listing = subprocess.check_output(
        ["7z", "l", "-slt", str(image)], text=True,
    )
    return re.findall(r"(?m)^Path = (.+)$", listing)


def intel_hex(data):
    if not data.startswith(b":"):
        return False
    eof = False
    lines = data.splitlines()
    for index, line in enumerate(lines):
        try:
            if not line.startswith(b":"):
                return False
            record = bytes.fromhex(line[1:].decode("ascii"))
        except (ValueError, UnicodeDecodeError):
            return False
        if len(record) < 5 or len(record) != record[0] + 5 or sum(record) % 256:
            return False
        if record[3] == 1:
            if index != len(lines) - 1 or record[0]:
                return False
            eof = True
    return eof


def save(data, name, location, directory, found):
    if data.startswith(UEI_HEADER):
        kind = "remote"
    elif intel_hex(data):
        kind = "adapter"
    else:
        return
    sha = hashlib.sha256(data).hexdigest()
    target = directory / sha / Path(name).name
    target.parent.mkdir(exist_ok=True)
    if not target.exists():
        target.write_bytes(data)
    found.append((target, location, kind))


def scan_image(image, directory, check_time, updaters=None):
    found = []
    apk = directory / "package.apk"
    for path in image_paths(image):
        check_time()
        if path.lower().endswith(".apk"):
            with apk.open("wb") as out:
                subprocess.run(
                    ["7z", "e", "-so", str(image), path], stdout=out, check=True,
                )
            try:
                with zipfile.ZipFile(apk) as package:
                    dex = b"".join(package.read(name) for name in package.namelist()
                                   if re.fullmatch(r"classes\d*\.dex", name))
                    capabilities = []
                    if b"Landroid/os/UpdateEngine;" in dex and b"payload.bin" in dex:
                        capabilities.append("android_ab_ota")
                    if b"updateFirmware" in dex and b"IFirmwareUpdateCallback" in dex:
                        capabilities.append("uei_remote_firmware")
                    if capabilities and updaters is not None:
                        updaters.append({
                            "path": path,
                            "sha256": hashlib.sha256(apk.read_bytes()).hexdigest(),
                            "capabilities": capabilities,
                        })
                    for member in package.infolist():
                        if member.is_dir() or re.fullmatch(r"classes\d*\.dex", member.filename):
                            continue
                        with package.open(member) as source:
                            prefix = source.read(len(UEI_HEADER))
                            if prefix != UEI_HEADER and not prefix.startswith(b":"):
                                continue
                            data = prefix + source.read()
                        save(data, member.filename, f"{path}!{member.filename}",
                             directory, found)
            finally:
                apk.unlink()
        elif ("/firmware/" in f"/{path}".lower() or
              "/remote/" in f"/{path}".lower()) and path.lower().endswith(
                  (".bin", ".enc", ".hex", ".fw", ".dfu")
              ):
            data = subprocess.check_output(["7z", "e", "-so", str(image), path])
            save(data, path, path, directory, found)
    return found


def extract(ota, directory, check_time):
    with zipfile.ZipFile(ota) as package:
        paths = set(package.namelist())
    partitions = sorted(
        name.removesuffix(".new.dat.br")
        for name in paths
        if name.endswith(".new.dat.br") and
        name.removesuffix(".new.dat.br") + ".transfer.list" in paths
    )
    if not partitions:
        raise ValueError("OTA uses an unsupported filesystem update format")
    found = []
    updaters = []
    for partition in partitions:
        check_time()
        image = filesystem(ota, partition, directory, check_time)
        try:
            discovered = []
            found.extend(
                (path, f"{partition}/{location}", kind)
                for path, location, kind in scan_image(image, directory, check_time, discovered)
            )
            updaters.extend({**entry, "path": f"{partition}/{entry['path']}"}
                            for entry in discovered)
        finally:
            image.unlink()
    (directory / "android-updaters.json").write_text(json.dumps(updaters, indent=2) + "\n")
    return found


def extract_dvr(package, directory, check_time):
    image = directory / "root.squashfs"
    with gzip.open(package, "rb") as source, image.open("wb") as out:
        while block := source.read(1024 * 1024):
            check_time()
            out.write(block)
    try:
        return scan_image(image, directory, check_time)
    finally:
        image.unlink()
