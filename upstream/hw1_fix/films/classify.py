"""Rebuild the Task 3-4 layers from MoviesDW_Full, Python >=3.11, no external dependencies."""
from stage import (DB,HERE,OUT,FULL,COUNTS,PACK,TASK3,TASK4,stage,dumps,decide,ratio,sha,normalize_title,verify)
from pathlib import Path
from collections import defaultdict,Counter
from datetime import datetime,timezone
from itertools import combinations
import sqlite3, re, unicodedata as ud, hashlib, csv, json, os, sys

V='HW1.film.2.1'
def code(prefix,txt):
    return prefix+'_'+hashlib.sha256(txt.encode()).hexdigest()[:22]
def regex(s):return re.compile(s,re.I)
BY_YEAR=regex(r'[\[(]\s*((?:18[89]|19\d|20[012])\d)\s*[\])]')
BRACK=regex(r'\(([^()]{1,100})\)|\[([^\[\]]{1,100})\]')
MEDIA=regex(r'\b(?:HD[- ]?DVD|DVD|Blu[- ]?ray|VHS|Laserdisc|4K UHD|Ultra HD|UMD|Digital Copy|Video CD|Betamax)\b')
CUT=regex(r"\b(?:director['’]?s cut|extended (?:edition|cut|version)|theatrical (?:cut|version)|unrated|uncut|restored|remastered|final cut|redux|special edition)\b")
REG=regex(r'\bregion[- ]?(?:[0-9]|[ABC]|free|all)\b')
SUB=regex(r'\b(?:[a-z]+[ -])?subtitl(?:e[sd]?|ing)\b')
SUFFIX=regex(r"(?i)(?:\s*[-:,]\s*|\s+)(?:(?:two|one|three|single|\d)[ -]?disc\s+)?(?:special edition|collector['’]?s edition|limited edition|(?:wide|full)[ -]?screen(?: edition)?|blu[- ]?ray|vhs|dvd|hd dvd|digital copy|blu[- ]?ray \+ dvd|unrated(?: edition)?|4K UHD)$")
DROP=regex(r"\b(?:vhs|dvd|hd dvd|blu[- ]?ray|laserdisc|4K|ultra hd|UHD|UMD|betamax|edition|digital copy|restored|remastered|director['’]?s cut|full[ -]?screen|wide[ -]?screen|uncut|unrated|region\s*\d+|import|subtitled|dubbed|steelbook|slim case|snap case|NTSC|PAL|disc set)\b")
SERIES=regex(r"\b(?:seasons?\s*(?:\d|[ivx]+\b|one\b|two\b|three\b|four\b|five\b|six\b|seven\b|eight\b|nine\b|ten\b)|(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|final|complete|\d+(?:st|nd|rd|th))\s+season|(?:tv|television|complete|animated|original|entire)\s+(?:mini[- ]?)?series|series\s+(?:\d+|[ivx]+\b|one\b|two\b|three\b)|episodes?\s*(?:#\s*)?\d+|\d+\s+episodes|mini[- ]?series|TV shows?|TV specials?)\b")
BUNDLE=regex(r"\b(?:(?:triple|double|quadruple|quad|two|three|four|\d+)[- ]+(?:movies?|films?|features?)(?:\s+(?:pack|set|collection))?|(?:movies?|films?)\s*(?:collection|box[- ]?set|trilogy)|(?:complete |original |motion picture |the )?trilogy|quadrilogy|anthology|multi[- ]?(?:feature|movie)|dual feature|[0-9]+[- ](?:disc|dvd) collector.?s set of)\b")
OTHER=regex(r'\b(?:live in concert|in concert|live at (?:the|[A-Z])|concert tour|workout|workouts|aerobics|pilates|cardio|prenatal yoga|yoga for|yoga workout|learn to play|how to play|instructional video|guitar lessons?|fitness program|guided meditation|wrestlemania|ultimate fighting championship)\b')
NON=regex(r'\b(?:audiobooks?|audio books?|paperback|hardcover|kindle edition|video game software|cd[- ]rom|audio cd|music cd|soundtrack album|original motion picture soundtrack)\b')
TVGEN=regex(r'\b(?:television|tv|sitcoms?|tv shows?|tv series)\b')
OTHERGEN=regex(r'\b(?:music videos?|concerts?|exercise|fitness|pilates|yoga|stand[- ]up|wrestling|guitar instruction|educational|instructional|performing arts|rock[- ]music)\b')
NONGEN=regex(r'\b(?:video games?|audiobooks?|software|books|music albums?)\b')
FILMGEN=regex(r'\b(?:drama|romance|comedy|comedies|science fiction|sci[- ]?fi|westerns?|horror|feature|thrillers?|fantasy|suspense|mystery|action|adventure|war|crime|documentary|cult movies|bollywood|musicals?)\b')
FILMTYPE=regex(r'\b(?:feature(?: film)?|blu[- ]?ray movie|dvd movie|motion picture|feature length|movies?)\b')
SUSPECT=regex(r'\b(?:vol(?:ume)?s?\.?\s*[\dixv]+|episodes?|seasons?|series|collection|box[- ]?set|best of|specials?|show|compilation|sampler|TV|television|live from|concert|yoga|pilates|fitness|tutorial|training|how to|lessons?|karaoke|ufc|wwe|wwf|workout|opera|disc \d+|tape \d+|interviews?)\b')
OTHERWEAK=regex(r'\b(?:sports|special interests?|classical|performance|rock|jazz|dance|anime|exercise|fitness|music|opera|self help|instruction|tutorial)\b')
NAMEBAD=regex(r'\b(?:various|variety|unknown|not provided|not available|unavailable|uncredited|unidentified|unclear|none|studio|studios|production|productions|pictures|cinema|video|entertainment|disc|films|presents|feature|company|inc|llc|team|artists|director|amazon|collection|broadcasting|assorted|actor|actress|host|cast|several|documentary)\b')
DUR=regex(r'(?:(\d+)\s*(?:hours?|hrs?|h))?(?:\s*(?:and)?\s*(\d+)\s*(?:minutes?|mins?|m))?')
NONS=re.compile(r'[^\w]+')
def words(x):
    return ' '.join(NONS.sub(' ',x.casefold()).split())
