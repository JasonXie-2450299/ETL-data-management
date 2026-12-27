"""Mount A's query catalog and OpenGauss adapter with C's Neo4j reader and B's Spark reader."""
from __future__ import annotations

import argparse
import importlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEMBER_A_APP = ROOT / "member_a" / "app"
MEMBER_B = ROOT / "member_b"
if str(MEMBER_A_APP) not in sys.path:
    sys.path.insert(0, str(MEMBER_A_APP))

EDITIONS = {"movies-v1": "v1", "movies-v1-sample": "sample"}


def resolve_dataset(dataset=None) -> str:
    dataset = dataset or os.environ.get("MOVIES_DATASET", "movies-v1")
    if dataset not in EDITIONS:
        raise ValueError("MOVIES_DATASET 必须为 movies-v1 或 movies-v1-sample。")
    return dataset


def spark_edition(dataset: str, environ=None) -> str:
    """The edition B's reader must load. B defaults to sample, so it is tied to this service."""
    environ = os.environ if environ is None else environ
    edition = EDITIONS[dataset]
    current = environ.get("MOVIES_B_EDITION") or environ.get("EDITION")
    if current is not None and current != edition:
        raise ValueError(
            f"Spark 的数据版本（{current}）与本服务的数据集 {dataset} 不一致，"
            f"请把 MOVIES_B_EDITION 或 EDITION 改为 {edition}，或删除该变量。")
    return edition


def load_spark_reader(dataset: str):
    """Start B's Spark session for the same edition and return its query function."""
    edition = spark_edition(dataset)
    if str(MEMBER_B) not in sys.path:
        sys.path.insert(0, str(MEMBER_B))
    try:
        module = importlib.import_module("spark_reader")
    except ImportError as err:
        raise RuntimeError(
            f"无法载入组员 B 的 spark_reader（{MEMBER_B / 'spark_reader.py'}）或其依赖，"
            "请确认 member_b 与 member_a、member_c 同级且已安装 PySpark 和 Java，"
            "或使用 --no-spark 只启动 openGauss 与 Neo4j。") from err
    # B's initialize() reads the edition from the environment once, at first use.
    previous = os.environ.get("MOVIES_B_EDITION")
    os.environ["MOVIES_B_EDITION"] = edition
    try:
        module.initialize()
    finally:
        if previous is None:
            os.environ.pop("MOVIES_B_EDITION", None)
        else:
            os.environ["MOVIES_B_EDITION"] = previous
    return module.spark_reader


def create_app(dataset=None, with_web=True, spark_reader=None, spark=True):
    """Serve the three engines. ``spark_reader`` replaces B's reader; ``spark=False`` leaves Spark out."""
    from fastapi_adapter import Service, create_app as create_shared_app
    from .graph.reader import Neo4jReader

    dataset = resolve_dataset(dataset)
    relational = Service("opengauss", EDITIONS[dataset])
    graph = Neo4jReader(version=dataset)
    if spark_reader is None and spark:
        spark_reader = load_spark_reader(dataset)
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
    parser.add_argument("--dataset", choices=sorted(EDITIONS))
    parser.add_argument("--api-only", action="store_true")
    parser.add_argument("--no-spark", action="store_true",
                        help="不接入组员 B 的 Spark，只提供 openGauss 与 Neo4j")
    args = parser.parse_args()
    import uvicorn
    app = create_app(args.dataset, with_web=not args.api_only, spark=not args.no_spark)
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
