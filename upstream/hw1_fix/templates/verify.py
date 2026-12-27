"""Verify this extracted warehouse edition with Python 3.8+ and no network."""
import hashlib,json
from pathlib import Path
root=Path(__file__).resolve().parent
manifest=json.loads((root/'SHA256SUMS.json').read_bytes())
for name,expected in manifest.items():
    p=(root/name).resolve()
    if root not in p.parents or not p.is_file():raise SystemExit('Missing or outside directory: '+name)
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(2**20),b''):h.update(block)
    if h.hexdigest()!=expected:raise SystemExit('Checksum mismatch: '+name)
print('All file checks passed:',len(manifest))
