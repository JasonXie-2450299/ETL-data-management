"""Read the existing ETL integration databases without re-running classification or person resolution."""
from release_base import *
import io
CATEGORIES=('movie','tv','non_movie','collection','other','pending')
AUDIT='category product_count raw_reviews valid_reviews dedup_reviews quarantine_reviews'.split()
PAGE='asin work_id original_url final_url status http_status attempts fetched_at content_sha256 source_snapshot source_line snapshot_verified'.split()
EVIDENCE='asin title category work_id movie_id edition_id status http_status original_url final_url fetched_at content_sha256 source_snapshot source_line snapshot_verified match_reason match_evidence'.split()
POTTER='work_id title release_year version_count page_count success_count snapshot_refs verified_snapshots review_count'.split()
DETAILED='asin initial_category category reason status local_movie_id work_id raw_reviews valid_reviews dedup_reviews quarantine_reviews'.split()
def classify(initial,match,reason,held,has_work):
    if has_work:return 'movie','movie_id_verified'
    if initial=='movie':
        if match=='type_conflict':return ('tv' if reason.startswith('supported_tv') else 'other'),reason
        return 'pending',('review_precedes_year_by_over_one_year' if held else match+'_'+reason)
    return dict(series='tv',concert_other='other',non_movie='non_movie',collection='collection',pending='pending')[initial],'initial_'+initial
def publish_counts(dest,records):
    tab=defaultdict(Counter)
    target=dest/'product_audit.csv.gz'
    tmp=target.with_suffix('.gz.pending')
    stamp=0
    if target.is_file():
        with target.open('rb') as src:stamp=int.from_bytes(src.read(8)[4:8],'little')
    with tmp.open('wb') as raw, gzip.GzipFile(filename=target.name,fileobj=raw,mode='wb',compresslevel=2,mtime=stamp) as archive, io.TextIOWrapper(archive,encoding='utf8',newline='') as f:
        w=csv.writer(f);w.writerow(DETAILED)
        for record in records:
            w.writerow(record)
            a=tab[record[2]]
            a['product_count']+=1
            for label,n in zip(AUDIT[2:],record[-4:]):
                a[label]+=n
    if target.is_file():
        require(digest(target)==digest(tmp),'Audit content or compression changed. Start a separate release.')
    tmp.replace(target)
    data=[[k,*[tab[k][f] for f in AUDIT[1:]]] for k in CATEGORIES]
    write_csv(dest/'audit.csv',AUDIT,data)
    if dest==V1:
        require([sum(row[j] for row in data) for j in range(1,6)]==[253059,7911684,7849510,7844476,62174],data)
    print(dest.name,'audit',data,flush=True)
def get_inventory(c,ed):
    stats={r[0]:tuple(r[1:]) for r in c.execute('select asin,review_count,valid_count,dedup_valid_count,quarantine_count from r.asin_stats')}
    local={r[0]:tuple(r[1:]) for r in c.execute("""select x.asin, m.movie_id,m.match_status,m.match_reason,m.imdb_id,
                m.earliest_review_time is not null and m.release_year>cast(substr(m.earliest_review_time,1,4) as integer)+1
                from main.mapping x join main.movie m using(movie_id)""")}
    identity={r[0] for r in c.execute('select asin from p.source')}
    require(identity==stats.keys(),'incompatible product sets')
    broad={};hp={}
    for asin,cat,status,title,rule in c.execute('select asin,category,status,title,reason from f.product'):
        w=ed[asin]['work_id'] if asin in ed else None
        mid,ms,mr,iid,hold=local.get(asin,(None,None,None,None,None))
        expected='imdb:'+iid if ms=='matched' and iid and not hold else None
        require(expected==w and ((cat=='movie')==(mid is not None)),asin)
        if w:require(ms=='matched' and status=='success' and ed[asin]['movie_id']==mid,asin)
        group,why=classify(cat,ms,mr,hold,w)
        if cat!='movie':why=rule
        row=(asin,cat,group,why,status,mid,w,*stats.pop(asin))
        broad[asin]=row
        if 'harry potter' in (title or '').casefold() or w in HP:hp[asin]=row
    require(len(broad)==253059 and len(hp)==106 and not stats,'unexpected inventory')
    publish_counts(V1,[broad[a] for a in sorted(broad)])
    publish_counts(SAMPLE,[hp[a] for a in sorted(hp)])
    return broad,hp
