"""Select one documented issue date without changing the movie's original IMDb year."""
from collections import Counter, defaultdict
from datetime import date
import json

from assess_supplements import day
from release_base import rows, write_csv, require


def eligible(value, year, delta):
    try:
        d = date.fromisoformat(value)
    except (ValueError, TypeError):
        return False
    return d.isoformat()==value and abs(d.year-year)<=delta and (d.month,d.day)!=(1,1)


def choose(year, tmdb, imdb, wd):
    """Keep record type and region separate. Never invent January 1."""
    if eligible(tmdb,year,0):
        return tmdb,'TMDB release_date','','same_year'
    # Only a unique, referenced date with a defined region on a unique entity.
    matches = {(r['date'][:10], r['region'], r['statement']) for r in wd
               if r.get('region') and r.get('ref')=='true' and day(r)
               and eligible(r['date'][:10],year,0) and not r.get('format')}
    if len({d for d,_,_ in matches})==1 and len({r['item'] for r in wd})==1:
        d, region, statement = min(matches)
        return d, 'Wikidata P577', region, statement
    if eligible(imdb,year,0):
        return imdb,'IMDb date_published','','same_year'
    # A regional release can occur in an adjacent year. Q16 uses the actual
    # calendar year. Do not silently rewrite the title year used by Q01.
    for value,source in [(tmdb,'TMDB release_date'),(imdb,'IMDb date_published')]:
        if eligible(value,year,1):
            return value,source,'','adjacent_year'
    return '','IMDb startYear','','unresolved'


def enrich(src, dest, tmdb_path, imdb_path, cache):
    films = list(rows(src/'movies.csv'))
    table = {r['imdb_id']:r for r in films}
    def keyed(path):
        items=list(rows(path))
        index = {r['imdb_id']:r for r in items}
        require(len(index)==len(items) and set(index)<=set(table),'invalid title IDs')
        return index
    primary, other = keyed(tmdb_path), keyed(imdb_path)
    wd = defaultdict(list)
    seen=set()
    for p in sorted(cache.glob('*.json')):
        doc=json.loads(p.read_bytes())
        ids=set(doc['ids'])
        require(not seen & ids and ids<=table.keys(),'duplicate or invalid Wikidata batch')
        seen.update(ids)
        for r in doc['rows']:
            require(r['id'] in ids,'Wikidata result out of scope')
            wd[r['id']].append(r)
    require(seen==set(table),'missing Wikidata batches')
    evidence=[]
    counts=Counter()
    for k,film in table.items():
        t=primary.get(k,{})
        i=other.get(k,{})
        tv=t.get('release_date','') if t.get('status')=='Released' else ''
        iv=i.get('release_date','')
        value, source, region, why=choose(int(film['release_year']),tv,iv,wd[k])
        film.update(release_date=value, precision='day' if value else 'year',region=region,release_type=source)
        evidence.append([film['work_id'],film['release_year'],value,source,region,why,t.get('tmdb_id',''),
                         tv,t.get('source_record',''),iv,i.get('source_record','')])
        counts[source]+=1
    write_csv(dest/'movies.csv',list(films[0]),films)
    write_csv(dest/'release_evidence.csv',
              'work_id release_year selected_date source region decision tmdb_id tmdb_date tmdb_record imdb_date imdb_record'.split(),
              evidence)
    return dict(counts=dict(sorted(counts.items())),adjacent_year=sum(r[5]=='adjacent_year' for r in evidence),
                missing=counts['IMDb startYear'],day=len(films)-counts['IMDb startYear'])
