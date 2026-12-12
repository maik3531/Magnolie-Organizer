namespace MagnolieOrganizer.Windows;

internal sealed record DavBookDownloadPreparation(string Name, DavFileDownloadResult? Original);

internal sealed partial class NextcloudDavClient
{
    internal async Task<IReadOnlyList<DavBookDownloadPreparation>> PrepareSavedBookDownloadPassAsync(DavFileFolderStore folders,
        NativeBookLifetime book, DavFileDirection direction, string privateRoot, ISecretProtector protector, CancellationToken stopping)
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
        var outcomes = new List<DavBookDownloadPreparation>(originals.Count);
        foreach (var original in originals)
        {
            RequireCurrent();
            DavFileDownloadResult? verified;
            try
            {
                verified = await PrepareProtectedDownloadOriginalAsync(folders, snapshot.Revision, direction, grant.Revision,
                    original, privateRoot, null, protector, null, token).ConfigureAwait(false);
            }
            catch (Exception error) when (IsFilePassItemFailure(error))
            {
                verified = null;
            }
            RequireCurrent();
            outcomes.Add(new(original.Name, verified));
        }
        return outcomes;
    }
}
