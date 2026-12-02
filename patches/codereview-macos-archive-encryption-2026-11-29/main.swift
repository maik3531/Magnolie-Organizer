import Foundation
let vectors = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))) as! [String:String]
let password="prüf-Passwort"
let archive=Data(base64Encoded:vectors["archiveBytes"]!)!, book=Data(base64Encoded:vectors["bookBytes"]!)!
var passed=0, failed=0
func check(_ name:String,_ test:() throws -> Bool) { do { if try test() { passed+=1; print("PASS \(name)") } else {failed+=1; print("FAIL \(name)")} } catch { failed+=1;print("FAIL \(name): \(error)") } }
func rejected(_ test:() throws -> Void) -> Bool { do {try test();return false} catch {return true} }
func mutate(_ text:String,_ field:String,_ value:Any) throws -> String { var root=try Document.object(text);root[field]=value;return try Document.encode(root) }
func flip(_ text:String,_ field:String) throws -> String { let root=try Document.object(text);var b=Data(base64Encoded:root[field] as! String)!;b[0] ^= 1;return try mutate(text,field,b.base64EncodedString()) }
for v in [1,2] {
    let a=vectors["archive\(v)"]!, b=vectors["book\(v)"]!
    check("v\(v) profile bytes and durable snapshot") {
        let (text,session)=try Encryption.unlock(b,password:password)
        let saved=try session.encrypt(text)
        let snapshot=try session.openSnapshot(saved)
        let root=try Document.object(saved)
        return Data(text.utf8)==book && snapshot==text && (root["extension"] as? String)=="keep"
    }
    check("v\(v) normal unlock rejects archive") {rejected { _=try Encryption.unlock(a,password:password) }}
    check("v\(v) archive bytes preserved") {
#if BEFORE
        let (text,_)=try Encryption.unlock(a,password:password);return Data(text.utf8)==archive
#else
        return try Encryption.openArchivePayload(a,password:password)==archive
#endif
    }
#if !BEFORE
    check("v\(v) archive opener rejects profile") {rejected { _=try Encryption.openArchivePayload(b,password:password) }}
    check("v\(v) wrong password") {rejected { _=try Encryption.openArchivePayload(a,password:"wrong") }}
    check("v\(v) changed ciphertext") {let bad=try flip(a,"daten");return rejected { _=try Encryption.openArchivePayload(bad,password:password) }}
    check("v\(v) changed nonce") {let bad=try flip(a,v==1 ? "nonce":"datenNonce");return rejected { _=try Encryption.openArchivePayload(bad,password:password) }}
    for name in ["unknown","invalidUTF8","duplicate"] {check("v\(v) rejects \(name)") {rejected { _=try Encryption.openArchivePayload(vectors[name+String(v)]!,password:password) }}}
    for (field,value):(String,Any) in [("runden",true),("runden",49999),("fassung",true),("verfahren","other"),("salz","AA==")] {
        check("v\(v) rejects invalid \(field) \(value)") {let bad=try mutate(a,field,value);return rejected { _=try Encryption.openArchivePayload(bad,password:password) }}
    }
    if v==2 {for field in ["dekKennung","dekNonce","dekDaten"] {check("v2 tampered \(field)") {let bad=try flip(a,field);return rejected { _=try Encryption.openArchivePayload(bad,password:password) }}}}
#endif
}
#if !BEFORE
check("plaintext archive rejected") {rejected { _=try Encryption.openArchivePayload(String(data:archive,encoding:.utf8)!,password:password) }}
#endif
print("\(passed)/\(passed+failed) passed")
exit(failed==0 ? 0:1)
