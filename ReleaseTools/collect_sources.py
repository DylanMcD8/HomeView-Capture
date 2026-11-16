"""Download matching public dependency sources with checksum verification."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shutil
import tarfile
import urllib.request
ROOT=Path(__file__).resolve().parent.parent
out=ROOT/'ReleaseSources';out.mkdir(exist_ok=True)
manifest=[]
def download(url,filename,sha=None):
    path=out/filename
    if not path.exists():
        with urllib.request.urlopen(url,timeout=60) as response: path.write_bytes(response.read())
    actual=hashlib.sha256(path.read_bytes()).hexdigest()
    if sha and actual!=sha: raise ValueError('Checksum mismatch: '+filename)
    return {'file':filename,'url':url,'sha256':actual}
def pypi(line):
    name,version=line.strip().split('==')
    with urllib.request.urlopen(f'https://pypi.org/pypi/{name}/{version}/json',timeout=30) as r: metadata=json.load(r)
    source=next(v for v in metadata['urls'] if v['packagetype']=='sdist')
    result=download(source['url'],source['filename'],source['digests']['sha256'])
    print('Source:',name,flush=True)
    return result
with ThreadPoolExecutor(max_workers=4) as pool:
    manifest.extend(pool.map(pypi,(ROOT/'ReleaseTools/runtime-lock.txt').read_text().splitlines()))
for name,version in [('openssl@3','3.6.5'),('libplist','2.4.0'),('xz','5.8.4'),('mpdecimal','4.0.1'),('python@3.12','3.12.14')]:
    cellar=Path('/opt/homebrew/Cellar')/name/version
    formula=next((cellar/'.brew').glob('*.rb'))
    text=formula.read_text()
    url=re.search(r'^  url "([^"]+)"',text,re.M)[1]
    sha=re.search(r'^  sha256 "([^"]+)"',text,re.M)[1]
    manifest.append(download(url,url.rsplit('/',1)[-1],sha))
    dest=out/'Licenses'/name; dest.mkdir(exist_ok=True)
    for f in cellar.iterdir():
        if f.is_file() and any(word in f.name.lower() for word in ('license','copying','notice','copyright')): shutil.copy2(f,dest/f.name)
    shutil.copy2(formula,dest/formula.name)
manifest.append({'file':'ffmpeg-7.0.3.tar.xz','url':'https://ffmpeg.org/releases/ffmpeg-7.0.3.tar.xz','sha256':'bbb18f3cc5c1c34b21cf176c0168c4d9aa97697542a97f60d491a58a814dea65'})
(out/'SOURCE_MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('Collected',len(manifest),'source archives')
