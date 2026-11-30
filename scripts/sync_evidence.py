"""Publish discovered JSON evidence without overwriting newer repository commits."""
import json
import subprocess
import tempfile
from pathlib import Path

MISSING = object()


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout


def identity(item):
    for field in ("url", "id", "version", "asset", "source", "name"):
        if field in item and isinstance(item[field], (str, int)):
            return field, item[field]
    return None


def merge(base, local, remote, conflicts, path):
    if local == base or local == remote:
        return remote
    if remote == base:
        return local

    if isinstance(local, dict) and isinstance(remote, dict):
        previous = base if isinstance(base, dict) else {}
        result = {}
        for key in dict.fromkeys([*remote, *local, *previous]):
            value = merge(previous.get(key, MISSING), local.get(key, MISSING),
                          remote.get(key, MISSING), conflicts, f"{path}/{key}")
            if value is not MISSING:
                result[key] = value
        return result

    if isinstance(local, list) and isinstance(remote, list):
        previous = base if isinstance(base, list) else []
        combined = previous + local + remote
        if combined and all(isinstance(item, dict) and identity(item) is not None
                            for item in combined):
            keys = [[identity(item) for item in items] for items in (previous, local, remote)]
            if all(len(values) == len(set(values)) for values in keys):
                old, left, right = (
                    {identity(item): item for item in items}
                    for items in (previous, local, remote)
                )
                result = []
                for key in dict.fromkeys([*right, *left, *old]):
                    value = merge(old.get(key, MISSING), left.get(key, MISSING),
                                  right.get(key, MISSING), conflicts, f"{path}/{key[1]}")
                    if value is not MISSING:
                        result.append(value)
                return result
        result = [item for item in remote if item in local or item not in previous]
        result.extend(item for item in local if item not in remote and item not in previous)
        if all(isinstance(item, (str, int)) for item in result):
            result.sort()
        return result

    conflicts[path] = {
        "local": None if local is MISSING else local,
        "upstream": None if remote is MISSING else remote,
    }
    return remote


def publish(data, force=False):
    data = data.resolve()
    root = data.parent
    changed = git(root, "status", "--porcelain", "--", "data").splitlines()
    if not changed or (not force and all(
        line[3:] in ("data/checked.json", "data/unavailable.json", "data/archive-gaps.json")
        for line in changed
    )):
        return

    original = {}
    for path in data.glob("*.json"):
        relative = path.relative_to(root).as_posix()
        base = subprocess.run(["git", "show", f"HEAD:{relative}"], cwd=root,
                              capture_output=True, text=True, check=False)
        previous = json.loads(base.stdout) if base.returncode == 0 else MISSING
        current = json.loads(path.read_text())
        if current != previous:
            original[relative] = (previous, current)

    while True:
        git(root, "fetch", "--no-tags", "origin", "main")
        with tempfile.TemporaryDirectory() as temporary:
            checkout = Path(temporary) / "main"
            git(root, "worktree", "add", "--detach", str(checkout), "FETCH_HEAD")
            try:
                conflicts = {}
                for relative, (previous, current) in original.items():
                    target = checkout / relative
                    upstream = json.loads(target.read_text()) if target.exists() else MISSING
                    if relative == "data/archive-gaps.json" and upstream != previous:
                        continue
                    updated = merge(previous, current, upstream, conflicts, relative)
                    if updated == upstream:
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(json.dumps(updated, separators=(",", ":")) + "\n")

                if conflicts:
                    target = checkout / "data/evidence-conflicts.json"
                    existing = json.loads(target.read_text()) if target.exists() else {}
                    existing.update(conflicts)
                    target.write_text(json.dumps(existing, indent=2) + "\n")

                git(checkout, "add", "data")
                if subprocess.run(["git", "diff", "--cached", "--quiet"],
                                  cwd=checkout, check=False).returncode:
                    git(checkout, "-c", "user.name=github-actions[bot]",
                        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                        "commit", "-m", "Update TiVo firmware source evidence")
                    pushed = subprocess.run(["git", "push", "origin", "HEAD:main"],
                                            cwd=checkout, capture_output=True, text=True,
                                            check=False)
                    if pushed.returncode:
                        if "fetch first" in pushed.stderr or "non-fast-forward" in pushed.stderr:
                            continue
                        raise RuntimeError(pushed.stderr)
                return
            finally:
                git(root, "worktree", "remove", "--force", str(checkout))
