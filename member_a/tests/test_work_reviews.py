"""Grain, lossless source linkage, retained ratings and release isolation."""
import csv
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from release_base import HP, rows, write_csv
from work_reviews import FIELDS, fingerprint, rebuild

BASE = dict(work_id=HP[0], record_number=7, asin='0000000001', edition_id='one',
            user_id='u', profile_name='User', score=5, helpfulness='1/2',
            time_unix=100, summary='A|B', text='Great!\nB')


class WorkGrain(unittest.TestCase):
    def test_every_field_participates(self):
        self.assertEqual(fingerprint(BASE), fingerprint(dict(BASE, asin='0000000002', record_number=1)))
        for key in FIELDS:
            self.assertNotEqual(fingerprint(BASE), fingerprint(dict(BASE, **{key:str(BASE[key])+' '})), key)
        self.assertNotEqual(fingerprint(dict(BASE, summary='A|B',text='C')),
                            fingerprint(dict(BASE, summary='A',text='B|C')))

    def test_cross_shard_dedup_and_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dest = Path(tmp)/'v1', Path(tmp)/'v2'
            (src/'reviews').mkdir(parents=True)
            for name in ('movies','harry_potter'):
                write_csv(src/(name+'.csv'), ['work_id','review_count','avg_score'],
                          [(HP[0],3,4),(HP[1],1,5)])
            write_csv(src/'product_edition.csv',
                      ['work_id','asin','edition_id','dedup_valid_count','dedup_avg_score'],
                      [(HP[0],'0000000001','one',2,3.5),(HP[0],'0000000002','two',1,5),
                       (HP[1],'0000000003','three',1,5)])
            copies = [[BASE],[dict(BASE, asin='0000000002',edition_id='two',record_number=1),
                               dict(BASE, record_number=9, score=2),
                               dict(BASE, work_id=HP[1],asin='0000000003',edition_id='three',record_number=4)]]
            manifest={'files':{}, 'quality':{'reviews':{'review_rows':4}}}
            for i, group in enumerate(copies):
                rel = f'reviews/part-{i:03}.jsonl.gz'
                with gzip.open(src/rel, 'wt', encoding='utf8') as f:
                    for r in group:
                        f.write(json.dumps(r)+'\n')
                manifest['files'][rel] = {'rows':len(group)}
            report = rebuild(src,dest,manifest)
            self.assertEqual((report['review_rows'],report['affected_works'],report['potter_reviews']), (3,1,3))
            with gzip.open(dest/'review_lineage.csv.gz','rt',encoding='utf8') as f:
                links = list(csv.DictReader(f))
            self.assertEqual([r['canonical_record_number'] for r in links],['7','7','9','4'])
            self.assertEqual(links[1]['canonical_asin'],BASE['asin'])
            self.assertEqual([r['review_count'] for r in rows(dest/'harry_potter.csv')],['2','1'])
            self.assertEqual(next(rows(dest/'movies.csv'))['avg_score'],'3.5')
            ed = list(rows(dest/'product_edition.csv'))
            self.assertEqual((ed[1]['dedup_valid_count'],ed[1]['dedup_avg_score']),('0',''))
            self.assertEqual(next(rows(src/'movies.csv'))['review_count'],'3')

    def test_frozen_v2(self):
        import hashlib
        path=ROOT/'results/manifests/v2/manifest.json'
        pins=json.loads((ROOT/'deliverables/release_verification.json').read_bytes())
        pin,=[p for p in pins['packages'] if p['edition']=='v2']
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),pin['manifest_sha256'])
        meta=json.loads(path.read_bytes())
        self.assertEqual((meta['version'], meta['dataset']), ('movies-v2','v2'))
        checks=meta['quality']['reviews']
        self.assertEqual(tuple(checks['grain']), FIELDS)
        self.assertEqual(checks['source_rows'], meta['files']['review_lineage.csv.gz']['rows'])
        self.assertEqual(checks['source_rows'] - checks['removed_observations'], pin['reviews'])
        self.assertEqual(sum(checks['by_part'].values()), pin['reviews'])
        self.assertEqual(pin['reviews'],645264)
        labels=json.loads((ROOT/'docs/q15_labels.json').read_bytes())['v2']
        self.assertEqual((labels['unique_ids'],labels['labels']['positive']), (645264,342096))


if __name__ == '__main__':
    unittest.main()
