"""Offline benchmark ingestion tests. All measurements are synthetic fixtures."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'app'))
import serve

VERSION = 'movies-v1-sample'


def row(engine='opengauss', ms=0.56, **changes):
    return dict(dict(query_id='Q01', engine=engine, params={'start_year': 2000, 'end_year': 2012},
                     median_ms=ms, mean_ms=ms, runs=5), **changes)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        patcher = patch.object(serve, 'ROOT', root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.service = object.__new__(serve.Service)
        self.service.engine, self.service.edition, self.service.version = 'opengauss', 'sample', VERSION
        local = root/'results/opengauss/sample/benchmarks.json'
        local.parent.mkdir(parents=True)
        local.write_text(json.dumps(dict(version=VERSION, records=[row(mode='optimized')])), encoding='utf8')
        self.exchange = root/'exchange/benchmarks.json'
        self.exchange.parent.mkdir()

    def read(self, rows, version=VERSION, **meta):
        self.exchange.write_text(json.dumps(dict(version=version, records=rows, **meta)), encoding='utf8')
        return self.service.benchmarks()

    def test_no_local_backfill_and_separate_phases(self):
        rows = [row('opengauss',111), row('spark',222), row('neo4j',333)]
        for start in (0, 1):
            records = self.read(rows[start:], run_id='team-1', phase='optimized')['records']
            self.assertEqual([r['median_ms'] for r in records if r['source']=='exchange'
                              and r['run_id']=='team-1' and r['phase']=='optimized'], [111,222,333][start:])
            self.assertEqual([r['median_ms'] for r in records if r['source']=='local'], [0.56])
        records = self.read([row(run_id='a',phase='baseline'), row(run_id='a',phase='optimized'),
                             row(run_id='b',phase='optimized')])['records']
        self.assertEqual([(r['run_id'], r['phase']) for r in records], [
            ('a','baseline'), ('a','optimized'), ('b','optimized'), (None,'optimized')])

    def test_only_invalid_records_are_excluded(self):
        missing = row()
        del missing['median_ms']
        invalid = [row(params={'start_year':2010, 'end_year':2000}), missing, None,
                   row(version='movies-v1'), row(query_id=[]), row(runs=True), row(runs=1.5),
                   row(median_ms=float('nan')), row(mean_ms=float('inf')), row(median_ms=False),
                   row(run_id='other'), row(phase=[]), row(engine='sqlite'), row(params=None)]
        with self.assertLogs('benchmark_history', level='WARNING') as messages:
            data = self.read([*invalid, row('spark',222)], run_id='team-1')
        self.assertIn('benchmarks.json 第 1 条', messages.output[0])
        self.assertEqual(data['rejected'], len(invalid))
        self.assertEqual(data['file_errors'], 0)
        self.assertEqual([r['median_ms'] for r in data['records']], [222,0.56])
        json.dumps(data, allow_nan=False)

    def test_duplicate_measurements_are_ambiguous(self):
        with self.assertLogs('benchmark_history', level='WARNING'):
            data = self.read([row('spark',21), row('spark',22), row('neo4j',33)], run_id='a')
        self.assertEqual(data['rejected'], 2)
        self.assertEqual([r['engine'] for r in data['records']], ['neo4j','opengauss'])

    def test_missing_broken_and_wrong_version_files(self):
        self.assertEqual(len(self.service.benchmarks()['records']), 1)
        self.assertEqual(len(self.read([row('spark')], version='movies-v1')['records']), 1)
        self.exchange.write_text('{', encoding='utf8')
        with self.assertLogs('benchmark_history', level='WARNING'):
            data = self.service.benchmarks()
        self.assertEqual(data['file_errors'], 1)
        self.assertEqual([r['source'] for r in data['records']], ['local'])


if __name__ == '__main__':
    unittest.main()
