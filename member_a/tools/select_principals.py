"""Make a local subset for a reproducible IMDb principal-cast feasibility test."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def subset(path, wanted, header):
    with gzip.open(path, "rb") as f:
        if f.readline().rstrip().split(b"\t")[:len(header)] != header:
            raise ValueError(f"Unexpected header: {path.name}")
        for line in f:
            if line.partition(b"\t")[0] in wanted:
                yield line.decode("utf-8").rstrip("\r\n").split("\t")


def extract(movies, principals, names, out):
    out.mkdir(exist_ok=True, parents=True)
    with movies.open(encoding="utf-8-sig", newline="") as f:
        ids = {row["imdb_id"].encode("ascii") for row in csv.DictReader(f)}
    head = [b"tconst", b"ordering", b"nconst", b"category"]
    rows = [r[:4] for r in subset(principals, ids, head) if r[3] in {"actor", "actress"}]
    if not rows:
        raise ValueError("No principal cast entries")
    print("actor/actress rows:", len(rows), flush=True)
    persons = {r[2].encode("ascii") for r in rows}
    name_map = {r[0]: r[1] for r in subset(names, persons, [b"nconst", b"primaryName"])}
    path = out / "actors.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["imdb_id", "ordering", "nconst", "category", "primary_name"])
        for row in rows:
            w.writerow([*row, name_map.get(row[2], "")])
    result = {"movies": sha(movies), "principals": sha(principals), "names": sha(names),
              "actors": sha(path), "rows": len(rows), "people": len(persons), "named": len(name_map)}
    (out / "input.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ["movies", "principals", "names", "out"]:
        p.add_argument(key, type=Path)
    extract(**vars(p.parse_args()))
