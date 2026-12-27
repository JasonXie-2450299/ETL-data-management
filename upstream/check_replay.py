"""Reconstruct one actual partition in memory, compare with read-only v1 review rows."""
import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from check_batch import HERE, PIN, GROUP, check, require

sys.path.insert(0, str(HERE / "hw1_fix/reviews"))
from replay_full import load_part


def compare(root, part_number):
    full = root / GROUP / "MoviesDW_Full"
    manifest = json.loads(check(full, "manifest.json", PIN["full"]).read_bytes())
    files = manifest["files"]
    parts = "audit/review_parts.json"
    part = json.loads(check(full, parts, files[parts]).read_bytes())[part_number]
    for kind in ("valid", "quarantine"):
        name = f"reviews/{kind}/part-{part_number:03}.jsonl.gz"
        check(full, name, files[name])
    db_path = full.parent / "MoviesDW_HW1/review_layer/reviews.sqlite"
    with closing(sqlite3.connect(":memory:", uri=True)) as db:
        db.execute("ATTACH DATABASE ? AS v1", (db_path.resolve().as_uri() + "?mode=ro&immutable=1",))
        for table in ("batch", "review_base", "quality_issue", "cleaning_delta"):
            ddl = db.execute("SELECT sql FROM v1.sqlite_master WHERE name=?", (table,)).fetchone()[0]
            db.execute(ddl)
        load_part(db, full, part, PIN["snap"])
        bounds = (part["first"], part["last"])
        n = db.execute("SELECT count(*) FROM review_base").fetchone()[0]
        require(n == bounds[1] - bounds[0] + 1, "Record number gap")
        # task1 batches are smaller than Full partitions, so compare Full line locators.
        difference = db.execute("""
            SELECT count(*) FROM review_base a
            LEFT JOIN v1.review_base b USING(record_number)
            LEFT JOIN v1.batch g ON g.batch_id=b.batch_id
            WHERE b.record_number IS NULL OR a.quarantined IS NOT b.quarantined
              OR a.asin IS NOT b.asin OR a.reviewer_id IS NOT b.reviewer_id
              OR a.score IS NOT b.score OR a.review_time_unix IS NOT b.review_time_unix
              OR a.helpful_votes IS NOT b.helpful_votes OR a.total_votes IS NOT b.total_votes
              OR a.raw_sha IS NOT b.raw_sha OR a.strict_key IS NOT b.strict_key
              OR a.batch_line IS NOT (b.batch_line + CASE WHEN b.quarantined=1
                 THEN g.quarantine_offset ELSE g.valid_offset END)
        """).fetchone()[0]
        require(not difference, f"{difference} review rows differ from archived v1")
        for table in ("cleaning_delta", "quality_issue"):
            left = f"SELECT * FROM {table}"
            right = f"SELECT * FROM v1.{table} WHERE record_number BETWEEN ? AND ?"
            for query in (f"{left} EXCEPT {right}", f"{right} EXCEPT {left}"):
                require(db.execute(query, bounds).fetchone() is None, f"Difference in {table}")
        print(f"Replay matches v1: part {part_number:03}, {n} records, 0 differences")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=HERE)
    parser.add_argument("--part", type=int, choices=range(50), default=0)
    args = parser.parse_args()
    compare(args.root, args.part)
