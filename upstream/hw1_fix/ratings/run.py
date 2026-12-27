"""Recompute or resume all movie facts, then re-read the detail and publish the reconciled CSV."""
from export import DEFAULT,HERE,prepare,trace
from summarize import check
import argparse
from pathlib import Path

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--base',type=Path,default=DEFAULT)
    p.add_argument('--check-only',action='store_true')
    args=p.parse_args()
    out=args.base/'analysis'
    try:
        if not args.check_only:
            prepare(args.base,out)
        check(args.base)
        (out/'README.md').write_bytes((HERE/'README.md').read_bytes())
    except BaseException as exc:
        trace('FAILED',type(exc).__name__,str(exc))
        raise
