"""Regression tests for the frozen input boundary and deterministic Q11 ordering."""
import contextlib
import csv
import gzip
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
import load
from catalog import bind
from db import SQLite, statements, value


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.release = self.root / 'release/sample'
        (self.release / 'reviews').mkdir(parents=True)
        (self.root / 'deliverables').mkdir()
        (self.root / 'sql').mkdir()
        shutil.copyfile(ROOT / 'sql/01_schema.sql', self.root / 'sql/01_schema.sql')
        self.db = SQLite(self.root / 'test.sqlite', write=True)
        self.addCleanup(self.db.close)
        override = patch.object(load, 'ROOT', self.root)
        override.start()
        self.addCleanup(override.stop)

    def fixture(self):
        # A miniature, locally pinned envelope for preflight only. No real reviews needed.
        p = self.release
        files = {}
        for k in load.MAP:
            (p / (k + '.csv')).write_bytes(b'first,second\n')
        with gzip.open(p / 'reviews/part-000.jsonl.gz', 'wb') as stream:
            stream.write(b'{"first":1,"second":2}\n')
        for f in p.rglob('*'):
            if f.is_file():
                files[f.relative_to(p).as_posix()] = dict(
                    bytes=f.stat().st_size, sha256=load.digest(f), rows=int(f.suffix == '.gz'),
                    columns=['first', 'second'])
        m = dict(version=load.VERSION, dataset='sample', exported_at='fixture', files=files)
        (p / 'manifest.json').write_text(json.dumps(m), encoding='utf8')
        with (p / 'manifest.csv').open('w', newline='', encoding='utf8') as stream:
            tab = csv.writer(stream)
            tab.writerow(['version', 'dataset', 'exported_at', 'path', 'rows', 'bytes', 'sha256'])
            for name, info in files.items():
                tab.writerow([m['version'], 'sample', 'fixture', name, info['rows'], info['bytes'], info['sha256']])
        names = list(files) + ['manifest.json', 'manifest.csv']
        (p / 'SHA256SUMS').write_text(''.join(load.digest(p / n) + '  ' + n + '\n' for n in names), encoding='utf8')
        pins = dict(version=load.VERSION, packages=[dict(edition='sample', manifest_sha256=load.digest(p / 'manifest.json'))])
        (self.root / 'deliverables/release_verification.json').write_text(json.dumps(pins), encoding='utf8')
        return m

    def rejected(self, reason):
        with self.assertRaisesRegex((FileNotFoundError, RuntimeError, ValueError), reason):
            load.load(self.db, 'sample')
        self.assertFalse(load.exists(self.db, 'dw_release'))
        self.assertFalse((self.root / 'results').exists())

    def test_missing_wrong_and_unfrozen_manifest(self):
        m = self.fixture()
        path = self.release / 'manifest.json'
        path.unlink()
        self.rejected('manifest.json')
        for changes, reason in [({'dataset': 'v1'}, 'dataset'), ({'version': 'movies-v2'}, 'version'),
                                ({'exported_at': 'other'}, 'frozen manifest')]:
            path.write_text(json.dumps({**m, **changes}), encoding='utf8')
            self.rejected(reason)

    def test_swapped_columns(self):
        self.fixture()
        (self.release / 'movies.csv').write_bytes(b'second,first\n')
        self.rejected('columns or order')

    def test_replaced_and_additional_parts(self):
        self.fixture()
        part = self.release / 'reviews/part-000.jsonl.gz'
        extra = part.with_name('part-001.jsonl.gz')
        shutil.copyfile(part, extra)
        self.rejected('untracked file')
        extra.unlink()
        with gzip.open(part, 'wb') as stream:
            stream.write(b'{"first":3,"second":4}\n')
        self.rejected('SHA-256 mismatch')

    @unittest.skipUnless((ROOT / 'release/sample/manifest.json').is_file(), '需要组内样本包')
    def test_real_sample_pause_resume_and_reuse(self):
        shutil.copytree(ROOT / 'release/sample', self.release, dirs_exist_ok=True)
        shutil.copyfile(ROOT / 'deliverables/release_verification.json',
                        self.root / 'deliverables/release_verification.json')
        with contextlib.redirect_stdout(io.StringIO()):
            load.load(self.db, 'sample', stop_after=1)
            self.assertEqual(value(self.db, 'SELECT stage FROM dw_release'), 'loading')
            load.load(self.db, 'sample')
            load.load(self.db, 'sample')
        self.assertEqual(value(self.db, 'SELECT stage FROM dw_release'), 'baseline')
        self.assertEqual(value(self.db, 'SELECT COUNT(*) FROM fact_review'), 8285)
        self.assertEqual(value(self.db, 'SELECT COUNT(*) FROM load_progress'), 1)

    def test_q11_ties_use_raw_category(self):
        statements(self.db, '01_schema.sql')
        for names in [('other', 'non_movie'), ('non_movie', 'other')]:
            self.db.sql('DELETE FROM scope_audit')
            for code in names:
                self.db.sql('INSERT INTO scope_audit VALUES (?,1,0,0,0,0)', (code,))
            actual = self.db.sql(*bind('Q11', {}))
            self.assertEqual([row['category'] for row in actual], ['明确非电影', '其他'])
