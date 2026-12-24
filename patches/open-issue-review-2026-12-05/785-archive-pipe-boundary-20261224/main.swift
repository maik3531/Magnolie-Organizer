import Foundation
struct BetaError: Error { let message: String; init(_ message: String) { self.message = message } }
let py = URL(fileURLWithPath: CommandLine.arguments[1])
let cwd = URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
let header = Data(repeating: 72, count: 8192)
let payload = Data((0..<(32 * 1024 * 1024)).lazy.map { UInt8(truncatingIfNeeded: $0) })
let digest = "b2f95d48ea1980479dddb156fe6412ed1c939c25c1412f9858ed8e9c2997bb8a"
let script = """
import sys, hashlib
n = int(sys.argv[1])
sys.stderr.buffer.write(b'D' * n)
sys.stderr.buffer.flush()
h = hashlib.sha256(); total = 0
while True:
    block = sys.stdin.buffer.read(65536)
    if not block: break
    h.update(block); total += len(block)
assert total == 8192 + 32*1024*1024, total
out = h.hexdigest().encode('ascii')
sys.stdout.buffer.write(out + b'R' * (32768-len(out)))
sys.stdout.buffer.flush()
"""
func run(_ h: Data, _ p: Data, _ n: Int) throws -> Data {
    try ArchiveImportPipe.run(executable: py, arguments: ["-c",script,String(n)], environment: ["PATH":"/usr/bin:/bin"], directory: cwd, header:h, payload:p, timeout: 15)
}
func rejected(_ name: String, _ expected: String, _ body: () throws -> Data) {
    do { _ = try body(); fatalError("accepted \(name)") }
    catch let e as BetaError { precondition(e.message == expected, "\(name): \(e.message)"); print("PASS \(name): \(e.message)") }
    catch { fatalError("unexpected \(name): \(error)") }
}
let start = DispatchTime.now().uptimeNanoseconds
let result = try run(header,payload,65536)
precondition(result == Data(digest.utf8) + Data(repeating: 82, count: 32768-64))
print("PASS exact 32 MiB payload + 8192 header + 65536 stderr + 32768 stdout; full SHA256 \(digest); \(Double(DispatchTime.now().uptimeNanoseconds-start)/1e9) s")
rejected("stderr limit +1", "The complete archive diagnostics exceeded their limit.") { try run(header,payload,65537) }
rejected("header limit +1", "Invalid complete archive stream limits.") { try run(header + Data([72]),payload,0) }
rejected("payload limit +1", "Invalid complete archive stream limits.") { try run(header,payload + Data([0]),0) }
let second = try run(header,payload,65536)
precondition(second == result)
print("PASS full valid run after all rejections; byte-identical receipt")
