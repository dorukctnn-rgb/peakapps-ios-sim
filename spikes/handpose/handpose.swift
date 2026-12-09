// Vision hand pose benchmark: runs VNDetectHumanHandPoseRequest on a list of images and writes one JSON line per
// image (21 normalized joints, per-joint confidence, chirality, time per request). No image data is written.
// Usage: handpose <list.tsv: path<TAB>label> <out.jsonl> [maxSide]
import Foundation
import Vision
import ImageIO
import CoreGraphics

let joints: [VNHumanHandPoseObservation.JointName] = [
  .wrist, .thumbCMC, .thumbMP, .thumbIP, .thumbTip,
  .indexMCP, .indexPIP, .indexDIP, .indexTip,
  .middleMCP, .middlePIP, .middleDIP, .middleTip,
  .ringMCP, .ringPIP, .ringDIP, .ringTip,
  .littleMCP, .littlePIP, .littleDIP, .littleTip,
]

let args = CommandLine.arguments
guard args.count >= 3 else { print("usage: handpose list.tsv out.jsonl [maxSide]"); exit(2) }
let maxSide = args.count > 3 ? Int(args[3]) ?? 0 : 0
let lines = try String(contentsOfFile: args[1], encoding: .utf8).split(separator: "\n")
FileManager.default.createFile(atPath: args[2], contents: nil)
let out = FileHandle(forWritingAtPath: args[2])!

func loadImage(_ path: String) -> CGImage? {
  guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil) else { return nil }
  if maxSide > 0 {
    let opts: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways: true,
                                 kCGImageSourceThumbnailMaxPixelSize: maxSide,
                                 kCGImageSourceCreateThumbnailWithTransform: true]
    return CGImageSourceCreateThumbnailAtIndex(src, 0, opts as CFDictionary)
  }
  return CGImageSourceCreateImageAtIndex(src, 0, nil)
}

func r4(_ v: Double) -> Double { (v * 10000).rounded() / 10000 }

var n = 0, found = 0
var times: [Double] = []
// warm-up so model load time is not counted
if let first = lines.first, let img = loadImage(String(first.split(separator: "\t")[0])) {
  let req = VNDetectHumanHandPoseRequest(); req.maximumHandCount = 2
  try? VNImageRequestHandler(cgImage: img, options: [:]).perform([req])
}
for line in lines {
  let parts = line.split(separator: "\t", omittingEmptySubsequences: false).map(String.init)
  guard parts.count >= 2 else { continue }
  n += 1
  var rec: [String: Any] = ["id": parts.count > 2 ? parts[2] : parts[0], "label": parts[1]]
  guard let img = loadImage(parts[0]) else { rec["err"] = "load"; continue }
  rec["w"] = img.width; rec["h"] = img.height
  let req = VNDetectHumanHandPoseRequest()
  req.maximumHandCount = 2
  let t0 = DispatchTime.now().uptimeNanoseconds
  do { try VNImageRequestHandler(cgImage: img, options: [:]).perform([req]) } catch { rec["err"] = "vision" }
  let ms = Double(DispatchTime.now().uptimeNanoseconds - t0) / 1e6
  times.append(ms)
  rec["ms"] = r4(ms)
  var hands: [[String: Any]] = []
  for obs in req.results ?? [] {
    var pts: [[Double]] = []
    for j in joints {
      if let p = try? obs.recognizedPoint(j) { pts.append([r4(p.location.x), r4(p.location.y), r4(Double(p.confidence))]) }
      else { pts.append([0, 0, 0]) }
    }
    var chir = "unknown"
    if #available(macOS 12.0, *) { chir = obs.chirality == .left ? "left" : obs.chirality == .right ? "right" : "unknown" }
    hands.append(["conf": r4(Double(obs.confidence)), "chir": chir, "pts": pts])
  }
  if !hands.isEmpty { found += 1 }
  rec["hands"] = hands
  let data = try JSONSerialization.data(withJSONObject: rec, options: [])
  out.write(data); out.write("\n".data(using: .utf8)!)
}
out.closeFile()
times.sort()
let p50 = times.isEmpty ? 0 : times[times.count / 2]
let p90 = times.isEmpty ? 0 : times[min(times.count - 1, Int(Double(times.count) * 0.9))]
print("images \(n) with_hand \(found) ms_p50 \(String(format: "%.1f", p50)) ms_p90 \(String(format: "%.1f", p90))")
