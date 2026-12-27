"""Offline unit tests. Synthetic labels are generated only in an isolated temporary directory."""
import tempfile,unittest,sqlite3
from unittest.mock import patch
from pathlib import Path
import audit_films as audit
from build_films import pair, category, names, edition_and_title

class FilmTests(unittest.TestCase):
    def test_title(self):
        self.assertEqual(edition_and_title('Tomorrow [VHS]',{})[1],edition_and_title('Tomorrow (DVD)',{})[1])
        self.assertNotEqual(edition_and_title('Tomorrow II [VHS]',{})[1],edition_and_title('Tomorrow (DVD)',{})[1])
        self.assertEqual(category('Tomorrow [VHS]','',[],[],None,'')[0],'pending')
        self.assertEqual(category('Tomorrow - Season 2','Drama',['d'],['a','b'],90,'')[0],'series')
        self.assertEqual(category('Tomorrow Double Feature','Drama',['d'],['a','b'],90,'')[0],'collection')
        self.assertEqual(names(['Various','García, Ana']),['ana garcia'])
    def test_pair(self):
        x=dict(category='movie',normalized_title='project',director_keys={'d'},actor_keys={'a','b'},
               title_year_hints=set(),runtime_minutes=90,source_line=1)
        self.assertEqual(pair(x,dict(x,source_line=2))[0],'auto_merge')
        self.assertEqual(pair(x,dict(x,runtime_minutes=98))[0],'review')
        self.assertEqual(pair(x,dict(x,director_keys={'other'}))[0],'do_not_merge')
        self.assertEqual(pair(x,dict(x,actor_keys=set()))[0],'review')
    def test_metrics(self):
        # This isolated fixture never accesses the delivered candidate pool or the movie database.
        db=sqlite3.connect(':memory:')
        db.row_factory=sqlite3.Row
        db.execute('create table movie_pair_evidence(decision_id text,decision text,asin_a text,asin_b text,title_a text,title_b text,row_a int,row_b int,reason text,confidence real,evidence_json text)')
        rows=[]
        for i in range(100):
            db.execute('insert into movie_pair_evidence(decision_id,decision) values (?,?)',
                       ('fixture'+str(i),'auto_merge' if i%2==0 else 'review'))
            rows.append(dict(decision_id='fixture'+str(i),asin_a='a'+str(i),asin_b='b'+str(i),
                             gold='same' if i<50 else 'different',annotator='test',evidence='synthetic fixture only'))
        with tempfile.TemporaryDirectory(dir=audit.HERE) as tmp,patch.object(audit,'OUT',Path(tmp)):
            f=Path(tmp)/'evaluation_pool.csv'
            audit.output(f,list(rows[0]),rows)
            a=Path(tmp)/'example.csv'
            audit.output(a,list(rows[0]),rows[:99])
            self.assertFalse(audit.evaluate(db,a)['ready'])
            audit.output(a,list(rows[0]),[dict(r,gold='same') for r in rows])
            self.assertFalse(audit.evaluate(db,a)['ready'])
            audit.output(a,list(rows[0]),rows)
            scores=audit.evaluate(db,a)
            self.assertTrue(scores['ready'])
            self.assertEqual((scores['precision'],scores['recall'],scores['f1']),(.5,.5,.5))
            self.assertEqual(len(scores['errors']),50)
        db.close()
if __name__=='__main__':unittest.main()
