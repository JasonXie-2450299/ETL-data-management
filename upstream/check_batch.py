"""Read-only verification for the 2026-12-20 v1 warehouse. Python 3.11+, no network."""
import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIN = json.loads((HERE / "batch.json").read_bytes())
MANIFEST = HERE.parent / "member_a/results/manifests/v1/manifest.json"
GROUP = "数据仓库小组数据包"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def check(root, name, expected):
    root = root.resolve()
    path = (root / name).resolve()
    require(root in path.parents and path.is_file(), f"Missing or unsafe path: {name}")
    if "bytes" in expected:
        require(path.stat().st_size == expected["bytes"], f"Wrong size: {name}")
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    require(digest == expected["sha256"], f"Wrong SHA-256: {name}")
    return path


def verify(root, mode):
    group = root / GROUP
    if mode in ("source", "archive", "all"):
        full = group / "MoviesDW_Full"
        manifest = json.loads(check(full, "manifest.json", PIN["full"]).read_bytes())
        require(manifest["edition"] == "full", "Requires full edition")
        for name, entry in manifest["files"].items():
            check(full, name, entry)
        source = json.loads((full / "audit/review_source.json").read_bytes())
        require(source["source_sha256"] == PIN["snap"], "Different SNAP batch")
        print(f"MoviesDW_Full OK: {len(manifest['files'])} files and SNAP source ID")
        imdb = root / "hw1_fix/imdb"
        for table, meta in PIN["imdb"].items():
            check(imdb, table + ".tsv.gz", meta)
            require(json.loads((imdb / (table + ".json")).read_bytes()) == meta,
                    f"IMDb metadata mismatch: {table}")
        print("IMDb OK: 3 source tables and metadata")
    if mode in ("archive", "all"):
        for name, entry in PIN["legacy"].items():
            check(root, name, entry)
        print(f"Historical intermediates OK: {len(PIN['legacy'])} files")
        path = root / next(k for k in PIN["legacy"] if k.endswith("/reviews.sqlite"))
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            batches = db.execute("""SELECT valid_path, valid_sha256, quarantine_path,
                                   quarantine_sha256 FROM batch ORDER BY batch_id""").fetchall()
        require(len(batches) == source["source_stats"]["batches"], "Missing Task 1 batches")
        for valid, vh, quarantine, qh in batches:
            check(root / "task1", valid, {"sha256": vh})
            check(root / "task1", quarantine, {"sha256": qh})
        print(f"Task 1 batches OK: {len(batches) * 2} files")
    if mode in ("published", "all"):
        release = json.loads(MANIFEST.read_bytes())
        require(release["version"] == PIN["version"]
                and release["sources"]["MoviesDW_Full/manifest.json"] == PIN["full"],
                "v1 release input contract changed")
        for name, entry in release["sources"].items():
            check(group, name, entry)
        ready = group / "MoviesDW_HW1/warehouse_ready"
        inventory = json.loads((ready / "SHA256SUMS.json").read_bytes())
        for name, digest in inventory.items():
            check(ready, name, {"sha256": digest})
        print(f"Published v1 OK: {len(release['sources'])} inputs and {len(inventory)} ready files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=HERE,
                        help="Parent of the source group directory and hw1_fix")
    parser.add_argument("--mode", choices=("source", "archive", "published", "all"),
                        default="source")
    args = parser.parse_args()
    verify(args.root, args.mode)
