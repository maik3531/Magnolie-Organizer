import Foundation

public struct ContributorBranding {
    private let expected: [UInt8]

    public init?(digest: String) {
        let digits = Array(digest.lowercased().utf8)
        guard digits.count == 64, digits.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else {
            return nil
        }
        expected = digits
    }

    public static func load(from resources: URL?) -> Self? {
        struct Configuration: Decodable { let contributorHash: String }

        guard let file = resources?.appendingPathComponent("build-config.json"),
              let handle = try? FileHandle(forReadingFrom: file) else { return nil }
        defer { try? handle.close() }
        guard let bytes = try? handle.read(upToCount: 4097), bytes.count <= 4096,
              let configuration = try? JSONDecoder().decode(Configuration.self, from: bytes) else { return nil }
        return Self(digest: configuration.contributorHash)
    }

    public func verifies(key: String) -> Bool {
        guard !key.isEmpty, key.utf8.count <= 4096, key.unicodeScalars.count <= 1024 else { return false }
        let digest = FileImportProtocol.digest(Data(key.utf8))
        return zip(expected, digest.utf8).reduce(UInt8(0)) { $0 | ($1.0 ^ $1.1) } == 0
    }
}
