import hashlib
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import archive


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.data = archive.DATA
        self.limit = archive.RELEASE_FILE_LIMIT
        archive.DATA = Path(self.scratch.name)
        self.assets = {}
        self.uploaded = []
        self.github = patch.object(archive, "github", side_effect=self.fake_github)
        self.github.start()
        self.env = patch.dict(os.environ, {"GITHUB_REPOSITORY": "BookCatKid/tivo-firmware-archive"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.github.stop()
        archive.DATA = self.data
        archive.RELEASE_FILE_LIMIT = self.limit
        self.scratch.cleanup()

    def fake_github(self, *args):
        if args[:2] == ("release", "download"):
            (Path(args[6]) / args[4]).write_bytes(self.assets[args[4]])
        elif args[:2] == ("release", "upload"):
            for value in args[3:]:
                path = Path(value)
                if path.is_file():
                    self.assets[path.name] = path.read_bytes()
                    self.uploaded.append(path.name)

    def source(self, name, contents):
        path = archive.DATA / name
        path.write_bytes(contents)
        return {"url": path.as_uri(), "bytes": len(contents),
                "sha256_wire": hashlib.sha256(contents).hexdigest()}

    def run_archive(self, tag, downloads, existing=None):
        archive.archive(tag, tag, "Original firmware", downloads,
                        {} if existing is None else existing,
                        archive.time.monotonic() + 30, {}, set())

    def test_upload_precedes_next_source(self):
        item = self.source("first.bin", b"original firmware")
        with self.assertRaises(urllib.error.URLError):
            self.run_archive("first", [
                ("first.bin", item),
                ("missing.bin", {"url": "file:///not-present-tivo-firmware", "bytes": 12}),
            ])
        self.assertEqual(self.assets["first.bin"], b"original firmware")

    def test_large_files_resume_verified_release_chunks(self):
        archive.RELEASE_FILE_LIMIT = 32
        data = bytes(range(95))
        item = self.source("large.bin", data)
        self.assets["archive.bin.part000"] = data[:16]
        existing = {"large": {"archive.bin.part000": 16}}
        self.run_archive("large", [("archive.bin", item)], existing)
        rebuilt = b"".join(self.assets[f"archive.bin.part{i:03d}"] for i in range(6))
        self.assertEqual(rebuilt, data)
        self.assertEqual(self.assets["archive.bin.sha256"].decode().split()[0],
                         hashlib.sha256(data).hexdigest())
        self.uploaded.clear()
        self.run_archive("large", [("archive.bin", item)], existing)
        self.assertEqual(self.uploaded, [])

    def test_conflicting_release_asset_preserves_new_source(self):
        contents = b"new source content"
        item = self.source("new.bin", contents)
        self.assets["existing.bin"] = b"old"
        existing = {"collision": {"existing.bin": 3}}
        self.run_archive("collision", [("existing.bin", item)], existing)
        issue = json.loads((archive.DATA / "integrity-issues.json").read_text())[
            "collision/existing.bin"
        ]
        self.assertEqual(issue["status"], "unverified")
        self.assertEqual(self.assets[issue["asset"]], contents)
        self.assertEqual(self.assets["existing.bin"], b"old")

    def test_changed_cdn_source_keeps_original(self):
        item = self.source("updated.bin", b"updated official bytes")
        item["source_changed"] = 10
        self.assets["official.bin"] = b"original source"
        existing = {"official": {"official.bin": 15}}
        self.run_archive("official", [("official.bin", item)], existing)
        issue = json.loads((archive.DATA / "integrity-issues.json").read_text())[
            "official/official.bin"
        ]
        self.assertEqual(issue["status"], "corrupt")
        self.assertEqual(self.assets[issue["asset"]], b"updated official bytes")
        self.assertEqual(self.assets["official.bin"], b"original source")

    def test_every_category_gets_work_before_next_modern_release(self):
        sources = {
            "stream4k.json": [{"id": "stream4k-a", "build": None, "device": "device",
                               "source": "source", "name": "ota.zip"}],
            "catalog.json": [{"version": "20.7.4.RC12-848-6",
                              "manifest": "https://example.org/manifest.txt.gz",
                              "files": []}],
            "mfs-modules.json": [{"id": "mfs-a", "model": "model",
                                  "source": "source", "files": []}],
            "restores.json": [{"id": "restore-a", "name": "restore",
                               "url": "https://example.org/restore", "bytes": 5}],
        }
        names = []
        with patch.object(archive, "read", side_effect=lambda name, field: sources[name]), \
             patch.object(archive, "releases_on_github", return_value={}), \
             patch.object(archive.archive_inventory, "write"), \
             patch.object(archive, "archive", side_effect=lambda tag, *args: names.append(tag)):
            archive.archive_all(archive.time.monotonic() + 30, {}, set())
        self.assertEqual(names, ["stream4k-a", "firmware-20.7.4.RC12", "mfs-a", "restore-a"])


if __name__ == "__main__":
    unittest.main()
