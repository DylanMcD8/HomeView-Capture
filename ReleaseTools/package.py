"""Assemble a standalone arm64 release; never copies project credentials or captures."""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / 'Build/Release'
MAGICS = (b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca')
def run(*args):
    subprocess.run([str(x) for x in args], check=True)
def macho(path):
    if path.is_symlink() or not path.is_file(): return False
    with path.open('rb') as f: return f.read(4) in MAGICS

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--identity', default='-')
    args=parser.parse_args()
    staging=tempfile.TemporaryDirectory(prefix='homeview-release-')
    app=Path(staging.name)/'HomeView Capture.app'
    shutil.copytree(ROOT/'Build/Xcode/Build/Products/Release/HomeView Capture.app', app, symlinks=True)
    helper_bundle=app/'Contents/Helpers/HomeViewBridge.app'
    if helper_bundle.exists(): shutil.rmtree(helper_bundle)
    shutil.copytree(BUILD/'frozen/HomeViewBridge.app',helper_bundle,symlinks=True)
    parent_info=plistlib.loads((app/'Contents/Info.plist').read_bytes())
    helper_info=helper_bundle/'Contents/Info.plist'
    helper_data=plistlib.loads(helper_info.read_bytes())
    for key in ('CFBundleShortVersionString','CFBundleVersion'): helper_data[key]=parent_info[key]
    helper_info.write_bytes(plistlib.dumps(helper_data))
    helper=helper_bundle/'Contents/MacOS'
    shutil.copy2(BUILD/'receiver/homeview-receiver',helper/'homeview-receiver')
    shutil.copy2(BUILD/'ffmpeg-7.0.3/install/bin/ffmpeg',helper/'ffmpeg')
    shutil.copytree(ROOT/'ReleaseSources/Licenses',app/'Contents/Resources/ThirdPartyLicenses',dirs_exist_ok=True)
    shutil.copy2(ROOT/'THIRD_PARTY_NOTICES.md',app/'Contents/Resources/THIRD_PARTY_NOTICES.md')
    # Do not inherit quarantine/Finder resource metadata from iCloud build artifacts.
    for attr in ('com.apple.FinderInfo','com.apple.ResourceFork'):
        subprocess.run(['/usr/bin/xattr','-dr',attr,str(app)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        subprocess.run(['/usr/bin/xattr','-d',attr,str(app)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    binaries=[p for p in app.rglob('*') if macho(p)]
    dependencies={}
    minimum='14.0'
    for path in binaries:
        result=subprocess.check_output(['otool','-L',str(path)],text=True)
        dependencies[str(path.relative_to(app))]=result.splitlines()[1:]
        for line in result.splitlines()[1:]:
            if ' (compatibility version ' not in line: continue
            dependency=line.strip().split(' (')[0]
            if dependency.startswith('/') and not dependency.startswith(('/usr/lib/','/System/Library/')):
                raise RuntimeError(f'External dependency: {path}: {dependency}')
        result=subprocess.check_output(['xcrun','vtool','-show-build',str(path)],text=True)
        for line in result.splitlines():
            if line.strip().startswith('minos '):
                version=line.split()[1]
                if tuple(map(int,version.split('.'))) > tuple(map(int,minimum.split('.'))): minimum=version
    info=app/'Contents/Info.plist'
    data=plistlib.loads(info.read_bytes()); data['LSMinimumSystemVersion']=minimum
    info.write_bytes(plistlib.dumps(data))
    options=['--force','--sign',args.identity]
    if args.identity!='-': options += ['--options','runtime','--timestamp']
    for binary in sorted(binaries,key=lambda p:len(p.parts),reverse=True):
        if binary not in (app/'Contents/MacOS/HomeViewCapture',helper/'homeview-bridge'): run('codesign',*options,binary)
    for framework in sorted(app.rglob('*.framework'),key=lambda p:len(p.parts),reverse=True):
        if not framework.is_symlink(): run('codesign',*options,framework)
    run('codesign',*options,helper_bundle)
    run('codesign',*options,app)
    run('codesign','--verify','--deep','--strict',app)
    (BUILD/'dependency-audit.json').write_text(json.dumps({'architecture':'arm64','minimum_macos':minimum,'dependencies':dependencies},indent=2)+'\n')
    archive=BUILD/'HomeView-Capture-1.2-arm64.zip'
    if archive.exists(): archive.unlink()
    run('ditto','-c','-k','--keepParent','--sequesterRsrc',app,archive)
    (BUILD/'SHA256SUMS.txt').write_text(hashlib.sha256(archive.read_bytes()).hexdigest()+'  '+archive.name+'\n')
    installed=BUILD/'HomeView Capture.app'
    if installed.exists(): shutil.rmtree(installed)
    shutil.copytree(app,installed,symlinks=True)
    print(f'Release: {archive}\nMinimum macOS from linked binaries: {minimum}')
    staging.cleanup()

if __name__=='__main__': main()
