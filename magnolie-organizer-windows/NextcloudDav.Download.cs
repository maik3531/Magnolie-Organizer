using System.Net;
using System.Net.Http.Headers;
using System.Security.Cryptography;

namespace MagnolieOrganizer.Windows;

internal sealed record DavFileDownloadPrefix(long Bytes, string StrongETag, string Sha256);
internal sealed record DavFileDownloadResult(long Bytes, string Sha256, string? StrongETag);
internal enum DavFileDeliveryKind { Published, Matched }
internal sealed record DavFileDeliveryResult(DavFileDownloadResult Original, DavFileDeliveryKind Kind);
internal sealed class DavFileTargetHeldException() : InvalidOperationException("dav_original_target_preparation_held");

internal sealed partial class NextcloudDavClient
{
    private static readonly TimeSpan DownloadInactivity = TimeSpan.FromSeconds(60);

    internal async Task<DavFileDownloadResult> PrepareProtectedDownloadOriginalAsync(DavFileFolderStore folders, string accountRevision,
        DavFileDirection direction, string grantRevision, DavFileOriginal original, string privateRoot, string? stageId,
        ISecretProtector protector, Action<long>? progress, CancellationToken cancellationToken)
    {
        var grant = RequireFileGrant(folders, accountRevision, direction, grantRevision, cancellationToken);
        var context = settingsStore!.Context(mailbox: false, expectedRevision: accountRevision);
        var member = ResolveDownloadMember(context, grant, direction, original);
        void RequireCurrent() => RequireFileGrant(folders, accountRevision, direction, grantRevision, cancellationToken);
        var scope = DownloadStageScope(accountRevision, grant, direction, original, member);
        using var stage = new DavFileDownloadStage(privateRoot, stageId, scope, protector, RequireCurrent);
        return await VerifyOrCopyDownloadToStageAsync(folders, accountRevision, direction, grantRevision, original, stage, context,
            member, RequireCurrent, progress, cancellationToken).ConfigureAwait(false);
    }

    // One scoped file through the same stage, native target and readback boundary.
    internal async Task<DavFileDeliveryResult> DownloadAndPublishOriginalAsync(DavFileFolderStore folders, string accountRevision,
        DavFileDirection direction, string grantRevision, DavFileOriginal original, string privateRoot, string? stageId,
        ISecretProtector protector, Action<long>? progress, CancellationToken cancellationToken)
    {
        void RequireCurrent() => RequireFileGrant(folders, accountRevision, direction, grantRevision, cancellationToken);
        var grant = RequireFileGrant(folders, accountRevision, direction, grantRevision, cancellationToken);
        var context = settingsStore!.Context(mailbox: false, expectedRevision: accountRevision);
        var member = ResolveDownloadMember(context, grant, direction, original);
        var scope = DownloadStageScope(accountRevision, grant, direction, original, member);
        using var name = new DavFileDownloadNameReservation(privateRoot, scope, stageId, protector, RequireCurrent);
        using var stage = new DavFileDownloadStage(privateRoot, stageId, scope, protector, RequireCurrent);
        if (stage.ReadTargetPreparation() is { } pending)
        {
            name.BindForPublication();
            if (!pending.PublicationStarted)
                throw new DavFileTargetHeldException();
            var completed = stage.ReadVerifiedOriginal() ?? throw new InvalidDataException("dav_original_stage_download_unverified");
            RequireCurrent();
            using var recoveryTarget = grant.Local.OpenCurrent(direction);
            return new(recoveryTarget.RecoverDavPublication(stage, completed, RequireCurrent), DavFileDeliveryKind.Published);
        }

        var verified = await VerifyOrCopyDownloadToStageAsync(folders, accountRevision, direction, grantRevision, original,
            stage, context, member, RequireCurrent, progress, cancellationToken).ConfigureAwait(false);
        RequireCurrent();
        using var destination = grant.Local.OpenCurrent(direction);
        if (destination.MatchExistingDavTarget(stage, verified, RequireCurrent, name.BindForPublication))
            return new(verified, DavFileDeliveryKind.Matched);
        name.BindForPublication();
        using var target = destination.PrepareDavTarget(stage, verified, RequireCurrent);
        return new(target.Publish(stage, RequireCurrent), DavFileDeliveryKind.Published);
    }

    private async Task<DavFileDownloadResult> VerifyOrCopyDownloadToStageAsync(DavFileFolderStore folders, string accountRevision,
        DavFileDirection direction, string grantRevision, DavFileOriginal original, DavFileDownloadStage stage,
        NextcloudMailboxContext context, Uri member, Action requireCurrent, Action<long>? progress, CancellationToken cancellationToken)
    {
        if (original.StrongETag is not { } tag || stage.ReadVerifiedOriginal() is not { } complete)
            return await CopyDownloadToStageAsync(folders, accountRevision, direction, grantRevision, original, stage,
                progress, cancellationToken).ConfigureAwait(false);

        using var streaming = CreateStreamingTransport();
        using var admission = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        requireCurrent();
        admission.CancelAfter(DownloadInactivity);
        await ConfirmDownloadVersionAsync(streaming ?? http, member, context, original.Size, RequireStrongTag(tag), admission.Token)
            .ConfigureAwait(false);
        requireCurrent();
        return complete;
    }

