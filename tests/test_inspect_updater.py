"""Regression coverage for the two original TiVo CPIO formats."""
import gzip
import hashlib
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import inspect_updater


def newc(name, contents=b"", mode=0o100644):
    filename = name.encode() + b"\0"
    fields = (1, mode, 0, 0, 1, 0, len(contents), 0, 0, 0, 0, len(filename), 0)
    entry = b"070701" + b"".join(f"{value:08x}".encode() for value in fields) + filename
    entry += b"\0" * (-len(entry) % 4)
    entry += contents
    return entry + b"\0" * (-len(entry) % 4)


def binary(name, contents=b"", mode=0o100644, endian="<"):
    filename = name.encode() + b"\0"
    header = struct.pack(
        endian + "13H", 0x71C7, 1, 1, mode, 0, 0, 1, 0, 0, 0,
        len(filename), len(contents) >> 16, len(contents) & 0xFFFF,
    )
    entry = header + filename
    entry += b"\0" * (-len(entry) % 2)
    entry += contents
    return entry + b"\0" * (-len(entry) % 2)


class OriginalUpdaterTests(unittest.TestCase):
    def inspect(self, contents):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "utils.tar.gz"
            path.write_bytes(gzip.compress(contents))
            return inspect_updater.inspect(path)

    def test_newc_files_and_versions(self):
        script = b"version 21.9.1.v9 and https://example.test/update\n"
        data = (newc(".", mode=0o40755)
                + newc("SwInstall.tcl", script)
                + newc("updateroot", b"\0\xff")
                + newc("TRAILER!!!", mode=0))
        result = self.inspect(data)
        self.assertEqual(result["format"], "newc")
        self.assertEqual([item["name"] for item in result["files"]],
                         ["SwInstall.tcl", "updateroot"])
        self.assertEqual(result["files"][0]["sha256"], hashlib.sha256(script).hexdigest())
        self.assertEqual(result["versions"], ["21.9.1.v9"])
        self.assertEqual(result["urls"], ["https://example.test/update"])

    def test_binary_cpio_both_endiannesses_and_link_entries(self):
        large = b"update-root" * 8000
        for endian in ("<", ">"):
            with self.subTest(endian=endian):
                data = (binary("updateroot", large, endian=endian)
                        + binary("fixes/rc.arch", b"../../etc/rc.d/rc.arch",
                                 mode=0o120777, endian=endian)
                        + binary("TRAILER!!!", mode=0, endian=endian))
                result = self.inspect(data)
                self.assertEqual(result["format"], "binary")
                self.assertEqual([item["name"] for item in result["files"]],
                                 ["fixes/rc.arch", "updateroot"])
                self.assertEqual(result["files"][1]["bytes"], len(large))
                self.assertEqual(result["files"][1]["sha256"],
                                 hashlib.sha256(large).hexdigest())

    def test_invalid_cpio_does_not_produce_firmware_evidence(self):
        with self.assertRaises(ValueError):
            self.inspect(b"070701")
        with self.assertRaises(ValueError):
            self.inspect(newc("../escape", b"bad") + newc("TRAILER!!!", mode=0))


if __name__ == "__main__":
    unittest.main()
