#!/usr/bin/env python3
"""Run the source-bound native-discovery method against controlled Swift doubles.
Usage: python3 probe.py <source-tree> [--candidate]. No Apple APIs are invoked.
"""
import argparse, pathlib, subprocess, tempfile, json
p=argparse.ArgumentParser(); p.add_argument('root',type=pathlib.Path); p.add_argument('--candidate',action='store_true'); args=p.parse_args()
base=args.root/'Magnolie-Organizer-macOS-Beta/Sources/MacBeta'
source=(base/'SystemAccounts.swift').read_text(); host=(base/'main.swift').read_text()
def extract(s, signature):
    start=s.index(signature); brace=s.index('{',start); depth=1; pos=brace+1
    while depth:
        if s[pos]=='{': depth+=1
        elif s[pos]=='}': depth-=1
        pos+=1
    return s[start:pos]
# Each original method has balanced braces including string interpolation; do not
# compile the entire AppKit/EventKit/Contacts-dependent module on Linux.
status=extract(source,'    func status(requestID: String? = nil) -> [String: Any]')
if args.candidate:
    store_method=extract(source,'    func discoveryNames(_ kind: SystemSourcePolicy.Kind, control: SystemSourceReadControl) throws -> [String]')
    facade=extract(source,'    func discoveryNames(_ kind: SystemSourcePolicy.Kind) async throws -> [String]')
    assert 'let names = try await systemAccounts.discoveryNames(kind)' in host
    assert 'try await perform { try $0.discoveryNames(kind, control: $1) }' in facade
    path='try store.discoveryNames(kind, control: control).sorted()'
