"""Load a verified Q15 label handoff into an already loaded relational warehouse."""
import argparse
import csv
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

from db import ROOT, database, value

METHOD = "en-body-count-v1"
VERSIONS = {"sample": "movies-v1-sample", "v1": "movies-v1"}
B = ROOT.parent / "member_b"


def reference(edition):
    return json.loads((B / "results" / edition / "labels.json").read_bytes())


def handoff(edition, directory=None):
    work = Path(os.environ.get("MOVIES_WORK", B / "work"))
    path = Path(directory or work / "q15" / edition)
    receipt = json.loads((path / "manifest.json").read_bytes())
    ref = reference(edition)
    pins = json.loads((ROOT / "deliverables/release_verification.json").read_bytes())
    pin, = [p for p in pins["packages"] if p["edition"] == edition]
    for k in ("version", "manifest_sha256", "unique_ids", "labels", "method_version", "file"):
        if receipt[k] != ref[k]:
            raise ValueError("标签回执不匹配 "+k)
    if (receipt["version"] != VERSIONS[edition] or receipt["manifest_sha256"] != pin["manifest_sha256"]
            or receipt["unique_ids"] != pin["reviews"] or receipt["method_version"] != METHOD
            or receipt["id_set_match"] is not True):
        raise ValueError("标签与冻结发布不一致")
    source = path / "review_sentiment.csv"
    with source.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    # The same rows can appear in different orders after Spark repartitioning.
    # Pin both the original Spark receipt and the deterministic shard-order export.
    rebuilt = json.loads((ROOT / "docs/q15_labels.json").read_bytes())[edition]
    if (source.stat().st_size != receipt["bytes"] or digest != receipt["sha256"] or
            digest not in {ref["sha256"], rebuilt["sha256"]}):
        raise ValueError("标签文件摘要不一致，请用 rebuild_labels.py 重新生成")
    return source, receipt


def rows(source, receipt):
    seen, totals = set(), Counter()
    with source.open(encoding="utf8", newline="") as f:
        reader = csv.reader(f)
        if next(reader) != ["logical_review_id", "label", "method_version"]:
            raise ValueError("标签字段错误")
        for key, label, method in reader:
            if not key or key in seen or label not in receipt["labels"] or method != METHOD:
                raise ValueError("重复或无效评论标签")
            seen.add(key)
            totals[label] += 1
            yield key, label, method
    if len(seen) != receipt["unique_ids"] or totals != receipt["labels"]:
        raise ValueError("标签缺失或计数错误")


def loaded(db, edition):
    actual = db.sql("SELECT label,method_version,count(*) AS n FROM review_sentiment GROUP BY label,method_version")
    return {(r["label"], r["method_version"]): int(r["n"]) for r in actual} == {
        (k, METHOD): v for k, v in reference(edition)["labels"].items()}


def install(db, edition, source, receipt):
    db.sql("BEGIN")
    try:
        release = db.sql("SELECT version_id,source_hash,stage FROM dw_release")
        expected = json.loads((ROOT / 'results/opengauss' / edition / 'qa.json').read_bytes())['release']
        if (len(release) != 1 or release[0]["version_id"] != VERSIONS[edition] or
                release[0]["source_hash"] != expected["source_hash"] or
                release[0]["stage"] not in ("baseline", "optimized") or
                int(value(db, "SELECT count(*) FROM fact_review")) != receipt["unique_ids"]):
            raise ValueError("请先装载同版完整关系库")
        # The FK and unique key enforce exact key coverage. Roll back on any failure.
        db.sql("DELETE FROM review_sentiment")
        db.copy("review_sentiment", rows(source, receipt))
        if not loaded(db, edition):
            raise ValueError("关系库标签计数错误")
        db.sql("COMMIT")
    except BaseException:
        db.sql("ROLLBACK")
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=["opengauss", "sqlite"], required=True)
    parser.add_argument("--edition", choices=VERSIONS, required=True)
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    source, receipt = handoff(args.edition, args.directory)
    db = database(args.engine, args.edition, True)
    try:
        install(db, args.edition, source, receipt)
        print(args.engine, receipt["version"], receipt["labels"])
    finally:
        db.close()
