"""Read-only A4 regression on two loaded SQLite releases.

Run from member_a with python tests/test_qa_releases.py --db-dir var.
The source databases are opened with mode=ro. Only transaction-local TEMP
copies are mutated. For the largest table, only the UTC check's fields are copied.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from db import ROOT, VERSION, SQLite, split_sql
from qa import check_scope


CASES = [
    ('missing_page', 'product_page',
     'UPDATE product_page SET fetch_status=NULL WHERE asin=(SELECT min(asin) FROM product_page)'),
    ('wrong_product_count', 'dim_movie',
     """INSERT INTO dim_movie (work_id,imdb_id,title,release_year,date_precision,
        cluster_count,product_count,review_count) VALUES ('qa_absent','qa_absent','qa_absent',2000,'year',1,1,0)"""),
    ('wrong_edition_rating', 'dim_edition',
     """UPDATE dim_edition SET dedup_avg_score=NULL
        WHERE asin=(SELECT min(asin) FROM dim_edition WHERE dedup_valid_count>0)"""),
    ('invalid_review_utc', 'fact_review',
     """UPDATE fact_review SET time_unix=time_unix+1
        WHERE record_number=(SELECT min(record_number) FROM fact_review)"""),
    ('audit_count_error', 'scope_audit', "DELETE FROM scope_audit WHERE category='movie'"),
    ('hp_conflict', 'hp_evidence',
     """UPDATE hp_evidence SET fetch_status='failed',source_snapshot=NULL
        WHERE asin=(SELECT min(asin) FROM hp_evidence WHERE category='movie')"""),
]


def verify(db, edition):
    release, = db.sql('SELECT * FROM dw_release')
    expected = VERSION if edition == 'v1' else VERSION + '-sample'
    if release['version_id'] != expected or release['stage'] not in ('baseline', 'optimized'):
        raise ValueError('Incorrect or unfinished release: ' + edition)
    check_scope(db, edition)
    checks, queries, negative = {}, {}, {}
    for query in split_sql((ROOT / 'sql/03_checks.sql').read_text(encoding='utf8')):
        (name, n), = db.sql(query)[0].items()
        if n != 0:
            raise AssertionError((edition, name, n))
        checks[name], queries[name] = n, query
    for name, table, mutation in CASES:
        db.sql('BEGIN')
        try:
            columns = 'record_number,time_unix,review_time_utc,day_id' if table == 'fact_review' else '*'
            db.sql(f'CREATE TEMP TABLE {table} AS SELECT {columns} FROM main.{table}')
            db.sql(mutation)
            injected = db.sql(queries[name])[0][name]
        finally:
            db.sql('ROLLBACK')
        after = db.sql(queries[name])[0][name]
        if (injected, after) != (1, 0):
            raise AssertionError((edition, name, injected, after))
        negative[name] = dict(injected=injected, after_rollback=after)
    return dict(release=release, checks=checks, scope_by_category='passed', temporary_overlay=negative)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db-dir', type=Path, default=ROOT / 'var')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.output and args.output.suffix.lower() != '.json':
        parser.error('Output must be a JSON file.')
    report = {}
    for edition in ('sample', 'v1'):
        db = SQLite(args.db_dir / (edition + '.sqlite'), write=False)
        try:
            report[edition] = verify(db, edition)
        finally:
            db.close()
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(rendered, encoding='utf8')
    print(rendered)
