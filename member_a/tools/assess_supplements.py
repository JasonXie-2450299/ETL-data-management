"""Read-only feasibility measurements. The output is NOT an importable release."""
import argparse
import csv
import datetime as dt
import gzip
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from select_principals import sha

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def export(path, columns, records):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(columns.split())
        w.writerows(records)


def checked_release(root):
    manifest = root / "manifest.json"
    spec = read(manifest)
    if (spec["version"], spec["dataset"]) != ("movies-v1", "v1"):
        raise ValueError("Expected the full movies-v1 release")
    if sha(manifest) != sha(ROOT / "results/manifests/v1/manifest.json"):
        raise ValueError("Not the frozen v1 manifest")
    for table in ["movies", "product_edition", "identity", "identity_map", "work_credit", "credit_evidence"]:
        file = root / (table + ".csv")
        if sha(file) != spec["files"][file.name]["sha256"]:
            raise ValueError(f"Input hash mismatch for {file.name}")
    films = {r["imdb_id"]: r for r in rows(root / "movies.csv")}
    if len(films) != spec["files"]["movies.csv"]["rows"] or any(
            v["work_id"] != "imdb:" + k for k, v in films.items()):
        raise ValueError("Invalid title keys")
    return films


def day(row):
    """Keep dates at explicit day precision, never padded YYYY-01-01 values."""
    if row.get("precision") != "11" or row.get("calendar") != "Q1985727":
        return None
    text = row.get("date", "").partition("T")[0]
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", text):
        return None
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        return None


def regional_case(records, year):
    if not records:
        return "no_item", None
    if len({r["item"] for r in records}) != 1:
        return "multiple_items", None
    known = [(r, day(r)) for r in records if day(r)]
    if not known:
        return "no_day", None
    usa = [(r, d) for r, d in known if r.get("region") == "Q30"]
    if not usa:
        return "no_us_day", None
    dates = {d for _, d in usa}
    if len(dates) != 1:
        return "us_multiple_days", None
    d = next(iter(dates))
    if d.year != year:
        return "us_other_year", None
    if not any(r.get("ref") == "true" for r, _ in usa):
        return "us_no_reference", None
    return "us_review_only", d


