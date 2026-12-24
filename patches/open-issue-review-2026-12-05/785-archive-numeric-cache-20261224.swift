import Foundation

@main struct Probe {
    static func check(_ text: String, _ exact: Bool) -> Bool {
        do { try ArchiveDocumentNormalization.probe(Data(text.utf8), exactBook: exact); return true }
        catch { return false }
    }
    static func main() {
        let valid = ["0", "1", "-1", "1.0", "1e0", "1E+0", "9007199254740991", "0.1", "1.25", "[0,1,1,1.0,1e0]", #"{"x":"1e9999","y":"escaped \" -0 1e9999","z":1}"#, "[" + (0..<2200).map(String.init).joined(separator: ",") + ",0,2199]"]
        let invalid = ["9007199254740992", "1e9999", "1e-9999", "0.10000000000000001", "1" + String(repeating:"0", count:128), "[1,1,1e9999]", "[" + (0..<2200).map(String.init).joined(separator: ",") + ",9007199254740992]"]
        for exact in [false,true] {
            for (i,s) in valid.enumerated() { let ok=check(s,exact); print("case valid \(exact) \(i) \(ok)"); precondition(ok) }
            for (i,s) in invalid.enumerated() { let ok=check(s,exact); print("case invalid \(exact) \(i) \(ok)"); precondition(!ok) }
            for (i,s) in ["-0","-0.0","-0e0","[0,-0]","[-0,0]"].enumerated() {let ok=check(s,exact); print("case negative-zero \(exact) \(i) \(ok)"); if exact {precondition(!ok)} }
        }
        // Both modes must remain independent even when an ordinary call preceded exact.
        for _ in 0..<3 { _ = check("[-0,0]",false); precondition(!check("[-0,0]",true)) }
        print("mode-isolation 3/3")
        let n=100000
        let repeating="["+(0..<n).map { ["0","1","-1","0.1","1.0","1e0","7","1.25"][ $0 % 8 ] }.joined(separator:",")+"]"
        let unique="["+(0..<n).map(String.init).joined(separator:",")+"]"
        let mixed="["+(0..<n).map { $0 % 2 == 0 ? "0" : String($0) }.joined(separator:",")+"]"
        for (label, value) in [("repeated",repeating),("unique",unique),("mixed",mixed)] {
            let data=Data(value.utf8)
            for exact in [false,true] {
                for run in 1...3 {
                    let t=ProcessInfo.processInfo.systemUptime
                    try! ArchiveDocumentNormalization.probe(data, exactBook: exact)
                    print(String(format:"bench %@ %@ %d %.6f", label, exact ? "exact" : "ordinary", run, ProcessInfo.processInfo.systemUptime-t))
                }
            }
        }
    }
}
