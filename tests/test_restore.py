import hashlib
import io
import json
import sys
import tempfile
import time
import unittest
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import archive
import discover_legacy
import inspect_restore


class Response(io.BytesIO):
    status = 206

    def __init__(self, data, start=0, end=None, total=None):
        super().__init__(data)
        end = start + len(data) - 1 if end is None else end
        self.headers = {"Content-Range": f"bytes {start}-{end}/{end + 1 if total is None else total}"}


class RestoreTests(unittest.TestCase):
    def test_unknown_extension_uses_mfs_signature(self):
        with patch.object(urllib.request, "urlopen", return_value=Response(b"KABT" + b"\0" * 12)) as fetch:
            self.assertTrue(discover_legacy.has_mfs_signature("https://mirror.example/image.3beta"))
            self.assertEqual(fetch.call_args.args[0].headers["Range"], "bytes=0-15")
        with patch.object(urllib.request, "urlopen", return_value=Response(b"PK\3\4" + b"\0" * 12)):
            self.assertFalse(discover_legacy.has_mfs_signature("https://mirror.example/file.docx"))

    def test_zip_inventory_and_partition_hashes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            package = root / "backup.zip"
            payloads = {
                "boot.img": b"ANDROID!" + b"boot",
                "system.img": b"system firmware",
                "vendor.img": b"vendor image",
                "RESTORE.bat": b"update partition boot boot.img\r\nupdate partition system system.img\r\n",
                "picture.png": b"not firmware",
            }
            with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as z:
                for name, data in payloads.items():
                    z.writestr(name, data)
            data = package.read_bytes()
            attempts = []
            def get_range(request, timeout=60):
                start, end = map(int, request.headers["Range"].removeprefix("bytes=").split("-"))
                attempts.append((start, end))
                response = Response(data[start:end + 1], start, end, len(data))
                if len(attempts) == 1:
                    response.status = 200
                return response

            item = {"id": "restore-unknown", "url": "https://mirror.example/backup.zip",
                    "bytes": len(data), "format": "zip", "name": "backup.zip"}
            with patch.object(inspect_restore, "DATA", root / "restore-contents.json"), \
                 patch.object(urllib.request, "urlopen", side_effect=get_range):
                evidence = inspect_restore.inspect([item])
                record = evidence["sources"][item["url"]]
                self.assertEqual(record["type"], "android-flash")
                self.assertEqual({x["name"] for x in record["files"]},
                                 {"boot.img", "system.img", "vendor.img"})
                self.assertEqual(len(record["flash_commands"]), 2)
                self.assertGreaterEqual(len(attempts), 2)
                with patch.object(archive, "DATA", root):
                    self.assertTrue(archive.missing_embedded(item["id"], {}, "restore"))
                    archive.archive_embedded(item["id"], package, root, {},
                                             time.monotonic() + 30, "restore")
                    self.assertFalse(archive.missing_embedded(item["id"], {}, "restore"))
                updated = inspect_restore.inspect([item])
                for image in updated["sources"][item["url"]]["files"]:
                    self.assertEqual(image["sha256"],
                                     hashlib.sha256(payloads[image["name"]]).hexdigest())

    def test_unusual_flash_archive_is_scheduled_by_content(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "restore-contents.json").write_text(json.dumps({"sources": {
                "https://example.org/backup.zip": {"source_id": "restore-unknown",
                    "type": "android-flash", "files": []},
            }}))
            catalogs = {
                "catalog.json": [], "stream4k.json": [], "mfs-modules.json": [],
                "restores.json": [{"id": "restore-unknown", "name": "backup.zip",
                                   "url": "https://example.org/backup.zip", "bytes": 45}],
            }
            tasks = []
            with patch.object(archive, "DATA", root), \
                 patch.object(archive, "read", side_effect=lambda name, key: catalogs[name]), \
                 patch.object(archive, "releases_on_github", return_value={}), \
                 patch.object(archive.archive_inventory, "write"), \
                 patch.object(archive, "archive", side_effect=lambda *args: tasks.append(args)):
                archive.archive_all(time.monotonic() + 30, {}, set())
            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0][3][0][1]["embedded_kind"], "restore")


if __name__ == "__main__":
    unittest.main()
