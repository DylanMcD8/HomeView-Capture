import AppKit
import AVFoundation
import CoreMediaIO
import CoreImage
import ImageIO
import UniformTypeIdentifiers

func enableScreens() {
    for key in [kCMIOHardwarePropertyAllowScreenCaptureDevices, kCMIOHardwarePropertyAllowWirelessScreenCaptureDevices] {
        var address = CMIOObjectPropertyAddress(mSelector: UInt32(key), mScope: UInt32(kCMIOObjectPropertyScopeGlobal), mElement: UInt32(kCMIOObjectPropertyElementMain))
        var yes: UInt32 = 1
        let status = CMIOObjectSetPropertyData(CMIOObjectID(kCMIOObjectSystemObject), &address, 0, nil, 4, &yes)
        NSLog("Screen discovery property %u returned %d", key, status)
    }
}

final class Capture: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate {
    let queue = DispatchQueue(label: "HomeViewCapture.session")
    let frames = DispatchQueue(label: "HomeViewCapture.frames")
    let context = CIContext(options: [.cacheIntermediates: false])
    var session: AVCaptureSession?
    var lastPreview = 0.0
    var onFrame: ((CGImage, String) -> Void)?
    var onStatus: ((String) -> Void)?
    var onError: ((String) -> Void)?
    var generation = 0
    let stateLock = NSLock()
    var activeOutput: AVCaptureVideoDataOutput?
    func stop(completion: (() -> Void)? = nil) {
        queue.async {
            self.generation += 1
            self.stateLock.lock(); self.activeOutput = nil; self.stateLock.unlock()
            self.session?.stopRunning()
            self.session = nil
            if let completion { DispatchQueue.main.async(execute: completion) }
        }
    }
    func start(_ device: AVCaptureDevice, formatIndex: Int?) {
        queue.async {
            self.generation += 1
            self.session?.stopRunning()
            self.session = nil
            do {
                let session = AVCaptureSession()
                session.beginConfiguration()
                let input = try AVCaptureDeviceInput(device: device)
                guard session.canAddInput(input) else { throw NSError(domain: "Capture", code: 1, userInfo: [NSLocalizedDescriptionKey: "This source cannot be opened as a capture input."]) }
                session.addInput(input)
                if let index = formatIndex, device.formats.indices.contains(index) {
                    try device.lockForConfiguration()
                    device.activeFormat = device.formats[index]
                    device.unlockForConfiguration()
                } else if session.canSetSessionPreset(.hd4K3840x2160) {
                    session.sessionPreset = .hd4K3840x2160
                } else if session.canSetSessionPreset(.photo) {
                    session.sessionPreset = .photo
                } else if session.canSetSessionPreset(.high) {
                    session.sessionPreset = .high
                }
                let output = AVCaptureVideoDataOutput()
                // No width/height, scaling, crop, or aspect-ratio override is requested.
                output.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
                output.alwaysDiscardsLateVideoFrames = true
                output.setSampleBufferDelegate(self, queue: self.frames)
                guard session.canAddOutput(output) else { throw NSError(domain: "Capture", code: 2, userInfo: [NSLocalizedDescriptionKey: "This source does not expose decoded video frames."]) }
                session.addOutput(output)
                session.commitConfiguration()
                self.session = session
                self.stateLock.lock(); self.lastPreview = 0; self.activeOutput = output; self.stateLock.unlock()
                session.startRunning()
                let generation = self.generation
                DispatchQueue.main.async { self.onStatus?("Connected to \(device.localizedName). Waiting for a frame…") }
                self.queue.asyncAfter(deadline: .now() + 12) {
                    self.stateLock.lock(); let hasFrame = self.lastPreview != 0; self.stateLock.unlock()
                    if self.generation == generation && !hasFrame {
                        DispatchQueue.main.async { self.onError?("No frames yet. Unlock HomeView and close QuickTime/Bezel if they are using it, then reconnect.") }
                    }
                }
            } catch {
                DispatchQueue.main.async { self.onError?(error.localizedDescription) }
            }
        }
    }
    func captureOutput(_ output: AVCaptureOutput, didOutput sample: CMSampleBuffer, from connection: AVCaptureConnection) {
        guard let buffer = CMSampleBufferGetImageBuffer(sample) else { return }
        let now = ProcessInfo.processInfo.systemUptime
        // Limit preview work, never change the pixels or dimensions of an exported frame.
        stateLock.lock()
        guard output === activeOutput, now - lastPreview >= 1.0 / 20.0 else { stateLock.unlock(); return }
        lastPreview = now
        stateLock.unlock()
        let width = CVPixelBufferGetWidth(buffer), height = CVPixelBufferGetHeight(buffer)
        let input = CIImage(cvPixelBuffer: buffer)
        let space = input.colorSpace ?? CGColorSpace(name: CGColorSpace.sRGB)!
        guard let image = context.createCGImage(input, from: CGRect(x: 0, y: 0, width: width, height: height), format: .RGBA8, colorSpace: space) else { return }
        var detail = "\(width) × \(height) pixels • PNG • No resizing"
        if let format = CMSampleBufferGetFormatDescription(sample) {
            let clean = CMVideoFormatDescriptionGetCleanAperture(format, originIsAtTopLeft: true)
            if Int(clean.width) != width || Int(clean.height) != height {
                detail += " • Clean aperture \(Int(clean.width)) × \(Int(clean.height))"
            }
        }
        DispatchQueue.main.async {
            self.stateLock.lock(); let current = output === self.activeOutput; self.stateLock.unlock()
            if current { self.onFrame?(image, detail) }
        }
    }
}

