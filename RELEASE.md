# Building and distributing HomeView Capture

This guide is for contributors and maintainers. Users of a packaged release do not need Xcode, Homebrew, or Python.

## Build prerequisites

Use an Apple Silicon Mac, Xcode with the macOS 27 SDK, and Homebrew:

```sh
brew install python@3.12 openssl@3 libplist pkg-config make
./ReleaseTools/prepare_dependencies.command
```

Dependency preparation creates a local virtual environment, installs pinned Python packages, builds the receiver and FFmpeg decoder, and collects dependency sources and licenses. Generated files in `Build/`, `ReleaseSources/`, and `.venv/` are excluded from Git. Rerun preparation after changing receiver or Python helper code.

## Build and archive with Xcode

1. Open `HomeView Capture.xcodeproj` and select your signing team.
2. Set the version and build number in the target settings. Info.plist uses these values.
3. Run the app normally, or choose **Product → Archive** for distribution.

The Embed Wi-Fi Runtime build phase includes the receiver, Python runtime, decoder, and license notices in both Run and Archive products. It signs the nested executables before Xcode signs the outer app. The app requires Apple Silicon and macOS 27.0 or later.

Keep DerivedData and Archives outside cloud-synced directories. Finder metadata added by cloud syncing can interfere with code-signature validation.

## Notarize and export

In Xcode Organizer, select the archive and choose **Distribute App → Direct Distribution**. Use a Developer ID Application identity. After Apple accepts the submission, export the notarized app.

Verify the exported app before packaging:

```sh
codesign --verify --deep --strict "/path/to/HomeView Capture.app"
xcrun stapler validate "/path/to/HomeView Capture.app"
spctl --assess --type execute --verbose=2 "/path/to/HomeView Capture.app"
```

Create the download ZIP from the exported, notarized app. Recompute its SHA-256 checksum after packaging. Do not rebuild or modify the app after notarization.

## Command-line builds

`./ReleaseTools/build.command` prepares dependencies and packages a complete app in `Build/Release/`. It uses ad-hoc signing by default. Set `HOMEVIEW_SIGNING_IDENTITY` to a Developer ID Application identity to produce a distribution-signed build; this does not submit it for notarization.

`./build.command` builds the app using already prepared dependencies. `ReleaseTools/assemble_ui.py` is a development convenience that reuses cached components; use the full release build or Xcode Archive for distribution.

## Verification

- Run `./test.command` for pixel-exact PNG encoding tests.
- Run `./IndependentWirelessReceiver/IndependentReceiver/build.command` for receiver protocol and activation tests.
- Run `IndependentWirelessReceiver/.venv/bin/python IndependentWirelessReceiver/IndependentReceiver/test_app_bridge.py` for decoder and bridge regressions.
- Test the exported app outside the source folder: discovery, fresh PIN pairing, settling preview, screenshot, clipboard, and disconnect.
- Confirm that screenshot dimensions match the received source. Synthetic fixtures are not evidence of physical-device resolution.

`ReleaseTools/verify_release.py` also supports offline verification against a recorded bitstream and a known decoded PNG. These inputs are private test data and must not be included in a public release.

## Corresponding source and licenses

Preserve [LICENSE](LICENSE), [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), and all bundled dependency notices. Distribute the matching corresponding-source archive with each binary release, including modified UxPlay sources, build scripts, dependency source archives, and checksums.

After a command-line release build, `IndependentWirelessReceiver/.venv/bin/python ReleaseTools/export_source.py` creates an allowlisted source archive and checksums. For Xcode exports, ensure the source archive corresponds to that exact archive's source and dependency versions, and calculate checksums for the final notarized ZIP. Never reuse an older source archive with a changed binary.

Before publishing, inspect the source and binary archives. Exclude pairing credentials, keys, captures, session logs, virtual environments, signing credentials, and unrelated build output. Keep generated license and source collections available for release packaging; they are not committed as build artifacts.
