// Diagnostic only: reads three compressed screen samples without decoding or saving image pixels.
// Run while Living Room HomeView is available. Stops its own stream after at most 12 seconds.
import Foundation
import CoreMediaIO
import CoreMedia
func addr(_ s: UInt32, _ scope: UInt32 = UInt32(kCMIOObjectPropertyScopeGlobal)) -> CMIOObjectPropertyAddress { CMIOObjectPropertyAddress(mSelector:s,mScope:scope,mElement:0) }
func ids(_ id: UInt32,_ selector:UInt32,_ scope:UInt32 = UInt32(kCMIOObjectPropertyScopeGlobal))->[UInt32] { var a=addr(selector,scope); var size:UInt32=0; guard CMIOObjectGetPropertyDataSize(id,&a,0,nil,&size)==0 else{return []}; var values=[UInt32](repeating:0,count:Int(size)/4); var used:UInt32=0; let rc=values.withUnsafeMutableBytes { CMIOObjectGetPropertyData(id,&a,0,nil,size,&used,$0.baseAddress!) }; return rc == 0 ? values : [] }
func name(_ id:UInt32)->String { var a=addr(UInt32(kCMIOObjectPropertyName)); var value:Unmanaged<CFString>?; var used:UInt32=0; let rc=CMIOObjectGetPropertyData(id,&a,0,nil,UInt32(MemoryLayout<CFString?>.size),&used,&value); return rc==0 ? (value?.takeRetainedValue() as String? ?? "?") : "?" }
for s in [kCMIOHardwarePropertyAllowScreenCaptureDevices,kCMIOHardwarePropertyAllowWirelessScreenCaptureDevices] { var a=addr(UInt32(s)); var one:UInt32=1; _=CMIOObjectSetPropertyData(1,&a,0,nil,4,&one) }
RunLoop.current.run(until:Date().addingTimeInterval(3))
for d in ids(1,UInt32(kCMIOHardwarePropertyDevices)) where name(d).contains("HomeView") {
 print("DEVICE \(d) \(name(d))")
 for stream in ids(d,UInt32(kCMIODevicePropertyStreams),UInt32(kCMIODevicePropertyScopeInput)) {
 print("STREAM \(stream)")
 for s in [kCMIOStreamPropertyFormatDescriptions,kCMIOStreamPropertyStillImageFormatDescriptions,kCMIOStreamPropertyStillImage,kCMIOStreamPropertyPreferredFormatDescription] {
 var a=addr(UInt32(s)); var size:UInt32=0; var settable:DarwinBoolean=false
 let has=CMIOObjectHasProperty(stream,&a); let rc=CMIOObjectGetPropertyDataSize(stream,&a,0,nil,&size); _=CMIOObjectIsPropertySettable(stream,&a,&settable)
 print("PROPERTY \(s) present=\(has) size=\(size) status=\(rc) writable=\(settable)")
 if has && rc==0 && (s==kCMIOStreamPropertyFormatDescriptions || s==kCMIOStreamPropertyStillImageFormatDescriptions) {
 var list:Unmanaged<CFArray>?; var used:UInt32=0
 let got=CMIOObjectGetPropertyData(stream,&a,0,nil,UInt32(MemoryLayout<CFArray?>.size),&used,&list)
 if got==0, let list { print("FORMATS \(list.takeRetainedValue())") }
 }
 }
 }
}
if let d=ids(1,UInt32(kCMIOHardwarePropertyDevices)).first(where:{name($0)=="Living Room HomeView"}), let s=ids(d,UInt32(kCMIODevicePropertyStreams),UInt32(kCMIODevicePropertyScopeInput)).first {
 var queue:Unmanaged<CMSimpleQueue>?
 let rc=CMIOStreamCopyBufferQueue(s,{_,_,_ in},nil,&queue);print("QUEUE \(rc)")
 let start=CMIODeviceStartStream(d,s);print("START \(start)")
 if start==0 {
 defer { print("STOP \(CMIODeviceStopStream(d,s))") }
 guard let q=queue?.takeRetainedValue() else { print("No buffer queue returned"); _ = CMIODeviceStopStream(d,s); exit(1) }
 let end=Date().addingTimeInterval(12);var count=0
 while Date()<end && count<3 {
 if let p=CMSimpleQueueDequeue(q){let sample=Unmanaged<CMSampleBuffer>.fromOpaque(p).takeRetainedValue();print("SAMPLE \(sample)");count+=1} else {RunLoop.current.run(until:Date().addingTimeInterval(0.1))}
 }
 print("RECEIVED \(count)")
 }
}
