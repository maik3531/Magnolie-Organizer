#if os(macOS)
import AppKit
import BetaCore

/// The user selects, unlocks and confirms a checked archive before restore admission closes.
@MainActor final class ArchiveImportHost {
    private(set) var active = false

    func begin(bundle: URL, isCurrent: @escaping () -> Bool,
               settings: @escaping () throws -> [String: String],
               translate: (String) -> String) async throws -> ArchiveImportSelection.Checked? {
        guard !active, isCurrent(), !Task.isCancelled else { return nil }
        active = true
        defer { active = false }
        let context = try settings()
        guard let language = context["language"], let timeZone = context["timeZone"],
              let homeCountry = context["homeCountry"] else {
            throw BetaError("Invalid complete archive request.")
        }
        func requireCurrent() throws {
            guard isCurrent(), !Task.isCancelled, try settings() == context else {
                throw BetaError("The document or regional settings changed. Start the file import again.")
            }
        }
        let panel = NSOpenPanel()
        panel.title = translate("Import")
        panel.canChooseDirectories = false; panel.allowsMultipleSelection = false
        // Desktop complete archives are JSON payloads or encrypted JSON envelopes.
        // Let the strict native marker check decide, not a filename suffix.
        guard panel.runModal() == .OK, let url = panel.url else { return nil }
        try requireCurrent()
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        let selection: ArchiveImportSelection = try await withCheckedThrowingContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                do { continuation.resume(returning: try ArchiveImportSelection(url: url, read: FileImportProcess.readSelected)) }
                catch { continuation.resume(throwing: error) }
            }
        }
        try requireCurrent()
        let password: String?
        if selection.encrypted {
            let prompt = NSAlert()
            prompt.messageText = translate("Backup password")
            prompt.informativeText = translate("The archive is encrypted. Enter the password to check it completely before importing it.")
            let field = NSSecureTextField(frame: NSRect(x: 0, y: 0, width: 300, height: 24))
            field.setAccessibilityLabel(translate("Password")); prompt.accessoryView = field
            prompt.addButton(withTitle: translate("Import")); prompt.addButton(withTitle: translate("Cancel"))
            defer { field.stringValue = "" }
            guard prompt.runModal() == .alertFirstButtonReturn else { return nil }
            password = field.stringValue
        } else { password = nil }
        try requireCurrent()
        let (checked, preview): (ArchiveImportSelection.Checked, ArchiveImportSelection.Preview) = try await withCheckedThrowingContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                do {
                    let value = try selection.check(password: password, language: language, timeZone: timeZone,
                        homeCountry: homeCountry, read: FileImportProcess.readSelected,
                        run: { try FileImportProcess.runArchive($0, bundle: bundle) })
                    continuation.resume(returning: (value, try value.preview()))
                } catch { continuation.resume(throwing: error) }
            }
        }
        try requireCurrent()
        let confirmation = NSAlert()
        confirmation.alertStyle = .warning
        confirmation.messageText = translate("Replace completely")
        let summary = translate("Validated archive\nSource: %(source)s\nCreated: %(created)s\nApplication entries: %(entries)s\nPhotos: %(photos)s, Attachments: %(attachments)s\n\nThe current data will be backed up locally automatically and then completely replaced.")
        confirmation.informativeText = selection.name + "\n\n" + summary
            .replacingOccurrences(of: "%(source)s", with: preview.source)
            .replacingOccurrences(of: "%(created)s", with: preview.created)
            .replacingOccurrences(of: "%(entries)s", with: String(preview.entries))
            .replacingOccurrences(of: "%(photos)s", with: String(preview.photos))
            .replacingOccurrences(of: "%(attachments)s", with: String(preview.attachments))
        confirmation.addButton(withTitle: translate("Cancel"))
        confirmation.addButton(withTitle: translate("Restore completely"))
        guard confirmation.runModal() == .alertSecondButtonReturn else { return nil }
        try requireCurrent()
        return checked
    }

    nonisolated static func readSelected(_ url: URL) throws -> Data {
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        return try FileImportProcess.readSelected(url)
    }
}
#endif
