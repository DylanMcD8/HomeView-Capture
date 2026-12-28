import AppKit
import ImageIO

struct HomeViewEndpoint {
    let name: String
    let host: String
    let port: Int
}

final class HomeViewDiscovery: NSObject, NetServiceBrowserDelegate, NetServiceDelegate {
    // Keep in sync with control.py and receiver.cpp.
    private static let supportedModels: Set<String> = ["HomeAccessory17,1", "HomeAccessory17,2"]
    private let browser = NetServiceBrowser()
    private var services: [NetService] = []
    private var resolved: [String: HomeViewEndpoint] = [:]
    var onDevices: (([HomeViewEndpoint]) -> Void)?
    var onError: ((String) -> Void)?
    func start() {
        browser.delegate = self
        browser.searchForServices(ofType: "_airplay._tcp.", inDomain: "local.")
    }
    func stop() { browser.stop(); services.forEach { $0.stop() } }
    private func key(_ service: NetService) -> String { service.name + "." + service.type + service.domain }
    private func publish() { onDevices?(resolved.values.sorted { $0.name < $1.name }) }
    func netServiceBrowser(_ browser: NetServiceBrowser, didFind service: NetService, moreComing: Bool) {
        services.append(service); service.delegate = self; service.resolve(withTimeout: 8)
    }
    func netServiceDidResolveAddress(_ sender: NetService) {
        let txt = NetService.dictionary(fromTXTRecord: sender.txtRecordData() ?? Data())
        let model = String(data: txt["model"] ?? txt["am"] ?? Data(), encoding: .utf8)
        guard let model, Self.supportedModels.contains(model), let host = sender.hostName, sender.port > 0 else { return }
        resolved[key(sender)] = HomeViewEndpoint(name: sender.name, host: host, port: sender.port)
        publish()
    }
    func netServiceBrowser(_ browser: NetServiceBrowser, didRemove service: NetService, moreComing: Bool) {
        resolved.removeValue(forKey: key(service)); services.removeAll { key($0) == key(service) }; publish()
    }
    func netServiceBrowser(_ browser: NetServiceBrowser, didNotSearch errorDict: [String: NSNumber]) {
        onError?("Discovery unavailable. Allow HomeView Capture in Privacy & Security → Local Network, then reopen the app.")
    }
}

