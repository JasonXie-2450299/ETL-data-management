"""Fetch public release statements only. No private credentials or release rows are sent."""
import argparse
import csv
import datetime as dt
import gzip
import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

URL = "https://query.wikidata.org/sparql"
UA = "MoviesDW-Course/1.0 (educational feasibility evaluation; https://github.com/JasonXie-2450299/ETL-data-management)"
QUERY = """SELECT DISTINCT ?id ?item ?date ?precision ?calendar ?region ?place ?format ?ref ?statement WHERE {
 VALUES ?id { IDS }
 ?item wdt:P345 ?id .
 OPTIONAL {
   ?item p:P577 ?statement .
   ?statement psv:P577 ?time .
   FILTER NOT EXISTS { ?statement wikibase:rank wikibase:DeprecatedRank }
   ?time wikibase:timeValue ?date; wikibase:timePrecision ?precision; wikibase:timeCalendarModel ?calendar .
   OPTIONAL { ?statement pq:P291 ?region }
   OPTIONAL { ?statement pq:P4647 ?place }
   OPTIONAL { ?statement pq:P437 ?format }
   BIND(EXISTS { ?statement prov:wasDerivedFrom ?source } AS ?ref)
 }
}"""


def fetch(ids):
    if not all(re.fullmatch(r"tt[0-9]{7,10}", key) for key in ids):
        raise ValueError("Only public IMDb title identifiers are permitted.")
    query = QUERY.replace("IDS", " ".join(json.dumps(x) for x in ids))
    url = URL + "?" + urllib.parse.urlencode({"format": "json", "query": query})
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=85) as f:
        body = gzip.decompress(f.read()) if f.headers.get("Content-Encoding") == "gzip" else f.read()
    rows = []
    for row in json.loads(body)["results"]["bindings"]:
        data = {k: v["value"].rsplit("/", 1)[-1] for k, v in row.items()}
        if data["id"] not in ids or not re.fullmatch("Q[0-9]+", data["item"]):
            raise ValueError("Out-of-scope response")
        rows.append(data)
    return {"ids": ids, "retrieved": dt.datetime.now(dt.timezone.utc).isoformat(),
            "sha256": hashlib.sha256(body).hexdigest(), "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("movies", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--batch", type=int, default=240)
    parser.add_argument("--limit", type=int, help="Maximum batches to request in this run.")
    args = parser.parse_args()
    if not 1 <= args.batch <= 300:
        parser.error("--batch must be in 1..300")
    args.cache.mkdir(parents=True, exist_ok=True)
    with args.movies.open(encoding="utf-8-sig", newline="") as f:
        keys = sorted({row["imdb_id"] for row in csv.DictReader(f)},
                      key=lambda k: hashlib.sha256(k.encode()).digest())
    count = 0
    for start in range(0, len(keys), args.batch):
        ids = keys[start:start + args.batch]
        path = args.cache / (hashlib.sha256((QUERY + ",".join(ids)).encode()).hexdigest() + ".json")
        if path.exists() and json.loads(path.read_text("utf-8"))["ids"] == ids:
            continue
        if args.limit is not None and count >= args.limit:
            break
        for attempt in range(3):
            try:
                result = fetch(ids)
                break
            except (OSError, ValueError) as exc:
                status = getattr(exc, "code", None)
                print("Batch", start, "request failed:", str(exc)[:120], flush=True)
                if attempt == 2 or (status and status < 500 and status != 429):
                    raise
                delay = int(getattr(exc, "headers", {}).get("Retry-After", "0"))
                time.sleep(max(delay, 12 * (attempt + 1)))
        part = path.with_suffix(".partial")
        part.write_text(json.dumps(result, separators=(",", ":")), "utf-8")
        part.replace(path)
        print(start, len(ids), len(result["rows"]), result["retrieved"], flush=True)
        count += 1
        if start + args.batch < len(keys):
            time.sleep(1.5)


if __name__ == "__main__":
    main()