def assess_dates(cache, films, out):
    submitted, by_id, dates = set(), defaultdict(list), []
    cache_files = sorted(cache.glob("*.json"))
    for path in cache_files:
        data = read(path)
        ids = set(data["ids"])
        if submitted & ids or not ids <= films.keys() or len(ids) != len(data["ids"]):
            raise ValueError("Unexpected or duplicate batch")
        submitted.update(ids)
        dates.append(data["retrieved"])
        for r in data["rows"]:
            if r["id"] not in ids:
                raise ValueError("Foreign IMDb identifier in response")
            by_id[r["id"]].append(r)
    if submitted != films.keys():
        raise ValueError(f"Incomplete collection: {len(submitted)} / {len(films)}. Resume fetch.")
    status, counts, monthly, detail = Counter(), Counter(), Counter(), []
    quarters, weekday = Counter(), Counter()
    for tid, movie in films.items():
        year = int(movie["release_year"])
        records = by_id[tid]
        result, us = regional_case(records, year)
        status[result] += 1
        if us:
            monthly[us.month] += 1
            quarters[(us.month - 1) // 3 + 1] += 1
            weekday[us.isoweekday()] += 1
        items = {r["item"] for r in records}
        valid = [(r, day(r)) for r in records if day(r)]
        days = {d for _, d in valid}
        us_days = {d for r, d in valid if r.get("region") == "Q30"}
        if len(items) == 1:
            counts["unique_item"] += 1
            counts["day"] += bool(days)
            counts["many_days"] += len(days) > 1
            counts["matching_year_day"] += any(d.year == year for d in days)
            counts["region_day"] += any(r.get("region") for r, _ in valid)
            counts["region_day_same_year_ref"] += any(
                r.get("region") and d.year == year and r.get("ref") == "true" for r, d in valid)
            counts["us_day"] += bool(us_days)
            counts["us_review_with_format"] += bool(us and any(
                r.get("region") == "Q30" and r.get("ref") == "true" and r.get("format")
                for r, _ in valid))
        detail.append((movie["work_id"], year, ",".join(sorted(items)), len(days),
                       "|".join(str(d) for d in sorted(us_days)), result, us or ""))
    export(out / "date_review.csv", "work_id year items distinct_days us_days status us_candidate_only", detail)
    fields = "id item statement date precision calendar region place format ref"
    export(out / "date_evidence.csv", fields,
           ([r.get(k, "") for k in fields.split()] for key in sorted(by_id) for r in by_id[key]))
    return dict(submitted=len(submitted), batches=len(cache_files), first_utc=min(dates),
                last_utc=max(dates), unique_item_stats=dict(counts), status=dict(status),
                us_review_months={f"{m:02d}": monthly[m] for m in range(1, 13)},
                us_review_quarters=dict(quarters), us_review_iso_weekdays=dict(weekday))


def assess_legacy(root, films, db, raw):
    years = {v["work_id"]: int(v["release_year"]) for v in films.values()}
    editions, dates = {}, defaultdict(set)
    results = Counter(films=len(films), full_film_dates=sum(bool(v["release_date"]) for v in films.values()),
                      year_only=sum(v["precision"] == "year" for v in films.values()))
    for row in rows(root / "product_edition.csv"):
        work = row["work_id"]
        editions[row["asin"]] = row["source_sha256"]
        if row["product_release_date"]:
            values = json.loads(row["product_release_date"])
            if len(values) != 1:
                raise ValueError("Review multi-valued product dates")
            d = dt.datetime.strptime(values[0], "%B %d, %Y").date()
            dates[work].add(d)
            results["edition_dates"] += 1
            results["edition_wrong_year"] += d.year != years[work]
    results.update(editions=len(editions), films_with_edition_dates=len(dates),
                   films_with_multiple_edition_dates=sum(len(v) > 1 for v in dates.values()))
    if db:
        with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as c:
            if dict(c.execute("SELECT work_id,release_year FROM dim_movie")) != years:
                raise ValueError("Reference DB differs from the film set")
            first = dict(c.execute("SELECT work_id,MIN(day_id) FROM fact_review GROUP BY work_id"))
        results["missing_review"] = len(years.keys() - first.keys())
        results["first_review_wrong_year"] = sum(int(day_id) // 10000 != years[w] for w, day_id in first.items())
    if raw:
        matched = set()
        with gzip.open(raw, "rt", encoding="utf-8") as f:
            for line in f:
                item = json.loads(line)
                results["raw_products"] += 1
                key = item["asin"]
                if key not in editions:
                    continue
                if key in matched or item["content_sha256"] != editions[key]:
                    raise ValueError("Duplicate or mismatched ASIN in selected source")
                matched.add(key)
                fields = item["field_candidates"]
                labels = str(item["detail_labels"]).casefold()
                results["products_original_release_label"] += "original release date" in labels
                results["products_with_actor"] += bool(fields.get("actor"))
                results["products_starring_label"] += bool(
                    fields.get("starring") or "starring" in labels or any(
                        "starring" in str(a.get(k, "")).casefold()
                        for a in fields.get("actor", []) for k in ("raw_label", "raw_role")))
        if matched != editions.keys():
            raise ValueError("Missing ASINs in selected source")
        results["verified_products"] = len(matched)
    return dict(results)


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def review_queue(out, films):
    """List the two evidence types together without declaring either as verified."""
    people = defaultdict(set)
    for row in rows(out / "actor_review.csv"):
        if row["status"] in {"id_agrees", "name_review_only"}:
            people[row["work_id"]].add(row["possible_nconst"])
    records = []
    for row in rows(out / "date_review.csv"):
        work = row["work_id"]
        if row["status"] != "us_review_only" or work not in people:
            continue
        movie = films[work[5:]]
        title = movie["title"]
        if title.lstrip().startswith(("=", "+", "-", "@")):
            title = "'" + title
        records.append((work, title, row["year"], row["us_candidate_only"],
                        "https://www.wikidata.org/wiki/" + row["items"],
                        len(people[work]), "|".join(sorted(people[work])), "待核实", "待核实"))
    export(out / "review_queue.csv",
           "作品编号 片名 上映年份 美国日期候选 Wikidata来源 演员候选数 演员候选编号 日期审核 主演审核", records)
    return len(records)


def match_state(person, local, external):
    if not external:
        return "missing"
    if len(local) != 1 or len(external) != 1:
        return "ambiguous"
    if person.startswith("imdb:"):
        return "id_conflict" if person[5:] not in external else "id_agrees"
    return "name_review_only"


def actor_checks(root, films, subset, out):
    source = read(subset / "input.json")
    if (sha(subset / "actors.csv") != source["actors"] or
            sha(root / "movies.csv") != source["movies"] or
            source["names"] != read(root / "imdb_manifest.json")["name.basics"]["sha256"]):
        raise ValueError("Unmatched movie, actor or name snapshot")
    names = {r["identity_key"]: norm(r["canonical_name"]) for r in rows(root / "identity.csv")}
    mapping = {r["person_id"]: r["identity_key"] for r in rows(root / "identity_map.csv")}
    local, bywork = defaultdict(set), defaultdict(set)
    roles = Counter()
    for r in rows(root / "work_credit.csv"):
        roles[r["role"]] += 1
        if r["role"] == "actor":
            actor, w = r["identity_key"], r["work_id"]
            bywork[w].add(actor)
            local[w, names[actor]].add(actor)
    first = defaultdict(lambda: defaultdict(set))
    for r in rows(root / "credit_evidence.csv"):
        if (r["role"], r["order_basis"], r["credit_order"]) == ("actor", "byline_span", "1"):
            first[r["work_id"]][r["asin"]].add(mapping[r["person_id"]])
    multi = [list(a.values()) for a in first.values() if len(a) > 1]
    name_conflicts = sum(len({frozenset(names[x] for x in g) for g in a}) > 1 for a in multi)
    ext, credits = defaultdict(set), defaultdict(dict)
    missing_names = 0
    for row in rows(subset / "actors.csv"):
        w = films[row["imdb_id"]]["work_id"]
        nm = row["nconst"]
        rank = int(row["ordering"])
        credits[w][nm] = min(credits[w].get(nm, rank), rank)
        if row["primary_name"]:
            ext[w, norm(row["primary_name"])].add(nm)
        else:
            missing_names += 1
    candidate, inverse, notes = defaultdict(set), defaultdict(set), []
    stats = Counter()
    for (w, name), ids in sorted(local.items()):
        possible = ext.get((w, name), set())
        for key in sorted(ids):
            status = match_state(key, ids, possible)
            stats[status] += 1
            if status in {"name_review_only", "id_agrees"}:
                nm = next(iter(possible))
                candidate[key].add(nm)
                inverse[nm].add(key)
            notes.append((w, key, status, sorted(possible)))
    pairs, works, sensitivity = [], set(), {n: set() for n in (1, 3)}
    unique_ids = set()
    for w, key, status, possible in notes:
        rank = None
        if status in {"name_review_only", "id_agrees"}:
            nm = possible[0]
            seq = sorted(credits[w], key=credits[w].get)
            rank = seq.index(nm) + 1
            works.add(w)
            unique_ids.add((w, nm))
            for n in sensitivity:
                if rank <= n:
                    sensitivity[n].add((w, key))
            if len(candidate[key]) > 1 or len(inverse[nm]) > 1:
                status = "cross_film_ambiguity"
        pairs.append((w, key, status, "|".join(possible), rank or ""))
    export(out / "actor_review.csv", "work_id identity_key status possible_nconst actor_position", pairs)
    clean = {w for w, _, state, _, _ in pairs if state in {"id_agrees", "name_review_only"}}
    us = {r["work_id"] for r in rows(out / "date_review.csv") if r["status"] == "us_review_only"}
    examples = []
    for r in read(ROOT / "results/opengauss/v1/reference_results.json")["Q14"]:
        if norm(r["actor_a"]) == norm(r["actor_b"]) and r["id_a"] != r["id_b"]:
            for w, actors in bywork.items():
                if {r["id_a"], r["id_b"]} <= actors:
                    examples.append({"work": w, "name": r["actor_a"],
                                     "local_keys": len(local[w, norm(r["actor_a"])]),
                                     "possible_nconst_count": len(ext[w, norm(r["actor_a"])])})
    return dict(source=source, actors=roles["actor"], starring=roles["starring"], with_actor=len(bywork),
                ambiguous_local_name_groups=sum(len(s) > 1 for s in local.values()),
                films_with_ambiguous_name=len({w for (w, _), s in local.items() if len(s) > 1}),
                multi_byline=len(multi), different_first_name=name_conflicts,
                with_principal_actor=len(credits), missing_primary_names=missing_names,
                local_match=dict(stats), works_with_candidate=len(works),
                film_person_pairs=len(unique_ids), after_cross_film_check=dict(Counter(p[2] for p in pairs)),
                works_after_cross_film_check=len(clean), works_also_us_review_only=len(clean & us),
                local_key_to_multiple_nm=sum(len(s) > 1 for s in candidate.values()),
                nm_to_multiple_local_keys=sum(len(s) > 1 for s in inverse.values()),
                sensitivity_only={str(n): {"links": len(v), "films": len({w for w, _ in v})}
                                  for n, v in sensitivity.items()}, q14_name_pairs=examples)


def q05_probe():
    """Exercise the current SQL using synthetic names on an isolated in-memory database."""
    sql = (ROOT / "sql/queries.sql").read_text("utf-8").split("-- Q05", 1)[1].split("\n", 1)[1].split("-- Q06")[0]
    with sqlite3.connect(":memory:") as c:
        c.executescript("""
          CREATE TABLE dim_person(identity_key TEXT PRIMARY KEY,canonical_name TEXT);
          CREATE TABLE work_credit(work_id TEXT,identity_key TEXT,credit_role TEXT);
          INSERT INTO dim_person VALUES ('a','A'),('b','B');
          INSERT INTO work_credit VALUES ('w1','a','actor'),('w2','b','actor');
        """)

        def run():
            return {r[3]: r[2] for r in c.execute(sql, {"actor": "%", "limit": 20})}

        before = run()
        c.execute("INSERT INTO work_credit VALUES ('w1','a','starring')")
        after = run()
        # Proposed coverage gate. Test on a separate table, outside the v1 data contract.
        c.executescript("""
          CREATE TABLE reviewed(work_id TEXT, identity_key TEXT, lead INTEGER NOT NULL
             CHECK(lead IN (0,1)), PRIMARY KEY(work_id,identity_key));
          INSERT INTO reviewed VALUES ('w1','a',1);
        """)

        def gated():
            return dict(c.execute("""
              SELECT c.identity_key,
                     CASE WHEN COUNT(r.lead)=COUNT(*) THEN SUM(r.lead) END
              FROM work_credit c LEFT JOIN reviewed r
              ON c.identity_key=r.identity_key AND c.work_id=r.work_id
              WHERE c.credit_role='actor' GROUP BY c.identity_key
            """))

        known_one = gated()
        c.execute("INSERT INTO reviewed VALUES ('w2','b',0)")
        known_both = gated()
        c.execute("INSERT INTO work_credit VALUES ('w3','a','actor')")
        incomplete = gated()
    return dict(empty=before, partial=after, uncovered_reported_zero=after["b"] == 0,
                proposed_gate=dict(reviewed_one=known_one, reviewed_both=known_both,
                                   extra_unreviewed_work=incomplete))


def replay(db):
    """Compare the four affected defaults on a read-only SQLite DB to the archived openGauss rows."""
    import sys
    sys.path.insert(0, str(ROOT / "app"))
    from catalog import bind, normalize, validate

    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        edition = conn.execute("SELECT version_id FROM dw_release").fetchone()[0]
        key = {"movies-v1": "v1", "movies-v1-sample": "sample"}[edition]
        saved = read(ROOT / f"results/opengauss/{key}/reference_results.json")
        report = {}
        for qid in ("Q01", "Q02", "Q05", "Q14"):
            sql, args = bind(qid, validate(qid, {}))
            found = normalize(qid, conn.execute(sql, args).fetchall())
            if found != saved[qid]:
                raise ValueError(f"Mismatch: {edition} {qid}")
            report[qid] = len(found)
        name = "Daniel Radcliffe"
        sql, args = bind("Q05", validate("Q05", {"actor": name, "limit": 200}))
        found = normalize("Q05", conn.execute(sql, args).fetchall())
        if not found or any(x["starring_count"] is not None for x in found):
            raise ValueError("Existing Q05 no longer reports unknown starring counts")
        return {"version": edition, "matched_default_rows": report, "q05_radcliffe_null_rows": len(found)}


def case_checks(subset, out):
    """Positive controls from the studio pages listed in docs/supplement_feasibility.md."""
    examples = {"tt0362227": ("Tom Hanks", "Catherine Zeta-Jones"),
                "tt0120591": ("Bruce Willis", "Billy Bob Thornton", "Liv Tyler"),
                "tt0113862": ("Richard Dreyfuss", "Glenne Headly", "Alicia Witt")}
    wanted = {(key, norm(name)) for key, names in examples.items() for name in names}
    current = {}
    for row in rows(subset / "actors.csv"):
        key = (row["imdb_id"], norm(row["primary_name"]))
        if key in wanted:
            current[key] = row["nconst"]
    pairs = {("imdb:" + tid, nm) for (tid, _), nm in current.items()}
    matches = [r for r in rows(out / "actor_review.csv")
               if (r["work_id"], r["possible_nconst"]) in pairs and r["actor_position"]]
    dates = {r["work_id"]: (r["status"], r["us_days"]) for r in rows(out / "date_review.csv")
             if r["work_id"][5:] in examples}
    return {"positive_names": len(wanted), "in_principals": len(current),
            "work_scoped_candidates": len(matches),
            "cross_film_ambiguity": sum(r["status"] == "cross_film_ambiguity" for r in matches),
            "date_cases": dates}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ["release", "wikidata", "imdb", "out"]:
        p.add_argument(name, type=Path)
    p.add_argument("--db", type=Path)
    p.add_argument("--sample-db", type=Path)
    p.add_argument("--raw-products", type=Path)
    args = p.parse_args()
    if args.out.resolve().is_relative_to(args.release.resolve()):
        p.error("Output must be outside the frozen release")
    films = checked_release(args.release)
    args.out.mkdir(parents=True, exist_ok=True)
    result = {"version": "movies-v1", "manifest_sha256": sha(args.release / "manifest.json")}
    result["dates"] = assess_dates(args.wikidata, films, args.out)
    result["actors"] = actor_checks(args.release, films, args.imdb, args.out)
    if review_queue(args.out, films) != result["actors"]["works_also_us_review_only"]:
        raise ValueError("Review queue does not reconcile")
    result["q05_sqlite_probe"] = q05_probe()
    result["controls"] = case_checks(args.imdb, args.out)
    result["replays"] = [replay(db) for db in (args.sample_db, args.db) if db]
    result["baseline"] = assess_legacy(args.release, films, args.db, args.raw_products)
    text = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    (args.out / "summary.json").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
