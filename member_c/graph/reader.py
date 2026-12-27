"""Neo4j query adapter returning the shared FastAPI result contract."""
from __future__ import annotations

import time
import json

from .import_release import MEMBER_A, content_fingerprint
from .queries import parameters


class Neo4jReader:
    def __init__(self, uri=None, user=None, password=None, database=None, version="movies-v1"):
        import os
        self.uri = uri or os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
        self.user = user or os.environ.get("NEO4J_USER", "neo4j")
        self.password = password or os.environ.get("NEO4J_PASSWORD")
        self.database = database or os.environ.get("NEO4J_DATABASE", "neo4j")
        self.version = version
        edition = {"movies-v1": "v1", "movies-v1-sample": "sample"}[version]
        manifest = MEMBER_A / "results" / "manifests" / edition / "manifest.json"
        self.fingerprint = content_fingerprint(json.loads(manifest.read_bytes()))
        if not self.password:
            raise RuntimeError("请设置 NEO4J_PASSWORD。")
        from neo4j import GraphDatabase
        self.driver = GraphDatabase.driver(self.uri, auth=(self.user, self.password))
        try:
            self.driver.verify_connectivity()
        except Exception:
            self.close()
            raise

    def close(self):
        self.driver.close()

    def check_version(self):
        with self.driver.session(database=self.database) as session:
            rows = session.run("MATCH (r:DataRelease) RETURN r.version AS version, r.stage AS stage, "
                               "r.content_fingerprint AS fingerprint LIMIT 2").data()
        if rows != [{"version": self.version, "stage": "complete", "fingerprint": self.fingerprint}]:
            raise ValueError("Neo4j 发布版本、完成状态或数据指纹与本次请求不一致。")
        return self.version

    def explain(self, query_id, params):
        statement, bound = parameters(query_id, params)
        with self.driver.session(database=self.database) as session:
            return session.run("EXPLAIN " + statement, **bound).consume().plan

    @staticmethod
    def _native(value, typ):
        if value is None:
            return None
        if typ == "int":
            return int(value)
        if typ == "number":
            return float(value)
        if typ == "text":
            return str(value)
        raise ValueError("查询目录包含不支持的字段类型。")

    def execute(self, request):
        """Callable supplied to member_a.app.fastapi_adapter dispatch."""
        query_id = request["query_id"]
        params = dict(request["params"])
        statement, bound = parameters(query_id, params)
        if request.get("version") != self.version:
            raise ValueError("请求与 Neo4j 数据版本不一致。")
        version = self.check_version()
        with self.driver.session(database=self.database) as session:
            if query_id == "Q15":
                ready = session.run("""MATCH (d:DataRelease {version:$version, sentiment_stage:'complete',
                                    sentiment_method:'en-body-count-v1'}) RETURN count(d) AS n""",
                                    version=version).single()["n"]
                if ready != 1:
                    return dict(request,engine="neo4j",status="unavailable",elapsed_ms=None,
                                row_count=None,rows=[],error="Neo4j 尚未装载同版情感标签。")
            start = time.perf_counter_ns()
            raw_rows = session.run(statement, **bound).data()
            elapsed_ms = round((time.perf_counter_ns() - start) / 1_000_000, 3)
        from catalog import BY_ID
        columns = BY_ID[query_id]["columns"]
        rows = [
            {col["key"]: self._native(raw[col["key"]], col["type"]) for col in columns}
            for raw in raw_rows
        ]
        return {
            "engine": "neo4j",
            "status": "ok",
            "elapsed_ms": elapsed_ms,
            "row_count": len(rows),
            "rows": rows,
            "error": None,
            "version": version,
            "query_id": query_id,
            "params": params,
        }
