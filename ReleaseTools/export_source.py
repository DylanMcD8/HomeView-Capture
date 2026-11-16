"""Allowlisted export: never recursively copy the private development directory."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tarfile
ROOT=Path(__file__).resolve().parent.parent
FILES=['main.swift','HomeViewPreview.swift','NativeWirelessCapture.swift','PNGEncoder.swift','Info.plist','build.command','test.command','README.md','RELEASE.md','LICENSE','THIRD_PARTY_NOTICES.md','.gitignore','IndependentWirelessReceiver/.gitignore']
DIRECTORIES=['docs','HomeView Capture.xcodeproj','Resources','AppIcon.icon','Tests','Diagnostics','ReleaseTools','IndependentWirelessReceiver/IndependentReceiver','IndependentWirelessReceiver/UxPlay']
EXCLUDED={'.DS_Store','.git','__pycache__','xcuserdata'}
def candidates():
    for name in FILES: yield ROOT/name
    for name in DIRECTORIES:
        for path in (ROOT/name).rglob('*'):
            if path.is_file() and not any(part in EXCLUDED for part in path.relative_to(ROOT).parts):
                if path.suffix in ('.private','.key','.log','.pyc','.h264','.h265','.hevc'): raise ValueError('Private file in source allowlist: '+str(path))
                yield path

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--destination',type=Path)
    args=parser.parse_args()
    paths=sorted(set(candidates()))
    archive=ROOT/'Build/Release/HomeView-Capture-1.2-source.tar.gz'
    with tarfile.open(archive,'w:gz') as tar:
        for path in paths: tar.add(path,arcname='HomeView-Capture-1.2/'+str(path.relative_to(ROOT)),recursive=False)
        # Public, checksum-verified dependency sources and notices only.
        tar.add(ROOT/'ReleaseSources',arcname='HomeView-Capture-1.2/ReleaseSources')
    if args.destination:
        target=args.destination.expanduser().resolve()
        if target.exists(): raise ValueError('Destination already exists; refusing to overwrite it')
        target.mkdir(parents=True)
        for path in paths:
            destination=target/path.relative_to(ROOT); destination.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,destination)
        shutil.copytree(ROOT/'ReleaseSources',target/'ReleaseSources')
        release=target/'Build/Release';release.mkdir(parents=True)
        for name in ['HomeView-Capture-1.2-arm64.zip','HomeView-Capture-1.2-source.tar.gz','dependency-audit.json','portability-test.json']:
            shutil.copy2(ROOT/'Build/Release'/name,release/name)
        subprocess.run(['ditto','-x','-k',str(release/'HomeView-Capture-1.2-arm64.zip'),str(release)],check=True)
        subprocess.run(['git','init','-b','main',str(target)],check=True)
    sums=''
    for name in ['HomeView-Capture-1.2-arm64.zip','HomeView-Capture-1.2-source.tar.gz']:
        sums+=hashlib.sha256((archive.parent/name).read_bytes()).hexdigest()+'  '+name+'\n'
    (archive.parent/'SHA256SUMS.txt').write_text(sums)
    if args.destination: (args.destination/'Build/Release/SHA256SUMS.txt').write_text(sums)
    print(f'Exported {len(paths)} source files; no private development artifacts copied.')

if __name__=='__main__':main()
