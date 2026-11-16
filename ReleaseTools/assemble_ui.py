"""Local UI build using the validated decoder and newly frozen activation helper.
This performs ad-hoc development signing only; it never notarizes or publishes.
"""
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parent.parent
with tempfile.TemporaryDirectory(prefix='homeview-ui-') as staging:
    app=Path(staging)/'HomeView Capture.app'
    shutil.copytree(ROOT/'Build/Xcode/Build/Products/Release/HomeView Capture.app',app,symlinks=True)
    helper=app/'Contents/Helpers/HomeViewBridge.app'
    if helper.exists(): shutil.rmtree(helper)
    shutil.copytree(ROOT/'Build/Release/frozen/HomeViewBridge.app',helper,symlinks=True)
    parent_info=plistlib.loads((app/'Contents/Info.plist').read_bytes())
    helper_info=helper/'Contents/Info.plist'
    helper_data=plistlib.loads(helper_info.read_bytes())
    for key in ('CFBundleShortVersionString','CFBundleVersion'): helper_data[key]=parent_info[key]
    helper_info.write_bytes(plistlib.dumps(helper_data))
    original=ROOT/'Build/Release/HomeView Capture.app/Contents/Helpers/HomeViewBridge.app/Contents/MacOS'
    for name in ('ffmpeg','homeview-receiver'):
        shutil.copy2(ROOT/'Build/Release/receiver/homeview-receiver' if name == 'homeview-receiver' else original/name,helper/'Contents/MacOS'/name)
    for path in [app,*app.rglob('*.framework'),*app.rglob('*.app')]:
        for attr in ('com.apple.FinderInfo','com.apple.ResourceFork'):
            subprocess.run(['xattr','-d',attr,str(path)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for framework in helper.rglob('*.framework'):
        if not framework.is_symlink(): subprocess.run(['codesign','--force','--sign','-',str(framework)],check=True)
    subprocess.run(['codesign','--force','--sign','-',str(helper/'Contents/MacOS/homeview-receiver')],check=True)
    for path in (helper,app): subprocess.run(['codesign','--force','--sign','-',str(path)],check=True)
    subprocess.run(['codesign','--verify','--deep','--strict',str(app)],check=True)
    out=ROOT/'Build/UI';out.mkdir(exist_ok=True)
    dest=out/app.name
    if dest.exists(): shutil.rmtree(dest)
    shutil.copytree(app,dest,symlinks=True)
    archive=out/'HomeView-Capture-UI.zip'
    if archive.exists(): archive.unlink()
    subprocess.run(['ditto','-c','-k','--keepParent',str(app),str(archive)],check=True)
    print(dest)
