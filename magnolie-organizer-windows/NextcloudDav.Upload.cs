using System.Globalization;
using System.Security.Cryptography;

namespace MagnolieOrganizer.Windows;

internal sealed record DavFileUploadOriginal(string Name, Uri Href, string AccountRevision, DavFileDirection Direction,
    string GrantId, string GrantRevision, DeviceFileNativeDirectory.CollectionSignature Source, string Sha256);

internal sealed record DavFileUploadCandidate(string AccountRevision, DavFileDirection Direction, string GrantId,
    string GrantRevision, DeviceFileNativeDirectory.DavUploadLeaf Leaf);

internal sealed record DavFileUploadIntent(Guid Id, DavFileUploadOriginal Original, Uri Stage, DavNextcloudUploadParts? Nextcloud);

internal sealed record DavNextcloudUploadParts(Uri Collection, Uri AssemblySource, long Bytes)
{
    internal const int PartBytes = 8 * 1024 * 1024;
    // Leave room for non-part rows in the bounded collection readback.
    internal const int MaximumParts = 9_997;
    internal const long MaximumBytes = (long)MaximumParts * PartBytes;

    internal sealed record Part(Uri Href, long Offset, int Bytes);
    internal int PartCount => (int)((Bytes - 1) / PartBytes + 1);

    internal Part GetPart(int number)
    {
        if (number < 1 || number > PartCount) throw new ArgumentOutOfRangeException(nameof(number));
        var offset = (long)(number - 1) * PartBytes;
        var href = new Uri(Collection, number.ToString("D5", CultureInfo.InvariantCulture));
        return new(href, offset, (int)Math.Min(PartBytes, Bytes - offset));
    }
}

internal sealed partial class NextcloudDavClient
{
    internal IReadOnlyList<DavFileUploadCandidate> ListFileUploadCandidates(DavFileFolderStore folders, string accountRevision,
        DavFileDirection direction, string grantRevision, CancellationToken cancellationToken)
    {
        var extensions = UploadExtensions(direction);
        var grant = RequireFileGrant(folders, accountRevision, direction, grantRevision, cancellationToken);
        var context = settingsStore!.Context(mailbox: false, expectedRevision: accountRevision);
        var nextcloud = context.Settings.AccountType == "nextcloud";
        if (!nextcloud && context.Settings.AccountType != "generic-dav")
            throw new InvalidDataException("dav_original_upload_scope_changed");
        using var directory = grant.Local.OpenCurrent(direction);
        void RequireCurrent() => RequireUploadSourceCurrent(folders, accountRevision, direction, grant, directory, cancellationToken);

        var leaves = directory.ListDavUploadLeaves(RequireCurrent, name => extensions.Contains(Path.GetExtension(name)),
            nextcloud ? 1 : 0, nextcloud ? DavNextcloudUploadParts.MaximumBytes : long.MaxValue);
        RequireCurrent();
        return leaves.Select(leaf => new DavFileUploadCandidate(accountRevision, direction, grant.Id, grant.Revision, leaf)).ToArray();
    }

    internal DavFileUploadOriginal InspectFileUploadCandidate(DavFileFolderStore folders, DavFileUploadCandidate candidate,
        CancellationToken cancellationToken, Action<long>? reportBytes = null) =>
        InspectFileUploadOriginal(folders, candidate.AccountRevision, candidate.Direction, candidate.GrantRevision,
            candidate.Leaf.Name, cancellationToken, reportBytes, candidate);

    internal DavFileUploadOriginal InspectFileUploadOriginal(DavFileFolderStore folders, string accountRevision,
        DavFileDirection direction, string grantRevision, string name, CancellationToken cancellationToken,
        Action<long>? reportBytes = null) =>
        InspectFileUploadOriginal(folders, accountRevision, direction, grantRevision, name, cancellationToken, reportBytes, null);

