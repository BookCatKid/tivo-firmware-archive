"""Extract embedded TiVo remote firmware from an official Stream 4K OTA."""
import gzip
import re
import subprocess
import zipfile
from pathlib import Path


FIRMWARE = re.compile(r"(?:TV[0-9A-Z]+_\d{4}\.\d{2}\.\d{2}_OTA\.bin|UE\d+_NMEG_[0-9.]+\.bin\.enc)")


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


def extract(ota, directory, check_time):
    found = []
    for partition in ("system", "odm"):
        with zipfile.ZipFile(ota) as package:
            if f"{partition}.new.dat.br" not in package.namelist():
                continue
        image = filesystem(ota, partition, directory, check_time)
        listing = subprocess.check_output(
            ["7z", "l", "-slt", str(image)], text=True,
        )
        paths = re.findall(r"(?m)^Path = (.+)$", listing)
        if partition == "system":
            apks = [path for path in paths if path.endswith(".apk") and
                    ("RemoteOTA" in path or "UAS_SDK" in path)]
            for path in apks:
                check_time()
                apk_file = directory / Path(path).name
                with apk_file.open("wb") as out:
                    subprocess.run(
                        ["7z", "e", "-so", str(image), path], stdout=out, check=True,
                    )
                with zipfile.ZipFile(apk_file) as apk:
                    for name in apk.namelist():
                        if FIRMWARE.fullmatch(Path(name).name) and name.startswith("assets/"):
                            target = directory / Path(name).name
                            target.write_bytes(apk.read(name))
                            found.append((target, f"{partition}/{path}!{name}"))
                apk_file.unlink()
        else:
            for path in paths:
                if path.startswith("etc/") and FIRMWARE.fullmatch(Path(path).name):
                    target = directory / Path(path).name
                    with target.open("wb") as out:
                        subprocess.run(
                            ["7z", "e", "-so", str(image), path], stdout=out, check=True,
                        )
                    found.append((target, f"{partition}/{path}"))
        image.unlink()
    return found


def extract_dvr(package, directory, check_time):
    image = directory / "root.squashfs"
    with gzip.open(package, "rb") as source, image.open("wb") as out:
        while block := source.read(1024 * 1024):
            check_time()
            out.write(block)
    listing = subprocess.check_output(["7z", "l", "-slt", str(image)], text=True)
    found = []
    for path in re.findall(r"(?m)^Path = (.+)$", listing):
        if not path.startswith("platform/tvlib/firmware/rcu/"):
            continue
        if not path.endswith((".bin", ".enc")):
            continue
        check_time()
        target = directory / Path(path).name
        with target.open("wb") as out:
            subprocess.run(["7z", "e", "-so", str(image), path],
                           stdout=out, check=True)
        found.append((target, path))
    image.unlink()
    return found