def release_evidence(c,ed,hp,all_items):
    refs=FULL/'products/products_with_candidates.jsonl.gz'
    require(digest(refs)==json_data(FULL/'manifest.json')['files']['products/products_with_candidates.jsonl.gz']['sha256'],'source products')
    urls={}
    for i,src in enumerate(map(json.loads,gzip.open(refs,'rb')),1):
        a=src['asin']
        require(all_items[a][4]==src['status'],a)
        if a not in ed and a not in hp:continue
        require(a not in urls,a)
        src['source_line']=i
        src['work_id']=ed[a]['work_id'] if a in ed else None
        src['snapshot_verified']=0
        if a in ed:
            edition=ed[a]
            require(src['http_status']==200 and src['status']=='success' and set(src['observed_asins'])=={a},a)
            require(src['details_asin']==a and src['details_sha256']==src['content_sha256']==edition['source_sha256'],a)
            require(i==int(edition['source_line']) and src['final_url']==edition['url'] and src['fetched_at']==edition['fetched_at'],a)
        urls[a]={k:src[k] for k in PAGE}
    require(i==253059 and len(urls)==len(set(ed)|set(hp)),'page rows')
    # The original HTML archive is deliberately absent in this source package.
    for dest in (V1,SAMPLE):
        write_csv(dest/'product_page.csv',PAGE,[urls[a] for a in sorted(ed) if dest==V1 or ed[a]['work_id'] in HP])
    evidence=[]
    for a in sorted(hp):
        _,cat,group,reason,status,mid,w,*_=hp[a]
        edition,title,rule,raw,line,sh=c.execute('select edition_id,title,reason,classification_evidence,source_line,source_sha256 from f.product where asin=?',(a,)).fetchone()
        require(sh==urls[a]['content_sha256'] and line==urls[a]['source_line'],a)
        ev={'initial_category':cat,'initial_reason':rule,'source_evidence':json.loads(raw),'snapshot_state':'reference_only'}
        if mid:
            ev['local_mapping']=json.loads(c.execute('select evidence from main.mapping where asin=?',(a,)).fetchone()[0])
            ev['candidate_selection']=dict(c.execute('select match_status,match_reason,release_year,earliest_review_time from main.movie where movie_id=?',(mid,)).fetchone())
            ev['imdb_candidates']=[dict(r) for r in c.execute('select imdb_id,imdb_type,raw_title,start_year,runtime,source_row,crew_row,reason,status,evidence from main.title_candidate where movie_id=? order by imdb_id',(mid,))]
            for r in ev['imdb_candidates']:r['evidence']=json.loads(r['evidence'])
        if w:
            require(w in HP,a)
            reason=ev['candidate_selection']['match_reason']
        evidence.append(urls[a] | dict(title=title,category=group,movie_id=mid,edition_id=edition,match_reason=reason,match_evidence=canonical(ev)))
    works={r['work_id']:r for r in rows(V1/'movies.csv')}
    data=[]
    for w in HP:
        items=[r for r in evidence if r['work_id']==w]
        m=works[w]
        record=[w,m['title'],m['release_year'],len(set(r['edition_id'] for r in items)),len({r['asin'] for r in items}),
                sum(r['status']=='success' for r in items),sum(bool(r['source_snapshot']) for r in items),
                sum(r['snapshot_verified'] for r in items),int(m['review_count'])]
        require(record[3]==record[4]==record[5]==int(m['product_count']),w)
        data.append(record)
    require(sum(x[4] for x in data)==20 and sum(x[-1] for x in data)==8285 and data[0][4]==2,'Potter stats')
    for dest in (V1,SAMPLE):
        write_csv(dest/'harry_potter_evidence.csv',EVIDENCE,evidence)
        write_csv(dest/'harry_potter.csv',POTTER,data)
    print('Exported HP',len(evidence),'candidates and',len(data),'verified works',flush=True)
def run():
    ed={x['asin']:x for x in rows(V1/'product_edition.csv')}
    c=connect()
    broad,hp=get_inventory(c,ed)
    release_evidence(c,ed,hp,broad)
    c.close()
if __name__=='__main__':run()
