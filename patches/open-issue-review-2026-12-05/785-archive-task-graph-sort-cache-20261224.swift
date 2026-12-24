import Foundation

func require(_ ok: @autoclosure () -> Bool, _ why: String) {
    if !ok() { fatalError(why) }
}
func rows(_ kind: String, _ count: Int) -> [Any] {
    (0..<count).map { i -> [String: Any] in
        let j = kind == "reverse" ? count - 1 - i : kind == "mixed" ? (i * 7919) % count : i
        let uid = "aufgabe-\(String(format: "%08d", j))-é-🌸"
        let parent = kind == "chain" && j > 0 ? "aufgabe-\(String(format: "%08d", j-1))-é-🌸" : ""
        return ["id": "id-\(String(format: "%08d", j))-🌸", "uid": uid, "elternUid": parent, "reihenfolge": kind == "chain" ? j : 0, "title": "Task \(j)", "custom": ["i": j]]
    }
}
func encoded(_ input: [Any]) throws -> Data {
    try JSONSerialization.data(withJSONObject: input, options: [.sortedKeys, .fragmentsAllowed])
}
func check(_ input: [Any], _ output: [Any]) throws {
    require(input.count == output.count, "count")
    var ids = Set<Data>(), map: [Data:Data] = [:], groups: [Data:Set<Int>] = [:]
    for (a,b) in zip(input,output) {
        guard var source = a as? [String:Any], var result = b as? [String:Any] else {
            require(try! encoded([a]) == encoded([b]), "nonrow")
            continue
        }
        let uid = Data((result["uid"] as! String).utf8)
        let parent = Data((result["elternUid"] as! String).utf8)
        let order = result["reihenfolge"] as! Int
        require(!uid.isEmpty && ids.insert(uid).inserted, "unique UID")
        require(uid != parent,"self")
        map[uid] = parent
        require(groups[parent,default:[]].insert(order).inserted,"unique order")
        for k in ["uid","elternUid","reihenfolge"] { source.removeValue(forKey:k); result.removeValue(forKey:k) }
        // NSDictionary compares ordinary fields (these fixtures only have exact scalar fields).
        require(NSDictionary(dictionary: source).isEqual(to: result), "preserve fields")
    }
    for (p,g) in groups { require(p.isEmpty || ids.contains(p),"parent exists"); require(g.min() == 0 && g.max() == g.count-1,"contiguous order") }
    var done = Set<Data>()
    for id in ids where !done.contains(id) {
        var seen = Set<Data>(); var current = id
        while !current.isEmpty && !done.contains(current) { require(seen.insert(current).inserted,"cycle"); current = map[current]! }
        done.formUnion(seen)
    }
}
let target = CommandLine.arguments[1]
let mode = CommandLine.arguments[2]
if mode == "correctness" {
    let composed = "é", decomposed = "e\u{301}"
    let small: [Any] = [
        ["id":"b","uid":"same","elternUid":"same","reihenfolge":true,"unknown":["test":1]],
        ["id":"a","uid":"same","elternUid":"same","reihenfolge":-1],
        ["id":"z","uid":composed,"elternUid":decomposed,"reihenfolge":3],
        ["id":"y","uid":decomposed,"elternUid":composed,"reihenfolge":2],
        ["id":"a","uid":"","elternUid":"missing"], NSNull(), "literal", ["id":"x","uid":"self","elternUid":"self"],
        ["id":"a","uid":"\u{1F338}","elternUid":"\u{1F338}","reihenfolge":2147483648]
    ]
    let reserved = (0..<2000).map { i in ["id":"repeat","uid":"","elternUid":"","reihenfolge":i] }
    let occupied = try ArchiveTaskGraph.normalize(Array(reserved.prefix(1000))).compactMap { $0 as? [String:Any] }.enumerated().map { i,row in ["id":"other-\(i)","uid":row["uid"]!,"elternUid":"","reihenfolge":i] }
    let fixtures: [[Any]] = [[],small,reserved+occupied,rows("normal",1000),rows("reverse",1000),rows("mixed",1000),rows("chain",1000)]
    var outputs: [[Any]] = []
    for (i,input) in fixtures.enumerated() {
        let output = try ArchiveTaskGraph.normalize(input); try check(input,output)
        let again = try ArchiveTaskGraph.normalize(output); require(try! encoded(output) == encoded(again),"idempotent \(i)")
        outputs.append(output)
    }
    for key in ["id","uid","elternUid"] {
        do { _ = try ArchiveTaskGraph.normalize([[key:17]]); fatalError("bad type accepted") }
        catch ArchiveTaskGraph.Invalid.fieldType { }
    }
    try encoded(outputs).write(to:URL(fileURLWithPath:target))
    print("7 fixtures and 3 invalid-field cases passed; checks: unique bytes, cycle-free, contiguous order, fields, idempotent")
} else {
    let n = 100000
    let kind = mode
    let input = rows(kind,n)
    var elapsed = [Double](); var output: [Any] = []
    for _ in 0..<3 {
        let start = DispatchTime.now().uptimeNanoseconds
        let next = try ArchiveTaskGraph.normalize(input)
        elapsed.append(Double(DispatchTime.now().uptimeNanoseconds-start)/1e9)
        output = next
    }
    print("\(kind) \(n) tasks seconds: \(elapsed.map { String(format: "%.6f",$0) }.joined(separator:","))")
    require(output.count == n,"large count")
    var records = Data()
    for (a,b) in zip(input,output) {
        let source = a as! [String:Any], result = b as! [String:Any]
        for k in ["id","title"] { require(source[k] as! String == result[k] as! String,"large fields") }
        require((source["custom"] as! [String:Int]) == (result["custom"] as! [String:Int]),"large custom")
        let uid = result["uid"] as! String, parent = result["elternUid"] as! String, order = result["reihenfolge"] as! Int
        records.append(contentsOf: "\(uid)\t\(parent)\t\(order)\n".utf8)
    }
    try records.write(to:URL(fileURLWithPath:target+"-"+kind+".tsv"))
}
