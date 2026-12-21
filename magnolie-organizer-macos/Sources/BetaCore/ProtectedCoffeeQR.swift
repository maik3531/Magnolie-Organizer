#if os(macOS)
import CryptoKit
import Foundation
import WebKit

/// The organizer gets only the coffee QR. The manual also has a fixed portrait slot.
public enum ProtectedCoffeeQR {
    private enum Asset: UInt8 {
        case coffee = 1, portrait = 2

        var filename: String { self == .coffee ? "kaffee-qr.mga" : "maik-walter.mga" }
        var mime: String { self == .coffee ? "image/png" : "image/jpeg" }
        var signature: [UInt8] {
            self == .coffee ? [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a] : [0xff, 0xd8, 0xff]
        }
        var selector: String {
            switch self {
            case .coffee: return #"img.kaffee-qr[src="kaffee-qr.png"]"#
            case .portrait: return #"#seiten figure.autorenbild > img.autorenfoto[src="maik-walter.jpg"]"#
            }
        }
    }

    public static func install(in controller: WKUserContentController, entry: URL) throws {
        try install(.coffee, in: controller, entry: entry)
    }

    static func installPortrait(in controller: WKUserContentController, manual: ManualContent) throws {
        try install(.portrait, in: controller, entry: manual.entry())
    }

    private static func install(_ asset: Asset, in controller: WKUserContentController, entry: URL) throws {
        let container = entry.deletingLastPathComponent().appendingPathComponent(asset.filename)
        let file = try FileHandle(forReadingFrom: container)
        defer { try? file.close() }
        let maximumPayload = 1024 * 1024
        let data = try file.read(upToCount: 24 + maximumPayload + 16 + 1) ?? Data()
        guard data.count >= 40, data.count <= 24 + maximumPayload + 16,
              data.prefix(8).elementsEqual([0x4d, 0x47, 0x41, 0x31, 1, asset.rawValue, asset.rawValue, 0]) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let ciphertextAndTagLength = data[20..<24].reduce(0) { ($0 << 8) | Int($1) }
        guard ciphertextAndTagLength == data.count - 24 else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let box = try AES.GCM.SealedBox(nonce: AES.GCM.Nonce(data: data[8..<20]),
                                       ciphertext: data[24..<(data.count - 16)], tag: data.suffix(16))
        let key = SymmetricKey(data: SHA256.hash(data: Data("Magnolie/native-personal-assets/2026/MGA-v1".utf8)))
        let imageData = try AES.GCM.open(box, using: key, authenticating: data.prefix(24))
        guard imageData.starts(with: asset.signature) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let expected = String(decoding: try JSONEncoder().encode(entry.absoluteString), as: UTF8.self)
        let source = """
          (() => {
            if (location.href.split('#', 1)[0] !== new URL(\(expected)).href) return;
            const show = () => {
              document.querySelectorAll('\(asset.selector)').forEach(image => {
                image.src = 'data:\(asset.mime);base64,\(imageData.base64EncodedString())';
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
