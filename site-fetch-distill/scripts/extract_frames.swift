// 视频抽帧（本机无 ffmpeg 时的替代；macOS 自带 AVFoundation）
// 用法: swift extract_frames.swift <video.mp4> [输出前缀] [秒1 秒2 ...]
// 例:   swift extract_frames.swift video.mp4 frame 0.5 2 4 6 8 9.5
import AVFoundation
import AppKit

let args = CommandLine.arguments
guard args.count >= 2 else { print("usage: swift extract_frames.swift <video> [prefix] [secs...]"); exit(1) }
let url = URL(fileURLWithPath: args[1])
let prefix = args.count > 2 ? args[2] : "frame"
let secs: [(Int, Double)] = args.count > 3
  ? Array(args[3...]).enumerated().compactMap { i, s in Double(s).map { (i, $0) } }
  : [(0, 0.5), (1, 2.0), (2, 4.0), (3, 6.0)]

let asset = AVURLAsset(url: url)
let gen = AVAssetImageGenerator(asset: asset)
gen.appliesPreferredTrackTransform = true
gen.requestedTimeToleranceBefore = .zero
gen.requestedTimeToleranceAfter = .zero

var maxW = 0, maxH = 0
for (i, sec) in secs {
  let t = CMTime(seconds: sec, preferredTimescale: 600)
  if let cg = try? gen.copyCGImage(at: t, actualTime: nil) {
    let rep = NSBitmapImageRep(cgImage: cg)
    if let data = rep.representation(using: .png, properties: [:]) {
      let out = String(format: "%@_%02d.png", prefix, i)
      try? data.write(to: URL(fileURLWithPath: out))
      print("saved \(out) \(cg.width)x\(cg.height)")
      maxW = cg.width; maxH = cg.height
    }
  } else { print("fail at \(sec)s") }
}
if maxW > 0 { print("done: \(secs.count) frames, \(maxW)x\(maxH)") }
