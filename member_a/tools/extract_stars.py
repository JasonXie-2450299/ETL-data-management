"""Extract explicit star IDs from the Kaggle IMDb genre snapshot. No external dependencies."""
import argparse
import csv
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import io
import json
import re
import zipfile


SOURCE = 'https://www.kaggle.com/datasets/rajugc/imdb-movies-dataset-based-on-genre'
URL = 'https://api.kaggle.com/v1/datasets/download/rajugc/imdb-movies-dataset-based-on-genre'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def extract(movies, archive, actors, output):
    with movies.open(encoding='utf-8-sig', newline='') as f:
        scope = {r['imdb_id'] for r in csv.DictReader(f)}
    with actors.open(encoding='utf-8-sig', newline='') as f:
        cast = {(r['imdb_id'],r['nconst']):r['primary_name'] for r in csv.DictReader(f)}
    found = defaultdict(dict)
    stats = Counter()
    with zipfile.ZipFile(archive) as z:
        for name in sorted(z.namelist()):
            if not name.endswith('.csv'):
                continue
            with z.open(name) as raw, io.TextIOWrapper(raw, encoding='utf-8-sig', newline='') as f:
                table = csv.DictReader(f)
                if not {'movie_id','star','star_id'} <= set(table.fieldnames):
                    raise ValueError(name)
                for num,r in enumerate(table,2):
                    stats['source_rows'] += 1
                    t = r['movie_id']
                    if t not in scope:
                        continue
                    stats['matched_rows'] += 1
                    ids = re.findall(r'/name/(nm\d{7,10})/', r['star_id'] or '')
                    labels = [s.strip() for s in re.split(r',\s*\n', r['star'] or '') if s.strip()]
                    if not ids or not labels:
                        stats['malformed_or_missing'] += 1
                        continue
                    if len(ids) != len(labels) or len(set(ids)) != len(ids):
                        # Some titles with multiple directors include extra IDs.
                        # Never infer a star positionally in a misaligned record.
                        matches = {label:{n for n in ids if cast.get((t,n))==label} for label in labels}
                        pairs = tuple(sorted((next(iter(ns)),label) for label,ns in matches.items() if len(ns)==1))
                        if not pairs:
                            stats['malformed_or_missing'] += 1
                            continue
                        stats['rows_resolved_by_exact_cast'] += 1
                    else:
                        pairs = tuple(sorted(zip(ids,labels)))
                    found[t].setdefault(pairs,(name,num))
    conflicts = {t for t, variants in found.items() if len(variants)>1}
    stats['ambiguous_titles'] = len(conflicts)
    stats['accepted_titles'] = len(found)-len(conflicts)
    with output.open('w',encoding='utf8',newline='') as stream:
        w = csv.writer(stream)
        w.writerow(['imdb_id','nconst','star_name','source_file','source_record'])
        for t in sorted(found.keys()-conflicts):
            pairs, (name,num) = next(iter(found[t].items()))
            for n,label in pairs:
                w.writerow((t,n,label,name,num))
                stats['stars'] += 1
    meta = dict(source=SOURCE, url=URL, archive_sha256=sha(archive), movies_sha256=sha(movies), actors_sha256=sha(actors),
                stars_sha256=sha(output), stats=stats, conflict_ids=sorted(conflicts))
    output.with_suffix('.json').write_text(json.dumps(meta,indent=2)+'\n',encoding='utf8')
    return meta


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ['movies','archive','actors','output']:
        p.add_argument(arg,type=Path)
    print(extract(**vars(p.parse_args()))['stats'])
