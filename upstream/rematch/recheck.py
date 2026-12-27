"""Offline second pass over pending ASINs. Original releases and databases stay read-only."""
import argparse, csv, gzip, hashlib, json, re, sqlite3, unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path

BAD = re.compile(r"\b(?:tv|television|series|season|episodes?|collection|anthology|trilogy|double feature|triple feature|box(?:ed)? set|combo pack|film set|movie pack|volume|vol|making of|behind the scenes|compilation|soundtrack|video game|concert|workout|karaoke|tutorial|interviews?|trailers?)\b", re.I)
RULE="title_director_cast_runtime_v1"
REASONS={"missing_no_supported_film_candidate","pending_no_supported_film_candidate","insufficient_subject_evidence"}


def norm(text):
    s = unicodedata.normalize("NFKD", text or "").casefold()
    s = "".join(c for c in s if not unicodedata.combining(c) and c not in "'’")
    return " ".join(re.findall(r"[^\W_]+", s))


def titlekey(text):
    return " ".join(w for w in norm(text).split() if w not in {"a","an","the","and"})


def connect(path):
    if not path.is_file() or any(Path(str(path)+s).exists() for s in ("-wal","-journal")):
        raise ValueError("Need an inactive database: "+path.name)
    db=sqlite3.connect(path.resolve().as_uri()+"?mode=ro&immutable=1",uri=True)
    db.row_factory=sqlite3.Row
    db.execute("pragma query_only=on")
    return db


def sha(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp,"sha256").hexdigest()


def read(path):
    with (gzip.open if path.suffix==".gz" else open)(path,"rt",encoding="utf-8-sig",newline="") as f:
        yield from csv.DictReader(f)


def save(path,fields,items):
    with path.open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore",lineterminator="\n")
        writer.writeheader()
        writer.writerows(items)


def names(raw):
    return {norm(n) for n in json.loads(raw or "[]")}-{""}


def judge(product,facts,first_year):
    if BAD.search(product["title"] or "") or BAD.search(product["clean_title"] or ""):
        return "non_single_title"
    years=set(map(int,json.loads(product["title_year_hints"] or "[]")))
    if years and years!={facts["year"]}:
        return "title_year_conflict"
    if first_year and facts["year"]>first_year+1:
        return "predates_movie"
    directors=names(product["director_keys"])
    if not directors or not directors<=facts["directors"]:
        return "director_conflict_or_missing"
    duration=product["runtime_minutes"]
    if not duration or not facts["runtime"] or abs(duration-facts["runtime"])>2:
        return "runtime_conflict_or_missing"
    common=names(product["actor_keys"]) & facts["actors"].keys()
    if len(common)<2 and not (len(common)==1 and years and duration==facts["runtime"]):
        return "insufficient_cast"
    return "confirmed"


def references(v2,actors,warehouse):
    meta=json.loads((v2/"manifest.json").read_bytes())
    if meta["dataset"]!="v2" or sha(actors)!=meta["imdb_cast_inputs"]["actors"]:
        raise ValueError("Need v2 and the matching principal cast extract")
    for k in ("movies.csv","product_audit.csv.gz","work_mapping.csv","product_edition.csv"):
        if sha(v2/k)!=meta["files"][k]["sha256"]:
            raise ValueError("Unverified input "+k)
    works={r["work_id"]:r for r in read(v2/"movies.csv")}
    bound={r["movie_id"]:r["work_id"] for r in read(v2/"work_mapping.csv")}
    editions={r["asin"]:r["work_id"] for r in read(v2/"product_edition.csv")}
    index=defaultdict(set)
    candidates={}
    cast=defaultdict(lambda:defaultdict(set))
    for row in warehouse.execute("""SELECT t.movie_id,t.imdb_id,t.start_year,t.runtime,t.raw_title,
            t.original_title,t.source_row,m.source_asin,m.title FROM title_candidate t
            JOIN movie m ON t.movie_id=m.movie_id AND t.imdb_id=m.imdb_id
            WHERE t.status='selected' AND t.imdb_type='movie' ORDER BY t.movie_id"""):
        work="imdb:"+row["imdb_id"]
        if bound.get(row["movie_id"])!=work or editions.get(row["source_asin"])!=work:
            continue
        fact=candidates.setdefault(work,dict(year=int(works[work]["release_year"]),runtime=row["runtime"],
             anchor=row["movie_id"],page=row["source_asin"],title=works[work]["title"],
             directors=set(),source_row=row["source_row"]))
        if fact["year"]!=row["start_year"] or fact["runtime"]!=row["runtime"]:
            raise ValueError("Inconsistent title evidence for "+work)
        for title in (row["title"],row["original_title"],row["raw_title"],works[work]["title"]):
            if titlekey(title):
                index[titlekey(title)].add(work)
    if candidates.keys()!=works.keys():
        raise ValueError("Target catalog differs from v2")
    for row in warehouse.execute("SELECT * FROM director_evidence"):
        work="imdb:"+row["imdb_id"]
        if bound.get(row["movie_id"])==work:
            candidates[work]["directors"].add(norm(row["name"]))
    for r in read(actors):
        key="imdb:"+r["imdb_id"]
        if r["category"] in {"actor","actress"} and key in works and r["primary_name"]:
            cast[key][norm(r["primary_name"])].add(r["nconst"])
    for k,f in candidates.items():
        f["actors"]={n:next(iter(v)) for n,v in cast[k].items() if len(v)==1}
    return index,candidates,editions


