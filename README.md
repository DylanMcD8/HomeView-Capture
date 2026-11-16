![HomeView Capture](docs/assets/homeview-capture.webp)

**HomeView Capture** is a native macOS app for viewing a physical HomeView over Wi-Fi and saving screenshots at full quality and resolution. This is in contrast to QuickTime and similar features, which cap out at 1080×1080 and are more compressed. HomeView Capture is available as a ready-to-go notarized app to make everything quick and easy!

**Download Latest Release — coming soon.**
<!-- Replace with the latest-release download URL once the GitHub repository and app ZIP are published. -->

## Features
- **Full Quality Wi-Fi Connection** HomeView Capture uses an independent Wi-Fi receiver to connect to HomeView, unlocking full 1088 × 1088 quality.
- Save PNG screenshots to a location of your choosing, or the clipboard.
- View the screen feed with or without a device frame.
- Pause and resume the screen feed.
- Fully packaged, notarized, and ready to go: just download the app and run!

## Requirements
- Apple Silicon Mac running macOS 27.0 or later
- A physical HomeView on the same local network
- Local Network permissions for HomeView Capture (or Camera permissions if using the System Capture method)

Other setups have not been tested, but may work! Feel free to download the project and give it a go!

## Usage
1. Open HomeView Capture and allow Local Network access when prompted.
2. Under **Connection Options**, select **Wi-Fi (Full Quality)**, choose your HomeView, and click **Connect**.
3. Follow the pairing prompts. For the first connection, you may be asked for a PIN being displayed on the HomeView. For all connections, HomeView Capture will show a code for you to enter onto the HomeView.
4. Wait for the dimmed settling preview to become active. Capture, copy, and freeze are disabled during settling.
5. Use the toolbar to freeze/resume, copy, toggle the device frame, or take a screenshot.
6. Click **Disconnect** when finished.
7. Change the save location from File → **Set Save Location...**
8. Keyboard shortcuts: Screenshot - Control–Command–S, Copy - Control–Command–C.

## Troubleshooting
- **No device found:** check that both devices are on the same network, allow Local Network access in System Settings, and click Refresh.
- **Connection fails:** close QuickTime or other capture sessions. Dismiss any stale pairing/error prompts on HomeView before reconnecting.
- **HomeView says Unable to Connect:** in testing, video sometimes still worked. Wait for the app's preview before retrying.
- **Soft first frames:** let the settling phase finish.

## How it Works
*Written by AI*
1. Discover HomeView. The app uses Bonjour to find physical HomeView devices and resolve their current network address.
2. Authenticate normally. A bundled Python helper uses pyatv to perform PIN pairing and cryptographic verification. It stores the app’s own pairing credentials locally; it doesn’t access Apple’s system Keychain pairing records.
3. Start our receiver. A native receiver built from modified UxPlay code listens on the Mac. Its AirPlay metadata advertises a 1088 × 1088 display and identifies itself as HomeView Capture.
4. Request a reverse-screen connection. The helper establishes an authenticated control session with HomeView, then sends an experimental APValeria command containing our receiver’s identity, public key, capabilities, and listening port. HomeView then connects back to the Mac. This direction can require a second PIN exchange—the code our app displays for entry on HomeView.
5. Decode the actual video. The receiver passes the incoming compressed video to bundled FFmpeg. The tested physical device sends H.264 at 1088 × 1088. FFmpeg decodes selected frames directly into PNGs without resizing, cropping, or a JPEG intermediate.
6. Wait for startup quality to settle. The app shows early frames dimmed, enabling screenshot controls after the first 300 source frames. Saving and copying preserve the resulting PNG bytes; the decorative device frame is excluded.

Note: the reverse-screen handshake is undocumented and could change with HomeView software updates.

## Build from Source
*Written by AI*
Use Apple Silicon, Xcode with the macOS SDK, Homebrew, and Python 3.12. Install the build prerequisites:

```sh
brew install python@3.12 openssl@3 libplist pkg-config make
./ReleaseTools/build.command
```

The release build creates its own virtual environment, installs pinned Python dependencies, builds the receiver/decoder, and packages a self-contained app in `Build/Release/`. It uses local ad-hoc signing by default and does not submit anything for notarization. See [RELEASE.md](RELEASE.md) for packaging and distribution steps.

For Xcode development, run `./ReleaseTools/prepare_dependencies.command` once, then open `HomeView Capture.xcodeproj`. Both Run and Archive embed the prepared receiver, Python runtime, decoder, and license notices. Rerun dependency preparation after changing the receiver or Python helper. Edit the project's `AppIcon.icon` and rebuild to update the icon.

For notarization in Xcode, select your development team, choose **Product → Archive**, then **Distribute App → Direct Distribution** in Organizer. Export the notarized app after Apple accepts it. No notarization credentials are stored in this repository.

## Tests
*Written by AI*
```sh
./test.command
# Build the local receiver and run its protocol/control checks:
./IndependentWirelessReceiver/IndependentReceiver/build.command
IndependentWirelessReceiver/.venv/bin/python IndependentWirelessReceiver/IndependentReceiver/test_control.py
IndependentWirelessReceiver/.venv/bin/python IndependentWirelessReceiver/IndependentReceiver/test_app_bridge.py
```

Receiver integration tests and physical-source verification are documented in [the receiver README](IndependentWirelessReceiver/IndependentReceiver/README.md). Synthetic tests do not establish physical-device resolution.

## Privacy and Repository Contents
*Written by AI*
Fresh, ordinary PIN pairing creates private records in `~/Library/Application Support/HomeView Capture/`. Connection sessions contain diagnostic logs and the latest decoded image. Do not upload this directory or share unredacted logs containing pairing data.

Build products, virtual environments, captured images/video, pairing keys, session logs, and dependency source downloads are excluded from Git. `ReleaseSources/` is generated for the corresponding-source distribution, not committed as build output. The repository includes the modified UxPlay sources and license notices required to rebuild the receiver.

## License
GPL-3.0; see [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md). Binary releases must include the matching corresponding-source archive and dependency notices. HomeView Capture is an independent project and is not affiliated with or endorsed by Apple.
