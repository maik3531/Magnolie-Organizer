using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DeviceFileReplacementTests
{
    private static readonly byte[][] Original = ["original first"u8.ToArray(), "original second"u8.ToArray()];

    private static async Task Send(DeviceFileReceiveJobTests.Fixture f, byte[][] data)
    {
        for (var index = 0; index < data.Length; index++)
        {
            var request = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileChunkEnvelope.RequestKind, index);
            await f.Native.Connection.HandlePlainAsync(DeviceFileConnectionReceiveTests.Chunk(request, data[index]));
        }
    }

    internal static async Task WindowsEqualSizePhotoRescanAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync();
        var connection = f.Native.Connection;
        var store = f.Native.Store;
        var peer = f.Native.Peer.Id;
        var host = new PersonalActorNativeSaveHost(Path.Combine(f.Native.Paths.Root, "native-book"),
            """{"syncEpoch":"equal-size-photo","einstellungen":{"papierkorb":{"an":true,"tage":0}}}""");
        var permit = NativeMediaBookPermit.Capture(host.Snapshot()!, host.Saved);
        TestAssert.That(permit.TrashEnabled && permit.RetentionDays == 0 && permit.ReplacementConsent is not null,
            "The saved book did not enable recoverable replacement.");
        const string header = "424d3e000000000000003600000028000000020000000100000001001800000000000800000000000000000000000000000000000000";
        static byte[] Photo(string red) => Convert.FromHexString(header + "0000" + red + "1122330000");
        var original = Photo("ff");
        var changed = Photo("28");
        var local = Photo("40");
        var target = Path.Combine(f.Root, "photo.bmp");
        var control = Path.Combine(f.Root, "second.bmp");
        var stamp = DateTimeOffset.FromUnixTimeSeconds(1700000000).UtcDateTime;
        var jobs = new List<string>();
        string? receipt = null;
        // The two-entry phone fixture supplies an explicit insertion witness. Neither file
        // carries a modification time on the wire. The local edit restores the exact timestamp.
        async Task Pass(byte[] first, byte[] second, string action, string otherAction, bool receive)
        {
            var manifest = f.Manifest(("photo.bmp", first), ("second.bmp", second));
            var run = await DeviceFileConnectionReceiveTests.Ready(f, manifest);
            if (action == "replace_managed_desktop")
            {
                var held = connection.PlanNativeMediaRun(run);
                TestAssert.That(held.Members.All(m => m.Action == "unsupported_desktop_replace" && !m.GrantsWriteAuthority) &&
                    !held.ProvesDeletion && File.ReadAllBytes(target).SequenceEqual(original) &&
                    store.NativeMediaTrashHistory(peer).Count == 0, "Equal-size change bypassed replacement consent.");
            }
            permit.Require();
            var operation = connection.ReconcileNativeMediaBatchAsync(run, replacementConsent: permit.ReplacementConsent);
            if (receive)
            {
                _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileAcceptanceEnvelope.Kind);
                await Send(f, [first, second]);
                _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileSavedEnvelope.Kind);
            }
            await DeviceFileReconcileTests.Finish(f, run, 0);
            var result = await operation;
            var members = result.Plan.Members;
            TestAssert.That(!result.Plan.ProvesDeletion && members.All(m => !m.GrantsWriteAuthority) &&
                members.Select(m => m.Action).SequenceEqual(new[] { action, otherAction }) &&
                result.NeedsReview == (action == "conflict_edit_edit"), "Wrong equal-size edit decision: " + action);
            if (jobs.Count != 0)
            {
                TestAssert.That(members.All(m => m.BaselineJob == jobs[^1] && m.BaselineReceipt is not null),
                    "Equal-size rescan did not use the received version.");
                if (receive) receipt = members[0].BaselineReceipt;
                else TestAssert.That(receipt != members[0].BaselineReceipt, "Original receipt reused after replacement.");
            }
            if (receive)
            {
                var id = result.ReceivedJobId ?? throw new InvalidOperationException("No received job.");
                TestAssert.That(!jobs.Contains(id), "Duplicate received job.");
                jobs.Add(id);
            }
            else
            {
                var frames = DeviceFileConnectionTransportTests.OpenFrames(f.Native.Stream.ToArray());
                TestAssert.That(result.ReceivedJobId is null &&
                    frames.All(frame => frame["kind"]!.GetValue<string>() == DeviceFileSources.RequestKind),
                    "A scan without transfers created a job or sent an acceptance, request for bytes or Saved.");
            }
            TestAssert.That(store.NativeMediaReceiveHistory(peer).Count == jobs.Count, "Changed receive history.");
            DeviceFileConnectionRunsTests.Clear(f);
            var ending = connection.EndNativeMediaAlbumAsync(run);
            var request = DeviceFileConnectionRunsTests.Request(f);
            await connection.HandlePlainAsync(DeviceFileConnectionRunsTests.Reply(request, run.Lease.RunId, "canceled_held"));
            await ending;
            permit.Require();
        }

        await Pass(original, changed, "copy_phone_new", "copy_phone_new", true);
        var firstJob = store.NativeMediaReceiveHistory(peer).Single();
        TestAssert.That(File.ReadAllBytes(target).SequenceEqual(original), "Initial image missing.");
        await Pass(changed, original, "replace_managed_desktop", "replace_managed_desktop", true);
        var trash = store.NativeMediaTrashHistory(peer);
        TestAssert.That(trash.Count == 2 && trash.All(t => t.State == "trashed") &&
            trash.Any(t => File.ReadAllBytes(Path.Combine(f.Root, ".magnolie-trash-" + t.Operation)).SequenceEqual(original)) &&
            trash.Any(t => File.ReadAllBytes(Path.Combine(f.Root, ".magnolie-trash-" + t.Operation)).SequenceEqual(changed)) &&
            File.ReadAllBytes(target).SequenceEqual(changed) && File.ReadAllBytes(control).SequenceEqual(original),
            "Equal-size replacement lost a version.");
        File.SetLastWriteTimeUtc(target, stamp);
        await Pass(changed, original, "unchanged", "unchanged", false);
        TestAssert.That(File.GetLastWriteTimeUtc(target) == stamp && File.ReadAllBytes(target).SequenceEqual(changed),
            "An unchanged rescan rewrote the photo.");
        using (var stream = new FileStream(target, FileMode.Open, FileAccess.Write)) stream.Write(local);
        File.SetLastWriteTimeUtc(target, stamp);
        await Pass(changed, original, "keep_local_edit", "unchanged", false);
        await Pass(original, original, "conflict_edit_edit", "unchanged", false);
        TestAssert.That(File.GetLastWriteTimeUtc(target) == stamp && File.ReadAllBytes(target).SequenceEqual(local) &&
            File.ReadAllBytes(control).SequenceEqual(original) && store.NativeMediaReceiveHistory(peer).Contains(firstJob) &&
            store.NativeMediaTrashHistory(peer).Count == 2 && store.NativeMediaReceiveBudget(peer) == (2, 0, 0L),
            "Independent same-size edit, baseline or archive lost.");
    }

    internal static async Task WindowsReplacementChainAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); await DeviceFileReconcileTests.Establish(f);
        var originalJob = f.Native.Store.NativeMediaReceiveHistory(f.Native.Peer.Id).Single(); var before = Original;
        for (var generation = 1; generation <= 2; generation++)
        {
            var next = new[] { System.Text.Encoding.UTF8.GetBytes("phone first generation " + generation), System.Text.Encoding.UTF8.GetBytes("phone second generation " + generation) };
            var manifest = f.Manifest(("first.jpg", next[0]), ("second.jpg", next[1]));
            var run = await DeviceFileConnectionReceiveTests.Ready(f, manifest);
            var operation = f.Native.Connection.ReconcileNativeMediaBatchAsync(run, replacementConsent: new(() => true));
            _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileAcceptanceEnvelope.Kind);
            TestAssert.That(File.ReadAllBytes(Path.Combine(f.Root, "first.jpg")).SequenceEqual(before[0]) &&
                f.Native.Store.NativeMediaTrashHistory(f.Native.Peer.Id).Count == (generation - 1) * 2, "Replacement moved originals before the new data was received.");
            await Send(f, next);
            _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileSavedEnvelope.Kind);
            var heldArchive = f.Native.Store.NativeMediaTrashHistory(f.Native.Peer.Id).First(entry => entry.State == "trashed" &&
                entry.JobId == run.Replacements!.Records[0]!["job_id"]!.GetValue<string>());
            TestAssert.Throws<IOException>(() => { using var edit = File.OpenWrite(Path.Combine(f.Root, ".magnolie-trash-" + heldArchive.Operation)); },
                "Recovery copy was writable while publication/Saved/END was still owned.");
            TestAssert.Throws<IOException>(() => f.Native.Store.RestoreNativeMediaTrash(f.Native.Peer.Id, heldArchive, () => true),
                "A competing restore consumed the recovery copy while new publication was owned.");
            await DeviceFileReconcileTests.Finish(f, run, 0); var result = await operation;
            var trash = f.Native.Store.NativeMediaTrashHistory(f.Native.Peer.Id);
            TestAssert.That(result.Plan.Members.All(member => member.Action == "replace_managed_desktop") && !result.NeedsReview && result.ReceivedJobId is not null &&
                File.ReadAllBytes(Path.Combine(f.Root, "first.jpg")).SequenceEqual(next[0]) && trash.Count == generation * 2 && trash.All(entry => entry.State == "trashed") &&
                trash.Any(entry => File.ReadAllBytes(Path.Combine(f.Root, ".magnolie-trash-" + entry.Operation)).SequenceEqual(before[0])) &&
                f.Native.Store.NativeMediaReceiveHistory(f.Native.Peer.Id).Contains(originalJob), "Native replacement lost original bytes or original Saved/END lineage.");
            DeviceFileConnectionRunsTests.Clear(f); var end = f.Native.Connection.EndNativeMediaAlbumAsync(run); var request = DeviceFileConnectionRunsTests.Request(f);
            await f.Native.Connection.HandlePlainAsync(DeviceFileConnectionRunsTests.Reply(request, run.Lease.RunId, "canceled_held")); await end;
            var repeated = await DeviceFileConnectionReceiveTests.Ready(f, f.Manifest(("first.jpg", next[0]), ("second.jpg", next[1])));
            var plan = f.Native.Connection.PlanNativeMediaRun(repeated);
            TestAssert.That(plan.Members.All(member => member.Action == "unchanged" && member.BaselineJob == result.ReceivedJobId), "Repeat did not select the latest protected replacement baseline.");
            var skip = f.Native.Connection.ReconcileNativeMediaBatchAsync(repeated); await DeviceFileReconcileTests.Finish(f, repeated, 0); await skip;
            DeviceFileConnectionRunsTests.Clear(f); end = f.Native.Connection.EndNativeMediaAlbumAsync(repeated); request = DeviceFileConnectionRunsTests.Request(f);
            await f.Native.Connection.HandlePlainAsync(DeviceFileConnectionRunsTests.Reply(request, repeated.Lease.RunId, "canceled_held")); await end;
            before = next;
        }
        TestAssert.That(f.Native.Store.NativeMediaReceiveBudget(f.Native.Peer.Id) == (3, 0, 0L), "Replacement widened or failed to retire actual receive budget.");
    }

    internal static async Task WindowsReplacementWithdrawalAndEditAsync()
    {
        using (var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync())
        {
            await DeviceFileReconcileTests.Establish(f);
            var store = f.Native.Store;
            var peer = f.Native.Peer.Id;
            var first = Path.Combine(f.Root, "first.jpg");
            var second = Path.Combine(f.Root, "second.jpg");
            var next = new[] { "new first"u8.ToArray(), "new second"u8.ToArray() };
            var run = await DeviceFileConnectionReceiveTests.Ready(f, f.Manifest(("first.jpg", next[0]), ("second.jpg", next[1])));
            bool refused = false;
            // The original has already been archived. Require fresh consent after
            // the first publication intent is durable, not just before archiving.
            var operation = f.Native.Connection.ReconcileNativeMediaBatchAsync(run, replacementConsent: new(() =>
            {
                if (!Directory.EnumerateFiles(f.Root, ".magnolie-trash-*").Any()) return true;
                if (File.Exists(first) || store.NativeMediaReceiveHistory(peer).Any(row => row.Phase == "publishing"))
                    refused = true;
                return !refused;
            }));
            _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileAcceptanceEnvelope.Kind);
            await Send(f, next);
            try { await operation.WaitAsync(TimeSpan.FromSeconds(10)); throw new InvalidOperationException("Replacement did not stop."); }
            catch (InvalidDataException error) when (error.Message == "file_receive_replacement_consent_changed") { }
            var trash = store.NativeMediaTrashHistory(peer).Single();
            TestAssert.That(refused && File.ReadAllBytes(Path.Combine(f.Root, ".magnolie-trash-" + trash.Operation)).SequenceEqual(Original[0]) &&
                File.ReadAllBytes(second).SequenceEqual(Original[1]) && store.NativeMediaReceiveBudget(peer).ActiveJobs == 1 &&
                DeviceFileConnectionTransportTests.OpenFrames(f.Native.Stream.ToArray()).All(frame => frame["kind"]!.GetValue<string>() != DeviceFileSavedEnvelope.Kind),
                "Uncertain replacement lost old bytes, retired the job or sent Saved.");
            TestAssert.That(!File.Exists(first) && store.NativeMediaReceiveHistory(peer).Count(row => row.Phase == "publishing") == 1,
                "Replacement published beyond the last valid consent.");
        }

        foreach (var replace in new[] { false, true })
        {
            using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync();
            if (replace) await DeviceFileReconcileTests.Establish(f);
            var store = f.Native.Store; var peer = f.Native.Peer.Id;
            var before = store.NativeMediaReceiveHistory(peer);
            var first = "new first"u8.ToArray(); var last = "new second"u8.ToArray();
            var manifest = f.Manifest(("first.jpg", first), ("second.jpg", last));
            var run = await DeviceFileConnectionReceiveTests.Ready(f, manifest);
            var operation = f.Native.Connection.ReconcileNativeMediaBatchAsync(run, replacementConsent: new(() => true));
            _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileAcceptanceEnvelope.Kind);
            TestAssert.That((run.Replacements is not null) == replace, "Unexpected incoming replacement plan.");
            last[^1] ^= 1; // Chunk computes a valid response digest for incorrect same-length bytes.
            await Send(f, [first, last]);
            try { await operation.WaitAsync(TimeSpan.FromSeconds(10)); throw new InvalidOperationException("Bad batch accepted."); }
            catch (InvalidDataException error) when (error.Message == "file_destination_stage_hash_changed") { }

            var history = store.NativeMediaReceiveHistory(peer);
            TestAssert.That(history.Count == before.Count + 1 && before.All(row => history.Contains(row)) &&
                history.Except(before).Single().Phase == "receiving" && store.NativeMediaTrashHistory(peer).Count == 0 &&
                !Directory.EnumerateFileSystemEntries(f.Root, ".magnolie-trash-*").Any() &&
                DeviceFileConnectionTransportTests.OpenFrames(f.Native.Stream.ToArray()).All(frame =>
                    frame["kind"]!.GetValue<string>() != DeviceFileSavedEnvelope.Kind), "Bad batch advanced history, archived or sent Saved.");
            var paths = new[] { Path.Combine(f.Root, "first.jpg"), Path.Combine(f.Root, "second.jpg") };
            for (var i = 0; i < paths.Length; i++)
                TestAssert.That(replace ? File.ReadAllBytes(paths[i]).SequenceEqual(Original[i]) : !File.Exists(paths[i]),
                    "Bad final member changed a destination: " + paths[i]);
        }

        foreach (var mutation in new[] { "permit", "edit" })
        {
            using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); await DeviceFileReconcileTests.Establish(f);
            var next = new[] { "new first"u8.ToArray(), "new second"u8.ToArray() }; var allowed = true;
            var run = await DeviceFileConnectionReceiveTests.Ready(f, f.Manifest(("first.jpg", next[0]), ("second.jpg", next[1])));
            var operation = f.Native.Connection.ReconcileNativeMediaBatchAsync(run, replacementConsent: new(() => allowed));
            _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileAcceptanceEnvelope.Kind);
            if (mutation == "permit") allowed = false;
            else { using var edit = File.OpenWrite(Path.Combine(f.Root, "first.jpg")); edit.WriteByte(42); }
            var expected = File.ReadAllBytes(Path.Combine(f.Root, "first.jpg"));
            await Send(f, next);
            await DeviceFileConnectionSourcesTests.FailsAsync<InvalidDataException>(operation, "Native replacement ignored current consent/local edits: " + mutation);
            TestAssert.That(File.ReadAllBytes(Path.Combine(f.Root, "first.jpg")).SequenceEqual(expected) &&
                File.ReadAllBytes(Path.Combine(f.Root, "second.jpg")).SequenceEqual(Original[1]) && f.Native.Store.NativeMediaTrashHistory(f.Native.Peer.Id).Count == 0 &&
                DeviceFileConnectionTransportTests.OpenFrames(f.Native.Stream.ToArray()).All(frame => frame["kind"]!.GetValue<string>() != DeviceFileSavedEnvelope.Kind),
                "Failed replacement changed originals or manufactured Saved: " + mutation);
        }
    }

    internal static async Task WindowsReplacementOccupiedPublicationAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); await DeviceFileReconcileTests.Establish(f);
        var next = new[] { "new first"u8.ToArray(), "new second"u8.ToArray() }; var path = Path.Combine(f.Root, "first.jpg");
        var run = await DeviceFileConnectionReceiveTests.Ready(f, f.Manifest(("first.jpg", next[0]), ("second.jpg", next[1])));
        var operation = f.Native.Connection.ReconcileNativeMediaBatchAsync(run, replacementConsent: new(() =>
        {
            if (!File.Exists(path) && Directory.EnumerateFiles(f.Root, ".magnolie-trash-*").Any()) File.WriteAllText(path, "concurrent new user file");
            return true;
        }));
        _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileAcceptanceEnvelope.Kind); await Send(f, next);
        await DeviceFileConnectionSourcesTests.FailsAsync<IOException>(operation, "Replacement publication overwrote a newly occupied target.");
        var trash = f.Native.Store.NativeMediaTrashHistory(f.Native.Peer.Id).Single();
        TestAssert.That(File.ReadAllText(path) == "concurrent new user file" &&
            File.ReadAllBytes(Path.Combine(f.Root, ".magnolie-trash-" + trash.Operation)).SequenceEqual(Original[0]) &&
            File.ReadAllBytes(Path.Combine(f.Root, "second.jpg")).SequenceEqual(Original[1]) &&
            f.Native.Store.NativeMediaReceiveBudget(f.Native.Peer.Id).ActiveJobs == 1 &&
            DeviceFileConnectionTransportTests.OpenFrames(f.Native.Stream.ToArray()).All(frame => frame["kind"]!.GetValue<string>() != DeviceFileSavedEnvelope.Kind),
            "Uncertain replacement lost old/new user bytes, retired budget or fabricated Saved.");
    }

    internal static async Task WindowsReplacementAdmissionGuardsAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); await DeviceFileReconcileTests.Establish(f);
        var manifest = f.Manifest(("first.jpg", "changed first"u8.ToArray()), ("second.jpg", "changed second"u8.ToArray()));
        var run = await DeviceFileConnectionReceiveTests.Ready(f, manifest); var allowed = true;
        var consent = new NativeMediaReplacementConsent(() => allowed);
        var plan = f.Native.Connection.PlanNativeMediaRun(run, consent);
        var replacement = f.Native.Store.CreateNativeMediaReplacements(manifest, run.Pages, plan, consent);
        using var job = f.Native.Store.BeginNativeMediaReceiveJob(f.Native.Peer.Id, "images", manifest, f.Current,
            new(run.Pages[0].SourceEpoch, null), replacement);
        TestAssert.Throws<InvalidDataException>(() => job.PrepareNativeAcceptance(Guid.NewGuid().ToString("D")), "Replacement accepted before binding actual native media identity.");
        job.BindNativeMediaContext(run.CatalogId, run.AlbumId, run.Pages); _ = job.PrepareNativeAcceptance(Guid.NewGuid().ToString("D"));
        TestAssert.Throws<InvalidDataException>(() => f.Native.Store.BeginNativeMediaReceiveJob(f.Native.Peer.Id, "images",
            f.Manifest(("first.jpg", "changed first"u8.ToArray()), ("second.jpg", "changed second"u8.ToArray())), f.Current, new(run.Pages[0].SourceEpoch, null), replacement),
            "A second replacement reservation inherited another active target slot.");
        allowed = false; TestAssert.Throws<InvalidDataException>(consent.Require, "Replacement consent ignored withdrawal.");
        allowed = true; TestAssert.Throws<InvalidDataException>(consent.Require, "A historical replacement consent revived after withdrawal.");
        TestAssert.That(f.Native.Store.NativeMediaTrashHistory(f.Native.Peer.Id).Count == 0 &&
            f.Native.Store.NativeMediaReceiveBudget(f.Native.Peer.Id) == (2, 1, manifest.TotalBytes) &&
            File.ReadAllBytes(Path.Combine(f.Root, "first.jpg")).SequenceEqual(Original[0]), "Admission guards changed original bytes/history or admitted another reservation.");
    }
}
