namespace MagnolieOrganizer.Windows;

// Refs #937. A lossy native change hint for an already selected source root.
// No event path is opened, read, persisted or treated as a completed original.
// The automatic owner must still check its exact reader/intent/SEND generation
// and run the existing native inventory before any content operation.
internal sealed class NativeMediaCollectionWatch : IDisposable
{
    private readonly NativeMediaCollectionRoot[] roots;
    private readonly Action changed;
    private readonly List<FileSystemWatcher> watchers = [];
    private int closed;
    private int unhealthy;

    private NativeMediaCollectionWatch(NativeMediaCollectionRoot[] roots, Action changed)
    { this.roots = roots; this.changed = changed; }

    internal bool Healthy => Volatile.Read(ref closed) == 0 && Volatile.Read(ref unhealthy) == 0;

    internal static NativeMediaCollectionWatch? TryCreate(IReadOnlyList<NativeMediaCollectionRoot> roots, Action changed)
    {
        ArgumentNullException.ThrowIfNull(roots);
        ArgumentNullException.ThrowIfNull(changed);
        if (!OperatingSystem.IsWindows() || roots.Count is < 1 or > 64) return null;
        var result = new NativeMediaCollectionWatch(roots.ToArray(), changed);
        try
        {
            // Retain each original native handle until its registration finishes.
            // This closes the pathname/identity race during FileSystemWatcher's
            // own open. Afterwards only the watcher's DELETE-sharing handles
            // remain: selecting automatic mode must not lock folder renames.
            foreach (var selection in result.roots.DistinctBy(root => root.NativePath, StringComparer.OrdinalIgnoreCase))
            {
                using var original = selection.OpenNative();
                var watcher = new FileSystemWatcher(original.NativePath)
                {
                    IncludeSubdirectories = true,
                    NotifyFilter = NotifyFilters.FileName | NotifyFilters.DirectoryName |
                        NotifyFilters.LastWrite | NotifyFilters.Size | NotifyFilters.CreationTime
                };
                result.watchers.Add(watcher);
                watcher.Created += result.OnChanged;
                watcher.Changed += result.OnChanged;
                watcher.Deleted += result.OnChanged;
                watcher.Renamed += result.OnRenamed;
                watcher.Error += result.OnError;
                watcher.EnableRaisingEvents = true;
                if (original.CurrentCollectionSourceIdentity() != selection.Identity ||
                    original.CurrentCollectionCreationFileTime() != selection.CreationFileTime)
                    throw DeviceFileControl.Error("media_collection_watch_original_root_required");
            }
            if (!result.Healthy || !result.IsCurrent()) { result.Dispose(); return null; }
            return result;
        }
        catch (Exception error) when (error is InvalidDataException or IOException or UnauthorizedAccessException or ArgumentException or
            InvalidOperationException or NotSupportedException or System.Security.SecurityException)
        {
            result.Dispose();
            return null; // Existing interval fallback remains the owner's policy.
        }
    }

    // Called by the owner when consuming a hint. The native source identity,
    // creation witness and canonical volume path are checked again by OpenNative.
    // Watch health is separate: an overflow may request one fresh native scan.
    internal bool IsCurrent()
    {
        if (Volatile.Read(ref closed) != 0) return false;
        try
        {
            foreach (var selection in roots)
            {
                using var original = selection.OpenNative();
            }
            return Volatile.Read(ref closed) == 0;
        }
        catch (Exception error) when (error is InvalidDataException or IOException or UnauthorizedAccessException or ArgumentException or
            InvalidOperationException or NotSupportedException or System.Security.SecurityException)
        { return false; }
    }

    // Pure deny-only classifier. Names come from the OS notification and never
    // become source selectors. Unknown/lost names conservatively request a scan.
    internal static bool IncludesName(string? name) => string.IsNullOrEmpty(name) ||
        !name.Split(['\\', '/'], StringSplitOptions.RemoveEmptyEntries).Any(component =>
            component.Equals("Backup", StringComparison.OrdinalIgnoreCase) ||
            component.StartsWith(".magnolie-", StringComparison.OrdinalIgnoreCase));

    internal static bool IncludesRename(string? oldName, string? newName) => IncludesName(oldName) || IncludesName(newName);

    private void OnChanged(object sender, FileSystemEventArgs change)
    {
        if (IncludesName(change.Name)) Signal();
    }

    private void OnRenamed(object sender, RenamedEventArgs change)
    {
        // Moving an original into excluded storage changes source membership;
        // moving it out makes it eligible for the next native inventory.
        if (IncludesRename(change.OldName, change.Name)) Signal();
    }

    private void OnError(object sender, ErrorEventArgs error)
    {
        // Overflow/lost monitoring is not an invented file event or a receipt.
        // Mark the monitor degraded and request one native reconsideration.
        if (Interlocked.Exchange(ref unhealthy, 1) == 0) Signal();
    }

    private void Signal()
    {
        if (Volatile.Read(ref closed) != 0) return;
        // Never hold a monitor lock while calling the coordinator. Stop/dispose
        // can race an already entered callback, so the owner rechecks this exact
        // watch/choice generation when queuing and consuming pending work.
        try { changed(); }
        catch (Exception) { Interlocked.Exchange(ref unhealthy, 1); }
    }

    public void Dispose()
    {
        if (Interlocked.Exchange(ref closed, 1) != 0) return;
        foreach (var watcher in watchers)
        {
            watcher.Created -= OnChanged;
            watcher.Changed -= OnChanged;
            watcher.Deleted -= OnChanged;
            watcher.Renamed -= OnRenamed;
            watcher.Error -= OnError;
            watcher.Dispose();
        }
        watchers.Clear();
    }
}
