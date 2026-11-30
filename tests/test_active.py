import io
import json
import re
import sys
import tempfile
import unittest
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import discover_active


class FakeResponse:
    status = 206

    def __init__(self, data, content_range=None):
        self.data = data
        self.headers = {"Content-Range": content_range,
                        "Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return self.data


class ActiveDiscoveryTests(unittest.TestCase):
    def test_metadata_is_read_from_original_zip_ranges(self):
        source = io.BytesIO()
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("META-INF/com/android/metadata",
                             "pre-device=NEW_OPERATOR\npost-build-incremental=6760\n")
            archive.writestr("system.img", b"firmware" * 200)
        data = source.getvalue()
        ranges = []

        def get_range(request, timeout=60):
            match = re.fullmatch(r"bytes=(\d+)-(\d+)", request.headers["Range"])
            start, end = map(int, match.groups())
            ranges.append((start, end))
            return FakeResponse(data[start:end + 1],
                                f"bytes {start}-{end}/{len(data)}")

        with patch.object(urllib.request, "urlopen", side_effect=get_range):
            metadata = discover_active.read_ota_metadata("https://original.example/ota.zip",
                                                         len(data))
        self.assertEqual(metadata["pre-device"], "NEW_OPERATOR")
        self.assertEqual(metadata["post-build-incremental"], "6760")
        self.assertTrue(ranges)
        self.assertLess(sum(end - start + 1 for start, end in ranges), len(data) * 2)

    def test_discovers_new_operator_devices_on_every_index_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            stream = base / "stream4k.json"
            os_versions = base / "tivo-os.json"
            stream.write_text(json.dumps({
                "index": "https://catalog.example/api/ota/list?brand=eSTREAM4K",
                "images": [{"source_id": 7, "id": "stream4k-7",
                            "device": "ORIGINAL",
                            "url": "https://android.googleapis.com/packages/ota-api/package/old.zip"}],
            }))
            os_versions.write_text(json.dumps({"source": "https://maker.example/versions",
                                               "versions": ["v1.2.3"]}))

            def record(identifier, brand, device):
                return {"id": identifier, "fingerprint": f"{brand}/{device}/build",
                        "title": f"{device} OTA", "size": identifier * 100}

            def fetch(url):
                if "page=0" in url:
                    return json.dumps({"data": [record(7, "eSTREAM4K", "ORIGINAL"),
                                               record(8, "OTHER", "NOT_A_TIVO"),
                                               record(9, "eSTREAM4K", "OPERATOR_A")],
                                       "pagination": {"pages": 2}})
                if "page=1" in url:
                    return json.dumps({"data": [record(10, "eSTREAM4K", "OPERATOR_B")],
                                       "pagination": {"pages": 2}})
                if "/ota/" in url:
                    ident = int(url.rsplit("/", 1)[1])
                    return (f'<a href="https://android.googleapis.com/'
                            f'packages/ota-api/package/{ident}.zip">Download</a>')
                if url == "https://maker.example/versions":
                    return "v1.2.3"
                raise AssertionError(url)

            def head(req, timeout=30):
                ident = int(req.full_url.rsplit("/", 1)[1].removesuffix(".zip"))
                response = FakeResponse(b"")
                response.status = 200
                response.headers["Content-Length"] = str(ident * 100)
                return response

            with patch.object(discover_active, "STREAM", stream), \
                 patch.object(discover_active, "TIVO_OS", os_versions), \
                 patch.object(discover_active, "fetch", side_effect=fetch), \
                 patch.object(discover_active, "read_ota_metadata",
                              side_effect=lambda url, size: {
                                  "pre-device": "OPERATOR_A" if size == 900 else "OPERATOR_B",
                                  "post-build-incremental": str(size),
                              }), \
                 patch.object(urllib.request, "urlopen", side_effect=head):
                discover_active.main()

            catalog = json.loads(stream.read_text())
            variants = {row["device"]: row for row in catalog["images"]}
            self.assertEqual(set(variants), {"ORIGINAL", "OPERATOR_A", "OPERATOR_B"})
            self.assertEqual(variants["OPERATOR_A"]["build"], "900")
            self.assertEqual(variants["OPERATOR_B"]["id"], "estream4k-10")
            self.assertFalse((base / "active-discovery-errors.json").exists())


if __name__ == "__main__":
    unittest.main()
