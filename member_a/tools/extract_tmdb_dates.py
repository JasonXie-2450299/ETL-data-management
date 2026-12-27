"""Extract day-level TMDB release evidence from the pinned public CSV. Offline, Python 3.11+.

Download CSV from https://huggingface.co/datasets/ada-datadruids/full_tmdb_movies_dataset/blob/main/TMDB_movie_dataset_v11.csv
The field is a database release date with unspecified region and release type.
It is not proof of a worldwide premiere or of a theatrical release in the US.
"""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re

URL = "https://huggingface.co/datasets/ada-datadruids/full_tmdb_movies_dataset/resolve/13ba9f3a87c60eaa07b235e1cfd2e16cc1c9105c/TMDB_movie_dataset_v11.csv"
SNAPSHOT = "a9c84f718dd5c02bc2e971656ee706f28aa0257b78d552a50cc9e91fdca1ef46"
FIELDS = "work_id imdb_id release_year tmdb_id release_date status source_record flag".split()


def sha(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def classify(yyyy, day, status):
    if status != "Released":
        return "not_released"
    if not day:
        return "missing"
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        return "invalid"
    try:
        when = date.fromisoformat(day)
    except ValueError:
        return "invalid"
    if when.year != int(yyyy):
        return "cross_year"
    if when.month == 1 and when.day == 1:
        return "jan1"
    return "same_year"


def extract(movies, source, out):
    if sha(source) != SNAPSHOT:
        raise ValueError("TMDB snapshot SHA-256 differs. Use the pinned source.")
    with movies.open("r", newline="", encoding="utf-8-sig") as fp:
        wanted = {}
        for row in csv.DictReader(fp):
            imdb = row["imdb_id"]
            if imdb in wanted or "imdb:" + imdb != row["work_id"]:
                raise ValueError("Duplicate or inconsistent IMDb ID")
            wanted[imdb] = row["work_id"], row["release_year"]
    matches = defaultdict(list)
    with source.open("r", newline="", encoding="utf-8-sig") as fp:
        rows = csv.reader(fp)
        names = next(rows)
        key, movie_id, release, status = [names.index(k) for k in ("imdb_id", "id", "release_date", "status")]
        for n, values in enumerate(rows, 1):
            if len(values) != len(names):
                raise ValueError(f"Invalid source CSV record {n}")
            imdb = values[key].strip()
            if imdb in wanted:
                matches[imdb].append((values[movie_id], values[release].strip(), values[status], n))
    flags = Counter()
    out.mkdir(parents=True, exist_ok=True)
    dest = out / "tmdb_dates.csv"
    with dest.open("w", encoding="utf-8", newline="") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(FIELDS)
        for imdb in sorted(wanted):
            work, yyyy = wanted[imdb]
            hits = matches.get(imdb)
            if not hits:
                flags["unmatched"] += 1
                continue
            for key, day, status, record in hits:
                flag = "multiple" if len(hits) > 1 else classify(yyyy, day, status)
                writer.writerow([work, imdb, yyyy, key, day, status, record, flag])
            flags[flag] += 1
    report = dict(source_url=URL, source_sha256=SNAPSHOT, source_records=n,
                  source_record="1-based CSV data record, excluding header and counting embedded newlines within fields once",
                  movies_sha256=sha(movies), works=len(wanted), matched_works=len(matches),
                  matched_rows=sum(map(len, matches.values())), flags=dict(sorted(flags.items())),
                  output_sha256=sha(dest))
    (out / "tmdb_dates.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8", newline="\n")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("movies", "source", "out"):
        p.add_argument(k, type=Path)
    print(json.dumps(extract(**vars(p.parse_args())), indent=2))
