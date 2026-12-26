using System.Reflection;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DeviceFileBackupMaintenanceIntegrationTests
{
    private const BindingFlags PrivateInstance = BindingFlags.Instance | BindingFlags.NonPublic;
    private const string Book = "{\"syncEpoch\":\"backup-maintenance392\",\"einstellungen\":{\"papierkorb\":{\"an\":true,\"tage\":0}}}";
    private static readonly NativeBackupIdleObservation Healthy = new(NativeMediaBackupPolicy.MinimumIdleMs,
        0, NativeMediaBackupPolicy.MinimumAvailableBytes);

    private static DeviceFileNativeDirectory Parent(DeviceFileReceiveJobTests.Fixture fixture, string name)
    {
        var path = Path.Combine(fixture.Native.Paths.Root, name); Directory.CreateDirectory(path);
        return DeviceFileNativeDirectory.OpenExistingForReceive(path);
    }

    private static void GateAvailable()
    {
        using var admission = NativeMediaWorkGate.Shared.TryMaintenance()
            ?? throw new InvalidOperationException("Coordinator left its native maintenance admission held.");
        admission.Require();
    }

    // Set up historical time only inside this unique synthetic fixture. The
    // actual catalog writer still validates, encrypts, flushes, CAS-commits and
    // reads back a new authenticated snapshot. Product clocks are untouched.
    private static void AgeFixtureCatalog(DeviceFileReceiveJobTests.Fixture fixture, long savedMs)
    {
        var type = typeof(TelefonStore).GetNestedType("MediaBackupCatalog", BindingFlags.NonPublic)
            ?? throw new InvalidOperationException("Actual backup catalog type unavailable.");
        var constructor = type.GetConstructor(PrivateInstance, null,
            [typeof(TelefonStore), typeof(NativeMediaBackupParent), typeof(Action), typeof(bool)], null)
            ?? throw new InvalidOperationException("Actual backup catalog constructor unavailable.");
        using var catalog = (IDisposable)constructor.Invoke([fixture.Native.Store,
            NativeMediaBackupParent.FromDestination(fixture.Destination), (Action)(() => { }), false]);
        var state = ((JsonObject)type.GetField("state", PrivateInstance)!.GetValue(catalog)!).DeepClone().AsObject();
        foreach (var version in state["versions"]!.AsArray().OfType<JsonObject>()) version["saved_ms"] = savedMs;
        type.GetMethod("Commit", PrivateInstance)!.Invoke(catalog, [state, false]);
    }

    internal static async Task WindowsOfflineHistoricalSourcesAsync()
    {
        using var fixture = await DeviceFileReceiveJobTests.Fixture.CreateAsync(sourceSend: false);
        var store = fixture.Native.Store; var peer = fixture.Native.Peer.Id;
        using var coordinator = new TelefonCoordinator(fixture.Native.Paths, (_, _) => Task.CompletedTask, dataStore: store, localOnly: true);
        var host = new PersonalActorNativeSaveHost(Path.Combine(fixture.Native.Paths.Root, "sources-book"), Book);
        coordinator.NativeProducerBook = host.Snapshot; coordinator.NativeSavedBook = host.Saved;
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator).GetField("online", PrivateInstance)!.GetValue(coordinator)!;
        online.Add(peer, fixture.Native.Connection);
        var receive = store.ReadNativeMediaReceiveConsent(peer); store.ChangeNativeMediaReceiveConsent(peer, receive.Version, true);
        DeviceFileConnectionRunsTests.Clear(fixture);

        using var firstParent = Parent(fixture, "former-backup-parent");
        using var secondParent = Parent(fixture, "selected-backup-parent");
        var first = store.ChangeNativeMediaBackupParent(peer, "images", null, firstParent, () => { });
        _ = store.ChangeNativeMediaBackupParent(peer, "images", first.Version, secondParent, () => { });
        using var video = Parent(fixture, "video-data-default");
        var videoDestination = store.SetNativeMediaDestination(peer, "video", null, video);
        using var historicalRoot = Parent(fixture, "historically-admitted-photo-root");
        var admitted = coordinator.AdmitNativeMediaDestination(peer, "images", coordinator.NativeDestinationAdmissionVersion(peer, "images"),
            current => { current(); return DeviceFileNativeDirectory.OpenExistingForReceive(historicalRoot.NativePath); })
            ?? throw new InvalidOperationException("Historical fixture admission was canceled.");
        using var historicalParent = Parent(fixture, "historical-generation-backup-parent");
        _ = store.ChangeNativeMediaBackupParentForAdmission(peer, "images", admitted.Admission.Destination.Version,
            null, historicalParent, () => { });
        // Move the current native selection away from that admission again.
        _ = coordinator.AdmitNativeMediaDestination(peer, "images", coordinator.NativeDestinationAdmissionVersion(peer, "images"),
            current => { current(); return fixture.Destination.OpenNative(); });

        online.Clear(); fixture.Native.Connection.Dispose();
        var book = NativeMediaBookPermit.Capture(host.Snapshot()!, host.Saved);
        var sources = store.NativeBackupMaintenanceSources(book.Require);
        var expected = new[]
        {
            NativeMediaBackupParent.FromDestination(fixture.Destination), NativeMediaBackupParent.Capture(firstParent),
            NativeMediaBackupParent.Capture(secondParent), NativeMediaBackupParent.FromDestination(videoDestination),
            NativeMediaBackupParent.Capture(historicalRoot), NativeMediaBackupParent.Capture(historicalParent)
        };
        TestAssert.That(sources.Count == expected.Length && expected.All(sources.Contains),
            "Offline maintenance lost the video default, a former backup parent or a noncurrent admitted destination's backup history.");
        TestAssert.That(sources.Select(value => value.Id).Distinct().Count() == sources.Count &&
            sources.All(value => !Directory.Exists(Path.Combine(value.NativePath, "Backup"))),
            "Read-only historical discovery duplicated sources or created backup folders.");
        TestAssert.That(store.NativeBackupMaintenanceSources(book.Require).SequenceEqual(sources),
            "Repeated offline discovery changed retained original source identities.");
    }

    internal static async Task WindowsCoordinatorColdBackupAsync()
    {
        using var fixture = await DeviceFileReceiveJobTests.Fixture.CreateAsync();
        var raw = Enumerable.Range(0, 512 * 1024).Select(index => (byte)(index % 11)).ToArray();
        await DeviceFileBackupCatalogTests.Seed(fixture, raw);
        _ = DeviceFileBackupCatalogTests.Save(fixture);
        AgeFixtureCatalog(fixture, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() - 31 * NativeMediaBackupPolicy.DayMs);
        var selected = fixture.Native.Store.NativeMediaBackupVersions(fixture.Destination, () => true).Single();
        var history = fixture.Native.Store.NativeMediaReceiveHistory(fixture.Native.Peer.Id).ToArray();
        var folder = Path.Combine(fixture.Root, "Backup");
        var rawPath = Directory.GetFiles(folder, "object-*.raw").Single();
        var originalPhoto = Directory.GetFiles(fixture.Root, "first.jpg", SearchOption.AllDirectories).Single();
        fixture.Native.Connection.Dispose();
        using var coordinator = new TelefonCoordinator(fixture.Native.Paths, (_, _) => Task.CompletedTask,
            dataStore: fixture.Native.Store, localOnly: true);
        TestAssert.Throws<InvalidDataException>(() => coordinator.RunNativeBackupMaintenanceOnce(() => Healthy),
            "Coordinator admitted maintenance without an actual saved book.");
        GateAvailable();
        var host = new PersonalActorNativeSaveHost(Path.Combine(fixture.Native.Paths.Root, "maintenance-book"), Book);
        coordinator.NativeProducerBook = host.Snapshot; coordinator.NativeSavedBook = () => null;
        TestAssert.Throws<InvalidDataException>(() => coordinator.RunNativeBackupMaintenanceOnce(() => Healthy),
            "Unconfirmed native save state admitted maintenance.");
        GateAvailable();
        coordinator.NativeSavedBook = host.Saved;
        TestAssert.That(coordinator.RunNativeBackupMaintenanceOnce(() => Healthy with { IdleMs = 0 }) ==
            new NativeBackupMaintenancePassResult(0, 0, 0, 0), "Active desktop admitted catalog maintenance.");
        var observations = 0;
        TestAssert.Throws<InvalidDataException>(() => coordinator.RunNativeBackupMaintenanceOnce(() => ++observations <= 2 ? Healthy : null),
            "Coordinator swallowed loss of idle evidence during the native source scan.");
        GateAvailable();
        TestAssert.That(File.ReadAllBytes(rawPath).SequenceEqual(raw), "Rejected coordinator runs changed cold raw backup bytes.");

        var completed = coordinator.RunNativeBackupMaintenanceOnce(() => Healthy);
        TestAssert.That(completed.Attempted == 1 && completed.Compressed == 1 && completed.Held == 0,
            "Saved, unlocked offline coordinator did not reach actual compression through its bounded maintenance pass.");
        GateAvailable();
        TestAssert.That(new FileInfo(rawPath).Length == 0 && Directory.GetFiles(folder, "object-*.br").Length == 1 &&
            File.ReadAllBytes(originalPhoto).SequenceEqual(raw), "Automatic compression changed a live original or failed to retire only the catalog raw representation.");
        var restored = fixture.Native.Store.RestoreNativeMediaBackupToDestination(fixture.Destination, selected, () => true);
        TestAssert.That(restored.State == "restored" && !restored.IsRemoteSavedReceipt &&
            File.ReadAllBytes(Path.Combine(fixture.Root, restored.Name)).SequenceEqual(raw) &&
            fixture.Native.Store.NativeMediaReceiveHistory(fixture.Native.Peer.Id).SequenceEqual(history) &&
            fixture.Native.Store.NativeMediaBackupVersions(fixture.Destination, () => true).Single() == selected,
            "Coordinator compression broke local restore bytes, renewed retention time or altered original phone/backup history.");
        var again = coordinator.RunNativeBackupMaintenanceOnce(() => Healthy);
        TestAssert.That(again.Attempted == 0 && again.Compressed == 0, "Completed compressed content was attempted again on the next timer pass.");
        GateAvailable();
    }
}
