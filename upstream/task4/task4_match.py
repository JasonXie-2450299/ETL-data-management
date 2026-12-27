"""Offline rules extracted from task4/task4_match.py (HW1)."""
import re,unicodedata,hashlib

VERSION = 'task4-1.0.0'

def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def normalize_title(raw):
    # Narrow, reversible transformations: keep sequels, years and ambiguous parentheses.
    t = unicodedata.normalize('NFKC', raw)
    t = re.sub(r'^Amazon\.com\s*:\s*', '', t, flags=re.I)
    t = re.sub(r'\s*-\s*Amazon\.com Music\s*$', '', t, flags=re.I)
    t = re.sub(r'\s*:\s*(?:Movies & TV|电影和电视|Amazon\.com: Books)\s*$', '', t, flags=re.I)
    # A spaced colon separates Amazon credit lists; ordinary subtitle colons survive.
    t = t.split(' : ')[0]
    editions = re.findall(r'\[(?:DVD|Blu[ -]?ray|VHS|HD DVD|4K[^\]]*)\]', t, flags=re.I)
    t = re.sub(r'\[(?:DVD|Blu[ -]?ray|VHS|HD DVD|4K[^\]]*)\]', ' ', t, flags=re.I)
    t = re.sub(r'\((?:special edition|collector.s edition|widescreen|full screen|region \d+)\)', ' ', t, flags=re.I)
    cleaned = re.sub(r'\s+', ' ', t).strip()
    key = re.sub(r'[^\w]+', ' ', cleaned.casefold()).strip()
    return cleaned, key, editions
