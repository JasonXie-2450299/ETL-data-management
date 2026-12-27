"""Offline boundary cases, no network or database server required."""
import csv
import gzip
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from assess_supplements import assess_dates, day, match_state, norm, q05_probe, regional_case
from select_principals import extract


def statement(date="2004-06-18", **overrides):
    return dict({"item": "Q318766", "date": date + "T00:00:00Z", "calendar": "Q1985727",
                 "precision": "11", "region": "Q30", "ref": "true"}, **overrides)


class Dates(unittest.TestCase):
    def test_padding_is_not_january_first(self):
        for precision in ("9", "10"):
            self.assertIsNone(day(statement("1995-01-01", precision=precision)))
        self.assertIsNone(day(statement("2001-02-29")))
        self.assertIsNone(day(statement(calendar="Q1985786")))
        self.assertEqual(day(statement("2000-02-29")).day, 29)

    def test_unique_candidate_never_auto_accepted(self):
        self.assertEqual(regional_case([statement(), statement()], 2004)[0], "us_review_only")

    def test_year_region_and_reference_matter(self):
        for example, expected in [
            (statement(region="Q145"), "no_us_day"),
            (statement(ref="false"), "us_no_reference"),
            (statement("2005-01-01"), "us_other_year"),
            (statement(precision="9"), "no_day"),
        ]:
            self.assertEqual(regional_case([example], 2004), (expected, None))

    def test_multiple_dates_or_entities(self):
        self.assertEqual(regional_case([statement(), statement("2004-06-15")], 2004),
                         ("us_multiple_days", None))
        self.assertEqual(regional_case([statement(), statement(item="Q123")], 2004),
                         ("multiple_items", None))
        self.assertEqual(regional_case([], 2004), ("no_item", None))

    def test_unfinished_collection_is_not_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError, "Incomplete collection"):
                assess_dates(Path(d), {"tt0362227": {}}, Path(d))


class Actors(unittest.TestCase):
    def test_nonunique_or_contradictory_is_not_a_link(self):
        self.assertEqual(match_state("a", {"a", "b"}, {"nm1"}), "ambiguous")
        self.assertEqual(match_state("a", {"a"}, {"nm1", "nm2"}), "ambiguous")
        self.assertEqual(match_state("imdb:nm1", {"imdb:nm1"}, {"nm2"}), "id_conflict")
        self.assertEqual(match_state("a", {"a"}, set()), "missing")

    def test_name_does_not_confirm_starring(self):
        self.assertEqual(norm(" Tom   HANKS "), "tom hanks")
        self.assertEqual(match_state("a", {"a"}, {"nm1"}), "name_review_only")
        self.assertEqual(match_state("imdb:nm1", {"imdb:nm1"}, {"nm1"}), "id_agrees")

    def test_q05_missing_and_partial_detection(self):
        result = q05_probe()
        self.assertEqual(result["empty"], {"a": None, "b": None})
        self.assertEqual(result["partial"]["a"], 1)
        self.assertIsNone(result["partial"]["b"])
        self.assertFalse(result["uncovered_reported_zero"])

    def test_proposed_gate_distinguishes_unknown_from_reviewed_negative(self):
        gate = q05_probe()["proposed_gate"]
        self.assertEqual(gate["reviewed_one"], {"a": 1, "b": None})
        self.assertEqual(gate["reviewed_both"], {"a": 1, "b": 0})
        self.assertEqual(gate["extra_unreviewed_work"], {"a": None, "b": 0})

    def test_filter_preserves_cast_category_not_directors(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "movies.csv").write_text("imdb_id\ntt0000001\n", encoding="utf-8")
            with gzip.open(path / "credits.gz", "wt", encoding="utf-8") as f:
                f.write("tconst\tordering\tnconst\tcategory\n"
                        "tt0000001\t1\tnm1\tdirector\n"
                        "tt0000001\t2\tnm2\tactress\n"
                        "tt0000002\t1\tnm3\tactor\n")
            with gzip.open(path / "names.gz", "wt", encoding="utf-8") as f:
                f.write("nconst\tprimaryName\nnm1\tAnn\nnm2\tLee\n")
            extract(path / "movies.csv", path / "credits.gz", path / "names.gz", path)
            with (path / "actors.csv").open(encoding="utf-8") as f:
                self.assertEqual([(r["nconst"], r["category"]) for r in csv.DictReader(f)],
                                 [("nm2", "actress")])


if __name__ == "__main__":
    unittest.main()