def run(hw1,v2,actors,out):
    out.mkdir(exist_ok=True,parents=True)
    with closing(connect(hw1/"integration/warehouse.sqlite")) as c, \
            closing(connect(hw1/"film_layer/films.sqlite")) as f, \
            closing(connect(hw1/"review_layer/reviews.sqlite")) as r:
        index,facts,existing=references(v2,actors,c)
        pending={x["asin"]:x for x in read(v2/"product_audit.csv.gz") if x["category"]=="pending"}
        results,editions,maps,counts={},[],{},Counter()
        if pending.keys() & existing.keys():
            raise ValueError("Overlapping released and unresolved products")
        for p in f.execute("""SELECT * FROM product WHERE category='movie' OR
                     (category='pending' AND reason='insufficient_subject_evidence') ORDER BY asin"""):
            a=p["asin"]
            audit=pending.get(a)
            if not audit or audit["reason"] not in REASONS:
                continue
            if p["status"]!="success" or p["collection_reason"]!="primary_asin_and_product_title_verified":
                counts["unverified_page"]+=1
                continue
            possible=index.get(titlekey(p["clean_title"]),set())
            if len(possible)!=1:
                counts["no_unique_work"]+=1
                continue
            work,=possible
            target=facts[work]
            old=audit["local_movie_id"]
            if old:
                prior=c.execute("SELECT * FROM mapping WHERE asin=?",(a,)).fetchone()
                if not prior or prior["relation_type"]!="single" or prior["movie_id"]!=old:
                    counts["not_single"]+=1
                    continue
                if c.execute("""SELECT 1 FROM title_candidate WHERE movie_id=? AND
                             reason NOT IN ('no_exact_director_for_title','unknown_start_year') LIMIT 1""",(old,)).fetchone():
                    counts["prior_conflict"]+=1
                    continue
            page=c.execute("SELECT * FROM page WHERE asin=?",(a,)).fetchone()
            if not page or (page["source_row"],page["record_sha256"],page["status"],page["edition_id"])!=(
                p["source_line"],p["source_sha256"],"success",p["edition_id"]):
                raise ValueError("Inconsistent ASIN "+a)
            first=r.execute("SELECT min(review_time_unix) FROM review_base WHERE asin=? AND quarantined=0",(a,)).fetchone()[0]
            year=datetime.fromtimestamp(first,timezone.utc).year if first is not None else None
            decision=judge(p,target,year)
            counts[decision]+=1
            if decision!="confirmed":
                continue
            common=sorted(names(p["actor_keys"]) & target["actors"].keys())
            results[a]=dict(asin=a,work_id=work,local_movie_id=old,anchor_movie_id=target["anchor"],
                edition_id=p["edition_id"],title=p["clean_title"],target_title=target["title"],
                release_year=target["year"],title_year_hints=p["title_year_hints"] or "",first_review_year=year,
                runtime_minutes=p["runtime_minutes"],imdb_minutes=target["runtime"],
                director_names="|".join(sorted(names(p["director_keys"]))),actor_names="|".join(common),
                actor_nconst="|".join(target["actors"][n] for n in common),anchor_asin=target["page"],
                old_reason=audit["reason"],dedup_reviews=audit["dedup_reviews"],source_line=p["source_line"],
                source_sha256=p["source_sha256"],source_url=p["url"],imdb_title_row=target["source_row"],rule=RULE)
            editions.append(dict(p,work_id=work,movie_id=old or target["anchor"],dedup_valid_count=0,dedup_avg_score=""))
            if old:
                prior=c.execute("SELECT * FROM movie WHERE movie_id=?",(old,)).fetchone()
                if old in maps and maps[old]["work_id"]!=work:
                    raise ValueError("Ambiguous local cluster "+old)
                maps[old]=dict(prior,work_id=work,imdb_id=work.split(":")[1],match_reason=RULE,release_status="verified")
    if not results:
        raise ValueError("No supported matches")
    save(out/"confirmed.csv",list(next(iter(results.values()))),results.values())
    print("supported",len(results),counts,flush=True)
    pages={}
    byline={x["source_line"]:x for x in results.values()}
    with gzip.open(hw1.parent/"MoviesDW_Full/products/products_with_candidates.jsonl.gz") as stream:
        for n,raw in enumerate(stream,1):
            if n not in byline:
                continue
            row=byline[n]
            page=json.loads(raw)
            if (page["asin"],page["content_sha256"],page["status"],page["http_status"],page["final_url"])!=(
                row["asin"],row["source_sha256"],"success",200,row["source_url"]) or not page["source_snapshot"]:
                raise ValueError("Inconsistent page "+row["asin"])
            pages[row["asin"]]=dict(page,work_id=row["work_id"],source_line=n,snapshot_verified=0)
    if results.keys()!=pages.keys():
        raise ValueError("Lost page")
    for name,items in (("work_mapping",maps.values()),("product_edition",editions),("product_page",pages.values())):
        save(out/(name+".csv"),list(next(read(v2/(name+".csv")))),items)
    summary=dict(version=RULE,input_manifest_sha256=sha(v2/"manifest.json"),actor_sha256=sha(actors),
        pending=len(pending),examined=sum(counts.values()),skipped=len(pending)-sum(counts.values()),
        decisions=dict(sorted(counts.items())),works=len({x["work_id"] for x in results.values()}),
        source_review_count=sum(int(x["dedup_reviews"]) for x in results.values()),
        reasons=dict(Counter(x["old_reason"] for x in results.values())),output_sha256=sha(out/"confirmed.csv"))
    (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf8",newline="\n")
    return summary


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("hw1","v2","actors","out"):
        parser.add_argument(name,type=Path)
    print(json.dumps(run(**vars(parser.parse_args())),indent=2))
