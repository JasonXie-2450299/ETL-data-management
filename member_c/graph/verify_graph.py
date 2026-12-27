"""Compare graph counts with the checked source release and check links.

Nodes and relationships are counted separately: a relationship type such as
CREDITED_ON is never looked up as a node label.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .import_release import VERSIONS, check_release, content_fingerprint, read_csv, read_jsonl_gz, review_parts

NODE_SOURCES = (
    ("movies.csv", "Movie"),
    ("product_edition.csv", "Edition"),
    ("product_edition.csv", "Product"),
    ("identity.csv", "Person"),
    ("audit.csv", "AuditCategory"),
    ("harry_potter.csv", "PotterWork"),
)
# name: (start label, relationship type, end label, source of the expected count)
RELATIONSHIPS = (
    ("ReviewProductLinks", "Review", "REVIEWS_PRODUCT", "Product", "Review"),
    ("CreditMovieLinks", "Person", "CREDITED_ON", "Movie", "work_credit.csv"),
    ("GenreMovieLinks", "Movie", "IN_GENRE", "Genre", "movie_genre.csv"),
    ("MovieEditionLinks", "Movie", "HAS_EDITION", "Edition", "product_edition.csv"),
    ("EditionProductLinks", "Edition", "LISTED_AS", "Product", "product_edition.csv"),
    ("ProductPageLinks", "Product", "HAS_SOURCE_PAGE", "SourcePage", "product_page.csv"),
    ("PotterMovieLinks", "PotterWork", "DESCRIBES", "Movie", "harry_potter.csv"),
    ("UserReviewLinks", "User", "WROTE", "Review", "identified_reviews"),
    ("EvidenceLinks", "SourcePage", "EVIDENCE_FOR", "Movie", "evidence"),
)


def expected_counts(release: Path, manifest=None) -> dict:
    """Expected node and relationship counts, read from the manifest and the release files."""
    manifest = manifest or check_release(release)
    files = manifest["files"]
    nodes = {label: int(files[source]["rows"]) for source, label in NODE_SOURCES}
    nodes["Genre"] = len({x["genre"] for x in read_csv(release / "movie_genre.csv")})
    names = review_parts(manifest)
    parts = [release / name for name in names]
    nodes["Review"] = sum(int(files[name]["rows"]) for name in names)
    users = set()
    identified = 0
    for part in parts:
        for row in read_jsonl_gz(part):
            if row.get("user_id"):
                users.add(row["user_id"])
                identified += 1
    nodes["User"] = len(users)
    pages = {r["asin"] for r in read_csv(release / "product_page.csv")}
    works = {r["work_id"] for r in read_csv(release / "movies.csv")}
    evidence = set()
    for row in read_csv(release / "harry_potter_evidence.csv"):
        pages.add(row["asin"])
        if row["work_id"] in works:
            evidence.add((row["asin"], row["work_id"]))
    nodes["SourcePage"] = len(pages)
    counts = {key: int(info["rows"]) for key, info in files.items()}
    counts.update(Review=nodes["Review"], identified_reviews=identified, evidence=len(evidence))
    relationships = {name: counts[source] for name, _, _, _, source in RELATIONSHIPS}
    expected = {"nodes": nodes, "relationships": relationships}
    if manifest["dataset"] == "v3":
        expected["enrichment"] = {
            "dated_works": int(manifest["quality"]["films_with_release_date"]),
            "starring_links": int(manifest["quality"]["role_rows"]["starring"]),
            "inconsistent_dates": 0,
            "starring_without_actor": 0,
        }
    return expected


def _count(session, statement: str) -> int:
    return int(session.run(statement).single()["n"])


def run_checks(session, expected: dict, manifest: dict) -> dict:
    """Count nodes and relationships in one session and report every shortfall."""
    report = {"nodes": {}, "relationships": {}, "release_record": {}}
    releases = session.run(
        "MATCH (r:DataRelease) RETURN r.dataset AS dataset, r.version AS version, r.stage AS stage, "
        "r.content_fingerprint AS fingerprint LIMIT 2"
    ).data()
    expected_version = VERSIONS[manifest["dataset"]]
    wanted = {"dataset": manifest["dataset"], "version": expected_version, "stage": "complete",
              "fingerprint": content_fingerprint(manifest)}
    observed = releases[0] if len(releases) == 1 else releases
    report["release_record"] = {"expected": wanted, "observed": observed, "pass": observed == wanted}
    for label, count in expected["nodes"].items():
        seen = _count(session, f"MATCH (n:{label}) RETURN count(n) AS n")
        report["nodes"][label] = {"expected": count, "observed": seen,
                                  "difference": seen - count, "pass": seen == count}
    for name, start, kind, end, _ in RELATIONSHIPS:
        count = expected["relationships"][name]
        seen = _count(session, f"MATCH (:{start})-[r:{kind}]->(:{end}) RETURN count(r) AS n")
        report["relationships"][name] = {"type": kind, "expected": count, "observed": seen,
                                         "difference": seen - count, "pass": seen == count}
    failures = []
    if "enrichment" in expected:
        queries = {
            "dated_works": "MATCH (m:Movie) WHERE m.release_date IS NOT NULL RETURN count(m) AS n",
            "starring_links": "MATCH (:Person)-[c:CREDITED_ON {role:'starring'}]->(:Movie) RETURN count(c) AS n",
            "inconsistent_dates": """MATCH (m:Movie)
                WHERE m.precision IS NULL OR NOT (m.precision IN ['day','year'])
                   OR (m.precision='day') <> (m.release_date IS NOT NULL)
                RETURN count(m) AS n""",
            "starring_without_actor": """MATCH (p:Person)-[c:CREDITED_ON {role:'starring'}]->(m:Movie)
                WHERE NOT EXISTS { MATCH (p)-[:CREDITED_ON {role:'actor'}]->(m) }
                RETURN count(c) AS n""",
        }
        report["enrichment"] = {}
        for key, stmt in queries.items():
            count = expected["enrichment"][key]
            seen = _count(session, stmt)
            report["enrichment"][key] = {"expected": count, "observed": seen, "pass": seen == count}
            if seen != count:
                failures.append(f"{key}: 期望 {count}，实际 {seen}")
    record = report["release_record"]
    if not record["pass"]:
        failures.append(f"DataRelease: 期望 {wanted}，实际 {observed}")
    for group in ("nodes", "relationships"):
        for name, item in report[group].items():
            if not item["pass"]:
                failures.append(f"{name}: 期望 {item['expected']}，实际 {item['observed']}，"
                                f"相差 {item['difference']}")
    report["failures"] = failures
    report["passed"] = not failures
    return report


def verify(release: Path, driver=None) -> dict:
    """Check the graph loaded from ``release``. A caller-supplied driver is left open."""
    manifest = check_release(release)
    expected = expected_counts(release, manifest)
    database = os.environ.get("NEO4J_DATABASE", "neo4j")
    if driver is None:
        from neo4j import GraphDatabase
        uri = os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
        user = os.environ.get("NEO4J_USER", "neo4j")
        password = os.environ.get("NEO4J_PASSWORD")
        if not password:
            raise RuntimeError("请设置 NEO4J_PASSWORD。")
        driver = GraphDatabase.driver(uri, auth=(user, password))
        try:
            driver.verify_connectivity()
            with driver.session(database=database) as session:
                report = run_checks(session, expected, manifest)
        finally:
            driver.close()
    else:
        with driver.session(database=database) as session:
            report = run_checks(session, expected, manifest)
    report["release"] = str(release.resolve())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = verify(args.release)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
