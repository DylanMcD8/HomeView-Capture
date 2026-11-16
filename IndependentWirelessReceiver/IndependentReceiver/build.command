#!/bin/zsh
set -euo pipefail
umask 077
cd "${0:A:h}/.."
brew_bin="${HOMEVIEW_BREW:-$(command -v brew)}"
brew_prefix="$("$brew_bin" --prefix)"
openssl_prefix="$("$brew_bin" --prefix openssl@3)"
plist_prefix="$("$brew_bin" --prefix libplist)"
if [[ ! -x .venv/bin/python ]]; then
    python_bin="${HOMEVIEW_PYTHON:-$(command -v python3.12 || command -v python3)}"
    "$python_bin" -m venv .venv
fi
.venv/bin/python -c 'import sys; assert sys.version_info >= (3, 9), "Python 3.9+ required"'
.venv/bin/python -m pip install -r IndependentReceiver/requirements.txt
export PKG_CONFIG_PATH="$openssl_prefix/lib/pkgconfig:$plist_prefix/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
.venv/bin/cmake --fresh -S IndependentReceiver -B build     -DCMAKE_PREFIX_PATH="$openssl_prefix;$plist_prefix;$brew_prefix"     -DLIBCRYPTO="$openssl_prefix/lib/libcrypto.a"     -DLIBPLIST="$plist_prefix/lib/libplist-2.0.a"
.venv/bin/cmake --build build -j "${HOMEVIEW_BUILD_JOBS:-6}"
.venv/bin/python IndependentReceiver/test_protocol.py
.venv/bin/python -m unittest discover -s IndependentReceiver -p 'test_control.py'
