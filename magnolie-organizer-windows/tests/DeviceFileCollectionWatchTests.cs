using System.Reflection;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DeviceFileCollectionWatchTests
{
    internal static Task FilterAsync()
    {
        foreach (var name in new string?[] { null, "", "image.png", @"camera\image.png", "camera/video.mp4", "Backup-copy/photo.png", ".magnolie.jpg" })
            TestAssert.That(NativeMediaCollectionWatch.IncludesName(name), "A regular/lost source name was suppressed: " + name);
        foreach (var name in new[] { "Backup", @"BACKUP\original.png", "camera/Backup/photo.png", @"camera\.magnolie-stage\file", ".MAGNOLIE-trash", @".magnolie-trash\sub\image.png" })
            TestAssert.That(!NativeMediaCollectionWatch.IncludesName(name), "Private media storage triggered a source hint: " + name);
        TestAssert.That(NativeMediaCollectionWatch.IncludesRename(@"Backup\image.png", "image.png") &&
            NativeMediaCollectionWatch.IncludesRename("image.png", @"Backup\image.png") &&
            !NativeMediaCollectionWatch.IncludesRename(@"Backup\a.png", @".magnolie-stage\b.png"),
            "Rename filtering ignored the old source name or exposed an entirely excluded rename.");
        TestAssert.That(NativeMediaCollectionWatch.TryCreate([], () => throw new Exception("Empty watch signalled.")) is null,
            "An empty selection became a source monitor.");
        if (!OperatingSystem.IsWindows())
            TestAssert.That(NativeMediaCollectionWatch.TryCreate([new("root", new string('a', 64), "images",
                @"C:\Synthetic", @"\\?\Volume{synthetic}\", new(1, 2, 3), 4)], () => throw new Exception("Unsupported watch signalled.")) is null,
                "A non-Windows host invented a Windows native watch.");
        return Task.CompletedTask;
    }

    internal static async Task WindowsChangesAsync()
    {
        RequireWindows();
        foreach (var operation in new[] { "create", "same_metadata_edit", "nested", "rename", "from_backup", "to_backup", "delete" })
        {
            using var f = new Fixture();
            var file = Path.Combine(f.Selected, "original.png");
            var bytes = DeviceFileSourceSendTests.PaddedPng(length: 128);
            File.WriteAllBytes(file, bytes);
            Directory.CreateDirectory(Path.Combine(f.Selected, "Backup"));
            var backup = Path.Combine(f.Selected, "Backup", "old.png");
            File.WriteAllBytes(backup, bytes);
            var before = Observe(f.Root, "original.png");
            var timestamp = File.GetLastWriteTimeUtc(file);
            var observed = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            using var watch = NativeMediaCollectionWatch.TryCreate([f.Root], () => observed.TrySetResult())
                ?? throw new InvalidOperationException("Native source watch did not register: " + operation);
            TestAssert.That(watch.Healthy && watch.IsCurrent(), "Fresh native source monitor was not current: " + operation);
            switch (operation)
            {
                case "create": File.WriteAllBytes(Path.Combine(f.Selected, "new.png"), bytes); break;
                case "same_metadata_edit":
                    var edited = DeviceFileSourceSendTests.PaddedPng(salt: 1, length: bytes.Length);
                    using (var stream = new FileStream(file, FileMode.Open, FileAccess.Write, FileShare.None))
                    { stream.Write(edited); stream.Flush(flushToDisk: true); }
                    File.SetLastWriteTimeUtc(file, timestamp);
                    var after = Observe(f.Root, "original.png");
                    TestAssert.That(before.Identity == after.Identity && before.Size == after.Size &&
                        File.GetLastWriteTimeUtc(file) == timestamp && !File.ReadAllBytes(file).SequenceEqual(bytes),
                        "Same-metadata edit fixture replaced identity, size or timestamp instead of changing contents.");
                    break;
                case "nested":
                    var nested = Directory.CreateDirectory(Path.Combine(f.Selected, "new-folder", "camera")).FullName;
                    File.WriteAllBytes(Path.Combine(nested, "image.png"), bytes);
                    break;
                case "rename": File.Move(file, Path.Combine(f.Selected, "renamed.png")); break;
                case "from_backup": File.Move(backup, Path.Combine(f.Selected, "restored.png")); break;
                case "to_backup": File.Move(file, Path.Combine(f.Selected, "Backup", "archived.png")); break;
                case "delete": File.Delete(file); break;
            }
            await observed.Task.WaitAsync(TimeSpan.FromSeconds(5));
            TestAssert.That(watch.IsCurrent(), "Content event invalidated the selected root generation: " + operation);
        }
    }

    internal static async Task WindowsExclusionsAndDisposeAsync()
    {
        RequireWindows();
        using var f = new Fixture();
        var backup = Directory.CreateDirectory(Path.Combine(f.Selected, "Backup")).FullName;
        var staging = Directory.CreateDirectory(Path.Combine(f.Selected, ".magnolie-stage")).FullName;
        var calls = 0;
        var watch = NativeMediaCollectionWatch.TryCreate([f.Root], () => Interlocked.Increment(ref calls))
            ?? throw new InvalidOperationException("Native exclusion watch did not register.");
        try
        {
            File.WriteAllText(Path.Combine(f.Outside, "other.png"), "not selected");
            File.WriteAllText(Path.Combine(backup, "saved.raw"), "backup");
            File.WriteAllText(Path.Combine(staging, "pending.raw"), "staged");
            File.Move(Path.Combine(backup, "saved.raw"), Path.Combine(staging, "moved.raw"));
            await Task.Delay(350);
            TestAssert.That(Volatile.Read(ref calls) == 0, "An unselected/private subtree triggered automatic source work.");
            watch.Dispose();
            TestAssert.That(!watch.Healthy && !watch.IsCurrent(), "Disposed watch retained current source authority.");
            File.WriteAllText(Path.Combine(f.Selected, "after-stop.png"), "after stop");
            // Model a callback already dispatched by FileSystemWatcher before
            // unsubscribe. This invokes the real event entry, not a copied filter.
            Invoke(watch, "OnChanged", new FileSystemEventArgs(WatcherChangeTypes.Created, f.Selected, "late.png"));
            Invoke(watch, "OnRenamed", new RenamedEventArgs(WatcherChangeTypes.Renamed, f.Selected, "new.png", "old.png"));
            await Task.Delay(100);
            TestAssert.That(Volatile.Read(ref calls) == 0, "A late callback after disposal created automatic work.");
        }
        finally { watch.Dispose(); }
    }

    internal static async Task WindowsRootAndOverflowAsync()
    {
        RequireWindows();
        using var f = new Fixture();
        var calls = 0;
        using var watch = NativeMediaCollectionWatch.TryCreate([f.Root], () => Interlocked.Increment(ref calls))
            ?? throw new InvalidOperationException("Native root watch did not register.");
        var error = new ErrorEventArgs(new InternalBufferOverflowException("controlled watch overflow"));
        Invoke(watch, "OnError", error);
        Invoke(watch, "OnError", error);
        TestAssert.That(!watch.Healthy && watch.IsCurrent() && calls == 1,
            "Overflow became multiple fabricated file hints or changed native root identity.");

        // A watch must not pin the source forever. A replacement path can be
        // observed by the OS, but never inherit the selected native identity.
        Directory.Move(f.Selected, f.Selected + "-old");
        Directory.CreateDirectory(f.Selected);
        TestAssert.That(!watch.IsCurrent(), "Replacement source folder inherited a previous watch generation.");
        using var replaced = NativeMediaCollectionWatch.TryCreate([f.Root], () => { });
        TestAssert.That(replaced is null, "A stale selected root registered on its replacement path.");
        using var missingGeneration = NativeMediaCollectionWatch.TryCreate([f.Root with { CreationFileTime = null }], () => { });
        TestAssert.That(missingGeneration is null, "A root without native generation registered a watch.");
        watch.Dispose();
        var stopped = Volatile.Read(ref calls);
        Invoke(watch, "OnError", error);
        TestAssert.That(calls == stopped, "Stopped watch emitted a late overflow hint.");
        using var incomplete = new Fixture();
        var partialCalls = 0;
        using var partial = NativeMediaCollectionWatch.TryCreate([incomplete.Root,
            incomplete.Root with { NativePath = Path.Combine(incomplete.Outside, "missing") }],
            () => Interlocked.Increment(ref partialCalls));
        TestAssert.That(partial is null && !Directory.Exists(Path.Combine(incomplete.Outside, "missing")),
            "Partial watch failure created a source directory or claimed complete monitoring.");
        File.WriteAllText(Path.Combine(incomplete.Selected, "after-failed-registration.png"), "not monitored");
        await Task.Delay(150);
        TestAssert.That(partialCalls == 0, "Partial registration failure leaked a source watcher.");

        using var generation = new Fixture();
        using var generationWatch = NativeMediaCollectionWatch.TryCreate([generation.Root], () => { })
            ?? throw new InvalidOperationException("Generation watch did not register.");
        Directory.SetCreationTimeUtc(generation.Selected,
            DateTime.FromFileTimeUtc((long)generation.Root.CreationFileTime!.Value).AddSeconds(-5));
        TestAssert.That(!generationWatch.IsCurrent(), "Same root identity with a changed creation witness inherited its watch.");
    }

    private static void Invoke(NativeMediaCollectionWatch watch, string method, EventArgs argument) =>
        typeof(NativeMediaCollectionWatch).GetMethod(method, BindingFlags.Instance | BindingFlags.NonPublic)!
            .Invoke(watch, [watch, argument]);

    private static DeviceFileNativeDirectory.CollectionMember Observe(NativeMediaCollectionRoot selection, string name)
    {
        using var native = selection.OpenNative();
        return native.InventoryCollection(() => { }, CancellationToken.None).Members.Single(member => member.Name == name);
    }

    private static void RequireWindows()
    { if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("Native Windows watch proof required."); }

    private sealed class Fixture : IDisposable
    {
        private readonly string path = Path.Combine(Path.GetTempPath(), "magnolie-watch-937-" + Guid.NewGuid().ToString("N"));
        internal string Selected { get; }
        internal string Outside { get; }
        internal NativeMediaCollectionRoot Root { get; }
        internal Fixture()
        {
            Selected = Directory.CreateDirectory(Path.Combine(path, "selected")).FullName;
            Outside = Directory.CreateDirectory(Path.Combine(path, "outside")).FullName;
            using var native = DeviceFileNativeDirectory.OpenExisting(Selected);
            Root = new(Guid.NewGuid().ToString("N"), new string('a', 64), "images", native.NativePath,
                native.VolumePath, native.CurrentCollectionSourceIdentity(), native.CurrentCollectionCreationFileTime());
        }
        public void Dispose() => Directory.Delete(path, true);
    }
}
