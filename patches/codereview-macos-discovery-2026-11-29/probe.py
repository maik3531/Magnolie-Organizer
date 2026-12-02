import pathlib,sys,subprocess,tempfile,hashlib,json
src=pathlib.Path(sys.argv[1]).read_text(); start=src.index('    private func listSystemSources('); end=src.index('\n    }',start)+len('\n    }\n'); original=src[start:end]; assert original.count('guard plain != nil, !restoring else')==1
candidate=original.replace('guard plain != nil, !restoring else','guard plain != nil, !restoring, !closePending else').replace('guard self.plain != nil, !self.restoring, self.documentGeneration == generation else','guard self.plain != nil, !self.restoring, !self.closePending, self.documentGeneration == generation else').replace('DispatchQueue.main.async { self.alert(error.localizedDescription) }','''DispatchQueue.main.async {
                    guard self.plain != nil, !self.restoring, !self.closePending, self.documentGeneration == generation else { return }
                    self.alert(error.localizedDescription)
                }''')
prefix='''import Foundation
// Deterministic stand-ins for asynchronous Task and main-queue delivery.
var tasks: [() async -> Void] = []
var deliveries: [() -> Void] = []
func Task(@_implicitSelfCapture _ body: @escaping () async -> Void) { tasks.append(body) }
struct DispatchQueue { static let main = DispatchQueue(); func async(_ body: @escaping () -> Void) { deliveries.append(body) } }
enum SystemSourcePolicy { enum Kind: String { case contacts, events, reminders } }
struct Denied: LocalizedError { var errorDescription: String? { "DENIED" } }
final class Accounts {
    var accessFails = false, statusFails = false, requests = 0, reads = 0
    var data: [String:Any] = ["adressbuecher": [["name":"B"],["name":"A"]], "kalender": [["name":"Events","art":"events"],["name":"Reminders","art":"reminders"]]]
    func requestAccess(_ kind: SystemSourcePolicy.Kind) async throws { requests += 1; if accessFails { throw Denied() } }
    func status() async throws -> [String:Any] { reads += 1; if statusFails { throw Denied() }; return data }
}
final class Host {
    var plain: String? = "book", restoring = false, closePending = false, documentGeneration = UUID()
    var alerts: [String] = []
    let systemAccounts = Accounts()
    func alert(_ message: String) { alerts.append(message) }
    func run(_ kind: SystemSourcePolicy.Kind) { listSystemSources(kind) }
'''
suffix='''}
@main struct Runner {
 static func main() async {
    var results: [String: Bool] = [:]
    for outcome in ["success", "access failure", "status failure"] {
        for change in ["none", "lock", "restore", "switch", "close"] {
            let h = Host(); h.systemAccounts.accessFails = outcome == "access failure"; h.systemAccounts.statusFails = outcome == "status failure"
            h.run(.contacts)
            for task in tasks { await task() }; tasks.removeAll()
            switch change { case "lock": h.plain = nil; case "restore": h.restoring = true; case "switch": h.documentGeneration = UUID(); case "close": h.closePending = true; default: break }
            for deliver in deliveries { deliver() }; deliveries.removeAll()
            let expected = change == "none" ? (outcome == "success" ? h.alerts.count == 1 && h.alerts[0].hasSuffix("A\\nB") : h.alerts == ["DENIED"]) : h.alerts.isEmpty
            results[outcome + "/" + change] = expected && h.systemAccounts.requests == 1 && h.systemAccounts.reads == (outcome == "access failure" ? 0 : 1)
        }
    }
    for mode in ["lock", "restore", "close"] {
        let h = Host(); if mode == "lock" { h.plain = nil }; if mode == "restore" { h.restoring = true }; if mode == "close" { h.closePending = true }
        h.run(.events); for task in tasks { await task() }; tasks.removeAll(); for deliver in deliveries { deliver() }; deliveries.removeAll()
        results["start/"+mode] = h.systemAccounts.requests == 0 && h.systemAccounts.reads == 0 && h.alerts == ["Unlock first."]
    }
    for kind in [SystemSourcePolicy.Kind.events, .reminders] {
        let h = Host(); h.run(kind); for task in tasks { await task() }; tasks.removeAll(); for deliver in deliveries { deliver() }; deliveries.removeAll()
        results["kind/"+kind.rawValue] = h.alerts.count == 1 && h.alerts[0].hasSuffix(kind == .events ? "Events" : "Reminders")
    }
    let h = Host(); h.systemAccounts.data = [:]; h.run(.contacts); for task in tasks { await task() }; tasks.removeAll(); for deliver in deliveries { deliver() }; deliveries.removeAll()
    results["empty"] = h.alerts == ["No accessible sources in this macOS service."]
    print(String(data: try! JSONSerialization.data(withJSONObject: results,options:[.sortedKeys]), encoding:.utf8)!)
 }
}
'''
report={}
for label,body in [('original',original),('candidate',candidate)]:
 with tempfile.TemporaryDirectory() as tmp:
  p=pathlib.Path(tmp); (p/'probe.swift').write_text(prefix+body+suffix)
  subprocess.run(['swiftc','-swift-version','5','-parse-as-library',str(p/'probe.swift'),'-o',str(p/'probe')],check=True)
  values=json.loads(subprocess.check_output([str(p/'probe')],text=True));report[label]={'passed':sum(values.values()),'total':len(values),'cases':values}
print(json.dumps(report,indent=2,sort_keys=True))
assert report['candidate']['passed']==report['candidate']['total'] and report['original']['passed']<report['original']['total']
