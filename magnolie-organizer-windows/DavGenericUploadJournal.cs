using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace MagnolieOrganizer.Windows;

internal sealed record DavGenericUploadName(string Account, string Grant, DavFileDirection Direction, string Final);

internal sealed record DavGenericUploadScope(string Account, string Grant, string GrantRevision, DavFileDirection Direction,
    string Final, DeviceFileNativeDirectory.CollectionSignature Source, string Sha256)
{
    internal DavGenericUploadName Name() => new(Account, Grant, Direction, Final);
}

internal enum DavGenericPutPhase { Ready, Started, Acknowledged, ReadBack, Missing }

internal sealed record DavGenericPutStatus(DavGenericPutPhase Phase, string? PutETag = null, string? ReadbackETag = null)
{
    internal bool CanReadBack => Phase == DavGenericPutPhase.Acknowledged ||
        Phase == DavGenericPutPhase.ReadBack && ReadbackETag is null;
}

internal enum DavGenericMovePhase { Started, Acknowledged, Conflict, Matched, Verified }

internal sealed record DavGenericMoveStatus(DavGenericMovePhase Phase, string? AckETag = null, string? OwnETag = null);

internal sealed record DavGenericUploadPredecessor(Guid AttemptId, string StrongETag, long Bytes, string Sha256);

internal enum DavGenericDeletePhase { Started, Acknowledged, Conflict, Confirmed }

internal enum DavGenericUploadPreparation { Ordinary, Replacement, Readdition, Automatic }

