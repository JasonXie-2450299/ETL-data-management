"""Small offline tests, independent of group data and optional archived intermediates."""
import gzip
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from check_batch import HERE, check
from check_acquisition import project

sys.path.insert(0, str(HERE / "hw1_fix"))
import warehouse
from replay_full import load_part, validate_duplicates
from read_review import FIELDS


def record(number, asin="TEST000001"):
    return {
        "record_number": number, "asin": asin, "user_id": "synthetic",
        "profile_name": "Test", "helpfulness": "0/0", "helpful_votes": 0,
        "total_votes": 0, "score": 4.0, "time_unix": 987654321,
        "summary": " Example ", "text": "Synthetic fixture"
    }


class ReplayTests(unittest.TestCase):
    def test_digest_and_path_guards(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "example").write_bytes(b"abc")
            with self.assertRaises(ValueError):
                check(root, "example", {"sha256": "0" * 64})
            with self.assertRaises(ValueError):
                check(root, HERE / "batch.json", {})

    def test_source_projection_retains_noncanonical_score_and_warnings(self):
        item = record(1)
        raw = dict(zip(FIELDS, [item["asin"], "synthetic", "Test", "0/0", "4.00",
                                "987654321", "", item["text"]]))
        src = dict(source_review_id="example:1", record_number=1, raw_fields=raw,
                   normalized=dict(helpful_votes=0, total_votes=0, score=4.0,
                                   review_time_unix=987654321),
                   warnings=["empty_field:review/summary"])
        restored = project(src, "example", "valid")
        self.assertEqual(restored["score_raw"], "4.00")
        self.assertEqual(restored["warnings"], src["warnings"])
        with self.assertRaises(ValueError):
            project(src, "other", "valid")

    def test_same_product_duplicate_and_cross_product(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE batch(id,part,vo,qo,vp,qp,vs,qs);
            CREATE TABLE review_base(record_number INTEGER PRIMARY KEY, batch_id, batch_line,
                quarantined, asin, reviewer_id, score, review_time_unix,
                helpful_votes, total_votes, raw_sha, strict_key);
            CREATE TABLE quality_issue(n, code);
            CREATE TABLE cleaning_delta(n, field, cleaned_value);
            CREATE TABLE duplicate(record_number, keep_number, asin);
            INSERT INTO duplicate VALUES (2,1,'TEST000001');
        """)
        part = dict(part=0, first=1, last=3, valid=3, quarantine=0)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for kind in ("valid", "quarantine"):
                folder = root / "reviews" / kind
                folder.mkdir(parents=True)
                with gzip.open(folder / "part-000.jsonl.gz", "wt", encoding="utf8") as f:
                    if kind == "valid":
                        for r in (record(1), record(2), record(3, "TEST000002")):
                            print(json.dumps(r), file=f)
            load_part(db, root, part, "example")
        self.assertEqual(db.execute("SELECT count(DISTINCT strict_key) FROM review_base").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT count(*) FROM cleaning_delta").fetchone()[0], 3)
        self.assertEqual(validate_duplicates(db), 1)

    def test_year_and_conflicting_genres(self):
        self.assertIsNone(warehouse.t6.normalized_date("2001", "year")["release_date"])
        evidence = [dict(assertion_id=i, value=v, quality="eligible", quality_reason="")
                    for i, v in enumerate(["Adventure", "Fantasy", "Fantasy"])]
        result = warehouse.t7.resolve(evidence, mode="set")
        self.assertEqual(result[1], ["Adventure", "Fantasy"])


if __name__ == "__main__":
    unittest.main()
