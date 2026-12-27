"""Extract date_published from a fixed IMDb extensive snapshot by exact title ID.

The repository contains localized titles. The date is evidence of publication
with unspecified territory, not a guarantee of US release or world premiere.
"""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re

URL = "https://raw.githubusercontent.com/wesleybeckner/technology_explorers/main/assets/imdb_movies.csv"
SNAPSHOT = "66032d99cae8414dd8695bc5265a46cfa18e1ff092d130f243d93179dee07db4"
FIELDS = "work_id imdb_id release_year release_date source_record flag".split()


def sha(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def classify(year, day):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        return "no_day"
    try:
        when = date.fromisoformat(day)
    except ValueError:
        return "invalid"
    if when.year != int(year):
        return "cross_year"
    if when.month == 1 and when.day == 1:
        return "jan1"
    return "same_year"


def extract(movies, source, out):
    if sha(source) != SNAPSHOT:
        raise ValueError("IMDb extensive snapshot differs. Use the pinned source.")
    with movies.open("r", newline="", encoding="utf-8-sig") as fp:
        wanted = {}
        for row in csv.DictReader(fp):
            key = row["imdb_id"]
            if key in wanted or "imdb:" + key != row["work_id"]:
                raise ValueError("Duplicate or inconsistent IMDb ID")
            wanted[key] = row["work_id"], row["release_year"]
    matches = defaultdict(list)
    with source.open("r", newline="", encoding="utf-8-sig") as fp:
        for n, values in enumerate(csv.DictReader(fp), 1):
            key = values["imdb_title_id"]
            if key in wanted:
                matches[key].append((values["date_published"].strip(), n))
    flags = Counter()
    out.mkdir(parents=True, exist_ok=True)
    dest = out / "imdb_dates.csv"
    with dest.open("w", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        for key in sorted(wanted):
            work, year = wanted[key]
            hits = matches.get(key)
            if not hits:
                flags["unmatched"] += 1
                continue
            for day, record in hits:
                flag = "multiple" if len(hits) > 1 else classify(year, day)
                writer.writerow([work, key, year, day, record, flag])
            flags[flag] += 1
    report = dict(source_url=URL, source_sha256=SNAPSHOT, source_records=n,
                  source_field="date_published", source_record="1-based CSV data record, excluding header",
                  movies_sha256=sha(movies), works=len(wanted), matched_works=len(matches),
                  matched_rows=sum(map(len, matches.values())), flags=dict(sorted(flags.items())),
                  output_sha256=sha(dest))
    (out / "imdb_dates.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8", newline="\n")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("movies", "source", "out"):
        p.add_argument(k, type=Path)
    print(json.dumps(extract(**vars(p.parse_args())), indent=2))
