"""Offline dataset manifest. No model calls or scientific approval."""

import argparse
import hashlib
import hmac
import json
import subprocess
from collections import Counter
from datetime import date
from pathlib import Path

from scientific_benchmark.evaluation import CLASSES, EVALUATOR_VERSION, require
from scientific_benchmark.private_paths import new_output, private_file

ROOT = Path(__file__).resolve().parents[1]
SPLITS = ("development", "test")
FILES = ("development_cases.json", "test_cases.json", "ground_truth.json")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def revision(root):
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(root), *args], text=True
        ).strip()

    require(
        not git("status", "--porcelain", "--untracked-files=normal"),
        "Use a clean checkout",
    )
    return git("rev-parse", "HEAD")


def index(raw):
    rows = json.loads(raw)
    require(isinstance(rows, list) and rows, "Expected nonempty list")
    result = {}
    for row in rows:
        key = row.get("case_id") if isinstance(row, dict) else None
        require(
            isinstance(key, str) and key.strip() and key not in result,
            "Invalid or duplicate ID",
        )
        result[key] = row
    return result


def snapshot(root):
    hashes = {}

    def read(rel):
        raw = (root / rel).read_bytes()
        hashes[rel] = digest(raw)
        return raw

    data = [index(read("scientific_benchmark/" + name)) for name in FILES]
    truth = data[-1]
    require(not data[0].keys() & data[1].keys(), "Overlapping splits")
    require(
        data[0].keys() | data[1].keys() == truth.keys(), "Reference membership mismatch"
    )
    splits = {}
    for split, rows in zip(SPLITS, data[:2], strict=True):
        counts = Counter()
        for key in rows:
            ref = truth[key]
            require(ref.get("split") == split, "Reference split mismatch")
            label = ref.get("expected_class")
            require(label in CLASSES, "Invalid reference class")
            counts[label] += 1
        splits[split] = {
            "ids": sorted(rows),
            "count": len(rows),
            "classes": {c: counts[c] for c in CLASSES},
        }
    title = (
        read("docs/SCIENTIFIC_BENCHMARK_VALIDATION_PROTOCOL.md")
        .decode("utf-8-sig")
        .splitlines()[0]
    )
    require(" v" in title, "Missing protocol version")
    read("scientific_benchmark/evaluation.py")
    return {
        "protocol_version": title.rsplit(" v", 1)[1],
        "evaluator_version": EVALUATOR_VERSION,
        "sha256": hashes,
        "splits": splits,
    }


def create(root, path, version):
    path = new_output(path, root=root)
    require(version.strip(), "Missing dataset version")
    commit = revision(root)
    manifest = {
        "format": 1,
        "dataset_version": version,
        "freeze_date": date.today().isoformat(),
        "revision": commit,
        **snapshot(root),
    }
    require(revision(root) == commit, "Checkout changed during freeze")
    raw = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    with path.open("xb") as out:
        out.write(raw)
    return digest(raw)


def verify(root, path, pin):
    raw = path.read_bytes()
    require(hmac.compare_digest(digest(raw), pin), "Manifest SHA-256 mismatch")
    saved = json.loads(raw)
    require(
        saved["format"] == 1 and saved["revision"] == revision(root),
        "Manifest format or revision mismatch",
    )
    current = snapshot(root)
    for field, value in current.items():
        require(saved[field] == value, f"Frozen benchmark mismatch: {field}")

    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    freeze = commands.add_parser("create")
    freeze.add_argument("--version", required=True)
    freeze.add_argument("--review-reconciled", action="store_true", required=True)
    check = commands.add_parser("verify")
    check.add_argument("--sha256", required=True)
    for command in (freeze, check):
        command.add_argument("manifest", type=Path)
    args = parser.parse_args()
    if args.action == "create":
        print(create(ROOT, args.manifest, args.version))
    else:
        verify(ROOT, private_file(args.manifest, root=ROOT), args.sha256)
        print("Dataset integrity verified")


if __name__ == "__main__":
    main()
