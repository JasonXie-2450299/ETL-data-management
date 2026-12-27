"""Optional read-only bridge between archived Task 1 SNAP batches and Full partitions."""
import argparse
import gzip
import hashlib
import json
import sys
from pathlib import Path

from check_batch import GROUP, HERE, PIN, check, require

sys.path.insert(0, str(HERE / "hw1_fix/reviews"))
from read_review import original


def project(row, source, kind):
    number = row["record_number"]
    require(row["source_review_id"] == f"{source}:{number}", f"Wrong source at {number}")
    if kind == "quarantine":
        return row
    raw, norm = row["raw_fields"], row["normalized"]
    result = dict(record_number=number, asin=raw["product/productId"],
                  user_id=raw["review/userId"], profile_name=raw["review/profileName"],
                  helpfulness=raw["review/helpfulness"], helpful_votes=norm["helpful_votes"],
                  total_votes=norm["total_votes"], score=norm["score"],
                  time_unix=norm["review_time_unix"], summary=raw["review/summary"],
                  text=raw["review/text"])
    if raw["review/score"] != str(result["score"]):
        result["score_raw"] = raw["review/score"]
    if raw["review/time"] != str(result["time_unix"]):
        result["time_raw"] = raw["review/time"]
    if row.get("warnings"):
        result["warnings"] = row["warnings"]
    return result


def rows(root, kind, part, source, batches):
    for batch in range(32 * part + 1, min(32 * (part + 1), batches) + 1):
        path = root / "task1/batches" / f"{batch:06}.{kind}.jsonl.gz"
        with gzip.open(path, "rb") as stream:
            for line in stream:
                record = json.loads(line)
                item = project(record, source, kind)
                _, body = original(item)
                require(hashlib.sha256(body).hexdigest() == record["raw_record_sha256"],
                        f"Record SHA mismatch at {record['record_number']}")
                yield item


def verify(root, part, snap=None):
    full = root / GROUP / "MoviesDW_Full"
    files = json.loads(check(full, "manifest.json", PIN["full"]).read_bytes())["files"]
    metadata = "audit/review_source.json"
    source = json.loads(check(full, metadata, files[metadata]).read_bytes())
    name = "task1/manifest.json"
    task = json.loads(check(root, name, PIN["legacy"][name]).read_bytes())
    require(task["status"] == "completed" and task["full_input_consumed"]
            and task["source"]["sha256"] == source["source_sha256"] == PIN["snap"],
            "Task 1 is incomplete or from a different SNAP batch")
    if snap is not None:
        check(snap.parent, snap.name, {"bytes": source["source_size"], "sha256": PIN["snap"]})
        print("Original movies.txt.gz SHA-256 OK")
    parts = "audit/review_parts.json"
    specs = json.loads(check(full, parts, files[parts]).read_bytes())
    for spec in specs if part is None else [specs[part]]:
        index = spec["part"]
        for kind in ("valid", "quarantine"):
            name = f"reviews/{kind}/part-{index:03}.jsonl.gz"
            raw = rows(root, kind, index, PIN["snap"], source["source_stats"]["batches"])
            count = 0
            with gzip.open(check(full, name, files[name]), "rb") as stream:
                for count, (item, line) in enumerate(zip(raw, stream, strict=True), 1):
                    require(item == json.loads(line), f"{name}, row {count} differs")
            require(count == spec[kind], f"Bad count for {name}")
        print(f"Task 1 -> Full OK: {index:03}, {spec['valid']} valid, {spec['quarantine']} quarantined")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=HERE)
    parser.add_argument("--part", type=int, choices=range(50), help="Default: all partitions")
    parser.add_argument("--snap", type=Path, help="Optional original movies.txt.gz file")
    args = parser.parse_args()
    verify(args.root, args.part, args.snap)
