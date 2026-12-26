"""Mount A's query catalog and OpenGauss adapter with C's Neo4j reader."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEMBER_A_APP = ROOT / "member_a" / "app"
if str(MEMBER_A_APP) not in sys.path:
    sys.path.insert(0, str(MEMBER_A_APP))


def create_app(dataset=None, with_web=True, spark_reader=None):
    from fastapi_adapter import Service, create_app as create_shared_app
    from .graph.reader import Neo4jReader

    dataset = dataset or os.environ.get("MOVIES_DATASET", "movies-v1")
    editions = {"movies-v1": "v1", "movies-v1-sample": "sample"}
    if dataset not in editions:
        raise ValueError("MOVIES_DATASET 必须为 movies-v1 或 movies-v1-sample。")
    relational = Service("opengauss", editions[dataset])
    graph = Neo4jReader(version=dataset)
    adapters = {"neo4j": graph.execute}
    if spark_reader is not None:
        adapters["spark"] = spark_reader
    app = create_shared_app(relational, adapters, with_web=with_web)
    app.state.neo4j_reader = graph

    @app.on_event("shutdown")
    def close_graph():
        graph.close()

    return app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8781)
    parser.add_argument("--dataset", choices=["movies-v1", "movies-v1-sample"])
    parser.add_argument("--api-only", action="store_true")
    args = parser.parse_args()
    import uvicorn
    app = create_app(args.dataset, with_web=not args.api_only)
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
