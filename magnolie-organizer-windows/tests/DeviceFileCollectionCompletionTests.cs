using System.Reflection;
using System.Runtime.ExceptionServices;
using System.Security.Cryptography;
using System.Text;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

// Real Windows directory/source handles and protected source choices. The
// completion marker is an explicitly controlled worker-END boundary here;
// these cases do not claim a phone transfer or installed-package acceptance.
internal static class DeviceFileCollectionCompletionTests
{
    private const BindingFlags Hidden = BindingFlags.Instance | BindingFlags.NonPublic;

    private sealed class Pass : IDisposable
    {
        private readonly object owner;
        private readonly Type type = typeof(TelefonConnection).GetNestedType("NativeCollectionMediaPass", BindingFlags.NonPublic)!;
        internal readonly (NativeMediaCollectionRoot Selection, DeviceFileNativeDirectory.CollectionMember Member)[] Originals;

        internal Pass(DeviceFileConnectionMetadataTests.Fixture fixture, string kind, Action? changed,
            Action? current = null, CancellationToken token = default)
        {
            var consent = fixture.Store.ReadNativeMediaSendConsent(fixture.Peer.Id);
            var roots = fixture.Store.NativeMediaCollectionRoots(fixture.Peer.Id).Where(root => root.MediaType == kind).ToArray();
            owner = type.GetConstructors(Hidden).Single().Invoke(new object?[] {
                fixture.Store, fixture.Peer.Id, kind, current ?? (() => { }), token, fixture.Connection, consent, roots, changed });
            Originals = ((IEnumerable<(NativeMediaCollectionRoot, DeviceFileNativeDirectory.CollectionMember)>)Invoke("Members")!).ToArray();
        }

        private object? Invoke(string method, params object?[] args)
        {
            try { return type.GetMethod(method, Hidden)!.Invoke(owner, args); }
            catch (TargetInvocationException error) when (error.InnerException is not null)
            { ExceptionDispatchInfo.Capture(error.InnerException).Throw(); throw; }
        }

        internal void CompleteOriginals()
        {
            foreach (var group in Originals.GroupBy(original => original.Selection))
                Invoke("NoteOriginalCompleted", group.Key, group.Select(original => original.Member).ToArray());
        }

        internal void Finish() => Invoke("Finish");
        public void Dispose() => ((IDisposable)owner).Dispose();
    }

    private static DeviceFileConnectionMetadataTests.Fixture Create(string kind)
    {
        if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException();
        var fixture = new DeviceFileConnectionMetadataTests.Fixture();
        try
        {
            var identity = fixture.Store.LoadOrCreateIdentity(); CryptographicOperations.ZeroMemory(identity.PrivateKey);
            File.WriteAllText(fixture.Paths.TelefonStorageKey, Convert.ToBase64String(ProtectedData.Protect(
                Enumerable.Repeat((byte)29, 32).ToArray(), Encoding.UTF8.GetBytes("magnolie-phone-storage-v1"), DataProtectionScope.CurrentUser)));
            var before = fixture.Store.ReadNativeMediaSendConsent(fixture.Peer.Id);
            fixture.Store.ChangeNativeMediaSendConsent(fixture.Peer.Id, before.Version, kind == "images", kind == "video");
            return fixture;
        }
        catch { fixture.Dispose(); throw; }
    }

    private static NativeMediaCollectionRoot AddRoot(DeviceFileConnectionMetadataTests.Fixture fixture, string kind, string name)
    {
        var path = Path.Combine(fixture.Paths.Root, name);
        Directory.CreateDirectory(Path.Combine(path, "Album"));
        Directory.CreateDirectory(Path.Combine(path, "EmptyAlbum"));
        File.WriteAllBytes(Path.Combine(path, "Album", kind == "video" ? "original.mp4" : "original.png"),
            kind == "video" ? DeviceFileOriginalImagesTests.OriginalMp4() : DeviceFileSourceSendTests.PaddedPng(length: 256));
        using var root = DeviceFileNativeDirectory.OpenExisting(path);
        return fixture.Store.AddNativeMediaCollectionRoot(fixture.Peer.Id, kind, root, () => { });
    }

