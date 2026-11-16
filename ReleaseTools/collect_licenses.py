"""Collect installed distribution notices without copying user data."""
from importlib.metadata import distributions
import json
from pathlib import Path
import shutil
ROOT=Path(__file__).resolve().parent.parent
out=ROOT/'ReleaseSources/Licenses';out.mkdir(parents=True,exist_ok=True)
records=[]
for dist in sorted(distributions(), key=lambda d:d.metadata['Name'].lower()):
    name=dist.metadata['Name']; version=dist.version
    if name in ('pip','cmake','setuptools'): continue
    folder=out/(name+'-'+version);folder.mkdir(exist_ok=True)
    (folder/'METADATA.txt').write_text(dist.read_text('METADATA') or json.dumps(dict(dist.metadata.items()), indent=2))
    for file in dist.files or []:
        if any(word in Path(str(file)).name.lower() for word in ('license','copying','notice')):
            source=Path(dist.locate_file(file))
            if source.is_file():
                target=folder/str(file).replace('/','_');shutil.copy2(source,target)
    records.append({'name':name,'version':version,'license':dist.metadata.get('License-Expression') or dist.metadata.get('License')})
(ROOT/'ReleaseTools/runtime-lock.txt').write_text(''.join(f"{r['name']}=={r['version']}\n" for r in records))
(out/'python-packages.json').write_text(json.dumps(records,indent=2)+'\n')
shutil.copy2(ROOT/'IndependentWirelessReceiver/UxPlay/LICENSE',out/'UxPlay-GPL-3.0.txt')
shutil.copy2(ROOT/'IndependentWirelessReceiver/UxPlay/lib/playfair/LICENSE.md',out/'PlayFair-GPL-3.0.md')
shutil.copy2(ROOT/'IndependentWirelessReceiver/UxPlay/lib/llhttp/LICENSE-MIT',out/'llhttp-MIT.txt')
for file in (ROOT/'Build/Release/ffmpeg-7.0.3').glob('COPYING*'): shutil.copy2(file,out/('FFmpeg-'+file.name))
