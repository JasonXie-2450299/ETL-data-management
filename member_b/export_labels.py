"""Prepare a private, version-bound CSV after independently checking all logical review IDs."""
import argparse
import csv
import gzip
import json
from collections import Counter

from common import A, B, RESULTS, WORK, VERSIONS, read, save, check, release_pin
from rebuild_labels import METHOD, classify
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
    if edition in ('v2','v3'):
        pin = release_pin(edition)
        check(qa['version']==VERSIONS[edition] and qa['method_version']==METHOD
              and qa['manifest_sha256']==pin['manifest_sha256']
              and qa['counts']['fact_review']==pin['reviews'], 'Wrong work-level label input')
    ids = {}
    for name,meta in manifest['files'].items():
        if name.startswith('reviews/'):
            check(sha(release/name)==meta['sha256'], name)
            with gzip.open(release/name) as stream:
                for line in stream:
                    row = json.loads(line)
                    key = row['logical_review_id']
                    check(key and key not in ids, 'Empty or duplicate review ID')
                    ids[key] = classify(row['text']) if edition in ('v2','v3') else None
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
            expected = ids.pop(key)
            check(expected is None or label == expected, 'Spark and rebuilt labels differ for this ID')
            labels[label]+=1
            writer.writerow((key,label,version))
    check(not ids and labels==qa['labels'],'Missing ID or inconsistent label totals')
    receipt = dict(version=VERSIONS[edition],manifest_sha256=qa['manifest_sha256'],
                   file=target.name,bytes=pending.stat().st_size,sha256=sha(pending),
                   method_version=qa['method_version'],unique_ids=sum(labels.values()),
                   labels=labels,coverage=qa['stats']['coverage'],id_set_match=True)
    if edition in ('v2','v3'):
        receipt['source'] = 'Spark SQL review_sentiment checked against Python by logical_review_id'
        ref = read(B/'results'/edition/'labels.json')
        check(all(ref[k]==receipt[k] for k in ('method_version','version','manifest_sha256','unique_ids','labels')),
              'Spark labels differ from the published release reference')
    pending.replace(target)
    save(dest/'manifest.json',receipt)
    save(report/'labels.json',receipt)
    print('Verified label export',receipt)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('edition',choices=['sample','v1','v2','v3'])
    export(parser.parse_args().edition)
