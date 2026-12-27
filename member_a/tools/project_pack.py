"""Bundle only the coursework, frozen evidence and manifest copies. Smoke-test a clean extraction."""
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile,sys,json,hashlib,subprocess,shutil,re
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'deliverables'
OUT.mkdir(exist_ok=True)
ARCHIVE=OUT/'member-a-project.zip'
def digest(p):
    with p.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def main():
    source=json.loads((OUT/'release_verification.json').read_bytes())
    for z in source['packages']:
        e=z['edition']
        current=ROOT/'release'/e
        dest=ROOT/'results/manifests'/e
        if current.is_dir():
            dest.mkdir(exist_ok=True,parents=True)
            assert digest(current/'manifest.json')==z['manifest_sha256']
            for name in ('manifest.json','manifest.csv','SHA256SUMS'):
                shutil.copyfile(current/name,dest/name)
        assert digest(dest/'manifest.json')==z['manifest_sha256']
        assert digest(OUT/z['name'])==z['sha256']
    files=set()
    for pattern in [
        '.gitignore','README.md','start.cmd','start-v2.cmd','start-v3.cmd','app/*.py','tools/*.py','tests/*.py','tests/*.js',
        'env/*.sh','env/*.sql','env/*.py','env/README.md','sql/*.sql','exchange/README.md',
        'deliverables/a_submission/pentaho_supplement/test_supplements.py',
        'web/*.js','web/*.html','web/*.svg','web/*.css','web/README.md',
        'docs/*.md','docs/*.png','docs/*.svg','docs/q15_labels.json','docs/v3_sources.json','docs/query_catalog.json','docs/report.html',
        'results/opengauss/*/*.json','results/opengauss/*/*.jsonl','results/opengauss/*/*.txt',
        'results/opengauss/browser/*.png','results/comparison_reference.json','results/qa_releases.json',
        'results/sqlite/v1/*.json','results/sqlite/sample/*.json',
        'results/manifests/*/manifest.*','results/manifests/*/SHA256SUMS','deliverables/release_verification.json']:
        files.update(f for f in ROOT.glob(pattern) if f.is_file() and f.name!='error.png')
    files=sorted(files)
    assert (ROOT/'docs/report.html') in files
    assert (ROOT/'results/opengauss/v1/qa.json') in files
    temp=ARCHIVE.with_suffix('.zip.partial')
    with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=7) as z:
        for f in files:
            assert not f.is_symlink() and ROOT in f.resolve().parents and f.stat().st_size < 5_000_000
            if f.suffix!='.png':
                body=f.read_text(encoding='utf8')
                assert not re.search(r'-----BEGIN [A-Z ]*PRIVATE KEY-----',body) and 'C:\\Users\\' not in body,f
            z.write(f,'member_a/'+f.relative_to(ROOT).as_posix())
    with TemporaryDirectory(prefix='movies-a-test-') as tmp,zipfile.ZipFile(temp) as z:
        assert z.testzip() is None and len(files)==len(z.namelist())
        assert all(name.startswith('member_a/') and '..' not in Path(name).parts for name in z.namelist())
        z.extractall(tmp)
        p=Path(tmp)/'member_a'
        with zipfile.ZipFile(OUT/'movies-v1-sample.zip') as sample:
            assert all(name.startswith('sample/') and '..' not in Path(name).parts for name in sample.namelist())
            sample.extractall(p/'release')
        def run(*args):
            subprocess.run([sys.executable,'-B',*args],cwd=p,check=True)
        run('tools/release.py','--verify','release/sample')
        run('app/load.py','--engine','sqlite','--edition','sample')
        run('app/qa.py','--engine','sqlite','--edition','sample')
        run('tests/compare.py')
        assert json.loads((p/'results/sqlite/sample/qa.json').read_bytes())['status']=='passed'
    temp.replace(ARCHIVE)
    packages=[ARCHIVE]+[OUT/x['name'] for x in source['packages']]
    (OUT/'SHA256SUMS').write_text(''.join(digest(f)+'  '+f.name+'\n' for f in packages),encoding='utf8')
    print('Verified archive',len(files),'files',ARCHIVE.stat().st_size,'bytes',digest(ARCHIVE))
if __name__=='__main__':main()