    private static string OriginalPath(NativeMediaCollectionRoot root, string kind = "images")
        => Path.Combine(root.NativePath, "Album", kind == "video" ? "original.mp4" : "original.png");

    private static void NoTransfer(DeviceFileConnectionMetadataTests.Fixture fixture)
        => TestAssert.That(fixture.Stream.Length == 0 && fixture.Store.NativeMediaSourceHistory(fixture.Peer.Id).Count == 0 &&
            fixture.Store.NativeMediaReceiveHistory(fixture.Peer.Id).Count == 0,
            "A completion observation emitted wire data, created source work, or granted receiving.");

    internal static Task WindowsAutomaticAdditionsAsync()
    {
        foreach (var kind in new[] { "images", "video" })
        {
            using var fixture = Create(kind);
            var first = AddRoot(fixture, kind, "source-one");
            var second = AddRoot(fixture, kind, "source-two");
            var changes = 0;
            using (var pass = new Pass(fixture, kind, () => changes++))
            {
                pass.Finish();
                TestAssert.That(changes == 0, "Unchanged files or an existing empty album created follow-up work.");
                File.WriteAllBytes(Path.Combine(first.NativePath, "new.png"), DeviceFileSourceSendTests.PaddedPng(length: 256));
                Directory.CreateDirectory(Path.Combine(second.NativePath, "NewAlbum"));
                File.WriteAllBytes(Path.Combine(second.NativePath, "NewAlbum", "new.png"), DeviceFileSourceSendTests.PaddedPng(1, 256));
                pass.Finish(); pass.Finish();
                TestAssert.That(changes == 1, "Multiple added members/roots did not coalesce into exactly one completion hint.");
            }
            using (var next = new Pass(fixture, kind, () => changes++)) next.Finish();
            TestAssert.That(changes == 1, "The fresh unchanged inventory replayed a previous completion hint.");
            NoTransfer(fixture);
        }
        return Task.CompletedTask;
    }

    internal static Task WindowsIncompleteAdditionAsync()
    {
        using var fixture = Create("images");
        var selected = AddRoot(fixture, "images", "source");
        var changes = 0;
        using (var pass = new Pass(fixture, "images", () => changes++))
        using (var writing = new FileStream(Path.Combine(selected.NativePath, "still-writing.png"), FileMode.CreateNew, FileAccess.Write, FileShare.None))
        {
            // Zero bytes and an exclusive writer: an attempted source-open would
            // fail. Completion only records metadata and leaves this file alone.
            pass.Finish();
            TestAssert.That(changes == 1 && writing.Length == 0,
                "An unfinished new file interrupted completed originals or was opened as source material.");
            using var root = selected.OpenNative();
            var strict = root.InventoryCollection(() => { }, CancellationToken.None);
            TestAssert.That(strict.NeedsReview && strict.Members.Count == 1,
                "The next ordinary inventory accepted an empty unfinished camera file.");
            var bytes = DeviceFileSourceSendTests.PaddedPng(1, 256);
            writing.Write(bytes); writing.Flush(true);
            TestAssert.Throws<IOException>(() => root.InventoryCollection(() => { }, CancellationToken.None),
                "The next ordinary inventory opened an original while its writer still owned it.");
            pass.Finish();
            TestAssert.That(changes == 1, "Repeated incomplete-file observations were not coalesced.");
        }
        using (var root = selected.OpenNative())
        {
            var ready = root.InventoryCollection(() => { }, CancellationToken.None);
            TestAssert.That(!ready.NeedsReview && ready.Members.Count == 2,
                "Finished added original was not admitted by the unchanged strict inventory.");
        }
        NoTransfer(fixture);
        return Task.CompletedTask;
    }

