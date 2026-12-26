import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import sys
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from graph.import_release import check_release
from graph.queries import Q, parameters
from graph.reader import Neo4jReader


class QueryContractTests(unittest.TestCase):
    def test_all_catalog_queries_have_statements(self):
        self.assertEqual({f"Q{i:02}" for i in range(1, 14)}, set(Q) - {"Q14_PAIR", "Q14_TRIPLE"})
        pair, _ = parameters("Q14", {"genre": "Drama", "size": "2", "limit": 10})
        self.assertTrue(pair)

    def test_text_values_are_bound_and_not_interpolated(self):
        statement, bound = parameters("Q03", {"title": "A_%!'", "limit": 7})
        self.assertIn("$title_lc", statement)
        self.assertNotIn("A_%!'", statement)
        self.assertEqual(bound["title_lc"], "a_%!'")

    def test_pair_and_triple_queries_are_distinct(self):
        pair, params = parameters("Q14", {"genre": "Drama", "size": "2", "limit": 10})
        triple, _ = parameters("Q14", {"genre": "Drama", "size": "3", "limit": 10})
        self.assertIn("null AS actor_c", pair)
        self.assertIn("MATCH (c:Person)", triple)
        self.assertEqual(params["genre"], "Drama")

    def test_empty_genre_uses_shared_all_genres_semantics(self):
        _, p = parameters("Q06", {"genre": "", "start_year": 2000, "end_year": 2012})
        self.assertEqual(p["genre"], "*")

    def test_native_types_preserve_null(self):
        self.assertIsNone(Neo4jReader._native(None, "int"))
        self.assertEqual(Neo4jReader._native(4, "int"), 4)
        self.assertEqual(Neo4jReader._native(4, "number"), 4.0)


class ReleaseManifestTests(unittest.TestCase):
    def test_manifest_hash_is_checked_before_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            file = root / "movies.csv"
            file.write_text("work_id\n", encoding="utf-8")
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
            (root / "manifest.json").write_text(json.dumps({
                "version": "movies-v1", "dataset": "sample",
                "files": {"movies.csv": {"bytes": file.stat().st_size, "sha256": digest}},
            }), encoding="utf-8")
            manifest = check_release(root)
            self.assertEqual(manifest["dataset"], "sample")
            file.write_text("damaged\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                check_release(root)


class Neo4jReaderTests(unittest.TestCase):
    def test_reader_response_matches_shared_contract(self):
        app_path = Path(__file__).resolve().parents[2] / "member_a" / "app"
        sys.path.insert(0, str(app_path))
        fake_catalog = types.ModuleType("catalog")
        fake_catalog.BY_ID = {
            "Q01": {"columns": [
                {"key": "release_year", "type": "int"},
                {"key": "movie_count", "type": "int"},
                {"key": "product_count", "type": "int"},
                {"key": "review_count", "type": "int"},
            ]}
        }
        old = sys.modules.get("catalog")
        sys.modules["catalog"] = fake_catalog

        class Result:
            def __init__(self, rows):
                self.rows = rows
            def data(self):
                return self.rows
            def single(self):
                return self.rows[0]

        class Session:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def run(self, statement, **params):
                if "DISTINCT r.version" in statement:
                    return Result([{"version": "movies-v1-sample", "stage": "complete"}])
                return Result([{"release_year": 2001, "movie_count": 1,
                                "product_count": 2, "review_count": 4}])

        class Driver:
            def session(self, **kwargs):
                return Session()

        try:
            reader = object.__new__(Neo4jReader)
            reader.driver = Driver()
            reader.database = "neo4j"
            reader.version = "movies-v1-sample"
            reader._has_starring = lambda: False
            result = reader.execute({
                "query_id": "Q01", "version": "movies-v1-sample",
                "params": {"start_year": 2000, "end_year": 2012},
            })
            self.assertEqual(result["engine"], "neo4j")
            self.assertEqual(result["row_count"], 1)
            self.assertEqual(result["rows"][0]["release_year"], 2001)
            self.assertEqual(result["params"]["start_year"], 2000)
            self.assertGreaterEqual(result["elapsed_ms"], 0)
        finally:
            if old is None:
                sys.modules.pop("catalog", None)
            else:
                sys.modules["catalog"] = old


if __name__ == "__main__":
    unittest.main()
