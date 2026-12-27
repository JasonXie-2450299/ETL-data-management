"""Offline rules extracted from task9/task9_lineage.py (HW1)."""
from datetime import datetime,timezone

VERSION = 'task9-1.0.0'

def utc(): return datetime.now(timezone.utc).isoformat()