    internal static Task WindowsCompletedEditAsync()
    {
        foreach (var completed in new[] { false, true })
        foreach (var resize in new[] { false, true })
        {
            using var fixture = Create("images");
            var selected = AddRoot(fixture, "images", "source");
            var file = OriginalPath(selected);
            var before = File.ReadAllBytes(file);
            var modified = File.GetLastWriteTimeUtc(file);
            var changes = 0;
            using var pass = new Pass(fixture, "images", () => changes++);
            var original = pass.Originals.Single().Member;
            if (completed) pass.CompleteOriginals(); // Controlled exact native-END boundary.
            var edited = DeviceFileSourceSendTests.PaddedPng(1, resize ? 300 : 256);
            File.WriteAllBytes(file, edited); File.SetLastWriteTimeUtc(file, modified);
            using (var root = selected.OpenNative())
            {
                var now = root.InventoryCollection(() => { }, CancellationToken.None).Members.Single();
                TestAssert.That(now.Identity == original.Identity && now.CreationFileTime == original.CreationFileTime &&
                    File.GetLastWriteTimeUtc(file) == modified && !SHA256.HashData(before).SequenceEqual(SHA256.HashData(edited)),
                    "Edit fixture replaced its original identity/creation/mtime or retained identical content.");
            }
            if (completed)
            {
                pass.Finish();
                TestAssert.That(changes == 1, "A later edit of the actually completed original was not retained for a fresh scan.");
            }
            else
            {
                TestAssert.Throws<InvalidDataException>(pass.Finish, "An uncompleted/skipped member inherited an END exemption.");
                TestAssert.That(changes == 0, "A failed original check emitted a completion hint.");
            }
            NoTransfer(fixture);
        }
        return Task.CompletedTask;
    }

    internal static Task WindowsOriginalGuardsAsync()
    {
        foreach (var fault in new[] { "lost", "replaced", "creation", "parent", "root", "consent", "context", "cancel" })
        {
            using var fixture = Create("images");
            var first = AddRoot(fixture, "images", "source-one");
            var second = AddRoot(fixture, "images", "source-two");
            var changes = 0; var allowed = true;
            using var stop = new CancellationTokenSource();
            void Current() { if (!allowed) throw DeviceFileControl.Error("test_original_owner_withdrawn"); }
            using var pass = new Pass(fixture, "images", () => changes++, Current, stop.Token);
            pass.CompleteOriginals();
            File.WriteAllBytes(Path.Combine(first.NativePath, "later.png"), DeviceFileSourceSendTests.PaddedPng(1, 256));
            var file = OriginalPath(second);
            switch (fault)
            {
                case "lost": File.Delete(file); break;
                case "replaced":
                    File.Move(file, file + ".previous");
                    File.WriteAllBytes(file, DeviceFileSourceSendTests.PaddedPng(1, 256));
                    break;
                case "creation": File.SetCreationTimeUtc(file, File.GetCreationTimeUtc(file).AddSeconds(-5)); break;
                case "parent":
                    var parent = Path.GetDirectoryName(file)!;
                    Directory.SetCreationTimeUtc(parent, Directory.GetCreationTimeUtc(parent).AddSeconds(-5));
                    break;
                case "root": Directory.SetCreationTimeUtc(second.NativePath, Directory.GetCreationTimeUtc(second.NativePath).AddSeconds(-5)); break;
                case "consent":
                    var send = fixture.Store.ReadNativeMediaSendConsent(fixture.Peer.Id);
                    fixture.Store.ChangeNativeMediaSendConsent(fixture.Peer.Id, send.Version, false, false);
                    break;
                case "context": allowed = false; break;
                case "cancel": stop.Cancel(); break;
            }
            var rejected = false;
            try { pass.Finish(); }
            catch (Exception error) when (error is InvalidDataException or IOException or OperationCanceledException) { rejected = true; }
            TestAssert.That(rejected && changes == 0,
                "New membership concealed an invalid original or emitted a hint before every root was checked: " + fault);
            NoTransfer(fixture);
        }
        return Task.CompletedTask;
    }

    internal static Task WindowsManualRemainsStrictAsync()
    {
        foreach (var edit in new[] { false, true })
        {
            using var fixture = Create("images");
            var selected = AddRoot(fixture, "images", "source");
            using var pass = new Pass(fixture, "images", null);
            pass.CompleteOriginals();
            File.WriteAllBytes(edit ? OriginalPath(selected) : Path.Combine(selected.NativePath, "later.png"),
                DeviceFileSourceSendTests.PaddedPng(1, 256));
            TestAssert.Throws<InvalidDataException>(pass.Finish, "A manual pass adopted changed membership/content.");
            NoTransfer(fixture);
        }
        return Task.CompletedTask;
    }
}
