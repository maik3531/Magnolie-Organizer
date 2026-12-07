namespace MagnolieOrganizer.Windows;

internal sealed partial class TelefonStore
{
    // Enumerate only authenticated, retained native location choices. This does
    // not open a photo/video destination, create a catalog, change a selection,
    // require a live phone connection or reinterpret imported path strings.
    internal IReadOnlyList<NativeMediaBackupParent> NativeBackupMaintenanceSources(Action current)
    {
        current();
        if (!Monitor.TryEnter(gate)) return [];
        // A busy store postpones the pass. Do not retain its UI-facing lock
        // through a full historical scan or native witness/disk observations.
        Monitor.Exit(gate);
        {
            RequireNativeMediaStorageKey();
            var parents = new Dictionary<string, NativeMediaBackupParent>(StringComparer.Ordinal);
            var capacityExceeded = false;
            foreach (var peer in LoadPeers().Where(value => value.State == "paired"))
            foreach (var kind in new[] { "images", "video" })
            {
                if (capacityExceeded) throw DeviceFileControl.Error("media_backup_maintenance_source_capacity");
                current();
                try
                {
                    var scope = MediaPreferenceScope(peer.Id);
                    using var db = OpenNativeMediaDatabase(); db.Open();
                    var destinations = new Dictionary<string, NativeMediaDestination>(StringComparer.Ordinal);
                    try
                    {
                        var legacy = ReadLegacyNativeMediaDestination(db, null, scope, kind);
                        if (legacy is not null) destinations.TryAdd(legacy.Version, legacy);
                    }
                    catch (Exception) { current(); /* Historical admissions have independent native witnesses. */ }
                    using var exists = db.CreateCommand();
                    exists.CommandText = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='native_media_destination_admissions'";
                    if (exists.ExecuteScalar() is not null)
                    {
                        using var query = db.CreateCommand();
                        query.CommandText = "SELECT version FROM native_media_destination_admissions WHERE peer_id=$peer AND media_type=$kind ORDER BY version LIMIT 33";
                        query.Parameters.AddWithValue("$peer", peer.Id); query.Parameters.AddWithValue("$kind", kind);
                        var versions = new List<string>();
                        using (var rows = query.ExecuteReader()) while (rows.Read()) versions.Add(rows.GetString(0));
                        if (versions.Count > SelectionWitnessLimit) throw DeviceFileControl.Error("file_destination_admission_capacity");
                        foreach (var version in versions)
                        {
                            current();
                            try
                            {
                                var admission = ReadNativeDestinationAdmission(db, null, scope, kind, version, current);
                                if (admission is not null) destinations.TryAdd(version, admission.Destination);
                            }
                            catch (Exception) { current(); /* Hold this generation, retain other original sources. */ }
                        }
                    }
                    foreach (var destination in destinations.Values)
                    {
                        current();
                        try
                        {
                            var locations = ReadOriginalNativeMediaBackupLocations(peer.Id, kind, destination);
                            foreach (var parent in locations.Parents)
                            {
                                current();
                                if (parents.Count >= 4096 && !parents.ContainsKey(parent.Id))
                                { capacityExceeded = true; break; }
                                parents.TryAdd(parent.Id, parent);
                            }
                        }
                        catch (Exception) { current(); /* A damaged location registry is never reset or adopted. */ }
                        if (capacityExceeded) break;
                    }
                }
                catch (Exception) { current(); /* Unknown peer/generation is not deletion evidence. */ }
                if (capacityExceeded) break;
            }
            current();
            if (capacityExceeded) throw DeviceFileControl.Error("media_backup_maintenance_source_capacity");
            return parents.OrderBy(item => item.Key, StringComparer.Ordinal).Select(item => item.Value).ToArray();
        }
    }
}