    private DavFileUploadOriginal InspectFileUploadOriginal(DavFileFolderStore folders, string accountRevision,
        DavFileDirection direction, string grantRevision, string name, CancellationToken cancellationToken,
        Action<long>? reportBytes, DavFileUploadCandidate? candidate)
    {
        RequireFileUploadLeaf(name, direction);
        var grant = RequireFileGrant(folders, accountRevision, direction, grantRevision, cancellationToken);
        var context = settingsStore!.Context(mailbox: false, expectedRevision: accountRevision);
        var folder = FileCollectionUri(context, DavFileFolderStore.EncodeRemote(grant.Remote));
        using var directory = grant.Local.OpenCurrent(direction);
        void RequireCurrent() => RequireUploadSourceCurrent(folders, accountRevision, direction, grant, directory, cancellationToken);

        using var source = directory.OpenDavUploadSource(name, RequireCurrent);
        if (candidate is not null)
        {
            var observed = source.ObserveCollection();
            if (candidate.GrantId != grant.Id || candidate.Leaf.Identity != observed.Identity ||
                candidate.Leaf.CreationFileTime != (ulong)observed.Creation || candidate.Leaf.Bytes != observed.Size)
                throw new InvalidDataException("dav_original_upload_candidate_changed");
        }
        var sha256 = HashNativeUploadSource(source, reportBytes);
        return new(name, ResolveCollectionChild(folder, name), accountRevision, direction, grant.Id, grant.Revision,
            source.ObserveCollection(), sha256);
    }

    private static void RequireUploadSourceCurrent(DavFileFolderStore folders, string accountRevision, DavFileDirection direction,
        DavFileFolderGrant grant, DeviceFileNativeDirectory directory, CancellationToken cancellationToken)
    {
        var current = RequireFileGrant(folders, accountRevision, direction, grant.Revision, cancellationToken);
        if (current.Id != grant.Id || directory.CurrentDirectoryWitness() != (grant.Local.Identity, grant.Local.CreationFileTime))
            throw new InvalidDataException("dav_original_upload_source_changed");
    }

    private static string HashNativeUploadSource(DeviceFileNativeDirectory.ManagedSource source, Action<long>? reportBytes = null)
    {
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        for (long offset = 0; offset < source.Size;)
        {
            var count = (int)Math.Min(DeviceFileNativeDirectory.DavOriginalReadBytes, source.Size - offset);
            var bytes = source.ReadExact(offset, count);
            try { hash.AppendData(bytes); }
            finally { CryptographicOperations.ZeroMemory(bytes); }
            offset += count;
            reportBytes?.Invoke(offset);
        }
        source.Require();
        return Convert.ToHexString(hash.GetHashAndReset()).ToLowerInvariant();
    }

    // A plan scopes the possible resources. It is not a PUT receipt or a
    // substitute for reopening the exact native source before sending bytes.
    internal DavFileUploadIntent PlanFileUploadOriginal(DavFileFolderStore folders, DavFileUploadOriginal original,
        Guid id, CancellationToken cancellationToken)
    {
        if (id == Guid.Empty) throw new InvalidDataException("dav_original_upload_intent_invalid");
        var (context, folder) = RequireUploadDestination(folders, original, cancellationToken);

        if (context.Settings.AccountType == "generic-dav")
            return new(id, original, ResolveCollectionChild(folder, $".magnolie-upload-{id:N}.part"), null);
        if (context.Settings.AccountType != "nextcloud" || original.Source.Size is < 1 or > DavNextcloudUploadParts.MaximumBytes)
            throw new InvalidDataException("dav_original_upload_size_invalid");

        var stage = ResolveCollectionChild(folder, $".magnolie-upload-{id:D}.stage");
        var collection = ServerUri(context, $"/remote.php/dav/uploads/{NextcloudFileUserSegment(context)}/magnolie-original-{id:D}/");
        return new(id, original, stage, new(collection, ResolveCollectionChild(collection, ".file"), original.Source.Size));
    }

    internal DavFileUploadIntent ResumeOrPlanGenericUploadOriginal(DavFileFolderStore folders, DavFileUploadOriginal original,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken)
    {
        using var journal = OpenGenericUploadJournal(folders, original, null, null, privateRoot, protector, cancellationToken, null);
        return PlanFileUploadOriginal(folders, original, journal.ReadAttemptId(), cancellationToken);
    }

    internal DavFileUploadIntent ReconcileFileUploadOriginal(DavFileFolderStore folders, DavFileUploadOriginal original,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken)
    {
        var proposed = PlanFileUploadOriginal(folders, original, Guid.NewGuid(), cancellationToken);
        Guid attemptId;
        if (proposed.Nextcloud is null)
        {
            using var journal = OpenGenericUploadJournal(folders, original, proposed.Id, proposed.Stage, privateRoot, protector,
                cancellationToken, null, DavGenericUploadPreparation.Automatic);
            attemptId = journal.ReadAttemptId();
        }
        else
        {
            using var journal = OpenNextcloudUploadJournal(folders, proposed, privateRoot, protector, cancellationToken, null,
                true, DavNextcloudUploadPreparation.Automatic);
            attemptId = journal.ReadAttemptId();
        }
        return PlanFileUploadOriginal(folders, original, attemptId, cancellationToken);
    }

