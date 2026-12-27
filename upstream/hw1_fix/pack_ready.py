"""Package only the verified import tables, without raw archives, cache files or local credentials."""
from pathlib import Path
from query import OUT
from index_titles import sha
import zipfile,json,shutil,hashlib
A=OUT/'warehouse_ready'
def main():
    for template in Path(__file__).with_name("templates").iterdir():
        if template.suffix in (".py", ".md"):
            shutil.copy2(template,A/template.name)
    for name in ['imdb_manifest.json','identity_check.json']:
        shutil.copy2(OUT/'integration'/name,A/name)
    report=json.loads((A/'validation.json').read_bytes())
    files=list(sorted(report['files']))+['imdb_manifest.json','identity_check.json','validation.json','先读我.md']
    files.append('verify.py')
    assert len(set(files))==len(files)
    manifest={k:sha(A/k) for k in files}
    assert all(manifest[k]==v for k,v in report['files'].items())
    (A/'SHA256SUMS.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
    manifest['SHA256SUMS.json']=sha(A/'SHA256SUMS.json')
    dest=OUT.parent/'MoviesDW_Warehouse_Ready.zip'
    tmp=OUT.parent/'MoviesDW_Warehouse_Ready.zip.partial'
    with zipfile.ZipFile(tmp,'w') as z:
        for name in manifest:
            z.write(A/name,'warehouse_ready/'+name,compress_type=zipfile.ZIP_STORED if name.endswith('.gz') else zipfile.ZIP_DEFLATED,compresslevel=3)
    with zipfile.ZipFile(tmp) as z:
        assert len(z.namelist())==len(manifest)
        for item in z.namelist():
            with z.open(item) as f:
                assert hashlib.file_digest(f,'sha256').hexdigest()==manifest[item.split('/',1)[1]],item
    tmp.replace(dest)
    print(dest.name,dest.stat().st_size,len(manifest),sha(dest))
if __name__=='__main__':main()
