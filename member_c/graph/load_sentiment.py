"""Attach versioned sentiment to Review and materialize a count per Movie for Q15."""
import argparse
from pathlib import Path

from member_c import api  # Make the shared member_a/app modules importable.
from .import_release import batched
from .reader import Neo4jReader, sentiment_sources
from sentiment import METHOD, VERSIONS, handoff, rows


def install(reader, source, receipt):
    if reader.check_version() != receipt["version"]:
        raise ValueError("Neo4j 发布版本不一致")
    label_source = sentiment_sources(receipt["version"]).get(receipt["sha256"])
    if not label_source:
        raise ValueError("标签摘要未在当前发布版本中登记。")
    with reader.driver.session(database=reader.database) as s:
        if s.run("MATCH (r:Review) RETURN count(r) AS n").single()["n"] != receipt["unique_ids"]:
            raise ValueError("评论数量不匹配")
        # Never expose partial batches. A failed import can be retried from the start.
        s.run("MATCH (d:DataRelease) SET d.sentiment_stage='loading'").consume()
        for batch in batched(rows(source, receipt), 4000):
            n = s.run("""UNWIND $batch AS row MATCH (r:Review {review_id:row[0]})
                         SET r.sentiment=row[1] RETURN count(r) AS n""",
                      batch=[[key, label] for key, label, _ in batch]).single()["n"]
            if n != len(batch):
                raise ValueError("标签无法匹配图中的评论")
        totals = {r["label"]: r["n"] for r in s.run(
            "MATCH (r:Review) RETURN r.sentiment AS label,count(*) AS n")}
        if totals != receipt["labels"]:
            raise ValueError("图标签计数不匹配")
        # Aggregate by product first to avoid an expansion for each review.
        with s.begin_transaction() as tx:
            tx.run("MATCH (m:Movie) SET m.positive_reviews=0").consume()
            count = tx.run("""
                MATCH (r:Review {sentiment:'positive'})-[:REVIEWS_PRODUCT]->(p:Product)
                WITH p,count(*) AS n
                MATCH (p)<-[:LISTED_AS]-(:Edition)<-[:HAS_EDITION]-(m:Movie)
                WITH m,sum(n) AS k SET m.positive_reviews=k RETURN sum(k) AS n
            """).single()["n"]
            if count != totals['positive']:
                raise ValueError("正面评论与电影关联数量不一致")
            tx.run("""MATCH (d:DataRelease) SET d.sentiment_stage='complete',
                      d.sentiment_method=$method,d.sentiment_sha256=$digest,d.sentiment_source=$source""",
                   method=METHOD,digest=receipt["sha256"],source=label_source).consume()
            tx.commit()
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--edition", choices=VERSIONS, required=True)
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    source, receipt = handoff(args.edition, args.directory)
    reader = Neo4jReader(version=VERSIONS[args.edition])
    try:
        print(reader.version, install(reader, source, receipt))
    finally:
        reader.close()
