import Foundation
// Linux-only test adapter; no product crypto changes.
struct SymmetricKey { let data: Data; init(data: Data) { self.data = data } }
let kSecRandomDefault = 0
let errSecSuccess: Int32 = 0
func SecRandomCopyBytes(_ ignored: Int, _ n: Int, _ out: UnsafeMutableRawPointer) -> Int32 { host_random(out.assumingMemoryBound(to: UInt8.self), Int32(n)) == 1 ? 0 : -1 }
typealias CCPBKDFAlgorithm = UInt32
typealias CCPseudoRandomAlgorithm = UInt32
let kCCPBKDF2: UInt32 = 2
let kCCPRFHmacAlgSHA256: UInt32 = 3
let kCCSuccess: Int32 = 0
func CCKeyDerivationPBKDF(_ algorithm: UInt32, _ pw: UnsafePointer<Int8>?, _ plen: Int, _ salt: UnsafePointer<UInt8>, _ slen: Int, _ prf: UInt32, _ rounds: UInt32, _ out: UnsafeMutablePointer<UInt8>, _ olen: Int) -> Int32 {
    guard algorithm == kCCPBKDF2, prf == kCCPRFHmacAlgSHA256 else { return -1 }
    return host_pbkdf(pw,Int32(plen),salt,Int32(slen),Int32(rounds),out,Int32(olen)) == 1 ? 0 : -1
}
enum AES { enum GCM {
    struct Nonce { let bytes: Data; init(data: Data) throws { guard data.count == 12 else { throw BetaError("nonce") }; bytes = data } }
    struct SealedBox { let nonce: Nonce; let ciphertext: Data; let tag: Data
        init(nonce: Nonce, ciphertext: Data, tag: Data) throws { self.nonce=nonce; self.ciphertext=ciphertext; self.tag=tag }
    }
    private static func run(_ enc: Bool, _ input: Data, _ key: SymmetricKey, _ nonce: Nonce, _ aad: Data, _ tag: inout [UInt8]) throws -> Data {
        guard key.data.count == 32, tag.count == 16 else { throw BetaError("crypto lengths") }
        let k=Array(key.data), iv=Array(nonce.bytes), a=Array(aad), i=Array(input)
        var out=[UInt8](repeating: 0,count: max(1,i.count+16))
        guard host_gcm(enc ? 1 : 0,k,iv,a,Int32(a.count),i,Int32(i.count),&out,&tag)==1 else { throw BetaError("authentication failed") }
        return Data(out.prefix(i.count))
    }
    static func seal(_ plain: Data, using key: SymmetricKey, nonce: Nonce, authenticating aad: Data) throws -> SealedBox {
        var tag=[UInt8](repeating:0,count:16); let cipher=try run(true,plain,key,nonce,aad,&tag)
        return try SealedBox(nonce:nonce,ciphertext:cipher,tag:Data(tag))
    }
    static func open(_ box: SealedBox, using key: SymmetricKey, authenticating aad: Data) throws -> Data {
        var tag=Array(box.tag); return try run(false,box.ciphertext,key,box.nonce,aad,&tag)
    }
} }
