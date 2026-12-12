#if os(macOS)
import CryptoKit
import Foundation
import WebKit

/// Displays only the bundled, authenticated coffee QR. No plaintext asset is written.
public enum ProtectedCoffeeQR {
    public static func install(in controller: WKUserContentController, entry: URL) throws {
        let container = entry.deletingLastPathComponent().appendingPathComponent("kaffee-qr.mga")
        let file = try FileHandle(forReadingFrom: container)
        defer { try? file.close() }
        let maximumPayload = 1024 * 1024
        let data = try file.read(upToCount: 24 + maximumPayload + 16 + 1) ?? Data()
        guard data.count >= 40, data.count <= 24 + maximumPayload + 16,
              data.prefix(8).elementsEqual([0x4d, 0x47, 0x41, 0x31, 1, 1, 1, 0]) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let ciphertextAndTagLength = data[20..<24].reduce(0) { ($0 << 8) | Int($1) }
        guard ciphertextAndTagLength == data.count - 24 else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let box = try AES.GCM.SealedBox(nonce: AES.GCM.Nonce(data: data[8..<20]),
                                       ciphertext: data[24..<(data.count - 16)], tag: data.suffix(16))
        let key = SymmetricKey(data: SHA256.hash(data: Data("Magnolie/native-personal-assets/2026/MGA-v1".utf8)))
        let png = try AES.GCM.open(box, using: key, authenticating: data.prefix(24))
        guard png.starts(with: [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let expected = String(decoding: try JSONEncoder().encode(entry.absoluteString), as: UTF8.self)
        let source = """
          (() => {
            if (location.href.split('#', 1)[0] !== new URL(\(expected)).href) return;
            const show = () => {
              document.querySelectorAll('img.kaffee-qr[src="kaffee-qr.png"]').forEach(image => {
                image.src = 'data:image/png;base64,\(png.base64EncodedString())';
              });
            };
            const observer = new MutationObserver(show);
            observer.observe(document, { childList: true, subtree: true });
            show();
          })();
          """
        controller.addUserScript(WKUserScript(source: source, injectionTime: .atDocumentStart,
                                               forMainFrameOnly: true, in: .defaultClient))
    }
}
#endif
