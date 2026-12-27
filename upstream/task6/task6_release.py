"""Offline rules extracted from task6/task6_release.py (HW1)."""
import hashlib,re,calendar
from datetime import datetime,timezone

VERSION='task6-1.0.0'

def uid(prefix,value): return prefix+'_'+hashlib.sha256(value.encode()).hexdigest()[:32]

def utc(value):
    return datetime.fromtimestamp(value,timezone.utc).isoformat() if value is not None else None

def normalized_date(value,precision):
    if not isinstance(value,str): raise ValueError('Date must be an original string')
    patterns={'year':r'\d{4}','month':r'\d{4}-\d{2}','day':r'\d{4}-\d{2}-\d{2}'}
    if precision not in patterns or not re.fullmatch(patterns[precision],value): raise ValueError('Date/precision mismatch')
    parts=list(map(int,value.split('-')))
    if not 1<=parts[0]<=9999: raise ValueError('Invalid year')
    if len(parts)>1 and not 1<=parts[1]<=12: raise ValueError('Invalid month')
    if len(parts)>2 and not 1<=parts[2]<=calendar.monthrange(parts[0],parts[1])[1]: raise ValueError('Invalid date')
    # Year/month stay at their observed precision; no fabricated January 1st.
    return dict(release_date=value if precision=='day' else None,release_year=parts[0],
                release_month=parts[1] if len(parts)>1 else None,precision=precision,normalized_value=value)
