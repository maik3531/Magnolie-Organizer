using System.Text.Json;

namespace MagnolieOrganizer.Windows;

internal sealed partial class BridgeDispatcher
{
    private static readonly IReadOnlyDictionary<string, DavFileDirection> DavFileDirections = new Dictionary<string, DavFileDirection>(StringComparer.Ordinal)
    {
        ["photo_upload"] = DavFileDirection.PhotoUpload, ["photo_download"] = DavFileDirection.PhotoDownload,
        ["video_upload"] = DavFileDirection.VideoUpload, ["video_download"] = DavFileDirection.VideoDownload
    };
    private object? davFileChooser;
    private NativeBookLifetime? davOriginalBook;
    private Task? davOriginalTail;

    private bool DavOriginalsFenced()
    {
        var fence = Path.Combine(paths.Telefon, "restore-fence.json");
        return restoreInProgress || Path.Exists(fence) || Path.Exists(AtomicStore.BackupPath(fence));
    }

    private void StartSavedDavOriginals()
    {
        lock (serviceGate)
        {
            if (disposed || !currentPlainTextAvailable || DavOriginalsFenced()) return;
            var book = actorBookOwner.CaptureLifetime(Path.GetFullPath(paths.Data), nativeAvailable: true);
            if (book is null || (davOriginalBook == book && davOriginalTail is { IsCompleted: false })) return;
            var restore = restoreLifetime.Token;
            davOriginalBook = book;
            davOriginalTail = QueueBackground(() => RunSavedDavOriginalsAsync(book, restore), predecessor: davOriginalTail);
        }
    }

    private async Task RunSavedDavOriginalsAsync(NativeBookLifetime book, CancellationToken restore)
    {
        using var lifetime = CancellationTokenSource.CreateLinkedTokenSource(book.Cancellation, backgroundLifetime.Token, restore);
        try { await DavBookOriginalSchedule.RunAsync(token => RunDavOriginalCycleAsync(book, token), lifetime.Token).ConfigureAwait(false); }
        catch (OperationCanceledException) when (lifetime.IsCancellationRequested) { }
    }

    private async Task RunDavOriginalCycleAsync(NativeBookLifetime book, CancellationToken token)
    {
        if (DavOriginalsFenced()) return;
        var settings = NextcloudSettings;
        var folders = new DavFileFolderStore(settings, Path.Combine(paths.Root, "dav-file-folders"));
        var protector = new DpapiCurrentUserProtector();
        using var client = new NextcloudDavClient(settings);
        await DavBookOriginalSchedule.RunDirectionsAsync(async direction =>
        {
            if (DavOriginalsFenced()) return;
            try
            {
                var snapshot = settings.ReadSnapshot();
                if (snapshot.Settings is not { DavActive: true } || !snapshot.CredentialPresent) return;
                if (folders.Read(direction, snapshot.Revision) is null) return;
                token.ThrowIfCancellationRequested();
                var upload = direction is DavFileDirection.PhotoUpload or DavFileDirection.VideoUpload;
                var privateRoot = Path.Combine(paths.Root, upload ? "dav-original-uploads" : "dav-original-downloads");
                AtomicStore.RejectReparseDirectories(paths.Root);
                Directory.CreateDirectory(privateRoot);
                AtomicStore.RejectReparseDirectories(privateRoot);
                if (upload)
                    await client.RunSavedBookUploadPassAsync(folders, book, direction, privateRoot, protector, token).ConfigureAwait(false);
                else
                    await client.RunSavedBookDownloadPassAsync(folders, book, direction, privateRoot, protector, token).ConfigureAwait(false);
            }
            catch (Exception error) when (NextcloudDavClient.IsFilePassItemFailure(error) || error is InvalidOperationException)
            {
                // A stale or inaccessible slot does not stop the other saved direction.
                token.ThrowIfCancellationRequested();
            }
        }, token).ConfigureAwait(false);
    }

