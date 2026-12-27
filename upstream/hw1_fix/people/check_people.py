"""Sanity tests and full-database relational checks, plus human-labelled pair scoring."""
from people import DB,FILMS,OUT,collect,digest,parse_name,parse_tokens,sqlite3,csv,json,Path
import sys

def check():
    assert parse_name('Burton, LeVar','inverted','x')[0]=='LeVar Burton'
    assert parse_tokens('Smith, William, Cohen, Joel','detail_row')[0][1]=='ambiguous_list'
    assert len(parse_tokens('Tom Hanks, Meg Ryan','detail_row'))==2
    assert parse_name('Various','single','x')[3]=='placeholder'
    assert parse_name('Classic Pictures','single','x')[3]=='group_or_non_person'
    assert parse_name('Test Actor & Jane Doe','single','x')[3]!='accepted_role'
    dummy={'source':'explicit_multiple_role_label','raw_value':'Alice Example',
           'raw_label':'(Actor, Director)','value_locator':{'value':'span:nth-of-type(3) > a:nth-of-type(1)'}}
    row={'title':'Test title','asin':'TEST000001','status':'success',
         'field_candidates':{'actor':[dummy],'director':[dummy]}}
    _,m=collect(row)
    assert len(m)==2 and m[0][-1]==m[1][-1] and {r[3] for r in m}=={'actor','director'} and m[0][4]==3
    row['status']='parse_failed'
    assert collect(row)==([],[])
    row['status']='success'
    row['field_candidates']={'actor':[{'source':'detail_row','raw_label':'Starring','raw_value':'Alice Example'}]}
    assert collect(row)[1][0][3]=='starring'
    with sqlite3.connect(DB.resolve().as_uri()+'?mode=ro&immutable=1',uri=True) as db:
        assert db.execute('PRAGMA foreign_key_check').fetchone() is None
        assert db.execute("SELECT value FROM metadata WHERE key='film_sha256'").fetchone()[0]==digest(FILMS)
        assert db.execute("""SELECT count(*) FROM repeated_evidence r
               JOIN credit c ON c.mention_id=r.byline_mention JOIN credit d ON d.mention_id=r.detail_mention
               WHERE c.asin<>d.asin OR c.role<>d.role OR c.person_id<>d.person_id""").fetchone()[0]==0
        assert db.execute("""SELECT count(*) FROM (SELECT person_id FROM credit c JOIN mention m USING(mention_id)
               GROUP BY c.person_id HAVING COUNT(DISTINCT loose_key)>1 OR COUNT(DISTINCT entry_key)<>COUNT(DISTINCT c.asin))""").fetchone()[0]==0
        assert db.execute("""SELECT count(*) FROM merge_decision WHERE decision='auto_merge' AND
                  (reference_entry IS NULL OR check_count<1 OR json_array_length(peers_json)<1
                   OR (reason='full_name_role_and_two_peers' AND json_array_length(peers_json)<2))""").fetchone()[0]==0
        assert db.execute("""SELECT count(*) FROM credit c JOIN source s ON s.asin=c.asin
                              WHERE s.status!='success' OR c.role='starring'""").fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM movie_person WHERE source_count<1').fetchone()[0]==0
        assert db.execute("""SELECT count(*) FROM (SELECT p.movie_id,p.person_id,p.role
            FROM movie_person p EXCEPT SELECT movie_id,person_id,role FROM movie_person_sources)""").fetchone()[0]==0
        assert db.execute("""SELECT count(*) FROM (SELECT movie_id,person_id,role
            FROM movie_person_sources EXCEPT SELECT movie_id,person_id,role FROM movie_person)""").fetchone()[0]==0
        examples=list(csv.DictReader((OUT/'decision_examples.csv').read_text(encoding='utf-8-sig').splitlines()))
        assert sum(r['decision']=='auto_merge' for r in examples)==5
        assert sum(r['decision']=='do_not_merge' for r in examples)==5
        pairs=list(csv.DictReader((OUT/'evaluation.csv').read_text(encoding='utf-8-sig').splitlines()))
        assert sum(r['split']=='evaluation' for r in pairs)>=100
        assert len({r['pair_id'] for r in pairs})==len(pairs)
        dev={r[k] for r in examples+pairs if r['split']!='evaluation' for k in ('left_person','right_person')}
        ev={r[k] for r in pairs if r['split']=='evaluation' for k in ('left_person','right_person')}
        assert not dev.intersection(ev)
    print('Role parsing, external references, repeated evidence, cluster, movie membership and held-out tests passed.')

def evaluate(path):
    # Adapted from task5/evaluate.py. Keep the generated prediction and split.
    with (OUT/'evaluation.csv').open(encoding='utf-8-sig',newline='') as f:
        expected={r['pair_id']:r for r in csv.DictReader(f) if r['split']=='evaluation'}
    counts={'tp':0,'fp':0,'tn':0,'fn':0}
    labelled=set()
    with path.open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            if r['split']!='evaluation':continue
            source=expected[r['pair_id']]
            if r['pair_id'] in labelled or any(r[k]!=source[k] for k in ('left_mention','right_mention','decision')):
                raise ValueError('Duplicated or modified evaluation pair')
            label=r['human_label'].strip()
            if not label:continue
            if label not in ('same','different') or not r['annotator'].strip() or not r['evidence'].strip():
                raise ValueError('Use same/different with evidence and annotator')
            labelled.add(r['pair_id'])
            positive=source['decision']=='auto_merge'
            counts[('t' if positive==(label=='same') else 'f')+('p' if positive else 'n')]+=1
    tp=counts['tp'];p=tp+counts['fp'];r=tp+counts['fn']
    coverage=len(labelled)/len(expected)
    print(json.dumps(dict(**counts,labelled=len(labelled),coverage=coverage,precision=tp/p if p else None,
          recall=tp/r if r else None,f1=2*tp/(p+r) if p and r else None,
          review_rate=sum(e['decision']=='review' for e in expected.values())/len(expected)),indent=2))

if __name__=='__main__':
    if not __debug__:raise SystemExit('Do not suppress assertions')
    if len(sys.argv)==1:check()
    evaluate(Path(sys.argv[1]) if len(sys.argv)>1 else OUT/'evaluation.csv')
