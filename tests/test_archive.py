import gzip
import hashlib
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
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

    def test_discovery_expands_through_multiple_verified_families(self):
        catalog = archive.DATA / "catalog.json"
        catalog.write_text(json.dumps({"releases": [
            {
                "version": f"21.9.1.v{revision}-840-6",
                "manifest": f"https://original.example/SwSystem/21.9.1.v{revision}-840-6/manifest.txt.gz",
                "manifest_sha256": "a" * 64,
                "platforms": ["D69"],
                "files": [{"name": "utils.tar.gz", "bytes": 10}],
            }
            for revision in (1, 3)
        ]}))
        (archive.DATA / "checked.json").write_text(json.dumps(["21.0.0.v3-840-6"]))
        (archive.DATA / "official-versions.json").write_text("[]")
        (archive.DATA / "updater-evidence.json").write_text('{"sources":{}}')

        requested = []

        def fetch(request, timeout=30):
            url = request.full_url if isinstance(request, urllib.request.Request) else request
            version = url.split("/SwSystem/")[1].split("/")[0]
            requested.append(version)
            if version not in ("21.9.1.v2-840-6", "21.9.2.v1-840-6",
                               "21.9.3.v1-840-6"):
                raise urllib.error.HTTPError(url, 404, "not found", {}, None)

            class Response:
                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return None

                def read(self):
                    body = (f"version {version}\nD69 {{\n    utils.tar.gz {{\n"
                            "        xsize 10\n    }\n}\n")
                    return gzip.compress(body.encode())

            return Response()

        with (
            patch.object(archive, "CATALOG", catalog),
            patch.object(archive.discover_historical, "inspect_mfs", return_value={"objects": []}),
            patch.object(archive.discover_historical, "fingerprint_modules"),
            patch.object(archive.discover_historical, "inspect_installers"),
            patch.object(archive.discover_historical, "rootfs_builds",
                         return_value=[{"software": "14.5-01-3",
                                        "source_kind": "third_party_extracted_rootfs"}]),
            patch.object(archive.discover_historical, "sources", return_value=([], [])),
            patch.object(archive.discover_historical, "candidates", return_value=[]),
            patch.object(archive, "resolve_official_bundles"),
            patch.object(archive, "inspect_official_updaters"),
            patch.object(urllib.request, "urlopen", side_effect=fetch),
        ):
            archive.discover(archive.time.monotonic() + 30, set())

        releases = {item["version"] for item in json.loads(catalog.read_text())["releases"]}
        self.assertIn("21.9.1.v2-840-6", releases)
        self.assertIn("21.9.2.v1-840-6", releases)
        self.assertIn("21.9.3.v1-840-6", releases)
        self.assertFalse(any(version.startswith("21.0.0.") for version in requested))
        self.assertIn("14.5-01-3", requested)
        self.assertNotIn("14.5-01-3", releases)
        self.assertEqual(json.loads((archive.DATA / "historical-update-evidence.json").read_text())[
            "rootfs_builds"][0]["source_kind"], "third_party_extracted_rootfs")
        self.assertIn("21.9.4.v1-840-6",
                      json.loads((archive.DATA / "checked.json").read_text()))

    def test_neighboring_minor_families_use_verified_hardware_targets(self):
        record = {"version": "20.7.4.RC4-848-6"}
        candidates = archive.neighboring_family_candidates({record["version"]: record}, set())
        self.assertIn("20.6.4.RC4-848-6", candidates)
        self.assertIn("20.8.4.RC4-848-6", candidates)
        self.assertIn("20.7.3.RC4-848-6", candidates)
        self.assertIn("20.7.5.RC4-848-6", candidates)

    def test_large_release_groups_cannot_starve_other_software_families(self):
        catalog = [
            {"version": f"{base}-840-6", "manifest": f"https://example.org/{base}/manifest.txt.gz",
             "files": [{"name": "utils.tar.gz", "bytes": 12}]}
            for base in ("20.7.1.RC1", "20.7.2.RC1", "21.9.1.v1", "21.9.2.v1")
        ]
        captured = []
        sources = {
            "stream4k.json": [], "catalog.json": catalog,
            "mfs-modules.json": [], "restores.json": [],
        }
        with (
            patch.object(archive, "read", side_effect=lambda name, field: sources[name]),
            patch.object(archive, "releases_on_github", return_value={}),
            patch.object(archive.archive_inventory, "write"),
            patch.object(archive, "archive", side_effect=lambda *args: captured.append(args)),
        ):
            archive.archive_all(archive.time.monotonic() + 30, {}, set())

        self.assertEqual(
            [task[0] for task in captured[:4]],
            ["firmware-20.7.1.RC1", "firmware-21.9.1.v1",
             "firmware-20.7.1.RC1", "firmware-21.9.1.v1"],
        )
        self.assertEqual(len(captured), 8)
        self.assertTrue(all(len(task[3]) == 1 for task in captured))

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