    internal DavNextcloudUploadJournal OpenNextcloudUploadJournal(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken, AtomicStore? store = null, bool openExisting = false) =>
        OpenNextcloudUploadJournal(folders, intent, privateRoot, protector, cancellationToken, store, false, openExisting: openExisting);

    internal DavFileUploadIntent ResumeOrPlanNextcloudUploadOriginal(DavFileFolderStore folders, DavFileUploadOriginal original,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken) =>
        ReserveNextcloudUploadOriginal(folders, original, privateRoot, protector, DavNextcloudUploadPreparation.Ordinary, cancellationToken);

    internal DavFileUploadIntent PrepareNextcloudUploadReplacement(DavFileFolderStore folders, DavFileUploadOriginal original,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken) =>
        ReserveNextcloudUploadOriginal(folders, original, privateRoot, protector, DavNextcloudUploadPreparation.Replacement, cancellationToken);

    internal DavFileUploadIntent PrepareNextcloudUploadReaddition(DavFileFolderStore folders, DavFileUploadOriginal original,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken) =>
        ReserveNextcloudUploadOriginal(folders, original, privateRoot, protector, DavNextcloudUploadPreparation.Readdition, cancellationToken);

    private DavFileUploadIntent ReserveNextcloudUploadOriginal(DavFileFolderStore folders, DavFileUploadOriginal original,
        string privateRoot, ISecretProtector protector, DavNextcloudUploadPreparation preparation, CancellationToken cancellationToken)
    {
        var proposed = PlanFileUploadOriginal(folders, original, Guid.NewGuid(), cancellationToken);
        using var journal = OpenNextcloudUploadJournal(folders, proposed, privateRoot, protector, cancellationToken, null, true, preparation);
        return PlanFileUploadOriginal(folders, original, journal.ReadAttemptId(), cancellationToken);
    }

    private DavNextcloudUploadJournal OpenNextcloudUploadJournal(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken, AtomicStore? store, bool resume,
        DavNextcloudUploadPreparation preparation = DavNextcloudUploadPreparation.Ordinary, bool openExisting = false)
    {
        var original = intent.Original;
        var parts = intent.Nextcloud ?? throw new InvalidDataException("dav_original_upload_scope_changed");
        void RequireCurrent()
        {
            var plan = PlanFileUploadOriginal(folders, original, intent.Id, cancellationToken);
            if (plan.Nextcloud is not { } expected || plan.Stage.AbsoluteUri != intent.Stage.AbsoluteUri ||
                expected.Collection.AbsoluteUri != parts.Collection.AbsoluteUri ||
                expected.AssemblySource.AbsoluteUri != parts.AssemblySource.AbsoluteUri || expected.Bytes != parts.Bytes)
                throw new InvalidDataException("dav_original_upload_scope_changed");
        }
        RequireCurrent();
        var account = settingsStore!.WithDavFileAccount(original.AccountRevision, identity => identity);
        return new(privateRoot, NextcloudScope(account, intent), protector, RequireCurrent, store,
            resume ? saved => NextcloudScope(account, PlanFileUploadOriginal(folders, original, saved.Id, cancellationToken)) : null,
            preparation, openExisting);
    }

    private static DavNextcloudUploadScope NextcloudScope(string account, DavFileUploadIntent plan)
    {
        var resources = plan.Nextcloud ?? throw new InvalidDataException("dav_original_upload_scope_changed");
        var original = plan.Original;
        return new(account, original.GrantId, original.GrantRevision, original.Direction, plan.Id,
            original.Href.AbsoluteUri, plan.Stage.AbsoluteUri, resources.Collection.AbsoluteUri, resources.AssemblySource.AbsoluteUri,
            original.Source, original.Sha256);
    }

    internal DavGenericUploadJournal OpenGenericUploadJournal(DavFileFolderStore folders, DavFileUploadIntent intent,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken, AtomicStore? store = null, bool openExisting = false)
    {
        if (intent.Nextcloud is not null) throw new InvalidDataException("dav_original_upload_scope_changed");
        return OpenGenericUploadJournal(folders, intent.Original, intent.Id, intent.Stage, privateRoot, protector, cancellationToken, store,
            openExisting: openExisting);
    }

