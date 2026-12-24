import Foundation
func json(_ value: Any) throws -> Data { try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .fragmentsAllowed]) }
func envelope(_ data: [String: Any], schema: Int = 3) throws -> Data {
    try json(["magnolie":"magnolie-gesamtarchiv","fassung":1,"datenschema":schema,"daten":data])
}
func require(_ condition: Bool, _ why: String) { if !condition { fatalError(why) } }
func row(_ book: [String: Any], _ field: String, _ index: Int = 0) -> [String: Any] { (book[field] as! [Any])[index] as! [String: Any] }
func checked(_ payload: Data, _ schema: Int, _ name: String) throws -> [String: Any] {
    let result = try ArchiveDocumentNormalization.normalize(payload: payload, checkedSchema: schema)
    let target = URL(fileURLWithPath: CommandLine.arguments[1]).appendingPathComponent(name + ".json")
    try json(result).write(to: target)
    return result
}
func negative(_ name: String, _ expected: String, _ payload: Data, _ schema: Int = 3) {
    do { _ = try ArchiveDocumentNormalization.normalize(payload: payload, checkedSchema: schema); fatalError("Unexpected success: " + name) }
    catch { require(String(describing: error) == expected, "wrong error: \(name) \(error)"); print("PASS negative \(name): \(error)") }
}
let mixed: [String: Any] = ["version": 2, "termine": [["id":"e","wiederholung":["art":"monthly_weekday","extra":9],"farbe":"#123456"]], "aufgaben": [["id":"a","uid":"A","elternUid":"B","reihenfolge":0,"weight":0.125],["id":"b","uid":"B","elternUid":"A","reihenfolge":0,"weight":0.125],["id":"same","uid":"D","elternUid":"B","reihenfolge":0],["id":"same","uid":"D","elternUid":"B","reihenfolge":0],["id":"e","uid":"é","elternUid":"","reihenfolge":0],["id":"f","uid":"e\u{301}","elternUid":"","reihenfolge":0]], "kontakte":[["geburtstag":"2000-02-29","geburtstagJahrUnbekannt":true,"unknown":9]], "jahrestage":[["datum":"--02-29","jahrUnbekannt":true]], "notizen":[["text":"quoted 9007199254740992 and \"2\"","future":[0.125,0.125,0.125]]], "future":["keep",NSNull(),9]]
let small = try checked(envelope(mixed,schema:1),1,"mixed")
require((small["version"] as? Int) == 7,"version")
require((row(small,"termine")["wiederholung"] as? [String: Any])?["art"] as? String == "monthly","recurrence")
require(row(small,"termine")["farbe"] as? String == "#123456","color")
require(row(small,"kontakte")["geburtstag"] as? String == "--02-29","birthday")
require(row(small,"jahrestage")["datum"] as? String == "--02-29","anniversary")
require(row(small,"aufgaben")["elternUid"] as? String == "","cycle cut")
require(row(small,"aufgaben",1)["elternUid"] as? String == "A","cycle retained")
let tasks = small["aufgaben"] as! [[String:Any]]
require(Set(tasks.map { Data(($0["uid"] as! String).utf8) }).count == tasks.count,"UID uniqueness")
require(tasks[2]["elternUid"] as? String == "B" && tasks[3]["elternUid"] as? String == "B","parents")
require(try! json(small["future"]!) == json(mixed["future"]!),"unknown fields")
print("PASS mixed migrations and Unicode graph")
for schema in [2,3] {
    let b = try checked(envelope(["version":9,"kontakte":[["geburtstag":"2024-02-29"]],"aufgaben":[["id":"x","uid":"x","reihenfolge":4]],"notizen":[["v":0.125]]],schema:schema),schema,"schema\(schema)")
    require(b["version"] as? Int == 9,"version retained")
    require(row(b,"kontakte")["geburtstag"] as? String == "2024-02-29","date retained")
    print("PASS schema \(schema)")
}
let n=20000
let bigRows: [[String:Any]] = (0..<n).map { i in ["id":"id\(n-i)","uid":"u\(i)","elternUid":i % 3 == 0 ? "" : "u\(i-1)","reihenfolge":0,"weight":0.125,"unknown":["s":true,"n":0.125]] }
let bigPayload=try envelope(["aufgaben":bigRows,"termine":[["wiederholung":["art":"monthly_weekday"]]],"notizen":[["text":"keep"]]])
let start=DispatchTime.now().uptimeNanoseconds
let big=try ArchiveDocumentNormalization.normalize(payload:bigPayload,checkedSchema:3)
let elapsed=Double(DispatchTime.now().uptimeNanoseconds-start)/1e9
require((big["aufgaben"] as! [Any]).count == n,"large count")
try json(big).write(to:URL(fileURLWithPath:CommandLine.arguments[1]).appendingPathComponent("large.json"))
print("PASS large combined path \(n) tasks \(bigPayload.count) bytes; seconds=\(elapsed)")
// A late invalid value after cache saturation must still fail closed.
let prefix = (0..<3000).map(String.init).joined(separator:",")
let bad=Data(("{\"magnolie\":\"magnolie-gesamtarchiv\",\"fassung\":1,\"datenschema\":3,\"daten\":{\"future\":["+prefix+",9007199254740992]}}").utf8)
negative("late-unsafe-integer","number",bad)
negative("bad-task-type","fieldType",try envelope(["aufgaben":[["id":9]]]))
negative("invalid-date","date",try envelope(["kontakte":[["geburtstag":"2023-02-29"]]]))
negative("schema-mismatch","envelope",try envelope([:],schema:2))
negative("explicit-year-unknown-v3","date",try envelope(["kontakte":[["geburtstag":"2000-02-29","geburtstagJahrUnbekannt":true]]]))
negative("wrong-envelope-marker","envelope",Data("{\"magnolie\":\"other\",\"fassung\":1,\"datenschema\":3,\"daten\":{}}".utf8))
print("PASS all 10 groups")
