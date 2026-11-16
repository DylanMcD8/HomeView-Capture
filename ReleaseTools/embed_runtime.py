"""Embed prepared Wi-Fi dependencies in every Xcode Run and Archive product."""
import os
import plistlib
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "Build/Release"
inputs = [BUILD / "frozen/HomeViewBridge.app", BUILD / "receiver/homeview-receiver",
          BUILD / "ffmpeg-7.0.3/install/bin/ffmpeg", ROOT / "ReleaseSources/Licenses"]
if any(not p.exists() for p in inputs):
    sys.exit("error: Wi-Fi dependencies are missing. Run ./ReleaseTools/prepare_dependencies.command from the project folder, then build again.")
app = Path(os.environ["TARGET_BUILD_DIR"]) / os.environ["WRAPPER_NAME"]
helper = app / "Contents/Helpers/HomeViewBridge.app"
if helper.exists(): shutil.rmtree(helper)
shutil.copytree(inputs[0], helper, symlinks=True)
for source in inputs[1:3]: shutil.copy2(source, helper / "Contents/MacOS" / source.name)
licenses = app / "Contents/Resources/ThirdPartyLicenses"
if licenses.exists(): shutil.rmtree(licenses)
shutil.copytree(inputs[3], licenses)
shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.md", app / "Contents/Resources/THIRD_PARTY_NOTICES.md")
info = helper / "Contents/Info.plist"
data = plistlib.loads(info.read_bytes())
data["CFBundleShortVersionString"] = os.environ["MARKETING_VERSION"]
data["CFBundleVersion"] = os.environ["CURRENT_PROJECT_VERSION"]
info.write_bytes(plistlib.dumps(data))
subprocess.run(["xattr", "-cr", str(helper)], check=True)
identity = os.environ.get("EXPANDED_CODE_SIGN_IDENTITY") or "-"
options = ["--force", "--sign", identity, "--options", "runtime"]
if identity != "-": options.append("--timestamp")
magics = (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca")
for path in sorted(helper.rglob("*"), key=lambda p: len(p.parts), reverse=True):
    if path.is_symlink() or not path.is_file(): continue
    with path.open("rb") as stream: is_macho = stream.read(4) in magics
    if is_macho: subprocess.run(["codesign", *options, str(path)], check=True)
for path in sorted(helper.rglob("*.framework"), key=lambda p: len(p.parts), reverse=True):
    if not path.is_symlink(): subprocess.run(["codesign", *options, str(path)], check=True)
subprocess.run(["codesign", *options, str(helper)], check=True)
subprocess.run(["codesign", "--verify", "--deep", "--strict", str(helper)], check=True)
