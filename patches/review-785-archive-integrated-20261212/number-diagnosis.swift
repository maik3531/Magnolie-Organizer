
// Review-only diagnosis; appended to the original test file after patch application.
extension ArchiveDocumentNormalizationTests {
    func testNativeNumberTokenDiagnosis() {
        let tokens = ["9007199254740991", "-9007199254740991", "0.1", "1e-300", "1e-22", "1.0", "1e0", "0.000", "1.2345678901234567"]
        for raw in tokens {
            let native = try? JSONSerialization.jsonObject(with: Data(raw.utf8), options: [.fragmentsAllowed])
            let encoded = native.flatMap { try? JSONSerialization.data(withJSONObject: $0, options: [.fragmentsAllowed]) }
            let nested = try? JSONSerialization.jsonObject(with: Data(("["
                + raw + "]").utf8))
            let nestedEncoded = nested.flatMap { try? JSONSerialization.data(withJSONObject: $0) }
            print("NUMBER-DIAG raw=\(raw) double=\(Double(raw).map { String($0) } ?? "nil") native=\(native.map { String(describing: type(of: $0)) } ?? "nil") fragment=\(encoded.map { String(decoding: $0, as: UTF8.self) } ?? "nil") nested=\(nestedEncoded.map { String(decoding: $0, as: UTF8.self) } ?? "nil")")
            XCTAssertNoThrow(try normalize("{\"extra\":[" + raw + "]}"), "safe token " + raw)
        }
    }
}