else:
    store_method=''
    # Exact selected-list extraction from menu, using status() as the facade does.
    start=host.index('                let key = kind == .contacts ? "adressbuecher" : "kalender"',host.index('private func listSystemSources'))
    end=host.index('                DispatchQueue.main.async',start)
    menu=host[start:end]
    path='''try control.check(); let status = store.status(); try control.check()
'''+menu+'                return names'
    assert 'let status = try await systemAccounts.status()' in host
    path='''try { () throws -> [String] in
'''+path+'\n}()'
pre=r'''
import Foundation
struct BetaError: Error, CustomStringConvertible { let description: String; init(_ s:String){description=s} }
struct SystemSourcePolicy {
    enum Kind: String, CaseIterable { case events, reminders, contacts }
    static func uid(_ kind:Kind,_ id:String)->String { kind.rawValue+":"+id }
}
final class SystemSourceReadControl { var cancelled=false; func check() throws { if cancelled { throw BetaError("cancelled") } } }
struct Source { let title:String }
enum CalType { case birthday, normal }
enum Entity { case event, reminder }
struct Calendar { let calendarIdentifier:String; let title:String; let source:Source; let allowsContentModifications:Bool=true; let type:CalType = .normal }
struct Book { let identifier:String; let name:String }
final class Events {
    var reads=0; var rows:[Entity:[Calendar]]=[:]; var hook:(()->Void)?
    func calendars(for e:Entity)->[Calendar] { reads+=1; hook?(); return rows[e] ?? [] }
}
final class Contacts {
    var reads=0; var rows:[Book]=[]; var broken=false; var hook:(()->Void)?
    func containers(matching: String?) throws -> [Book] { reads+=1; hook?(); if broken { throw BetaError("native secret") }; return rows }
}
final class Store {
    let events=Events(); let contacts=Contacts()
    var perms: [SystemSourcePolicy.Kind:String] = [.events:"authorized",.reminders:"authorized",.contacts:"authorized"]
    func authorization(_ k:SystemSourcePolicy.Kind)->String { perms[k] ?? "denied" }
    func requireAccess(_ k:SystemSourcePolicy.Kind) throws { if authorization(k) != "authorized" { throw BetaError("access denied") } }
'''
post=r'''
}
func discovery(_ store:Store,_ kind:SystemSourcePolicy.Kind,_ control:SystemSourceReadControl) throws -> [String] {
    return PATH
}
func fresh()->Store {
    let s=Store()
    s.events.rows = [.event:[Calendar(calendarIdentifier:"e",title:"Calendar",source:Source(title:"iCloud"))], .reminder:[Calendar(calendarIdentifier:"r",title:"Reminders",source:Source(title:"Local"))]]
    s.contacts.rows = [Book(identifier:"1",name:"Zeta"),Book(identifier:"2",name:"Alpha")]
    return s
}
var rows:[[String:Any]]=[]
func check(_ name:String,_ test:()->Bool) { rows.append(["name":name,"pass":test()]) }
func rejected(_ run:() throws->[String], contains:String)->Bool { do { _=try run(); return false } catch { return String(describing:error).contains(contains) } }
check("contacts sorted") { let s=fresh(); return (try? discovery(s,.contacts,SystemSourceReadControl())) == ["Alpha","Zeta"] }
check("events names") { let s=fresh(); return (try? discovery(s,.events,SystemSourceReadControl())) == ["Calendar (iCloud)"] }
check("reminders names") { let s=fresh(); return (try? discovery(s,.reminders,SystemSourceReadControl())) == ["Reminders (Local)"] }
check("empty authorized contacts") { let s=fresh(); s.contacts.rows=[]; return (try? discovery(s,.contacts,SystemSourceReadControl())) == [] }
check("empty authorized events") { let s=fresh(); s.events.rows[.event]=[]; return (try? discovery(s,.events,SystemSourceReadControl())) == [] }
check("empty authorized reminders") { let s=fresh(); s.events.rows[.reminder]=[]; return (try? discovery(s,.reminders,SystemSourceReadControl())) == [] }
check("contact failure is not empty") { let s=fresh(); s.contacts.broken=true; return rejected({try discovery(s,.contacts,SystemSourceReadControl())},contains:"address books could not be read") }
check("contacts never read unrelated calendars") { let s=fresh(); _=try? discovery(s,.contacts,SystemSourceReadControl()); return s.events.reads==0 && s.contacts.reads==1 }
check("events never read unrelated sources") { let s=fresh(); _=try? discovery(s,.events,SystemSourceReadControl()); return s.events.reads==1 && s.contacts.reads==0 }
check("reminders never read unrelated sources") { let s=fresh(); _=try? discovery(s,.reminders,SystemSourceReadControl()); return s.events.reads==1 && s.contacts.reads==0 }
check("unrelated contact failure does not block events") { let s=fresh(); s.contacts.broken=true; return (try? discovery(s,.events,SystemSourceReadControl())) == ["Calendar (iCloud)"] }
for kind in SystemSourcePolicy.Kind.allCases {
    check("permission lost before \(kind.rawValue)") { let s=fresh(); s.perms[kind]="denied"; return rejected({try discovery(s,kind,SystemSourceReadControl())},contains:"access denied") && s.events.reads==0 && s.contacts.reads==0 }
    check("permission lost during \(kind.rawValue)") { let s=fresh(); let revoke={s.perms[kind]="denied"}; s.events.hook=revoke; s.contacts.hook=revoke; return rejected({try discovery(s,kind,SystemSourceReadControl())},contains:"access denied") }
    check("cancelled during \(kind.rawValue)") { let s=fresh(), c=SystemSourceReadControl(); s.events.hook={c.cancelled=true}; s.contacts.hook={c.cancelled=true}; return rejected({try discovery(s,kind,c)},contains:"cancelled") }
}
check("cancelled before direct read") { let s=fresh(),c=SystemSourceReadControl(); c.cancelled=true; return rejected({try discovery(s,.contacts,c)},contains:"cancelled") && s.events.reads==0 && s.contacts.reads==0 }
print(String(data:try! JSONSerialization.data(withJSONObject:rows,options:[.sortedKeys]),encoding:.utf8)!)
'''
# Only facade's queue/check behavior is represented by doubles; the store body
# and old menu extraction are exact product method text.
with tempfile.TemporaryDirectory() as t:
    file=pathlib.Path(t)/'probe.swift'; exe=pathlib.Path(t)/'probe'
    file.write_text(pre+status+'\n'+store_method+'\n'+post.replace('PATH',path))
    subprocess.run(['swiftc','-swift-version','5',str(file),'-o',str(exe)],check=True)
    rows=json.loads(subprocess.check_output([str(exe)]))
print(json.dumps({'candidate':args.candidate,'passed':sum(x['pass'] for x in rows),'total':len(rows),'cases':rows},indent=2))
