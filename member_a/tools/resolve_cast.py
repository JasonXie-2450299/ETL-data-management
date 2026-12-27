"""Project source actor credits onto IMDb people, preserving the v1 evidence.

Only (IMDb title, actor/actress, source credit name) may propose a person.
Each local person must have a single, consistent candidate on every title.
An unresolved person is never linked by name across films. Billing order has
no role in the decision. The original role (including director) is preserved.
"""
from collections import Counter, defaultdict
import csv
import hashlib
import re
import unicodedata
from pathlib import Path


def _rows(file):
    with file.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def _keyed(file, key):
    index = {}
    for row in _rows(file):
        value = row[key]
        if not value or value in index:
            raise ValueError(f"Empty or repeated {key} in {file.name}")
        index[value] = row
    return index


def _save(path, fields, rows):
    tmp = path.with_suffix(".csv.pending")
    with tmp.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields.split())
        writer.writerows(rows)
    tmp.replace(path)


def _norm(name):
    # No diacritic stripping, fuzzy comparison, initials or nickname guesses.
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def _principal_cast(actors, works):
    by_title = defaultdict(set)
    labels = {}
    for row in _rows(actors):
        w = "imdb:" + row["imdb_id"]
        if w not in works or row["category"] not in ("actor", "actress"):
            continue
        name, key = row["primary_name"].strip(), "imdb:" + row["nconst"]
        if name in ("", "\\N"):
            continue
        if not re.fullmatch(r"imdb:nm[0-9]{7,10}", key):
            raise ValueError("Invalid IMDb person number")
        if labels.setdefault(key, name) != name:
            raise ValueError(f"Conflicting primary names for {key}")
        by_title[w, _norm(name)].add(key)
    if not labels:
        raise ValueError("No usable IMDb principal cast for this release")
    return by_title, labels


def _evidence(src, actor_pairs):
    # Re-use the ETL's parsed aliases, e.g. "Surname, First" -> "First Surname".
    aliases = {}
    for r in _rows(src / "person_alias.csv"):
        ref = (r["work_id"], r["person_id"], r["asin"], r["mention_id"])
        name = _norm(r["normalized_name"])
        if aliases.setdefault(ref, name) != name:
            raise ValueError("Conflicting spelling for a single mention")
    names, products = defaultdict(set), defaultdict(set)
    for r in _rows(src / "credit_evidence.csv"):
        if r["role"] != "actor":
            continue
        w, p, asin = r["work_id"], r["person_id"], r["asin"]
        if (w, p) not in actor_pairs:
            raise ValueError("Actor mention without a corresponding local credit")
        name = aliases.get((w, p, asin, r["mention_id"]))
        if not name or not asin:
            raise ValueError("Actor mention missing its alias or product")
        names[w, p].add(name)
        products[w, p].add(asin)
    if actor_pairs != names.keys():
        raise ValueError("Missing actor evidence")
    return names, products


