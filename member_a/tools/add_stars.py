"""Add explicit, title-specific Stars credits to a v2 projection.

Principal cast alone is not evidence of starring. The source must name the star
and the actor's name and ID must match this title's IMDb actor/actress records.
An unresolved v2 actor can receive a title-local flag, never a global ID change.
"""
from collections import Counter, defaultdict
import hashlib
from pathlib import Path
import unicodedata

from resolve_cast import _keyed, _norm, _principal_cast, _rows, _save


def _guard(name):
    """Loose form used ONLY to block adding a possible duplicate actor."""
    return ''.join(c for c in unicodedata.normalize('NFKD', _norm(name)) if c.isalnum())


def _sha(file):
    with file.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def enrich(src: Path, dest: Path, actors: Path, stars: Path, extra: Path) -> dict:
    src, dest, actors, stars, extra = map(Path, (src, dest, actors, stars, extra))
    if dest.resolve().is_relative_to(src.resolve()):
        raise ValueError('Write to a separate release directory')
    works = set(_keyed(src/'movies.csv', 'work_id'))
    identities = _keyed(src/'identity.csv', 'identity_key')
    maps = _keyed(src/'identity_map.csv', 'person_id')
    people = _keyed(src/'person.csv', 'person_id')
    if maps.keys() != people.keys() or {r['identity_key'] for r in maps.values()} != identities.keys():
        raise ValueError('Inconsistent source identities')
    old_people, old_keys = len(people), len(identities)
    cast, labels = _principal_cast(actors, works)
    local = {}
    by_key, by_name, guard = defaultdict(set), defaultdict(set), defaultdict(set)
    baseline = Counter()

    def index_actor(w, p, k, name):
        by_key[w, k].add(p)
        by_name[w, _norm(name)].add(k)
        guard[w, _guard(name)].add(k)

    for row in _rows(src/'movie_person.csv'):
        w, p, role = triple = row['work_id'], row['person_id'], row['role']
        if triple in local or w not in works or p not in maps or role not in ('actor','director'):
            raise ValueError(f'Invalid v2 source credit {triple}')
        local[triple] = int(row['source_clusters'])
        k = maps[p]['identity_key']
        baseline[w, k, role] += 1
        if role == 'actor':
            index_actor(w, p, k, identities[k]['canonical_name'])
            index_actor(w, p, k, people[p]['canonical_name'])
    for row in _rows(src/'work_credit.csv'):
        t = row['work_id'], row['identity_key'], row['role']
        if baseline.pop(t, None) != int(row['local_person_count']):
            raise ValueError(f'Inconsistent v2 projection {t}')
    if baseline:
        raise ValueError('Missing v2 work credits')
    # Alias spellings can block a duplicate even if the canonical names differ.
    for row in _rows(src/'person_alias.csv'):
        w, p = row['work_id'], row['person_id']
        if (w, p, 'actor') in local and row['normalized_name']:
            index_actor(w, p, maps[p]['identity_key'], row['normalized_name'])

    decisions, excluded, per_source = Counter(), Counter(), Counter()
    evidence, accepted = {}, set()
    for source, path in [('imdb_genre_stars', stars), ('movielens_enriched_stars', extra)]:
        for r in _rows(path):
            w, key = 'imdb:'+r['imdb_id'], 'imdb:'+r['nconst']
            name = _norm(r['star_name'])
            if not r['source_file'].strip() or not r['source_record'].isdigit() or int(r['source_record']) < 1:
                raise ValueError('Missing Stars source locator')
            if w not in works or not name or key not in cast.get((w, name), set()):
                excluded['unconfirmed_title_actor_or_name'] += 1
                continue
            if len(cast[w, name]) != 1:
                excluded['ambiguous_principal_name'] += 1
                continue
            if (w, key) in accepted:
                excluded['duplicate_source'] += 1
                continue
            if key in identities and _norm(identities[key]['canonical_name']) != name:
                excluded['conflicting_identity_name'] += 1
                continue
            local_keys = by_name.get((w,name),set())
            nearby = guard.get((w,_guard(name)),set())
            if by_key.get((w,key)):
                p = min(by_key[w,key])
                chosen, decision = key, 'same_imdb_actor'
            elif len(local_keys)==1 and local_keys == nearby:
                chosen, = local_keys
                group = by_key[w,chosen]
                if (chosen.startswith('imdb:') or len(group)!=1 or
                        any(people[p]['link_status']=='external_id_conflict' for p in group)):
                    excluded['conflicting_local_actor'] += 1
                    continue
                p = min(group)
                decision = 'unique_local_actor_on_title'
            elif nearby or local_keys:
                excluded['possible_local_duplicate'] += 1
                continue
            else:
                # No Amazon actor row. Keep the imported record distinct from
                # the Amazon source person, also when the IMDb ID already exists.
                chosen, decision = key, 'external_actor_on_title'
                p = 'ext_'+r['nconst']
                if p in maps and (maps[p]['identity_key']!=key or maps[p]['rule']!='verified_star_id'):
                    raise ValueError('External person ID collision')
                identities.setdefault(key, dict(identity_key=key,canonical_name=labels[key],status='imdb_cast'))
                people.setdefault(p, dict(person_id=p,canonical_name=labels[key],status='imdb_cast',
                                           external_director_id='',link_status='verified_star_id'))
                maps.setdefault(p, dict(person_id=p,identity_key=key,rule='verified_star_id'))
                local[w,p,'actor'] = 0
                index_actor(w,p,key,labels[key])
            if (w,chosen) in evidence:
                raise ValueError('Two external identities would share a local starring credit')
            if (w,p,'actor') not in local or maps[p]['identity_key'] != chosen:
                raise ValueError('Starring credit missing an actor')
            local[w,p,'starring'] = 0
            evidence[w,chosen] = (w,p,chosen,r['imdb_id'],r['nconst'],r['star_name'],source,
                                   r['source_file'],r['source_record'],decision)
            accepted.add((w,key))
            per_source[source] += 1
            decisions[decision] += 1

    projected = Counter((w,maps[p]['identity_key'],role) for w,p,role in local)
    roles = Counter(t[2] for t in projected)
    if not evidence or len(evidence) != roles['starring']:
        raise ValueError('No verified starring credits or incomplete evidence')
    dest.mkdir(exist_ok=True, parents=True)
    for table, fields, records in [
        ('identity','identity_key canonical_name status',identities),
        ('identity_map','person_id identity_key rule',maps),
        ('person','person_id canonical_name status external_director_id link_status',people)]:
        _save(dest/(table+'.csv'), fields, ([records[k][col] for col in fields.split()] for k in sorted(records)))
    _save(dest/'movie_person.csv', 'work_id person_id role source_clusters',
          ((*t,n) for t,n in sorted(local.items())))
    _save(dest/'work_credit.csv', 'work_id identity_key role local_person_count',
          ((*t,n) for t,n in sorted(projected.items())))
    _save(dest/'starring_evidence.csv',
          'work_id person_id identity_key imdb_id nconst star_name source source_file source_record decision',
          (evidence[t] for t in sorted(evidence)))
    return dict(rule='title-actor-id-name-and-stars-v3',actors_sha256=_sha(actors),
                stars_sha256=_sha(stars),extra_sha256=_sha(extra),starring_links=roles['starring'],
                films_with_starring=len({w for w,k in evidence}),added_actor_links=decisions['external_actor_on_title'],
                added_people=len(people)-old_people,added_identities=len(identities)-old_keys,
                identity_keys_after=len(identities),work_credits_after=len(projected),actor_links_after=roles['actor'],
                covered_by_source=dict(sorted(per_source.items())),excluded=dict(sorted(excluded.items())),
                decisions=dict(sorted(decisions.items())))
