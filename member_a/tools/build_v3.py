"""Build the independent movies-v3 snapshot. Original v2 data are never modified."""
import argparse
import json
import shutil
from pathlib import Path
from build_v2 import CONTROL, FROZEN, write_control
from release_base import HOME,digest,json_data,now,require,write_csv
from release import verify, coverage, file_info
import add_dates
import add_stars
import restore_pages


def provenance(tmdb, imdb, wd, actors, stars, extra, match):
    inputs = {name:digest(file) for name,file in [
        ('tmdb_dates.csv',tmdb),('imdb_dates.csv',imdb),('actors.csv',actors),
        ('stars.csv',stars),('ml_extra.csv',extra)]}
    for name in ('confirmed.csv','work_mapping.csv','product_page.csv','product_edition.csv'):
        inputs['rematch/'+name]=digest(match/name)
    # Retrieved timestamps do not change claim content.
    inputs['wikidata'] = {p.stem:json_data(p)['sha256'] for p in sorted(wd.glob('*.json'))}
    return inputs


def publish(src,stage,dest,steps,inputs):
    original=verify(src,edition='v2',manifest_sha256=digest(FROZEN/'v2/manifest.json'))
    for name in original['files']:
        file=stage/name
        if not file.exists():
            file.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(src/name,file)
    review=stage/'review_checks.json'
    write_control(review,review.read_text(encoding='utf8'))
    qa=coverage(stage,with_dates=True)
    qa.update(enrichment=steps,cast_resolution=original['quality']['cast_resolution'])
    require(qa['films_with_release_date']==steps['dates']['day'],'date coverage')
    require(qa['role_rows']['starring']==steps['people']['starring_links'],'actor labels')
    require(qa['products']==original['quality']['products']+steps['pages']['restored_products'],'new ASINs')
    files={p.relative_to(stage).as_posix():file_info(p,stage,qa)
           for p in sorted(stage.rglob('*'),key=lambda x:x.as_posix()) if p.is_file() and p.name not in CONTROL}
    require(files['review_lineage.csv.gz']['rows']==qa['reviews']['source_rows'],'review lineage')
    require(files['starring_evidence.csv']['rows']==qa['role_rows']['starring'],'missing evidence')
    require(files['release_evidence.csv']['rows']==qa['works'],'missing date audit')
    require(files['rematch_evidence.csv']['rows']==steps['pages']['restored_products'],'missing page evidence')
    datefile=FROZEN/'v3/manifest.json'
    stamp=json_data(datefile)['exported_at'] if datefile.exists() else now()
    rules=dict(original['rules'],scope='Preserve v2 films. Only reattach pending ASINs certified by title, director, runtime, cast and conflict checks.',
               date='Q01 uses original IMDb year. Q16 uses the year of a documented release date; never infer a first screening or day from year.',
               roles='Starring is a subset of actors confirmed against named Stars credits and title-specific IMDb principal IDs.',
               identity='v2 identities plus confirmed external actors. No cross-title name-only matching.',
               review='v2 representatives first, then newly matched ASIN observations at the same work grain. Source pointers retained.',
               audit='All ASINs after reassignment. Dedup counts here are within product only.',
               sample='No v3 sample. The archived sample belongs to movies-v1.')
    manifest=dict(original,version='movies-v3',dataset='v3',exported_at=stamp,quality=qa,files=files,
                  rules=rules,parent_manifest_sha256=digest(src/'manifest.json'),extra_inputs=inputs)
    write_control(stage/'manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    write_csv(stage/'manifest.csv',['version','dataset','exported_at','path','rows','bytes','sha256'],
              [('movies-v3','v3',stamp,k,v['rows'],v['bytes'],v['sha256']) for k,v in files.items()])
    checks={k:v['sha256'] for k,v in files.items()}
    checks.update({name:digest(stage/name) for name in CONTROL[:2]})
    write_control(stage/'SHA256SUMS',''.join(f'{v}  {k}\n' for k,v in sorted(checks.items())))
    verify(stage,edition='v3',manifest_sha256=digest(datefile) if datefile.exists() else None)
    require(not dest.exists(),'Refusing to replace an existing release')
    stage.rename(dest)
    return manifest


def build(src,dest,group,tmdb,imdb,wd,actors,stars,extra,match):
    stage=dest.with_name(dest.name+'.building')
    require(not dest.exists() and not stage.exists(),'Use a fresh destination')
    inputs=provenance(tmdb,imdb,wd,actors,stars,extra,match)
    frozen=FROZEN/'v3/manifest.json'
    if frozen.exists():
        require(inputs==json_data(frozen)['extra_inputs'],'Supplement snapshot mismatch')
    verify(src,edition='v2',manifest_sha256=digest(FROZEN/'v2/manifest.json'))
    stage.mkdir(parents=True)
    dates=add_dates.enrich(src,stage,tmdb,imdb,wd)
    people=add_stars.enrich(src,stage,actors,stars,extra)
    pages=restore_pages.merge(src,stage,match,group)
    return publish(src,stage,dest,dict(dates=dates,people=people,pages=pages),inputs)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--src',type=Path,default=HOME/'v2')
    p.add_argument('--dest',type=Path,default=HOME/'v3')
    for key in ('group','tmdb','imdb','wd','actors','stars','extra','match'):
        p.add_argument('--'+key,type=Path,required=True)
    build(**vars(p.parse_args()))
