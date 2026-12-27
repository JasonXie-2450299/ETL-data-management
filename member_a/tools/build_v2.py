"""Rebuild the pinned work-level release without modifying the v1 archive."""
import argparse
import json
import shutil
from pathlib import Path

from release import coverage, file_info, verify
from release_base import digest, json_data, now, require, write_csv
from resolve_cast import resolve
from work_reviews import rebuild

HOME = Path(__file__).resolve().parents[1]
FROZEN = HOME / 'results/manifests'
INPUTS = {
    'actors': '381102a7340e21af76723a385179630da8005f7d40035750cf13705dcece4636',
    'names': '83bfc624f966a20047937aff648fac78af38e770cd7b04276ade630414c7c921',
    'principals': '2b4c2cdb3405eb61b0ba25d53ebc20615604dbe5599e5511e6775a16c3c9a42a',
}
CONTROL = ('manifest.json','manifest.csv','SHA256SUMS')


def write_control(path, text):
    # Preserve the byte format used for the original Windows publication, also on Linux.
    path.write_text(text, encoding='utf8', newline='\r\n')


def inputs(src, actors):
    source = verify(src, edition='v1')
    official = json_data(FROZEN / 'v1/manifest.json')
    require(source['files'] == official['files'], 'v1 file inventory differs from the published snapshot')
    report = json_data(actors.with_name('input.json'))
    require(all(report[k] == v for k,v in INPUTS.items()), 'Unexpected IMDb snapshot')
    require(report['movies'] == official['files']['movies.csv']['sha256'], 'IMDb scope mismatch')
    require(digest(actors) == INPUTS['actors'], 'Actor extract mismatch')
    return official


def publish(src, actors, stage, dest, official):
    require(not dest.exists(), 'Please select an unused output directory')
    for rel in official['files']:
        if not (stage / rel).exists() and not rel.startswith('reviews/'):
            shutil.copyfile(src / rel, stage / rel)
    cast = resolve(src, actors, stage)
    info = stage / 'review_checks.json'
    write_control(info, info.read_text(encoding='utf8'))
    quality = coverage(stage)
    quality['cast_resolution'] = cast
    r = quality['reviews']
    require((r['review_rows'], r['source_rows'], r['potter_reviews']) == (645264,1291792,3325), 'Review regression')
    files = {p.relative_to(stage).as_posix(): file_info(p,stage,quality)
             for p in sorted(stage.rglob('*'), key=lambda x:x.as_posix()) if p.is_file()}
    require(files['review_lineage.csv.gz']['rows'] == r['source_rows'], 'Lineage incomplete')
    rules = dict(official['rules'], review='One exact work + seven review fields. All ASIN observations retained in review_lineage.csv.gz.',
                 identity='Existing director evidence plus unique, consistent movie-specific IMDb cast matches. Keep ambiguous local keys.',
                 audit='Source ASIN counts before work deduplication. Edition counts and means use representative reviews only.')
    frozen = FROZEN / 'v2/manifest.json'
    timestamp = json_data(frozen)['exported_at'] if frozen.exists() else now()
    manifest = dict(official, version='movies-v2', dataset='v2', exported_at=timestamp,
                    quality=quality, files=files, rules=rules, parent_manifest_sha256=digest(FROZEN / 'v1/manifest.json'),
                    imdb_cast_inputs=INPUTS)
    write_control(stage/'manifest.json', json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    write_csv(stage/'manifest.csv',['version','dataset','exported_at','path','rows','bytes','sha256'],
              [('movies-v2','v2',timestamp,k,v['rows'],v['bytes'],v['sha256']) for k,v in files.items()])
    checks={k:v['sha256'] for k,v in files.items()}
    checks.update({k:digest(stage/k) for k in CONTROL[:2]})
    write_control(stage/'SHA256SUMS',''.join(f'{v}  {k}\n' for k,v in sorted(checks.items())))
    verify(stage,edition='v2',manifest_sha256=digest(frozen) if frozen.exists() else None)
    stage.rename(dest)


def build(src, actors, dest):
    official = inputs(src, actors)
    stage = dest.with_name(dest.name+'.building')
    require(not dest.exists() and not stage.exists(), 'Use an unused output path')
    rebuild(src, stage, official)
    publish(src, actors, stage, dest, official)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--src', type=Path, default=HOME/'release/v1')
    parser.add_argument('--actors', type=Path, required=True, help='actors.csv with adjacent input.json from select_principals.py')
    parser.add_argument('--out', type=Path, default=HOME/'release/v2')
    args = parser.parse_args()
    build(args.src, args.actors, args.out)
