"""Verify every v2 source link without re-running the publisher or writing review text."""
import argparse
import csv
import gzip
import hashlib
from itertools import zip_longest
import json
from pathlib import Path

from release import verify
from release_base import HOME, json_data, require


def records(root):
    for part in sorted((root / 'reviews').glob('part-*.jsonl.gz')):
        with gzip.open(part) as stream:
            for raw in stream:
                yield json.loads(raw)


def signature(r):
    # Independent encoding, preserving field boundaries, punctuation and whitespace.
    values = (r['work_id'], r['user_id'], r['profile_name'], r['helpfulness'],
              r['score'], r['time_unix'], r['summary'], r['text'])
    return hashlib.sha256(repr(values).encode()).digest()


def check(src, dest):
    receipts = json_data(HOME.parent / 'deliverables/release_verification.json')['packages']
    manifests = {}
    for key, base in [('v1',src), ('v2',dest)]:
        receipt, = [r for r in receipts if r['edition']==key]
        manifests[key] = verify(base, edition=key, manifest_sha256=receipt['manifest_sha256'])
    stats = manifests['v2']['quality']['reviews']
    expected = {}
    kept = records(dest)
    n = 0
    with gzip.open(dest/'review_lineage.csv.gz', 'rt', newline='', encoding='utf8') as stream:
        for row, link in zip_longest(records(src), csv.DictReader(stream)):
            require(row and link, 'Missing source observation or link')
            current = str(row['record_number']), row['asin']
            require(current == (link['record_number'],link['asin']) and row['work_id']==link['work_id'], current)
            key = signature(row)
            if key not in expected:
                require(next(kept,None)==row, ('Unmatched or modified representative',current))
                expected[key] = current
            else:
                require(expected[key][1] != row['asin'], ('Unexpected duplicate within ASIN',current))
            require(expected[key]==(link['canonical_record_number'],link['canonical_asin']),current)
            n += 1
    require(next(kept,None) is None, 'Unlinked v2 review')
    require(n == stats['source_rows'] == manifests['v1']['quality']['reviews']['review_rows'],n)
    require(len(expected) == stats['review_rows'] and n-len(expected) == stats['removed_observations'],len(expected))
    return dict(source_rows=n, kept=len(expected), cross_asin=n-len(expected), all_links_match=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--v1', type=Path, default=HOME/'v1')
    p.add_argument('--v2', type=Path, default=HOME/'v2')
    args=p.parse_args()
    print(json.dumps(check(args.v1,args.v2)))
