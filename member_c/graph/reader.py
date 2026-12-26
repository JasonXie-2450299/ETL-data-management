"""Neo4j query adapter returning the shared FastAPI result contract."""
from __future__ import annotations

import time

from .queries import parameters


class Neo4jReader:
    def __init__(self, uri=None, user=None, password=None, database=None, version="movies-v1"):
        import os
        self.uri = uri or os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
        self.user = user or os.environ.get("NEO4J_USER", "neo4j")
        self.password = password or os.environ.get("NEO4J_PASSWORD")
        self.database = database or os.environ.get("NEO4J_DATABASE", "neo4j")
        self.version = version
        if not self.password:
            raise RuntimeError("请设置 NEO4J_PASSWORD。")
        from neo4j import GraphDatabase
        self.driver = GraphDatabase.driver(self.uri, auth=(self.user, self.password))
        self.driver.verify_connectivity()

    def close(self):
        self.driver.close()

    def _actual_version(self):
        with self.driver.session(database=self.database) as session:
            rows = session.run("MATCH (r:DataRelease) RETURN DISTINCT r.version AS version, r.stage AS stage").data()
        versions = {(r["version"], r["stage"]) for r in rows}
        if versions != {(self.version, "complete")}:
            raise ValueError("Neo4j 发布版本与本次请求不一致。")
        return next(iter(versions))[0]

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
        version = self._actual_version()
        start = time.perf_counter_ns()
        with self.driver.session(database=self.database) as session:
            raw_rows = session.run(statement, **bound).data()
        elapsed_ms = round((time.perf_counter_ns() - start) / 1_000_000, 3)
        from catalog import BY_ID
        columns = BY_ID[query_id]["columns"]
        rows = [
            {col["key"]: self._native(raw.get(col["key"]), col["type"]) for col in columns}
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
