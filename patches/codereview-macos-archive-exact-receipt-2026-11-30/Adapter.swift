import Foundation
// Controlled Linux dependencies for the receipt test; native implementation is unchanged.
public struct BetaError: LocalizedError {
    public let errorDescription: String?
    public init(_ message: String) { errorDescription = message }
}
public enum Document {
    public static func object(_ text: String) throws -> [String: Any] {
        guard let value = try JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any] else { throw BetaError("Invalid JSON") }
        return value
    }
}
@_silgen_name("SHA256") private func opensslSHA256(_ data: UnsafeRawPointer?, _ size: Int, _ output: UnsafeMutablePointer<UInt8>) -> UnsafeMutablePointer<UInt8>?
public enum FileImportProtocol {
    public static let maximumInputBytes = 32 * 1024 * 1024
    public static let maximumHeaderBytes = 8192
    public static func digest(_ data: Data) -> String {
        var result = [UInt8](repeating: 0, count: 32)
        data.withUnsafeBytes { p in
            result.withUnsafeMutableBufferPointer { r in
                precondition(opensslSHA256(p.baseAddress, p.count, r.baseAddress!) != nil)
            }
        }
        return result.map { String(format: "%02x", $0) }.joined()
    }
}
