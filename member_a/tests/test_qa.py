"""Exercise the production SQL on a private SQLite database, including rollback."""
import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from db import ROOT, SQLite, split_sql, statements, value
from qa import check_scope


class QualityChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = SQLite(Path(tmp.name) / 'qa.sqlite', write=True)
        self.addCleanup(self.db.close)
        statements(self.db, '01_schema.sql')
        self.checks = split_sql((ROOT / 'sql/03_checks.sql').read_text(encoding='utf8'))
        # One work, edition and review with a non-midnight timestamp on a leap day.
        self.db.db.executescript("""
            INSERT INTO dim_movie (work_id,imdb_id,title,release_year,date_precision,
                cluster_count,product_count,review_count,avg_score)
                VALUES ('w','i','Title',1999,'year',1,1,1,4);
            INSERT INTO dim_edition (work_id,movie_id,asin,edition_id,title,source_line,
                source_sha256,dedup_valid_count,dedup_avg_score)
                VALUES ('w','m','0123456789','e','Title',1,hex(zeroblob(32)),1,4);
            INSERT INTO product_page (asin,work_id,fetch_status,http_status,content_sha256,snapshot_verified)
                VALUES ('0123456789','w','success',200,hex(zeroblob(32)),0);
            INSERT INTO dim_day VALUES (20000229,'2000-02-29',2000,2,1,2);
            INSERT INTO fact_review VALUES (1,'r','r','w','0123456789','u',NULL,'0/0',0,0,NULL,
                4,951868799,'2000-02-29T23:59:59Z',20000229,0,1);
            INSERT INTO review_text VALUES (1,'Summary','Body');
            INSERT INTO hp_work VALUES ('w','Title',1999,1,1,1,1,0,1);
            INSERT INTO hp_evidence (asin,category,work_id,edition_id,fetch_status,http_status,
                source_snapshot,snapshot_verified)
                VALUES ('0123456789','movie','w','e','success',200,'snapshot.html',0);
            INSERT INTO scope_audit VALUES ('movie',1,1,1,1,0);
        """)
        for category in ('non_movie', 'tv', 'pending', 'collection', 'other'):
            self.db.sql('INSERT INTO scope_audit VALUES (?,0,0,0,0,0)', (category,))

    def results(self):
        return {k: n for sql in self.checks for k, n in self.db.sql(sql)[0].items()}

    def test_corruption_and_rollback(self):
        clean = self.results()
        self.assertFalse(any(clean.values()), clean)
        cases = [
            ('missing_page', 'UPDATE product_page SET fetch_status=NULL'),
            ('missing_page', 'UPDATE product_page SET http_status=NULL'),
            ('missing_page', 'UPDATE product_page SET content_sha256=NULL'),
            ('missing_page', "UPDATE dim_edition SET source_sha256=replace(source_sha256,'0','1')"),
            ('wrong_product_count', """INSERT INTO dim_movie (work_id,imdb_id,title,release_year,
                date_precision,cluster_count,product_count,review_count)
                VALUES ('absent','j','No edition',2000,'year',1,1,0)"""),
            ('wrong_edition_rating', 'UPDATE dim_edition SET dedup_avg_score=NULL'),
            ('invalid_review_utc', 'UPDATE fact_review SET time_unix=time_unix-1'),
            ('invalid_review_utc', 'UPDATE fact_review SET time_unix=time_unix+86400'),
            ('invalid_review_utc', "UPDATE fact_review SET review_time_utc='2000-02-29T23:59:58Z'"),
            ('audit_count_error', "DELETE FROM scope_audit WHERE category='movie'"),
            ('audit_count_error', "UPDATE scope_audit SET category='unknown' WHERE category='other'"),
            ('hp_conflict', "UPDATE hp_evidence SET fetch_status='failed'"),
            ('hp_conflict', 'UPDATE hp_evidence SET source_snapshot=NULL'),
        ]
        for name, change in cases:
            with self.subTest(change=change):
                self.db.sql('BEGIN')
                try:
                    self.db.sql(change)
                    self.assertEqual(self.results()[name], 1)
                finally:
                    self.db.sql('ROLLBACK')
                self.assertEqual(self.results(), clean)

    def test_calendar_boundaries(self):
        for iso in ('1997-01-01T00:00:00', '2000-03-01T00:01:00', '2012-12-31T12:03:59'):
            with self.subTest(iso=iso):
                instant = dt.datetime.fromisoformat(iso).replace(tzinfo=dt.timezone.utc)
                day = int(instant.strftime('%Y%m%d'))
                self.db.sql('INSERT INTO dim_day VALUES (?,?,?,?,?,?)',
                            (day, str(instant.date()), instant.year, instant.month,
                             (instant.month-1)//3+1, instant.isoweekday()))
                self.db.sql('UPDATE fact_review SET time_unix=?,review_time_utc=?,day_id=?',
                            (int(instant.timestamp()), iso+'Z', day))
                self.assertEqual(self.results()['invalid_review_utc'], 0)

    def test_scope_totals_by_category(self):
        for edition in ('sample', 'v1'):
            with self.subTest(edition=edition):
                manifest = json.loads((ROOT / 'results/manifests' / edition / 'manifest.json').read_bytes())
                self.db.sql('DELETE FROM scope_audit')
                keys = ('category', 'product_count', 'raw_reviews', 'valid_reviews',
                        'dedup_reviews', 'quarantine_reviews')
                self.db.copy('scope_audit', [tuple(r[k] for k in keys) for r in manifest['quality']['audit']])
                check_scope(self.db, edition)
                before = value(self.db, 'SELECT sum(product_count) FROM scope_audit')
                self.db.sql("UPDATE scope_audit SET product_count=product_count-1 WHERE category='pending'")
                self.db.sql("UPDATE scope_audit SET product_count=product_count+1 WHERE category='tv'")
                self.assertEqual(value(self.db, 'SELECT sum(product_count) FROM scope_audit'), before)
                with self.assertRaisesRegex(AssertionError, 'scope_audit'):
                    check_scope(self.db, edition)


if __name__ == '__main__':
    unittest.main()
