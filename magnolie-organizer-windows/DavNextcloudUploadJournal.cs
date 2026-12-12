using System.Globalization;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace MagnolieOrganizer.Windows;

internal sealed record DavNextcloudUploadScope(string Account, string Grant, string GrantRevision, DavFileDirection Direction,
    Guid Id, string Final, string Stage, string Collection, string Assembly, DeviceFileNativeDirectory.CollectionSignature Source, string Sha256);

internal enum DavNextcloudCollectionPhase { Ready, Started, Created }
internal enum DavNextcloudPartPhase { Started, Acknowledged, Verified }
internal enum DavNextcloudAssemblyPhase { Started, Acknowledged, Verified, Matched }
internal enum DavNextcloudPublicationPhase { Occupied, Started, Acknowledged, Conflict, Matched, Verified }

internal sealed record DavNextcloudPartStatus(DavNextcloudPartPhase Phase, string? SentSha256 = null, string? PutETag = null,
    string? ReadbackETag = null);

internal sealed record DavNextcloudAssemblyStatus(DavNextcloudAssemblyPhase Phase, string? AckETag = null, string? ReadbackETag = null);

internal sealed record DavNextcloudPublicationStatus(DavNextcloudPublicationPhase Phase, string? AckETag = null);

internal sealed class DavNextcloudUploadJournal : IDisposable
{
    private const int HeadLimit = 64 * 1024, PartLimit = 8 * 1024;
    private static readonly JsonSerializerOptions RecordFormat = new() { UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow };
    private sealed record Head(int Format, DavNextcloudUploadScope Scope, DavNextcloudCollectionPhase Collection,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] DavNextcloudAssemblyStatus? Assembly = null,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] DavNextcloudPublicationStatus? Publication = null);
    private sealed record PartReceipt(int Format, string Binding, int Number, long Offset, int Bytes, DavNextcloudPartStatus Status);
    private readonly object gate = new();
    private readonly string directory;
    private readonly string headPath;
    private readonly string binding;
    private readonly ISecretProtector protector;
    private readonly Action requireCurrent;
    private readonly AtomicStore files;
    private readonly FileStream ownership;
    private readonly DavNextcloudUploadParts plan;
    private Head head;
    private bool held;
    private bool ownsCollectionRequest;
    private bool ownsAssemblyRequest;
    private bool ownsPublicationRequest;
    private int? livePart;

    internal DavNextcloudUploadJournal(string privateRoot, DavNextcloudUploadScope scope, ISecretProtector protector,
        Action requireCurrent, AtomicStore? store = null, Func<Guid, DavNextcloudUploadScope>? resolveSavedScope = null)
    {
        if (scope.Id == Guid.Empty || !IsHex(scope.Account, 64) || !IsHex(scope.Grant, 32) || !IsHex(scope.GrantRevision, 32) ||
            scope.Direction is not (DavFileDirection.PhotoUpload or DavFileDirection.VideoUpload) ||
            scope.Source is not { Size: >= 1 and <= DavNextcloudUploadParts.MaximumBytes, Creation: not 0 } || !IsHex(scope.Sha256, 64) ||
            !ExactHttps(scope.Final, out var final) || final.AbsolutePath.EndsWith('/') ||
            !ExactHttps(scope.Collection, out var collection) || collection.GetLeftPart(UriPartial.Authority) != final.GetLeftPart(UriPartial.Authority) ||
            !collection.AbsolutePath.EndsWith($"/magnolie-original-{scope.Id:D}/", StringComparison.Ordinal) ||
            new Uri(final, $".magnolie-upload-{scope.Id:D}.stage").AbsoluteUri != scope.Stage ||
            new Uri(collection, ".file").AbsoluteUri != scope.Assembly)
            throw InvalidJournal();

        this.protector = protector;
        this.requireCurrent = requireCurrent;
        files = store ?? new AtomicStore();
        var slot = Digest(JsonSerializer.SerializeToUtf8Bytes(new { scope.Account, scope.Grant, scope.Direction, scope.Final }));
        privateRoot = Path.GetFullPath(privateRoot);
        directory = Path.Combine(privateRoot, "nextcloud-" + slot);
        headPath = Path.Combine(directory, "head.dpapi");
        requireCurrent();
        if (!Directory.Exists(privateRoot)) throw new DirectoryNotFoundException(privateRoot);
        AtomicStore.RejectReparseDirectories(privateRoot);
        Directory.CreateDirectory(directory);
        AtomicStore.RejectReparseDirectories(directory);
        var ownerPath = Path.Combine(directory, "owner");
        ownership = OpenOwner(ownerPath, out var createdOwner);
        try
        {
            var stored = Read<Head>(headPath, HeadLimit);
            if (stored is null)
            {
                if (!createdOwner || Directory.EnumerateFileSystemEntries(directory).Any(path => path != ownerPath))
                    throw InvalidJournal();
                head = new(1, scope, DavNextcloudCollectionPhase.Ready);
                Write(headPath, head, HeadLimit);
            }
            else
            {
                if (stored.Format != 1 || stored.Scope is not { } saved || !Enum.IsDefined(stored.Collection))
                    throw InvalidJournal();
                var expected = resolveSavedScope is null ? scope : resolveSavedScope(saved.Id);
                if (saved != expected) throw InvalidJournal();
                if (stored.Assembly is { } assembly &&
                    (stored.Collection != DavNextcloudCollectionPhase.Created || !Enum.IsDefined(assembly.Phase) ||
                     !IsOptionalStrongTag(assembly.AckETag) || !IsOptionalStrongTag(assembly.ReadbackETag) ||
                     (assembly.AckETag is not null && assembly.Phase is not (DavNextcloudAssemblyPhase.Acknowledged or DavNextcloudAssemblyPhase.Verified)) ||
                     (assembly.ReadbackETag is not null && assembly.Phase != DavNextcloudAssemblyPhase.Verified) ||
                     (assembly.Phase == DavNextcloudAssemblyPhase.Verified && assembly.AckETag is not null &&
                      assembly.AckETag != assembly.ReadbackETag)))
                    throw InvalidJournal();
                if (stored.Publication is { } publication &&
                    (stored.Assembly is not { Phase: DavNextcloudAssemblyPhase.Verified, ReadbackETag: not null } ||
                     !Enum.IsDefined(publication.Phase) || !IsOptionalStrongTag(publication.AckETag) ||
                     (publication.Phase == DavNextcloudPublicationPhase.Verified && publication.AckETag is null) ||
                     (publication.AckETag is not null && publication.Phase is not
                         (DavNextcloudPublicationPhase.Acknowledged or DavNextcloudPublicationPhase.Verified))))
                    throw InvalidJournal();
                head = stored;
            }
            plan = new(new Uri(head.Scope.Collection), new Uri(head.Scope.Assembly), head.Scope.Source.Size);
            binding = Digest(JsonSerializer.SerializeToUtf8Bytes(head.Scope, RecordFormat));
            RequireCurrent();
        }
        catch { ownership.Dispose(); throw; }
    }

    internal DavNextcloudCollectionPhase ReadCollection()
    {
        lock (gate) { RequireCurrent(); return head.Collection; }
    }

    internal Guid ReadAttemptId()
    {
        lock (gate) { RequireCurrent(); return head.Scope.Id; }
    }

    internal DavNextcloudAssemblyStatus? ReadAssembly()
    {
        lock (gate) { RequireCurrent(); return head.Assembly; }
    }

    internal DavNextcloudPublicationStatus? ReadPublication()
    {
        lock (gate) { RequireCurrent(); return head.Publication; }
    }

    internal void RecordCollectionStarted(Uri collection)
    {
        lock (gate)
        {
            RequireCurrent();
            if (head.Collection != DavNextcloudCollectionPhase.Ready || !ExactResource(collection, plan.Collection))
                throw InvalidJournal();
            SetCollection(DavNextcloudCollectionPhase.Started);
            ownsCollectionRequest = true;
        }
    }

    internal void RecordCollectionCreated(Uri collection, HttpMethod method, HttpStatusCode status)
    {
        lock (gate)
        {
            RequireCurrent();
            if (!ownsCollectionRequest || head.Collection != DavNextcloudCollectionPhase.Started ||
                !ExactResource(collection, plan.Collection) || method.Method != "MKCOL" || status != HttpStatusCode.Created)
                throw InvalidJournal();
            SetCollection(DavNextcloudCollectionPhase.Created);
            ownsCollectionRequest = false;
        }
    }

    internal DavNextcloudPartStatus? ReadPart(int number)
    {
        lock (gate) { RequireParts(); return ReadPart(number, plan.GetPart(number)); }
    }

    internal void RecordPartStarted(int number, Uri resource, HttpMethod absenceMethod, HttpStatusCode absence)
    {
        lock (gate)
        {
            RequireMutableParts();
            var part = plan.GetPart(number);
            if (livePart is not null || !ExactResource(resource, part.Href) ||
                absenceMethod.Method != "PROPFIND" || absence != HttpStatusCode.NotFound)
                throw InvalidJournal();
            // Validate any old record. Only a separate 404 allows its exact
            // URI to be reused, even if a local record is missing.
            _ = ReadPart(number, part);
            SetPart(number, part, new(DavNextcloudPartPhase.Started));
            livePart = number;
        }
    }

    internal void RecordPartCreated(int number, Uri resource, HttpMethod method, HttpStatusCode status,
        int sentBytes, string sentSha256, string? strongETag)
    {
        lock (gate)
        {
            RequireMutableParts();
            var part = plan.GetPart(number);
            if (livePart != number || !ExactResource(resource, part.Href) || method != HttpMethod.Put ||
                status != HttpStatusCode.Created || sentBytes != part.Bytes || !IsHex(sentSha256, 64) ||
                !IsOptionalStrongTag(strongETag) || ReadPart(number, part)?.Phase != DavNextcloudPartPhase.Started)
                throw InvalidJournal();
            SetPart(number, part, new(DavNextcloudPartPhase.Acknowledged, sentSha256, strongETag));
            livePart = null;
        }
    }

    internal void RecordPartReadback(int number, Uri resource, HttpMethod method, HttpStatusCode status,
        int reportedBytes, string strongETag)
    {
        lock (gate)
        {
            RequireMutableParts();
            var part = plan.GetPart(number);
            if (livePart == number || !ExactResource(resource, part.Href) || method.Method != "PROPFIND" ||
                status != HttpStatusCode.MultiStatus || reportedBytes != part.Bytes || !IsStrongTag(strongETag) ||
                ReadPart(number, part) is not { Phase: DavNextcloudPartPhase.Acknowledged } receipt ||
                (receipt.PutETag is not null && receipt.PutETag != strongETag))
                throw InvalidJournal();
            SetPart(number, part, receipt with { Phase = DavNextcloudPartPhase.Verified, ReadbackETag = strongETag });
        }
    }

    internal void RecordAssemblyStarted(Uri source, Uri stage)
    {
        lock (gate)
        {
            RequireMutableParts();
            if (livePart is not null || !ExactResource(source, plan.AssemblySource) || !ExactStage(stage))
                throw InvalidJournal();
            for (var number = 1; number <= plan.PartCount; number++)
            {
                if (ReadPart(number, plan.GetPart(number))?.Phase != DavNextcloudPartPhase.Verified)
                    throw InvalidJournal();
            }
            SetAssembly(new(DavNextcloudAssemblyPhase.Started));
            ownsAssemblyRequest = true;
        }
    }

    internal void RecordAssemblyCreated(Uri source, Uri stage, HttpMethod method, HttpStatusCode status, string? strongETag)
    {
        lock (gate)
        {
            RequireCurrent();
            if (!ownsAssemblyRequest || head.Assembly?.Phase != DavNextcloudAssemblyPhase.Started ||
                !ExactResource(source, plan.AssemblySource) || !ExactStage(stage) ||
                method.Method != "MOVE" || status != HttpStatusCode.Created || !IsOptionalStrongTag(strongETag))
                throw InvalidJournal();
            SetAssembly(new(DavNextcloudAssemblyPhase.Acknowledged, strongETag));
            ownsAssemblyRequest = false;
        }
    }

    internal DavNextcloudAssemblyStatus RecordAssemblyReadback(Uri stage, HttpMethod method, HttpStatusCode status,
        long bytes, string sha256, string? strongETag)
    {
        lock (gate)
        {
            RequireCurrent();
            if (ownsAssemblyRequest || head.Assembly is not { } prior || !ExactStage(stage) ||
                method != HttpMethod.Get || status != HttpStatusCode.OK || bytes != head.Scope.Source.Size ||
                sha256 != head.Scope.Sha256 || !IsOptionalStrongTag(strongETag) ||
                (prior.AckETag is not null && prior.AckETag != strongETag) ||
                (prior.ReadbackETag is not null && prior.ReadbackETag != strongETag))
                throw InvalidJournal();
            if (prior.Phase == DavNextcloudAssemblyPhase.Started)
                SetAssembly(new(DavNextcloudAssemblyPhase.Matched));
            else if (prior.Phase == DavNextcloudAssemblyPhase.Acknowledged)
                SetAssembly(new(DavNextcloudAssemblyPhase.Verified, prior.AckETag, strongETag));
            return head.Assembly!;
        }
    }

    private bool ExactStage(Uri stage) => stage.IsAbsoluteUri && stage.AbsoluteUri == head.Scope.Stage;

    internal void RecordPublicationAdmission(Uri stage, Uri final, string stageTag, HttpMethod method, HttpStatusCode status)
    {
        lock (gate)
        {
            RequireCurrent();
            if (head.Publication is not null || head.Assembly is not { Phase: DavNextcloudAssemblyPhase.Verified, ReadbackETag: not null } assembly ||
                assembly.ReadbackETag != stageTag || !ExactStage(stage) || !ExactResource(final, new Uri(head.Scope.Final)) ||
                method != HttpMethod.Head || status is not (HttpStatusCode.OK or HttpStatusCode.NotFound))
                throw InvalidJournal();
            var start = status == HttpStatusCode.NotFound;
            SetPublication(new(start ? DavNextcloudPublicationPhase.Started : DavNextcloudPublicationPhase.Occupied));
            ownsPublicationRequest = start;
        }
    }

    internal void RecordPublicationResponse(Uri stage, Uri final, HttpMethod method, HttpStatusCode status, string? ackTag)
    {
        lock (gate)
        {
            RequireCurrent();
            if (!ownsPublicationRequest || head.Publication?.Phase != DavNextcloudPublicationPhase.Started ||
                !ExactStage(stage) || !ExactResource(final, new Uri(head.Scope.Final)) ||
                method.Method != "MOVE" || !IsOptionalStrongTag(ackTag) ||
                (status != HttpStatusCode.Created && ackTag is not null))
                throw InvalidJournal();
            SetPublication(status == HttpStatusCode.Created
                ? new(DavNextcloudPublicationPhase.Acknowledged, ackTag)
                : new(DavNextcloudPublicationPhase.Conflict));
            ownsPublicationRequest = false;
        }
    }

    internal DavNextcloudPublicationStatus RecordPublicationReadback(Uri final, HttpMethod method, HttpStatusCode status,
        long bytes, string sha256, string? tag)
    {
        lock (gate)
        {
            RequireCurrent();
            if (ownsPublicationRequest || head.Publication is not { } prior || prior.Phase == DavNextcloudPublicationPhase.Conflict ||
                !ExactResource(final, new Uri(head.Scope.Final)) || method != HttpMethod.Get || status != HttpStatusCode.OK ||
                bytes != head.Scope.Source.Size || sha256 != head.Scope.Sha256 || !IsOptionalStrongTag(tag))
                throw InvalidJournal();
            if (prior.Phase == DavNextcloudPublicationPhase.Verified)
            {
                if (tag != prior.AckETag) throw InvalidJournal();
                return prior;
            }
            if (prior.Phase == DavNextcloudPublicationPhase.Matched) return prior;
            var result = prior.Phase == DavNextcloudPublicationPhase.Acknowledged && prior.AckETag is { } ack && ack == tag
                ? new DavNextcloudPublicationStatus(DavNextcloudPublicationPhase.Verified, ack)
                : new DavNextcloudPublicationStatus(DavNextcloudPublicationPhase.Matched);
            SetPublication(result);
            return result;
        }
    }

    private DavNextcloudPartStatus? ReadPart(int number, DavNextcloudUploadParts.Part part)
    {
        var receipt = Read<PartReceipt>(PartPath(number), PartLimit);
        if (receipt is null) return null;
        if (receipt.Format != 1 || receipt.Binding != binding || receipt.Number != number || receipt.Offset != part.Offset ||
            receipt.Bytes != part.Bytes || receipt.Status is not { } status || !Enum.IsDefined(status.Phase) ||
            !IsOptionalStrongTag(status.PutETag) ||
            (status.Phase == DavNextcloudPartPhase.Started ? status.SentSha256 is not null || status.PutETag is not null : !IsHex(status.SentSha256, 64)) ||
            (status.Phase == DavNextcloudPartPhase.Verified
                ? !IsStrongTag(status.ReadbackETag) || (status.PutETag is not null && status.PutETag != status.ReadbackETag)
                : status.ReadbackETag is not null))
            throw InvalidJournal();
        return status;
    }

    private void SetCollection(DavNextcloudCollectionPhase phase)
    {
        var next = head with { Collection = phase };
        Write(headPath, next, HeadLimit);
        head = next;
    }

    private void SetAssembly(DavNextcloudAssemblyStatus status)
    {
        var next = head with { Assembly = status };
        Write(headPath, next, HeadLimit);
        head = next;
    }

    private void SetPublication(DavNextcloudPublicationStatus status)
    {
        var next = head with { Publication = status };
        Write(headPath, next, HeadLimit);
        head = next;
    }

    private void SetPart(int number, DavNextcloudUploadParts.Part part, DavNextcloudPartStatus status) =>
        Write(PartPath(number), new PartReceipt(1, binding, number, part.Offset, part.Bytes, status), PartLimit);

    private string PartPath(int number) => Path.Combine(directory, "part-" + number.ToString("D5", CultureInfo.InvariantCulture) + ".dpapi");

    private T? Read<T>(string path, int limit) where T : class
    {
        var stored = files.Read(path, limit);
        if (stored is null) return null;
        var encrypted = Convert.FromBase64String(stored);
        byte[]? clear = null;
        try
        {
            clear = protector.Unprotect(encrypted);
            return JsonSerializer.Deserialize<T>(clear, RecordFormat) ?? throw InvalidJournal();
        }
        finally
        {
            CryptographicOperations.ZeroMemory(encrypted);
            if (clear is not null) CryptographicOperations.ZeroMemory(clear);
        }
    }

    private void Write<T>(string path, T value, int limit)
    {
        var clear = JsonSerializer.SerializeToUtf8Bytes(value, RecordFormat);
        byte[]? encrypted = null;
        try
        {
            encrypted = protector.Protect(clear);
            if (encrypted.Length == 0 || encrypted.AsSpan().SequenceEqual(clear))
                throw new CryptographicException("dav_nextcloud_upload_journal_unprotected");
            RequireCurrent();
            files.Write(path, Convert.ToBase64String(encrypted), limit);
        }
        catch { held = true; throw; }
        finally
        {
            CryptographicOperations.ZeroMemory(clear);
            if (encrypted is not null) CryptographicOperations.ZeroMemory(encrypted);
        }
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

    private void RequireCurrent()
    {
        if (held || ownership.SafeFileHandle.IsClosed) throw InvalidJournal();
        requireCurrent();
    }

    private void RequireParts()
    {
        RequireCurrent();
        if (head.Collection != DavNextcloudCollectionPhase.Created) throw InvalidJournal();
    }

    private void RequireMutableParts()
    {
        RequireParts();
        if (head.Assembly is not null) throw InvalidJournal();
    }

    private static bool ExactResource(Uri value, Uri expected) => value.IsAbsoluteUri && value.AbsoluteUri == expected.AbsoluteUri;

    private static bool ExactHttps(string value, out Uri uri)
    {
        if (Uri.TryCreate(value, UriKind.Absolute, out var parsed) && parsed.Scheme == Uri.UriSchemeHttps && parsed.AbsoluteUri == value &&
            parsed.UserInfo.Length == 0 && parsed.Query.Length == 0 && parsed.Fragment.Length == 0)
        { uri = parsed; return true; }
        uri = null!;
        return false;
    }

    private static bool IsOptionalStrongTag(string? text) => text is null || IsStrongTag(text);
    private static bool IsStrongTag(string? text) => text is { Length: <= 1_024 } &&
        EntityTagHeaderValue.TryParse(text, out var tag) && !tag.IsWeak && tag.Tag != "*" && tag.ToString() == text;
    private static bool IsHex(string? text, int length) => text?.Length == length && text.All(char.IsAsciiHexDigitLower);
    private static string Digest(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
    private static InvalidDataException InvalidJournal() => new("dav_nextcloud_upload_journal_held");

    public void Dispose()
    {
        lock (gate) { held = true; ownership.Dispose(); }
    }
}