def resolve(src: Path, actors: Path, dest: Path) -> dict:
    """Read an unmodified v1 directory and select_principals.py CSV; write to a new staging area."""
    src, actors, dest = Path(src), Path(actors), Path(dest)
    if dest.resolve().is_relative_to(src.resolve()):
        raise ValueError("Write the new release outside the source release")
    before = _keyed(src / "identity.csv", "identity_key")
    source = _keyed(src / "identity_map.csv", "person_id")
    people = _keyed(src / "person.csv", "person_id")
    if people.keys() != source.keys() or {r["identity_key"] for r in source.values()} != before.keys():
        raise ValueError("Invalid source identity mapping")

    local, titles, directors = set(), defaultdict(set), set()
    for r in _rows(src / "movie_person.csv"):
        w, p, role = r["work_id"], r["person_id"], r["role"]
        triple = (w, p, role)
        if p not in source or role not in ("actor", "director") or triple in local:
            raise ValueError(f"Invalid local credit {triple}")
        local.add(triple)
        if role == "actor":
            titles[p].add(w)
        else:
            directors.add(p)

    def project(keys):
        return Counter((w, keys[p], role) for w, p, role in local)

    old = {p: r["identity_key"] for p, r in source.items()}
    baseline = project(old)
    for r in _rows(src / "work_credit.csv"):
        triple = (r["work_id"], r["identity_key"], r["role"])
        if baseline.pop(triple, None) != int(r["local_person_count"]):
            raise ValueError("Inconsistent v1 credit projection")
    if baseline:
        raise ValueError("Missing v1 credits")

    actor_pairs = {(w, p) for p, films in titles.items() for w in films}
    names, products = _evidence(src, actor_pairs)
    cast, labels = _principal_cast(actors, {w for w, _ in actor_pairs})
    candidates, owners = {}, defaultdict(set)
    for (w, p), spellings in names.items():
        ids = set().union(*(cast.get((w, n), set()) for n in spellings))
        candidates[w, p] = ids
        for key in ids:
            for asin in products[w, p]:
                owners[w, asin, key].add(p)

    def decision(p):
        prior = old[p]
        groups = [candidates[w, p] for w in titles[p]]
        if any(len(g) > 1 for g in groups):
            return prior, "ambiguous_in_film"
        ids = set().union(*groups)
        if len(ids) > 1:
            return prior, "conflicting_films"
        if not ids or not all(groups):
            return prior, "partial_evidence" if ids else "no_match"
        key = next(iter(ids))
        if people[p]["link_status"] == "external_id_conflict":
            return prior, "conflicting_directors"
        if prior.startswith("imdb:"):
            return prior, "existing_id_confirmed" if prior == key else "existing_id_conflict"
        if p in directors or people[p]["external_director_id"]:
            # Do not assign an actor-only match to unsupported director credits.
            return prior, "unresolved_director"
        if prior != p or (key in before and _norm(before[key]["canonical_name"]) != _norm(labels[key])):
            return prior, "existing_id_conflict"
        # Duplicate clusters for different editions may collapse. Two different
        # people credited on the very same edition require separate review.
        if any(len(owners[w, a, key]) > 1 for w in titles[p] for a in products[w, p]):
            return prior, "same_product_collision"
        return key, "title_role_name_unique"

    resolved = old.copy()
    reasons = {}
    for p in titles:
        resolved[p], reasons[p] = decision(p)
    projected = project(resolved)
    identity = set(resolved.values())
    dest.mkdir(parents=True, exist_ok=True)

    def person(key):
        if key in before:
            return key, before[key]["canonical_name"], before[key]["status"]
        return key, labels[key], "imdb_cast"

    # The projected rows already contain one entry per distinct identity and
    # role. Count unresolved names for audit only, never as evidence to merge.
    name_counts = Counter((w, _norm(person(k)[1])) for w, k, role in projected if role == "actor")
    remaining = [(w, n) for (w, n), count in name_counts.items() if count > 1]

    _save(dest / "identity.csv", "identity_key canonical_name status",
          (person(key) for key in sorted(identity)))
    _save(dest / "identity_map.csv", "person_id identity_key rule",
          ((p, resolved[p], reasons[p] if old[p] != resolved[p] else source[p]["rule"])
           for p in sorted(resolved)))
    _save(dest / "work_credit.csv", "work_id identity_key role local_person_count",
          ((*triple, n) for triple, n in sorted(projected.items())))
    _save(dest / "identity_resolution.csv",
          "work_id person_id original_identity_key identity_key decision candidates source_asins",
          ((w, p, old[p], resolved[p], reasons[p], "|".join(sorted(candidates[w, p])),
            "|".join(sorted(products[w, p]))) for w, p in sorted(actor_pairs)))
    with actors.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "rule": "title-role-name-v2",
        "actors_sha256": digest,
        "local_actor_people": len(titles),
        "decisions": dict(sorted(Counter(reasons.values()).items())),
        "identity_keys_before": len(before),
        "identity_keys_after": len(identity),
        "work_credits_after": len(projected),
        "actor_links_after": sum(role == "actor" for _, _, role in projected),
        "actors_rekeyed": sum(old[p] != resolved[p] for p in titles),
        "remaining_same_name": {"works": len({w for w, _ in remaining}), "groups": len(remaining)},
    }
