import AVFoundation
import CoreMediaIO
import Foundation
for selector in [kCMIOHardwarePropertyAllowScreenCaptureDevices,kCMIOHardwarePropertyAllowWirelessScreenCaptureDevices] {
 var address=CMIOObjectPropertyAddress(mSelector:UInt32(selector),mScope:UInt32(kCMIOObjectPropertyScopeGlobal),mElement:UInt32(kCMIOObjectPropertyElementMain))
 var yes:UInt32=1
 let result=CMIOObjectSetPropertyData(CMIOObjectID(kCMIOObjectSystemObject),&address,0,nil,4,&yes)
 print("capture discovery property \(selector): \(result)")
}
RunLoop.current.run(until:Date().addingTimeInterval(3))
var seen=Set<String>()
for type in [AVMediaType.muxed,.video] {
 for device in AVCaptureDevice.devices(for:type) where seen.insert(device.uniqueID).inserted {
 print("SOURCE \(device.localizedName) model=\(device.modelID) type=\(device.deviceType.rawValue)")
 for format in device.formats {
 let desc=format.formatDescription
 let d=CMVideoFormatDescriptionGetDimensions(desc)
 let p=CMVideoFormatDescriptionGetPresentationDimensions(desc,usePixelAspectRatio:true,useCleanAperture:true)
 print("  \(d.width)x\(d.height) presentation=\(p.width)x\(p.height) subtype=\(CMFormatDescriptionGetMediaSubType(desc))")
 }
 }
}
if let device = AVCaptureDevice.devices(for: .muxed).first(where: { $0.localizedName == "Living Room HomeView" }) {
 let session=AVCaptureSession()
 do {
  let input=try AVCaptureDeviceInput(device:device)
  session.addInput(input)
  for preset: AVCaptureSession.Preset in [.photo,.high,.medium,.low,.hd1280x720,.hd1920x1080,.hd4K3840x2160] { print("PRESET \(preset.rawValue): \(session.canSetSessionPreset(preset))") }
 } catch { print("Input inspection: \(error)") }
}
