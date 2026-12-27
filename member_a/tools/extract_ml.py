"""MovieLens 32M enriched stars supplement, limited to unseen titles and unique exact cast matches."""
import csv,hashlib,json
from pathlib import Path
from collections import defaultdict


def extract(links, parquet, actors, stars, output):
    import pyarrow.parquet as pq
    def read(file):
        with file.open(encoding="utf8",newline="") as f:
            yield from csv.DictReader(f)
    seen={r['imdb_id'] for r in read(stars)}
    link={int(r['movieId']):'tt'+r['imdbId'].zfill(7) for r in read(links) if r['imdbId'].isdigit()}
    lookup=defaultdict(set)
    for r in read(actors):
        lookup[r['imdb_id'],r['primary_name']].add(r['nconst'])
    candidates=defaultdict(dict)
    for i,r in enumerate(pq.read_table(parquet,columns=['movie_id','stars']).to_pylist(),1):
        t=link.get(r['movie_id'])
        if not t or t in seen:continue
        pairs=[]
        for label in (r['stars'] or []):
            ids=lookup.get((t,label),set())
            if len(ids)==1:pairs.append((next(iter(ids)),label))
        if pairs:candidates[t][tuple(sorted(set(pairs)))]=i
    with output.open('w',encoding='utf8',newline='') as f:
        w=csv.writer(f)
        w.writerow(['imdb_id','nconst','star_name','source_file','source_record'])
        for t,choices in sorted(candidates.items()):
            if len(choices)!=1:continue
            pairs,i=next(iter(choices.items()))
            for n,label in pairs:w.writerow([t,n,label,parquet.name,i])
    metadata={'dataset':'https://huggingface.co/datasets/krishnakamath/movielens-32m-movies-enriched','links':'https://files.grouplens.org/datasets/movielens/ml-32m.zip','files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (links,parquet,actors,stars,output)},'works':len({r['imdb_id'] for r in read(output)}),'stars':sum(1 for r in read(output))}
    output.with_suffix('.json').write_text(json.dumps(metadata,indent=2),encoding='utf8')
    print(metadata)
if __name__=='__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('links','parquet','actors','stars','output'):
        parser.add_argument(arg,type=Path)
    extract(**vars(parser.parse_args()))
