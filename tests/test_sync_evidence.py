import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sync_evidence


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.remote = self.root / "remote.git"
        self.git(self.root, "init", "--bare", "--initial-branch=main", str(self.remote))
        self.git(self.root, "clone", str(self.remote), "runner")
        self.runner = self.root / "runner"
        self.git(self.runner, "config", "user.name", "Test")
        self.git(self.runner, "config", "user.email", "test@example.com")
        self.write(self.runner, "data/catalog.json", {"releases": [
            {"version": "21.9.1.v1", "files": [{"name": "utils.tar.gz", "bytes": 20}]}
        ]})
        self.write(self.runner, "data/checked.json", ["old"])
        self.write(self.runner, "data/archive-gaps.json", {"missing_assets": ["old"]})
        (self.runner / "README.md").write_text("original\n")
        self.git(self.runner, "add", ".")
        self.git(self.runner, "commit", "-m", "Initial sources")
        self.git(self.runner, "push", "origin", "HEAD:main")
        self.git(self.root, "clone", str(self.remote), "editor")
        self.editor = self.root / "editor"
        self.git(self.editor, "config", "user.name", "Test")
        self.git(self.editor, "config", "user.email", "test@example.com")

    def tearDown(self):
        self.directory.cleanup()

    def git(self, root, *args):
        return subprocess.run(["git", *args], cwd=root, capture_output=True,
                              text=True, check=True).stdout.strip()

    def write(self, root, name, value):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) + "\n")

    def read(self, root, name):
        return json.loads((root / name).read_text())

    def update_editor(self, checked):
        self.git(self.editor, "pull", "--ff-only")
        catalog = self.read(self.editor, "data/catalog.json")
        catalog["releases"][0]["files"][0]["bytes"] = 25
        catalog["releases"].append({"version": "21.9.3.v1", "files": []})
        self.write(self.editor, "data/catalog.json", catalog)
        self.write(self.editor, "data/checked.json", ["old", *checked])
        self.write(self.editor, "data/archive-gaps.json", {"missing_assets": ["remote"]})
        (self.editor / "README.md").write_text("new code and documentation\n")
        self.git(self.editor, "add", ".")
        self.git(self.editor, "commit", "-m", "Concurrent changes")
        self.git(self.editor, "push", "origin", "HEAD:main")

    def update_runner(self):
        catalog = self.read(self.runner, "data/catalog.json")
        catalog["releases"][0]["files"][0]["bytes"] = 30
        catalog["releases"].append({"version": "21.9.2.v1", "files": []})
        self.write(self.runner, "data/catalog.json", catalog)
        self.write(self.runner, "data/checked.json", ["old", "runner"])
        self.write(self.runner, "data/archive-gaps.json", {"missing_assets": ["runner"]})

    def test_concurrent_changes_are_merged_without_overwriting_main(self):
        self.update_runner()
        self.update_editor(["editor"])
        local_head = self.git(self.runner, "rev-parse", "HEAD")
        sync_evidence.publish(self.runner / "data", force=True)
        self.git(self.editor, "pull", "--ff-only")
        catalog = self.read(self.editor, "data/catalog.json")
        self.assertEqual({r["version"] for r in catalog["releases"]},
                         {"21.9.1.v1", "21.9.2.v1", "21.9.3.v1"})
        self.assertEqual(catalog["releases"][0]["files"][0]["bytes"], 25)
        self.assertEqual(self.read(self.editor, "data/checked.json"),
                         ["editor", "old", "runner"])
        self.assertEqual(self.read(self.editor, "data/archive-gaps.json"),
                         {"missing_assets": ["remote"]})
        self.assertEqual((self.editor / "README.md").read_text(),
                         "new code and documentation\n")
        conflicts = self.read(self.editor, "data/evidence-conflicts.json")
        self.assertEqual(conflicts["data/catalog.json/releases/21.9.1.v1/files/utils.tar.gz/bytes"],
                         {"local": 30, "upstream": 25})
        self.assertEqual(self.git(self.runner, "rev-parse", "HEAD"), local_head)
        updated_head = self.git(self.editor, "rev-parse", "HEAD")
        sync_evidence.publish(self.runner / "data", force=True)
        self.assertEqual(self.git(self.editor, "pull", "--ff-only"), "Already up to date.")
        self.assertEqual(self.git(self.editor, "rev-parse", "HEAD"), updated_head)

    def test_discovered_historical_indexes_are_published(self):
        historical = {"probes": {}, "rootfs_builds": [{
            "source": "https://example.org/rootfs/etc/build-version",
            "software": "20.7.4.RC42-746-2",
        }]}
        modules = {"objects": [{
            "source": "https://example.org/SwSystem/20.7.4.RC42-746-2",
            "active_alias_matches": True,
        }], "errors": {}}
        self.write(self.runner, "data/historical-update-evidence.json", historical)
        self.write(self.runner, "data/mfs-update-evidence.json", modules)

        sync_evidence.publish(self.runner / "data")
        self.git(self.editor, "pull", "--ff-only")
        self.assertEqual(self.read(self.editor, "data/historical-update-evidence.json"),
                         historical)
        self.assertEqual(self.read(self.editor, "data/mfs-update-evidence.json"), modules)

    def test_push_retries_when_main_advances_during_publication(self):
        self.update_runner()
        original = sync_evidence.subprocess.run
        pushed = False

        def concurrent_push(args, **kwargs):
            nonlocal pushed
            if args[:3] == ["git", "push", "origin"] and not pushed:
                pushed = True
                self.update_editor(["racing"])
            return original(args, **kwargs)

        with patch.object(sync_evidence.subprocess, "run", side_effect=concurrent_push):
            sync_evidence.publish(self.runner / "data", force=True)
        self.assertTrue(pushed)
        self.git(self.editor, "pull", "--ff-only")
        self.assertEqual(self.read(self.editor, "data/checked.json"),
                         ["old", "racing", "runner"])
        self.assertEqual({x["version"] for x in
                          self.read(self.editor, "data/catalog.json")["releases"]},
                         {"21.9.1.v1", "21.9.2.v1", "21.9.3.v1"})


if __name__ == "__main__":
    unittest.main()
