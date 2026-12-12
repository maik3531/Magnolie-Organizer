using System.Security.Cryptography;
using System.Text.Json;

namespace MagnolieOrganizer.Windows;

internal sealed record DavBookUploadResult(string Name, DavFileUploadOutcome Outcome);

internal sealed partial class NextcloudDavClient
{
    internal async Task<IReadOnlyList<DavBookUploadResult>> RunSavedBookUploadPassAsync(DavFileFolderStore folders,
        NativeBookLifetime book, DavFileDirection direction, string privateRoot, ISecretProtector protector, CancellationToken stopping)
    {
        if (!book.Cancellation.CanBeCanceled) throw new InvalidOperationException("dav_original_book_scope_required");
        using var lifetime = CancellationTokenSource.CreateLinkedTokenSource(book.Cancellation, stopping);
        var token = lifetime.Token;
        token.ThrowIfCancellationRequested();
        _ = UploadExtensions(direction);
        var snapshot = settingsStore!.ReadSnapshot();
        if (snapshot.Settings is not { DavActive: true } || !snapshot.CredentialPresent) return [];
        var grant = folders.Read(direction, snapshot.Revision);
        if (grant is null) return [];

        var candidates = ListFileUploadCandidates(folders, snapshot.Revision, direction, grant.Revision, token);
        var outcomes = new List<DavBookUploadResult>(candidates.Count);
        foreach (var candidate in candidates)
        {
            token.ThrowIfCancellationRequested();
            DavFileUploadOutcome outcome;
            try
            {
                var original = InspectFileUploadCandidate(folders, candidate, token);
                var intent = ReconcileFileUploadOriginal(folders, original, privateRoot, protector, token);
                outcome = await RunPreparedFileUploadAsync(folders, intent, privateRoot, protector, token).ConfigureAwait(false);
            }
            catch (Exception error) when (IsFilePassItemFailure(error))
            {
                // A failed original is local to this name; a closing book or revoked grant stops the pass.
                _ = RequireFileGrant(folders, snapshot.Revision, direction, grant.Revision, token);
                outcome = DavFileUploadOutcome.AwaitingProof;
            }
            token.ThrowIfCancellationRequested();
            outcomes.Add(new(candidate.Leaf.Name, outcome));
        }
        token.ThrowIfCancellationRequested();
        return outcomes;
    }

    internal static bool IsFilePassItemFailure(Exception error) => error is InvalidDataException or IOException or UnauthorizedAccessException or
        HttpRequestException or OperationCanceledException or CryptographicException or JsonException or FormatException;
}