    private DavFileDownloadStageScope DownloadStageScope(string accountRevision, DavFileFolderGrant grant,
        DavFileDirection direction, DavFileOriginal original, Uri member)
    {
        var account = settingsStore!.WithDavFileAccount(accountRevision, fingerprint => fingerprint);
        return new(account, grant.Id, direction, member.AbsoluteUri, original.Size, original.StrongETag);
    }

    private async Task<DavFileDownloadResult> CopyDownloadToStageAsync(DavFileFolderStore folders, string accountRevision,
        DavFileDirection direction, string grantRevision, DavFileOriginal original, DavFileDownloadStage stage,
        Action<long>? progress, CancellationToken cancellationToken)
    {
        stage.RestartUnversionedDownload();
        var prefix = stage.ReadPrefix();
        using var stream = stage.OpenStream();
        var verified = await ReadDownloadOriginalAsync(folders, accountRevision, direction, grantRevision, original, stream,
            prefix, progress, cancellationToken).ConfigureAwait(false);
        return stream.Finish(verified);
    }

    // The caller owns an exclusive, unpublished stage. It supplies a prefix
    // only from its protected journal; this method never opens or moves a file.
    // Progress reports bytes written to the stage, not durable checkpoints.
    internal async Task<DavFileDownloadResult> ReadDownloadOriginalAsync(DavFileFolderStore folders, string accountRevision,
        DavFileDirection direction, string grantRevision, DavFileOriginal original, Stream stage, DavFileDownloadPrefix? prefix,
        Action<long>? progress, CancellationToken cancellationToken)
    {
        void RequireCurrent() => RequireFileGrant(folders, accountRevision, direction, grantRevision, cancellationToken);
        var grant = RequireFileGrant(folders, accountRevision, direction, grantRevision, cancellationToken);
        var context = settingsStore!.Context(mailbox: false, expectedRevision: accountRevision);
        var member = ResolveDownloadMember(context, grant, direction, original);
        if (!stage.CanSeek || !stage.CanRead || !stage.CanWrite)
            throw new InvalidDataException("dav_original_download_invalid");

        var offset = prefix?.Bytes ?? 0;
        var strongTag = prefix?.StrongETag ?? original.StrongETag;
        var expectedTag = strongTag is null ? null : RequireStrongTag(strongTag);
        if (stage.Length != offset || (prefix is not null &&
                (offset <= 0 || offset >= original.Size || prefix.Sha256.Length != 64 || !prefix.Sha256.All(char.IsAsciiHexDigitLower) ||
                 original.StrongETag is not null && original.StrongETag != strongTag)))
            throw new InvalidDataException("dav_original_download_prefix_changed");

        // The small DAV XML client has a total deadline and a response size
        // limit. Original streams instead reset an inactivity deadline on I/O.
        using var streaming = CreateStreamingTransport();
        var transport = streaming ?? http;
        using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        var buffer = new byte[1024 * 1024];
        using var digest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        if (prefix is not null)
        {
            RequireCurrent();
            inactivity.CancelAfter(DownloadInactivity);
            await ConfirmDownloadVersionAsync(transport, member, context, original.Size, expectedTag!, inactivity.Token).ConfigureAwait(false);

            stage.Position = 0;
            while (stage.Position < offset)
            {
                RequireCurrent();
                inactivity.CancelAfter(DownloadInactivity);
                var read = await stage.ReadAsync(buffer.AsMemory(0, (int)Math.Min(buffer.Length, offset - stage.Position)), inactivity.Token)
                    .ConfigureAwait(false);
                if (read == 0) throw new InvalidDataException("dav_original_download_prefix_changed");
                digest.AppendData(buffer.AsSpan(0, read));
            }
            if (!CryptographicOperations.FixedTimeEquals(digest.GetCurrentHash(), Convert.FromHexString(prefix.Sha256)))
                throw new InvalidDataException("dav_original_download_prefix_changed");
        }

        using var get = Request(HttpMethod.Get, member, context);
        get.Headers.AcceptEncoding.Add(new StringWithQualityHeaderValue("identity"));
        if (expectedTag is not null) get.Headers.IfMatch.Add(expectedTag);
        if (prefix is not null)
        {
            get.Headers.Range = new RangeHeaderValue(offset, original.Size - 1);
            get.Headers.IfRange = new RangeConditionHeaderValue(expectedTag!);
        }
        RequireCurrent();
        inactivity.CancelAfter(DownloadInactivity);
        using var response = await transport.SendAsync(get, HttpCompletionOption.ResponseHeadersRead, inactivity.Token).ConfigureAwait(false);
        var responseTag = response.Headers.ETag;
        var range = response.Content.Headers.ContentRange;
        var remaining = original.Size - offset;
        if (!IsIdentityEncoding(response.Content) ||
            (expectedTag is not null && responseTag?.ToString() != strongTag) ||
            (response.Content.Headers.ContentLength is long length && length != remaining) ||
            (prefix is null
                ? response.StatusCode != HttpStatusCode.OK || range is not null
                : response.StatusCode != HttpStatusCode.PartialContent || range is null ||
                    !range.Unit.Equals("bytes", StringComparison.OrdinalIgnoreCase) || range.From != offset ||
                    range.To != original.Size - 1 || range.Length != original.Size))
            throw new InvalidDataException("dav_original_download_version_changed");
        stage.Position = offset;
        await using var input = await response.Content.ReadAsStreamAsync(inactivity.Token).ConfigureAwait(false);
        var written = offset;
        while (written < original.Size)
        {
            RequireCurrent();
            inactivity.CancelAfter(DownloadInactivity);
            var read = await input.ReadAsync(buffer.AsMemory(0, (int)Math.Min(buffer.Length, original.Size - written)), inactivity.Token)
                .ConfigureAwait(false);
            if (read == 0) throw new EndOfStreamException("dav_original_download_short_read");
            RequireCurrent();
            inactivity.CancelAfter(DownloadInactivity);
            await stage.WriteAsync(buffer.AsMemory(0, read), inactivity.Token).ConfigureAwait(false);
            digest.AppendData(buffer.AsSpan(0, read));
            written += read;
            RequireCurrent();
            progress?.Invoke(written);
        }
        inactivity.CancelAfter(DownloadInactivity);
        if (await input.ReadAsync(buffer.AsMemory(0, 1), inactivity.Token).ConfigureAwait(false) != 0)
            throw new InvalidDataException("dav_original_download_excess_bytes");
        RequireCurrent();
        inactivity.CancelAfter(DownloadInactivity);
        await stage.FlushAsync(inactivity.Token).ConfigureAwait(false);
        RequireCurrent();
        return new(written, Convert.ToHexString(digest.GetHashAndReset()).ToLowerInvariant(),
            responseTag is { IsWeak: false, Tag: not "*" } ? responseTag.Tag : null);
    }