    internal DavFileUploadIntent PrepareGenericUploadReplacement(DavFileFolderStore folders, DavFileUploadOriginal original,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken) =>
        PrepareGenericNewVersion(folders, original, privateRoot, protector, DavGenericUploadPreparation.Replacement, cancellationToken);

    internal DavFileUploadIntent PrepareGenericUploadReaddition(DavFileFolderStore folders, DavFileUploadOriginal original,
        string privateRoot, ISecretProtector protector, CancellationToken cancellationToken) =>
        PrepareGenericNewVersion(folders, original, privateRoot, protector, DavGenericUploadPreparation.Readdition, cancellationToken);

    private DavFileUploadIntent PrepareGenericNewVersion(DavFileFolderStore folders, DavFileUploadOriginal original,
        string privateRoot, ISecretProtector protector, DavGenericUploadPreparation preparation, CancellationToken cancellationToken)
    {
        var intent = PlanFileUploadOriginal(folders, original, Guid.NewGuid(), cancellationToken);
        if (intent.Nextcloud is not null) throw new InvalidDataException("dav_original_upload_scope_changed");
        using var journal = OpenGenericUploadJournal(folders, original, intent.Id, intent.Stage, privateRoot, protector,
            cancellationToken, null, preparation);
        return intent;
    }

    private DavGenericUploadJournal OpenGenericUploadJournal(DavFileFolderStore folders, DavFileUploadOriginal original,
        Guid? id, Uri? stage, string privateRoot, ISecretProtector protector, CancellationToken cancellationToken, AtomicStore? store,
        DavGenericUploadPreparation preparation = DavGenericUploadPreparation.Ordinary, bool openExisting = false)
    {
        void RequireCurrent()
        {
            var (context, _) = RequireUploadDestination(folders, original, cancellationToken);
            if (context.Settings.AccountType != "generic-dav")
                throw new InvalidDataException("dav_original_upload_scope_changed");
        }
        RequireCurrent();
        var account = settingsStore!.WithDavFileAccount(original.AccountRevision, identity => identity);
        var scope = new DavGenericUploadScope(account, original.GrantId, original.GrantRevision, original.Direction,
            original.Href.AbsoluteUri, original.Source, original.Sha256);
        return new(privateRoot, id, stage, scope, protector, RequireCurrent, store, preparation, openExisting);
    }

    private (NextcloudMailboxContext Context, Uri Folder) RequireUploadDestination(DavFileFolderStore folders,
        DavFileUploadOriginal original, CancellationToken cancellationToken)
    {
        RequireFileUploadLeaf(original.Name, original.Direction);
        if (original.Source.Size < 0 || original.Source.Creation == 0 ||
            original.Sha256.Length != 64 || !original.Sha256.All(char.IsAsciiHexDigitLower))
            throw new InvalidDataException("dav_original_upload_intent_invalid");
        var grant = RequireFileGrant(folders, original.AccountRevision, original.Direction, original.GrantRevision, cancellationToken);
        var context = settingsStore!.Context(mailbox: false, expectedRevision: original.AccountRevision);
        var folder = FileCollectionUri(context, DavFileFolderStore.EncodeRemote(grant.Remote));
        if (grant.Id != original.GrantId || ResolveCollectionChild(folder, original.Name).AbsoluteUri != original.Href.AbsoluteUri)
            throw new InvalidDataException("dav_original_upload_scope_changed");
        return (context, folder);
    }

    private static void RequireFileUploadLeaf(string name, DavFileDirection direction)
    {
        var extensions = UploadExtensions(direction);
        _ = DeviceFileNativeDirectory.ReceiveLeaf(name);
        if (name.StartsWith(".magnolie-", StringComparison.OrdinalIgnoreCase) || !extensions.Contains(Path.GetExtension(name)))
            throw new InvalidDataException("dav_original_upload_name_invalid");
    }

    private static HashSet<string> UploadExtensions(DavFileDirection direction) => direction switch
    {
        DavFileDirection.PhotoUpload => OriginalPhotos,
        DavFileDirection.VideoUpload => OriginalVideos,
        _ => throw new ArgumentOutOfRangeException(nameof(direction))
    };
}
