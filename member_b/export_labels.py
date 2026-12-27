"""Prepare a private, version-bound CSV after independently checking all logical review IDs."""
import argparse
import csv
import gzip
import json
from collections import Counter

from common import A, RESULTS, WORK, VERSIONS, read, save, check
from source_check import sha


def export(edition):
    pointer = read(WORK/(edition+'.json'))
    report = RESULTS/edition
    qa = read(report/'quality.json')
    release = A/'release'/edition
    check(pointer['database']==qa['database'] and
          pointer['manifest_sha256']==qa['manifest_sha256']==sha(release/'manifest.json'), 'Release mismatch')
    parts = list((WORK/'labels'/pointer['database']).glob('part-*.csv'))
    check(len(parts)==1, 'Expected one exported CSV in work/labels/<database>')
    manifest = read(release/'manifest.json')
    ids = set()
    for name,meta in manifest['files'].items():
        if name.startswith('reviews/'):
            check(sha(release/name)==meta['sha256'], name)
            with gzip.open(release/name) as stream:
                ids.update(json.loads(line)['logical_review_id'] for line in stream)
    check(len(ids)==qa['counts']['fact_review'], 'Review IDs are not unique')
    dest = WORK/'exchange'/VERSIONS[edition]
    dest.mkdir(parents=True,exist_ok=True)
    target = dest/'review_sentiment.csv'
    pending = target.with_suffix('.pending')
    labels = Counter()
    with parts[0].open(encoding='utf8',newline='') as source, pending.open('w',encoding='utf8',newline='') as out:
        reader = csv.reader(source)
        header = ['logical_review_id','label','method_version']
        check(next(reader)==header, 'Label columns')
        writer = csv.writer(out,lineterminator='\n')
        writer.writerow(header)
        for key,label,version in reader:
            check(key in ids and version==qa['method_version'],'Unexpected, repeated ID or wrong method')
            ids.remove(key)
            labels[label]+=1
            writer.writerow((key,label,version))
    check(not ids and labels==qa['labels'],'Missing ID or inconsistent label totals')
    receipt = dict(version=VERSIONS[edition],manifest_sha256=qa['manifest_sha256'],
                   file=target.name,bytes=pending.stat().st_size,sha256=sha(pending),
                   method_version=qa['method_version'],unique_ids=sum(labels.values()),
                   labels=labels,coverage=qa['stats']['coverage'],id_set_match=True)
    pending.replace(target)
    save(dest/'manifest.json',receipt)
    save(report/'labels.json',receipt)
    print('Verified label export',receipt)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('edition',choices=['sample','v1'])
    export(parser.parse_args().edition)
