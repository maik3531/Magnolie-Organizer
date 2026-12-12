namespace MagnolieOrganizer.Windows;

internal sealed record DavBookDownloadItem<T>(string Name, T? Result) where T : class;

internal sealed partial class NextcloudDavClient
{
    internal Task<IReadOnlyList<DavBookDownloadItem<DavFileDownloadResult>>> PrepareSavedBookDownloadPassAsync(DavFileFolderStore folders,
        NativeBookLifetime book, DavFileDirection direction, string privateRoot, ISecretProtector protector, CancellationToken stopping)
        => RunSavedBookDownloadPassAsync(folders, book, direction, stopping, (account, grant, original, token) =>
            PrepareProtectedDownloadOriginalAsync(folders, account, direction, grant, original, privateRoot, null, protector, null, token));

    internal Task<IReadOnlyList<DavBookDownloadItem<DavFileDeliveryResult>>> RunSavedBookDownloadPassAsync(DavFileFolderStore folders,
        NativeBookLifetime book, DavFileDirection direction, string privateRoot, ISecretProtector protector, CancellationToken stopping)
        => RunSavedBookDownloadPassAsync(folders, book, direction, stopping, (account, grant, original, token) =>
            DownloadAndPublishOriginalAsync(folders, account, direction, grant, original, privateRoot, null, protector, null, token));

    private async Task<IReadOnlyList<DavBookDownloadItem<T>>> RunSavedBookDownloadPassAsync<T>(DavFileFolderStore folders,
        NativeBookLifetime book, DavFileDirection direction, CancellationToken stopping,
        Func<string, string, DavFileOriginal, CancellationToken, Task<T>> deliver) where T : class
    {
        if (!book.Cancellation.CanBeCanceled) throw new InvalidOperationException("dav_original_book_scope_required");
        using var lifetime = CancellationTokenSource.CreateLinkedTokenSource(book.Cancellation, stopping);
        var token = lifetime.Token;
        token.ThrowIfCancellationRequested();
        _ = DownloadExtensions(direction);
        var snapshot = settingsStore!.ReadSnapshot();
        if (snapshot.Settings is not { DavActive: true } || !snapshot.CredentialPresent) return [];
        var grant = folders.Read(direction, snapshot.Revision);
        if (grant is null) return [];
        using var destination = grant.Local.OpenCurrent(direction);

        void RequireCurrent()
        {
            var current = RequireFileGrant(folders, snapshot.Revision, direction, grant.Revision, token);
            if (current.Id != grant.Id || destination.CurrentDirectoryWitness() != (grant.Local.Identity, grant.Local.CreationFileTime))
                throw new InvalidOperationException("dav_original_local_folder_changed");
        }

        RequireCurrent();
        var originals = await ListDownloadOriginalsAsync(folders, snapshot.Revision, direction, grant.Revision, token)
            .ConfigureAwait(false);
        RequireCurrent();
        var outcomes = new List<DavBookDownloadItem<T>>(originals.Count);
        foreach (var original in originals)
        {
            RequireCurrent();
            T? result;
            try
            {
                result = await deliver(snapshot.Revision, grant.Revision, original, token).ConfigureAwait(false);
            }
            catch (Exception error) when (error is DavFileTargetHeldException || IsFilePassItemFailure(error))
            {
                result = null;
            }
            RequireCurrent();
            outcomes.Add(new(original.Name, result));
        }
        return outcomes;
    }
}