    private HttpClient? CreateStreamingTransport() =>
        ownsHttp ? new HttpClient(NextcloudMailbox.CreateHandler()) { Timeout = Timeout.InfiniteTimeSpan } : null;

    private static async Task ConfirmDownloadVersionAsync(HttpClient transport, Uri member, NextcloudMailboxContext context,
        long size, EntityTagHeaderValue expectedTag, CancellationToken cancellationToken)
    {
        using var head = Request(HttpMethod.Head, member, context);
        head.Headers.IfMatch.Add(expectedTag);
        head.Headers.AcceptEncoding.Add(new StringWithQualityHeaderValue("identity"));
        using var confirmed = await transport.SendAsync(head, HttpCompletionOption.ResponseHeadersRead, cancellationToken).ConfigureAwait(false);
        if (confirmed.StatusCode != HttpStatusCode.OK || confirmed.Headers.ETag?.ToString() != expectedTag.ToString() ||
            confirmed.Content.Headers.ContentLength != size || confirmed.Content.Headers.ContentRange is not null ||
            !IsIdentityEncoding(confirmed.Content))
            throw new InvalidDataException("dav_original_download_version_changed");
    }

    private static EntityTagHeaderValue RequireStrongTag(string value)
    {
        if (!EntityTagHeaderValue.TryParse(value, out var tag) || tag.IsWeak || tag.Tag == "*" || tag.ToString() != value)
            throw new InvalidDataException("dav_original_download_version_changed");
        return tag;
    }

    private static bool IsIdentityEncoding(HttpContent content) =>
        content.Headers.ContentEncoding.All(encoding => encoding.Equals("identity", StringComparison.OrdinalIgnoreCase));

    private static Uri ResolveDownloadMember(NextcloudMailboxContext context, DavFileFolderGrant grant,
        DavFileDirection direction, DavFileOriginal original)
    {
        if (!DownloadExtensions(direction).Contains(Path.GetExtension(original.Name)) ||
            original.Name.StartsWith(".magnolie-", StringComparison.OrdinalIgnoreCase) || original.Size < 0)
            throw new InvalidDataException("dav_original_download_invalid");
        _ = DeviceFileNativeDirectory.ReceiveLeaf(original.Name);
        var folder = FileCollectionUri(context, DavFileFolderStore.EncodeRemote(grant.Remote));
        var member = ResolveCollectionChild(folder, original.Name);
        if (original.Href.AbsoluteUri != member.AbsoluteUri)
            throw new InvalidDataException("dav_original_download_invalid");
        return member;
    }
}
