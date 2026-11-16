# Physical reverse-screen investigation — November 15, 2026

## Evidence and limits

Physical target: freshly discovered Living Room HomeView, HomeAccessory17,1, OS 27.2, AirPlay port 7000. Tested Mac: Apple Silicon macOS 27.3 (26C5035r). Addresses below are session observations, not configuration defaults.

Normal HAP pairing and encrypted pair verification succeeded using a fresh device-displayed PIN. Private credentials remain in `../homeview-pairing.private`, mode 0600, excluded from source control. No system credentials were accessed.

The pinned pyatv 0.18.0 needs `X-Apple-Client-Name` during pair-pin-start and pair-setup for the physical device's PIN UI. Its normal finish-pairing client name arrives too late. `NamedPairingConnection` scopes that header to those paths and leaves verification unchanged. Primary upstream evidence: [PR #2894](https://github.com/postlund/pyatv/pull/2894), [HomeAccessory report #2951](https://github.com/postlund/pyatv/issues/2951).

After verification, GET /info returned 403 without an AirPlay user agent and 200 with `User-Agent: AirPlay/320.20`. A 403 here was not proof of failed cryptography. Authenticated metadata returned the correct model and `canRecordScreenStream=false`; the meaning of that flag for reverse-screen sending is not established.

## Native payload research

Read-only disassembly/static constant inspection of the installed AirPlayReceiver and AirPlaySender frameworks supplied these observations. Addresses are specific to this macOS build and are research references, not callable offsets in the prototype. No native receiver activation, restricted entitlements, security changes, or Keychain extraction was used.

- `_vhelper_handleCurrentEndpointChanged` copies its receiver deviceInfo dictionary, adds NetworkPort and IsValeria, then sends APValeria.
- `_APValeriaHelperReceiverStart` obtains that deviceInfo from the native receiver. `_AirPlayReceiverServerCopyProperty` resolves it through advertiser information, not the wire GET /info field names.
- `_endpoint_sendControlCommand` (Sender 0x209396eac) wraps the name as `type` and the dictionary as `params`.
- `_airplayReqProcessor_requestProcessCommand` APValeria branch (Receiver 0x21feb9b08) copies params, derives NetworkAddress from the control peer, adds IsP2P, and posts an endpoint-creation notification. Its successful response does not establish an eventual stream.
- `_manager_handleCreateEndpointWithEndpointInfoNotification` (Sender 0x2092e1fa4) requires NetworkAddress, parses deviceID, reads NetworkPort/IsP2P/IsValeria, creates and injects an endpoint. Compatibility of this path with the independent receiver is still unverified.

The independent payload maps only metadata actually supplied by its running receiver:

| Native advertiser field | Independent GET /info field |
| --- | --- |
| deviceID | deviceID |
| deviceName | name |
| deviceModel | model |
| features | features |
| airPlayVersion | sourceVersion |
| publicKey | pk converted from own 32-byte public key to 64-character hexadecimal string |

It additionally includes its actual listening NetworkPort and IsValeria=true. NetworkAddress is left to the authenticated peer handling. Other native fields such as protocolVersion and publicCUAirPlayPairingIdentity were observed as constant names, but their necessity and values have not been established; no system pairing identities are copied or invented.

## Bounded physical runs

Directories are relative to `IndependentWirelessReceiver/captures/`. Logs are private; do not publish them because future logs may contain PINs.

| Session | Experiment | Observed result |
| --- | --- | --- |
| 20261115-173650-ureo8267 | Original command, no AirPlay user agent | 403; no video |
| 20261115-173909-65he76a3 | AirPlay user agent, original speculative aliases | HTTP 200, empty body; no video after 60 seconds |
| 20261115-174529-g2cd_gwr | Corrected native advertiser field names, hostname resolving to IPv6 | HTTP 200, empty body; no video after 30 seconds |
| 20261115-174708-ytnm4kzg | Corrected fields, freshly resolved IPv4 192.168.1.210 | HTTP 200, empty body; zero video packets |
| 20261115-175016-gfj_ewyb | Corrected fields, RTSP/1.0 command with CSeq | 200, empty body; no video after 30 seconds |
| 20261115-175347-ppth4gxs | Freshly resolved IPv4, control-only SETUP, encrypted event channel, RECORD, RTSP command and feedback | Setup and command succeeded; zero video packets after 30 seconds |

The receiver supports IPv4 and IPv6 listeners. In the corrected runs, only localhost connected to read receiver metadata; no remote connection or secondary pairing PIN was observed. Read-only macOS firewall queries reported the firewall and block-all mode disabled; no setting was changed. This does not rule out every inbound-network issue.

## Successful public-key type correction

Further read-only inspection established that the native advertiser `publicKey` property is a string, not CFData. In the installed macOS 27.3 framework, `_APAdvertiserInfoCreateWithDeviceTXTRecordDataAndDeviceName` obtains the TXT public key through `APSTXTRecordUtilsCopyCFStringFromTXTRecord` (stub 0x22011b7c0) and stores it at key `publicKey` (constant 0x26ba14bb0), around 0x21fec0b88–0x21fec0bc0. This is distinct from the binary `pk` returned by GET /info. `control.py` now validates its receiver's 32-byte key and converts it to lowercase hexadecimal. No identity or capability value was borrowed from Apple's system pairing records.

