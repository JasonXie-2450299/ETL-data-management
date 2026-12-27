"""Execute every example against the actual review views and verify row counts."""
from contextlib import closing
import json
from build_review import DEFAULT,HERE,ensure
from read_review import open_db

def check(out=DEFAULT):
    rows=[]
    with closing(open_db(out/'reviews.sqlite')) as c:
        for query in (HERE/'examples.sql').read_text(encoding='utf8').strip().split(';'):
            if query.strip():
                size=len(c.execute(query).fetchall())
                ensure(size>0,'No rows returned by '+query)
                rows.append(size)
        stats={k:c.execute('SELECT count(*) FROM '+k).fetchone()[0] for k in ('review','review_reassembled','review_clean')}
    ensure(stats=={'review':7911696,'review_reassembled':7911684,'review_clean':7844476},stats)
    (out/'query_test.json').write_text(json.dumps(dict(counts=stats,examples_row_counts=rows),indent=2),encoding='utf8')
    print(stats)

if __name__=='__main__':check()
