"""Exercise the real FastAPI routes with in-process readers and no live services."""
import importlib.util
import unittest
from unittest.mock import patch

from member_c import api


@unittest.skipUnless(importlib.util.find_spec("fastapi") and importlib.util.find_spec("httpx"),
                     "Install FastAPI and httpx for HTTP integration tests")
class ApiTests(unittest.TestCase):
    def test_matched_partial_and_shutdown(self):
        from fastapi.testclient import TestClient
        version = "movies-v1-sample"
        data = dict(status="ok", row_count=1, elapsed_ms=1, error=None,
                    rows=[dict(release_year=2001, movie_count=1, product_count=2, review_count=4)])
        query = dict(version=version, query_id="Q01", params=dict(start_year=2001, end_year=2001))
        with patch("fastapi_adapter.Service") as service, patch("member_c.graph.reader.Neo4jReader") as graph, \
                patch.object(api, "load_spark_reader") as spark:
            local = service.return_value
            local.engine, local.version = "opengauss", version
            local.request.return_value = dict(query, results=[dict(data, engine="opengauss")])
            graph.return_value.execute.side_effect = lambda req: dict(req, **data, engine="neo4j")
            spark.return_value = lambda req: dict(req, **data, engine="spark")
            for enabled in (True, False):
                with TestClient(api.create_app(version, spark=enabled)) as client:
                    response = client.post("/api/query", json=query)
                    self.assertEqual(response.status_code, 200)
                    payload = response.json()
                    self.assertEqual(payload["status"], "matched" if enabled else "partial")
                    self.assertIs(payload["consistent"], True if enabled else None)
                    self.assertEqual(client.post("/api/query", json=dict(query, version="wrong")).status_code, 400)
                    if not enabled:
                        self.assertIsNone(payload["results"][1]["elapsed_ms"])
            spark.assert_called_once_with(version)
            self.assertEqual(graph.return_value.close.call_count, 2)

    def test_failed_spark_start_closes_graph(self):
        with patch("fastapi_adapter.Service"), patch("member_c.graph.reader.Neo4jReader") as graph, \
                patch.object(api, "load_spark_reader", side_effect=RuntimeError("Spark unavailable")):
            with self.assertRaisesRegex(RuntimeError, "Spark unavailable"):
                api.create_app("movies-v1")
            graph.return_value.close.assert_called_once()
