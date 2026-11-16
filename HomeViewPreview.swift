import AppKit
import QuartzCore

// Frame geometry and alpha-aware bezel adapted from the user's HomeView emulator:
// VPhoneHomeViewFrame.swift / VPhoneDisplayContainerView.swift.
// Original MIT notice is retained in Resources/HomeViewFrame-LICENSE.txt.
enum HomeViewFrame {
    static func geometry(in bounds: CGRect) -> (frame: CGRect, screen: CGRect) {
        let side = min(bounds.width, bounds.height)
        let frame = CGRect(x: bounds.midX - side / 2, y: bounds.midY - side / 2, width: side, height: side)
        return (frame, frame.insetBy(dx: side * 114 / 1699, dy: side * 114 / 1699))
    }
}

final class HomeViewFrameView: NSImageView {
    private let bitmap: NSBitmapImageRep
    init?(resourceBundle: Bundle = .main) {
        guard let url = resourceBundle.url(forResource: "HomeView Device Frame", withExtension: "png"),
              let data = try? Data(contentsOf: url), let image = NSImage(data: data),
              let bitmap = NSBitmapImageRep(data: data) else { return nil }
        self.bitmap = bitmap
        super.init(frame: .zero)
        self.image = image
        imageScaling = .scaleAxesIndependently
        setAccessibilityElement(false)
    }
    required init?(coder: NSCoder) { fatalError("init(coder:) is not supported") }
    override func hitTest(_ point: NSPoint) -> NSView? {
        let local = convert(point, from: superview)
        guard bounds.contains(local), bounds.width > 0, bounds.height > 0 else { return nil }
        let x = min(bitmap.pixelsWide - 1, max(0, Int(local.x / bounds.width * CGFloat(bitmap.pixelsWide))))
        let y = min(bitmap.pixelsHigh - 1, max(0, Int((1 - local.y / bounds.height) * CGFloat(bitmap.pixelsHigh))))
        return (bitmap.colorAt(x: x, y: y)?.alphaComponent ?? 0) > 0.1 ? self : nil
    }
    override func mouseDown(with event: NSEvent) { window?.performDrag(with: event) }
}

/// Presentation only. Export always uses the original decoded image/PNG, never this view.
final class HomeViewPreview: NSView {
    private let backing = CAShapeLayer()
    private let screen = NSView()
    private let imageView = NSImageView()
    private let statusBackground = NSView()
    private let statusLabel = NSTextField(wrappingLabelWithString: "Choose a feed and connect.")
    private let bezel = HomeViewFrameView()
    var isSettling = false {
        didSet { statusBackground.layer?.backgroundColor = NSColor.black.withAlphaComponent(isSettling ? 0.58 : 1).cgColor }
    }
    var showsFrame = true { didSet { needsLayout = true } }
    var image: NSImage? { get { imageView.image } set { imageView.image = newValue } }
    var status: String? {
        didSet { statusLabel.stringValue = status ?? ""; statusBackground.isHidden = status == nil }
    }
    override init(frame frameRect: NSRect) {
        super.init(frame: frameRect)
        wantsLayer = true
        backing.fillColor = NSColor.black.cgColor
        layer?.addSublayer(backing)
        screen.wantsLayer = true; screen.layer?.backgroundColor = NSColor.black.cgColor
        addSubview(screen)
        imageView.imageScaling = .scaleProportionallyUpOrDown
        imageView.setAccessibilityLabel("HomeView feed")
        screen.addSubview(imageView)
        statusBackground.wantsLayer = true; statusBackground.layer?.backgroundColor = NSColor.black.cgColor
        screen.addSubview(statusBackground)
        statusLabel.alignment = .center; statusLabel.textColor = .white
        statusLabel.font = .systemFont(ofSize: 14); statusLabel.maximumNumberOfLines = 5
        statusLabel.translatesAutoresizingMaskIntoConstraints = false
        statusBackground.addSubview(statusLabel)
        NSLayoutConstraint.activate([
            statusLabel.centerXAnchor.constraint(equalTo: statusBackground.centerXAnchor),
            statusLabel.centerYAnchor.constraint(equalTo: statusBackground.centerYAnchor),
            statusLabel.widthAnchor.constraint(lessThanOrEqualTo: statusBackground.widthAnchor, multiplier: 0.8)
        ])
        if let bezel { addSubview(bezel) }
    }
    required init?(coder: NSCoder) { fatalError("init(coder:) is not supported") }
    override func layout() {
        super.layout()
        let geometry = HomeViewFrame.geometry(in: bounds)
        let framed = showsFrame && bezel != nil
        bezel?.isHidden = !framed; bezel?.frame = geometry.frame
        backing.isHidden = !framed
        let inset = geometry.frame.width * 0.02
        backing.path = CGPath(roundedRect: geometry.frame.insetBy(dx: inset, dy: inset), cornerWidth: geometry.frame.width * 0.2, cornerHeight: geometry.frame.height * 0.2, transform: nil)
        screen.frame = framed ? geometry.screen : geometry.frame
        imageView.frame = screen.bounds; statusBackground.frame = screen.bounds
    }
}
