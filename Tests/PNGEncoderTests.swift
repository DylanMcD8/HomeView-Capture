import Foundation
import CoreGraphics
import ImageIO

@main struct PNGEncoderTests {
    static func pixels(_ image: CGImage) -> Data {
        let count = image.width * image.height * 4
        var result = Data(count: count)
        result.withUnsafeMutableBytes { bytes in
            let context = CGContext(data: bytes.baseAddress, width: image.width, height: image.height, bitsPerComponent: 8, bytesPerRow: image.width * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue)!
            context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        }
        return result
    }
    static func main() throws {
        for (width, height) in [(1088,1088),(1080,1080),(1920,1080)] {
            var bytes = Data(count: width * height * 4)
            bytes.withUnsafeMutableBytes { (raw: UnsafeMutableRawBufferPointer) in
                for index in stride(from: 0, to: raw.count, by: 4) {
                    raw[index] = UInt8((index / 4) % 251)
                    raw[index + 1] = UInt8((index / (width * 4)) % 241)
                    raw[index + 2] = 127; raw[index + 3] = 255
                }
            }
            let source = CGImage(width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: width * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue), provider: CGDataProvider(data: bytes as CFData)!, decode: nil, shouldInterpolate: false, intent: .defaultIntent)!
            let png = try PNGEncoder.encode(source)
            let reader = CGImageSourceCreateWithData(png as CFData, nil)!
            let decoded = CGImageSourceCreateImageAtIndex(reader, 0, nil)!
            precondition(decoded.width == width && decoded.height == height)
            precondition(pixels(source) == pixels(decoded), "PNG altered decoded pixel values")
            print("PASS: \(width)×\(height) dimensions and pixel-exact PNG round trip")
        }
    }
}
