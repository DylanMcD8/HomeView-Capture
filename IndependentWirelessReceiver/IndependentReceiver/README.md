# Independent wireless HomeView receiver — experimental

The independent receiver has now received **genuine 1088×1088 H.264 video from physical HomeView** and exported an unscaled 1088×1088 PNG. The decoded visible dimensions and H.264 SPS were both verified; frame cropping is disabled. The receiver writes the original decrypted H.264/HEVC bitstream without resizing. The HomeView Capture app now offers this receiver as its Native Wi-Fi mode, alongside the preserved original System Capture mode. PNG is lossless relative to decoded RGB pixels; it cannot undo upstream video compression.

## MacBook status — November 15, 2026

- All 119 original project files were read locally before editing; no dataless files or iCloud placeholders remained.
- Recreated `.venv` using Homebrew Python 3.12.14 on Apple Silicon, macOS 27.3 (26C5035r).
- Receiver builds with Homebrew OpenSSL **3.6.5**, libplist 2.4.0, and the pinned pyatv 0.18.0 / srptools 1.0.1 / CMake 4.4.5.
- Real local RTSP `/info` advertises 1088×1088. Local normal PIN setup and cryptographic pair verification pass.
- Thirteen additional checks cover PIN zero preservation, preflight refusal to overwrite credentials, receiver cleanup after rejected activation, early client-name pairing headers, HTTP 403 reachability reporting, encrypted event responses and cleanup after failed RECORD, live PIN delivery, cleanup when the receiver exits, exact later-frame selection, and decoded PNG dimensions/pixel preservation for **synthetic** 1080 and 1088 H.264 sources. Synthetic fixtures are not physical capture evidence.
- Fresh Bonjour discovery identifies `Living Room HomeView`, model `HomeAccessory17,1`, OS 27.2, hostname `Living-Room-HomeView.local.`, port 7000. IPv4 was `192.168.1.210` in this session; rediscover rather than hard-coding it.
- Native `nc` reaches that port. Native `curl` receives HTTP 403 from unauthenticated `/info`: this proves the AirPlay listener is reachable, not that pairing or activation works.
- Local Network connectivity now works from this Python process. Earlier errno 65 failures persisted briefly after the owner enabled Python and the responsible ChatGPT parent app. The owner's Terminal probe reached HomeView, and subsequent agent probes and fresh pairing also succeeded. No causal explanation for the delay was established; the agent changed no system settings.
- Fresh ordinary HAP PIN pairing with physical HomeView succeeded, followed by cryptographic pair verification. The pinned pyatv client needs `X-Apple-Client-Name` during `/pair-pin-start` and `/pair-setup` for this device to display a PIN; a scoped adapter supplies it (upstream PR #2894).
- Authenticated `/info` succeeds with `User-Agent: AirPlay/320.20`. Without that header, this device returned HTTP 403 even after successful verification. The authenticated model is `HomeAccessory17,1`.
- Earlier APValeria parameters used the independent receiver's actual identity, features, and public key. IPv4 and IPv6 HTTP attempts and an RTSP-framed attempt returned 200 with empty bodies, but **zero video packets and no HomeView connection back to the receiver** before the public-key type fix. The only logged inbound connection was the local `/info` probe. Those earlier attempts produced no PNG. See [protocol notes](PROTOCOL_NOTES.md).
- The owner confirmed live wireless video in QuickTime and then disconnected it. A subsequent optional control-only SETUP, encrypted event channel, RECORD, and repeated feedback all completed, but APValeria still returned 200 without any incoming HomeView connection or video.
- **Successful follow-up:** native advertiser metadata requires `publicKey` as a 64-character hexadecimal string, unlike the 32-byte `pk` in RTSP `/info`. Correcting that type caused HomeView to connect back and request the independent receiver's PIN. The owner entered it on HomeView; normal receiver-side pairing completed and H.264 arrived.
- The completed physical capture is `../captures/20261115-183737-14_2flj1/received.h264` (119,404,910 bytes). `received.png` is 1088×1088, `received.report.json` confirms pixel preservation, and `sps-evidence.json` confirms 68×68 macroblocks with cropping disabled. These private artifacts are excluded from source control.
- HomeView displayed **Unable to Connect** despite sending usable video; the first captured frame includes that dialog. The cause of this UI error remains unknown. Successful video reception does not imply every AirPlay session feature is implemented.
- Xcode lists physical HomeView as available (paired). Its supported screenshot command fails because installing the developer disk image is disallowed with Developer Mode disabled. No screenshot, Developer Mode change, reset, or security workaround was performed.

The APValeria protocol remains experimental; it is now integrated as the app's optional Native Wi-Fi capture path. **Manual secondary PIN pairing now works:** enter the receiver-generated PIN on HomeView. An automatic PIN relay is not implemented or required for the demonstrated capture. A successful command response alone remains insufficient; actual decoded video is the evidence.

## Build and test

From `IndependentWirelessReceiver`:

```sh
./IndependentReceiver/build.command
```

Prerequisites: Xcode command-line tools, Homebrew Python 3.9+, OpenSSL 3, libplist, and pkg-config. FFmpeg/ffprobe are needed for PNG verification; those tests are explicitly skipped if unavailable. An existing virtual environment is reused. When creating one, the script prefers `python3.12`, then `python3`; select another interpreter with `HOMEVIEW_PYTHON`. `HOMEVIEW_BREW` and `HOMEVIEW_BUILD_JOBS` are optional overrides.

The script discovers Homebrew paths instead of assuming `/opt/homebrew`. It resets only CMake's generated configuration cache and explicitly selects matching OpenSSL 3 headers/library. One local change in bundled `UxPlay/lib/CMakeLists.txt` preserves the caller's `PKG_CONFIG_PATH`; all upstream license notices remain present. This avoids a different globally linked OpenSSL silently winning dependency selection.

The initial local pairing test failed once and then passed. The old client/test converted PINs to integers, discarding leading zeroes; both now pass the exact digit string to SRP. A regression checks this property. The original failed run's PIN was not retained, so its precise cause was not conclusively established.

## Rediscover and check connectivity

```sh
dns-sd -B _airplay._tcp local.
dns-sd -L 'Living Room HomeView' _airplay._tcp local.
dns-sd -G v4v6 Living-Room-HomeView.local.
```

These commands keep running; stop each with Control-C after collecting its answer. Confirm the physical model and current port. Then:

```sh
.venv/bin/python IndependentReceiver/control.py probe --host Living-Room-HomeView.local
```

A non-200 response can still prove network reachability. Errno 65 alone does not prove a device or protocol failure. Check the **responsible parent app**, not only the Python installation. Apple's [TN3179](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy#macOS-considerations) explains that helpers can inherit the parent app's Local Network permission.

```sh
.venv/bin/python IndependentReceiver/diagnose_network.py --host Living-Room-HomeView.local
```

This read-only diagnostic reports the interpreter, the responsible macOS process when available, and independent connection results for freshly resolved addresses. The optional process lookup uses a private diagnostic symbol and is not part of the production app or necessary for capture. Compare its output with the same command run by the owner in a fresh Terminal window. Never route authentication through a proxy or modify process responsibility to evade a denial.

In this session, enabling only Homebrew Python was insufficient: responsibility belonged to ChatGPT. The owner then enabled ChatGPT. Connectivity subsequently succeeded in Terminal and the agent process, including authenticated physical pairing. The delay's cause remains unknown; use actual connection results rather than the switches alone.

Do not reset privacy permissions or disable a firewall/security protection. Permission changes are for the owner to authorize. Local integration tests do not prove remote connectivity.

## Fresh normal pairing and physical capture

From `IndependentWirelessReceiver`:

```sh
.venv/bin/python IndependentReceiver/control.py pair --host Living-Room-HomeView.local
```

Enter the fresh PIN displayed on **physical HomeView**, preserving leading zeroes. The client includes its name in the initial pairing requests, uses ordinary HAP PIN pairing, then verifies the resulting credentials. This compatibility fix follows [pyatv PR #2894](https://github.com/postlund/pyatv/pull/2894); no authentication downgrade or site-package modification is used. It saves `homeview-pairing.private` with mode 0600 and refuses an existing credentials path before making any network request. No Keychain or system pairing records are read.

Once pairing succeeds:

```sh
.venv/bin/python -u IndependentReceiver/capture.py --host Living-Room-HomeView.local --control-session --show-pin --seconds 240
```

This starts an isolated receiver, obtains its actual listening port, verifies the normal PIN credentials, sends one experimental authenticated APValeria command, waits for up to the requested capture duration, and stops the receiver. **When HomeView asks for a code, enter the receiver PIN printed by this command, preserving leading zeroes.** This is a second normal pairing exchange, in the reverse direction. The PIN is reported immediately with `--show-pin`; keep terminal output private. The default window is four minutes to allow manual entry. The runner exports decoded frame **300** by default to skip startup; `--frame-index N` selects another frame, and `--frame-index 0` restores the initial-frame behavior. This is frame selection, not sharpening or resizing. A short capture without the requested frame fails explicitly; choose an available frame from its retained bitstream. A fresh receiver identity is generated per capture, so expect this prompt again. A fresh mode-0700 subdirectory under `captures/` contains private receiver keys/logs and any bitstream. The receiver is not advertised through Bonjour. All generated artifacts remain under this project.

The optional `--control-session` experiment establishes an AirPlay control-only SETUP, encrypted event channel and RECORD before the RTSP activation command, then sends feedback every two seconds. It uses the fresh verified session keys and closes the channel on completion/failure. This path automatically resolves the supplied hostname to IPv4 afresh because the pinned pyatv event channel and RTSP URI formatter assume IPv4. Explicit IPv6-only targets are unsupported for this option. The direct-command experiment remains available, but the demonstrated successful capture used `--control-session`. The client cancels its outstanding tasks and closes the encrypted event channel if the receiver exits early.

The runner reports `NO_VIDEO` if nothing arrived. With `--show-pin`, it displays the temporary secondary receiver PIN for entry on HomeView; otherwise the PIN is available only in the private log. It reports when that pairing completes. HTTP rejection exits unsuccessfully and retains diagnostic logs. No automatically guessed activation variants or authentication downgrades are attempted.

`control.py activate --host ... --receiver-port PORT` is also available for manual receiver sessions. The optional `--command-protocol RTSP/1.0` selects RTSP command framing; the default remains HTTP/1.1. Both were accepted without video before the public-key type correction; direct-command capture has not been retested after that correction. It reports response status and field names/numeric status values without logging opaque response data. A successful HTTP response is not video evidence. A nonzero protocol status inside an HTTP 200 still requires interpretation; the runner only produces a capture result if actual video decodes.

## Actual resolution and lossless PNG verification

The receiver's `STREAM_HEADER_METADATA` is sender-supplied header information, **not parsed SPS/decoded dimensions**. It replaced the misleading `ACTUAL_VIDEO` label. File writes are exclusive, codec changes cannot be mixed into one file, and write errors are reported.

The runner automatically runs `verify_capture.py` when it has a nonempty bitstream. It can also be used separately on a completed capture:

```sh
.venv/bin/python IndependentReceiver/verify_capture.py --frame-index 300 captures/SESSION/received.h264 captures/SESSION/capture.png
```

Use `.h265` for HEVC. Verification:

1. Requires a decodable video frame; advertised resolution alone is insufficient.
2. Reports coded dimensions separately from the selected frame's decoded visible dimensions. H.264 macroblock padding can give a 1080 image a 1088 coded extent; that is **not** native 1088 content.
3. Decodes the exact selected frame to RGB24 PNG with no scaling/cropping filter and with autorotation disabled.
4. Confirms PNG IHDR dimensions equal the decoded frame dimensions.
5. Compares every decoded RGB byte before/after PNG encoding and reports hashes.

`decoded_frame_is_1088_square` is true only for an actual decoded 1088×1088 frame. The report identifies the selected zero-based frame index and its dimensions, not every frame in a resolution-changing stream. The standalone verifier defaults to frame 0 for backward compatibility; the capture runner defaults to frame 300. RGB24 export is not HDR/10-bit archival capture. Existing PNGs are never overwritten. Synthetic tests remain temporary and are never offered as physical screenshots.

## Startup image quality

The first physical PNG was correctly 1088×1088 but looked compressed at 100%. It captured the initial dimmed error-dialog frame. Later frames from the same unchanged bitstream were visibly cleaner, and the owner confirmed the improvement. Frame 0's slice starting QP was 26; frame 300's was 0. Those are slice-level values, not a full per-macroblock quality score or proof of lossless source video. Scene changes also prevent a controlled perceptual comparison with QuickTime.

Verified later images are in `../captures/20261115-183737-14_2flj1/quality-investigation/`: `verified-frame-0300.png` and `verified-frame-1800.png`, each with its own report. Both remain native 1088×1088 and preserve the selected decoded RGB pixels exactly. No bitrate or codec capability changes were needed for this improvement. PNG compression settings cannot restore detail lost in the upstream H.264 frame.

## Privacy and preservation

`.gitignore` excludes virtual environments, builds, private pairing files, keys, logs, and captures. Ignore rules prevent accidental source commits; they do not encrypt files or stop iCloud synchronization. Keep receiver logs private because PINs and device metadata can appear there. With `--show-pin`, console output also contains the temporary receiver PIN. No system Keychain credentials, restricted Apple entitlements, device reset, or changes to developer/security settings are used. The production app, project, and PNG encoder are untouched.

## Sources and licensing

Receiver core: [UxPlay](https://github.com/FDH2/UxPlay), bundled commit `05b0275cb1b726592700e47a6e0307544b3d3a52`, with GPL/component notices. The integration is GPL-3.0-or-later. Control client: [pyatv](https://github.com/postlund/pyatv) 0.18.0, MIT. srptools stays pinned to 1.0.1 for pyatv's legacy SRP constructor. Only top-level requirements are pinned in `requirements.txt`; transitive dependencies are resolved by pip.

## Native app integration

`app_bridge.py` connects the AppKit app to this receiver through JSON-lines events and private subprocess pipes. It resolves HomeView afresh, uses ordinary PIN pairing, shows the reverse receiver PIN in the app, and decodes the incoming bitstream with FFmpeg without resizing. It publishes every sixth frame, marking frames before source frame 300 as preview-only. The UI dims those early frames and disables screenshot/copy/freeze until a capturable frame arrives. Save and Copy preserve the resulting PNG bytes. GUI sessions keep a replacing `latest.png` and private logs/state in `~/Library/Application Support/HomeView Capture/sessions/` directories instead of recording raw video. Disconnect or parent EOF stops the activation client, receiver, and decoder.

Run `.venv/bin/python IndependentReceiver/test_app_bridge.py` from `IndependentWirelessReceiver` for the offline bridge tests. The synthetic fixture checks selected-frame pixel preservation and that subprocess cleanup completes; it is not physical-device evidence. The actual app was separately exercised with live HomeView video and saved an unscaled 1088 × 1088 PNG.
