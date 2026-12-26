"""Compare graph counts with the checked source release and check links."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .import_release import check_release, read_csv, read_jsonl_gz


def expected_counts(release: Path, manifest=None) -> dict[str, int]:
    manifest = manifest or check_release(release)
    files = manifest["files"]
    expected = {}
    for source, label in (
        ("movies.csv", "Movie"),
        ("product_edition.csv", "Edition"),
        ("product_edition.csv", "Product"),
        ("identity.csv", "Person"),
        ("audit.csv", "AuditCategory"),
        ("harry_potter.csv", "PotterWork"),
    ):
        expected[label] = int(files[source]["rows"])
    expected["Genre"] = len({x["genre"] for x in read_csv(release / "movie_genre.csv")})
    expected["CREDITED_ON"] = int(files["work_credit.csv"]["rows"])
    expected["IN_GENRE"] = int(files["movie_genre.csv"]["rows"])
    parts = sorted((release / "reviews").glob("part-*.jsonl.gz"))
    review_parts = [p.relative_to(release).as_posix() for p in parts]
    expected["Review"] = sum(int(files[name]["rows"]) for name in review_parts)
    expected["User"] = len({row["user_id"] for part in parts for row in read_jsonl_gz(part)
                            if row.get("user_id")})
    return expected


def verify(release: Path) -> dict:
    from neo4j import GraphDatabase
    uri = os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
    user = os.environ.get("NEO4J_USER", "neo4j")
    password = os.environ.get("NEO4J_PASSWORD")
    database = os.environ.get("NEO4J_DATABASE", "neo4j")
    if not password:
        raise RuntimeError("请设置 NEO4J_PASSWORD。")
    manifest = check_release(release)
    expected = expected_counts(release, manifest)
    driver = GraphDatabase.driver(uri, auth=(user, password))
    try:
        driver.verify_connectivity()
        checks = {}
        with driver.session(database=database) as session:
            release_row = session.run(
                "MATCH (r:DataRelease) RETURN r.dataset AS dataset, r.version AS version, r.stage AS stage"
            ).single()
            expected_version = "movies-v1-sample" if manifest.get("dataset") == "sample" else "movies-v1"
            checks["DataRelease"] = {
                "expected": {"dataset": manifest.get("dataset"), "version": expected_version, "stage": "complete"},
                "observed": None if release_row is None else dict(release_row),
            }
            checks["DataRelease"]["pass"] = checks["DataRelease"]["observed"] == checks["DataRelease"]["expected"]
            for label, count in expected.items():
                if not label.isidentifier():
                    continue
                observed = int(session.run(f"MATCH (n:{label}) RETURN count(n) AS n").single()["n"])
                checks[label] = {"expected": count, "observed": observed, "pass": count == observed}
            checks["ReviewProductLinks"] = {
                "expected": expected["Review"],
                "observed": int(session.run("MATCH (:Review)-[r:REVIEWS_PRODUCT]->(:Product) RETURN count(r) AS n").single()["n"]),
            }
            checks["CreditMovieLinks"] = {
                "expected": expected["CREDITED_ON"],
                "observed": int(session.run("MATCH (:Person)-[r:CREDITED_ON]->(:Movie) RETURN count(r) AS n").single()["n"]),
            }
            checks["GenreMovieLinks"] = {
                "expected": expected["IN_GENRE"],
                "observed": int(session.run("MATCH (:Movie)-[r:IN_GENRE]->(:Genre) RETURN count(r) AS n").single()["n"]),
            }
        for key in ("ReviewProductLinks", "CreditMovieLinks", "GenreMovieLinks"):
            checks[key]["pass"] = checks[key]["expected"] == checks[key]["observed"]
        return {"release": str(release.resolve()), "checks": checks,
                "passed": all(x["pass"] for x in checks.values())}
    finally:
        driver.close()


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
