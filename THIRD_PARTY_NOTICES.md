# Third-party components

HomeView Capture's independent receiver includes modified UxPlay and PlayFair code under GNU GPL version 3. The source release includes these components, their original copyright notices, all local changes, and build scripts. The original upstream code remains attributed to its authors. See IndependentWirelessReceiver/UxPlay/LICENSE and the notices within that tree.

The bundled FFmpeg 7.0.3 decoder is built from official source with optional external libraries disabled and no GPL-only FFmpeg features enabled. Its applicable license is LGPL version 2.1 or later. The source archive and exact build configuration are included with the source release. A user can rebuild and replace the decoder; modifying a signed app requires re-signing their modified copy.

The frozen Python runtime is CPython 3.12.14, with pyatv 0.18.0, srptools 1.0.1, and their pinned dependencies. PyInstaller has a bootloader exception permitting redistribution of frozen applications. Runtime dependency versions and license metadata are in ReleaseSources/Licenses/python-packages.json and ReleaseTools/runtime-lock.txt. Individual license texts, including the LGPL zeroconf license, accompany the app in Contents/Resources/ThirdPartyLicenses.

OpenSSL, libplist, XZ/liblzma, and mpdecimal notices are included alongside the Python and receiver notices. Apple system frameworks are provided by macOS and are not redistributed.

Generated pairing credentials, receiver keys, captures, session logs, signing private keys, and notarization credentials are never included in release archives. No Apple private framework binaries are bundled.

The HomeView device frame asset and AppKit geometry/alpha-hit-testing implementation were copied or adapted, at the owner's request, from the local HomeView emulator project (VPhoneHomeViewFrame.swift and VPhoneDisplayContainerView.swift). Its MIT copyright and license notice is preserved in Resources/HomeViewFrame-LICENSE.txt and in the app bundle. This reuse is limited to visual presentation; no emulator runtime or private entitlements are included.
