#!/bin/zsh
set -euo pipefail
cd "${0:A:h}/.."
python="${HOMEVIEW_PYTHON:-$(command -v python3.12)}"
if [[ ! -x IndependentWirelessReceiver/.venv/bin/python ]]; then
  "$python" -m venv IndependentWirelessReceiver/.venv
fi
python="$PWD/IndependentWirelessReceiver/.venv/bin/python"
"$python" -m pip install -r IndependentWirelessReceiver/IndependentReceiver/requirements.txt -r ReleaseTools/runtime-lock.txt
mkdir -p Build/Release ReleaseSources
./ReleaseTools/build_decoder.command
brew="${HOMEVIEW_BREW:-$(command -v brew)}"
brew_prefix="$("$brew" --prefix)"
openssl="$("$brew" --prefix openssl@3)"
plist="$("$brew" --prefix libplist)"
export PKG_CONFIG_PATH="$openssl/lib/pkgconfig:$plist/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
IndependentWirelessReceiver/.venv/bin/cmake -S IndependentWirelessReceiver/IndependentReceiver -B Build/Release/receiver -DCMAKE_OSX_DEPLOYMENT_TARGET=27.0 -DCMAKE_PREFIX_PATH="$openssl;$plist;$brew_prefix" -DLIBCRYPTO="$openssl/lib/libcrypto.a" -DLIBPLIST="$plist/lib/libplist-2.0.a"
IndependentWirelessReceiver/.venv/bin/cmake --build Build/Release/receiver -j "${HOMEVIEW_BUILD_JOBS:-6}"
"$python" -m PyInstaller --noconfirm --clean --distpath Build/Release/frozen --workpath Build/Release/pyinstaller ReleaseTools/homeview-bridge.spec
"$python" ReleaseTools/collect_licenses.py
"$python" ReleaseTools/collect_sources.py
