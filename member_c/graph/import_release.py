"""Idempotent batch importer for a validated Movies v1 release directory."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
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


# Files that accompany a release directory without being listed under "files".
RELEASE_SIDE_FILES = ("manifest.csv", "manifest.json", "SHA256SUMS")


def review_parts(manifest: dict) -> list[str]:
    """Review shards declared by the manifest, in a fixed order. Nothing else is imported."""
    return sorted(name for name in manifest["files"]
                  if name.startswith("reviews/") and name.endswith(".jsonl.gz"))


def check_release(release: Path) -> dict:
    manifest_path = release / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"找不到发布清单：{manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_files = manifest.get("files")
    if not isinstance(expected_files, dict):
        raise ValueError("manifest.json 缺少 files 文件清单")
    declared = set(expected_files) | set(RELEASE_SIDE_FILES)
    present = {p.relative_to(release).as_posix() for p in release.rglob("*") if p.is_file()}
    if present - declared:
        raise ValueError("发布目录含清单外文件，请清理后重试：" + "、".join(sorted(present - declared)))
    for rel, entry in expected_files.items():
        p = release / rel
        if not p.is_file():
            raise FileNotFoundError(f"发布文件缺失：{rel}")
        if entry.get("bytes") is not None and p.stat().st_size != int(entry["bytes"]):
            raise ValueError(f"文件大小不匹配：{rel}")
        if entry.get("sha256"):
            h = hashlib.sha256()
            with p.open("rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            if h.hexdigest() != entry["sha256"]:
                raise ValueError(f"SHA-256 不匹配：{rel}")
    return manifest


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
    dataset = str(manifest.get("dataset") or release.name)
    release_version = str(manifest.get("version") or "movies-v1")
    if dataset not in {"sample", "v1"}:
        raise ValueError("发布清单 dataset 只支持 sample 或 v1。")
    if release_version != "movies-v1":
        raise ValueError("只支持 movies-v1 发布清单。")
    expected_version = "movies-v1-sample" if dataset == "sample" else "movies-v1"
    fingerprint = hashlib.sha256(json.dumps(
        {name: info.get("sha256") for name, info in sorted(manifest["files"].items())},
        sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()
    uri = os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
    user = os.environ.get("NEO4J_USER", "neo4j")
    password = os.environ.get("NEO4J_PASSWORD")
    database = os.environ.get("NEO4J_DATABASE", "neo4j")
    if not password:
        raise RuntimeError("请设置 NEO4J_PASSWORD，密码不写入代码或命令历史。")
    from neo4j import GraphDatabase

    driver = GraphDatabase.driver(uri, auth=(user, password))
    driver.verify_connectivity()
    try:
        if reset:
            with driver.session(database=database) as session:
                session.run("MATCH (n) DETACH DELETE n").consume()
        schema = Path(__file__).with_name("schema.cypher").read_text(encoding="utf-8")
        with driver.session(database=database) as session:
            for statement in schema.split(";"):
                if statement.strip():
                    session.run(statement).consume()
            if optimize:
                optimize_schema = Path(__file__).with_name("optimize.cypher").read_text(encoding="utf-8")
                for statement in optimize_schema.split(";"):
                    if statement.strip():
                        session.run(statement).consume()
            existing = session.run(
                "MATCH (r:DataRelease) RETURN r.dataset AS dataset, r.version AS version, "
                "r.content_fingerprint AS fingerprint, r.stage AS stage LIMIT 1"
            ).single()
            if existing and (existing["dataset"] != dataset or existing["version"] != expected_version):
                raise ValueError("Neo4j 中已存在另一数据版本。请使用专用数据库，或显式清理后重导。")
            if existing and existing["fingerprint"] not in (None, fingerprint):
                raise ValueError("同一版本对应不同发布文件。请创建新数据版本或显式清理后重导。")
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
        # import safely repeatable, while the release guard prevents mixing sample/v1.
        _load_csv(driver, database, release, "movies.csv", """
        UNWIND $rows AS x MERGE (m:Movie {work_id:x.work_id})
        SET m += x, m.release_year=toInteger(x.release_year),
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
        if observed != review_count:
            raise RuntimeError(f"评论导入后数量不符，本次读取 {review_count}，库内 {observed}")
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
