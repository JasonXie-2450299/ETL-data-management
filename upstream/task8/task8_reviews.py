"""Offline rules extracted from task8/task8_reviews.py (HW1)."""
import json,hashlib,re,math
from datetime import datetime,timezone

VERSION='task8-1.0.0'

FIELDS=('product/productId','review/userId','review/profileName','review/helpfulness','review/score','review/time','review/summary','review/text')

def js(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def key(x):return hashlib.sha256(js(x).encode('utf-8')).digest()

def clean(record):
    raw=record['raw_fields'];issues=[]
    helpful=total=ratio=score=stamp=None
    text=raw.get('review/helpfulness')
    match=re.fullmatch(r'(-?\d+)\s*/\s*(-?\d+)',(text or '').strip())
    if match:
        helpful,total=map(int,match.groups())
        if helpful<0 or total<0:issues.append('negative_helpfulness')
        elif helpful>total:issues.append('helpful_votes_exceed_total')
        elif total:ratio=helpful/total
    else:issues.append('invalid_helpfulness')
    try:
        score=float(raw.get('review/score') or '')
        if not math.isfinite(score) or not 1<=score<=5:raise ValueError()
    except (ValueError,TypeError,OverflowError):score=None;issues.append('invalid_score')
    try:
        original=raw.get('review/time') or ''
        if not re.fullmatch(r'-?\d+',original.strip()):raise ValueError()
        stamp=int(original)
        datetime.fromtimestamp(stamp,timezone.utc)
    except (ValueError,TypeError,OverflowError,OSError):stamp=None;issues.append('invalid_review_time')
    asin=raw.get('product/productId');user=raw.get('review/userId')
    if not asin or not re.fullmatch('[A-Z0-9]{10}',asin):issues.append('invalid_product_id')
    if not user or user.strip().casefold() in ('','unknown','anonymous'):issues.append('unavailable_reviewer_id')
    deltas={}
    for field in ('review/summary','review/text'):
        value=raw.get(field)
        if value is None:continue
        cleaned=value.replace('\r\n','\n').replace('\r','\n')
        if field=='review/summary':cleaned=cleaned.strip()
        if cleaned!=value:deltas[field]=cleaned
    return dict(asin=asin,user=user,helpful=helpful,total=total,ratio=ratio,score=score,stamp=stamp,issues=issues,deltas=deltas)

def fingerprints(record,kind,cleaned):
    raw=record['raw_fields'];body=raw.get('review/text')
    eligible=kind=='valid' and not cleaned['issues'] and all(raw.get(f) is not None for f in FIELDS) and bool(body and body.strip())
    if not eligible:return None,None,None
    strict=key({f:raw[f] for f in FIELDS})
    candidate=key([cleaned['asin'],cleaned['user'],cleaned['stamp'],cleaned['score'],body])
    # Retrieval hint only: no deletion/merging across products, even with identical text.
    cross=key([cleaned['user'],' '.join(body.split()).casefold()])
    return strict,candidate,cross
