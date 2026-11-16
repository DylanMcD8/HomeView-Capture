#!/bin/zsh
set -euo pipefail
cd "${0:a:h}"
build_root="${HOMEVIEW_CAPTURE_BUILD_DIR:-$PWD/Build}"
derived_data="${HOMEVIEW_DERIVED_DATA:-${TMPDIR:-/tmp}/HomeView-Capture-DerivedData}"
xcodebuild -project "HomeView Capture.xcodeproj" -scheme "HomeView Capture" -configuration Release -derivedDataPath "$derived_data" CODE_SIGN_IDENTITY=- build
app="$derived_data/Build/Products/Release/HomeView Capture.app"
output="$build_root/Xcode/Build/Products/Release/HomeView Capture.app"
staging="$(mktemp -d "${TMPDIR:-/tmp}/homeview-build.XXXXXX")"
trap 'rm -rf "$staging"' EXIT
ditto "$app" "$staging/HomeView Capture.app"
xattr -cr "$staging/HomeView Capture.app"
codesign --force --sign - "$staging/HomeView Capture.app"
codesign --verify --deep --strict "$staging/HomeView Capture.app"
mkdir -p "${output:h}"
ditto "$staging/HomeView Capture.app" "$output"
print "Built with AppIcon.icon: $output"
