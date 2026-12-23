"""Make a separate 14-ASIN integration fixture from real source rows. No official IDs for reviews/people."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import gzip
import json
import re

from source_check import FULL, WORK, ROOT, ITEMS, CODES, sha, table

OUT = ROOT/'work/demo'


def main():
    (OUT/'reviews').mkdir(parents=True, exist_ok=True)
    source = json.loads((FULL/'audit/review_source.json').read_bytes())['source_sha256']
    manifest = json.loads((ROOT.parent/'member_a/results/manifests/sample/manifest.json').read_bytes())
    products = {}
    with gzip.open(FULL/'products/success_products.jsonl.gz') as f:
        for line in f:
            if b'harry potter' in line.lower():
                r = json.loads(line)
                if 'harry potter' in r['title'].lower():
                    products[r['asin']] = r
    stats = {r['asin']: r for r in table('asin_counts.csv') if r['asin'] in products}
    works = {a:'imdb:tt'+tt for tt, _, codes in ITEMS for a in codes.split()}
    assert set(works) == CODES <= products.keys() and len(products) == 106
    sums, counts = Counter(), Counter()
    with gzip.open(OUT/'reviews/part-000.jsonl.gz','wt',encoding='utf8') as f:
        for part in sorted(WORK.glob('*.jsonl')):
            with part.open('rb') as src:
                for line in src:
                    r = json.loads(line)
                    a, n = r['asin'], r['record_number']
                    r.update(work_id=works[a], movie_id='local-'+a, edition_id='ed-'+a,
                             source_review_id=f'{source}:{n}', logical_review_id=f'demo-{n}',
                             review_time_utc=datetime.fromtimestamp(r['time_unix'],timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                             helpfulness_ratio=r['helpful_votes']/r['total_votes'] if r['total_votes'] else None)
                    counts[a] += 1
                    sums[a] += r['score']
                    f.write(json.dumps(r,ensure_ascii=False)+'\n')
    data = defaultdict(list)
    people, credits, genres = {}, set(), set()
    categories = {r['category']: Counter() for r in manifest['quality']['audit']}
    for a,p in products.items():
        w = works.get(a)
        rec = stats[a]
        cat = 'movie' if w else 'pending'
        nums = dict(raw_reviews=int(rec['review_count']), valid_reviews=int(rec['valid_count']),
                    dedup_reviews=int(rec['dedup_valid_count']), quarantine_reviews=int(rec['quarantine_count']))
        data['product_audit'].append(dict(asin=a, category=cat, work_id=w, reason='demo selection', **nums))
        categories[cat].update(product_count=1, **nums)
        if not w:
            continue
        assert counts[a] == nums['dedup_reviews']
        data['product_edition'].append(dict(asin=a,work_id=w,movie_id='local-'+a,edition_id='ed-'+a,
            title=p['title'],format=json.dumps(p['format']),dedup_valid_count=counts[a],
            dedup_avg_score=rec['dedup_avg_score'],url=p['final_url'],source_sha256=p['content_sha256']))
        page = {k:p[k] for k in ['asin','original_url','final_url','content_sha256','fetched_at']}
        page.update(work_id=w,source_line=p['state_line'],status='success',snapshot_verified=0)
        data['product_page'].append(page)
        data['harry_potter_evidence'].append(dict(page,category='movie',title=p['title'],edition_id='ed-'+a))
        for role in ('actor','director'):
            for field in p[role]:
                for name in field.split(', '):
                    if not name.strip():
                        continue
                    key = 'demo:'+name.strip().lower()
                    people[key] = name.strip()
                    credits.add((w,key,role))
        for g in ('Action','Adventure','Fantasy','Drama','Mystery','Romance','Family'):
            if re.search(r'\b'+g+r'\b', ','.join(p['genre'])):
                genres.add((w,g))
    for tt, year, codes in ITEMS:
        group = codes.split()
        w = 'imdb:tt'+tt
        title = re.split(r' \(| \[|: Special Edition', products[group[0]]['title'])[0]
        nr = sum(counts[a] for a in group)
        core = dict(work_id=w,title=title,release_year=year,review_count=nr)
        data['movies'].append(dict(core,imdb_id='tt'+tt,original_title=title,precision='year',product_count=len(group),
                                   avg_score=round(sum(sums[a] for a in group)/nr,6)))
        data['harry_potter'].append(dict(core,version_count=len(group),page_count=len(group),
                                        success_count=len(group),snapshot_refs=0,verified_snapshots=0))
    for k,v in sorted(people.items()):
        data['identity'].append(dict(identity_key=k,canonical_name=v,status='demo'))
    for w,k,r in sorted(credits):
        data['work_credit'].append(dict(work_id=w,identity_key=k,role=r,local_person_count=1))
    for w,g in sorted(genres):
        data['movie_genre'].append(dict(work_id=w,genre=g))
    for cat, c in categories.items():
        data['audit'].append({key:cat if key=='category' else c[key] for key in manifest['files']['audit.csv']['columns']})
    files = {}
    for name,rows in data.items():
        file = name+'.csv'+('.gz' if name=='product_audit' else '')
        cols = manifest['files'][file]['columns']
        with (gzip.open if file.endswith('gz') else open)(OUT/file,'wt',encoding='utf8',newline='') as f:
            writer = csv.DictWriter(f,fieldnames=cols)
            writer.writeheader()
            writer.writerows(rows)
        files[file] = dict(columns=cols, rows=len(rows), sha256=sha(OUT/file))
    reviews = 'reviews/part-000.jsonl.gz'
    files[reviews] = dict(rows=sum(counts.values()),sha256=sha(OUT/reviews))
    (OUT/'manifest.json').write_text(json.dumps(dict(dataset='demo',version='local-hp14',files=files),indent=2))
    print('Local only', len(works), sum(counts.values()),len(credits),len(genres))


if __name__ == '__main__':
    main()