final class NativeWirelessCapture {
    var onFrame: ((CGImage, Data) -> Void)?
    var onPreview: ((CGImage) -> Void)?
    var onStatus: ((String) -> Void)?
    var onError: ((String) -> Void)?
    var onEstablished: (() -> Void)?
    var onReceiverPIN: ((String) -> Void)?
    var onPairingRequired: (() -> Void)?
    var onStopped: (() -> Void)?
    private var process: Process?
    private var input: Pipe?
    private var generation = UUID()
    private let worker = DispatchQueue(label: "HomeViewCapture.native.events")
    static var projectRoot: URL {
        let override = ProcessInfo.processInfo.environment["HOMEVIEW_PROJECT_ROOT"]
        if let override { return URL(fileURLWithPath: override, isDirectory: true) }
        var candidate = Bundle.main.bundleURL.deletingLastPathComponent()
        while candidate.path != "/" {
            if FileManager.default.fileExists(atPath: candidate.appendingPathComponent("IndependentWirelessReceiver").path) { return candidate }
            candidate.deleteLastPathComponent()
        }
        return Bundle.main.bundleURL.deletingLastPathComponent()
    }
    func stop() {
        generation = UUID()
        if let process, process.isRunning {
            try? input?.fileHandleForWriting.write(contentsOf: Data("{\"stop\":true}\n".utf8))
            try? input?.fileHandleForWriting.close()
            DispatchQueue.global().asyncAfter(deadline: .now() + 4) { if process.isRunning { process.terminate() } }
        }
        process = nil; input = nil
    }
    func submitPIN(_ pin: String) {
        guard let data = try? JSONSerialization.data(withJSONObject: ["pin": pin]) else { return }
        try? input?.fileHandleForWriting.write(contentsOf: data + Data([10]))
    }
    func start(_ endpoint: HomeViewEndpoint, replay: String? = nil) {
        stop()
        let token = generation
        let package = Self.projectRoot.appendingPathComponent("IndependentWirelessReceiver", isDirectory: true)
        let bundled = Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers/HomeViewBridge.app/Contents/MacOS", isDirectory: true)
        let helper = bundled.appendingPathComponent("homeview-bridge")
        let isBundled = FileManager.default.isExecutableFile(atPath: helper.path)
        let python = package.appendingPathComponent(".venv/bin/python")
        let script = package.appendingPathComponent("IndependentReceiver/app_bridge.py")
        let receiver = isBundled ? bundled.appendingPathComponent("homeview-receiver") : package.appendingPathComponent("build/homeview-receiver")
        guard FileManager.default.isExecutableFile(atPath: receiver.path), isBundled || (FileManager.default.isExecutableFile(atPath: python.path) && FileManager.default.fileExists(atPath: script.path)) else {
            onError?("Native Wi-Fi components are missing. Download a complete release or build the project dependencies."); onStopped?(); return
        }
        let task = Process(), output = Pipe(), errors = Pipe(), commands = Pipe()
        task.executableURL = isBundled ? helper : python
        task.currentDirectoryURL = isBundled ? bundled : package
        task.arguments = (isBundled ? [] : ["-u", script.path]) + ["--host", endpoint.host, "--port", String(endpoint.port), "--receiver", receiver.path]
        if isBundled { task.arguments! += ["--ffmpeg", bundled.appendingPathComponent("ffmpeg").path] }
        if let replay { task.arguments! += ["--replay", replay, "--limit-frames", "3"] }
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = isBundled ? "/usr/bin:/bin" : "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
        environment.removeValue(forKey: "PYTHONPATH")
        environment.removeValue(forKey: "PYTHONHOME")
        environment["PYTHONUNBUFFERED"] = "1"
        task.environment = environment
        task.standardOutput = output; task.standardError = errors; task.standardInput = commands
        input = commands; process = task
        errors.fileHandleForReading.readabilityHandler = { handle in _ = handle.availableData }
        do { try task.run() }
        catch { onError?("Couldn’t start Native Wi-Fi: \(error.localizedDescription)"); onStopped?(); return }
        worker.async { [weak self] in
            var buffer = Data()
            var reportedError = false
            while true {
                let next = output.fileHandleForReading.availableData
                if next.isEmpty { break }
                buffer.append(next)
                while let range = buffer.range(of: Data([10])) {
                    let line = Data(buffer[..<range.lowerBound]); buffer.removeSubrange(..<range.upperBound)
                    guard let event = (try? JSONSerialization.jsonObject(with: line)) as? [String: Any], let type = event["event"] as? String else { continue }
                    if type == "error" { reportedError = true }
                    if (type == "frame" || type == "preview"), let path = event["path"] as? String,
                       let data = try? Data(contentsOf: URL(fileURLWithPath: path)),
                       let source = CGImageSourceCreateWithData(data as CFData, nil),
                       let image = CGImageSourceCreateImageAtIndex(source, 0, nil) {
                        DispatchQueue.main.async { [weak self] in guard let self, self.generation == token else { return }; if type == "preview" { self.onPreview?(image) } else { self.onFrame?(image, data) } }
                    } else {
                        DispatchQueue.main.async { [weak self] in
                            guard let self, self.generation == token else { return }
                            switch type {
                            case "receiver_pin": self.onReceiverPIN?(event["pin"] as? String ?? "")
                            case "pairing_required": self.onPairingRequired?()
                            case "error": self.onError?(event["message"] as? String ?? "Connection failed.")
                            case "warming": self.onEstablished?(); self.onStatus?(event["message"] as? String ?? "")
                            case "status": self.onStatus?(event["message"] as? String ?? "")
                            default: break
                            }
                        }
                    }
                }
            }
            task.waitUntilExit()
            errors.fileHandleForReading.readabilityHandler = nil
            let didReportError = reportedError
            DispatchQueue.main.async { [weak self] in
                guard let self, self.generation == token else { return }
                if task.terminationStatus != 0 && !didReportError { self.onError?("Native Wi-Fi stopped. Check Local Network permission, then reconnect. Private diagnostics are in Library/Application Support/HomeView Capture/sessions.") }
                self.onStopped?()
            }
        }
    }
}
