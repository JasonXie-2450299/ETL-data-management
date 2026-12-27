"""Build and verify a standalone supplementary-testing bundle. No raw reviews."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

A = Path(__file__).resolve().parents[1]
S = 'deliverables/a_submission/pentaho_supplement'
FILES = ('tools/assess_supplements.py','tools/select_principals.py','tools/fetch_release_evidence.py',
         'app/catalog.py','app/db.py','sql/queries.sql','results/manifests/v1/manifest.json',
         'results/opengauss/v1/reference_results.json','results/opengauss/sample/reference_results.json',
         'tests/test_supplements.py', f'{S}/test_supplements.py',f'{S}/supplement_feasibility.md',
         f'{S}/supplement_feasibility.json',f'{S}/README.md')


def pack(dest):
    dest.parent.mkdir(exist_ok=True,parents=True)
    tmp = dest.with_suffix('.pending')
    with zipfile.ZipFile(tmp, 'w') as bundle:
        for name in sorted(FILES):
            entry = zipfile.ZipInfo('member_a/'+name)
            entry.compress_type = zipfile.ZIP_DEFLATED
            content = (A/name).read_bytes()
            if name.endswith(('.py','.md','.sql')):
                content = content.replace(b'\r\n',b'\n')
            bundle.writestr(entry,content)
    with tempfile.TemporaryDirectory() as clean, zipfile.ZipFile(tmp) as bundle:
        if bundle.testzip() is not None:
            raise ValueError('Invalid archive')
        bundle.extractall(clean)
        subprocess.run([sys.executable,'-B','-m','unittest','discover','-s','member_a/tests',
                        '-p','test_supplements.py'],cwd=clean,check=True)
    tmp.replace(dest)
    return dest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=A/S/'supplement-tests.zip')
    print(pack(parser.parse_args().out))
