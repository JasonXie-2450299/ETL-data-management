"""Recreate the private Spark label handoff using frozen review shards, without a JVM."""
import argparse
from collections import Counter
import csv
import gzip
import json
import re

from common import B, WORK, VERSIONS, read, save, check
from source_check import sha
from warehouse import verify

METHOD = 'en-body-count-v1'
HEADER = ['logical_review_id', 'label', 'method_version']


def lexicon():
    # Keep a single source of truth for both word lists.
    sql = (B / 'sql/model.sql').read_text(encoding='utf8')
    lists = re.findall(r"filter\(words, x -> x IN \(([^)]+)\)\)\) (pos|neg)", sql)
    words = {key: set(re.findall(r"'([a-z]+)'", body)) for body, key in lists}
    check(METHOD in sql and set(words) == {'pos', 'neg'} and
          all(len(v) == 12 for v in words.values()), 'Review updated model.sql before rebuilding labels')
    return {word: sign for key, sign in [('pos', 1), ('neg', -1)] for word in words[key]}


WORDS = lexicon()
TOKENS = re.compile('[a-z]+')


def classify(text):
    votes = [WORDS[token] for token in TOKENS.findall((text or '').lower()) if token in WORDS]
    if not votes:
        return 'unknown'
    score = sum(votes)
    return 'positive' if score > 0 else 'negative' if score < 0 else 'neutral'


def rebuild(edition, bootstrap=False):
    check(not bootstrap or edition in ('v2','v3'), 'Bootstrap is only available for movies-v2 or movies-v3')
    folder, checksum, manifest = verify(edition)
    reference = B / 'results' / edition
    # Bootstrap generates private candidate files only. Published references
    # remain mandatory for subsequent rebuilds, even if --bootstrap is supplied.
    first = bootstrap and not (reference / 'labels.json').exists()
    if not first:
        ref = read(reference / 'labels.json')
        check(ref['method_version'] == METHOD and ref['manifest_sha256'] == checksum and
              ref['version'] == VERSIONS[edition], 'Label reference version mismatch')
    out = WORK / 'q15' / edition
    out.mkdir(parents=True, exist_ok=True)
    target = out / 'review_sentiment.csv'
    pending = target.with_suffix('.pending')
    totals, movies, seen = Counter(), Counter(), set()
    with pending.open('w', encoding='utf8', newline='') as stream:
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(HEADER)
        for name in sorted(manifest['files']):
            if not name.startswith('reviews/'):
                continue
            with gzip.open(folder / name) as part:
                for line in part:
                    row = json.loads(line)
                    key = row['logical_review_id']
                    check(key and key not in seen, 'Empty or duplicate logical ID')
                    seen.add(key)
                    label = classify(row['text'])
                    totals[label] += 1
                    if label == 'positive':
                        movies[row['work_id']] += 1
                    writer.writerow((key, label, METHOD))
            print(name, len(seen), flush=True)
    expected = sum(meta['rows'] for name, meta in manifest['files'].items() if name.startswith('reviews/'))
    check(len(seen) == expected and expected > 0, 'Review count differs from manifest')
    top = sorted(movies.items(), key=lambda item: (-item[1], item[0]))[:20]
    with (folder / 'movies.csv').open(encoding='utf-8-sig', newline='') as stream:
        titles = {r['work_id']: r['title'] for r in csv.DictReader(stream)}
    ranking = [dict(work_id=key, title=titles[key], positive_reviews=n) for key, n in top]
    receipt = dict(version=VERSIONS[edition], manifest_sha256=checksum, file=target.name,
                   sha256=sha(pending), bytes=pending.stat().st_size, method_version=METHOD,
                   unique_ids=len(seen), labels=totals, coverage=round(1-totals['unknown']/expected, 6),
                   id_set_match=True, source='Python rebuild from frozen shards in manifest order',
                   positive_works=len(movies))
    if not first:
        check(totals == ref['labels'] and len(seen) == ref['unique_ids'], 'Label counts differ from reference')
        check(ranking == read(reference / 'positive.json'), 'Q15 ranking differs from reference')
        pin = read(B.parent/'member_a/docs/q15_labels.json')[edition]
        check(receipt['sha256'] == pin['sha256'], 'Label content differs from the frozen rebuild')
    pending.replace(target)
    save(out / 'manifest.json', receipt)
    save(out / 'positive.json', ranking)
    print(receipt)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('edition', choices=['sample', 'v1', 'v2', 'v3'])
    parser.add_argument('--bootstrap', action='store_true', help='Generate the first private reference before publication')
    args = parser.parse_args()
    rebuild(args.edition, args.bootstrap)