| Session | Result after this correction |
| --- | --- |
| 20261115-183629-993ptylw | First physical connection back, PAIR-PIN-START, receiver PIN displayed. The short window ended before receiver pairing completed. No video. |
| 20261115-183737-14_2flj1 | Four-minute control-session run. Owner entered the new receiver PIN on HomeView. All three legacy pair-setup-pin requests completed, model HomeAccessory17,1 was admitted, receiver pairing completed, and H.264 video arrived. |

The owner reported Unable to Connect again during the successful run. The captured first frame contains that dialog, while the bitstream proves video was being sent. Do not treat the UI error as definitive evidence of failed capture; its cause remains unresolved. No automated PIN relay was used: the owner entered the receiver-generated PIN directly on HomeView.

The receiver was stopped cleanly after video was obtained. The original runner then completed with exit 0 and generated `received.png` and `received.report.json` from the closed bitstream. The earlier `verified-first-frame.png` preview was decoded while reception was active; its console source hash was transient and is **not** the final evidence hash. The closed-source report below is authoritative.

### Physical evidence

All files below are private under `../captures/20261115-183737-14_2flj1/`, excluded from source control:

- `received.h264`: 119,404,910 bytes; SHA-256 `73eabdd2ab16b63f31e7e77a8eb472e7c17896efd2e4342b71f598534c95cd97`.
- `received.report.json`: coded size 1088×1088; first decoded visible frame 1088×1088; PNG size 1088×1088; decoded RGB pixels preserved exactly.
- `received.png`: unscaled RGB24 PNG, matching the real source frame; decoded RGB SHA-256 `cd78ef110ee0203b162f25a0a915030040f4087644e4d30c67e5e3bdac9cb491`.
- `sps-evidence.json`: independently extracted with FFmpeg trace_headers, without re-encoding: pic_width_in_mbs_minus1=67, pic_height_in_map_units_minus1=67, frame_mbs_only_flag=1, frame_cropping_flag=0. Thus 68×16 by 68×16 gives full 1088×1088 visible content, not a 1080 crop inside 1088 coded padding.

PNG is lossless relative to decoded RGB. The wireless H.264 stream remains compressed video; this does not establish panel-framebuffer losslessness or HDR preservation.

## Remaining work

The owner confirmed that QuickTime displays live wireless video on this Mac and disconnected it before the control-session experiment. The optional session setup follows the pinned pyatv `ap2_session.py` event-channel path and uses fresh verified keys; no MRP data stream is opened. Local tests verify encrypted event responses and socket cleanup on RECORD failure. The optional path now automatically resolves hostnames to IPv4 because pyatv 0.18.0 assumes IPv4 in event-channel peer handling and RTSP URI construction.

Investigate the spurious connection-error dialog and improve capture usability while preserving the working app. Manual receiver PIN entry is demonstrated; an automatic relay remains unimplemented. Reuse of this prototype's own receiver identity could reduce repeated prompts but has not been implemented. Direct-command activation without control SETUP has not been retested since the public-key type fix, so do not attribute success to removing or requiring SETUP without further evidence.

The successful path now uses a freshly resolved IPv4 control session, corrected advertiser metadata, an encrypted event channel, RECORD/feedback, and manual normal reverse PIN pairing. The former standard pipeline result remains 1080×1080; this independent path has now separately demonstrated 1088×1088 visible source pixels.

## Startup-frame quality follow-up

The owner found the initial PNG visibly compressed when opened at 100%. Four later frames (90, 300, 900, 1800) were decoded without scaling from the same completed physical bitstream. The owner confirmed the later images looked much better. Frame 300 and 1800 were then exported through the updated verifier and compared pixel-for-pixel with their selected source frames; both are 1088×1088. The source hash is unchanged.

`quality-investigation/quantization-samples.json` records H.264 slice starting QP at selected indices: frame 0 = 26, frame 30 = 6, frame 90 = 3, frame 150 = 17, frame 300 = 0. These observations support lower quantization later in this capture but are not a global quality score, do not account for macroblock QP deltas, and do not make the 4:2:0 H.264 source lossless. No exact time offsets are claimed from the raw elementary stream's inferred frame rate.

`verify_capture.py --frame-index N` selects the zero-based decoded frame and verifies dimensions and RGB equality for that same frame. The capture runner now defaults to frame 300 to avoid automatically exporting the very first startup frame. The standalone verifier keeps frame 0 as its default. An unavailable index fails explicitly instead of silently substituting or duplicating a frame. Local synthetic red/blue frames test exact selection and rejection of unavailable indices.

No sharpening, resizing, generative reconstruction, receiver bitrate change, or codec switch was used. HEVC capability exists in the bundled UxPlay library but was not enabled or tested because later-frame selection resolved the reported visible problem in this capture. Controlled quality comparisons against QuickTime and a general best-frame selector remain future work.
