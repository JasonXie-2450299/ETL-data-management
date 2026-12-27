"""Q15 boundary, ordering, missing data and transaction checks. No release required."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from catalog import BASE_IDS, bind, validate
from db import SQLite, ROOT
from sentiment import handoff, install, METHOD
from serve import execute_one


class SentimentTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'labels.csv'
        self.db = db = SQLite(Path(folder.name) / 'test.db', True)
        self.addCleanup(db.close)
        db.db.executescript("""
            CREATE TABLE dw_release(version_id,stage,source_hash);
            INSERT INTO dw_release VALUES ('movies-v1-sample','optimized',NULL);
            CREATE TABLE dim_movie(work_id PRIMARY KEY,title);
            INSERT INTO dim_movie VALUES ('b','B'),('a','A');
            CREATE TABLE fact_review(logical_review_id PRIMARY KEY,work_id);
            INSERT INTO fact_review VALUES ('1','b'),('2','a'),('3','b');
            CREATE TABLE review_sentiment(logical_review_id PRIMARY KEY REFERENCES fact_review,
                                          label,method_version);
        """)
        expected = json.loads((ROOT / 'results/opengauss/sample/qa.json').read_bytes())['release']
        db.sql("UPDATE dw_release SET source_hash=?", (expected["source_hash"],))
        self.receipt = dict(unique_ids=3,labels={'positive':2,'unknown':1})
        ref = patch('sentiment.reference', return_value=self.receipt)
        ref.start()
        self.addCleanup(ref.stop)
        self.csv()

    def csv(self, key='3', method=METHOD):
        self.path.write_text(f'logical_review_id,label,method_version\n1,positive,{METHOD}\n'
                             f'2,positive,{METHOD}\n{key},unknown,{method}\n',encoding='utf8')

    def test_query(self):
        self.assertNotIn('Q15', BASE_IDS)
        self.assertEqual(execute_one(self.db,'Q15',{})['status'],'unavailable')
        install(self.db,'sample',self.path,self.receipt)
        self.assertEqual([r['work_id'] for r in execute_one(self.db,'Q15',{})['rows']],['a','b'])
        self.assertEqual(execute_one(self.db,'Q15',{'limit':1})['rows'][0]['title'],'A')
        self.assertEqual(execute_one(self.db,'Q15',{'min_positive':2})['rows'],[])
        self.db.sql("DELETE FROM review_sentiment WHERE label='unknown'")
        self.assertIsNone(execute_one(self.db,'Q15',{})['elapsed_ms'])

    def test_reject_and_rollback(self):
        install(self.db,'sample',self.path,self.receipt)
        for key,method in [('1',METHOD),('4',METHOD),('3','wrong')]:
            self.csv(key,method)
            with self.assertRaises((ValueError,sqlite3.IntegrityError)):
                install(self.db,'sample',self.path,self.receipt)
            self.assertEqual(execute_one(self.db,'Q15',{})['row_count'],2)
        with self.assertRaises(ValueError):
            install(self.db,'v1',self.path,self.receipt)
        self.csv()
        self.db.sql("UPDATE dw_release SET source_hash='wrong'")
        with self.assertRaises(ValueError):
            install(self.db,'sample',self.path,self.receipt)

    def test_parameters(self):
        self.assertEqual(bind('Q15',{})[1],[1,20])
        for params in ({'min_positive':0},{'limit':201},{'limit':True},{'min_positive':1.2},{'score':5}):
            with self.assertRaises(ValueError):
                validate('Q15',params)

    def test_bad_csv_hash(self):
        pins = json.loads((ROOT/'docs/q15_labels.json').read_bytes())
        (self.path.parent/'manifest.json').write_text(json.dumps(pins['sample']),encoding='utf8')
        self.path.rename(self.path.parent/'review_sentiment.csv')
        with patch('sentiment.reference',return_value=pins['sample']):
            with self.assertRaisesRegex(ValueError,'摘要'):
                handoff('sample',self.path.parent)
