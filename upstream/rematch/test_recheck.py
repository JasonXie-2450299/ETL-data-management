"""Offline boundary tests. Optional integration check reads private output only."""
import argparse
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from recheck import judge, titlekey, norm, read, sha

FILM = dict(year=2001, runtime=152, directors={"chris columbus"}, actors={
    "daniel radcliffe":"nm0705356", "emma watson":"nm0914612", "rupert grint":"nm0342488"})
ITEM = dict(title="Harry Potter & Sorcerer's Stone", clean_title="Harry Potter & Sorcerer's Stone",
            title_year_hints=None, director_keys='["Chris Columbus"]',
            actor_keys='["Emma Watson", "Daniel Radcliffe"]', runtime_minutes=152)


class Boundaries(unittest.TestCase):
    def test_stopwords_do_not_strip_sequel_or_content_words(self):
        key=titlekey("Harry Potter and the Sorcerer’s Stone")
        self.assertEqual(key, titlekey(ITEM["title"]))
        self.assertNotEqual(key,titlekey("Harry Potter & Sorcerer's Stone II"))
        self.assertNotEqual(key,titlekey("Harry Potter & Chamber of Secrets"))
        self.assertEqual(norm("García"), norm("Garcia"))

    def test_director_cast_runtime(self):
        self.assertEqual(judge(ITEM,FILM,2002),"confirmed")
        for field,value in (("director_keys",None),("director_keys",'["Other Person"]'),
                            ("actor_keys",'["Emma Watson","Emma Watson"]'),
                            ("actor_keys",None),("runtime_minutes",155),("runtime_minutes",None)):
            with self.subTest(field=field,value=value):
                self.assertNotEqual(judge({**ITEM,field:value},FILM,2002),"confirmed")

    def test_year_conflicts(self):
        self.assertEqual(judge(dict(ITEM,title_year_hints='["2001","2002"]'),FILM,2002),"title_year_conflict")
        self.assertEqual(judge(ITEM,FILM,1998),"predates_movie")

    def test_single_actor_needs_exact_year_and_runtime(self):
        one=dict(ITEM,actor_keys='["Daniel Radcliffe"]',title_year_hints='["2001"]')
        self.assertEqual(judge(one,FILM,None),"confirmed")
        for alternate in (dict(one,title_year_hints=None),dict(one,runtime_minutes=151)):
            self.assertEqual(judge(alternate,FILM,None),"insufficient_cast")

    def test_exclude_series_collection_and_bonus_features(self):
        for suffix in (" Season 2"," Complete Collection"," TV"," Behind the Scenes"," Double Feature"):
            self.assertEqual(judge(dict(ITEM,title=ITEM["title"]+suffix),FILM,2002),"non_single_title")


def audit(v2,out):
    case=unittest.TestCase()
    def index(path,field):
        rows=list(read(path))
        mapped={r[field]:r for r in rows}
        case.assertEqual(len(mapped),len(rows))
        return mapped
    info=json.loads((out/"summary.json").read_bytes())
    case.assertEqual(sha(v2/"manifest.json"),info["input_manifest_sha256"])
    case.assertEqual(sha(out/"confirmed.csv"),info["output_sha256"])
    approved=index(out/"confirmed.csv","asin")
    pages=index(out/"product_page.csv","asin")
    editions=index(out/"product_edition.csv","asin")
    mapping=index(out/"work_mapping.csv","movie_id")
    prior=index(v2/"work_mapping.csv","movie_id")
    catalog=index(v2/"movies.csv","work_id")
    case.assertEqual(approved.keys(),pages.keys())
    case.assertEqual(approved.keys(),editions.keys())
    case.assertFalse(approved.keys() & index(v2/"product_page.csv","asin").keys())
    case.assertFalse(mapping.keys() & prior.keys())
    case.assertEqual(set(mapping),{r["local_movie_id"] for r in approved.values() if r["local_movie_id"]})
    case.assertEqual(len(approved),info["decisions"]["confirmed"])
    case.assertEqual(len({x["work_id"] for x in approved.values()}),info["works"])
    for table in ("product_page.csv","product_edition.csv","work_mapping.csv"):
        case.assertEqual(list(next(read(v2/table))),list(next(read(out/table))))
    for asin,row in approved.items():
        work=row["work_id"]
        p=pages[asin]
        e=editions[asin]
        source=mapping if row["local_movie_id"] else prior
        case.assertEqual(source[e["movie_id"]]["work_id"],work)
        case.assertEqual(catalog[work]["release_year"],row["release_year"])
        case.assertEqual((work,work),(e["work_id"],p["work_id"]))
        case.assertEqual((p["status"],p["http_status"],p["snapshot_verified"]),("success","200","0"))
        case.assertEqual(p["content_sha256"],e["source_sha256"])
        case.assertEqual(p["source_line"],e["source_line"])
        case.assertEqual(p["final_url"],e["url"])
        case.assertTrue(p["source_snapshot"])
        case.assertEqual(e["source_sha256"],row["source_sha256"])
        case.assertLessEqual(abs(int(row["runtime_minutes"])-int(row["imdb_minutes"])),2)
        case.assertTrue(row["director_names"])
        case.assertTrue(row["actor_nconst"])
    case.assertEqual(approved["B00003CXI0"]["work_id"],"imdb:tt0241527")
    case.assertNotIn("B000PC72QI",approved)
    print("Verified",len(approved),"new ASINs and",len(mapping),"new mappings")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v2",type=Path)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Boundaries)
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit(1)
    if args.out or args.v2:
        if not args.out or not args.v2:
            parser.error("Use --v2 and --out together")
        audit(args.v2,args.out)