    private async Task DavFileGrantAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        var revision = Text(message, "expectedRevision");
        var owner = NativeActorBookSource();
        bool IsCurrent() => owner is not null && !disposed && !restoreInProgress && NativeActorBookSource() == owner;
        Task Reply(object value) => form.SendAsync("App.davOriginaleFreigabe", value);
        Task Reject(string code) => Reply(new { requestId, ok = false, code });
        if (!IsCurrent()) { await Reject("profile_locked"); return; }
        var account = NextcloudSettings;
        var store = new DavFileFolderStore(account, Path.Combine(paths.Root, "dav-file-folders"));
        var action = Text(message, "action");
        var hasRemote = message.TryGetProperty("remote", out var remote);
        var hasPolicy = message.TryGetProperty("applyDeletions", out var applyDeletions);
        var rawGrantRevision = Text(message, "grantRevision");
        string? grantRevision = rawGrantRevision.Length == 0 ? null : rawGrantRevision;
        try
        {
            if (action == "status" && !hasRemote && !hasPolicy && !message.TryGetProperty("direction", out _) && grantRevision is null)
            {
                var grants = store.ReadAll(revision);
                var originals = DavFileDirections.ToDictionary(pair => pair.Key, pair =>
                {
                    var slot = grants[pair.Value];
                    return new { grantRevision = slot.Grant?.Revision, remote = slot.Grant?.Remote,
                        applyDeletions = slot.Grant?.ApplyDeletions, unavailable = slot.Unavailable };
                });
                if (!IsCurrent()) { await Reject("profile_locked"); return; }
                await Reply(new { requestId, ok = true, revision, originals });
                return;
            }
            if (!DavFileDirections.TryGetValue(Text(message, "direction"), out var direction))
            {
                await Reject("invalid_request"); return;
            }
            if (action is "revoke" or "set_deletions" && !hasRemote && grantRevision is not null &&
                hasPolicy == (action == "set_deletions"))
            {
                lock (serviceGate)
                {
                    if (!IsCurrent()) throw new InvalidOperationException("mcp_conflict");
                    if (action == "revoke") store.Revoke(revision, direction, grantRevision);
                    else store.SetDeletions(revision, direction, grantRevision, applyDeletions.GetBoolean());
                }
                await Reply(new { requestId, ok = true, revision });
                return;
            }
            if (action != "choose" || !hasRemote || hasPolicy || remote.GetArrayLength() > 32 ||
                remote.EnumerateArray().Any(item => item.ValueKind != JsonValueKind.String))
            {
                await Reject("invalid_request"); return;
            }
            if (store.Read(direction, revision)?.Revision != grantRevision) { await Reject("conflict"); return; }
            var components = remote.EnumerateArray().Select(item => item.GetString()!).ToArray();
            using (var deadline = NetworkDeadline(TimeSpan.FromSeconds(20)))
            using (var client = new NextcloudDavClient(account))
            {
                var verified = await client.TestFileCollectionAsync(revision, components, deadline.Token).ConfigureAwait(false);
                if (!verified.Ok || !verified.Reachable) { await Reject(verified.Code); return; }
            }
            var completion = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
            form.BeginInvoke(() =>
            {
                try
                {
                    if (!IsCurrent() || store.Read(direction, revision)?.Revision != grantRevision)
                        throw new InvalidOperationException("mcp_conflict");
                    var upload = direction is DavFileDirection.PhotoUpload or DavFileDirection.VideoUpload;
                    var photo = direction is DavFileDirection.PhotoUpload or DavFileDirection.PhotoDownload;
                    using var dialog = new FolderBrowserDialog
                    {
                        Description = T("Choose folder …") + " · " + T(photo ? "Photos" : "Videos") + " · " +
                            (upload ? " → WebDAV " : " ← WebDAV ") + "/" + string.Join("/", components),
                        UseDescriptionForTitle = true,
                        ShowNewFolderButton = !upload
                    };
                    if (dialog.ShowDialog(form) != DialogResult.OK) { completion.TrySetResult(false); return; }
                    if (!IsCurrent()) throw new InvalidOperationException("mcp_conflict");
                    var selected = DavLocalFolder.Select(direction, dialog.SelectedPath);
                    using var pinned = selected.OpenCurrent(direction);
                    using var profile = DeviceFileNativeDirectory.OpenExisting(paths.Root);
                    if (ContainsPath(profile.VolumePath, pinned.VolumePath) || ContainsPath(pinned.VolumePath, profile.VolumePath))
                        throw new InvalidDataException("dav_original_local_folder_unavailable");
                    lock (serviceGate)
                    {
                        if (!IsCurrent()) throw new InvalidOperationException("mcp_conflict");
                        store.Save(revision, direction, grantRevision, components, selected);
                    }
                    completion.TrySetResult(true);
                }
                catch (Exception error) { completion.TrySetException(error); }
            });
            var saved = await completion.Task.WaitAsync(backgroundLifetime.Token).ConfigureAwait(false);
            await Reply(new { requestId, ok = IsCurrent(), revision, canceled = !saved });
        }
        catch (InvalidOperationException error) when (error.Message is "mcp_conflict" or "dav_original_folder_grant_changed")
        { await Reject("conflict"); }
        catch (Exception) { await Reject("native_operation_failed"); }
    }

    private static bool ContainsPath(string parent, string child)
    {
        parent = parent.TrimEnd('\\');
        child = child.TrimEnd('\\');
        return child.Equals(parent, StringComparison.OrdinalIgnoreCase) ||
            child.StartsWith(parent + "\\", StringComparison.OrdinalIgnoreCase);
    }
}
