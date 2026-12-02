import Foundation
@_silgen_name("SHA256") private func opensslSHA256(_ data: UnsafeRawPointer?, _ size: Int, _ output: UnsafeMutablePointer<UInt8>) -> UnsafeMutablePointer<UInt8>?
public enum SHA256 {
    public static func hash(data: Data) -> [UInt8] {
        var result = [UInt8](repeating: 0, count: 32)
        data.withUnsafeBytes { p in
            result.withUnsafeMutableBufferPointer { r in
                precondition(opensslSHA256(p.baseAddress, p.count, r.baseAddress!) != nil)
            }
        }
        return result
    }
}
