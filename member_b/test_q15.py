import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from common import read, save
from rebuild_labels import classify, rebuild
from spark_reader import Reader


class LabelRules(unittest.TestCase):
    def test_english_body_words(self):
        for body, label in [(None,'unknown'),('   ','unknown'),('lovely','unknown'),
                            ('GREAT, great... terrible','positive'),('bad! LOVE','neutral'),
                            ('great bad bad','negative'),('not great','positive')]:
            self.assertEqual(classify(body),label)

    def test_incomplete_table_unavailable(self):
        reader = Reader.__new__(Reader)
        reader.version, reader.spark = 'movies-v1', Mock()
        reader.spark.sql.return_value.collect.return_value = []
        for exists in (False,True):
            reader.spark.catalog.tableExists.return_value = exists
            result, frame = reader.execute(dict(version=reader.version,query_id='Q15',params={}))
            self.assertEqual(result['status'],'unavailable')
            self.assertIsNone(result['elapsed_ms'])
            self.assertIsNone(frame)

    def test_v2_bootstrap_and_pinned_rebuild(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b = root / 'member_b'
            part = root / 'reviews/part-000.jsonl.gz'
            part.parent.mkdir()
            (root/'movies.csv').write_text('work_id,title\nw1,Example\n',encoding='utf8')
            with gzip.open(part, 'wt', encoding='utf8') as f:
                for k, text in enumerate(['great','bad','excellent']):
                    f.write(json.dumps(dict(logical_review_id=str(k),work_id='w1',text=text))+'\n')
            manifest = dict(files={'reviews/part-000.jsonl.gz':{'rows':3}})
            published = b/'results/v2'
            handoff = b/'work/q15/v2'
            with patch.multiple('rebuild_labels',B=b,WORK=b/'work'), patch('builtins.print'), \
                    patch('rebuild_labels.verify', return_value=(root,'hash',manifest)):
                with self.assertRaises(ValueError):
                    rebuild('v1', bootstrap=True)
                with self.assertRaises(FileNotFoundError):
                    rebuild('v2')
                rebuild('v2', bootstrap=True)
                self.assertFalse(published.exists())
                receipt = read(handoff/'manifest.json')
                self.assertEqual((receipt['version'],receipt['unique_ids']),('movies-v2',3))
                self.assertEqual(receipt['labels'], {'positive':2,'negative':1})
                self.assertEqual(read(handoff/'positive.json'),
                                 [dict(work_id='w1',title='Example',positive_reviews=2)])
                save(published/'labels.json',receipt)
                save(published/'positive.json',read(handoff/'positive.json'))
                save(root/'member_a/docs/q15_labels.json', {'v2':receipt})
                rebuild('v2')
                save(root/'member_a/docs/q15_labels.json', {'v2':dict(receipt,sha256='wrong')})
                with self.assertRaisesRegex(ValueError, 'frozen rebuild'):
                    rebuild('v2', bootstrap=True)

    def test_v2_rejects_v1_label_receipt_and_pointer(self):
        reader = Reader.__new__(Reader)
        reader.version, reader.spark = 'movies-v2', Mock()
        with patch('spark_reader.release_pin',return_value={'manifest_sha256':'new'}), \
                patch('spark_reader.read',return_value={'version':'movies-v1'}) as read_file:
            self.assertFalse(reader.labels_ready())
            reader.spark.sql.assert_not_called()
            read_file.return_value = dict(database='movies_b_v2_0123456789',manifest_sha256='old')
            with self.assertRaisesRegex(ValueError,'Unfrozen Hive'):
                Reader('v2')
