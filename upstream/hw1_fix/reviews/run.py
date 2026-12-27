"""Run the local review branch. Build and audit failures propagate to the parent workflow."""
from pathlib import Path
import argparse
from build_review import DEFAULT,FULL,HERE,build,trace,sha
from audit_reviews import audit
from verify_lines import verify
from query_test import check

def run(out=DEFAULT,deep=True):
    try:
        build(out)
        audit(out)
        check(out)
        if deep:
            verify(out,FULL)
        for name in ['read_review.py','README.md','examples.sql']:
            target=out/name
            if target.resolve()!=(HERE/name).resolve():
                target.write_bytes((HERE/name).read_bytes())
        trace('PASS',sha(out/'reviews.sqlite'))
    except BaseException as exc:
        trace('FAILED',type(exc).__name__,str(exc))
        raise

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,default=DEFAULT)
    p.add_argument('--skip-full-locator-test',action='store_true',help='Skip the separate line-by-line valid-file audit.')
    a=p.parse_args()
    run(a.out,not a.skip_full_locator_test)
