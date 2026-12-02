import Foundation
import CoreFoundation
@main struct Probe {
    static func main() throws {
        let h = String(repeating: "a", count: 64)
        func checked(_ json: String, kind: ArchiveImportProtocol.Kind = .exactBook, schema: Int = 3, version: Int = 1, hash: String? = nil, source: String? = nil) -> ArchiveImportSelection.Checked {
            let payload = Data(json.utf8)
            return .init(payload: payload, originalSHA256: h, receipt: .init(sourceSHA256: source ?? FileImportProtocol.digest(payload), parserManifestSHA256: h, archiveSHA256: hash ?? h, version: version, dataSchema: schema, kind: kind))
        }
        let fields = ##""termine":[{"id":"x","wiederholung":{"art":"monthly_weekday"},"farbe":"#aabbcc"}],"aufgaben":[{"id":"same"},{"id":"same"}],"kontakte":[{"geburtstag":"1900-02-28","geburtstagJahrUnbekannt":true}],"notizen":[],"version":6"##
        func json(_ extra: String = "", schema: Int = 3, marker: String = "true", platform: String = "windows", overrideFields: String? = nil) -> String {
            "{\"magnolie\":\"magnolie-gesamtarchiv\",\"plattform\":\"\(platform)\",\"fassung\":1,\"datenschema\":\(schema),\"exactBook\":\(marker),\"sha256\":\"\(h.uppercased())\",\"daten\":{\(overrideFields ?? fields)\(extra)}}"
        }
        func require(_ ok: Bool) throws { if !ok { throw BetaError("assertion") } }
        var count = 0, failures = 0
        func test(_ name: String, _ body: () throws -> Void) {
            count += 1
            do { try body(); print("PASS \(name)") }
            catch { failures += 1; print("FAIL \(name): \(error)") }
        }
        func rejects(_ c: ArchiveImportSelection.Checked) throws {
            do { _ = try ArchiveDocumentNormalization.exactBook(c) } catch { return }
            throw BetaError("expected rejection")
        }
        // Independent raw Foundation/Double reproduction of the unsafe fallback.
        let raw = try Document.object(json(",\"bad\":1e-324,\"wide\":9007199254740993"))["daten"] as! [String:Any]
        print("raw fallback: underflow=\((raw["bad"] as! NSNumber).doubleValue), JS double=\((raw["wide"] as! NSNumber).doubleValue)")
        for schema in 1...3 {
            test("schema \(schema) no migration") {
                let d = try ArchiveDocumentNormalization.exactBook(checked(json(",\"extra\":[0.125,1E+02,1.00,true,null,\"1e-324\",\"e\\u0301\"]", schema:schema),schema:schema))
                try require(d["version"] as? Int == 6 && (d["aufgaben"] as? [Any])?.count == 2)
                let row = (d["termine"] as! [[String:Any]])[0]
                try require((row["wiederholung"] as? [String:Any])?["art"] as? String == "monthly_weekday" && row["farbe"] as? String == "#aabbcc")
                try require((d["kontakte"] as! [[String:Any]])[0]["geburtstag"] as? String == "1900-02-28")
                let a = d["extra"] as! [Any]
                try require(a[0] as? Double == 0.125 && a[1] as? Int == 100 && a[2] as? Int == 1 && CFGetTypeID(a[3] as! NSNumber) == CFBooleanGetTypeID() && a[4] is NSNull && a[5] as? String == "1e-324" && Array((a[6] as! String).utf8) == [101,204,129])
            }
        }
        for n in ["1e-324","9007199254740993","0.123456789012345678901","-0","-0.00e+2","1e309"] {
            test("reject \(n)") { try rejects(checked(json(",\"bad\":\(n)"))) }
        }
        test("wrong source digest") { try rejects(checked(json(),source:String(repeating:"b",count:64))) }
        test("wrong archive hash") { try rejects(checked(json(),hash:String(repeating:"b",count:64))) }
        test("wrong receipt kind") { try rejects(checked(json(),kind:.ordinary)) }
        test("wrong schema") { try rejects(checked(json(),schema:2)) }
        test("wrong receipt version") { try rejects(checked(json(),version:2)) }
        test("wrong marker") { try rejects(checked(json(marker:"false"))) }
        test("numeric marker") { try rejects(checked(json(marker:"1"))) }
        test("wrong platform") { try rejects(checked(json(platform:"linux"))) }
        test("missing book arrays") { try rejects(checked(json(overrideFields:#""termine":[]"#))) }
        test("nested envelope marker") { try rejects(checked(json(",\"magnolie\":\"magnolie-verschluesselt\""))) }
        test("duplicate keys") { try rejects(checked(json(",\"duplicate\":0,\"duplicate\":1"))) }
        test("equivalent unicode keys") { try rejects(checked(json(#", "e\u0301":0,"é":1"#))) }
        test("safe maximum integer") { let d = try ArchiveDocumentNormalization.exactBook(checked(json(",\"v\":9007199254740991"))); try require(d["v"] as? Int == 9007199254740991) }
        test("ordinary negative zero unchanged") { let d = try ArchiveDocumentNormalization.normalize(payload: Data(json(",\"v\":-0",marker:"false",overrideFields:#""version":6"#).utf8),checkedSchema:3); try require(d["version"] as? Int == 7 && (d["v"] as? NSNumber)?.doubleValue == 0) }
        test("ordinary rejects exact") { do { _ = try ArchiveDocumentNormalization.normalize(payload: Data(json(overrideFields:#""version":6"#).utf8),checkedSchema:3) } catch { return }; throw BetaError("expected rejection") }
        print("\(count-failures)/\(count) passed")
        if failures != 0 { exit(1) }
    }
}
