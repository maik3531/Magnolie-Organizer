import Foundation
public struct BetaError: LocalizedError {
    public let errorDescription: String?
    public init(_ message: String) { errorDescription = message }
}
let rows = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: "requests.json"))) as! [[String: Any]]
var passed = 0, total = 0
func check(_ name: String, _ body: () throws -> Bool) {
    total += 1
    do { if try body() { passed += 1; print("PASS \(name)") } else { print("FAIL \(name)") } }
    catch { print("FAIL \(name): \(error.localizedDescription)") }
}
func direct(_ value: String, extra: [String:Any] = [:]) -> [String:Any] {
    ["cmd":"sozial", "dienst":"custom", "wert":value, "aktionArt":"url", "aktionZiel":value, "land":"Deutschland"].merging(extra) { _,new in new }
}
func prepare(_ fields: [String:Any]) throws -> CommunicationLaunchPolicy.Target { try CommunicationLaunchPolicy.target(command:"sozial",fields:fields) }
for row in rows {
    let expected = row["wert"] as! String
    check("UI \(expected.utf8.count) bytes") { try prepare(row).url.absoluteString == expected }
}
let longer = "https://example.test/" + String(repeating:"a",count:2100)
let valid = "https://example.test/" + String(repeating:"a",count:600)
let wide = "https://example.test/" + String(repeating:"%C3%A9",count:100)
check("escaped UTF-8 bytes preserved") { try prepare(direct(wide)).url.absoluteString == wide }
let bad = [direct(longer), direct(valid,extra:["aktionZiel":"https://other.test/"]), direct(valid,extra:["dienst":"telegram"]), direct(valid,extra:["aktionArt":"website"]), direct(valid,extra:["aktionArt":"program"]), direct(valid,extra:["process":"/bin/sh"]), direct(valid,extra:["nummer":"123"]), direct("http://example.test/"+String(repeating:"a",count:600)), direct("https://user:pw@example.test/"+String(repeating:"a",count:600)),direct(valid+"%0A"),direct(valid+"%GG"),direct(valid+"\\x")]
for (i, fields) in bad.enumerated() {
    check("reject \(i+1)") { do { _ = try prepare(fields); return false } catch { return true } }
}
check("website template unchanged") { try prepare(["cmd":"sozial","dienst":"custom","wert":"Ada & Bob","aktionArt":"website","aktionZiel":"https://example.test/?q={wert}"]).url.absoluteString == "https://example.test/?q=Ada%20%26%20Bob" }
check("ordinary social unchanged") { try prepare(["cmd":"sozial","dienst":"telegram","wert":"@example"]).url.absoluteString == "https://t.me/example" }
print("\(passed)/\(total) Swift conditions")
if passed != total { exit(1) }
