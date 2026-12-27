"""Offline tests of the v3 Stars join, with synthetic titles and people."""
import csv
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from add_stars import enrich


def save(path, fields, rows):
    with path.open('w', encoding='utf8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(fields.split())
        writer.writerows(rows)


def read(path):
    with path.open(encoding='utf8', newline='') as f:
        return list(csv.DictReader(f))


class StarsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.src, self.dest = root/'v2', root/'v3'
        self.src.mkdir()
        self.actors, self.stars, self.extra = root/'actors.csv', root/'stars.csv', root/'ml.csv'
        self.a, self.b = 'imdb:tt0000001', 'imdb:tt0000002'
        self.one, self.two = 'imdb:nm0000001', 'imdb:nm0000002'
        self.principals = [('tt0000001','nm0000001','actor','One'),
                           ('tt0000001','nm0000002','actress','Two'),
                           ('tt0000002','nm0000002','actress','Two')]
        save(self.src/'movies.csv', 'work_id', [(self.a,), (self.b,)])
        save(self.src/'person.csv', 'person_id canonical_name status external_director_id link_status',
             [('p','One','context_matched','','no_external_id')])
        save(self.src/'identity.csv', 'identity_key canonical_name status', [(self.one, 'One', 'imdb_cast')])
        save(self.src/'identity_map.csv', 'person_id identity_key rule', [('p', self.one, 'v2')])
        save(self.src/'movie_person.csv', 'work_id person_id role source_clusters', [(self.a,'p','actor',1)])
        save(self.src/'work_credit.csv', 'work_id identity_key role local_person_count', [(self.a,self.one,'actor',1)])
        save(self.src/'person_alias.csv', 'work_id person_id normalized_name', [(self.a,'p','One')])
        self.first = ('tt0000001','nm0000001','One','action.csv',2)
        self.second = ('tt0000001','nm0000002','Two','action.csv',2)
        self.other = ('tt0000002','nm0000002','Two','ml_stars.parquet',1)

    def run_join(self, stars=(), extra=()):
        save(self.actors, 'imdb_id nconst category primary_name', self.principals)
        for path, data in [(self.stars,stars),(self.extra,extra)]:
            save(path,'imdb_id nconst star_name source_file source_record', data)
        return enrich(self.src,self.dest,self.actors,self.stars,self.extra)

    def test_exact_names_ids_and_titles(self):
        self.principals.append(('tt0000001','nm0000003','director','Three'))
        result = self.run_join([self.first,
                                ('tt0000001','nm0000002','One','a.csv',3),
                                ('tt0000002','nm0000001','One','a.csv',4),
                                ('tt0000001','nm0000003','Three','a.csv',5)])
        self.assertEqual(result['excluded'],{'unconfirmed_title_actor_or_name':3})
        self.assertEqual(result['starring_links'],1)
        self.assertEqual(result['added_people'],0)
        ev, = read(self.dest/'starring_evidence.csv')
        self.assertEqual((ev['person_id'],ev['identity_key'],ev['source_record']), ('p',self.one,'2'))
        self.assertEqual(len(read(self.src/'movie_person.csv')),1)

    def test_new_actor_has_one_link_per_role_and_reuses_person_id(self):
        result = self.run_join([self.second],[self.other,self.second])
        self.assertEqual((result['added_people'],result['added_identities']),(1,1))
        self.assertEqual((result['starring_links'],result['films_with_starring']),(2,2))
        self.assertEqual(result['excluded'],{'duplicate_source':1})
        self.assertEqual(result['covered_by_source'],{'imdb_genre_stars':1,'movielens_enriched_stars':1})
        links = read(self.dest/'movie_person.csv')
        added = [r for r in links if r['person_id']!='p']
        self.assertEqual(len(added),4)
        self.assertEqual({r['source_clusters'] for r in added},{'0'})
        credits = read(self.dest/'work_credit.csv')
        self.assertTrue(all(int(r['local_person_count'])>=1 for r in credits))
        self.assertEqual({(r['work_id'],r['role']) for r in credits if r['identity_key']==self.two},
                         {(w, role) for w in (self.a,self.b) for role in ('actor','starring')})

    def test_ambiguous_principal_name_cannot_create_self_pair(self):
        self.principals.append(('tt0000001','nm0000003','actor','TWO'))
        result = self.run_join([self.first,self.second])
        self.assertEqual(result['excluded'],{'ambiguous_principal_name':1})
        self.assertEqual(result['added_actor_links'],0)

    def test_existing_conflicting_id_or_similar_spelling_is_not_merged(self):
        self.principals.extend([('tt0000001','nm0000003','actor','O-ne'),
                                ('tt0000001','nm0000004','actor','Alias')])
        save(self.src/'person_alias.csv', 'work_id person_id normalized_name', [(self.a,'p','Alias')])
        result = self.run_join([self.first,
                                ('tt0000001','nm0000003','O-ne','a.csv',7),
                                ('tt0000001','nm0000004','Alias','a.csv',8)])
        self.assertEqual(result['excluded'], {'possible_local_duplicate':1,'conflicting_local_actor':1})
        self.assertEqual(result['added_actor_links'],0)

    def test_title_only_reuse_does_not_overwrite_person_key(self):
        save(self.src/'identity.csv', 'identity_key canonical_name status', [('p', 'One', 'context_matched')])
        save(self.src/'identity_map.csv', 'person_id identity_key rule', [('p','p','v2')])
        save(self.src/'work_credit.csv', 'work_id identity_key role local_person_count', [(self.a,'p','actor',1)])
        result = self.run_join([self.first])
        self.assertEqual(result['decisions'], {'unique_local_actor_on_title':1})
        self.assertEqual(read(self.dest/'identity_map.csv'), read(self.src/'identity_map.csv'))
        self.assertEqual(read(self.dest/'starring_evidence.csv')[0]['identity_key'],'p')

    def test_missing_evidence_rejected(self):
        with self.assertRaisesRegex(ValueError,'No verified'):
            self.run_join()
        with self.assertRaisesRegex(ValueError,'locator'):
            self.run_join([self.first[:4]+('0',)])
        self.assertFalse(self.dest.exists())

    def test_source_directory_never_written(self):
        self.dest = self.src
        with self.assertRaisesRegex(ValueError,'separate'):
            self.run_join([self.first])
        self.assertFalse((self.src/'starring_evidence.csv').exists())


if __name__ == '__main__':
    unittest.main()
