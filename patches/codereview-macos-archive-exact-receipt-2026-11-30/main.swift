import Foundation
let manifest = String(repeating: "a", count: 64)
let payload = Data("abc".utf8)
let ordinary = try ArchiveImportProtocol.Input(bytes: payload, name: "Test.magnolie", language: "de", timeZone: "UTC", homeCountry: "DE")
let exact = try ArchiveImportProtocol.Input(bytes: payload, name: "Test.magnolie", language: "de", timeZone: "UTC", homeCountry: "DE", kind: .exactBook)
func wire(_ source: ArchiveImportProtocol.Input, format: String, schema: Int = 3, hash: String? = nil, manifestHash: String = manifest) throws -> Data {
    var data = try JSONSerialization.data(withJSONObject: ["schema": 1, "ok": true, "format": format, "name": source.name,
        "sourceSHA256": hash ?? source.sourceSHA256, "parserManifestSHA256": manifestHash,
        "archive": ["fassung": 1, "datenschema": schema, "sha256": String(repeating: "b", count: 64)]])
    data.append(10); return data
}
var n = 0
func check(_ name: String, _ condition: @autoclosure () throws -> Bool) rethrows {
    guard try condition() else { fatalError(name) }; n += 1; print("PASS \(name)")
}
func rejected(_ source: ArchiveImportProtocol.Input, _ response: Data) -> Bool {
    (try? ArchiveImportProtocol.response(response, input: source, manifestSHA256: manifest)) == nil
}
try check("default ordinary header", (JSONSerialization.jsonObject(with: ordinary.header) as? [String: Any])?["format"] as? String == "archive_payload")
try check("explicit exact header", (JSONSerialization.jsonObject(with: exact.header) as? [String: Any])?["format"] as? String == "archive_exact_book")
check("same original digest", ordinary.sourceSHA256 == exact.sourceSHA256 && exact.sourceSHA256 == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
for schema in 1...3 {
    let result = try ArchiveImportProtocol.response(wire(exact, format: "archive_exact_book", schema: schema), input: exact, manifestSHA256: manifest)
    check("exact typed schema \(schema)", result.kind == .exactBook && result.dataSchema == schema && result.sourceSHA256 == exact.sourceSHA256)
}
let ordinaryWire = try wire(ordinary, format: "archive_payload")
let exactWire = try wire(exact, format: "archive_exact_book")
try check("ordinary typed receipt", ArchiveImportProtocol.response(ordinaryWire, input: ordinary, manifestSHA256: manifest).kind == .ordinary)
check("ordinary cannot take exact receipt", rejected(ordinary, exactWire))
check("exact cannot take ordinary receipt", rejected(exact, ordinaryWire))
try check("foreign payload digest", rejected(exact, wire(exact, format: "archive_exact_book", hash: String(repeating: "c", count: 64))))
try check("foreign manifest digest", rejected(exact, wire(exact, format: "archive_exact_book", manifestHash: String(repeating: "c", count: 64))))
check("ordinary capability unchanged", ArchiveImportProtocol.supports(.ordinary, manifest: ["archivePayloadProtocol": 1]))
check("exact needs separate capability", !ArchiveImportProtocol.supports(.exactBook, manifest: ["archivePayloadProtocol": 1]))
check("exact capability valid", ArchiveImportProtocol.supports(.exactBook, manifest: ["archivePayloadProtocol": 1, "archiveExactBookProtocol": 1]))
check("exact missing ordinary dependency", !ArchiveImportProtocol.supports(.exactBook, manifest: ["archiveExactBookProtocol": 1]))
for invalid: Any in [true, 2, 1.5, "1", NSNull()] {
    check("reject non-v1 exact capability \(invalid)", !ArchiveImportProtocol.supports(.exactBook, manifest: ["archivePayloadProtocol": 1, "archiveExactBookProtocol": invalid]))
}
print("Swift controlled receipt probe: \(n)/20")
