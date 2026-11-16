#!/bin/zsh
set -euo pipefail
cd "${0:A:h}/.."
./ReleaseTools/prepare_dependencies.command
./build.command
IndependentWirelessReceiver/.venv/bin/python ReleaseTools/package.py --identity "${HOMEVIEW_SIGNING_IDENTITY:--}"
