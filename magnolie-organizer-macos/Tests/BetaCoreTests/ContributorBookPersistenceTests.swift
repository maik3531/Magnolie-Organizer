import Foundation
import XCTest
@testable import BetaCore

final class ContributorBookPersistenceTests: XCTestCase {
    func testContributorFlagSurvivesReopenOnlyInSelectedBook() throws {
        let fm = FileManager.default
        let root = fm.temporaryDirectory.resolvingSymlinksInPath().appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: root, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: root) }
        let a = root.appendingPathComponent("A")
        let b = root.appendingPathComponent("B")

        func book(_ title: String, _ enabled: Bool) -> String {
            #"""
            {"version":6,"termine":[{"id":"one","titel":"\#(title)"}],"aufgaben":[],"kontakte":[],"notizen":[],
             "einstellungen":{"regional":{"language":"en"},"allgemein":{"contributorFreigeschaltet":\#(enabled)}}}
            """#
        }
        func seed(_ directory: URL, _ text: String) throws -> URL {
            let store = try AtomicStore(directory: directory)
            XCTAssertNil(try store.load())
            try Document.assertNoLoss(Document.object("{}"), Document.plain(text))
            try store.commit(text)
            return store.file
        }
        func verify(_ directory: URL, _ expected: String) throws {
            let store = try AtomicStore(directory: directory)
            let text = try XCTUnwrap(store.load())
            _ = try Document.plain(text)
            XCTAssertEqual(text, expected)
        }
        _ = try seed(a, book("A", false))
        let fileB = try seed(b, book("B", false))
        let originalB = try Data(contentsOf: fileB)
        try verify(b, book("B", false))
        do {
            let writer = try AtomicStore(directory: a)
            let before = try XCTUnwrap(writer.load())
            XCTAssertEqual(before, book("A", false))
            let after = book("A", true)
            try Document.assertNoLoss(Document.plain(before), Document.plain(after))
            try writer.commit(after)
        }
        try verify(a, book("A", true))
        try verify(b, book("B", false))
        XCTAssertEqual(try Data(contentsOf: fileB), originalB)
    }
}
