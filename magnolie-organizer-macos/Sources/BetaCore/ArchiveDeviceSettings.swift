import Foundation

/// Cross-platform complete archives are never a source of local device preferences.
/// Apply only to the validated, normalized data tree before the restore transform.
/// The live tree must come from the actual authenticated book, not the renderer.
public enum ArchiveDeviceSettings {
    public enum InvalidStructure: Error { case settingsContainer }

    private static func object(_ value: Any?) throws -> [String: Any]? {
        guard let value else { return nil }
        guard let result = value as? [String: Any] else { throw InvalidStructure.settingsContainer }
        return result
    }

    /// Preserve the three device-local paths defined by the desktop archive contract.
    /// Absence in the actual local book also matters: never fall back to a foreign value.
    /// All unrelated incoming fields remain intact. No restore or sync authority is issued.
    public static func preserve(incoming: [String: Any], live: [String: Any]) throws -> [String: Any] {
        let localSettings = try object(live["einstellungen"])
        let localGeneral = try object(localSettings?["allgemein"])
        var settings = try object(incoming["einstellungen"])
        var general = try object(settings?["allgemein"])
        for key in ["tray", "sicherungsordner"] {
            if let value = localGeneral?[key] {
                if general == nil { general = [:] }
                general?[key] = value
            } else {
                general?.removeValue(forKey: key)
            }
        }
        // A foreign sync object is never retained, even if the local book has none.
        // Validate the local container before carrying it to the epoch transform.
        let localSync = try object(localSettings?["sync"])
        if let general {
            if settings == nil { settings = [:] }
            settings?["allgemein"] = general
        }
        if let localSync {
            if settings == nil { settings = [:] }
            settings?["sync"] = localSync
        } else {
            settings?.removeValue(forKey: "sync")
        }
        var result = incoming
        if let settings { result["einstellungen"] = settings }
        return result
    }
}
