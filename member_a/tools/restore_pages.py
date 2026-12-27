"""Attach corroborated former pending pages and retain their review provenance.

The v2 representative always wins. Previously excluded observations may add
a new fact but never displace an ID already used by a downstream warehouse.
"""
from collections import Counter, defaultdict
import csv
import gzip
import json
import shutil
import sqlite3

from release_base import require, rows, write_csv, write_json, json_data, digest, HP
from release_audit import DETAILED, publish_counts
from work_reviews import compressed, fingerprint


def recover(group, editions):
    path = group/'MoviesDW_HW1/review_layer/reviews.sqlite'
    db = sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1', uri=True)
    wanted = defaultdict(dict)
    try:
        for asin in sorted(editions):
            for n, part, line, sha, src, logical, stamp in db.execute(
                    "SELECT record_number,part_path,part_line,part_sha256,source_review_id,logical_review_id,review_time_utc "
                    "FROM review WHERE asin=? AND status='retained' ORDER BY record_number",(asin,)):
                wanted[part][line] = (n,asin,sha,src,logical,stamp)
    finally:
        db.close()
    for part, indexed in sorted(wanted.items()):
        path = group/'MoviesDW_Full'/part
        require(digest(path)==next(iter(indexed.values()))[2],part)
        i=int(path.name.split('.')[0].split('-')[-1])
        with gzip.open(path) as lines:
            for pos, raw in enumerate(lines,1):
                if pos not in indexed:
                    continue
                n,asin,sha,src,logical,stamp = indexed.pop(pos)
                r = json.loads(raw)
                require((r['record_number'],r['asin'])==(n,asin),n)
                edition=editions[asin]
                r.update(work_id=edition['work_id'],movie_id=edition['movie_id'],edition_id=edition['edition_id'],
                         source_review_id=src,logical_review_id=logical,review_time_utc=stamp,
                         helpfulness_ratio=r['helpful_votes']/r['total_votes'] if r['total_votes'] else None,
                         source_part=i,source_line=pos)
                yield r
                if not indexed:
                    break
        require(not indexed,'Incomplete review source '+part)


