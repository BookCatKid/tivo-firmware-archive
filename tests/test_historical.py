import hashlib
import io
import json
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import discover_historical


class HistoricalTests(unittest.TestCase):
    def test_discovers_partition_build_versions_from_mfs_dump(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            root = "https://mirror.example/dump/"
            (data / "mfs-modules.json").write_text(json.dumps({"models": [
                {"model": "TiVo Premiere", "source": root + "MFS/"},
                {"model": "Other", "source": "https://mirror.example/other/"},
            ]}))

            def listing(*entries):
                return "".join(
                    f'<tr><td>{kind}</td><td><a href="{name}">{name}</a></td></tr>'
                    for kind, name in entries
                ).encode()

            version = b"branch @123 2018.05.02-0628\n2018.05.02-0628 20.7.4.RC42-746-2\n"
            previous_version = b"old-branch @456\n2010.07.02-1326 14.5-01-3\n"
            routes = {
                root: listing(("DIR", "MFS/"), ("DIR", "SquashFS/"),
                              ("DIR", "ext2/"), ("DIR", "../elsewhere/")),
                root + "SquashFS/": listing(("DIR", "etc/")),
                root + "ext2/": listing(("DIR", "etc/")),
                root + "SquashFS/etc/": listing(("-", "build-version")),
                root + "ext2/etc/": listing(("-", "build-version")),
                root + "SquashFS/etc/build-version": version,
                root + "ext2/etc/build-version": previous_version,
            }
            requested = []

            def fetch(url, timeout=30):
                requested.append(url)
                return io.BytesIO(routes[url])

            with patch.object(urllib.request, "urlopen", side_effect=fetch):
                builds = discover_historical.rootfs_builds(data, [])
                self.assertEqual({row["software"] for row in builds},
                                 {"20.7.4.RC42-746-2", "14.5-01-3"})
                self.assertEqual({row["component"] for row in builds}, {"SquashFS", "ext2"})
                current = next(row for row in builds if row["component"] == "SquashFS")
                self.assertEqual(current["sha256_wire"], hashlib.sha256(version).hexdigest())
                self.assertEqual(current["source_kind"], "third_party_extracted_rootfs")
                self.assertEqual(current["build_branch"], "branch")
                self.assertEqual(current["build_id"], "@123")
                self.assertEqual(current["build_date"], "2018.05.02-0628")
                self.assertEqual(discover_historical.rootfs_builds(data, builds), builds)
                self.assertEqual(requested.count(root + "SquashFS/etc/build-version"), 1)
                self.assertEqual(requested.count(root + "ext2/etc/build-version"), 1)
                self.assertNotIn("https://mirror.example/elsewhere/", requested)

    def test_rejects_invalid_component_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            root = "https://mirror.example/dump/"
            (data / "mfs-modules.json").write_text(json.dumps({"models": [
                {"model": "TiVo", "source": root + "MFS/"},
            ]}))
            routes = {
                root: b'<tr><td>DIR</td><td><a href="ext2/">ext2/</a></td>',
                root + "ext2/": b'<tr><td>DIR</td><td><a href="etc/">etc/</a></td>',
                root + "ext2/etc/": b'<tr><td>-</td><td><a href="build-version">build-version</a></td>',
                root + "ext2/etc/build-version": b"not a TiVo build file",
            }
            with patch.object(urllib.request, "urlopen",
                              side_effect=lambda url, timeout=30: io.BytesIO(routes[url])):
                self.assertEqual(discover_historical.rootfs_builds(data, []), [])

    def test_mfs_active_alias_records_its_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            source = "https://mirror.example/SwSystem/version"
            content = b"TiVo SwSystem object"
            digest = hashlib.sha256(content).hexdigest()
            model = {"model": "TiVo", "files": [
                {"name": "SwSystem/version", "url": source, "bytes": len(content),
                 "sha256_wire": digest},
                {"name": "SwSystem/ACTIVE", "url": "https://mirror.example/SwSystem/ACTIVE",
                 "bytes": len(content), "sha256_wire": digest},
            ]}
            (data / "mfs-modules.json").write_text(json.dumps({"models": [model]}))
            with patch.object(urllib.request, "urlopen", return_value=io.BytesIO(content)):
                evidence = discover_historical.inspect_mfs(data)
            self.assertTrue(evidence["objects"][0]["active_alias_matches"])
            self.assertEqual(evidence["objects"][0]["active_alias_sha256"], digest)
            self.assertEqual(evidence["objects"][0]["active_alias_source"], model["files"][1]["url"])
            self.assertEqual(evidence["objects"][0]["module_fsids"], [])
            model["files"][1]["sha256_wire"] = "0" * 64
            (data / "mfs-modules.json").write_text(json.dumps({"models": [model]}))
            with patch.object(urllib.request, "urlopen", return_value=io.BytesIO(content)):
                changed = discover_historical.inspect_mfs(data)
            self.assertFalse(changed["objects"][0]["active_alias_matches"])


if __name__ == "__main__":
    unittest.main()