def accent(x):
    return ''.join(ch for ch in ud.normalize('NFKD',x) if not ud.combining(ch))
def minutes(values):
    times=set()
    for raw in values:
        m=DUR.fullmatch(raw.strip())
        if m:
            value=60*int(m[1] or 0)+int(m[2] or 0)
            if value:times.add(value)
    return next(iter(times)) if len(times)==1 else None
def names(values):
    keys=set()
    for value in values:
        for group in re.split(r'[;|]|\s+&\s+',value):
            pieces=[s.strip() for s in group.split(',')]
            if len(pieces)==2 and all(len(s.split())==1 for s in pieces):
                tokens=[pieces[1]+' '+pieces[0]]
            elif len(pieces)>1 and not all(len(s.split())>=2 for s in pieces):
                continue
            else:tokens=pieces
            for token in tokens:
                if not token or NAMEBAD.search(token) or any(c in token for c in ('�','/','(',')','*','?')):continue
                k=words(accent(token))
                if not (2<=len(k.split())<=5 and len(k)>=5 and sum(len(a)>1 for a in k.split())>=2):continue
                if any(c.isdigit() for c in k):continue
                keys.add(k)
    return sorted(keys)
def edition_and_title(raw,fields):
    # Protect subtitles that the old Amazon HTML-title parser treated as a credit list.
    t=ud.normalize('NFKC',raw).replace(' : ',': ')
    hints=sorted(set(BY_YEAR.findall(t)))
    t=BY_YEAR.sub(' ',t)
    t=BRACK.sub(lambda m:' ' if DROP.search(m[0]) else m[0],t)
    clean,_,_=normalize_title(t)
    for _ in range(4):
        clean=SUFFIX.sub('',clean.strip(' \t,;:–-')).strip()
    clean=clean or raw
    key=words(clean.replace('&',' and ').replace("’","'").replace("'",""))
    if not key:key=raw.strip().casefold()
    medium=' | '.join([raw]+fields.get('format',[]))
    vals=lambda rx,s:list(dict.fromkeys(m.group().strip() for m in rx.finditer(s)))
    return clean,key,hints,vals(MEDIA,medium),vals(REG,medium),vals(CUT,medium),vals(SUB,' | '.join(fields.get('format',[])+[raw]))
def category(title,g,directors,actors,dur,fmt):
    signals=[]
    def signal(cat,name,m):
        if m:signals.append({'category':cat,'rule':name,'match':m.group()})
    signal('series','series_title',SERIES.search(title))
    signal('series','series_genre',TVGEN.search(g))
    signal('collection','bundle_title',BUNDLE.search(title))
    signal('non_movie','non_movie_title',NON.search(title))
    signal('non_movie','non_movie_genre',NONGEN.search(g))
    signal('concert_other','performance_genre',OTHERGEN.search(g))
    signal('concert_other','performance_title',OTHER.search(title))
    # TV sets retain their TV identity. Do not treat a DVD-only/box-set tag as proof.
    if any(s['category']=='series' for s in signals):
        if all(s['category'] in ('series','collection') for s in signals):return 'series','explicit_tv',signals
    if signals:
        cat,rule=decide(signals)
        if cat=='待确认': return 'pending',rule,signals
        return cat,signals[0]['rule'],signals
    strong=FILMGEN.search(g)
    explicit=FILMTYPE.search(g)
    if SUSPECT.search(title) or re.search(r'\s+/\s+| /[A-Z]|[A-Za-z]/[A-Z][a-z]',title) or re.search(r'box[- ]?set',fmt,re.I):
        return 'pending','ambiguous_set_episode_or_topic',[]
    if not strong and OTHERWEAK.search(g):return 'pending','ambiguous_genre',[]
    if dur and not (60<=dur<=220):return 'pending','runtime_outside_feature_window',[]
    if len(directors)>3:return 'pending','many_director_credits',[]
    if explicit and (directors or (len(actors)>=2 and dur)):return 'movie','film_type_plus_credits',[explicit.group()]
    if strong and directors and actors and (dur or len(actors)>=2):
        return 'movie','film_genre_director_cast_plus',[strong.group()]
    if directors and len(actors)>=2 and dur and 70<=dur<=210:
        return 'movie','director_two_cast_feature_length',[]
    return 'pending','insufficient_subject_evidence',[]

