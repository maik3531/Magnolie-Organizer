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

    internal static async Task WindowsReplacementCommitGuardsAsync()
    {
        foreach (var mode in new[] { "switch", "at-commit", "nested", "current" })
        {
            using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync();
            await DeviceFileReconcileTests.Establish(f);
            var store = f.Native.Store;
            var peer = f.Native.Peer.Id;
            var next = new[] { "commit first"u8.ToArray(), "commit second"u8.ToArray() };
            var manifest = f.Manifest(("first.jpg", next[0]), ("second.jpg", next[1]));
            var run = await DeviceFileConnectionReceiveTests.Ready(f, manifest);
            Action? onCurrent = null;
            DeviceTransferBinding? Binding()
            {
                var call = onCurrent;
                onCurrent = null;
                call?.Invoke();
                return f.Current();
            }
            Func<bool> permit = () => true;
            var grant = new NativeMediaReplacementConsent(() => permit());
            var plan = f.Native.Connection.PlanNativeMediaRun(run, grant);
            var replacement = store.CreateNativeMediaReplacements(manifest, run.Pages, plan, grant);
            using var job = store.BeginNativeMediaReceiveJob(peer, "images", manifest, Binding,
                new(run.Pages[0].SourceEpoch, null), replacement);
            job.BindNativeMediaContext(run.CatalogId, run.AlbumId, run.Pages);
            _ = job.PrepareNativeAcceptance(Guid.NewGuid().ToString("D"));
            for (var i = 0; i < next.Length; i++) job.ReceiveChunk(manifest.Files[i].Id, 0, next[i]);
            job.PublishAll();
            var before = job.Version;
            var calls = 0;
            if (mode == "switch")
            {
                job.RenewNativeReplacementConsent(new(() => true));
                job.RenewNativeReplacementConsent(grant);
            }
            if (mode is "at-commit" or "switch")
            {
                permit = () => ++calls < 2;
                try { _ = job.CommitNativeSavedReceipts(); throw new InvalidOperationException("Stale receipt committed: " + mode); }
                catch (InvalidDataException e) when (e.Message == "file_receive_replacement_consent_changed") { }
                TestAssert.That(calls == (mode == "switch" ? 0 : 2) && job.Version == before &&
                    store.NativeMediaReceiveHistory(peer).Single(h => h.JobId == job.JobId).Version == before,
                    "Refusal did not preserve the publication checkpoint: " + mode);
                continue;
            }
            string? committed = null;
            if (mode == "nested")
            {
                permit = () =>
                {
                    if (++calls > 2) throw new InvalidOperationException("Recursive receipt write.");
                    try { _ = job.CommitNativeSavedReceipts(); throw new InvalidOperationException("Reentered the receipt write."); }
                    catch (InvalidDataException e) when (e.Message == "file_receive_local_saved_not_ready") { return true; }
                };
            }
            else onCurrent = () =>
            {
                _ = job.CommitNativeSavedReceipts();
                committed = job.Version;
                permit = () => false;
            };
            var receipts = job.CommitNativeSavedForOutput(CancellationToken.None, out var output);
            var version = job.Version;
            TestAssert.That(version != before && (mode == "current" ? committed == version : calls == 2),
                "Missing local commit or repeated write from Current.");
            permit = () => false;
            TestAssert.Throws<InvalidDataException>(output ?? throw new InvalidOperationException("Unguarded replacement output."),
                "Local Saved authorized sending without consent.");
            TestAssert.That(System.Text.Json.Nodes.JsonNode.DeepEquals(receipts, job.CommitNativeSavedReceipts()) &&
                job.Version == version && store.NativeMediaReceiveHistory(peer).Single(h => h.JobId == job.JobId).Version == version,
                "Readback lost or rewrote an existing local Saved.");
        }
    }


    internal static async Task WindowsReplacementFrameGuardsAsync()
    {
        foreach (var revokeAtWrite in new[] { 1, 2 })
        {
            using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync();
            await DeviceFileReconcileTests.Establish(f);
            var store = f.Native.Store;
            var stream = f.Native.Stream;
            var peer = f.Native.Peer.Id;
            var next = new[] { "prefix first"u8.ToArray(), "prefix second"u8.ToArray() };
            var run = await DeviceFileConnectionReceiveTests.Ready(f, f.Manifest(("first.jpg", next[0]), ("second.jpg", next[1])));
            int writes = 0, offset = -1;
            bool allowed = true;
            var operation = f.Native.Connection.ReconcileNativeMediaBatchAsync(run, replacementConsent: new(() => allowed));
            _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileAcceptanceEnvelope.Kind);
            var transfer = run.Transfer!;
            for (var index = 0; index < 2; index++)
            {
                var request = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileChunkEnvelope.RequestKind, index);
                if (index == 1)
                {
                    offset = checked((int)stream.Length);
                    stream.BeforeWrite = () =>
                    {
                        if (++writes != revokeAtWrite) return;
                        allowed = false;
                        stream.BeforeWrite = null;
                    };
                }
                await f.Native.Connection.HandlePlainAsync(DeviceFileConnectionReceiveTests.Chunk(request, next[index]));
            }
            if (revokeAtWrite == 1)
            {
                try { _ = await operation.WaitAsync(TimeSpan.FromSeconds(10)); throw new InvalidOperationException("Wrote a revoked payload."); }
                catch (InvalidDataException e) when (e.Message == "file_receive_replacement_consent_changed") { }
                var bytes = stream.ToArray();
                TestAssert.That(!allowed && writes == 1 && bytes.Length == offset + 4 &&
                    System.Buffers.Binary.BinaryPrimitives.ReadUInt32BigEndian(bytes.AsSpan(offset)) > 0 &&
                    !transfer.SavedOutputConfirmed && store.NativeMediaReceiveBudget(peer).ActiveJobs == 1 &&
                    store.NativeMediaTrashHistory(peer).Count == 2, "Prefix failure sent a payload, retired the job or lost an archive.");
            }
            else
            {
                _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileSavedEnvelope.Kind);
                await DeviceFileReconcileTests.Finish(f, run, 0);
                _ = await operation;
                TestAssert.That(!allowed && writes == 2 && transfer.SavedOutputConfirmed && store.NativeMediaReceiveBudget(peer).ActiveJobs == 0 &&
                    DeviceFileConnectionTransportTests.OpenFrames(stream.ToArray()).Count(frame => frame["kind"]!.GetValue<string>() == DeviceFileSavedEnvelope.Kind) == 1,
                    "A started payload lost its confirmed END or caused a second Saved.");
            }
        }
    }


    internal static Task WindowsNestedWithdrawalAsync()
    {
        var nested = false;
        NativeMediaReplacementConsent? grant = null;
        grant = new(() =>
        {
            if (nested) return false;
            nested = true;
            try { grant!.Require(); }
            catch (InvalidDataException e) when (e.Message == "file_receive_replacement_consent_changed") { return true; }
            throw new InvalidOperationException("Inner withdrawal was not observed.");
        });
        TestAssert.Throws<InvalidDataException>(grant.Require, "Outer grant survived a nested withdrawal.");
        TestAssert.That(nested, "Missing nested consent check.");
        TestAssert.Throws<InvalidDataException>(grant.Require, "Nested withdrawal did not persist.");
        return Task.CompletedTask;
    }

    internal static async Task WindowsLocalReceiptWithdrawalAsync()
    {
        foreach (var renew in new[] { false, true })
        {
            using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync();
            await DeviceFileReconcileTests.Establish(f);
            var store = f.Native.Store;
            var peer = f.Native.Peer.Id;
            var original = store.NativeMediaReceiveHistory(peer).Single();
            var next = new[] { "local first"u8.ToArray(), "local second"u8.ToArray() };
            var manifest = f.Manifest(("first.jpg", next[0]), ("second.jpg", next[1]));
            var run = await DeviceFileConnectionReceiveTests.Ready(f, manifest);
            var allowed = true;
            var consent = new NativeMediaReplacementConsent(() => allowed);
            var plan = f.Native.Connection.PlanNativeMediaRun(run, consent);
            var replacement = store.CreateNativeMediaReplacements(manifest, run.Pages, plan, consent);
            using var job = store.BeginNativeMediaReceiveJob(peer, "images", manifest, f.Current,
                new(run.Pages[0].SourceEpoch, null), replacement);
            job.BindNativeMediaContext(run.CatalogId, run.AlbumId, run.Pages);
            _ = job.PrepareNativeAcceptance(Guid.NewGuid().ToString("D"));
            for (var i = 0; i < next.Length; i++) job.ReceiveChunk(manifest.Files[i].Id, 0, next[i]);
            job.PublishAll();
            var published = store.NativeMediaReceiveHistory(peer).Single(row => row.JobId == job.JobId);
            TestAssert.That(published.Phase == "published" && published.Version == job.Version, "Publication missing before withdrawal.");
            allowed = false;
            if (renew) job.RenewNativeReplacementConsent(new(() => true));
            try
            {
                _ = job.CommitNativeSavedReceipts();
                throw new InvalidOperationException("Published replacement advanced local Saved after withdrawal.");
            }
            catch (InvalidDataException e) when (e.Message == "file_receive_replacement_consent_changed") { }
            var history = store.NativeMediaReceiveHistory(peer);
            TestAssert.That(history.Count == 2 && history.Contains(original) && history.Contains(published) &&
                store.NativeMediaReceiveBudget(peer).ActiveJobs == 1 && store.NativeMediaTrashHistory(peer).Count == 2,
                "Refused local receipt changed a durable version, archive or budget.");
        }
    }

    internal static async Task WindowsWireReceiptWithdrawalAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync();
        await DeviceFileReconcileTests.Establish(f);
        var store = f.Native.Store;
        var peer = f.Native.Peer.Id;
        var original = store.NativeMediaReceiveHistory(peer).Single();
        var next = new[] { "wire first"u8.ToArray(), "wire second"u8.ToArray() };
        var run = await DeviceFileConnectionReceiveTests.Ready(f, f.Manifest(("first.jpg", next[0]), ("second.jpg", next[1])));
        string? published = null, saved = null;
        var operation = f.Native.Connection.ReconcileNativeMediaBatchAsync(run, replacementConsent: new(() =>
        {
            if (run.Transfer is not { } transfer || !Directory.EnumerateFiles(f.Root, ".magnolie-trash-*").Skip(1).Any()) return true;
            var head = store.NativeMediaReceiveHistory(peer).Single(row => row.JobId == transfer.Job.JobId);
            if (head.Phase != "published") return true;
            // Same phase, new persistent revision: the local Saved commit became visible.
            published ??= head.Version;
            if (published == head.Version) return true;
            saved = head.Version;
            return false;
        }));
        _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileAcceptanceEnvelope.Kind);
        await Send(f, next);
        var deadline = Environment.TickCount64 + 10000;
        while (!operation.IsCompleted && run.Transfer is not { SavedOutputConfirmed: true } && Environment.TickCount64 < deadline)
            await Task.Delay(5);
        if (run.Transfer is { SavedOutputConfirmed: true })
        {
            _ = await DeviceFileConnectionReceiveTests.Outbound(f, DeviceFileSavedEnvelope.Kind);
            await DeviceFileReconcileTests.Finish(f, run, 0);
            _ = await operation;
            throw new InvalidOperationException("Replacement sent Saved without checking the committed local receipt.");
        }
        try { _ = await operation.WaitAsync(TimeSpan.FromSeconds(10)); throw new InvalidOperationException("Missing wire withdrawal."); }
        catch (InvalidDataException e) when (e.Message == "file_receive_replacement_consent_changed") { }
        var history = store.NativeMediaReceiveHistory(peer);
        var trash = store.NativeMediaTrashHistory(peer);
        TestAssert.That(published is not null && saved is not null && saved != published && history.Count == 2 &&
            history.Contains(original) && history.Single(row => row.JobId != original.JobId).Version == saved &&
            store.NativeMediaReceiveBudget(peer).ActiveJobs == 1 && trash.Count == 2 &&
            Original.All(bytes => trash.Any(entry => File.ReadAllBytes(Path.Combine(f.Root, ".magnolie-trash-" + entry.Operation)).SequenceEqual(bytes))) &&
            File.ReadAllBytes(Path.Combine(f.Root, "first.jpg")).SequenceEqual(next[0]) &&
            File.ReadAllBytes(Path.Combine(f.Root, "second.jpg")).SequenceEqual(next[1]) &&
            DeviceFileConnectionTransportTests.OpenFrames(f.Native.Stream.ToArray()).All(frame => frame["kind"]!.GetValue<string>() != DeviceFileSavedEnvelope.Kind),
            "Wire refusal lost durable state, published bytes or archives, sent Saved or completed END.");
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
