"""Reconstruct the review index from v1 MoviesDW_Full, without historical scratch DBs."""
import gzip
import hashlib
import json
import sys
from pathlib import Path

from read_review import original, require

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "task8"))
from task8_reviews import clean, fingerprints


def index_record(record, kind, source):
    number = record["record_number"]
    fields, raw = original(record)
    digest = hashlib.sha256(raw).digest()
    if kind == "quarantine":
        require(record["source_review_id"] == f"{source}:{number}", "Quarantine source mismatch")
        require(digest.hex() == record["raw_record_sha256"], "Quarantine digest mismatch")
    row = {"raw_fields": fields}
    cleaned = clean(row)
    strict, _, _ = fingerprints(row, kind, cleaned)
    issues = ({"upstream:" + s for s in record.get("issues", [])}
              | {"warning:" + s for s in record.get("warnings", [])}
              | {"task8:" + s for s in cleaned["issues"]})
    values = (cleaned["asin"], cleaned["user"], cleaned["score"], cleaned["stamp"],
              cleaned["helpful"], cleaned["total"], digest, strict)
    return values, sorted(issues), cleaned["deltas"]


def load_part(db, root, part, source):
    # One batch per Full partition. Do not invent paths to absent task1 archives.
    batch = part["part"] + 1
    db.execute("INSERT INTO batch VALUES (?,?,0,0,NULL,NULL,NULL,NULL)", (batch, part["part"]))
    for kind in ("valid", "quarantine"):
        path = root / "reviews" / kind / f"part-{part['part']:03}.jsonl.gz"
        previous = part["first"] - 1
        line = 0
        with gzip.open(path, "rb") as stream:
            for line, payload in enumerate(stream, 1):
                row = json.loads(payload)
                number = row["record_number"]
                require(previous < number <= part["last"], "Wrong record order or range")
                previous = number
                values, issues, deltas = index_record(row, kind, source)
                db.execute("INSERT INTO review_base VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (number, batch, line, kind == "quarantine", *values))
                if issues:
                    db.executemany("INSERT INTO quality_issue VALUES (?,?)",
                                   ((number, code) for code in issues))
                if deltas:
                    db.executemany("INSERT INTO cleaning_delta VALUES (?,?,?)",
                                   ((number, k, v) for k, v in deltas.items()))
        require(line == part[kind], "Shard row count mismatch")


def validate_duplicates(db):
    # Verify membership and the earliest representative independently of the inventory.
    db.execute("""CREATE TEMP TABLE repeated AS
        SELECT strict_key, min(record_number) AS keep_number, count(*) AS copies
        FROM review_base WHERE quarantined=0 AND strict_key IS NOT NULL
        GROUP BY strict_key HAVING count(*)>1""")
    db.execute("CREATE UNIQUE INDEX repeated_keys ON repeated(strict_key)")
    count = db.execute("""SELECT count(*) FROM duplicate d
        JOIN review_base r USING(record_number)
        JOIN review_base k ON k.record_number=d.keep_number
        JOIN repeated g ON g.strict_key=r.strict_key AND g.keep_number=d.keep_number
        WHERE r.asin=d.asin AND k.asin=d.asin AND r.strict_key=k.strict_key
        AND r.quarantined=0 AND k.quarantined=0""").fetchone()[0]
    require(count == db.execute("SELECT coalesce(sum(copies-1),0) FROM repeated").fetchone()[0],
            "Duplicate inventory incomplete")
    return count