DDL="""
pragma foreign_keys=on;
create table product(
 asin text primary key,edition_id text unique not null,title text,normalized_title text,category text not null
 check(category in ('movie','non_movie','series','collection','concert_other','pending')),reason text not null,status text not null,
 format text,language text,subtitles text,region_code text,cut text,publisher text,product_release_date text,
 medium text,clean_title text,title_year_hints text,raw_genres text,director_keys text,actor_keys text,runtime_minutes int,
 classification_evidence text not null,source_line integer not null unique,source_sha256 text,url text,fetched_at text,
 source_round text,review_count int,valid_count int,collection_reason text,
 check(category!='movie' or status='success'));
create table movie(movie_id text primary key,title text not null,normalized_title text not null,
 source_asin text not null references product(asin),member_count integer not null,cluster_status text not null,
 original_title text,original_language text,missing_reason text,alias_titles text);
create table product_movie(asin text references product(asin),movie_id text references movie(movie_id),
 relation_type text not null,evidence text not null,primary key(asin,movie_id));
create table merge_decision(decision_id text primary key,asin_a text references product(asin),asin_b text references product(asin),
 decision text not null,reason text not null,confidence real,rule_version text not null,evidence_json text not null,
 check(asin_a<asin_b), unique(asin_a,asin_b));
create table mapping_history(run_id text not null,asin text references product(asin),movie_id text references movie(movie_id),reason text,primary key(run_id,asin,movie_id));
create table metadata(key text primary key,value text);
"""
def arr(v):return dumps(v) if v else None
def mkrow(r):
    f=json.loads(r['fields'])
    t=r['title']
    d=names(f.get('director',[]))
    c=names(f.get('actor',[]))
    g=f.get('genre',[])
    duration=minutes(f.get('duration',[]))
    if t:
        clean,key,hints,medium,region,cut,subs=edition_and_title(t,f)
        cat,rule,signals=category(t,', '.join(g).replace('_',' '),d,c,duration,' | '.join(f.get('format',[])))
    else:
        clean=key=hints=medium=region=cut=subs=None
        cat,rule,signals='pending','no_verified_product_page',[]
    ev=dumps({'rule':rule,'version':V,'signals':signals,'n_directors':len(d),'n_cast':len(c),
              'runtime_minutes':duration,'source_row':r['line']})
    return (r['asin'],'ed_'+r['asin'],t,key,cat,rule,r['status'],arr(f.get('format')),arr(f.get('language')),
        arr(subs),arr(region),arr(cut),None,arr(f.get('product_release_date')),arr(medium),clean,arr(hints),arr(g),
        arr(d),arr(c),duration,ev,r['line'],r['sha'],r['url'],r['fetched_at'],r['source_round'],r['review_count'],
        r['valid_count'],r['reason'])
def write_products(db):
    src=sqlite3.connect(stage().as_uri()+'?mode=ro&immutable=1',uri=True)
    src.row_factory=sqlite3.Row
    db.executescript(DDL)
    db.execute('begin')
    for n,r in enumerate(src.execute('select * from candidates order by rowid'),1):
        row=mkrow(r)
        db.execute('insert into product values ('+','.join('?'*len(row))+')',row)
        if n%50000==0:print('Classified',n,flush=True)
    db.executescript("""create index product_title on product(normalized_title);create index product_cat on product(category);""")
    src.close()
    db.commit()
    print('Categories:',list(db.execute('select category,count(*) from product group by 1')),flush=True)
def partial():
    HERE.mkdir(exist_ok=True,parents=True)
    tag=sha(Path(__file__))[:12]
    temp=HERE/('base_'+tag+'.sqlite')
    if temp.exists():
        con=sqlite3.connect(temp)
        if con.execute("select name from sqlite_master where name='product_cat'").fetchone():
            con.close()
            return temp
        con.close()
        raise RuntimeError('incomplete process: '+temp.name)
    db=sqlite3.connect(temp)
    db.execute('pragma synchronous=off')
    db.execute('pragma journal_mode=memory')
    db.execute('pragma cache_size=-100000')
    write_products(db)
    db.close()
    return temp
if __name__=='__main__': print(partial())
