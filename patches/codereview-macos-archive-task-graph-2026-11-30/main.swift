import Foundation

func graph(_ input: [[String: Any]]) throws -> [[String: Any]] {
    try ArchiveTaskGraph.normalize(input) as! [[String: Any]]
}
func check(_ name: String, _ condition: @autoclosure () -> Bool) {
    guard condition() else { fatalError(name) }; print("PASS \(name)")
}
func uid(_ row: [String: Any]) -> String { row["uid"] as! String }
func parent(_ row: [String: Any]) -> String { row["elternUid"] as! String }
let duplicate = try graph([["id":"ä-1"], ["id":"kind","uid":"doppelt","elternUid":"doppelt"], ["id":"zweites","uid":"doppelt","elternUid":"fehlt"]])
check("desktop duplicate golden", uid(duplicate[0]) == "mag-task-c841a738bc2a124a@magnolie-organizer" && Set(duplicate.map(uid)).count == 3 && duplicate.allSatisfy { parent($0).isEmpty })
let reserved = "mag-task-1055c918df76a360@magnolie-organizer"
let collision = try graph([["id":"a"], ["id":"z","uid":reserved], ["id":"zz","uid":"kind","elternUid":reserved]])
check("desktop reserved golden", uid(collision[0]) == "mag-task-df0ba9f89fa36c86@magnolie-organizer" && uid(collision[1]) == reserved && parent(collision[2]) == reserved)
let technical = ["ä", "z", "\u{10000}", "a", "é", "e\u{301}", "\u{e000}"]
let ordered = try graph(technical.reversed().map { ["id":$0,"uid":$0,"reihenfolge":0] }).sorted { ($0["reihenfolge"] as! Int) < ($1["reihenfolge"] as! Int) }
check("desktop UTF8 order golden", ordered.map { Data(uid($0).utf8) } == ["a","e\u{301}","z","ä","é","\u{e000}","\u{10000}"].map { Data($0.utf8) })
let cycle = try graph([["id":"x","uid":"c","elternUid":"b"], ["id":"y","uid":"b","elternUid":"c"], ["id":"z","uid":"a","elternUid":"a"], ["id":"q","uid":"d","elternUid":"b","reihenfolge":true,"extra":["color":"#ff9900"]]])
check("cycle and self-parent", parent(cycle[0]) == "b" && parent(cycle[1]).isEmpty && parent(cycle[2]).isEmpty && parent(cycle[3]) == "b")
check("preserved extra field", (cycle[3]["extra"] as? [String:String])?["color"] == "#ff9900")
let repeatCycle = try graph(cycle)
check("idempotence", NSDictionary(dictionary: ["rows":cycle]).isEqual(to: ["rows":repeatCycle]))
let distinct = try graph([["uid":"é"],["uid":"e\u{301}"],["uid":"child","elternUid":"e\u{301}"]])
check("opaque parent", Data(parent(distinct[2]).utf8) == Data("e\u{301}".utf8) && Data(uid(distinct[0]).utf8) != Data(uid(distinct[1]).utf8))
let mixed = try ArchiveTaskGraph.normalize([NSNull(), ["id":"a", "extra":7], "keep"])
check("nonobject rows retained", mixed[0] is NSNull && mixed[2] as? String == "keep" && (mixed[1] as? [String:Any])?["extra"] as? Int == 7)
do { _ = try graph([["uid":42]]); fatalError("invalid UID accepted") } catch ArchiveTaskGraph.Invalid.fieldType { print("PASS invalid UID rejected") }
let reservedMany = try graph((0..<1000).map { _ in ["id":"gleich"] }).map(uid)
let many = try graph((0..<2000).map { _ in ["id":"gleich"] } + reservedMany.enumerated().map { ["id": "z-\($0.offset)", "uid": $0.element] })
check("2000 repeated IDs", Set(many.map(uid)).count == 3000 && uid(many[0]) == "mag-task-c550891a472d30da@magnolie-organizer" && uid(many[1999]) == "mag-task-93262cbd5f907f91@magnolie-organizer" && Array(many.dropFirst(2000)).map(uid) == reservedMany)
