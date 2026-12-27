"""Offline regression tests for the IMDb cast projection, using synthetic releases."""
from collections import Counter
import csv
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from resolve_cast import resolve


class CastResolutionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.src = Path(folder.name) / "v1"
        self.src.mkdir()
        self.dst = self.src.parent / "next"
        self.actors = self.src.parent / "actors.csv"

    def source(self, credits, external, old=None, conflicts=()):
        """credits: (film number, person, name, ASIN[, role]); external: (film, nm number, name[, role])."""
        def write(filename, header, values):
            with filename.open("w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(header.split())
                writer.writerows(values)

        prior = old or {}
        people, aliases, evidence, actors = {}, [], [], []
        local = set()
        for i, (film, p, name, asin, *role) in enumerate(credits):
            work = f"imdb:tt{film:07d}"
            job = role[0] if role else "actor"
            nm = f"nm{prior[p]:07d}" if p in prior else ""
            status = "external_id_conflict" if p in conflicts else "no_external_id"
            people[p] = ("imdb:" + nm if nm else p, name, nm, status)
            local.add((work, p, job))
            aliases.append((work, p, asin, i, name))
            evidence.append((work, p, asin, i, job))
        projected = Counter((w, people[p][0], role) for w, p, role in local)
        for film, nm, name, *role in external:
            actors.append((f"tt{film:07d}", f"nm{nm:07d}", name, role[0] if role else "actor"))
        write(self.actors, "imdb_id nconst primary_name category", actors)
        write(self.src / "identity_map.csv", "person_id identity_key rule",
              ((p, key, "old") for p, (key, *_) in people.items()))
        write(self.src / "person.csv", "person_id external_director_id link_status",
              ((p, nm, status) for p, (_, _, nm, status) in people.items()))
        write(self.src / "identity.csv", "identity_key canonical_name status",
              ((k, name, "imdb_director" if nm else "provisional") for k, name, nm, _ in people.values()))
        write(self.src / "person_alias.csv", "work_id person_id asin mention_id normalized_name", aliases)
        write(self.src / "credit_evidence.csv", "work_id person_id asin mention_id role", evidence)
        write(self.src / "movie_person.csv", "work_id person_id role", sorted(local))
        write(self.src / "work_credit.csv", "work_id identity_key role local_person_count",
              ((*key, value) for key, value in projected.items()))

    def result(self, table):
        with (self.dst / (table + ".csv")).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def test_joint_evidence_collapses_only_distinct_products_and_roles_stay_separate(self):
        self.source([(1, "a", "SAM  Lee", "A"), (1, "a", "Sam Lee", "B"),
                     (1, "b", "Sam Lee", "C"), (2, "c", "Sam Lee", "D"),
                     (2, "d", "Sam Lee", "D", "director"), (2, "x", "Alex Ray", "D")],
                    [(1, 1, "Sam Lee"), (2, 1, "Sam Lee"), (2, 2, "Alex Ray", "actress")],
                    old={"d": 1})
        stats = resolve(self.src, self.actors, self.dst)
        self.assertEqual(stats["identity_keys_after"], 2)
        self.assertEqual(stats["actor_links_after"], 3)
        self.assertEqual(stats["remaining_same_name"], {"works": 0, "groups": 0})
        ids = {r["identity_key"]: r["status"] for r in self.result("identity")}
        self.assertEqual(ids, {"imdb:nm0000001": "imdb_director", "imdb:nm0000002": "imdb_cast"})
        rows = self.result("work_credit")
        self.assertEqual(Counter(r["role"] for r in rows), {"director": 1, "actor": 3})
        self.assertEqual(rows[0]["local_person_count"], "2")  # three ASINs, two original clusters
        self.assertEqual(self.result("identity_resolution")[0]["source_asins"], "A|B")
        before = {p.name: p.read_bytes() for p in self.dst.glob("*.csv")}
        resolve(self.src, self.actors, self.dst)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.dst.glob("*.csv")})

    def test_ambiguous_same_title_partial_evidence_and_conflicting_titles_never_propagate(self):
        self.source([(1, "a", "Lee", "A"), (2, "b", "Lee", "B"), (3, "b", "Lee", "C"),
                     (2, "c", "Lee", "D"), (4, "c", "Lee", "E"), (4, "d", "Lee", "F")],
                    [(1, 1, "Lee"), (1, 2, "Lee"), (2, 3, "Lee"), (3, 4, "Lee"),
                     (4, 1, "Lee", "director")])
        stats = resolve(self.src, self.actors, self.dst)
        self.assertEqual(stats["actors_rekeyed"], 0)
        self.assertEqual(stats["decisions"], {"ambiguous_in_film": 1, "conflicting_films": 1,
                                             "partial_evidence": 1, "no_match": 1})
        self.assertTrue(all(r["identity_key"] == r["person_id"] for r in self.result("identity_map")))

    def test_unrelated_people_with_same_name_keep_their_own_external_ids(self):
        self.source([(1, "a", "Lee", "A"), (2, "b", "Lee", "B")], [(1, 1, "Lee"), (2, 2, "Lee")])
        resolve(self.src, self.actors, self.dst)
        self.assertEqual([x["identity_key"] for x in self.result("identity_map")],
                         ["imdb:nm0000001", "imdb:nm0000002"])

    def test_two_local_people_on_one_product_never_collapse(self):
        self.source([(1, "a", "Lee", "A"), (1, "b", "Lee", "A")], [(1, 1, "Lee")])
        stats = resolve(self.src, self.actors, self.dst)
        self.assertEqual(stats["decisions"], {"same_product_collision": 2})
        self.assertEqual(len(self.result("work_credit")), 2)

    def test_counts_report_distinct_works_and_name_groups_without_merging(self):
        self.source([(1, "a", "Lee", "A"), (1, "b", "LEE", "A"), (1, "c", "Lee", "A"),
                     (1, "d", "Sam Kim", "A"), (1, "e", "Sam  Kim", "A"),
                     (2, "f", "Lee", "B"), (2, "g", "Lee", "C")],
                    [(1, 1, "Lee"), (2, 2, "Lee"), (2, 3, "Lee")])
        stats = resolve(self.src, self.actors, self.dst)
        self.assertEqual(stats["remaining_same_name"], {"works": 2, "groups": 3})
        self.assertEqual(stats["actor_links_after"], 7)

    def test_director_id_and_unresolved_director_evidence_are_protected(self):
        self.source([(1, "a", "Lee", "A"), (2, "b", "Lee", "B"), (3, "c", "Lee", "C"),
                     (3, "c", "Lee", "C", "director")],
                    [(1, 2, "Lee"), (2, 2, "Lee"), (3, 2, "Lee")], old={"a": 1}, conflicts={"b"})
        stats = resolve(self.src, self.actors, self.dst)
        self.assertEqual(stats["decisions"], {"existing_id_conflict": 1, "conflicting_directors": 1,
                                             "unresolved_director": 1})
        self.assertEqual(self.result("identity_map")[0]["identity_key"], "imdb:nm0000001")

    def test_bad_input_fails_before_projection(self):
        self.source([(1, "a", "Lee", "A")], [(1, 1, "Lee"), (1, 1, "Other")])
        with self.assertRaisesRegex(ValueError, "Conflicting primary names"):
            resolve(self.src, self.actors, self.dst)
        self.assertFalse(self.dst.exists())
        with self.assertRaisesRegex(ValueError, "outside"):
            resolve(self.src, self.actors, self.src)
        self.source([(1, "a", "Lee", "A")], [(1, 1, "Lee")])
        (self.src / "credit_evidence.csv").write_text("work_id,person_id,asin,mention_id,role\n")
        with self.assertRaisesRegex(ValueError, "Missing actor evidence"):
            resolve(self.src, self.actors, self.dst)


if __name__ == "__main__":
    unittest.main()
