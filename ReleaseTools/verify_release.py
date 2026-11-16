"""Relocate the ZIP and test bundled components with no Homebrew PATH."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parent.parent
parser=argparse.ArgumentParser(); parser.add_argument('--source',type=Path,required=True); parser.add_argument('--expected',type=Path,required=True)
args=parser.parse_args()
archive=ROOT/'Build/Release/HomeView-Capture-1.2-arm64.zip'
with tempfile.TemporaryDirectory(prefix='homeview-portability-') as directory:
    base=Path(directory)
    subprocess.run(['ditto','-x','-k',str(archive),str(base)],check=True)
    app=base/'HomeView Capture.app'
    subprocess.run(['codesign','--verify','--deep','--strict',str(app)],check=True)
    for path in app.rglob('*'):
        if path.is_symlink():
            assert path.resolve().is_relative_to(app.resolve()), f'External symlink: {path}'
    helper=app/'Contents/Helpers/HomeViewBridge.app/Contents/MacOS'
    environment={'PATH':'/usr/bin:/bin','HOME':str(base),'TMPDIR':str(base),'LANG':'en_US.UTF-8'}
    result=subprocess.run([str(helper/'homeview-bridge'),'--self-test'],env=environment,cwd=base,capture_output=True,text=True,timeout=30,check=True)
    assert json.loads(result.stdout)['ok']
    source=base/'physical.h264'; source.write_bytes(args.source.read_bytes())
    child=subprocess.Popen([str(helper/'homeview-bridge'),'--replay',str(source),'--ffmpeg',str(helper/'ffmpeg'),'--receiver',str(helper/'homeview-receiver'),'--data-dir',str(base/'state'),'--limit-frames','1'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=environment,cwd=base)
    events=[]
    try:
        # Keep stdin open: closing it intentionally tells the helper to stop.
        import threading
        def collect():
            for line in child.stdout: events.append(json.loads(line))
        reader=threading.Thread(target=collect); reader.start()
        code=child.wait(timeout=45); reader.join(timeout=5)
        assert code==0, child.stderr.read()
        frames=[e for e in events if e['event']=='frame']
        assert len(frames)==1,events
        image=Path(frames[0]['path']).read_bytes()
        assert struct.unpack('>II',image[16:24])==(1088,1088)
        assert image==args.expected.read_bytes(), 'PNG differs from the already verified frame 300'
        assert events[-1]['event']=='stopped',events
        for item in (base/'state').iterdir(): assert item.stat().st_mode & 0o077==0
        report={'relocated_zip':True,'homebrew_path_disabled':True,'frozen_crypto_self_test':True,'source':'previous physical HomeView recording','selected_frame_index':300,'dimensions':[1088,1088],'png_identical_to_verified_capture':True,'png_sha256':hashlib.sha256(image).hexdigest(),'normal_shutdown':True,'signature_verified':True}
        (ROOT/'Build/Release/portability-test.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))
    finally:
        child.stdin.close()
        if child.poll() is None: child.kill(); child.wait()