final class App: NSObject, NSApplicationDelegate, NSToolbarDelegate {
    let capture = Capture(), native = NativeWirelessCapture(), discovery = HomeViewDiscovery()
    let modeMenu = NSPopUpButton(), devicesMenu = NSPopUpButton()
    let connectButton = NSButton(title: "Connect", target: nil, action: nil)
    let connectionLabel = NSTextField(wrappingLabelWithString: "Not connected")
    let preview = HomeViewPreview(frame: .zero)
    var window: NSWindow!
    var endpoints: [HomeViewEndpoint] = []
    var devices: [AVCaptureDevice] = []
    var nativeMode: Bool { modeMenu.indexOfSelectedItem == 0 }
    var connectionToken = UUID()
    var connected = false, feedActive = false, frozen = false
    var activeName = "HomeView"
    var sourceDimensions: String?
    var latest: CGImage?
    var nativePNG: Data?
    var folder = FileManager.default.urls(for: .desktopDirectory, in: .userDomainMask).first!
    var discoveryTimer: Timer?
    var pairingAlert: NSAlert?
    var errorAlert: NSAlert?
    let screenshotSound = NSSound(contentsOfFile: "/System/Library/Components/CoreAudio.component/Contents/SharedSupport/SystemSounds/system/Screen Capture.aif", byReference: true)
    var toolbarItems: [String: NSToolbarItem] = [:]

