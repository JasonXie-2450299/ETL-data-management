"""Offline people ETL for MoviesDW_Full, based on task5/task5_people.py.
Python 3.11+, standard library only. Run extract before link. No remote queries.
"""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import itertools
import json
import re
import sqlite3
import shutil
import time
import unicodedata
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
PACK=ROOT/'数据仓库小组数据包'
FULL=PACK/'MoviesDW_Full'
OUT=PACK/'MoviesDW_HW1/people_layer'
FILMS=OUT.parent/'film_layer/films.sqlite'
BASE=HERE/'people_base.sqlite'
DB=OUT/'people.sqlite'
SOURCE='products/products_with_candidates.jsonl.gz'
VERSION='roles-2.3'

def digest(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def stable(prefix,s):
    return prefix+hashlib.sha256(s.encode()).hexdigest()[:24]

def condense(value):
    return ' '.join(value.replace('\u200f','').replace('\u200e','').replace('\ufeff','').split())

def norm(value):
    # NFKC, casefold, and initial candidate retrieval from the earlier task 5.
    return condense(unicodedata.normalize('NFKC',value).translate(str.maketrans('’‐–',"'--")))

def words(key):
    value=''.join(c for c in unicodedata.normalize('NFKD',key.casefold()) if not unicodedata.combining(c))
    return re.findall(r'[^\W_]+',value)

MISSING={'','various','various artists','multi','va','na','none','unknown','artist not provided','no actors',
         'not provided','no director','n a','no director credited','various directors','various actors',
         'no actors credited','not available','not applicable','no name','nobody','unspecified','uncut',
         'documentary','multiple','uncredited','no cast','null','action','actor','director','unidentified',
         'cast','animation','animated','see description','all star cast','various performers','no artist',
         'non applicable','various artist','non','tbd','many','no','not specified','others','not listed'}
ORG=re.compile(r'\b(?:studios?|entertainment|productions?|pictures?|cinema|films?|videos?|records?|collection|'
               r'bbc|llc|ltd|inc|corp(?:oration)?|company|associates|animation|television|dvd|vhs|institute|'
               r'team|music|network|media|sports?|orchestra|partners|band|distribution|casting|distributors?|'
               r'festival|archives?|christmas|series|documentary|documentaries|incorporated|foundation|'
               r'group|presents?|theatre|studios|studio|international|university|channel|society|'
               r'ent(?:erprises)?|academy|home entertainment|star trek|muppets?|sesame street)\b',re.I)
MULTI=re.compile(r'\s+(?:and|with|featuring|et al|aka|as|starring|und|feat)\b|[&;/|+<>@={}\[\]]|\.{3}',re.I)
EXTRA=re.compile(r'\b(?:writers?|producers?|directors?|actors?|hosts?|composer|performer|screenplay|executive|etc|actress|various|voice|voices|moderator|narrator|multiple|artist|partners)\b',re.I)
SUFFIX={'sr','jr','ii','iii','iv','v','phd','md','esq'}
def parse_tokens(raw,source):
    text=condense(raw)
    parts=[s.strip() for s in text.split(',')]
    if len(parts)==1:
        return [(text,'single')]
    if len(parts)==2 and parts[-1].casefold().rstrip('.') in SUFFIX:
        return [(text,'suffix')]
    if source=='detail_row':
        # Detail rows have no per-person link. Single-word fragments could be
        # surnames or initials, hence do not heuristically pair them.
        if all(2<=len(words(x))<=5 and len(words(x)[-1])>=2 for x in parts):
            return [(x,'delimited_list') for x in parts]
        return [(text,'ambiguous_list')]
    if (len(parts)==2 and len(words(parts[0]))==1 and 1<=len(words(parts[1]))<=3):
        return [(text,'inverted')]
    return [(text,'ambiguous_list')]

def parse_name(token,kind,title):
    s=norm(token)
    if kind=='ambiguous_list':
        return s,None,None,'ambiguous_list'
    if kind=='inverted':
        s=' '.join(p.strip() for p in s.split(',')[::-1])
    if kind=='suffix':
        s=s.replace(',','')
        s=condense(s)
    w=words(s)
    k=' '.join(w)
    init=w[-1]+':'+w[0][:1] if len(w)>1 else None
    if k in MISSING or not any(ch.isalpha() for ch in s):
        return s,k,init,'placeholder'
    if (MULTI.search(s) or EXTRA.search(s) or ORG.search(s) or re.search(
        r'^(?:the |no |not |non |standard deviants|unknown |mr\.? x$)|'
        r'\.(?:com|net|org|tv|biz)\b|\b(?:features?|videos?|brothers|sisters|directed|alternatives?|'
        r'produced|narrated|executives?|national|bro[.]?s|artists?|movie|provided|unknown|double|by|'
        r'choir|ballet|actor|featuring|live|cast|music|comedy|anniversary|edition|releases?|concert|'
        r'stars|team|christmas|documentary|promotions?|highlights|cartoon|of|collaboration|'
        r'interviews?|collective|ensemble|classics|mixed|publications?|guest stars?|singers|others|etc)\b',
        s,re.I)):
        return s,k,init,'group_or_non_person'
    if len(w)>5 or len(s)>38 or re.search(r'\d|[()!?*:\\"]|\s-\s',s) or len(k)<3:
        return s,k,init,'irregular_name'
    if len(w)<2 or len(w[-1])<2:
        return s,k,init,'short_or_ambiguous'
    if k==' '.join(words(title)):
        return s,k,init,'same_as_title'
    return s,k,init,'accepted_role'

DDL="""
PRAGMA foreign_keys=ON;
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE source(asin TEXT PRIMARY KEY,source_line INTEGER NOT NULL,title TEXT,url TEXT,
    fetched_at TEXT,content_sha256 TEXT,status TEXT NOT NULL,assertion_count INTEGER NOT NULL);
CREATE TABLE assertion(assertion_id TEXT PRIMARY KEY,asin TEXT NOT NULL REFERENCES source,role TEXT NOT NULL,
    field_path TEXT NOT NULL,source_kind TEXT NOT NULL,raw_value TEXT NOT NULL,raw_label TEXT NOT NULL,
    credit_order INTEGER,order_basis TEXT,token_count INTEGER NOT NULL,accepted_count INTEGER NOT NULL);
CREATE TABLE mention(mention_id TEXT PRIMARY KEY,assertion_id TEXT NOT NULL REFERENCES assertion,asin TEXT NOT NULL REFERENCES source,
    role TEXT NOT NULL,credit_order INTEGER,raw_name TEXT NOT NULL,normalized_name TEXT NOT NULL,
    loose_key TEXT,initial_key TEXT,parse_rule TEXT NOT NULL,decision TEXT NOT NULL,entry_key TEXT);
"""

def open_db(path):
    db=sqlite3.connect(path)
    db.executescript('PRAGMA foreign_keys=ON;PRAGMA synchronous=NORMAL;PRAGMA cache_size=-90000;PRAGMA temp_store=FILE;')
    return db

def collect(row):
    a=row['asin']
    assertions=[]
    mentions=[]
    if row['status']!='success':
        return assertions,mentions
    for field in ('actor','director','starring'):
        for idx,c in enumerate(row['field_candidates'].get(field,[])):
            kind=c['source']
            name=c.get('raw_name') or c.get('raw_value') or ''
            label=c.get('raw_role') or c.get('raw_label') or ''
            codes=condense(label).casefold().strip(' ,():').split(',')
            roles=[w.strip() for w in codes]
            role='starring' if 'starring' in roles and field=='actor' else field
            allowed=role in roles or role+'s' in roles
            if c.get('container_asin') and c['container_asin']!=a:allowed=False
            aid=f'{a}-{field[0]}{idx}'
            order=None
            basis='detail_list'
            if kind!='detail_row':
                path=(c.get('name_locator') or c.get('value_locator') or {}).get('value','')
                spans=re.findall(r'span:nth-of-type\((\d+)\)',path)
                if spans:order=int(spans[-1])
                basis='byline_span' if spans else 'unknown'
            tokens=parse_tokens(name,kind)
            accepted=0
            for pos,(token,rule) in enumerate(tokens,1):
                display,key,initial,decision=parse_name(token,rule,row['title'])
                if not allowed:decision='role_or_product_mismatch'
                mid=f'{aid}-{pos}'
                entry=mid
                if kind!='detail_row' and order and 'actor' in roles and 'director' in roles:
                    entry=f'{a}-both-{order}-'+stable('',name+label)
                mentions.append((mid,aid,a,role,pos if kind=='detail_row' else order,token,display,
                                 key,initial,rule,decision,entry))
                accepted+=int(decision=='accepted_role')
            assertions.append((aid,a,role,f'field_candidates.{field}[{idx}]',kind,name,label,
                               order,basis,len(tokens),accepted))
    return assertions,mentions

def extract():
    src=FULL/SOURCE
    expected=json.loads((FULL/'manifest.json').read_bytes())['files'][SOURCE]
    sha=digest(src)
    if sha!=expected['sha256']: raise ValueError('Source digest differs from package')
    tmp=BASE.with_suffix('.sqlite.partial')
    if tmp.exists():tmp.unlink()
    start=time.monotonic()
    db=open_db(tmp)
    db.executescript(DDL)
    db.executemany('INSERT INTO metadata VALUES(?,?)',[('version',VERSION),('source_file',SOURCE),('source_sha256',sha)])
    sb=[];ab=[];mb=[]
    def flush():
        with db:
            db.executemany('INSERT INTO source VALUES(?,?,?,?,?,?,?,?)',sb)
            db.executemany('INSERT INTO assertion VALUES(?,?,?,?,?,?,?,?,?,?,?)',ab)
            db.executemany('INSERT INTO mention VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',mb)
        sb.clear();ab.clear();mb.clear()
    with gzip.open(src,'rb') as f:
        for i,r in enumerate(map(json.loads,f),1):
            ass,ments=collect(r)
            sb.append((r['asin'],i,r['title'],r['final_url'],r['fetched_at'],r['content_sha256'],r['status'],len(ass)))
            ab.extend(ass);mb.extend(ments)
            if i%10000==0:flush()
            if i%50000==0:print('extract',i,round(time.monotonic()-start),flush=True)
    flush()
    assert i==253059
    db.executescript('CREATE INDEX mention_asin ON mention(asin);CREATE INDEX assertion_asin ON assertion(asin);')
    print('mentions',db.execute('SELECT decision,COUNT(*) FROM mention GROUP BY decision').fetchall(),flush=True)
    db.close()
    tmp.replace(BASE)

LINK="""
CREATE TABLE single_movie(asin TEXT PRIMARY KEY REFERENCES source,movie_id TEXT NOT NULL);
CREATE INDEX single_movie_id ON single_movie(movie_id);
CREATE TABLE repeated_evidence(detail_mention TEXT PRIMARY KEY REFERENCES mention,byline_mention TEXT NOT NULL REFERENCES mention,
  rule TEXT NOT NULL);
INSERT INTO repeated_evidence
 SELECT max(CASE WHEN a.source_kind='detail_row' THEN m.mention_id END),
        max(CASE WHEN a.source_kind!='detail_row' THEN m.mention_id END),'same_asin_role_name_unique_in_both_templates'
 FROM mention m JOIN assertion a USING(assertion_id)
 WHERE m.decision='accepted_role'
 GROUP BY m.asin,m.role,m.normalized_name
 HAVING count(*)=2 AND sum(a.source_kind='detail_row')=1;
UPDATE mention AS m SET entry_key=b.entry_key
 FROM repeated_evidence e JOIN mention b ON b.mention_id=e.byline_mention
 WHERE m.mention_id=e.detail_mention;
CREATE TABLE person(person_id TEXT PRIMARY KEY,canonical_name TEXT NOT NULL,external_person_id TEXT,
    status TEXT NOT NULL,canonical_mention_id TEXT REFERENCES mention,entries INTEGER NOT NULL,
    missing_id_reason TEXT NOT NULL);
CREATE TABLE merge_decision(entry_key TEXT PRIMARY KEY,person_id TEXT NOT NULL REFERENCES person,
    decision TEXT NOT NULL,reason TEXT NOT NULL,score REAL,reference_entry TEXT,
    peers_json TEXT,check_count INTEGER NOT NULL,rule_version TEXT NOT NULL);
CREATE TABLE credit(asin TEXT NOT NULL REFERENCES source,person_id TEXT NOT NULL REFERENCES person,
    role TEXT NOT NULL CHECK(role IN ('actor','director','starring')),credit_order INTEGER,
    raw_name TEXT NOT NULL,mention_id TEXT PRIMARY KEY REFERENCES mention,assertion_id TEXT NOT NULL REFERENCES assertion);
CREATE TABLE movie_person(movie_id TEXT NOT NULL,person_id TEXT NOT NULL REFERENCES person,
    role TEXT NOT NULL,asin TEXT NOT NULL REFERENCES single_movie,credit_order INTEGER,
    source_count INTEGER,mention_id TEXT NOT NULL REFERENCES credit(mention_id),
    PRIMARY KEY(movie_id,person_id,role)) WITHOUT ROWID;
"""
VIEWS="""
CREATE INDEX credit_by_asin ON credit(asin);
CREATE INDEX credit_by_actor ON credit(person_id,role);
CREATE INDEX credits_by_movie_person ON movie_person(person_id,role);
CREATE INDEX person_name ON person(canonical_name);
CREATE INDEX merge_person ON merge_decision(person_id);
CREATE INDEX mention_loose ON mention(loose_key);
CREATE INDEX mention_initial ON mention(initial_key);
CREATE INDEX mention_entry ON mention(entry_key);
CREATE VIEW person_alias AS SELECT c.person_id,m.raw_name,m.normalized_name,m.mention_id,m.asin,m.parse_rule,
    m.entry_key,a.field_path FROM mention m JOIN credit c USING(mention_id) JOIN assertion a ON a.assertion_id=m.assertion_id;
CREATE VIEW movie_person_sources AS SELECT f.movie_id,c.* FROM single_movie f JOIN credit c USING(asin);
CREATE VIEW candidate_group AS SELECT loose_key,COUNT(DISTINCT entry_key) entries,COUNT(DISTINCT d.person_id) assigned
    FROM mention JOIN merge_decision d USING(entry_key) GROUP BY loose_key HAVING COUNT(DISTINCT entry_key)>1;
CREATE VIEW credit_lineage AS SELECT f.movie_id,c.asin,c.person_id,p.canonical_name,c.role,c.credit_order,
    a.order_basis,c.raw_name,m.normalized_name,m.parse_rule,m.mention_id,a.raw_label,a.raw_value,a.source_kind,
    a.field_path,s.source_line,s.url,s.content_sha256,s.fetched_at,d.decision,d.reason,d.score,
    d.reference_entry,d.peers_json,d.rule_version
    FROM credit c JOIN person p USING(person_id) JOIN mention m USING(mention_id)
    JOIN merge_decision d ON d.entry_key=m.entry_key JOIN assertion a ON a.assertion_id=c.assertion_id
    JOIN source s ON s.asin=c.asin LEFT JOIN single_movie f ON f.asin=c.asin;
"""
def inspect_name(k):
    w=k.split()
    return len(w)>1 and len(w[0])>1 and len(w[-1])>1 and len(k)>=6 and w[-1] not in SUFFIX

def link():
    OUT.mkdir(exist_ok=True,parents=True)
    tmp=HERE/'people.sqlite.partial'
    if tmp.exists():tmp.unlink()
    shutil.copyfile(BASE,tmp)
    db=open_db(tmp)
    assert db.execute("SELECT value FROM metadata WHERE key='version'").fetchone()[0]==VERSION
    db.executescript(LINK)
    db.execute('INSERT INTO metadata VALUES(?,?)',('link_version','2.4'))
    with sqlite3.connect(FILMS.resolve().as_uri()+'?mode=ro&immutable=1',uri=True) as movies:
        maps=dict(movies.execute("SELECT asin,movie_id FROM product_movie WHERE relation_type='single' ORDER BY asin"))
        assert len(maps)==movies.execute("SELECT COUNT(*) FROM product_movie WHERE relation_type='single'").fetchone()[0]>0
    db.executemany('INSERT INTO single_movie VALUES(?,?)',maps.items())
    db.execute('INSERT INTO metadata VALUES(?,?)',('film_sha256',digest(FILMS)))
    db.commit()
    print('Movie ASINs',len(maps),flush=True)
    groups=defaultdict(list)
    data={}
    profiles=defaultdict(dict)
    blocked=set()
    for key,a,loose,display,raw,role,mid in db.execute("""SELECT entry_key,asin,loose_key,normalized_name,raw_name,role,mention_id
             FROM mention WHERE decision='accepted_role' ORDER BY entry_key,mention_id"""):
        if key not in data:
            groups[loose].append(key)
            data[key]=[a,display,raw,mid,set(),loose]
            if loose in profiles[a]:blocked.add((a,loose))
            profiles[a][loose]=data[key][4]
        if mid==key:data[key][1:4]=[display,raw,mid]
        data[key][4].add(role)
    print('Entries',len(data),'groups',len(groups),'ambiguous',len(blocked),flush=True)
    # Co-credits must be separate, usable names with an overlapping role.
    eligible={key for key in groups if inspect_name(key)}
    def pair(k,l):
        a,n,_,_,roles,x=data[k]
        b,m,_,_,roles2,y=data[l]
        if a==b or x!=y or x not in eligible or not roles.intersection(roles2):return None
        if (a,x) in blocked or (b,y) in blocked:return None
        same_film=a in maps and maps[a]==maps.get(b)
        if not same_film and n.casefold()!=m.casefold():return None
        if not same_film and (len(profiles[a])<3 or len(profiles[b])<3):return None
        co=sorted(other for other,rs in profiles[a].items()
            if other!=x and other in eligible and (a,other) not in blocked and (b,other) not in blocked
            and other in profiles[b] and rs.intersection(profiles[b][other]))
        if same_film and co:return ('same_movie_role_and_peer',0.93,co)
        if len(co)>=2:return ('full_name_role_and_two_peers',0.90,co)
        return None
    persons=[];decisions=[]
    pid_by_key={}
    for loose,members in sorted(groups.items()):
        clusters=[]
        for k in members:
            for cluster in clusters:
                if all(pair(k,previous) for previous in cluster):
                    cluster.append(k)
                    break
            else:clusters.append([k])
        for cluster in clusters:
            anchor=cluster[0]
            pid=stable('p_',anchor)
            merged=len(cluster)>1
            # Prefer ordinary direct display spellings, then stable source order.
            selected=min(cluster,key=lambda k:(',' in data[k][2],not any(c.islower() for c in data[k][1]),k))
            persons.append((pid,data[selected][1],None,'context_matched' if merged else 'provisional',
                            data[selected][3],len(cluster),'no_verified_external_person_id'))
            for k in cluster:
                pid_by_key[k]=pid
                other=anchor if k!=anchor else cluster[-1]
                if merged:
                    rule,score,peers=pair(k,other)
                    dec='auto_merge'
                else:
                    rule='insufficient_context' if len(members)>1 else 'no_other_full_name'
                    if (data[k][0],loose) in blocked:rule='ambiguous_within_product'
                    dec='review' if len(members)>1 else 'provisional'
                    score=None;peers=[];other=None
                decisions.append((k,pid,dec,rule,score,other,json.dumps(peers,ensure_ascii=False),len(cluster)-1,VERSION))
    print('Person clusters',len(persons),flush=True)
    with db:
        db.executemany('INSERT INTO person VALUES(?,?,?,?,?,?,?)',persons)
        db.executemany('INSERT INTO merge_decision VALUES(?,?,?,?,?,?,?,?,?)',decisions)
        db.execute("""INSERT INTO credit SELECT m.asin,d.person_id,m.role,m.credit_order,m.raw_name,m.mention_id,m.assertion_id
            FROM mention m JOIN merge_decision d USING(entry_key) WHERE m.decision='accepted_role' """)
    del persons,decisions
    print('Indexing',flush=True)
    db.executescript(VIEWS)
    with db:
        db.execute("""INSERT INTO movie_person SELECT movie_id,person_id,role,asin,credit_order,n,mention_id
         FROM (SELECT *,count(*) OVER w AS n,row_number() OVER (PARTITION BY movie_id,person_id,role
               ORDER BY asin,credit_order,mention_id) AS rn FROM movie_person_sources
               WINDOW w AS (PARTITION BY movie_id,person_id,role)) WHERE rn=1""")
    print('Collecting decision examples',flush=True)
    samples(db,groups,data,pid_by_key,maps,pair)
    report(db)
    assert db.execute('PRAGMA foreign_key_check').fetchone() is None
    assert db.execute('PRAGMA quick_check').fetchone()==('ok',)
    db.close()
    tmp.replace(DB)
    print('People layer verified.',flush=True)

def samples(db,groups,data,pids,maps,pair):
    pools=defaultdict(list)
    initials=defaultdict(list)
    for loose,entries in sorted(groups.items()):
        ws=loose.split()
        if len(ws)>=2:
            initials[(ws[-1],ws[0][0])].append(entries[0])
        if len(entries)<2:continue
        byperson=defaultdict(list)
        for k in entries:byperson[pids[k]].append(k)
        if len(byperson)>1:pools['same_name_unresolved'].append((entries[0],next(k for k in entries if pids[k]!=pids[entries[0]])))
        for cluster in byperson.values():
            if len(cluster)<2:continue
            k=cluster[0]
            variant=next((l for l in cluster if norm(data[l][2])!=norm(data[k][2])),None)
            pools['spelling_variant' if variant else 'context_match'].append((k,variant or cluster[1]))
    for key,group in initials.items():
        if len(group)>1:
            alt=next((x for x in group if len(data[x][5].split()[0])==1),None)
            if alt:
                pools['initial_only'].append((alt,next(k for k in group if k!=alt)))
            else:pools['near_name'].append((group[0],group[1]))
    for a,items in itertools.groupby(sorted(data),lambda k:data[k][0]):
        for k,l in itertools.combinations(items,2):
            x=data[k][5].split();y=data[l][5].split()
            if x[-1]==y[-1] and len(x[-1])>=4 and x[0]!=y[0] and len(x[0])>=3 and len(y[0])>=3 and data[k][4]&data[l][4]:
                pools['separate_credits'].append((k,l))
                break
    for category,s in pools.items():
        s.sort(key=lambda kl:(-sum(data[k][0] in maps for k in kl),stable('v',str(kl))))
    labels=['pair_id','split','category','left_mention','right_mention','left_name','right_name','left_asin','right_asin',
            'left_movie','right_movie','left_person','right_person','decision','basis','source_peers','human_label','evidence','annotator']
    used=set()
    def pick(category,n,split):
        out=[]
        for k,l in pools[category]:
            if split=='example' and norm(data[k][2]).casefold()==norm(data[l][2]).casefold():continue
            if data[k][5] in used or data[l][5] in used:continue
            used.update((data[k][5],data[l][5]))
            a,b=data[k][0],data[l][0]
            decision='auto_merge' if pids[k]==pids[l] else ('do_not_merge' if a==b else 'review')
            basis='distinct_credits_same_source' if a==b else 'name_only_insufficient'
            peers=[]
            if decision=='auto_merge':basis,_,peers=pair(k,l)
            out.append((stable('pair_',k+'|'+l),split,category,data[k][3],data[l][3],data[k][2],data[l][2],
                a,b,maps.get(a),maps.get(b),pids[k],pids[l],decision,basis,' | '.join(peers),'','',''))
            if len(out)>=n:break
        return out
    examples=pick('spelling_variant',5,'example')+pick('separate_credits',5,'example')
    dev=pick('context_match',10,'development')+pick('near_name',10,'development')
    evaluation=[]
    for cat,n in [('spelling_variant',20),('context_match',25),('same_name_unresolved',25),('near_name',20),('initial_only',20),('separate_credits',10)]:
        evaluation+=pick(cat,n,'evaluation')
    if len(evaluation)<120:evaluation+=pick('same_name_unresolved',120-len(evaluation),'evaluation')
    for filename,rows in [('decision_examples.csv',examples),('evaluation.csv',evaluation+dev)]:
        with (OUT/filename).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(labels);w.writerows(rows)
    print('Sample pool',dict(Counter(r[2] for r in evaluation)),'examples',len(examples),flush=True)

def report(db):
    summary=dict(db.execute('SELECT * FROM metadata'))
    for table in ('source','assertion','mention','repeated_evidence','credit','merge_decision','person','single_movie','movie_person'):
        summary[table]=db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
    for name,sql in [
            ('mention_decisions','SELECT decision,count(*) FROM mention GROUP BY decision'),
            ('entry_decisions','SELECT decision,count(*) FROM merge_decision GROUP BY decision'),
            ('credit_roles','SELECT role,count(*) FROM credit GROUP BY role'),
            ('person_status','SELECT status,count(*) FROM person GROUP BY status'),
            ('movie_roles','SELECT role,count(*) FROM movie_person GROUP BY role'),
            ('movies_by_role','SELECT role,count(DISTINCT movie_id) FROM movie_person GROUP BY role')]:
        summary[name]=dict(db.execute(sql))
    for name,sql in [
            ('dual_role_entries','SELECT COUNT(*) FROM (SELECT entry_key FROM mention WHERE decision="accepted_role" GROUP BY entry_key HAVING COUNT(DISTINCT role)>1)'),
            ('movies_with_credits','SELECT COUNT(DISTINCT movie_id) FROM movie_person'),
            ('movie_source_rows','SELECT sum(source_count) FROM movie_person'),
            ('products_with_credits','SELECT COUNT(DISTINCT asin) FROM credit'),
            ('clusters_with_variants','SELECT COUNT(*) FROM (SELECT person_id FROM credit GROUP BY person_id HAVING COUNT(DISTINCT raw_name)>1)'),
            ('missing_explicit_leads','SELECT COUNT(DISTINCT movie_id) FROM single_movie WHERE movie_id NOT IN (SELECT movie_id FROM movie_person WHERE role="starring")')]:
        summary[name]=db.execute(sql).fetchone()[0]
    assert summary['mention_decisions']['accepted_role']==summary['credit']
    assert summary['movie_source_rows']==db.execute('SELECT COUNT(*) FROM movie_person_sources').fetchone()[0]
    assert db.execute('SELECT COUNT(*) FROM credit_lineage WHERE field_path IS NULL OR source_line IS NULL OR content_sha256 IS NULL').fetchone()[0]==0
    assert db.execute('SELECT sum(accepted_count) FROM assertion').fetchone()[0]==summary['credit']
    assert summary['source']==253059
    print(summary,flush=True)
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n',encoding='utf8')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('command',choices=['extract','link'])
    args=ap.parse_args()
    if args.command=='extract':extract()
    else:link()
