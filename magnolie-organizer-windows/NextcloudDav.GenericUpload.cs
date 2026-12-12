using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Security.Cryptography;

namespace MagnolieOrganizer.Windows;

internal sealed partial class NextcloudDavClient
{
    private static readonly TimeSpan UploadInactivity = TimeSpan.FromSeconds(60);
    private static readonly HttpMethod UploadMove = new("MOVE");

    internal async Task<DavGenericPutStatus> PutAndReadBackGenericOriginalAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken)
    {
        using var journal = OpenGenericUploadJournal(folders, intent, privateRoot, protector, cancellationToken);
        var status = journal.ReadStatus();
        if (status is { Phase: DavGenericPutPhase.Missing } or { Phase: DavGenericPutPhase.ReadBack, ReadbackETag: not null })
            return status;

        var original = intent.Original;
        var context = settingsStore!.Context(mailbox: false, expectedRevision: original.AccountRevision);
        using var streaming = CreateStreamingTransport();
        var transport = streaming ?? http;
        if (status.Phase == DavGenericPutPhase.Started)
        {
            using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            using var head = Request(HttpMethod.Head, intent.Stage, context);
            _ = journal.ReadStatus();
            inactivity.CancelAfter(UploadInactivity);
            using var response = await transport.SendAsync(head, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
                .ConfigureAwait(false);
            RequireExactUploadResponse(response, head);
            inactivity.Token.ThrowIfCancellationRequested();
            if (response.StatusCode == HttpStatusCode.NotFound)
                journal.RecordMissingAfterUnansweredPut(intent.Stage, head.Method, response.StatusCode);
            return journal.ReadStatus();
        }

        if (status.Phase == DavGenericPutPhase.Ready)
            await PutGenericOriginalAsync(folders, intent, context, transport, journal, cancellationToken).ConfigureAwait(false);
        await ReadBackGenericStageAsync(intent, context, transport, journal, cancellationToken).ConfigureAwait(false);
        return journal.ReadStatus();
    }

    internal Task<DavGenericMoveStatus> PublishGenericOriginalAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken) =>
        PublishGenericStageAsync(folders, intent, privateRoot, protector, false, cancellationToken);

    internal Task<DavGenericMoveStatus> PublishGenericReplacementAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken) =>
        PublishGenericStageAsync(folders, intent, privateRoot, protector, true, cancellationToken);

    // This entry point is for an explicit, named deletion after consent. It is
    // not called by upload discovery or derived from a missing scan entry.
    internal async Task<DavGenericDeletePhase> DeleteGenericUploadOriginalAsync(DavFileFolderStore folders,
        string accountRevision, DavFileDirection direction, string grantRevision, string name, string privateRoot,
        ISecretProtector protector, CancellationToken cancellationToken)
    {
        RequireFileUploadLeaf(name, direction);
        DavFileFolderGrant DeletionGrant()
        {
            var current = RequireFileGrant(folders, accountRevision, direction, grantRevision, cancellationToken);
            if (!current.ApplyDeletions) throw new InvalidOperationException("dav_original_upload_delete_not_enabled");
            return current;
        }

        var grant = DeletionGrant();
        var context = settingsStore!.Context(mailbox: false, expectedRevision: accountRevision);
        if (context.Settings.AccountType != "generic-dav") throw new InvalidDataException("dav_original_upload_scope_changed");
        var folder = FileCollectionUri(context, DavFileFolderStore.EncodeRemote(grant.Remote));
        var final = ResolveCollectionChild(folder, name);
        var account = settingsStore.WithDavFileAccount(accountRevision, identity => identity);
        using var directory = grant.Local.OpenCurrent(direction);
        void RequireCurrent()
        {
            if (DeletionGrant().Id != grant.Id ||
                directory.CurrentDirectoryWitness() != (grant.Local.Identity, grant.Local.CreationFileTime))
                throw new InvalidDataException("dav_original_upload_delete_scope_changed");
        }
        void RequireAbsent() => directory.RequireDavUploadNameAbsent(name, RequireCurrent);
        var target = new DavGenericUploadName(account, grant.Id, direction, final.AbsoluteUri);
        using var journal = DavGenericUploadJournal.OpenForDeletion(privateRoot, target, grantRevision, protector, RequireCurrent);
        var phase = journal.ReadDeleteStatus();
        if (phase is DavGenericDeletePhase.Started or DavGenericDeletePhase.Conflict or DavGenericDeletePhase.Confirmed)
            return phase.Value;

        using var streaming = CreateStreamingTransport();
        var transport = streaming ?? http;
        if (phase is null)
        {
            RequireAbsent();
            var own = journal.ReadDeleteVersion();
            var previous = await ReadUploadResourceAsync(final, own.Bytes, own.StrongETag, context,
                transport, RequireCurrent, cancellationToken).ConfigureAwait(false);
            if (previous.Sha256 != own.Sha256) throw new InvalidDataException("dav_original_upload_delete_version_changed");

            using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            using var delete = Request(HttpMethod.Delete, final, context);
            delete.Headers.IfMatch.Add(RequireStrongTag(own.StrongETag));
            RequireAbsent();
            journal.RecordDeleteStarted(final, own);
            RequireAbsent();
            inactivity.CancelAfter(UploadInactivity);
            using var response = await transport.SendAsync(delete, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
                .ConfigureAwait(false);
            RequireExactUploadResponse(response, delete);
            inactivity.Token.ThrowIfCancellationRequested();
            journal.RecordDeleteResponse(final, delete.Method, response.StatusCode);
            if (journal.ReadDeleteStatus() == DavGenericDeletePhase.Conflict) return DavGenericDeletePhase.Conflict;
        }

        RequireAbsent();
        using var confirmation = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        using var head = Request(HttpMethod.Head, final, context);
        confirmation.CancelAfter(UploadInactivity);
        using var absence = await transport.SendAsync(head, HttpCompletionOption.ResponseHeadersRead, confirmation.Token)
            .ConfigureAwait(false);
        RequireExactUploadResponse(absence, head);
        confirmation.Token.ThrowIfCancellationRequested();
        RequireAbsent();
        journal.RecordDeleteAbsence(final, head.Method, absence.StatusCode);
        return DavGenericDeletePhase.Confirmed;
    }

    private async Task<DavGenericMoveStatus> PublishGenericStageAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, bool replace, CancellationToken cancellationToken)
    {
        using var journal = OpenGenericUploadJournal(folders, intent, privateRoot, protector, cancellationToken);
        var predecessor = journal.ReadPredecessor();
        if (replace != (predecessor is not null))
            throw new InvalidDataException("dav_original_upload_publication_mode_changed");
        var move = journal.ReadMoveStatus();
        if (move?.Phase == DavGenericMovePhase.Conflict) return move;

        var original = intent.Original;
        var context = settingsStore!.Context(mailbox: false, expectedRevision: original.AccountRevision);
        using var streaming = CreateStreamingTransport();
        var transport = streaming ?? http;
        if (move is null)
        {
            var status = journal.ReadStatus();
            if (status.Phase != DavGenericPutPhase.ReadBack || status.ReadbackETag is not { } stageTag)
                throw new InvalidDataException("dav_original_upload_stage_without_strong_readback");
            await MoveGenericStageAsync(folders, intent, context, transport, journal, stageTag, predecessor, cancellationToken).ConfigureAwait(false);
            move = journal.ReadMoveStatus();
            if (move?.Phase == DavGenericMovePhase.Conflict) return move;
        }

        var final = await ReadUploadResourceAsync(original.Href, original.Source.Size, null, context,
            transport, () => journal.ReadMoveStatus(), cancellationToken).ConfigureAwait(false);
        return journal.RecordFinalReadback(original.Href, final.Method, final.Status, final.Bytes, final.Sha256, final.StrongETag);
    }

    private static async Task MoveGenericStageAsync(DavFileFolderStore folders, DavFileUploadIntent intent, NextcloudMailboxContext context,
        HttpClient transport, DavGenericUploadJournal journal, string stageTag, DavGenericUploadPredecessor? predecessor,
        CancellationToken cancellationToken)
    {
        var original = intent.Original;
        var grant = RequireFileGrant(folders, original.AccountRevision, original.Direction, original.GrantRevision, cancellationToken);
        using var directory = grant.Local.OpenCurrent(original.Direction);
        void RequireCurrent()
        {
            _ = journal.ReadMoveStatus();
            if (directory.CurrentDirectoryWitness() != (grant.Local.Identity, grant.Local.CreationFileTime))
                throw new InvalidDataException("dav_original_upload_source_changed");
        }
        using var source = directory.OpenDavUploadSource(original.Name, RequireCurrent);
        if (source.ObserveCollection() != original.Source || HashNativeUploadSource(source) != original.Sha256)
            throw new InvalidDataException("dav_original_upload_source_changed");

        if (predecessor is not null)
        {
            var previous = await ReadUploadResourceAsync(original.Href, predecessor.Bytes, predecessor.StrongETag, context,
                transport, RequireCurrent, cancellationToken).ConfigureAwait(false);
            if (previous.Sha256 != predecessor.Sha256)
                throw new InvalidDataException("dav_original_upload_predecessor_changed");
        }
        else if (!await IsFreeUploadEndNameAsync(original.Href, context, transport, journal, cancellationToken).ConfigureAwait(false))
            return;

        using var move = Request(UploadMove, intent.Stage, context);
        move.Headers.Add("Destination", original.Href.AbsoluteUri);
        move.Headers.Add("Overwrite", predecessor is null ? "F" : "T");
        move.Headers.IfMatch.Add(RequireStrongTag(stageTag));
        if (predecessor is not null)
            move.Headers.Add("If", $"<{intent.Stage.AbsoluteUri}> ([{stageTag}]) <{original.Href.AbsoluteUri}> ([{predecessor.StrongETag}])");
        source.Require();
        journal.RecordMoveStarted(intent.Stage, original.Href, stageTag, predecessor);
        source.Require();
        using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        inactivity.CancelAfter(UploadInactivity);
        using var moved = await transport.SendAsync(move, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
            .ConfigureAwait(false);
        RequireExactUploadResponse(moved, move);
        inactivity.Token.ThrowIfCancellationRequested();
        source.Require();
        var expected = predecessor is null ? HttpStatusCode.Created : HttpStatusCode.NoContent;
        journal.RecordMoveResponse(intent.Stage, original.Href, move.Method, moved.StatusCode,
            moved.StatusCode == expected ? StrongUploadTag(moved) : null);
    }

    private static async Task<bool> IsFreeUploadEndNameAsync(Uri final, NextcloudMailboxContext context,
        HttpClient transport, DavGenericUploadJournal journal, CancellationToken cancellationToken)
    {
        var status = await ReadUploadHeadAsync(final, context, transport, () => journal.ReadMoveStatus(), cancellationToken).ConfigureAwait(false);
        if (status == HttpStatusCode.NotFound) return true;
        if (status != HttpStatusCode.OK) throw new InvalidDataException("dav_original_upload_final_not_free");
        journal.RecordOccupiedEndName(final, HttpMethod.Head, status);
        return false;
    }

    private static async Task<HttpStatusCode> ReadUploadHeadAsync(Uri resource, NextcloudMailboxContext context,
        HttpClient transport, Action requireCurrent, CancellationToken cancellationToken)
    {
        using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        using var head = Request(HttpMethod.Head, resource, context);
        requireCurrent();
        inactivity.CancelAfter(UploadInactivity);
        using var response = await transport.SendAsync(head, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
            .ConfigureAwait(false);
        RequireExactUploadResponse(response, head);
        inactivity.Token.ThrowIfCancellationRequested();
        requireCurrent();
        return response.StatusCode;
    }

    private static async Task PutGenericOriginalAsync(DavFileFolderStore folders, DavFileUploadIntent intent,
        NextcloudMailboxContext context, HttpClient transport, DavGenericUploadJournal journal, CancellationToken cancellationToken)
    {
        var original = intent.Original;
        var grant = RequireFileGrant(folders, original.AccountRevision, original.Direction, original.GrantRevision, cancellationToken);
        using var directory = grant.Local.OpenCurrent(original.Direction);
        void RequireCurrent()
        {
            _ = journal.ReadStatus();
            if (directory.CurrentDirectoryWitness() != (grant.Local.Identity, grant.Local.CreationFileTime))
                throw new InvalidDataException("dav_original_upload_source_changed");
        }
        using var source = directory.OpenDavUploadSource(original.Name, RequireCurrent);
        if (source.ObserveCollection() != original.Source)
            throw new InvalidDataException("dav_original_upload_source_changed");

        using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        using var body = new OriginalUploadBody(source, inactivity);
        using var put = Request(HttpMethod.Put, intent.Stage, context);
        put.Version = HttpVersion.Version11;
        put.VersionPolicy = HttpVersionPolicy.RequestVersionExact;
        put.Headers.ConnectionClose = true;
        put.Headers.IfNoneMatch.Add(EntityTagHeaderValue.Any);
        put.Content = body;
        journal.RecordPutStarted();
        source.Require();
        inactivity.CancelAfter(UploadInactivity);
        try
        {
            using var response = await transport.SendAsync(put, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
                .ConfigureAwait(false);
            RequireExactUploadResponse(response, put);
            if (response.StatusCode != HttpStatusCode.Created)
                throw new InvalidDataException("dav_original_upload_put_unconfirmed");
            var sent = body.RequireCompletedWrite();
            inactivity.Token.ThrowIfCancellationRequested();
            source.Require();
            journal.RecordCreated(intent.Stage, put.Method, response.StatusCode, sent.Bytes, sent.Sha256, StrongUploadTag(response));
        }
        finally { await body.StopAndDrainAsync().ConfigureAwait(false); }
    }

    private static async Task ReadBackGenericStageAsync(DavFileUploadIntent intent, NextcloudMailboxContext context,
        HttpClient transport, DavGenericUploadJournal journal, CancellationToken cancellationToken)
    {
        var status = journal.ReadStatus();
        if (!status.CanReadBack)
            throw new InvalidDataException("dav_original_upload_readback_without_acknowledgement");
        var readback = await ReadUploadResourceAsync(intent.Stage, intent.Original.Source.Size, status.PutETag,
            context, transport, () => journal.ReadStatus(), cancellationToken).ConfigureAwait(false);
        journal.RecordReadback(intent.Stage, readback.Method, readback.Status, readback.Bytes, readback.Sha256, readback.StrongETag);
    }

    private sealed record UploadResourceReadback(HttpMethod Method, HttpStatusCode Status, long Bytes, string Sha256, string? StrongETag);

    private static async Task<UploadResourceReadback> ReadUploadResourceAsync(Uri resource, long size, string? expectedTag,
        NextcloudMailboxContext context, HttpClient transport, Action requireCurrent, CancellationToken cancellationToken)
    {
        using var inactivity = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        using var get = Request(HttpMethod.Get, resource, context);
        get.Headers.AcceptEncoding.Add(new StringWithQualityHeaderValue("identity"));
        if (expectedTag is not null) get.Headers.IfMatch.Add(RequireStrongTag(expectedTag));
        requireCurrent();
        inactivity.CancelAfter(UploadInactivity);
        using var response = await transport.SendAsync(get, HttpCompletionOption.ResponseHeadersRead, inactivity.Token)
            .ConfigureAwait(false);
        RequireExactUploadResponse(response, get);
        var tag = StrongUploadTag(response);
        if (response.StatusCode != HttpStatusCode.OK || !IsIdentityEncoding(response.Content) ||
            response.Content.Headers.ContentRange is not null ||
            (response.Content.Headers.ContentLength is long length && length != size) ||
            (expectedTag is not null && tag != expectedTag))
            throw new InvalidDataException("dav_original_upload_readback_invalid");

        await using var input = await response.Content.ReadAsStreamAsync(inactivity.Token).ConfigureAwait(false);
        using var digest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        var buffer = new byte[DeviceFileNativeDirectory.DavOriginalReadBytes];
        long offset = 0;
        try
        {
            while (offset < size)
            {
                requireCurrent();
                inactivity.CancelAfter(UploadInactivity);
                var read = await input.ReadAsync(buffer.AsMemory(0, (int)Math.Min(buffer.Length, size - offset)), inactivity.Token)
                    .ConfigureAwait(false);
                if (read == 0) throw new EndOfStreamException("dav_original_upload_readback_short");
                digest.AppendData(buffer.AsSpan(0, read));
                offset += read;
            }
            requireCurrent();
            inactivity.CancelAfter(UploadInactivity);
            if (await input.ReadAsync(buffer.AsMemory(0, 1), inactivity.Token).ConfigureAwait(false) != 0)
                throw new InvalidDataException("dav_original_upload_readback_excess_bytes");
            inactivity.Token.ThrowIfCancellationRequested();
            requireCurrent();
            return new(get.Method, response.StatusCode, offset, Convert.ToHexString(digest.GetHashAndReset()).ToLowerInvariant(), tag);
        }
        finally { CryptographicOperations.ZeroMemory(buffer); }
    }

    private static string? StrongUploadTag(HttpResponseMessage response) =>
        response.Headers.ETag is { IsWeak: false, Tag: not "*" } tag ? tag.ToString() : null;

    private static void RequireExactUploadResponse(HttpResponseMessage response, HttpRequestMessage request)
    {
        if (response.RequestMessage is { } observed &&
            (observed.Method != request.Method || observed.RequestUri?.AbsoluteUri != request.RequestUri?.AbsoluteUri))
            throw new InvalidDataException("dav_original_upload_response_scope_changed");
    }

    private sealed class OriginalUploadBody : HttpContent
    {
        internal sealed record WriteResult(long Bytes, string Sha256);
        private readonly object gate = new();
        private readonly DeviceFileNativeDirectory.ManagedSource source;
        private readonly CancellationTokenSource inactivity;
        private readonly long firstOffset;
        private readonly long size;
        private Task<WriteResult>? write;
        private bool stopped;

        internal OriginalUploadBody(DeviceFileNativeDirectory.ManagedSource source, CancellationTokenSource inactivity,
            long firstOffset = 0, long? bytes = null)
        {
            this.source = source;
            this.inactivity = inactivity;
            this.firstOffset = firstOffset;
            size = bytes ?? source.Size;
            if (firstOffset < 0 || size < 0 || size > source.Size || firstOffset > source.Size - size)
                throw new InvalidDataException("dav_original_upload_body_bounds");
            Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
            Headers.ContentLength = size;
        }

        protected override bool TryComputeLength(out long length) { length = size; return true; }

        protected override Task SerializeToStreamAsync(Stream stream, TransportContext? context) =>
            SerializeToStreamAsync(stream, context, inactivity.Token);

        protected override Task SerializeToStreamAsync(Stream stream, TransportContext? context, CancellationToken cancellationToken)
        {
            lock (gate)
            {
                if (stopped || write is not null) throw new InvalidDataException("dav_original_upload_body_already_requested");
                write = WriteBodyAsync(stream, cancellationToken);
                return write;
            }
        }

        internal WriteResult RequireCompletedWrite()
        {
            lock (gate)
            {
                stopped = true;
                if (write is null && size == 0)
                    return new(0, Convert.ToHexString(SHA256.HashData(ReadOnlySpan<byte>.Empty)).ToLowerInvariant());
                if (write is not { IsCompletedSuccessfully: true }) throw new InvalidDataException("dav_original_upload_body_not_complete");
                return write.Result;
            }
        }

        internal async Task StopAndDrainAsync()
        {
            Task? pending;
            lock (gate) { stopped = true; pending = write; }
            if (pending is null) return;
            try
            {
                if (!pending.IsCompleted) inactivity.Cancel();
            }
            finally
            {
                try { await pending.ConfigureAwait(false); }
                catch { /* The send result has already failed or been rejected. */ }
            }
        }

        private async Task<WriteResult> WriteBodyAsync(Stream output, CancellationToken cancellationToken)
        {
            using var operation = CancellationTokenSource.CreateLinkedTokenSource(inactivity.Token, cancellationToken);
            using var digest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
            long offset = 0;
            while (offset < size)
            {
                operation.Token.ThrowIfCancellationRequested();
                inactivity.CancelAfter(UploadInactivity);
                var count = (int)Math.Min(DeviceFileNativeDirectory.DavOriginalReadBytes, size - offset);
                var bytes = source.ReadExact(firstOffset + offset, count);
                try
                {
                    operation.Token.ThrowIfCancellationRequested();
                    await output.WriteAsync(bytes.AsMemory(), operation.Token).ConfigureAwait(false);
                    digest.AppendData(bytes);
                    offset += count;
                }
                finally { CryptographicOperations.ZeroMemory(bytes); }
            }
            operation.Token.ThrowIfCancellationRequested();
            source.Require();
            return new(offset, Convert.ToHexString(digest.GetHashAndReset()).ToLowerInvariant());
        }
    }
}
