import copy
import gzip
import hashlib
import json
import os
import re
import tempfile
import unittest
import unittest.mock
from pathlib import Path
import sys
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from graph import bench as graph_bench
from graph.import_release import check_release, review_parts
from graph.queries import Q, parameters
from graph.reader import Neo4jReader
from graph.verify_graph import RELATIONSHIPS, expected_counts, run_checks, verify
from member_c import api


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


def make_release(root: Path) -> Path:
    """A tiny consistent release: one film, one edition, one director, two genres, two reviews."""
    text = {
        "movies.csv": "work_id\nimdb:tt0241527\n",
        "product_edition.csv": "work_id,asin,edition_id\nimdb:tt0241527,B000000001,e1\n",
        "identity.csv": "identity_key,canonical_name,status\np1,Chris Columbus,imdb_director\n",
        "movie_genre.csv": "work_id,genre\nimdb:tt0241527,Adventure\nimdb:tt0241527,Family\n",
        "work_credit.csv": "work_id,identity_key,role,local_person_count\nimdb:tt0241527,p1,director,1\n",
        "audit.csv": ("category,product_count,raw_reviews,valid_reviews,dedup_reviews,quarantine_reviews\n"
                      "movie,1,2,2,2,0\n"),
        "harry_potter.csv": ("work_id,title,release_year,version_count,page_count,success_count,"
                             "snapshot_refs,verified_snapshots,review_count\n"
                             "imdb:tt0241527,Harry Potter,2001,1,1,1,1,0,2\n"),
    }
    files = {}
    for name, body in text.items():
        data = body.encode("utf-8")
        (root / name).write_bytes(data)
        files[name] = dict(rows=body.count("\n") - 1, bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    (root / "reviews").mkdir()
    reviews = [{"user_id": "u1"}, {"user_id": "u1"}, {"user_id": ""}]
    raw = "\n".join(json.dumps(r) for r in reviews) + "\n"
    packed = gzip.compress(raw.encode("utf-8"), mtime=0)
    (root / "reviews" / "part-000.jsonl.gz").write_bytes(packed)
    files["reviews/part-000.jsonl.gz"] = dict(rows=len(reviews), bytes=len(packed),
                                              sha256=hashlib.sha256(packed).hexdigest())
    (root / "manifest.json").write_text(json.dumps({
        "version": "movies-v1", "dataset": "sample", "files": files}), encoding="utf-8")
    return root


class Result:
    def __init__(self, rows):
        self.rows = rows

    def single(self):
        return self.rows[0]


class GraphSession:
    """Answers the fixed count statements of verify_graph. Nodes are keyed by label,
    relationships by type; a name used as the wrong kind is an error, as in a real graph."""

    def __init__(self, nodes, relationships, record):
        self.nodes, self.relationships, self.record = nodes, relationships, record

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def run(self, statement, **params):
        node = re.fullmatch(r"MATCH \(n:(\w+)\) RETURN count\(n\) AS n", statement)
        link = re.fullmatch(r"MATCH \(:(\w+)\)-\[r:(\w+)\]->\(:(\w+)\) RETURN count\(r\) AS n", statement)
        if statement.startswith("MATCH (r:DataRelease)"):
            return Result([self.record])
        if node:
            kind, key, table = "node label", node[1], self.nodes
        elif link:
            kind, key, table = "relationship type", link[2], self.relationships
        else:
            raise AssertionError("unexpected statement: " + statement)
        if key not in table:
            raise AssertionError(f"{key} is not a {kind} of this graph: {statement}")
        return Result([{"n": table[key]}])


class GraphVerificationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.release = make_release(Path(self._tmp.name))
        self.manifest = check_release(self.release)
        self.expected = expected_counts(self.release, self.manifest)

    def tearDown(self):
        self._tmp.cleanup()

    def graph(self, nodes=None, links=None):
        """A session whose graph counts equal the release, overridden by node label or relationship type."""
        types = {name: kind for name, _, kind, _, _ in RELATIONSHIPS}
        return GraphSession(dict(self.expected["nodes"], **(nodes or {})),
                            {types[name]: count for name, count in self.expected["relationships"].items()}
                            | (links or {}),
                            {"dataset": "sample", "version": "movies-v1-sample", "stage": "complete"})

    def test_nodes_and_relationships_are_counted_separately(self):
        self.assertEqual(self.expected["relationships"],
                         {"ReviewProductLinks": 3, "CreditMovieLinks": 1, "GenreMovieLinks": 2})
        report = run_checks(self.graph(), self.expected, self.manifest)
        self.assertTrue(report["passed"], report["failures"])
        self.assertFalse({"CREDITED_ON", "IN_GENRE"} & set(report["nodes"]))
        self.assertEqual(report["relationships"]["CreditMovieLinks"]["type"], "CREDITED_ON")

    def test_missing_relationship_is_reported_with_its_difference(self):
        report = run_checks(self.graph(links={"CREDITED_ON": 0}), self.expected, self.manifest)
        self.assertFalse(report["passed"])
        self.assertEqual(report["relationships"]["CreditMovieLinks"]["difference"], -1)
        self.assertEqual(len(report["failures"]), 1)
        self.assertIn("CreditMovieLinks", report["failures"][0])
        self.assertIn("相差 -1", report["failures"][0])

    def test_incomplete_release_record_is_reported(self):
        session = self.graph()
        session.record = {"dataset": "v1", "version": "movies-v1", "stage": "complete"}
        report = run_checks(session, self.expected, self.manifest)
        self.assertFalse(report["release_record"]["pass"])
        self.assertEqual(len(report["failures"]), 1)

    def test_verify_leaves_a_supplied_driver_open(self):
        session = self.graph()

        class Driver:
            closed = False

            def session(self, **kwargs):
                return session

        report = verify(self.release, driver=Driver())
        self.assertTrue(report["passed"], report["failures"])
        self.assertTrue(report["release"].endswith(self.release.name))

    def test_file_outside_the_manifest_is_rejected(self):
        (self.release / "reviews" / "part-009.jsonl.gz").write_bytes(gzip.compress(b""))
        with self.assertRaisesRegex(ValueError, "清单外文件.*part-009"):
            check_release(self.release)
        self.assertEqual(review_parts(self.manifest), ["reviews/part-000.jsonl.gz"])


class BenchExportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.shared = Path(self._tmp.name) / "exchange" / "benchmarks.json"

    def tearDown(self):
        self._tmp.cleanup()

    @staticmethod
    def record(query_id, **values):
        return dict(engine="neo4j", query_id=query_id, params={"k": 1}, **values)

    def test_first_write_then_update_keeps_other_engines_of_the_same_version(self):
        graph_bench.merge_shared(self.shared, "movies-v1-sample", [self.record("Q01", median_ms=9)])
        written = json.loads(self.shared.read_text(encoding="utf-8"))
        self.assertEqual((written["version"], len(written["records"])), ("movies-v1-sample", 1))
        written["records"].insert(0, dict(engine="spark", query_id="Q01", params={"k": 1}, median_ms=5))
        self.shared.write_text(json.dumps(written), encoding="utf-8")  # as B's own export would leave it
        graph_bench.merge_shared(self.shared, "movies-v1-sample",
                                 [self.record("Q01", median_ms=4), self.record("Q02", median_ms=6)])
        records = json.loads(self.shared.read_text(encoding="utf-8"))["records"]
        self.assertEqual([(r["engine"], r["query_id"], r["median_ms"]) for r in records],
                         [("spark", "Q01", 5), ("neo4j", "Q01", 4), ("neo4j", "Q02", 6)])
        self.assertFalse(self.shared.with_suffix(".tmp").exists())

    def test_other_version_file_is_replaced_not_mixed(self):
        self.shared.parent.mkdir()
        self.shared.write_text(json.dumps({"version": "movies-v1", "records": [self.record("Q01")]}),
                               encoding="utf-8")
        graph_bench.merge_shared(self.shared, "movies-v1-sample", [self.record("Q03")])
        written = json.loads(self.shared.read_text(encoding="utf-8"))
        self.assertEqual((written["version"], [r["query_id"] for r in written["records"]]),
                         ("movies-v1-sample", ["Q03"]))

    def test_answers_are_checked_against_the_same_version_reference(self):
        reference = graph_bench.reference_results("movies-v1-sample", "sample")
        self.assertIn("Q01", reference)

        class Reader:
            def __init__(self, answers):
                self.answers = answers

            def execute(self, request):
                return {"status": "ok", "rows": copy.deepcopy(self.answers[request["query_id"]]),
                        "elapsed_ms": 1.0}

        report = graph_bench.benchmark("movies-v1-sample", 2, ["Q01", "Q04"], Reader(reference))
        self.assertEqual([r["query_id"] for r in report["records"]], ["Q01", "Q04"])  # Q04's reference is empty

        empty = {qid: [] for qid in reference}
        with self.assertRaisesRegex(RuntimeError, "Q01.*行数 0"):
            graph_bench.benchmark("movies-v1-sample", 2, ["Q01"], Reader(empty))
        moved = {qid: rows for qid, rows in reference.items()}
        moved["Q01"] = list(reversed(reference["Q01"]))
        with self.assertRaisesRegex(RuntimeError, "Q01.*第 1 行"):
            graph_bench.benchmark("movies-v1-sample", 2, ["Q01"], Reader(moved))

    def test_q11_breaks_ties_by_the_original_category_code(self):
        self.assertIn("ORDER BY product_count DESC, category_code ASC", Q["Q11"])


class SparkWiringTests(unittest.TestCase):
    def fake_module(self, calls):
        module = types.ModuleType("spark_reader")

        def initialize():
            calls.append(os.environ.get("MOVIES_B_EDITION"))

        module.initialize = initialize
        module.spark_reader = lambda req: req
        return module

    def test_spark_edition_follows_the_service_dataset(self):
        self.assertEqual(api.spark_edition("movies-v1-sample", {}), "sample")
        self.assertEqual(api.spark_edition("movies-v1", {"EDITION": "v1"}), "v1")
        with self.assertRaisesRegex(ValueError, "不一致"):
            api.spark_edition("movies-v1-sample", {"MOVIES_B_EDITION": "v1"})

    def test_b_reader_starts_once_for_the_same_edition(self):
        calls = []
        previous = sys.modules.get("spark_reader")
        sys.modules["spark_reader"] = self.fake_module(calls)
        try:
            reader = api.load_spark_reader("movies-v1-sample")
            self.assertIs(reader("x"), "x")
        finally:
            if previous is None:
                sys.modules.pop("spark_reader", None)
            else:
                sys.modules["spark_reader"] = previous
        self.assertEqual(calls, ["sample"])
        self.assertNotIn("MOVIES_B_EDITION", os.environ)

    def test_conflicting_spark_edition_stops_before_starting(self):
        calls = []
        previous = sys.modules.get("spark_reader")
        sys.modules["spark_reader"] = self.fake_module(calls)
        try:
            with unittest.mock.patch.dict(os.environ, {"MOVIES_B_EDITION": "v1"}):
                with self.assertRaises(ValueError):
                    api.load_spark_reader("movies-v1-sample")
        finally:
            if previous is None:
                sys.modules.pop("spark_reader", None)
            else:
                sys.modules["spark_reader"] = previous
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
