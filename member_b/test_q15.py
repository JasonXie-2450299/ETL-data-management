import unittest
from unittest.mock import Mock
from rebuild_labels import classify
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