def merge(src, dest, match, group):
    confirmed={r['asin']:r for r in rows(match/'confirmed.csv')}
    ed={r['asin']:r for r in rows(match/'product_edition.csv')}
    pages={r['asin']:r for r in rows(match/'product_page.csv')}
    require(confirmed and confirmed.keys()==ed.keys()==pages.keys(), 'Missing confirmed page data')
    for asin,entry in confirmed.items():
        require(entry['work_id']==ed[asin]['work_id']==pages[asin]['work_id'],asin)
    shutil.copyfile(match/'confirmed.csv',dest/'rematch_evidence.csv')
    def audit():
        seen=set()
        with gzip.open(src/'product_audit.csv.gz','rt',encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                k=r['asin']
                if k in confirmed:
                    require(r['category']=='pending' and r['status']=='success' and k not in seen,k)
                    seen.add(k)
                    r.update(category='movie',work_id=ed[k]['work_id'],reason='title_director_runtime_cast')
                yield [r[k] for k in DETAILED[:-4]]+[int(r[k]) for k in DETAILED[-4:]]
        require(seen==confirmed.keys(),'Audit ASIN mismatch')
    publish_counts(dest,audit())
    obs=list(recover(group,ed))
    require(Counter(r['asin'] for r in obs)==Counter({k:int(e['dedup_reviews']) for k,e in confirmed.items()}),
            'Source review counts differ from rematch')
    affected={e['work_id'] for e in ed.values()}
    prior={}
    total=Counter()
    score=Counter()
    for path in sorted((src/'reviews').glob('part-*.jsonl.gz')):
        with gzip.open(path) as f:
            for raw in f:
                r=json.loads(raw)
                k=r['work_id']
                if k in affected:
                    prior[fingerprint(r)]=(r['record_number'],r['asin'])
                    total[k]+=1
                    score[k]+=r['score']
    new=[]
    by_edition=Counter()
    ed_score=Counter()
    stats=json_data(src/'review_checks.json')
    with compressed(dest/'review_lineage.csv.gz') as sink:
        with gzip.open(src/'review_lineage.csv.gz') as f:
            shutil.copyfileobj(f,sink)
        for r in obs:
            k=r['work_id']
            a=r['asin']
            key=fingerprint(r)
            if key not in prior:
                prior[key]=(r['record_number'],a)
                new.append(r)
                total[k]+=1
                score[k]+=r['score']
                by_edition[a]+=1
                ed_score[a]+=r['score']
            num, representative=prior[key]
            sink.write(f"{r['record_number']},{a},{k},{num},{representative}\r\n".encode('ascii'))
    if new:
        part='part-009.jsonl.gz'
        (dest/'reviews').mkdir(exist_ok=True)
        with compressed(dest/'reviews'/part) as stream:
            with gzip.open(src/'reviews'/part) as original:
                header=list(json.loads(original.readline()))
                original.seek(0)
                shutil.copyfileobj(original,stream)
            for r in new:
                record={k:r[k] for k in header}
                stream.write((json.dumps(record,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf8'))
        stats['by_part'][part]+=len(new)
    for a,e in ed.items():
        e['dedup_valid_count']=by_edition[a]
        e['dedup_avg_score']=round(ed_score[a]/by_edition[a],12) if by_edition[a] else ''
    def update(table, data):
        fields=next(rows(src/table)).keys()
        write_csv(dest/table,list(fields),data)
    update('product_edition.csv',[*rows(src/'product_edition.csv'),*ed.values()])
    update('product_page.csv',[*rows(src/'product_page.csv'),*pages.values()])
    mapped={r['movie_id']:r for r in rows(src/'work_mapping.csv')}
    for r in rows(match/'work_mapping.csv'):
        require(r['movie_id'] not in mapped,'Duplicate local movie')
        mapped[r['movie_id']]=r
    update('work_mapping.csv',mapped.values())
    clusters=Counter(r['work_id'] for r in mapped.values())
    products=Counter(e['work_id'] for e in ed.values())
    films=list(rows(dest/'movies.csv'))
    for m in films:
        k=m['work_id']
        if k in affected:
            m['product_count']=int(m['product_count'])+products[k]
            m['cluster_count']=clusters[k]
            m['review_count']=total[k]
            m['avg_score']=round(score[k]/total[k],6) if total[k] else ''
    update('movies.csv',films)
    candidates={r['asin']:r for r in rows(src/'harry_potter_evidence.csv')}
    for a,e in ed.items():
        k=e['work_id']
        if k not in HP:
            continue
        r=candidates.setdefault(a,dict(pages[a],title=e['title']))
        require(r['content_sha256']==pages[a]['content_sha256'],a)
        r.update(category='movie',movie_id=e['movie_id'],edition_id=e['edition_id'],work_id=k,
                 match_reason='title_director_runtime_cast',match_evidence=json.dumps(confirmed[a],ensure_ascii=False))
    update('harry_potter_evidence.csv',candidates.values())
    hp=list(rows(src/'harry_potter.csv'))
    for r in hp:
        k=r['work_id']
        for key in ['version_count','page_count','snapshot_refs','success_count']:
            r[key]=int(r[key])+products[k]
        r['verified_snapshots']=int(r['verified_snapshots'])+sum(int(p['snapshot_verified']) for p in pages.values() if p['work_id']==k)
        if k in affected:r['review_count']=total[k]
    update('harry_potter.csv',hp)
    stats.update(works_with_reviews=sum(int(m['review_count'])>0 for m in films),
                 products_with_reviews=stats['products_with_reviews']+len(by_edition),
                 potter_reviews=sum(int(r['review_count']) for r in hp),
                 source_rows=stats['source_rows']+len(obs),
                 removed_observations=stats['removed_observations']+len(obs)-len(new),
                 representative='retain v2 representative, then first new source part and line')
    for k in ['review_rows','unique_source_ids','unique_logical_ids']:
        stats[k]+=len(new)
    with gzip.open(dest/'review_lineage.csv.gz','rt',encoding='utf8',newline='') as f:
        stats['affected_works']=len({r['work_id'] for r in csv.DictReader(f) if r['asin']!=r['canonical_asin']})
    write_json(dest/'review_checks.json',stats)
    return dict(restored_products=len(ed),affected_movies=len(affected),recovered_observations=len(obs),
                additional_unique_reviews=len(new),additional_hp_pages=sum(products[w] for w in HP))
