"""Idempotent batch importer for a validated Movies release directory."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Iterable


def read_csv(path: Path) -> Iterable[dict[str, str | None]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            yield {k: (v if v != "" else None) for k, v in row.items()}


def read_jsonl_gz(path: Path) -> Iterable[dict]:
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def batched(rows: Iterable[dict], size: int):
    batch = []
    for row in rows:
        batch.append(row)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


MEMBER_A = Path(__file__).resolve().parents[2] / "member_a"
VERSIONS = {"sample": "movies-v1-sample", "v1": "movies-v1", "v2": "movies-v2", "v3": "movies-v3"}
EDITIONS = {version: edition for edition, version in VERSIONS.items()}


def manifest_version(edition: str) -> str:
    # The original sample is a subset of the v1 release, with a distinct API version.
    return "movies-v1" if edition == "sample" else VERSIONS[edition]


def content_fingerprint(manifest: dict) -> str:
    hashes = {name: info["sha256"] for name, info in manifest["files"].items()}
    return hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def frozen_manifest_hash(edition: str) -> str:
    pins = json.loads((MEMBER_A / "deliverables/release_verification.json").read_bytes())
    matches = [p for p in pins["packages"] if p["edition"] == edition]
    if (len(matches) != 1 or not matches[0].get("manifest_sha256")
            or matches[0].get("version", pins["version"]) != manifest_version(edition)):
        raise ValueError("缺少唯一的同版本冻结清单校验值。")
    return matches[0]["manifest_sha256"]


def review_parts(manifest: dict) -> list[str]:
    """Review shards declared by the manifest, in a fixed order. Nothing else is imported."""
    return sorted(name for name in manifest["files"]
                  if name.startswith("reviews/") and name.endswith(".jsonl.gz"))


def check_release(release: Path) -> dict:
    manifest_path = release / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"找不到发布清单：{manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    edition = manifest.get("dataset")
    if edition not in VERSIONS or manifest.get("version") != manifest_version(edition):
        raise ValueError("发布清单 dataset 或 version 不正确。")
    # Use exactly the same inventory, column order and frozen hash as openGauss,
    # before opening the database (especially before --reset).
    tools_dir = str(MEMBER_A / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from release import verify
    try:
        with redirect_stdout(sys.stderr):
            return verify(release, edition=edition, manifest_sha256=frozen_manifest_hash(edition))
    except RuntimeError as exc:
        raise ValueError(f"发布包校验失败（请检查冻结版本、缺失或清单外文件）：{exc}") from exc


def _batch(session, cypher: str, rows: list[dict]) -> int:
    if not rows:
        return 0
    result = session.run(cypher, rows=rows)
    summary = result.consume()
    return summary.counters.nodes_created + summary.counters.relationships_created + summary.counters.properties_set


def _load_csv(driver, database: str, release: Path, filename: str, cypher: str, batch_size: int) -> int:
    path = release / filename
    if not path.is_file():
        raise FileNotFoundError(f"必需文件不存在：{filename}")
    total = 0
    with driver.session(database=database) as session:
        for chunk in batched(read_csv(path), batch_size):
            total += _batch(session, cypher, chunk)
    print(f"{filename}: rows loaded in batches")
    return total


def _load_reviews(driver, database: str, release: Path, parts: list[str], batch_size: int) -> int:
    if not parts:
        raise FileNotFoundError("发布清单的 files 中没有 reviews/part-*.jsonl.gz 分片")
    total = 0
    query = """
    UNWIND $rows AS r
    MERGE (v:Review {review_id:r.logical_review_id})
    SET v.score=toInteger(r.score), v.review_time_utc=r.review_time_utc,
        v.review_year=toInteger(r.review_year), v.review_month=toInteger(r.review_month),
        v.review_quarter=toInteger(r.review_quarter), v.review_weekday=toInteger(r.review_weekday),
        v.summary=r.summary, v.text=r.text, v.profile_name=r.profile_name,
        v.helpfulness_ratio=CASE WHEN r.helpfulness_ratio IS NULL THEN null ELSE toFloat(r.helpfulness_ratio) END
    WITH v,r
    FOREACH (_ IN CASE WHEN r.user_id IS NULL OR r.user_id='' THEN [] ELSE [1] END |
        MERGE (u:User {user_id:r.user_id})
        SET u.profile_name=coalesce(r.profile_name,u.profile_name)
        MERGE (u)-[:WROTE]->(v)
    )
    WITH v,r
    MATCH (p:Product {asin:r.asin})
    MERGE (v)-[:REVIEWS_PRODUCT]->(p)
    """
    with driver.session(database=database) as session:
        for name in parts:
            path = release / name
            n = 0
            def normalized():
                for row in read_jsonl_gz(path):
                    from datetime import date
                    d = date.fromisoformat(row["review_time_utc"][:10])
                    row.update(review_year=d.year, review_month=d.month,
                               review_quarter=(d.month - 1) // 3 + 1,
                               review_weekday=d.isoweekday())
                    yield row
            for chunk in batched(normalized(), batch_size):
                _batch(session, query, chunk)
                n += len(chunk)
            total += n
            print(f"{path.name}: {n} reviews")
    return total


def load_release(release: Path, reset: bool = False, batch_size: int = 2000, optimize: bool = False) -> dict:
    release = release.resolve()
    manifest = check_release(release)
    dataset = manifest["dataset"]
    release_version = manifest["version"]
    expected_version = VERSIONS[dataset]
    fingerprint = content_fingerprint(manifest)
    uri = os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
    user = os.environ.get("NEO4J_USER", "neo4j")
    password = os.environ.get("NEO4J_PASSWORD")
    database = os.environ.get("NEO4J_DATABASE", "neo4j")
    if not password:
        raise RuntimeError("请设置 NEO4J_PASSWORD，密码不写入代码或命令历史。")
    from neo4j import GraphDatabase

    driver = GraphDatabase.driver(uri, auth=(user, password))
    try:
        driver.verify_connectivity()
        if reset:
            with driver.session(database=database) as session:
                if session.run("MATCH (d:DataRelease) WHERE d.version <> $version "
                               "AND (d.dataset IN ['v2','v3'] OR $dataset IN ['v2','v3']) RETURN d LIMIT 1",
                               version=expected_version, dataset=dataset).single():
                    raise ValueError("v2 和 v3 必须使用独立图数据库，不能通过 --reset 覆盖其他版本。")
                session.run("MATCH (r:DataRelease) SET r.stage='resetting'").consume()
                session.run("MATCH (n) CALL { WITH n DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS").consume()
        schema = Path(__file__).with_name("schema.cypher").read_text(encoding="utf-8")
        with driver.session(database=database) as session:
            for statement in schema.split(";"):
                if statement.strip():
                    session.run(statement).consume()
            releases = session.run(
                "MATCH (r:DataRelease) RETURN r.dataset AS dataset, r.version AS version, "
                "r.content_fingerprint AS fingerprint, r.stage AS stage LIMIT 2"
            ).data()
            if len(releases) > 1:
                raise ValueError("Neo4j 中存在多个发布版本，请先检查目标库。")
            existing = releases[0] if releases else None
            if not existing and session.run("MATCH (n) RETURN 1 LIMIT 1").single():
                raise ValueError("目标库已有数据且缺少发布记录，请改用空库。")
            if existing and (existing["dataset"] != dataset or existing["version"] != expected_version):
                raise ValueError("Neo4j 中已存在另一数据版本。请使用专用数据库，或显式清理后重导。")
            if existing and existing["fingerprint"] != fingerprint:
                raise ValueError("同一版本对应不同发布文件。请创建新数据版本或显式清理后重导。")
            if existing and existing["stage"] not in ("loading", "complete"):
                raise ValueError("上次清理未完成，请确认目标库后重新清理。")
            if optimize:
                optimize_schema = Path(__file__).with_name("optimize.cypher").read_text(encoding="utf-8")
                for statement in optimize_schema.split(";"):
                    if statement.strip():
                        session.run(statement).consume()
                session.run("CALL db.awaitIndexes(600)").consume()
            if existing and existing["stage"] == "complete" and existing["fingerprint"] == fingerprint:
                return {"dataset": dataset, "version": expected_version,
                        "status": "already_loaded", "content_fingerprint": fingerprint,
                        "neo4j_database": database}
            session.run(
                "MERGE (r:DataRelease {dataset:$dataset}) "
                "SET r.version=$version, r.manifest_version=$manifest_version, "
                "r.content_fingerprint=$fingerprint, r.stage='loading'",
                dataset=dataset, version=expected_version, manifest_version=release_version,
                fingerprint=fingerprint,
            ).consume()

        # Dimension nodes and relationships use source keys. MERGE makes an interrupted
        # import safely repeatable, while the release guard prevents mixing editions.
        _load_csv(driver, database, release, "movies.csv", """
        UNWIND $rows AS x MERGE (m:Movie {work_id:x.work_id})
        SET m += x, m.release_year=toInteger(x.release_year),
            m.release_date=CASE WHEN x.precision='day' THEN date(x.release_date) ELSE null END,
            m.review_count=toInteger(x.review_count), m.avg_score=toFloat(x.avg_score),
            m.title_lc=toLower(coalesce(x.title,'')), m.original_title_lc=toLower(coalesce(x.original_title,''))
        """, batch_size)
        _load_csv(driver, database, release, "identity.csv", """
        UNWIND $rows AS x MERGE (p:Person {identity_key:x.identity_key})
        SET p += x, p.canonical_name=coalesce(x.canonical_name,x.name),
            p.name_lc=toLower(coalesce(x.canonical_name,x.name,''))
        """, batch_size)
        _load_csv(driver, database, release, "product_edition.csv", """
        UNWIND $rows AS x
        MERGE (m:Movie {work_id:x.work_id})
        MERGE (e:Edition {edition_id:x.edition_id})
        SET e += x
        MERGE (p:Product {asin:x.asin})
        SET p += x
        MERGE (m)-[:HAS_EDITION]->(e)
        MERGE (e)-[:LISTED_AS]->(p)
        """, batch_size)
        _load_csv(driver, database, release, "product_page.csv", """
        UNWIND $rows AS x
        MERGE (p:Product {asin:x.asin})
        MERGE (s:SourcePage {asin:x.asin})
        SET s += x
        MERGE (p)-[:HAS_SOURCE_PAGE]->(s)
        """, batch_size)
        _load_csv(driver, database, release, "movie_genre.csv", """
        UNWIND $rows AS x
        MERGE (m:Movie {work_id:x.work_id})
        MERGE (g:Genre {name:x.genre})
        MERGE (m)-[:IN_GENRE]->(g)
        """, batch_size)
        _load_csv(driver, database, release, "work_credit.csv", """
        UNWIND $rows AS x
        MERGE (m:Movie {work_id:x.work_id})
        MERGE (p:Person {identity_key:x.identity_key})
        MERGE (p)-[c:CREDITED_ON {role:x.role}]->(m)
        SET c.local_person_count=toInteger(x.local_person_count)
        """, batch_size)
        _load_csv(driver, database, release, "audit.csv", """
        UNWIND $rows AS x
        MERGE (a:AuditCategory {name:x.category})
        SET a.product_count=toInteger(x.product_count), a.raw_reviews=toInteger(x.raw_reviews),
            a.valid_reviews=toInteger(x.valid_reviews), a.dedup_reviews=toInteger(x.dedup_reviews),
            a.quarantine_reviews=toInteger(x.quarantine_reviews)
        """, batch_size)
        _load_csv(driver, database, release, "harry_potter.csv", """
        UNWIND $rows AS x
        MERGE (w:PotterWork {work_id:x.work_id})
        SET w += x, w.release_year=toInteger(x.release_year), w.version_count=toInteger(x.version_count),
            w.page_count=toInteger(x.page_count), w.success_count=toInteger(x.success_count),
            w.snapshot_refs=toInteger(x.snapshot_refs), w.verified_snapshots=toInteger(x.verified_snapshots),
            w.review_count=toInteger(x.review_count)
        MERGE (m:Movie {work_id:x.work_id})
        MERGE (w)-[:DESCRIBES]->(m)
        """, batch_size)
        _load_csv(driver, database, release, "harry_potter_evidence.csv", """
        UNWIND $rows AS x
        MERGE (s:SourcePage {asin:x.asin})
        SET s += x
        WITH s,x
        OPTIONAL MATCH (m:Movie {work_id:x.work_id})
        FOREACH (_ IN CASE WHEN m IS NULL THEN [] ELSE [1] END | MERGE (s)-[:EVIDENCE_FOR]->(m))
        """, batch_size)
        review_count = _load_reviews(driver, database, release, review_parts(manifest), batch_size)
        with driver.session(database=database) as session:
            observed = session.run("MATCH (r:Review) RETURN count(r) AS n").single()["n"]
            linked = session.run("MATCH (:Review)-[r:REVIEWS_PRODUCT]->(:Product) RETURN count(r) AS n").single()["n"]
        expected = sum(manifest["files"][name]["rows"] for name in review_parts(manifest))
        if not expected == review_count == observed == linked:
            raise RuntimeError(f"评论导入异常，清单 {expected}，读取 {review_count}，库内 {observed}，关联商品 {linked}")
        with driver.session(database=database) as session:
            session.run(
                "MATCH (r:DataRelease {dataset:$dataset}) "
                "SET r.stage='complete', r.review_count=$reviews, r.content_fingerprint=$fingerprint",
                dataset=dataset, reviews=review_count, fingerprint=fingerprint,
            ).consume()
        return {"dataset": dataset, "version": expected_version, "status": "complete",
                "content_fingerprint": fingerprint, "reviews_read": review_count,
                "reviews_in_graph": observed, "neo4j_database": database}
    finally:
        driver.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--release", type=Path, required=True)
    p.add_argument("--batch-size", type=int, default=2000)
    p.add_argument("--reset", action="store_true", help="清空目标 Neo4j 数据库后重导")
    p.add_argument("--optimize", action="store_true", help="创建查询优化用的二级索引")
    args = p.parse_args()
    if args.batch_size < 1:
        p.error("--batch-size 必须大于 0")
    print(json.dumps(load_release(args.release, args.reset, args.batch_size, args.optimize), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