internal sealed class DavGenericUploadJournal : IDisposable
{
    private const int HeadLimit = 64 * 1024;
    private const int MaximumRetiredAttempts = 64;
    private static readonly JsonSerializerOptions RecordFormat = new() { UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow };
    private sealed record Deletion(string GrantRevision, DavGenericDeletePhase Phase);
    private sealed record DeletedVersion(DavGenericUploadPredecessor Version, string GrantRevision);
    private sealed record Head(int Format, Guid Id, string Stage, DavGenericUploadScope Scope, DavGenericPutStatus Status,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] DavGenericMoveStatus? Move = null,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] Guid[]? RetiredAttempts = null,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] DavGenericUploadPredecessor? Predecessor = null,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] Deletion? Delete = null,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] DeletedVersion? Readdition = null);
    private readonly object gate = new();
    private readonly string headPath;
    private readonly ISecretProtector protector;
    private readonly Action requireCurrent;
    private readonly string? deleteGrantRevision;
    private readonly AtomicStore files;
    private readonly FileStream ownership;
    private Head head;
    private bool held;
    private bool ownsUnansweredPut;
    private bool ownsUnansweredMove;
    private bool ownsUnansweredDelete;

    internal DavGenericUploadJournal(string privateRoot, Guid? id, Uri? stage, DavGenericUploadScope scope, ISecretProtector protector,
        Action requireCurrent, AtomicStore? store = null, DavGenericUploadPreparation preparation = DavGenericUploadPreparation.Ordinary,
        bool openExisting = false) :
        this(privateRoot, id, stage, scope.Name(), scope, protector, requireCurrent, store, preparation, null, openExisting) { }

    internal static DavGenericUploadJournal OpenForDeletion(string privateRoot, DavGenericUploadName name,
        string grantRevision, ISecretProtector protector, Action requireCurrent) =>
        new(privateRoot, null, null, name, null, protector, requireCurrent, null, DavGenericUploadPreparation.Ordinary, grantRevision, true);

    private DavGenericUploadJournal(string privateRoot, Guid? id, Uri? stage, DavGenericUploadName name, DavGenericUploadScope? scope,
        ISecretProtector protector, Action requireCurrent, AtomicStore? store, DavGenericUploadPreparation preparation, string? deleteGrantRevision,
        bool openExisting)
    {
        if (id == Guid.Empty || !IsHex(name.Account, 64) || !IsHex(name.Grant, 32) ||
            name.Direction is not (DavFileDirection.PhotoUpload or DavFileDirection.VideoUpload) ||
            (scope is not null && !IsValidOriginal(scope)) || (deleteGrantRevision is not null && !IsHex(deleteGrantRevision, 32)) ||
            !Uri.TryCreate(name.Final, UriKind.Absolute, out var final) || final.Scheme != Uri.UriSchemeHttps ||
            final.UserInfo.Length != 0 || final.Query.Length != 0 || final.Fragment.Length != 0 || final.AbsoluteUri != name.Final ||
            final.AbsolutePath.EndsWith('/') || id.HasValue != (stage is not null) || !Enum.IsDefined(preparation) ||
            (preparation != DavGenericUploadPreparation.Ordinary && id is null) ||
            (id is Guid selected && (stage is null || !stage.IsAbsoluteUri || StageUri(final, selected) != stage.AbsoluteUri)))
            throw InvalidHead();

        this.protector = protector;
        this.requireCurrent = requireCurrent;
        this.deleteGrantRevision = deleteGrantRevision;
        files = store ?? new AtomicStore();
        privateRoot = Path.GetFullPath(privateRoot);
        // All attempts at one final name share an owner. Changing the source or
        // attempt ID cannot evade an existing unresolved journal.
        var binding = JsonSerializer.SerializeToUtf8Bytes(new { name.Account, name.Grant, name.Direction, name.Final });
        var slot = Convert.ToHexString(SHA256.HashData(binding)).ToLowerInvariant();
        var directory = Path.Combine(privateRoot, slot);
        headPath = Path.Combine(directory, "head.dpapi");
        requireCurrent();
        if (!Directory.Exists(privateRoot)) throw new DirectoryNotFoundException(privateRoot);
        AtomicStore.RejectReparseDirectories(privateRoot);
        var requireExisting = preparation is DavGenericUploadPreparation.Replacement or DavGenericUploadPreparation.Readdition || openExisting;
        if (!requireExisting) Directory.CreateDirectory(directory);
        else if (!Directory.Exists(directory)) throw InvalidHead();
        AtomicStore.RejectReparseDirectories(directory);
        var ownerPath = Path.Combine(directory, "owner");
        var createdOwner = false;
        if (requireExisting)
        {
            if (!File.Exists(ownerPath)) throw InvalidHead();
            AtomicStore.RejectReparsePoint(ownerPath);
            ownership = new FileStream(ownerPath, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
        }
        else ownership = OpenOwner(ownerPath, out createdOwner);
        try
        {
            var stored = files.Read(headPath, HeadLimit);
            if (stored is null)
            {
                if (!createdOwner || scope is null || Directory.EnumerateFileSystemEntries(directory).Any(path => path != ownerPath))
                    throw InvalidHead();
                var reserved = id ?? Guid.NewGuid();
                head = new(1, reserved, StageUri(final, reserved), scope, new(DavGenericPutPhase.Ready));
                Persist(head);
            }
            else
            {
                var sealedBytes = Convert.FromBase64String(stored);
                byte[]? clear = null;
                try
                {
                    clear = protector.Unprotect(sealedBytes);
                    head = JsonSerializer.Deserialize<Head>(clear, RecordFormat) ?? throw InvalidHead();
                }
                finally
                {
                    CryptographicOperations.ZeroMemory(sealedBytes);
                    if (clear is not null) CryptographicOperations.ZeroMemory(clear);
                }
                if (head.Format != 1 || head.Id == Guid.Empty || head.Scope is not { } prior ||
                    prior.Name() != name || !IsValidOriginal(prior) ||
                    head.Stage != StageUri(final, head.Id) ||
                    head.Status is not { } status || !Enum.IsDefined(status.Phase) ||
                    (!IsOptionalStrongTag(status.PutETag) || status.PutETag is not null &&
                        status.Phase is not (DavGenericPutPhase.Acknowledged or DavGenericPutPhase.ReadBack)) ||
                    (!IsOptionalStrongTag(status.ReadbackETag) || status.ReadbackETag is not null && status.Phase != DavGenericPutPhase.ReadBack) ||
                    status.Phase == DavGenericPutPhase.ReadBack && status.PutETag is not null && status.ReadbackETag != status.PutETag)
                    throw InvalidHead();
                if (head.Move is { } move &&
                    (status.Phase != DavGenericPutPhase.ReadBack || status.ReadbackETag is null || !Enum.IsDefined(move.Phase) ||
                     !IsOptionalStrongTag(move.AckETag) || !IsOptionalStrongTag(move.OwnETag) ||
                     (move.AckETag is not null && move.Phase is not (DavGenericMovePhase.Acknowledged or DavGenericMovePhase.Matched or DavGenericMovePhase.Verified)) ||
                     (move.Phase == DavGenericMovePhase.Verified ? move.OwnETag != move.AckETag : move.OwnETag is not null)))
                    throw InvalidHead();

                var retired = head.RetiredAttempts ?? [];
                if (retired.Length > MaximumRetiredAttempts || retired.Any(item => item == Guid.Empty || item == head.Id) ||
                    retired.Distinct().Count() != retired.Length || (id is Guid explicitId && retired.Contains(explicitId)))
                    throw InvalidHead();
                if (head.Predecessor is { } predecessor &&
                    (!retired.Contains(predecessor.AttemptId) || predecessor.StrongETag is null ||
                     !IsOptionalStrongTag(predecessor.StrongETag) || predecessor.Bytes < 0 ||
                     !IsHex(predecessor.Sha256, 64) || predecessor.Sha256 == prior.Sha256))
                    throw InvalidHead();
                if (head.Readdition is { } restored &&
                    (restored.Version is not { } deleted || !retired.Contains(deleted.AttemptId) ||
                     deleted.StrongETag is null || !IsOptionalStrongTag(deleted.StrongETag) || deleted.Bytes < 0 ||
                     !IsHex(deleted.Sha256, 64) || !IsHex(restored.GrantRevision, 32)))
                    throw InvalidHead();
                if (deleteGrantRevision is not null)
                {
                    if (head.Move is not { Phase: DavGenericMovePhase.Verified, OwnETag: not null } ||
                        (head.Delete is { } deletion &&
                         (deletion.GrantRevision != deleteGrantRevision || !Enum.IsDefined(deletion.Phase))))
                        throw InvalidHead();
                }
                else if (scope is null)
                    throw InvalidHead();
                else if (preparation != DavGenericUploadPreparation.Ordinary && id is Guid requestedNew)
                {
                    if (preparation != DavGenericUploadPreparation.Automatic || prior != scope || head.Delete is not null)
                        PrepareNewVersion(final, requestedNew, scope, prior, retired, preparation);
                    else if (status.Phase == DavGenericPutPhase.Missing)
                        RestartMissingAttempt(final, requestedNew, retired);
                }
                else if (head.Delete is not null)
                    throw InvalidHead();
                else if (id is not Guid requested)
                {
                    if (prior != scope) throw InvalidHead();
                }
                else if (head.Id != requested || prior != scope)
                {
                    if (openExisting) throw InvalidHead();
                    if (status.Phase == DavGenericPutPhase.Missing && prior == scope)
                        RestartMissingAttempt(final, requested, retired);
                    else
                    {
                        if (status.Phase != DavGenericPutPhase.Ready) throw InvalidHead();
                        // A never-started Ready job can be replaced without discarding spent IDs.
                        ReserveAttempt(final, requested, scope, retired);
                    }
                }
            }
            RequireCurrent();
        }
        catch { ownership.Dispose(); throw; }
    }

    private void RestartMissingAttempt(Uri final, Guid next, Guid[] retired)
    {
        if (head.Id == next || retired.Length >= MaximumRetiredAttempts) throw InvalidHead();
        // A late outcome cannot grant access to the retired .part. Only the
        // exact protected HEAD404 transition permits a byte-zero successor.
        ReserveAttempt(final, next, head.Scope, [.. retired, head.Id]);
    }

    private void ReserveAttempt(Uri final, Guid next, DavGenericUploadScope scope, Guid[] retired)
    {
        if (head.Predecessor is { } retained &&
            (scope.Sha256 == retained.Sha256 || scope.GrantRevision != head.Scope.GrantRevision))
            throw InvalidHead();
        Commit(new(1, next, StageUri(final, next), scope, new(DavGenericPutPhase.Ready),
            RetiredAttempts: retired.Length == 0 ? null : retired, Predecessor: head.Predecessor, Readdition: head.Readdition));
    }

    private void PrepareNewVersion(Uri final, Guid next, DavGenericUploadScope scope, DavGenericUploadScope prior, Guid[] retired,
        DavGenericUploadPreparation preparation)
    {
        if (head.Move is not { Phase: DavGenericMovePhase.Verified, OwnETag: { } tag } ||
            head.Id == next || retired.Length >= MaximumRetiredAttempts)
            throw InvalidHead();
        var version = new DavGenericUploadPredecessor(head.Id, tag, prior.Source.Size, prior.Sha256);
        DavGenericUploadPredecessor? predecessor = null;
        var readdition = head.Readdition;
        if (preparation == DavGenericUploadPreparation.Readdition)
        {
            if (head.Delete is not { Phase: DavGenericDeletePhase.Confirmed } deleted || !IsHex(deleted.GrantRevision, 32))
                throw InvalidHead();
            readdition = new(version, deleted.GrantRevision);
        }
        else
        {
            if (head.Delete is not null || prior.GrantRevision != scope.GrantRevision || prior.Sha256 == scope.Sha256)
                throw InvalidHead();
            predecessor = version;
        }
        head = new(1, next, StageUri(final, next), scope, new(DavGenericPutPhase.Ready),
            RetiredAttempts: [.. retired, head.Id], Predecessor: predecessor, Readdition: readdition);
        Persist(head);
    }

    private static FileStream OpenOwner(string path, out bool created)
    {
        try
        {
            var stream = new FileStream(path, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None);
            created = true;
            return stream;
        }
        catch (IOException) when (File.Exists(path))
        {
            AtomicStore.RejectReparsePoint(path);
            created = false;
            return new FileStream(path, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
        }
    }

    internal DavGenericPutStatus ReadStatus()
    {
        lock (gate) { RequireCurrent(); return head.Status; }
    }

    internal Guid ReadAttemptId()
    {
        lock (gate) { RequireCurrent(); return head.Id; }
    }

    internal DavGenericUploadPredecessor? ReadPredecessor()
    {
        lock (gate) { RequireCurrent(); return head.Predecessor; }
    }

    internal void RecordPutStarted()
    {
        lock (gate)
        {
            Advance(DavGenericPutPhase.Ready, new(DavGenericPutPhase.Started));
            ownsUnansweredPut = true;
        }
    }

    internal void RecordCreated(Uri stage, HttpMethod method, HttpStatusCode response, long bytesSent, string sentSha256, string? strongETag)
    {
        lock (gate)
        {
            RequireBody(stage, bytesSent, sentSha256, strongETag);
            if (!ownsUnansweredPut || method != HttpMethod.Put || response != HttpStatusCode.Created) throw InvalidHead();
            Advance(DavGenericPutPhase.Started, new(DavGenericPutPhase.Acknowledged, strongETag));
            ownsUnansweredPut = false;
        }
    }

    internal void RecordReadback(Uri stage, HttpMethod method, HttpStatusCode response, long bytesRead, string readSha256, string? strongETag)
    {
        lock (gate)
        {
            RequireUploadAccess();
            RequireBody(stage, bytesRead, readSha256, strongETag);
            if (!head.Status.CanReadBack || method != HttpMethod.Get || response != HttpStatusCode.OK ||
                head.Status.PutETag is { } ownTag && strongETag != ownTag)
                throw InvalidHead();
            if (head.Status.Phase == DavGenericPutPhase.Acknowledged || strongETag is not null)
                Commit(head with { Status = new(DavGenericPutPhase.ReadBack, head.Status.PutETag, strongETag) });
        }
    }

    internal void RecordMissingAfterUnansweredPut(Uri stage, HttpMethod method, HttpStatusCode response)
    {
        lock (gate)
        {
            if (ownsUnansweredPut || method != HttpMethod.Head || response != HttpStatusCode.NotFound ||
                !stage.IsAbsoluteUri || stage.AbsoluteUri != head.Stage)
                throw InvalidHead();
            Advance(DavGenericPutPhase.Started, new(DavGenericPutPhase.Missing));
        }
    }

    internal DavGenericMoveStatus? ReadMoveStatus()
    {
        lock (gate) { RequireCurrent(); return head.Move; }
    }

    internal void RecordOccupiedEndName(Uri final, HttpMethod method, HttpStatusCode status)
    {
        lock (gate)
        {
            RequireMoveReady(final);
            if (method != HttpMethod.Head || status != HttpStatusCode.OK) throw InvalidHead();
            Commit(head with { Move = new(DavGenericMovePhase.Conflict) });
        }
    }

    internal void RecordMoveStarted(Uri stage, Uri final, string stageTag, DavGenericUploadPredecessor? verifiedPredecessor = null)
    {
        lock (gate)
        {
            RequireMoveReady(final, verifiedPredecessor);
            if (!stage.IsAbsoluteUri || stage.AbsoluteUri != head.Stage || stageTag != head.Status.ReadbackETag)
                throw InvalidHead();
            Commit(head with { Move = new(DavGenericMovePhase.Started) });
            ownsUnansweredMove = true;
        }
    }

    internal void RecordMoveResponse(Uri stage, Uri final, HttpMethod method, HttpStatusCode status, string? strongETag)
    {
        lock (gate)
        {
            RequireCurrent();
            var expected = head.Predecessor is null ? HttpStatusCode.Created : HttpStatusCode.NoContent;
            if (!ownsUnansweredMove || head.Move?.Phase != DavGenericMovePhase.Started ||
                !stage.IsAbsoluteUri || stage.AbsoluteUri != head.Stage || !ExactFinal(final) ||
                method.Method != "MOVE" || (status != expected && status != HttpStatusCode.PreconditionFailed) ||
                !IsOptionalStrongTag(strongETag) || (status != expected && strongETag is not null))
                throw InvalidHead();
            var move = status == expected
                ? new DavGenericMoveStatus(DavGenericMovePhase.Acknowledged, strongETag)
                : new DavGenericMoveStatus(DavGenericMovePhase.Conflict);
            Commit(head with { Move = move });
            ownsUnansweredMove = false;
        }
    }

    internal DavGenericMoveStatus RecordFinalReadback(Uri final, HttpMethod method, HttpStatusCode status,
        long bytes, string sha256, string? strongETag)
    {
        lock (gate)
        {
            RequireUploadAccess();
            if (ownsUnansweredMove || head.Move is not { } saved || saved.Phase == DavGenericMovePhase.Conflict ||
                !ExactFinal(final) || method != HttpMethod.Get || status != HttpStatusCode.OK ||
                bytes != head.Scope.Source.Size || sha256 != head.Scope.Sha256 || !IsOptionalStrongTag(strongETag))
                throw InvalidHead();
            var verified = saved.Phase is DavGenericMovePhase.Acknowledged or DavGenericMovePhase.Verified &&
                (saved.AckETag is null || saved.AckETag == strongETag);
            var result = verified
                ? new DavGenericMoveStatus(DavGenericMovePhase.Verified, saved.AckETag, saved.AckETag)
                : new DavGenericMoveStatus(DavGenericMovePhase.Matched, saved.AckETag);
            if (saved.Phase is DavGenericMovePhase.Started or DavGenericMovePhase.Acknowledged)
                Commit(head with { Move = result });
            return result;
        }
    }

    internal DavGenericUploadPredecessor ReadDeleteVersion()
    {
        lock (gate)
        {
            _ = RequireDeletionAccess();
            if (head.Move is not { Phase: DavGenericMovePhase.Verified, OwnETag: { } tag }) throw InvalidHead();
            return new(head.Id, tag, head.Scope.Source.Size, head.Scope.Sha256);
        }
    }

    internal DavGenericDeletePhase? ReadDeleteStatus()
    {
        lock (gate) { _ = RequireDeletionAccess(); return head.Delete?.Phase; }
    }

    internal void RecordDeleteStarted(Uri final, DavGenericUploadPredecessor verified)
    {
        lock (gate)
        {
            var revision = RequireDeletionAccess();
            if (!ExactFinal(final) || head.Delete is not null || verified != ReadDeleteVersion()) throw InvalidHead();
            Commit(head with { Delete = new(revision, DavGenericDeletePhase.Started) });
            ownsUnansweredDelete = true;
        }
    }

    internal void RecordDeleteResponse(Uri final, HttpMethod method, HttpStatusCode status)
    {
        lock (gate)
        {
            var revision = RequireDeletionAccess();
            if (!ownsUnansweredDelete || head.Delete?.Phase != DavGenericDeletePhase.Started ||
                !ExactFinal(final) || method != HttpMethod.Delete ||
                status is not (HttpStatusCode.NoContent or HttpStatusCode.PreconditionFailed))
                throw InvalidHead();
            var phase = status == HttpStatusCode.NoContent ? DavGenericDeletePhase.Acknowledged : DavGenericDeletePhase.Conflict;
            Commit(head with { Delete = new(revision, phase) });
            ownsUnansweredDelete = false;
        }
    }

    internal void RecordDeleteAbsence(Uri final, HttpMethod method, HttpStatusCode status)
    {
        lock (gate)
        {
            var revision = RequireDeletionAccess();
            if (head.Delete?.Phase != DavGenericDeletePhase.Acknowledged ||
                !ExactFinal(final) || method != HttpMethod.Head || status != HttpStatusCode.NotFound)
                throw InvalidHead();
            Commit(head with { Delete = new(revision, DavGenericDeletePhase.Confirmed) });
        }
    }

    private bool ExactFinal(Uri final) => final.IsAbsoluteUri && final.AbsoluteUri == head.Scope.Final;

    private void RequireMoveReady(Uri final, DavGenericUploadPredecessor? verifiedPredecessor = null)
    {
        RequireUploadAccess();
        if (!ExactFinal(final) || head.Predecessor != verifiedPredecessor || head.Move is not null || head.Status.Phase != DavGenericPutPhase.ReadBack ||
            head.Status.ReadbackETag is null)
            throw InvalidHead();
    }

    private void RequireBody(Uri stage, long bytes, string sha256, string? tag)
    {
        if (!stage.IsAbsoluteUri || stage.AbsoluteUri != head.Stage || bytes != head.Scope.Source.Size ||
            sha256 != head.Scope.Sha256 || !IsOptionalStrongTag(tag)) throw InvalidHead();
    }

    private void Advance(DavGenericPutPhase expected, DavGenericPutStatus status)
    {
        RequireUploadAccess();
        if (head.Status.Phase != expected) throw InvalidHead();
        Commit(head with { Status = status });
    }

    private void Commit(Head next)
    {
        try { Persist(next); }
        catch { held = true; throw; }
        head = next;
    }

    private void Persist(Head value)
    {
        var clear = JsonSerializer.SerializeToUtf8Bytes(value, RecordFormat);
        byte[]? sealedBytes = null;
        try
        {
            sealedBytes = protector.Protect(clear);
            if (sealedBytes.Length == 0 || sealedBytes.AsSpan().SequenceEqual(clear))
                throw new CryptographicException("dav_original_upload_journal_unprotected");
            RequireCurrent();
            files.Write(headPath, Convert.ToBase64String(sealedBytes), HeadLimit);
        }
        finally
        {
            CryptographicOperations.ZeroMemory(clear);
            if (sealedBytes is not null) CryptographicOperations.ZeroMemory(sealedBytes);
        }
    }

    private void RequireCurrent()
    {
        if (held || ownership.SafeFileHandle.IsClosed) throw InvalidHead();
        requireCurrent();
    }

    private void RequireUploadAccess()
    {
        RequireCurrent();
        if (deleteGrantRevision is not null) throw InvalidHead();
    }

    private string RequireDeletionAccess()
    {
        RequireCurrent();
        return deleteGrantRevision ?? throw InvalidHead();
    }

    private static bool IsOptionalStrongTag(string? text) => text is null ||
        EntityTagHeaderValue.TryParse(text, out var tag) && !tag.IsWeak && tag.Tag != "*" && tag.ToString() == text;

    private static string StageUri(Uri final, Guid id) => new Uri(final, $".magnolie-upload-{id:N}.part").AbsoluteUri;

    private static bool IsValidOriginal(DavGenericUploadScope scope) =>
        IsHex(scope.GrantRevision, 32) && scope.Source is { Size: >= 0, Creation: not 0 } && IsHex(scope.Sha256, 64);

    private static bool IsHex(string? text, int length) => text?.Length == length && text.All(char.IsAsciiHexDigitLower);
    private static InvalidDataException InvalidHead() => new("dav_original_upload_journal_held");

    public void Dispose()
    {
        lock (gate) { held = true; ownership.Dispose(); }
    }
}
