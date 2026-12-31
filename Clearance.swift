import Foundation
import CoreGraphics

func render(_ path: String) throws -> (Int, Int, [UInt8]) {
    guard let page = CGPDFDocument(URL(fileURLWithPath: path) as CFURL)?.page(at: 1) else {
        throw NSError(domain: "Invalid KiCad PDF", code: 1)
    }
    let rect = page.getBoxRect(.mediaBox)
    let scale = 5 * 25.4 / 72
    let w = Int(ceil(rect.width * scale)), h = Int(ceil(rect.height * scale))
    guard w > 0, h > 0, w * h < 60000000 else { throw NSError(domain: "Sheet size", code: 2) }
    var data = [UInt8](repeating: 255, count: w * h)
    data.withUnsafeMutableBytes { bytes in
        let context = CGContext(data: bytes.baseAddress, width: w, height: h, bitsPerComponent: 8,
                                bytesPerRow: w, space: CGColorSpaceCreateDeviceGray(), bitmapInfo: 0)!
        context.scaleBy(x: scale, y: scale)
        context.drawPDFPage(page)
    }
    return (w, h, data)
}

let (w,h,ink) = try render(CommandLine.arguments[1])
let (pw,ph,part) = try render(CommandLine.arguments[2])
guard pw == w, ph == h else { exit(2) }
var left = w, right = 0, top = h, bottom = 0
for i in part.indices where part[i] < 250 {
    left = min(left, i % w)
    right = max(right, i % w)
    top = min(top, i / w)
    bottom = max(bottom, i / w)
}
guard left < right, top < bottom else { exit(3) }
let geometry = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[3]))
let obstacles = try JSONDecoder().decode([[Double]].self, from: geometry)
let stride = w + 1
var sums = [Int32](repeating: 0, count: stride * (h + 1))
for y in 0..<h {
    var row: Int32 = 0
    for x in 0..<w {
        if ink[y*w+x] < 250 { row += 1 }
        sums[(y+1)*stride+x+1] = sums[y*stride+x+1] + row
    }
}
for y in 1..<(h/5) {
    for x in 1..<(w/5) {
        let a = left + x*5 - 500 - 15, b = right + x*5 - 500 + 16
        let c = top + y*5 - 500 - 15, d = bottom + y*5 - 500 + 16
        if a < 50 || b > w-50 || c < 50 || d > h-50 { continue }
        if sums[d*stride+b] - sums[d*stride+a] == sums[c*stride+b] - sums[c*stride+a] {
            let blocked = obstacles.contains { box in
                box[0]*5 < Double(b) && box[2]*5 >= Double(a) &&
                box[1]*5 < Double(d) && box[3]*5 >= Double(c)
            }
            if blocked { continue }
            print(x, y)
            exit(0)
        }
    }
}
print("No clear position on this sheet")
exit(1)
