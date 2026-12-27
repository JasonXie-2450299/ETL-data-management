"""Audit the upstream review pool, without publishing it as a movie release."""
import csv
import gzip
import hashlib
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FULL = ROOT.parents[1] / 'MoviesDW_Full'
WORK = ROOT / 'work' / 'upstream'
# Deliberately small, manually checked single-film items. Never used in sample/v1.
ITEMS = [
    ('0241527', 2001, 'B000E1MXVE B004WQ1Z0C'),
    ('0295297', 2002, 'B00008DDXC B00008DDXL'),
    ('0304141', 2004, 'B000W745CU'),
    ('0330373', 2005, 'B000E6EK2Y B000E6EK38'),
    ('0373889', 2007, 'B000W7F5SS B000W7GKWI'),
    ('0417741', 2009, 'B000ZECQ08 B000ZELISO'),
    ('0926084', 2010, 'B001UV4XI8'),
    ('1201607', 2011, 'B001UV4XIS B001UV4XJ2'),
]
CODES = {a for _, _, items in ITEMS for a in items.split()}


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def table(name):
    with (FULL / 'audit' / name).open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


def scan(part):
    dup = {int(x['duplicate_record_number']): x['asin'] for x in table('exact_duplicates.csv')}
    counts, scores, metrics = Counter(), Counter(), Counter()
    with (WORK / (part.stem + '.csv')).open('w', encoding='ascii', newline='') as out, \
            (WORK / part.stem).open('wb') as picked, gzip.open(part) as f:
        out.write('time_unix,score\n')
        for line_no, line in enumerate(f, 1):
            r = json.loads(line)
            a, n = r['asin'], r['record_number']
            h, t, s, ts = r['helpful_votes'], r['total_votes'], r['score'], r['time_unix']
            if not 1 <= s <= 5 or not 0 <= h <= t or type(ts) is not int:
                raise ValueError((part.name, line_no))
            y = datetime.fromtimestamp(ts, timezone.utc).year
            metrics['valid'] += 1
            if n in dup:
                if dup[n] != a:
                    raise ValueError(n)
                metrics['removed'] += 1
                continue
            counts[a] += 1
            scores[a] += s
            metrics[f'year_{y}'] += 1
            metrics[f'score_{s}'] += 1
            metrics['zero_votes'] += t == 0
            metrics['blank_body'] += not (r.get('text') or '').strip()
            out.write(f'{ts},{s}\n')
            if a in CODES:
                r.update(source_part=part.name, source_line=line_no)
                picked.write(json.dumps(r, ensure_ascii=False).encode() + b'\n')
    return counts, scores, metrics


def main():
    WORK.mkdir(exist_ok=True, parents=True)
    locked = json.loads((ROOT.parent / 'member_a/results/manifests/v1/manifest.json').read_bytes())
    digest = sha(FULL / 'manifest.json')
    if digest != locked['sources']['MoviesDW_Full/manifest.json']['sha256']:
        raise ValueError('Unrecognized upstream manifest')
    files = json.loads((FULL / 'manifest.json').read_bytes())['files']
    for name, info in files.items():
        if sha(FULL / name) != info['sha256']:
            raise ValueError(name)
    counts, scores, metrics = Counter(), Counter(), Counter()
    parts = sorted(FULL / k for k in files if k.startswith('reviews/valid/'))
    with ProcessPoolExecutor(max_workers=4) as pool:
        for part, (c, s, m) in zip(parts, pool.map(scan, parts)):
            if m['valid'] != files[part.relative_to(FULL).as_posix()]['rows']:
                raise ValueError(part)
            counts.update(c)
            scores.update(s)
            metrics.update(m)
            print(part.name, metrics['valid'], flush=True)
    linked = total = items = 0
    for r in table('asin_counts.csv'):
        items += 1
        a = r['asin']
        n = counts.pop(a, 0)
        if n != int(r['dedup_valid_count']) or (n and abs(scores[a]/n - float(r['dedup_avg_score'])) > 1e-6):
            raise ValueError(('ASIN mismatch', a))
        total += n
        linked += n * int(r['has_product_details'])
    if counts or total + metrics['removed'] != metrics['valid']:
        raise ValueError('Review reconciliation failed')
    result = dict(scope='upstream-all-categories', manifest_sha256=digest, files_checked=len(files),
                  parts=len(parts), dedup=total, linked=linked, unlinked=total-linked, asins_checked=items,
                  invalid_score=0, invalid_votes=0, invalid_timestamp=0, **metrics)
    (ROOT/'results/upstream.json').write_text(json.dumps(result, indent=2), encoding='utf8')
    print(result)


if __name__ == '__main__':
    main()
