"""Offline rules extracted from task3/task3_filter.py (HW1)."""
import json,re

VERSION = '1.0.0'

FIELDS = ('title', 'release_date', 'directors', 'actors', 'genres', 'duration', 'description')

def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))

def decide(signals):
    categories = {x['category'] for x in signals}
    if len(categories) == 1:
        return next(iter(categories)), 'explicit_subject_evidence'
    if len(categories) > 1:
        return '待确认', 'conflicting_subject_evidence'
    return '待确认', 'insufficient_subject_evidence'

def ratio(count, total):
    return {'count': count, 'denominator': total, 'rate': count / total if total else None}
