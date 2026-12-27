"""Isolated SQLite checks for paired measurements, reruns and legacy evidence."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import bench
from db import SQLite, statements


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        override = patch.object(bench, 'ROOT', root)
        override.start()
        self.addCleanup(override.stop)
        self.out = root / 'results/sqlite/sample'
        self.db = SQLite(root / 'fixture.sqlite', write=True)
        self.addCleanup(self.db.close)
        statements(self.db, '01_schema.sql')
        self.db.sql("INSERT INTO dw_release VALUES ('movies-v1-sample','fixture','now','baseline')")
        self.db.sql("""INSERT INTO dim_movie
            (work_id,imdb_id,title,release_year,date_precision,cluster_count,product_count,review_count,avg_score)
            VALUES ('w','tt1','Demo',2008,'year',1,1,1,4)""")
        self.db.sql("""INSERT INTO dim_edition
            (work_id,movie_id,asin,edition_id,title,source_line,dedup_valid_count,dedup_avg_score)
            VALUES ('w','m','0123456789','e','Demo',1,1,4)""")
        self.db.sql("INSERT INTO dim_day VALUES (20100101,'2010-01-01',2010,1,1,5)")
        self.db.sql("""INSERT INTO fact_review VALUES
            (1,'l','s','w','0123456789','u',NULL,'0/0',0,0,NULL,4,1262304000,'2010-01-01T00:00:00Z',20100101,1,1)""")
        self.db.sql("INSERT INTO load_progress VALUES ('part','fixture',1,'now')")

    def read(self, stem):
        return json.loads((self.out / (stem + '.json')).read_bytes())

    def measure(self, runs):
        warnings = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(warnings):
            bench.run(self.db, 'sample', runs)
        return warnings.getvalue()

    def test_paired_run_and_rerun(self):
        self.assertEqual(self.measure(3), '')
        baseline = self.read('baseline_environment')
        self.assertEqual((baseline['phase'], baseline['runs']), ('baseline', 3))
        self.assertEqual(self.read('optimized_environment')['run_id'], baseline['run_id'])
        self.assertEqual(self.read('benchmarks')['run_id'], baseline['run_id'])
        pairs = self.read('comparison')
        self.assertEqual(len(pairs), 4)
        for pair in pairs:
            self.assertTrue(pair['verified'] and pair['conditions_comparable'] and pair['results_equal'])
            self.assertIsNotNone(pair['ratio'])

        self.assertIn('runs', self.measure(5))
        self.assertEqual(self.read('baseline_environment'), baseline)
        optimized = self.read('optimized_environment')
        self.assertEqual(optimized['runs'], 5)
        self.assertEqual(optimized, self.read('environment'))
        self.assertNotEqual(optimized['run_id'], baseline['run_id'])
        for pair in self.read('comparison'):
            self.assertTrue(pair['results_equal'])
            self.assertFalse(pair['conditions_comparable'])
            self.assertFalse(pair['verified'])
            self.assertIsNone(pair['ratio'])
            self.assertEqual(set(pair['differences']), {'run_id', 'runs'})

        # Equal repetition counts alone do not join independent runs.
        self.assertIn('run_id', self.measure(3))
        self.assertEqual(self.read('comparison')[0]['differences'], ['run_id'])

    def test_snapshot_checks_and_legacy_baseline(self):
        self.measure(3)
        old, new = self.read('baseline')[0], self.read('benchmarks')['records'][0]
        first, second = self.read('baseline_environment'), self.read('optimized_environment')
        for field in ('source_hash', 'engine', 'engine_version', 'cpu_count', 'machine', 'warmups', 'settings'):
            with self.subTest(field=field):
                pair = bench.comparison(old, new, {**first, field: 'different'}, second)
                self.assertIn(field, pair['differences'])
                self.assertIsNone(pair['ratio'])
        mismatch = bench.comparison(old, {**new, 'result_sha256': 'other'}, first, second)
        self.assertTrue(mismatch['conditions_comparable'])
        self.assertFalse(mismatch['results_equal'])
        self.assertIsNone(mismatch['ratio'])
        legacy = {k:v for k,v in old.items() if k not in ('phase', 'run_id', 'source_hash', 'warmups')}
        pair = bench.comparison(legacy, new, None, second)
        self.assertIn('missing_baseline_environment', pair['differences'])
        self.assertFalse(pair['verified'])
        self.assertIsNone(pair['ratio'])

    def test_result_mismatch_does_not_replace_published_optimized_measurements(self):
        self.measure(3)
        published = self.read('benchmarks')
        baseline = self.read('baseline')
        baseline[0]['result_sha256'] = 'different'
        bench.write(self.out / 'baseline.json', baseline)
        with self.assertRaisesRegex(ValueError, 'results differ'):
            self.measure(3)
        self.assertEqual(self.read('benchmarks'), published)
        self.assertEqual(self.read('optimized_environment')['run_id'], published['run_id'])
        failure = self.read('failed_comparison')['comparison'][0]
        self.assertFalse(failure['results_equal'])
        self.assertIsNone(failure['ratio'])


if __name__ == '__main__':
    unittest.main()