    func applicationDidFinishLaunching(_ note: Notification) {
        enableScreens()
        if let path = UserDefaults.standard.string(forKey: "SaveFolder") { folder = URL(fileURLWithPath: path, isDirectory: true) }
        preview.showsFrame = UserDefaults.standard.object(forKey: "ShowDeviceFrame") as? Bool ?? true
        makeMenu()
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 640, height: 740), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "HomeView Capture"
        window.isReleasedWhenClosed = false
        let toolbar = NSToolbar(identifier: "CaptureToolbar")
        toolbar.delegate = self; toolbar.displayMode = .iconOnly; toolbar.allowsUserCustomization = false
        window.toolbar = toolbar; window.toolbarStyle = .unified
        let root = NSView(); window.contentView = root
        modeMenu.addItems(withTitles: ["Wi-Fi (Full Quality)", "System Capture (Compressed)"])
        modeMenu.target = self; modeMenu.action = #selector(modeChanged)
        devicesMenu.target = self; devicesMenu.action = #selector(deviceChanged)
        devicesMenu.setContentHuggingPriority(.defaultLow, for: .horizontal)
        devicesMenu.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        connectButton.target = self; connectButton.action = #selector(connectDevice)
        connectionLabel.font = .systemFont(ofSize: 20, weight: .semibold)
        connectionLabel.maximumNumberOfLines = 2
        let choose = NSTextField(labelWithString: "Connection Options")
        let sourceRow = NSStackView(views: [choose, modeMenu, devicesMenu, connectButton, NSButton(title: "Refresh", target: self, action: #selector(refreshDevices))])
        sourceRow.orientation = .horizontal; sourceRow.spacing = 6; sourceRow.alignment = .centerY
        modeMenu.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        modeMenu.toolTip = "Choose Wi-Fi (Full Quality) or System Capture (Compressed)"
        for view in [connectionLabel, preview, sourceRow] { view.translatesAutoresizingMaskIntoConstraints = false; root.addSubview(view) }
        NSLayoutConstraint.activate([
            connectionLabel.topAnchor.constraint(equalTo: preview.bottomAnchor, constant: 12),
            connectionLabel.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 20),
            connectionLabel.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -20),
            preview.topAnchor.constraint(equalTo: root.topAnchor, constant: 16),
            preview.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 16),
            preview.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -16),
            connectionLabel.bottomAnchor.constraint(equalTo: sourceRow.topAnchor, constant: -12),
            preview.heightAnchor.constraint(greaterThanOrEqualToConstant: 60),
            sourceRow.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 20),
            sourceRow.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -20),
            sourceRow.heightAnchor.constraint(equalToConstant: 28),
            sourceRow.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -16),
            modeMenu.widthAnchor.constraint(greaterThanOrEqualToConstant: 66),
            devicesMenu.widthAnchor.constraint(greaterThanOrEqualToConstant: 70)
        ])
        capture.onStatus = { [weak self] message in guard let self, !self.nativeMode else { return }; self.setStatus(message) }
        capture.onError = { [weak self] message in guard let self, !self.nativeMode else { return }; self.connectionFailed(message) }
        capture.onFrame = { [weak self] image, _ in guard let self, !self.nativeMode else { return }; self.receive(image, png: nil) }
        native.onPreview = { [weak self] image in
            guard let self, self.connected, self.nativeMode, !self.feedActive else { return }
            self.dismissPairingAlert()
            self.preview.isSettling = true
            self.sourceDimensions = "\(image.width) × \(image.height)"
            self.updateConnectionLabel()
            self.preview.image = NSImage(cgImage: image, size: NSSize(width: image.width, height: image.height))
            self.preview.status = "Letting the image settle…"
        }
        native.onFrame = { [weak self] image, data in guard let self, self.nativeMode else { return }; self.receive(image, png: data) }
        native.onStatus = { [weak self] message in self?.setStatus(message) }
        native.onError = { [weak self] message in self?.connectionFailed(message) }
        native.onReceiverPIN = { [weak self] pin in self?.showReceiverPIN(pin) }
        native.onPairingRequired = { [weak self] in self?.requestPairingPIN() }
        native.onStopped = { [weak self] in
            guard let self, self.connected else { return }
            let wasActive = self.feedActive
            self.disconnectDevice(message: "Feed ended. Connect to try again.")
            if wasActive { self.showAlert("Connection ended", "The HomeView feed ended. Click Connect to reconnect.") }
        }
        native.onEstablished = { [weak self] in self?.dismissPairingAlert() }
        discovery.onDevices = { [weak self] values in
            guard let self else { return }; self.endpoints = values
            if self.nativeMode && !self.connected { self.refreshDevices() }
        }
        discovery.onError = { [weak self] message in guard let self, self.nativeMode else { return }; self.showAlert("Discovery unavailable", message) }
        discovery.start(); refreshDevices(); updateToolbar()
        window.center(); window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
        window.minSize = NSSize(width: 621, height: 752)
        discoveryTimer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in if self?.connected == false { self?.refreshDevices() } }
        if let position = CommandLine.arguments.firstIndex(of: "--receiver-replay"), CommandLine.arguments.indices.contains(position + 1) {
            beginConnection(name: "Recorded HomeView")
            native.start(HomeViewEndpoint(name: activeName, host: "localhost", port: 7000), replay: CommandLine.arguments[position + 1])
        }
    }
    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        [NSToolbarItem.Identifier.flexibleSpace] + ["freeze", "copy", "frame", "save"].map { NSToolbarItem.Identifier(rawValue: $0) }
    }
    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] { toolbarDefaultItemIdentifiers(toolbar) }
    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier identifier: NSToolbarItem.Identifier, willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        let actions: [String: (String, String, Selector)] = [
            "freeze": ("Freeze Feed", "pause.rectangle", #selector(toggleFreeze)), "copy": ("Copy Screenshot", "document.on.clipboard", #selector(copyPNG)),
            "frame": ("Show/Hide Device Frame", "square.slash", #selector(toggleFrame)), "save": ("Take Screenshot", "camera.viewfinder", #selector(savePNG))]
        guard let (label, symbol, action) = actions[identifier.rawValue] else { return nil }
        let item = NSToolbarItem(itemIdentifier: identifier)
        item.label = label; item.toolTip = label; item.image = NSImage(systemSymbolName: symbol, accessibilityDescription: label)
        item.target = self; item.action = action; item.autovalidates = false
        toolbarItems[identifier.rawValue] = item
        return item
    }
    func updateToolbar() {
        for key in ["freeze", "copy", "save"] { toolbarItems[key]?.isEnabled = latest != nil }
        toolbarItems["freeze"]?.isEnabled = feedActive && latest != nil
        toolbarItems["freeze"]?.label = frozen ? "Resume Feed" : "Freeze Feed"
        toolbarItems["freeze"]?.image = NSImage(systemSymbolName: frozen ? "play.rectangle" : "pause.rectangle", accessibilityDescription: frozen ? "Resume Feed" : "Freeze Feed")
        toolbarItems["freeze"]?.toolTip = frozen ? "Resume Feed" : "Freeze Feed"
        toolbarItems["frame"]?.image = NSImage(systemSymbolName: preview.showsFrame ? "square.slash" : "square", accessibilityDescription: preview.showsFrame ? "Hide Frame" : "Show Frame")
    }
    func updateConnectionLabel() {
        var parts = [(feedActive || preview.isSettling) ? "Viewing \(activeName)" : "Connecting to \(activeName)…"]
        if let sourceDimensions { parts.append(sourceDimensions) }
        if frozen { parts.append("Feed Frozen") }
        connectionLabel.stringValue = parts.joined(separator: " • ")
    }
    @objc func toggleFreeze() { guard feedActive else { return }; frozen.toggle(); updateConnectionLabel(); updateToolbar() }
    @objc func toggleFrame() { preview.showsFrame.toggle(); UserDefaults.standard.set(preview.showsFrame, forKey: "ShowDeviceFrame"); updateToolbar() }
    func setStatus(_ message: String) { if !feedActive { preview.status = message } }
    func receive(_ image: CGImage, png: Data?) {
        guard connected else { return }
        dismissPairingAlert()
        feedActive = true; preview.isSettling = false; preview.status = nil
        guard !frozen else { updateConnectionLabel(); return }
        sourceDimensions = "\(image.width) × \(image.height)"
        updateConnectionLabel()
        latest = image; nativePNG = png
        preview.image = NSImage(cgImage: image, size: NSSize(width: image.width, height: image.height))
        preview.toolTip = "\(image.width) × \(image.height) source pixels"
        updateToolbar()
    }
    func beginConnection(name: String) {
        connectionToken = UUID(); activeName = name; connected = true; feedActive = false; frozen = false; sourceDimensions = nil
        latest = nil; nativePNG = nil; preview.image = nil; preview.isSettling = false
        connectButton.title = "Disconnect"; connectionLabel.stringValue = "Connecting to \(name)…"
        modeMenu.isEnabled = false; devicesMenu.isEnabled = false
        preview.status = "Connecting…"; updateToolbar()
    }
    func disconnectDevice(message: String = "Disconnected. Choose a feed and connect.") {
        connectionToken = UUID(); connected = false; feedActive = false
        capture.stop(); native.stop(); dismissPairingAlert(); preview.isSettling = false
        connectButton.title = "Connect"; connectionLabel.stringValue = "Not connected"
        modeMenu.isEnabled = true; devicesMenu.isEnabled = true; preview.status = message; updateToolbar()
    }
    func connectionFailed(_ message: String) {
        disconnectDevice(message: "Unable to connect. Try again.")
        showAlert("Unable to connect", message)
    }
    func dismissPairingAlert() {
        guard let alert = pairingAlert else { return }
        pairingAlert = nil
        if alert.window.sheetParent != nil { window.endSheet(alert.window, returnCode: .abort) }
    }
    func showReceiverPIN(_ pin: String) {
        dismissPairingAlert()
        let alert = NSAlert(); alert.messageText = "Enter this code on HomeView"
        alert.informativeText = "Keep this window open while HomeView connects."
        let code = NSTextField(labelWithString: pin)
        code.font = .monospacedDigitSystemFont(ofSize: 36, weight: .semibold); code.alignment = .center
        code.frame = NSRect(x: 0, y: 0, width: 260, height: 50)
        alert.accessoryView = code; alert.addButton(withTitle: "Cancel")
        pairingAlert = alert
        let token = connectionToken
        alert.beginSheetModal(for: window) { [weak self] response in
            guard let self, self.connectionToken == token, self.pairingAlert === alert else { return }
            self.pairingAlert = nil
            if response == .alertFirstButtonReturn { self.disconnectDevice(message: "Connection cancelled.") }
        }
    }
    func requestPairingPIN() {
        dismissPairingAlert()
        let alert = NSAlert(); alert.messageText = "Pair with HomeView"
        alert.informativeText = "Enter the PIN displayed on HomeView, including any leading zeroes."
        let field = NSSecureTextField(frame: NSRect(x: 0, y: 0, width: 240, height: 24))
        alert.accessoryView = field; alert.addButton(withTitle: "Pair"); alert.addButton(withTitle: "Cancel")
        pairingAlert = alert
        let token = connectionToken
        alert.beginSheetModal(for: window) { [weak self] response in
            guard let self, self.connectionToken == token, self.pairingAlert === alert else { return }
            self.pairingAlert = nil
            guard response == .alertFirstButtonReturn else { self.disconnectDevice(message: "Pairing cancelled."); return }
            guard !field.stringValue.isEmpty && field.stringValue.utf8.allSatisfy({ $0 >= 48 && $0 <= 57 }) else {
                self.showAlert("Enter the pairing code", "Use only the digits shown on HomeView, including leading zeroes.") { [weak self] in if self?.connectionToken == token { self?.requestPairingPIN() } }
                return
            }
            self.native.submitPIN(field.stringValue)
        }
        alert.window.makeFirstResponder(field)
    }
    func showAlert(_ title: String, _ message: String, completion: (() -> Void)? = nil) {
        if let existing = errorAlert, existing.messageText == title && existing.informativeText == message { return }
        if window.attachedSheet != nil {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { [weak self] in self?.showAlert(title, message, completion: completion) }
            return
        }
        let alert = NSAlert(); alert.messageText = title; alert.informativeText = message; alert.addButton(withTitle: "OK")
        errorAlert = alert
        alert.beginSheetModal(for: window) { [weak self] _ in self?.errorAlert = nil; completion?() }
    }
    @objc func modeChanged() {
        disconnectDevice(); latest = nil; nativePNG = nil; preview.image = nil; updateToolbar()
        devices = []; refreshDevices(); preview.status = "Choose a feed and connect."
    }
    @objc func deviceChanged() {}
    @objc func refreshDevices() {
        guard !connected else { return }
        let previous = devicesMenu.titleOfSelectedItem
        devicesMenu.removeAllItems()
        if nativeMode {
            devicesMenu.addItems(withTitles: endpoints.map(\.name))
        } else {
            var seen = Set<String>()
            let found = AVCaptureDevice.devices(for: .muxed) + AVCaptureDevice.DiscoverySession(deviceTypes: [.external], mediaType: .video, position: .unspecified).devices
            devices = found.filter { seen.insert($0.uniqueID).inserted }
            devicesMenu.addItems(withTitles: devices.map(\.localizedName))
        }
        if let previous, devicesMenu.itemTitles.contains(previous) { devicesMenu.selectItem(withTitle: previous) }
        else if let index = devicesMenu.itemTitles.firstIndex(where: { $0.contains("HomeView") }) { devicesMenu.selectItem(at: index) }
        if devicesMenu.numberOfItems == 0 { devicesMenu.addItem(withTitle: "Searching for HomeView…") }
    }
    @objc func connectDevice() {
        if connected { disconnectDevice(); return }
        if nativeMode {
            guard endpoints.indices.contains(devicesMenu.indexOfSelectedItem) else { showAlert("No HomeView found", "Keep HomeView on the same Wi-Fi network and allow Local Network access for HomeView Capture, then refresh."); return }
            let endpoint = endpoints[devicesMenu.indexOfSelectedItem]; beginConnection(name: endpoint.name)
            let token = connectionToken
            capture.stop { [weak self] in guard let self, self.connectionToken == token else { return }; self.native.start(endpoint) }
        } else {
            guard devices.indices.contains(devicesMenu.indexOfSelectedItem) else { showAlert("No device found", "Confirm the device is paired for system capture, then refresh."); return }
            let device = devices[devicesMenu.indexOfSelectedItem]; beginConnection(name: device.localizedName)
            let token = connectionToken
            AVCaptureDevice.requestAccess(for: .video) { [weak self] granted in DispatchQueue.main.async {
                guard let self, self.connectionToken == token else { return }
                if granted { self.capture.start(device, formatIndex: nil) }
                else { self.connectionFailed("Allow Camera access for HomeView Capture in System Settings → Privacy & Security. macOS uses this permission for device-screen capture.") }
            } }
        }
    }
    @objc func savePNG() {
        guard let image = latest else { return }
        do {
            let formatter = DateFormatter(); formatter.locale = Locale(identifier: "en_US_POSIX"); formatter.dateFormat = "yyyy-MM-dd_HH-mm-ss-SSS"
            let name = "HomeView-\(formatter.string(from: Date()))-\(UUID().uuidString.prefix(4)).png"
            try (nativePNG ?? PNGEncoder.encode(image)).write(to: folder.appendingPathComponent(name), options: .atomic)
            playScreenshotSound()
            NSAccessibility.post(element: preview, notification: .announcementRequested, userInfo: [.announcement: "Screenshot saved", .priority: NSAccessibilityPriorityLevel.medium.rawValue])
        } catch { showAlert("Couldn’t save screenshot", "\(error.localizedDescription)\nChoose a writable folder using Set Save Location…") }
    }
    @objc func copyPNG() {
        guard let image = latest else { return }
        do {
            let data = try nativePNG ?? PNGEncoder.encode(image)
            NSPasteboard.general.clearContents()
            if !NSPasteboard.general.setData(data, forType: .png) { throw NSError(domain: "Capture", code: 1, userInfo: [NSLocalizedDescriptionKey: "The clipboard is unavailable. Please try again."]) }
            playScreenshotSound()
        } catch { showAlert("Couldn’t copy screenshot", error.localizedDescription) }
    }
    func playScreenshotSound() { screenshotSound?.stop(); screenshotSound?.play() }
    @objc func chooseFolder() {
        let panel = NSOpenPanel(); panel.canChooseFiles = false; panel.canChooseDirectories = true; panel.canCreateDirectories = true; panel.directoryURL = folder
        panel.beginSheetModal(for: window) { [weak self] response in
            if response == .OK, let url = panel.url { self?.folder = url; UserDefaults.standard.set(url.path, forKey: "SaveFolder") }
        }
    }
    func makeMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem(); main.addItem(appItem); appItem.submenu = NSMenu()
        appItem.submenu?.addItem(withTitle: "Quit HomeView Capture", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let fileItem = NSMenuItem(); main.addItem(fileItem); fileItem.submenu = NSMenu(title: "File")
        for (title, action, key) in [("Take Screenshot", #selector(savePNG), "s"), ("Copy", #selector(copyPNG), "c"), ("Set Save Location…", #selector(chooseFolder), "")] {
            let item = fileItem.submenu!.addItem(withTitle: title, action: action, keyEquivalent: key); item.target = self; item.keyEquivalentModifierMask = [.control, .command]
        }
        let viewItem = NSMenuItem(); main.addItem(viewItem); viewItem.submenu = NSMenu(title: "View")
        for (title, action) in [("Freeze Feed", #selector(toggleFreeze)), ("Show/Hide Frame", #selector(toggleFrame))] {
            let item = viewItem.submenu!.addItem(withTitle: title, action: action, keyEquivalent: ""); item.target = self
        }
        NSApp.mainMenu = main
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ note: Notification) { discoveryTimer?.invalidate(); discovery.stop(); capture.stop(); native.stop() }
}
let application = NSApplication.shared
application.setActivationPolicy(.regular)
let delegate = App()
application.delegate = delegate
application.run()
