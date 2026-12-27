"""Check provenance priority and the complete SQL calendar independently of external services."""
from collections import Counter
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import unittest

A = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(A/'tools'),str(A/'app')]
from add_dates import choose
from catalog import bind, public, validate
from fastapi_adapter import _payload


class ReleaseDates(unittest.TestCase):
    def test_missing_or_placeholder(self):
        for day in ('', '2001-01-01','2001-02-29','2001-02','2011-04-10'):
            self.assertEqual(choose(2001,day,'',[])[0],'')
        self.assertEqual(choose(2000,'2000-02-29','',[])[0],'2000-02-29')

    def test_source_and_cross_year(self):
        self.assertEqual(choose(2001,'2001-11-16','2001-12-12',[])[1],'TMDB release_date')
        self.assertEqual(choose(2001,'2002-02-01','2001-12-12',[])[1],'IMDb date_published')
        self.assertEqual(choose(2001,'2002-02-01','',[])[3],'adjacent_year')

    def test_wikidata_day_requires_unique_reference(self):
        record = dict(region='Q30',statement='s',date='2001-04-12T00:00:00Z',item='Q1',
                      ref='true',calendar='Q1985727',precision='11')
        self.assertEqual(choose(2001,'','',[record])[:3],('2001-04-12','Wikidata P577','Q30'))
        self.assertEqual(choose(2001,'','',[dict(record,ref='false')])[0],'')
        self.assertEqual(choose(2001,'','',[record,dict(record,date='2001-04-13T00:00:00Z')])[0],'')

    def test_q16_rejects_earlier_versions(self):
        for version in ['movies-v1-sample','movies-v1','movies-v2']:
            self.assertNotIn('Q16',[q['id'] for q in public(version)])
            with self.assertRaises(ValueError):
                _payload(version,dict(version=version,query_id='Q16'))
        self.assertIn('Q16',[q['id'] for q in public('movies-v3')])
        with self.assertRaises(ValueError):
            validate('Q16',{'grain':'hour'})

    def test_q16_counts_only_real_dates(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE dim_movie(release_date DATE)')
        db.execute('INSERT INTO dim_movie VALUES(NULL)')
        for y in (1899,1900,1999,2000,2001,2004,2012,2013,2100):
            dates=[date(y,1,1)+timedelta(days=x) for x in range((date(y+1,1,1)-date(y,1,1)).days)]
            db.executemany('INSERT INTO dim_movie VALUES(?)',[(d.isoformat(),) for d in dates])
            for grain,key in [('month',lambda d:d.month),('quarter',lambda d:(d.month-1)//3+1),
                              ('weekday',lambda d:d.isoweekday())]:
                records=db.execute(*bind('Q16',{'year':y,'grain':grain})).fetchall()
                self.assertEqual(records,sorted(Counter(map(key,dates)).items()))

    def test_published_evidence_reconciles(self):
        raw=(A/'results/manifests/v3/manifest.json').read_bytes()
        manifest=json.loads(raw)
        pin,=[r for r in json.loads((A/'deliverables/release_verification.json').read_bytes())['packages']
              if r['edition']=='v3']
        self.assertEqual(hashlib.sha256(raw).hexdigest(),pin['manifest_sha256'])
        q=manifest['quality']
        f=manifest['files']
        base=json.loads((A/'results/manifests/v2/manifest.json').read_bytes())['quality']
        self.assertEqual(q['works'],base['works'])
        self.assertEqual(q['products']-base['products'],f['rematch_evidence.csv']['rows'])
        self.assertEqual(q['reviews']['source_rows']-base['reviews']['source_rows'],20130)
        self.assertEqual(pin['reviews']-base['reviews']['review_rows'],192)
        self.assertEqual(q['reviews']['source_rows'],f['review_lineage.csv.gz']['rows'])
        self.assertEqual(q['role_rows']['starring'],f['starring_evidence.csv']['rows'])
        self.assertEqual(q['films_with_release_date']+q['enrichment']['dates']['missing'],q['works'])
        self.assertEqual(q['potter_pages'],21)
        self.assertEqual(q['reviews']['potter_reviews'],3325)


if __name__=='__main__':
    unittest.main()
