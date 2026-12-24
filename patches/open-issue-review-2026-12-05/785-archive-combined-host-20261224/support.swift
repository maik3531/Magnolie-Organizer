import Foundation
// Only the ordinary normalization entry point is under test. JSON object parsing
// is delegated to Foundation here; duplicate-key/native receipt validation is
// deliberately outside the harness. ExactBook doubles fail if called.
public enum Document {
    public static let maximumBytes = 384 * 1024 * 1024
    public static func object(_ text: String) throws -> [String: Any] {
        guard let value = try JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any] else { throw Failure.invalid }
        return value
    }
    public static func encode(_ value: Any) throws -> String { fatalError("ExactBook not tested") }
    public static func plain(_ text: String) throws -> [String: Any] { fatalError("ExactBook not tested") }
    enum Failure: Error { case invalid }
}
public enum ArchiveImportSelection {
    public struct Checked {
        let payload: Data
        let receipt: Receipt
    }
    public struct Receipt {
        let kind: Kind
        let version: Int
        let dataSchema: Int
        let sourceSHA256: String
        let archiveSHA256: String
    }
    public enum Kind { case exactBook, ordinary }
}
public enum FileImportProtocol { static func digest(_ value: Data) -> String { fatalError("ExactBook not tested") } }
