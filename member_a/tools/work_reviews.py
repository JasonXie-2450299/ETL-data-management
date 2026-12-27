"""Keep one unmodified observation per exact work review, plus all source pointers."""
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
import csv
import gzip
import hashlib
import io
import json

from release_base import HP, require, rows, write_csv, write_json

FIELDS = ('work_id', 'user_id', 'profile_name', 'helpfulness', 'score',
          'time_unix', 'summary', 'text')


def fingerprint(row):
    payload = json.dumps([row[k] for k in FIELDS], ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).digest()


@contextmanager
def compressed(path):
    with path.open('xb') as raw:
        with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0, compresslevel=3) as stream:
            yield stream


def aggregate(src, dest, table, key, counts, totals, count_field, avg_field=None):
    data = list(rows(src / table))
    for item in data:
        n = counts[item[key]]
        item[count_field] = n
        if avg_field:
            places = 6 if key == 'work_id' else 12
            item[avg_field] = round(totals[item[key]] / n, places) if n else ''
    write_csv(dest / table, list(data[0]), data)


def rebuild(src: Path, dest: Path, manifest):
    (dest / 'reviews').mkdir(parents=True)
    canonical = {}
    by_work, by_asin, scores, products = (Counter() for _ in range(4))
    removed, parts = Counter(), Counter()
    editions = {r['asin']: (r['work_id'], r['edition_id']) for r in rows(src / 'product_edition.csv')}
    with compressed(dest / 'review_lineage.csv.gz') as buf, io.TextIOWrapper(buf, encoding='utf8', newline='') as stream:
        lineage = csv.writer(stream)
        lineage.writerow(['record_number','asin','work_id','canonical_record_number','canonical_asin'])
        for rel in sorted(k for k in manifest['files'] if k.endswith('.jsonl.gz')):
            part = Path(rel).name
            n = 0
            parts[part] = 0
            with gzip.open(src / rel) as reader, compressed(dest / rel) as writer:
                for raw in reader:
                    n += 1
                    obj = json.loads(raw)
                    work, asin, record = obj['work_id'], obj['asin'], obj['record_number']
                    require(editions[asin] == (work, obj['edition_id']), record)
                    token = fingerprint(obj)
                    first = canonical.get(token)
                    if first is None:
                        canonical[token] = first = (record, asin)
                        writer.write(raw)
                        parts[part] += 1
                        by_work[work] += 1
                        by_asin[asin] += 1
                        scores[work] += float(obj['score'])
                        products[asin] += float(obj['score'])
                    else:
                        require(first[1] != asin, 'unexpected duplicate inside one ASIN')
                        removed[work] += 1
                    lineage.writerow((record, asin, work, *first))
            require(n == manifest['files'][rel]['rows'], rel)
            print(part, n, '->', parts[part], flush=True)
    aggregate(src,dest,'movies.csv','work_id',by_work,scores,'review_count','avg_score')
    aggregate(src,dest,'harry_potter.csv','work_id',by_work,scores,'review_count')
    aggregate(src,dest,'product_edition.csv','asin',by_asin,products,'dedup_valid_count','dedup_avg_score')
    n = len(canonical)
    require(n == sum(by_work.values()) == sum(by_asin.values()) == sum(parts.values()), 'count mismatch')
    checks = dict(manifest['quality']['reviews'])
    require(checks['review_rows'] == n + sum(removed.values()), 'missing source records')
    checks.update(source_rows=checks['review_rows'], review_rows=n, unique_source_ids=n, unique_logical_ids=n,
                  by_part=parts, works_with_reviews=len(by_work), products_with_reviews=len(by_asin),
                  removed_observations=sum(removed.values()), affected_works=len(removed),
                  potter_reviews=sum(by_work[k] for k in HP), grain=list(FIELDS),
                  representative='first by source shard name and line number')
    write_json(dest / 'review_checks.json', checks)
    return checks
