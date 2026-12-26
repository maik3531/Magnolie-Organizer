import Foundation
import XCTest
@testable import BetaCore

final class ArchiveNumberRoundTripTests: XCTestCase {
    private func normalize(_ token: String) throws -> [String: Any] {
        let raw = "{\"magnolie\":\"magnolie-gesamtarchiv\",\"fassung\":1,\"datenschema\":1,\"daten\":{\"extra\":{\"nested\":[" + token + "]}}}"
        return try ArchiveDocumentNormalization.normalize(payload: Data(raw.utf8), checkedSchema: 1)
    }

    func testNativeNestedSerializationKeepsSharedNumericValue() throws {
        for token in ["0.1", "-0.1", "0.2", "0.3", "1.2345678901234567", "1e-300", "9007199254740991"] {
            let expected = try XCTUnwrap(Double(token))
            let value = try normalize(token)
            let bytes = try JSONSerialization.data(withJSONObject: value)
            let result = try XCTUnwrap(JSONSerialization.jsonObject(with: bytes) as? [String: Any])
            let nested = try XCTUnwrap(result["extra"] as? [String: Any])
            let number = try XCTUnwrap((nested["nested"] as? [NSNumber])?.first)
            XCTAssertEqual(number.doubleValue.bitPattern, expected.bitPattern, token)
        }
    }

    func testRawPrecisionLossStillRejected() {
        for token in ["0.10000000000000001", "1.234567890123456789", "9007199254740992", "1e-324", "1e309"] {
            XCTAssertThrowsError(try normalize(token), token)
        }
    }
}
